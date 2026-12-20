"""The door to the outside world.

Every connection (mail, calendar, ...) lives in a connection service: a family's own service built
with the connection kit (`src/kit`), or an older gateway such as the first Harry. This module is the only place
that knows such a service exists. The agent just receives a set of tools.

Who is calling travels in each request's header, never through the model: a kit service gets a
note signed for the member and the service (notes.py), a gateway the member's own token.

A kit service says more about each tool than plain MCP does, in the tool's `_meta` under
`marcel/`: the question a writing tool asks and the words on its button, and who may have it.
Those are read here, cautiously: whatever is missing or not exactly right counts as "changes
something, asks first". A server that does not describe itself as a kit service is treated as
plain MCP: a tool asks first unless it carries the standard read-only hint.

A kit service is offered to the AI one group at a time (`KitService`): one line per group the
member may have, loaded when the AI asks for it, from a copy of the service's tools read when
marcel-agent starts. A gateway, which has no groups, is offered through the library's tool search.

Several services can be used at once (KIT-8): kit services, and at most one gateway such as
the first Harry. A tool name two of them share is offered once: a kit service's before the gateway's,
and the kit service listed first before the others.
"""

import asyncio
import dataclasses
import functools
import json
import logging
import re
import time
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from typing import Any, Self
from urllib.parse import urlsplit

import httpx2
import mcp.types as mcp_types
from mcp import MCPError
from pydantic import ValidationError
from pydantic_ai import ApprovalRequired, RunContext, ToolFailed
from pydantic_ai.capabilities import AbstractCapability, Capability, CombinedCapability, DynamicCapability
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import InstructionPart, ToolCallPart
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, CombinedToolset, FunctionToolset, ToolsetTool

from marcel_agent.agent import TAKEN_TOOL_NAMES, MemberDeps
from marcel_agent.family import Role
from marcel_agent.notes import ISSUER, Notes

KIT = 'marcel/kit'
"""Where a kit service describes itself: a key of MCP's `experimental` capability."""

MANY_GROUPS = 15
"""Above this many groups for one member, the AI is shown only their names, and a tool to search them."""

ANSWERS_WITHIN = 5.0
"""Seconds a connection service is given to open a session. One that takes longer counts as not answering."""

LISTS_WITHIN = 5.0
"""Seconds an open session is given to list the service's tools. One that takes longer counts as not
answering. A tool call has its own limit, CALL_ANSWERS_WITHIN."""

CALL_ANSWERS_WITHIN = 60.0
"""Seconds a tool call is given to be answered once the service has taken it. One that takes longer counts
as not answering, and the AI is told nobody knows whether it was done (MAR-170). Without this, a service that
stops in the middle of a call holds the whole turn until the library's five minutes or the turn's own limit."""

_log = logging.getLogger(__name__)

_ADULTS: frozenset[Role] = frozenset({'owner', 'parent', 'member'})
# Who may have the tools of a group, by what the group is for. Every role today is an adult.
# When ADR-014 adds a child role, it goes into `everyone` only. `children-with-permission` is
# for adults alone until a parent's permission exists.
_OFFERED_TO: dict[str, frozenset[Role]] = {
    'everyone': _ADULTS,
    'adults': _ADULTS,
    'children-with-permission': _ADULTS,
    'owner': frozenset({'owner'}),
}
_READER_KEYS = ('marcel/summary', 'marcel/group')
_WRITER_KEYS = ('marcel/asks', 'marcel/button', 'marcel/mayStand')

# Header names ignore letter case, so a change of case is the same header to every reader. KIT-2.
_AUTHORIZATION = 'Authorization'  # pragma: no mutate
# The same for the connection screens' body, sent as JSON. KIT-4b.
_JSON = {'Content-Type': 'application/json'}  # pragma: no mutate
_TOKEN_REFUSED = frozenset({401, 403})
"""The HTTP statuses a service refuses a caller with."""
# A group id as the kit allows it. Anything else is left out: it names a capability and an address.
_GROUP_ID = re.compile(r'[a-z][a-z0-9_]{0,31}')
_PART = re.compile(r'\[([^\[\]]*)\]')
_BLANK = re.compile(r'\{([^{}]*)\}')


@dataclass(frozen=True)
class Declaration:
    """What marcel-agent believes about one tool: whether it only reads, who may have it, and
    the question and button it asks with, if it declared both."""

    reads: bool
    audience: str = 'everyone'
    asks: str | None = None
    button: str | None = None

    def offered_to(self, role: Role) -> bool:
        return role in _OFFERED_TO[self.audience]

    def approval(self, arguments: dict[str, Any]) -> dict[str, str] | None:
        """What the app is handed with the question: the declared question with its blanks filled
        from the call, and the button. None when there is no declared question to fill."""
        if self.asks is None or self.button is None:
            return None
        question = _filled(self.asks, arguments)
        return None if question is None else {'question': question, 'button': self.button}


def declared(tool: ToolDefinition, *, kit: bool) -> Declaration:
    """Read one tool's declaration. `kit`: whether its server described itself as a kit service."""
    read_only = tool.annotations is not None and tool.annotations.read_only is True
    if not kit:
        return Declaration(reads=read_only)
    meta = (tool.metadata or {}).get('meta') or {}
    return Declaration(
        reads=read_only and _a_whole_reader(meta),
        audience=_audience(meta.get('marcel/for')),
        asks=_text(meta.get('marcel/asks')),
        button=_text(meta.get('marcel/button')),
    )


def _audience(declared_for: object) -> str:
    """Who the tool's group is for. Anything not exactly one of the kit's words: the owner alone."""
    return declared_for if isinstance(declared_for, str) and declared_for in _OFFERED_TO else 'owner'


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _a_whole_reader(meta: dict[str, Any]) -> bool:
    """A reading tool's declaration, exactly as the kit writes it, and nothing of a writing tool's."""
    return (
        all(isinstance(meta.get(key), str) for key in _READER_KEYS)
        and meta.get('marcel/for') in _OFFERED_TO
        and type(meta.get('marcel/startsLoaded')) is bool
        and not any(key in meta for key in _WRITER_KEYS)
    )


def _filled(asks: str, arguments: dict[str, Any]) -> str | None:
    """The question with its {blanks} filled. An [optional part] stays only if all its blanks have a
    value. None if a blank outside an optional part has none."""

    def has(name: str) -> bool:
        return arguments.get(name) not in (None, '')

    def part(found: re.Match[str]) -> str:
        return found[1] if all(has(name) for name in _BLANK.findall(found[1])) else ''

    kept = _PART.sub(part, asks)
    if not all(has(name) for name in _BLANK.findall(kept)):
        return None
    return _BLANK.sub(lambda found: _written(arguments[found[1]]), kept)


def _written(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, separators=(',', ':'))


class _ConnectionService(MCPToolset[MemberDeps]):
    """One connection service, as the member of this turn may use it."""

    def __init__(self, url: str, *, who: str, lists_within: float, **settings: Any) -> None:
        """`who`: what the AI and the log call it. `lists_within`: seconds it is given to list its tools. A tool
        call has CALL_ANSWERS_WITHIN."""
        super().__init__(url, **settings)
        self._who = who
        self.lists_within = lists_within

    async def __aexit__(self, *args: Any) -> bool | None:
        # A gateway that was never reached has nothing to close. One that hung later has.
        if not self.is_running:
            return None
        try:
            return await super().__aexit__(*args)
        except Exception as error:
            # A connection that broke earlier is reported again here. The turn has no more need of it.
            if not _by_the_service(error):
                raise
            _log.warning('The session of the %s broke before it was closed', self._who, exc_info=error)
            return None

    async def list_tools(self) -> list[mcp_types.Tool]:
        """The service's tools. Raises TimeoutError when they do not come in time."""
        async with asyncio.timeout(self.lists_within):
            return await super().list_tools()

    def _is_kit(self) -> bool:
        return KIT in (self.capabilities.experimental or [])

    async def get_tools(self, ctx: RunContext[MemberDeps]) -> dict[str, ToolsetTool[MemberDeps]]:
        """Only the tools this member may have. The others are not offered, so not even found."""
        return self._offered(await super().get_tools(ctx), ctx)

    def _offered(
        self, tools: dict[str, ToolsetTool[MemberDeps]], ctx: RunContext[MemberDeps]
    ) -> dict[str, ToolsetTool[MemberDeps]]:
        kit = self._is_kit()
        return {
            name: tool for name, tool in tools.items() if declared(tool.tool_def, kit=kit).offered_to(ctx.deps.role)
        }

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        """The tool's answer. A call that goes wrong once it may have reached the service leaves the turn going:
        the AI is told that nobody knows whether it was done. Marcel never sends it again by itself."""
        self._ask_first(tool_args, ctx, tool)
        if not self.client.is_connected():
            raise ToolFailed(call_not_sent(self._who))
        caller = self._caller()
        refusals = caller.refusals
        try:
            # The library reads `ctx` here only for tools with a page of their own (MCP Apps), which no
            # connection service offers yet, so no test can tell it from None. KIT-1b.
            async with asyncio.timeout(CALL_ANSWERS_WITHIN):
                return await super().call_tool(name, tool_args, ctx, tool)  # pragma: no mutate
        except Exception as error:
            if not _by_the_service(error):
                raise
            _log.warning('The call of %s went wrong at the %s', name, self._who, exc_info=error)
            # Not even an error the service itself answers with says for sure that the tool had done nothing.
            reported = CALLER_REFUSED if caller.refusals > refusals else _reported(error)
            raise ToolFailed(not_known_whether_done(self._who, reported)) from error

    def _caller(self) -> '_Caller':
        """Who is calling, as it goes with every request of this turn."""
        auth = self.client.transport.auth
        assert isinstance(auth, _Caller)
        return auth

    def _ask_first(self, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]) -> None:
        """Ask the member, unless the tool only reads or they said yes, in the tool's own words if it has them."""
        declaration = declared(tool.tool_def, kit=self._is_kit())
        if not declaration.reads and not ctx.tool_call_approved:
            raise ApprovalRequired(metadata=declaration.approval(tool_args))


def connections_toolset(
    url: str,
    *,
    kits: Sequence['KitService'] = (),
    answers_within: float = ANSWERS_WITHIN,
    lists_within: float = LISTS_WITHIN,
) -> AbstractToolset[MemberDeps]:
    """Tools from a gateway, opened per turn with the member's own connections token.

    Tools are found by search instead of being listed up front, so the list sent to the model
    stays the same whatever a member has connected.

    `kits`: the kit services used beside it. A tool named like one of theirs is theirs: the
    gateway's is not offered.
    """
    connected = _Gateway(
        url,
        kits=kits,
        id='connections',
        auth=lambda ctx: MembersToken(members_token(ctx)),
        tool_error_behavior='failed',
        init_timeout=answers_within,
        lists_within=lists_within,
    )
    return connected.defer_loading()


class _Gateway(_ConnectionService):
    """A gateway such as the first Harry, as one turn uses it. One that goes wrong while it opens its session
    or lists its tools, in whatever way, is told to the AI as not answering, and the turn goes on: the tools it
    gave this member the last time it answered stay offered, and a call to one is answered in words (MAR-170).
    One that refuses the member's token still ends the turn, and so does a fault in our own code."""

    def __init__(self, url: str, *, kits: Sequence['KitService'], **settings: Any) -> None:
        super().__init__(url, who=f'connection service at {url}', **settings)
        self._url = url
        self._kits = tuple(kits)
        # None would read as "up" just the same. KIT-8.
        self._down = False  # pragma: no mutate
        # Shared by every turn's copy of this gateway, so each clash is logged once.
        self._told: set[str] = set()
        # Shared by every turn's copy too, and kept per member: a gateway gives each member's own token its own list,
        # so the tools it gave a member the last time it answered, each with who may have it (MAR-170). Kept as read
        # then, since a gateway not reached has nothing to ask. A member it never answered has none (MAR-171).
        self._listing: dict[str, dict[str, tuple[ToolsetTool[MemberDeps], Declaration]]] = {}

    async def __aenter__(self) -> Self:
        try:
            return await super().__aenter__()
        except Exception as error:
            if self._caller().refused or not _by_the_service(error):
                raise
            _log.warning('The gateway at %s could not be reached', self._url, exc_info=error)
            self._down = True
            return self

    async def get_instructions(self, ctx: RunContext[MemberDeps]) -> InstructionPart:
        """Under the gateway's own key, an empty block while it answers and one sentence while it
        does not. A change is added to the conversation as a line; what was sent before stays."""
        said = gateway_not_answering(self._url) if self._down else ''
        return InstructionPart(said, on_change='append')

    async def list_tools(self) -> list[mcp_types.Tool]:
        """The gateway's tools. Nothing when it goes wrong, which the AI is then told."""
        try:
            return await super().list_tools()
        except Exception as error:
            if self._caller().refused or not _by_the_service(error):
                raise
            _log.warning(
                'The gateway at %s opened a session but did not give its list of tools', self._url, exc_info=error
            )
            # The library lists the tools before it asks for the instructions, so the AI is told at once.
            self._down = True
            return []

    async def get_tools(self, ctx: RunContext[MemberDeps]) -> dict[str, ToolsetTool[MemberDeps]]:
        held = _held_by(self._kits)
        if self._down:
            return self._remembered(ctx, held)
        everything = await MCPToolset.get_tools(self, ctx)
        self._remember(ctx.deps.member_id, everything)
        tools = self._offered(everything, ctx)
        for name in tools.keys() & held.keys():
            _tell_clash(self._told, 'offer a tool', name, kept=held[name], left_out=f'the gateway at {self._url}')
        for name in tools.keys() & TAKEN_TOOL_NAMES:
            _tell_marcels_own(self._told, name, f'The gateway at {self._url}')
        return {name: tool for name, tool in tools.items() if name not in held and name not in TAKEN_TOOL_NAMES}

    def _remember(self, member: str, everything: dict[str, ToolsetTool[MemberDeps]]) -> None:
        """Keeps what the gateway gave this member this time, each tool with who may have it, for when it does not
        answer."""
        kit = self._is_kit()
        self._listing[member] = {name: (tool, declared(tool.tool_def, kit=kit)) for name, tool in everything.items()}

    def _remembered(self, ctx: RunContext[MemberDeps], held: dict[str, str]) -> dict[str, ToolsetTool[MemberDeps]]:
        """The tools it gave this member the last time it answered stay offered, so a call to one is answered in
        words and not as an unknown tool, which ends the turn (MAR-170). Filtered by the role now. Never answered
        to this member: none are offered."""
        return {
            name: tool
            for name, (tool, declaration) in self._listing.get(ctx.deps.member_id, {}).items()
            if declaration.offered_to(ctx.deps.role) and name not in held and name not in TAKEN_TOOL_NAMES
        }

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        if self._down:
            # Not sent: this turn found the gateway not answering when it began, so nothing was done (MAR-170).
            raise ToolFailed(gateway_not_answering(self._url))
        return await super().call_tool(name, tool_args, ctx, tool)


_SERVICES_OWN = (httpx2.HTTPError, TimeoutError, MCPError, ValidationError)
"""What the library raises for a service that goes wrong: its connection fails or breaks, it takes too long, it
answers with an error, or with something that is not what was asked for."""
_SAID_OF_THE_SERVICE = (
    'Unsupported protocol version from the server',
    'Reached auto-pagination limit',
    'has an output schema but did not return structured content',
    'Invalid structured content returned by tool',
    'Invalid schema for tool',
)
"""More such faults, which the library raises as a plain RuntimeError: only its words tell them from others. The last
three are of a tool that answered, and so may have done its work, but not with what it promised, or promised
something that cannot be read."""


def _by_the_service(error: BaseException | None) -> bool:
    """Whether an error of the library comes from the service, not from a fault in our own code. The library
    may wrap the error that says so in a RuntimeError, a time-out in two."""
    while error is not None:
        if isinstance(error, _SERVICES_OWN) or any(words in str(error) for words in _SAID_OF_THE_SERVICE):
            return True
        error = error.__cause__
    return False


def _reported(error: BaseException | None) -> str | None:
    """What was reported of a call that went wrong, if it can help the AI: the error the service answered with, or
    the library put in the place of its answer. What the library says of an answer it cannot read is for developers."""
    while error is not None and not isinstance(error, MCPError):
        error = error.__cause__
    return None if error is None or error.code == mcp_types.PARSE_ERROR else error.message


CALLER_REFUSED = 'the service refused the sign-in it was called with'


def not_known_whether_done(who: str, reported: str | None) -> str:
    """What the AI is told when a tool call went wrong after it may have reached the service."""
    said = (
        f'The {who} did not answer this call as it should, so it is not known whether what was asked was done. '
        'Do not ask for it again on your own: tell the person, who can decide whether to try again.'
    )
    return said if reported is None else f'{said} What was reported: {reported}'


def call_not_sent(who: str) -> str:
    """What the AI is told of a call after one that broke the connection. The next message opens a new one."""
    return (
        f'The connection to the {who} broke earlier, so this call was not sent. '
        'Tell the person, who can try again with their next message.'
    )


def gateway_not_answering(url: str) -> str:
    """What the AI is told when a gateway does not answer."""
    return (
        f'The connection service at {url} is not answering, so the tools it gives cannot be '
        'found or used right now. Tell the person if they ask for something it does.'
    )


def _held_by(kits: Sequence['KitService']) -> dict[str, str]:
    """Each tool name these kit services hold, by the first of them to hold it."""
    held: dict[str, str] = {}
    for kit in kits:
        for name in kit.names():
            held.setdefault(name, kit.service)
    return held


def _tell_marcels_own(told: set[str], name: str, who: str) -> None:
    """Logs, once, that a service offers a tool named like one of Marcel's own, which is kept (KIT-8b)."""
    if f'own {name}' in told:
        return
    told.add(f'own {name}')
    _log.warning("%s offers a tool named %s, like one of Marcel's own: that tool is left out.", who, name)


def _tell_clash(told: set[str], what: str, name: str, *, kept: str, left_out: str) -> None:
    """Logs, once, that two services offer something by the same name, and which one's is used."""
    if f'{what} {name}' in told:
        return
    told.add(f'{what} {name}')
    _log.warning('Two connection services %s named %s: it is taken from %s, not from %s.', what, name, kept, left_out)


def members_token(ctx: RunContext[MemberDeps]) -> str:
    """How each turn tells a gateway who is calling: in the request's header, never through the model."""
    return ctx.deps.connections_token


class _Caller(httpx2.Auth):
    """Says with every request who is calling, and counts how often the service refused them. To the library
    that is an error like any other."""

    refusals = 0

    @property
    def refused(self) -> bool:
        return self.refusals > 0

    def _bearer(self) -> str:
        raise NotImplementedError

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        request.headers[_AUTHORIZATION] = f'Bearer {self._bearer()}'
        response = yield request
        if response.status_code in _TOKEN_REFUSED:
            self.refusals += 1


class MembersToken(_Caller):
    """Puts the member's own token on every request to a gateway."""

    def __init__(self, token: str) -> None:
        self._token = token

    def _bearer(self) -> str:
        return self._token


class SignedNote(_Caller):
    """Puts a newly signed note on every request, as its bearer token. A note lasts a minute and a
    turn can last fifteen, so one note per turn would not do."""

    def __init__(
        self,
        notes: Notes,
        *,
        member: str,
        role: str,
        audience: str,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._sign = functools.partial(notes.signed, member=member, role=role, audience=audience)
        self._clock = clock

    def _bearer(self) -> str:
        return self._sign(now=self._clock())


# A kit service, one group at a time.


@dataclass(frozen=True)
class Group:
    """One group of a kit service, as the service describes it: its id, its one line for the AI,
    and who may have it."""

    id: str
    description: str | None
    audience: str

    def offered_to(self, role: Role) -> bool:
        return role in _OFFERED_TO[self.audience]


@dataclass(frozen=True)
class Copy:
    """What marcel-agent last read of a kit service: its groups, in its own order, and its tools."""

    groups: tuple[Group, ...]
    tools: tuple[mcp_types.Tool, ...]

    @classmethod
    def of(cls, experimental: object, tools: Sequence[mcp_types.Tool]) -> 'Copy':
        """Read cautiously from what the service sent. A group that is not exactly as the kit writes
        it is left out, and so is a second group with the same id."""
        described = experimental.get(KIT) if isinstance(experimental, dict) else None
        listed = described.get('groups') if isinstance(described, dict) else None
        groups: dict[str, Group] = {}
        for entry in listed if isinstance(listed, list) else []:
            group = _group(entry)
            if group is not None:
                groups.setdefault(group.id, group)
        return cls(tuple(groups.values()), tuple(tools))

    def tools_of(self, group: str) -> list[mcp_types.Tool]:
        return [tool for tool in self.tools if (tool.meta or {}).get('marcel/group') == group]


def _group(entry: object) -> Group | None:
    if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not _GROUP_ID.fullmatch(entry['id']):
        return None
    return Group(id=entry['id'], description=_text(entry.get('description')), audience=_audience(entry.get('for')))


def _starts_loaded(tool: mcp_types.Tool) -> bool:
    return (tool.meta or {}).get('marcel/startsLoaded') is True


class _Group(_ConnectionService):
    """One group of a kit service, at the group's own address, built from the copy without connecting.
    The service is opened at the first call."""

    def __init__(self, url: str, *, service: str, **settings: Any) -> None:
        super().__init__(url, who=f'{service} service', **settings)
        self._url = url
        self._service = service

    def _is_kit(self) -> bool:
        return True

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        self._ask_first(tool_args, ctx, tool)
        try:
            # Opened on its own, so the time for the list does not cut short a service that opens slowly.
            await self._ensure_session()
            # The MCP library needs the list once per session, to check an answer, and would ask for it after
            # the call, without our limit. Asked for here, a service that hangs on it has not done anything yet.
            await self.list_tools()
        except Exception as error:
            if not _by_the_service(error):
                raise
            _log.warning('%s could not be reached at %s', name, self._url, exc_info=error)
            raise ToolFailed(not_answering(self._service)) from error
        return await super().call_tool(name, tool_args, ctx, tool)


def not_answering(service: str) -> str:
    """What the AI is told when a kit service does not answer."""
    return (
        f'The {service} service is not answering, so its tools cannot be used right now. '
        'Nothing was done. Tell the person, and try again later.'
    )


def answering_again(service: str) -> str:
    return f'The {service} service is answering again. Its groups are offered from the next message.'


NOT_ANSWERING_LINE = 'Not answering right now. Load it to try again.'
"""The one line the AI is shown for a kit service whose tools marcel-agent could not read."""


class KitService:
    """A family's connection service built with the kit, offered one group at a time.

    The AI is shown one line per group the member may have, in the service's own order, and the
    tools marked to start loaded. It loads a group when it needs it (the library's deferred
    capabilities and its `load_capability` tool); then that group's tools are offered, at the
    group's own address. All of it comes from `copy`, read when marcel-agent starts, so showing
    the AI its tools needs no call to the service, and what is sent stays the same from turn to turn.

    The copy is read again when there is none (the service was down) and when a load finds the
    group's tools changed. A service that does not answer is said to be unavailable, plainly, in
    the answer to the load or the call.
    """

    def __init__(
        self,
        url: str,
        *,
        service: str,
        notes: Notes,
        transport: httpx2.AsyncBaseTransport | None = None,
        earlier: Sequence['KitService'] = (),
        answers_within: float = ANSWERS_WITHIN,
    ) -> None:
        """`transport`: how the connection screens' requests travel. Left out, over the network."""
        self.url = url.rstrip('/')
        self.service = service
        self._notes = notes
        self._transport = transport
        self._answers_within = answers_within
        self.lists_within = LISTS_WITHIN
        # The kit services listed before this one. A tool named like one of theirs is theirs.
        self._earlier = tuple(earlier)
        self._told: set[str] = set()
        self.copy: Copy | None = None

    def names(self) -> frozenset[str]:
        """The names of every tool in the copy, whoever may have it. Empty while there is no copy."""
        return frozenset() if self.copy is None else frozenset(tool.name for tool in self.copy.tools)

    def _note(self, member: str, role: str) -> 'SignedNote':
        return SignedNote(self._notes, member=member, role=role, audience=self.service)

    def _reader(self, address: str, note: 'SignedNote') -> _ConnectionService:
        """To read the service's tools with at this address, outside any turn's tools."""
        return _ConnectionService(
            address,
            who=f'{self.service} service',
            auth=note,
            init_timeout=self._answers_within,
            lists_within=self.lists_within,
        )

    async def refresh(self) -> bool:
        """Read the service's groups and tools at its address for all groups. False if it did not answer;
        the last copy is kept then. Read as the owner, who may have every group; the copy is filtered
        per member."""
        reader = self._reader(self.url, self._note(ISSUER, 'owner'))
        try:
            async with reader:
                # The library types this as possibly missing; it is set once the session is open,
                # which entering it ensures.
                described = reader.client.server_capabilities.experimental  # pyrefly: ignore[missing-attribute]
                tools = await reader.list_tools()
        except Exception as error:  # Whatever went wrong, Marcel answers without this service's tools.
            _log.warning('The tools of %s could not be read at %s', self.service, self.url, exc_info=error)
            return False
        self.copy = Copy.of(described, tools)
        return True

    def capability(self) -> AbstractCapability[MemberDeps]:
        """What the agent is given: built anew for each turn, for the member it runs for."""
        return DynamicCapability(self._for_turn)

    async def _for_turn(self, ctx: RunContext[MemberDeps]) -> AbstractCapability[MemberDeps]:
        if self.copy is None:
            await self.refresh()
        if self.copy is None:
            # One line for the whole service, so the AI can say it is unavailable when asked for it.
            line = Capability[MemberDeps](id=self.service, description=NOT_ANSWERING_LINE, defer_loading=True)
            return CombinedCapability([_Loads(self), line])
        return self._offered(self.copy, ctx.deps)

    def _offered(self, copy: Copy, member: MemberDeps) -> AbstractCapability[MemberDeps]:
        """The member's groups, one deferred capability each, and the tools that start loaded."""
        note = self._note(member.member_id, member.role)
        groups = [group for group in copy.groups if group.offered_to(member.role)]
        many = len(groups) > MANY_GROUPS
        held = _held_by(self._earlier)
        for name in self.names() & held.keys():
            _tell_clash(self._told, 'offer a tool', name, kept=held[name], left_out=self.service)
        for name in self.names() & TAKEN_TOOL_NAMES:
            _tell_marcels_own(self._told, name, f'The connection service {self.service}')

        def own(group: str) -> list[mcp_types.Tool]:
            return [
                tool for tool in copy.tools_of(group) if tool.name not in held and tool.name not in TAKEN_TOOL_NAMES
            ]

        first: list[AbstractToolset[MemberDeps]] = [FunctionToolset([_finder(self.service, groups)])] if many else []
        first += [self._toolset(group.id, own(group.id), note, starting=True) for group in groups]
        deferred = [
            Capability[MemberDeps](
                id=self._id(group.id),
                description=None if many else group.description,
                toolsets=[self._toolset(group.id, own(group.id), note, starting=False)],
                defer_loading=True,
            )
            for group in groups
        ]
        return CombinedCapability([_Loads(self, first), *deferred])

    def _id(self, group: str) -> str:
        """The group's name as the AI sees it: the service's name and the group's, so two services
        (or a group named like one of Marcel's own capabilities) never clash."""
        return f'{self.service}/{group}'

    def _toolset(self, group: str, tools: list[mcp_types.Tool], note: 'SignedNote', *, starting: bool) -> _Group:
        """The group's tools that start loaded, or the others, at the group's own address."""
        return _Group(
            f'{self.url}/{group}',
            service=self.service,
            auth=note,
            tools=[tool for tool in tools if _starts_loaded(tool) is starting],
            tool_error_behavior='failed',
            init_timeout=self._answers_within,
            lists_within=self.lists_within,
        )

    async def loaded(self, capability: object, ctx: RunContext[MemberDeps]) -> str | None:
        """Called when the AI loaded a capability. What to tell it instead of the library's words, if anything."""
        if capability == self.service:
            return answering_again(self.service) if await self.refresh() else not_answering(self.service)
        copy = self.copy
        if copy is None:
            return None
        group = next((group.id for group in copy.groups if self._id(group.id) == capability), None)
        if group is None:
            return None
        address = f'{self.url}/{group}'
        checker = self._reader(address, self._note(ctx.deps.member_id, ctx.deps.role))
        try:
            async with checker:
                listed = await checker.list_tools()
        except Exception as error:  # Whatever went wrong, the AI is told the service is not answering.
            _log.warning('The tools of %s could not be read at %s', capability, address, exc_info=error)
            return not_answering(self.service)
        if listed != copy.tools_of(group):
            await self.refresh()
        return None

    # The app's connection screens, relayed. Plain web requests, never tools: the model sees none of it.

    async def screens(self, path: str, *, member: str, role: str, body: bytes | None = None) -> 'Relayed':
        """Ask the service's connection screens at `path` (under /connections) for this member: GET
        without a body, POST with one. The body and the answer are passed on unchanged, and so is
        the answer's status when it is one the kit promises. The member's app token never travels:
        only a note signed for them."""
        method = 'GET' if body is None else 'POST'
        async with httpx2.AsyncClient(
            auth=self._note(member, role), transport=self._transport, timeout=SCREENS_WAIT
        ) as client:
            try:
                answer = await client.request(method, f'{self.origin}{path}', content=body, headers=_JSON)
            except httpx2.HTTPError as error:
                _log.warning('%s did not answer %s %s at %s', self.service, method, path, self.origin, exc_info=error)
                return Relayed.error(503, SCREENS_NOT_ANSWERING)
        if answer.status_code not in _PASSED_ON:
            _log.warning('%s answered %s %s with %s', self.service, method, path, answer.status_code)
            return Relayed.error(503, SCREENS_CANNOT_USE)
        return Relayed(answer.status_code, answer.content)

    async def connections(self, *, member: str, role: str) -> list[dict[str, Any]] | None:
        """The member's connections as the service lists them. None if it gave no list Marcel can read."""
        relayed = await self.screens('/connections', member=member, role=role)
        if relayed.status != 200:
            return None
        listed = _connections_in(relayed.content)
        if listed is None:
            _log.warning('%s answered GET /connections with a list Marcel could not read', self.service)
        return listed

    async def health(self) -> bytes:
        """What the service says at /health, which answers anyone: no note is sent. Raises httpx2.HTTPError
        when it does not answer, or not with a 200."""
        async with httpx2.AsyncClient(transport=self._transport, timeout=SCREENS_WAIT) as client:
            answer = await client.get(f'{self.origin}/health')
            return answer.raise_for_status().content

    @property
    def origin(self) -> str:
        """Where the connection screens are: the scheme, host and port of the service's MCP
        address, which the kit serves both from."""
        address = urlsplit(self.url)
        return f'{address.scheme}://{address.netloc}'


SCREENS_WAIT = 20.0
"""Seconds the service is given to answer a connection screen. A sign-in may ask an outside service first."""
SCREENS_NOT_ANSWERING = 'The connection service is not answering right now. Nothing was changed. Try again in a moment.'
SCREENS_CANNOT_USE = (
    'The connection service gave an answer Marcel could not use. Nothing is known to have changed. '
    'If it keeps happening, tell whoever looks after the family server.'
)
_PASSED_ON = frozenset({200, 400, 403, 404, 422})
"""The statuses the kit promises its connection screens answer with, other than 401."""


NO_SUCH_CONNECTION = 'There is no connection with that name.'
NO_SUCH_ENTRY = 'There is no list or entry with that name.'


class ConnectionScreens:
    """The app's connection screens, over every kit service of the family.

    With one service, its answers are passed on unchanged. With several, their lists are merged in
    the order the services are listed, each connection saying which service it belongs to, and a
    sign-in or switch-off goes to the service that lists that connection. A connection listed by
    two services is the first one's.
    """

    def __init__(self, services: Sequence[KitService]) -> None:
        self._services = tuple(services)
        self._told: set[str] = set()

    async def listed(self, *, member: str, role: str) -> 'Relayed':
        if len(self._services) == 1:
            return await self._services[0].screens('/connections', member=member, role=role)
        merged: dict[str, dict[str, Any]] = {}
        silent: list[str] = []
        for kit, listed in await self._lists(member, role):
            if listed is None:
                silent.append(kit.service)
            for entry in listed or []:
                if entry['id'] in merged:
                    kept = merged[entry['id']]['service']
                    _tell_clash(self._told, 'list a connection', entry['id'], kept=kept, left_out=kit.service)
                else:
                    merged[entry['id']] = {**entry, 'service': kit.service}
        if len(silent) == len(self._services):
            return Relayed.error(503, SCREENS_NOT_ANSWERING)
        answer: dict[str, Any] = {'connections': list(merged.values())}
        if silent:
            answer['notAnswering'] = silent
        return Relayed(200, json.dumps(answer).encode())

    async def changed(self, connection: str, action: str, *, member: str, role: str, body: bytes) -> 'Relayed':
        """Sign in to, switch off or change a list of `connection` (an id the kit could give) for the member.

        `action` is the rest of the path: `sign-in`, `switch-off`, or `lists/<list>/entries[/<entry>/...]`.
        """
        path = f'/connections/{connection}/{action}'
        if len(self._services) == 1:
            return await self._services[0].screens(path, member=member, role=role, body=body)
        lists = await self._lists(member, role)
        for kit, listed in lists:
            if any(entry['id'] == connection for entry in listed or []):
                return await kit.screens(path, member=member, role=role, body=body)
        if any(listed is None for _, listed in lists):
            # It may be the silent service's: say that rather than that there is no such connection.
            return Relayed.error(503, SCREENS_NOT_ANSWERING)
        return Relayed.error(404, NO_SUCH_CONNECTION)

    async def _lists(self, member: str, role: str) -> list[tuple[KitService, list[dict[str, Any]] | None]]:
        """Every service's list for the member, asked at once, in the services' order."""

        async def of(kit: KitService) -> tuple[KitService, list[dict[str, Any]] | None]:
            return kit, await kit.connections(member=member, role=role)

        return await asyncio.gather(*(of(kit) for kit in self._services))


def _connections_in(content: bytes) -> list[dict[str, Any]] | None:
    """The connections in a service's answer, if it is `{"connections": [...]}` with an id for each."""
    try:
        answer = json.loads(content)
    except ValueError:
        return None
    listed = answer.get('connections') if isinstance(answer, dict) else None
    whole = isinstance(listed, list) and all(
        isinstance(entry, dict) and isinstance(entry.get('id'), str) for entry in listed
    )
    return listed if whole else None


@dataclass(frozen=True)
class Relayed:
    """An answer for the app: its status, and JSON as it is to be sent."""

    status: int
    content: bytes

    @classmethod
    def error(cls, status: int, sentence: str) -> 'Relayed':
        return cls(status, json.dumps({'error': sentence}).encode())


def a_connection_id(wanted: str) -> bool:
    """Whether the kit could have given a connection this id. Nothing else is sent on, so no path
    trick reaches the service."""
    return _GROUP_ID.fullmatch(wanted) is not None


_ENTRY_ID = re.compile(r'[a-z0-9]{1,64}')
"""Wide enough for every entry id the kit gives (a short hex), and nothing that could change the path."""


def a_list_and_entry(listed: str, entry: str | None = None) -> bool:
    """Whether the kit could have given a list this id (the same rule as a connection's), and an entry this one."""
    return a_connection_id(listed) and (entry is None or _ENTRY_ID.fullmatch(entry) is not None)


class _Loads(AbstractCapability[MemberDeps]):
    """The part of a kit service that is always there: the tools that start loaded, and a word on
    every load of one of its groups."""

    def __init__(self, kit: KitService, toolsets: Sequence[AbstractToolset[MemberDeps]] = ()) -> None:
        # A fixed id, so its tools are described the same way every turn. A group id has no dot.
        super().__init__()
        self.id = f'{kit.service}.always'
        self._kit = kit
        self._toolsets = list(toolsets)

    def get_toolset(self) -> AbstractToolset[MemberDeps]:
        return CombinedToolset(self._toolsets)

    async def after_tool_execute(
        self,
        ctx: RunContext[MemberDeps],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: dict[str, Any],
        result: Any,
    ) -> Any:
        if tool_def.name != 'load_capability':
            return result
        said = await self._kit.loaded(args.get('id'), ctx)
        if said is None:
            return result
        # The library's answer also says which tools the load revealed; that part is kept.
        return dataclasses.replace(result, return_value={'message': said})


def _finder(service: str, groups: Sequence[Group]) -> Callable[[str], list[dict[str, str | None]]]:
    def find_groups(words: str) -> list[dict[str, str | None]]:
        """Find the groups you can load whose name or description holds any of these words. Empty: all of them."""
        wanted = words.lower().split()
        return [
            {'id': f'{service}/{group.id}', 'description': group.description}
            for group in groups
            if not wanted or any(word in f'{group.id} {group.description or ""}'.lower() for word in wanted)
        ]

    return find_groups
