"""Checks a family can run on its own service, from its own tests.

    from marcel_kit.testing import check
    from service import service

    def test_every_tool_follows_the_kits_rules():
        check(service)

The check talks to the service the way a real client does: it starts the service's own web app
in-process and lists the tools over MCP at each address. So it checks what a client actually
receives, and a new tool is checked without anyone writing a test for it.

The helpers call the service through its door, as the family's owner unless told otherwise:
the service is given a personal token for that caller, and the client sends it. Sign-ins are
kept in a fresh folder that is removed afterwards, unless a `Keep` is given, so a test can sign
in on the connection screens and call a tool with the same sign-ins.

The connectors' own tasks run only on a clock the test gives, such as a `StandInClock`, which
moves only when the test moves it. Without one, no task runs: a check never reaches the outside.
"""

import contextlib
import tempfile
from collections import Counter
from collections.abc import AsyncGenerator, Generator
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

import anyio
import anyio.lowlevel
import anyio.to_thread
import httpx2
import mcp.types as mt
from cryptography.fernet import Fernet
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from starlette.applications import Starlette

from marcel_kit import rules
from marcel_kit.app import DESCRIPTION, build_app
from marcel_kit.caller import Caller, Door
from marcel_kit.clock import Clock
from marcel_kit.declare import Service
from marcel_kit.kept import Keep

HINTS = ('readOnlyHint', 'destructiveHint', 'idempotentHint', 'openWorldHint')
QUESTION = ('marcel/asks', 'marcel/button', 'marcel/mayStand')
BASE = 'http://service.test'
Mode = Literal['legacy', 'auto']
OWNER = Caller('owner', 'owner')
_TOKEN = 'the-test-callers-token'


class Servable(Protocol):
    """A Service, or anything else that gives a web app the same way."""

    def app(self) -> Starlette: ...


class ServiceCheckError(AssertionError):
    """The service breaks one or more of the kit's rules. The message lists every one."""


def check(service: Servable) -> None:
    """Fail with every problem found, or pass quietly. For ordinary (not async) tests."""
    problems = anyio.run(find_problems, service)
    if problems:
        raise ServiceCheckError("The service breaks the kit's rules:\n" + '\n'.join(f'- {p}' for p in problems))


class StandInClock:
    """A clock for tests: it starts at `start`, in the family's time zone, and moves only by `advance`.

    It counts real time, as the real clock does: on the night the clocks go back, 30 minutes after
    02:45 summer time is 02:15 winter time.
    """

    def __init__(self, start: datetime) -> None:
        if start.tzinfo is None:
            raise ValueError(
                "a stand-in clock starts at a time in the family's time zone, such as tzinfo=ZoneInfo(...)"
            )
        self.zone = start.tzinfo
        # Kept at a fixed offset, which counts real time; now() gives it in the family's zone. UTC or the
        # server's own zone (None) give the same moments: no test can tell. KIT-13.
        self._now = start.astimezone(UTC)  # pragma: no mutate
        self._sleeping: list[tuple[datetime, anyio.Event]] = []

    def now(self) -> datetime:
        return self._now.astimezone(self.zone)

    async def sleep(self, seconds: float) -> None:
        woken = (self._now + timedelta(seconds=seconds), anyio.Event())
        self._sleeping.append(woken)
        try:
            await woken[1].wait()
        finally:
            if woken in self._sleeping:
                self._sleeping.remove(woken)

    async def advance(self, by: timedelta = timedelta()) -> None:
        """Move the time on by `by`, waking each sleeper in turn when its time comes, as the real clock would.

        Returns once everything that was due has run as far as it can.
        """
        until, standing = self._now + by, 0
        while True:
            await _settled()
            due = [wake for wake, _ in self._sleeping if wake <= until]
            if not due:
                break
            moved = max(self._now, min(due))
            standing = 0 if moved > self._now else standing + 1
            if standing > _MAX_STANDING:
                raise AssertionError('something sleeps for no time over and over: the clock cannot move on')
            self._now = moved
            for woken in [woken for woken in self._sleeping if woken[0] <= self._now]:
                self._sleeping.remove(woken)
                woken[1].set()
        self._now = until
        await _settled()


async def _settled() -> None:
    """Every task has run as far as it can, and no worker thread is still going.

    A few turns first: anyio's own wait pauses a tenth of a second each time it finds a task still
    going, and most tasks go no further than a few turns. A plain task, client or tool runs in a
    worker thread, which its task only waits on: while one holds a place in anyio's threads, wait.
    """
    deadline = anyio.current_time() + _THREAD_PATIENCE
    while True:
        for _ in range(_TURNS):
            await anyio.lowlevel.checkpoint()
        await anyio.wait_all_tasks_blocked()
        if anyio.to_thread.current_default_thread_limiter().borrowed_tokens == 0:
            return
        # A moment more or less on a ten-second limit: no test can tell. KIT-13.
        if anyio.current_time() > deadline:  # pragma: no mutate
            raise AssertionError(
                f'a worker thread is still going after {_THREAD_PATIENCE} seconds: the clock cannot move on'
            )
        # Real time, for real work in a thread: the clock itself does not move.
        await anyio.sleep(_THREAD_WAIT)


_TURNS = 20
_THREAD_WAIT = 0.001
_THREAD_PATIENCE = 10
_MAX_STANDING = 1000
"""How often sleepers may be woken without the time moving on, before the stand-in clock calls it stuck."""


@contextlib.asynccontextmanager
async def connect(
    service: Servable,
    path: str = '/mcp',
    mode: Mode = 'auto',
    *,
    caller: Caller = OWNER,
    keep: Keep | None = None,
    clock: Clock | None = None,
) -> AsyncGenerator[Client]:
    """A real MCP client on one address of the service, running in-process, calling as `caller`.
    `mode='legacy'` speaks the older handshake, as Claude's apps do today.
    The connectors' tasks run on `clock`, if given.
    """
    with _keeping(keep) as kept:
        app = _app(service, caller, kept, clock)
        async with app.router.lifespan_context(app), client_on(app, path, token=_TOKEN, mode=mode) as client:
            yield client


@contextlib.asynccontextmanager
async def running(
    service: Servable, *, caller: Caller = OWNER, keep: Keep | None = None, clock: Clock | None = None
) -> AsyncGenerator[httpx2.AsyncClient]:
    """A plain web client on the service, running in-process, sending `caller`'s token: for /connections and /health.
    The connectors' tasks run on `clock`, if given."""
    with _keeping(keep) as kept:
        app = _app(service, caller, kept, clock)
        async with app.router.lifespan_context(app), _web(app, headers={'Authorization': f'Bearer {_TOKEN}'}) as web:
            yield web


@contextlib.asynccontextmanager
async def client_on(app: Starlette, path: str, *, token: str | None, mode: Mode = 'auto') -> AsyncGenerator[Client]:
    """A real MCP client on one address of a running app, sending `token` as its bearer, or nothing."""
    async with _client(app, path, mode, token) as client:
        yield client


@contextlib.contextmanager
def _keeping(keep: Keep | None) -> Generator[Keep]:
    """The keep given, or a fresh one in a folder that is removed afterwards."""
    if keep is not None:
        yield keep
        return
    with tempfile.TemporaryDirectory() as folder:
        yield Keep(folder, Fernet.generate_key())


def _app(service: Servable, caller: Caller, keep: Keep | None, clock: Clock | None = None) -> Starlette:
    if isinstance(service, Service):
        door = Door(
            # The test door lets in only its personal token and never reads the service's name, so
            # no test can tell which name it holds. KIT-1c.
            service.name,  # pragma: no mutate
            personal_tokens={_TOKEN: caller},
        )
        return build_app(service, door, keep, clock)
    return service.app()


async def find_problems(service: Servable) -> list[str]:
    """Every rule the service breaks, as a client sees it. Empty when all is well.

    It only lists the tools and reads /health: it signs no one in and calls no tool, so the service
    runs without a place to keep sign-ins or data.
    """
    app = _app(service, OWNER, None)
    async with app.router.lifespan_context(app):
        return await _problems(app)


async def _problems(app: Starlette) -> list[str]:
    """Every rule the service breaks, read off the running app."""
    described, tools = await _look(app, '/mcp')
    if described is None:
        return [f'/mcp: the service does not describe itself: no {DESCRIPTION} in its experimental capability']
    groups = {group.get('id'): group for group in described.get('groups', [])}
    problems = rules.kit_problems(described.get('kit')) + _group_problems(list(groups.values()))
    for tool in tools:
        problems += [f'{tool["name"]}: {problem}' for problem in _tool_problems(tool, groups)]
    problems += _service_wide_problems(tools)
    for group in groups.values():
        problems += await _address_problems(app, group, tools)
    return problems + await _health_problems(app)


@contextlib.asynccontextmanager
async def _web(app: Starlette, **settings: Any) -> AsyncGenerator[httpx2.AsyncClient]:
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE, **settings) as web:
        yield web


@contextlib.asynccontextmanager
async def _client(app: Starlette, path: str, mode: Mode, token: str | None = _TOKEN) -> AsyncGenerator[Client]:
    def in_process(
        headers: dict[str, str] | None = None,
        timeout: httpx2.Timeout | None = None,
        auth: httpx2.Auth | None = None,
        **settings: Any,
    ) -> httpx2.AsyncClient:
        transport = httpx2.ASGITransport(app=app)
        return httpx2.AsyncClient(transport=transport, headers=headers, timeout=timeout, auth=auth, **settings)

    transport = StreamableHttpTransport(BASE + path, httpx_client_factory=in_process, auth=token)
    async with Client(transport, mode=mode) as client:
        yield client


async def _look(app: Starlette, path: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """What one address says about the service, and its tools, exactly as they arrive."""
    async with _client(app, path, 'auto') as client:
        experimental = (client.session.server_capabilities or mt.ServerCapabilities()).experimental or {}
        tools = [tool.model_dump(by_alias=True, exclude_none=True) for tool in await client.list_tools()]
    return experimental.get(DESCRIPTION), tools


def _group_problems(groups: list[dict[str, Any]]) -> list[str]:
    problems = []
    for group in groups:
        found = (
            rules.connector_id_problems(group.get('id'))
            + rules.audience_problems(group.get('for'))
            + rules.one_line_problems('description', group.get('description'))
            + rules.flag_problems(group, 'main')
            + rules.flag_problems(group, 'optIn')
            + (rules.helper_problems(group['helper']) if 'helper' in group else [])
        )
        problems += [f'connector {group.get("id")!r}: {problem}' for problem in found]
    if sum(group.get('main') is True for group in groups) > 1:
        problems.append('a service has at most one main connector')
    return problems


def _tool_problems(tool: dict[str, Any], groups: dict[Any, dict[str, Any]]) -> list[str]:
    meta, hints = tool.get('_meta', {}), tool.get('annotations', {})
    problems = [f'needs {hint} as true or false' for hint in HINTS if type(hints.get(hint)) is not bool]
    if not str(tool.get('description', '')).strip():
        problems.append('needs a description for the AI')
    if tool.get('outputSchema', {}).get('type') != 'object':
        problems.append('needs an outputSchema: the shape of its answer')
    problems += rules.summary_problems(meta.get('marcel/summary')) + rules.flag_problems(meta, 'marcel/startsLoaded')
    problems += _belonging_problems(tool['name'], meta, groups)
    if hints.get('readOnlyHint') is True:
        return problems + _reader_problems(meta, hints)
    # Every MCP tool has an inputSchema: the client refuses a tool without one.
    return problems + _writer_problems(meta, set(tool['inputSchema'].get('properties', {})))


def _belonging_problems(name: str, meta: dict[str, Any], groups: dict[Any, dict[str, Any]]) -> list[str]:
    group_id = meta.get('marcel/group')
    if not isinstance(group_id, str):
        return ['needs marcel/group']
    if group_id not in groups:
        return [f'names connector {group_id!r}, which the service does not describe']
    problems = rules.tool_name_problems(name, group_id)
    if meta.get('marcel/for') != groups[group_id].get('for'):
        problems.append(
            f'says for {meta.get("marcel/for")!r}, but its connector is for {groups[group_id].get("for")!r}'
        )
    return problems


def _reader_problems(meta: dict[str, Any], hints: dict[str, Any]) -> list[str]:
    problems = [] if hints.get('destructiveHint') is False else ['only reads, so destructiveHint must be false']
    # Sent only by a tool that declares it.
    problems += rules.flag_problems(meta, 'marcel/ownSource') if 'marcel/ownSource' in meta else []
    if any(key in meta for key in QUESTION):
        problems.append('only reads, so it must not carry marcel/asks, marcel/button or marcel/mayStand')
    return problems


def _writer_problems(meta: dict[str, Any], arguments: set[str]) -> list[str]:
    problems = [f'changes something, so it needs {key}' for key in QUESTION[:2] if key not in meta]
    if 'marcel/asks' in meta:
        problems += rules.asks_problems(meta['marcel/asks'], arguments)
    if 'marcel/button' in meta:
        problems += rules.button_problems(meta['marcel/button'])
    problems += rules.flag_problems(meta, 'marcel/mayStand')
    if meta.get('marcel/startsLoaded') is True:
        problems.append('changes something, and only a reading tool may start loaded')
    if 'marcel/ownSource' in meta:
        problems.append(rules.WRITES_NO_OWN_SOURCE)
    return problems


def _service_wide_problems(tools: list[dict[str, Any]]) -> list[str]:
    loaded = [tool['name'] for tool in tools if tool.get('_meta', {}).get('marcel/startsLoaded') is True]
    problems = [f'only one tool may start loaded, and these do: {", ".join(loaded)}'] if len(loaded) > 1 else []
    per_group = Counter(tool.get('_meta', {}).get('marcel/group') for tool in tools)
    for group_id, count in per_group.items():
        if count > rules.MAX_TOOLS_PER_CONNECTOR:
            problems.append(
                f'connector {group_id!r} may hold at most {rules.MAX_TOOLS_PER_CONNECTOR} tools, it has {count}'
            )
    return problems


async def _address_problems(app: Starlette, group: dict[str, Any], tools: list[dict[str, Any]]) -> list[str]:
    path = f'/mcp/{group.get("id")}'
    described, listed = await _look(app, path)
    own = described is not None and described.get('groups') == [group]
    problems = [] if own else [f'{path}: must describe only its own connector']
    expected = sorted(tool['name'] for tool in tools if tool.get('_meta', {}).get('marcel/group') == group.get('id'))
    got = sorted(tool['name'] for tool in listed)
    if got != expected:
        problems.append(f'{path}: must list exactly its own tools, {expected}, and lists {got}')
    return problems


async def _health_problems(app: Starlette) -> list[str]:
    async with _web(app) as web:
        answer = await web.get('/health')
    if answer.status_code == 200 and answer.json().get('status') == 'ok':
        return []
    return ['/health must answer {"status": "ok"}']
