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
"""

import contextlib
import tempfile
from collections import Counter
from collections.abc import AsyncGenerator, Generator
from typing import Any, Literal, Protocol

import anyio
import httpx2
import mcp.types as mt
from cryptography.fernet import Fernet
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from starlette.applications import Starlette

from marcel_kit import rules
from marcel_kit.app import DESCRIPTION
from marcel_kit.caller import Caller, Door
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


@contextlib.asynccontextmanager
async def connect(
    service: Servable, path: str = '/mcp', mode: Mode = 'auto', *, caller: Caller = OWNER, keep: Keep | None = None
) -> AsyncGenerator[Client]:
    """A real MCP client on one address of the service, running in-process, calling as `caller`.
    `mode='legacy'` speaks the older handshake, as Claude's apps do today."""
    with _keeping(keep) as kept:
        app = _app(service, caller, kept)
        async with app.router.lifespan_context(app), client_on(app, path, token=_TOKEN, mode=mode) as client:
            yield client


@contextlib.asynccontextmanager
async def running(
    service: Servable, *, caller: Caller = OWNER, keep: Keep | None = None
) -> AsyncGenerator[httpx2.AsyncClient]:
    """A plain web client on the service, running in-process, sending `caller`'s token: for /connections."""
    with _keeping(keep) as kept:
        app = _app(service, caller, kept)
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


def _app(service: Servable, caller: Caller, keep: Keep) -> Starlette:
    if isinstance(service, Service):
        door = Door(
            # The test door lets in only its personal token and never reads the service's name, so
            # no test can tell which name it holds.
            service.name,  # pragma: no mutate
            personal_tokens={_TOKEN: caller},
        )
        return service.app(door=door, keep=keep)
    return service.app()


async def find_problems(service: Servable) -> list[str]:
    """Every rule the service breaks, as a client sees it. Empty when all is well."""
    with _keeping(None) as keep:
        app = _app(service, OWNER, keep)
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
    if answer.status_code == 200 and answer.json() == {'status': 'ok'}:
        return []
    return ['/health must answer {"status": "ok"}']
