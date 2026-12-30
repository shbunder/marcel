"""The door to the outside world.

Every connection (mail, calendar, ...) lives in the family's one connection service, built with the
connection kit (`src/kit`, ADR-016). This module is the only place that knows such a service
exists. The agent just receives a set of tools.

Who is calling travels in each request's header, never through the model: the service gets a proof
signed for the member and the service (proofs.py).

The service says more about each tool than plain MCP does, in the tool's `_meta` under `marcel/`: the
question a writing tool asks and the words on its button, and who may have it. Those are read here,
cautiously: whatever is missing or not exactly right counts as "changes something, asks first".

The service is offered to the AI one group at a time (`KitService`): one line per group the member may
have, loaded when the AI asks for it, from a copy of the service's tools read when marcel-agent starts. The copy
is kept on disk too, for a start while the service is out of reach.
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
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2
import mcp.types as mcp_types
from mcp import MCPError
from pydantic import TypeAdapter, ValidationError
from pydantic_ai import ApprovalRequired, RunContext, Tool, ToolFailed, ToolReturn
from pydantic_ai.capabilities import AbstractCapability, Capability, CombinedCapability, DynamicCapability
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ToolCallPart, ToolReturnPart
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, CombinedToolset, FunctionToolset, ToolsetTool, WrapperToolset
from pydantic_ai.toolsets.external import TOOL_SCHEMA_VALIDATOR

from marcel_agent.agent import (
    ASKS_AFTER_OUTSIDE,
    ASKS_BY_ITSELF,
    MARCELS_OWN_TOOLS,
    OFFER_CONNECTION,
    OWN_SOURCE,
    TAKEN_TOOL_NAMES,
    MemberDeps,
)
from marcel_agent.at_the_limit import ASKED, GO_ON, GO_ON_WITH_TASK
from marcel_agent.errors import UNDECLARED
from marcel_agent.family import Role
from marcel_agent.files import write_whole
from marcel_agent.outside import read_outside_this_turn
from marcel_agent.proofs import ISSUER, Proofs
from marcel_agent.questions import QUOTES, Card, declared_card, own_card, written
from marcel_agent.words import ENGLISH, Language, Said

MANY_GROUPS = 15
"""Above this many groups for one member, the AI is shown only their names, and a tool to search them."""

ANSWERS_WITHIN = 5.0
"""Seconds the connection service is given to open a session. One that takes longer counts as not answering."""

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
"""The HTTP statuses the service refuses a caller with."""
# A group id as the kit allows it. Anything else is left out: it names a capability and an address.
_GROUP_ID = re.compile(r'[a-z][a-z0-9_]{0,31}')
_PART = re.compile(r'\[([^\[\]]*)\]')
_BLANK = re.compile(r'\{([^{}]*)\}')


@dataclass(frozen=True)
class Declaration:
    """What marcel-agent believes about one tool: whether it only reads, who may have it, and
    the question and button it asks with, if it declared both. `own_source`: whether it reads only
    the member's own source."""

    reads: bool
    audience: str = 'everyone'
    asks: str | None = None
    button: str | None = None
    own_source: bool = False

    def offered_to(self, role: Role) -> bool:
        return role in _OFFERED_TO[self.audience]

    def approval(self, arguments: dict[str, Any]) -> dict[str, str] | None:
        """What the app is handed with the question: the declared question with its blanks filled
        from the call, and the button. None when there is no declared question to fill."""
        if self.asks is None or self.button is None:
            return None
        question = _filled(self.asks, arguments)
        return None if question is None else {'question': question, 'button': self.button}

    def card(self, arguments: dict[str, Any]) -> Card | None:
        """The card of the declared question, None when there is none to fill."""
        if self.asks is None or self.button is None:
            return None
        return declared_card(self.asks, self.button, arguments)


def declared(tool: ToolDefinition) -> Declaration:
    """Read one tool's declaration, as the family's connection service describes it."""
    read_only = tool.annotations is not None and tool.annotations.read_only is True
    return _declaration(read_only, (tool.metadata or {}).get('meta') or {})


def _declared_now(tool: mcp_types.Tool) -> Declaration:
    """The same, of a tool as the service has just listed it."""
    read_only = tool.annotations is not None and tool.annotations.read_only_hint is True
    return _declaration(read_only, tool.meta or {})


def _no_own_source(tool: mcp_types.Tool) -> bool:
    """Whether the service, as it lists the tool now, says that it reaches outside and not only to the member's own."""
    return _reaches_outside(tool) and not _declared_now(tool).own_source


def _reaches_outside(tool: mcp_types.Tool) -> bool:
    return tool.annotations is not None and tool.annotations.open_world_hint is True


def _declaration(read_only: bool, meta: dict[str, Any]) -> Declaration:
    reads = read_only and _a_whole_reader(meta)
    return Declaration(
        reads=reads,
        audience=_audience(meta.get('marcel/for')),
        asks=_text(meta.get('marcel/asks')),
        button=_text(meta.get('marcel/button')),
        own_source=reads and meta.get('marcel/ownSource') is True,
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
    value. None if a blank outside an optional part has none. What the AI chose stands between quotes, so it
    cannot pass for the connection's own words."""

    def has(name: str) -> bool:
        return arguments.get(name) not in (None, '')

    def part(found: re.Match[str]) -> str:
        return found[1] if all(has(name) for name in _BLANK.findall(found[1])) else ''

    kept = _PART.sub(part, asks)
    if not all(has(name) for name in _BLANK.findall(kept)):
        return None

    def blank(found: re.Match[str]) -> str:
        value = written(arguments[found[1]])
        # The connection's own words may have the quotes already.
        beside = kept[: found.start()][-1:] + kept[found.end() :][:1]
        return value if len(beside) == 2 and all(mark in QUOTES for mark in beside) else f'“{value}”'

    return _BLANK.sub(blank, kept)


def _every_argument(tool: str, arguments: dict[str, Any]) -> str:
    """The question for a call that has none in the connection's own words: the tool's name and everything the AI
    chose, the names of the arguments too, as the AI may add one the tool does not have."""
    chosen = ', '.join(f'“{written(name)}”: “{written(value)}”' for name, value in arguments.items())
    return f'Approve {tool}({chosen})?'


class _ConnectionService(MCPToolset[MemberDeps]):
    """The connection service, as the member of this turn may use it, or one of its groups."""

    def __init__(self, url: str, *, who: str, lists_within: float, **settings: Any) -> None:
        """`who`: what the AI and the log call it. `lists_within`: seconds it is given to list its tools. A tool
        call has CALL_ANSWERS_WITHIN."""
        super().__init__(url, **settings)
        self._who = who
        self.lists_within = lists_within

    async def __aexit__(self, *args: Any) -> bool | None:
        # A session that was never opened has nothing to close. One that hung later has.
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

    async def get_tools(self, ctx: RunContext[MemberDeps]) -> dict[str, ToolsetTool[MemberDeps]]:
        """Only the tools this member may have. The others are not offered, so not even found. Those that call_tool
        asks about are marked so, for the rule on outside content to leave the asking to them (SAFE-1), and so are
        those that read only the member's own source, which that rule does not ask about (MAR-322)."""
        return {
            name: _marked(tool, declared(tool.tool_def))
            for name, tool in (await super().get_tools(ctx)).items()
            if declared(tool.tool_def).offered_to(ctx.deps.role)
        }

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        """The tool's answer. A call that goes wrong once it may have reached the service leaves the turn going:
        the AI is told that nobody knows whether it was done. Marcel never sends it again by itself."""
        self._ask_first(name, tool_args, ctx, declared(tool.tool_def))
        caller = self._caller()
        refusals = caller.refusals
        try:
            async with asyncio.timeout(CALL_ANSWERS_WITHIN):
                # The library reads `ctx` here only for tools with a page of their own (MCP Apps), which no
                # connection service offers yet, so no test can tell it from None. KIT-1b.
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

    def _ask_first(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], declaration: Declaration
    ) -> None:
        """Ask the member, unless the tool only reads or they said yes, in the tool's own words if it has them."""
        if not declaration.reads and not ctx.tool_call_approved:
            raise ApprovalRequired(metadata=_question(declaration, name, tool_args))


def _marked(tool: ToolsetTool[MemberDeps], declaration: Declaration) -> ToolsetTool[MemberDeps]:
    """The tool with what the rule on outside content must know of it."""
    marks = {ASKS_BY_ITSELF: not declaration.reads, OWN_SOURCE: declaration.own_source}
    marked = {**(tool.tool_def.metadata or {}), **marks}
    return dataclasses.replace(tool, tool_def=dataclasses.replace(tool.tool_def, metadata=marked))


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


_NOT_KNOWN = 'so it is not known whether what was asked was done'
"""What every sentence of `not_known_whether_done` says, by which a card tells the member so too (MAR-10)."""


def not_known_whether_done(who: str, reported: str | None) -> str:
    """What the AI is told when a tool call went wrong after it may have reached the service."""
    said = (
        f'The {who} did not answer this call as it should, {_NOT_KNOWN}. '
        'Do not ask for it again on your own: tell the person, who can decide whether to try again.'
    )
    return said if reported is None else f'{said} What was reported: {reported}'


def says_not_known(result: ToolReturnPart) -> bool:
    """Whether this result of a call told the AI that nobody knows whether it was done."""
    return result.outcome == 'failed' and _NOT_KNOWN in str(result.content)


def asked_card(services: Sequence['KitService'], call: ToolCallPart, after_outside: bool) -> Card | None:
    """The card of a call in the conversation that may have been a question to the member, as it was asked; None
    for one that is never asked about. `after_outside`: its turn had read a mail or a page before it (SAFE-1)."""
    name, arguments = call.tool_name, call.args_as_dict()
    if name == GO_ON:
        # Always asked: whether to go on at a message's limit (MAR-226).
        return own_card(name, arguments)
    if name == GO_ON_WITH_TASK:
        return tasks_question(services, arguments)['card']
    # A goal for a helper goes outside, so it is asked about like another look on the web (SAFE-1).
    after_only = name in ASKS_AFTER_OUTSIDE or _for_a_helper(services, name)
    if after_only or name in MARCELS_OWN_TOOLS:
        return own_card(name, arguments) if after_only and after_outside else None
    return _services_card(services, name, arguments, after_outside=after_outside)


def _for_a_helper(services: Sequence['KitService'], name: str) -> bool:
    return any(name == group.helper.tool for service in services for group in service.helpers())


def tasks_question(services: Sequence['KitService'], arguments: dict[str, Any]) -> dict[str, Any]:
    """What the app is handed to ask what a helper's task waits for (MAR-278): the question of the step that asks
    first, exactly as its connection puts it, or whether to go on at the task's limit."""
    step, given = arguments.get('step'), arguments.get('arguments')
    if not isinstance(step, str) or not isinstance(given, dict):
        return {UNDECLARED: ASKED, 'card': own_card(GO_ON, {})}
    declaration = next((found for service in services if (found := service.declaration_of(step))), None)
    return _undeclared(step, given) if declaration is None else _question(declaration, step, given)


def _question(declaration: Declaration, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """The question of this call with the card the app draws (MAR-10), in the tool's own words if it has them, with
    each value the AI chose kept apart."""
    card, approval = declaration.card(arguments), declaration.approval(arguments)
    # One is None exactly when the other is: both fill the same blanks (MAR-278).
    if approval is None or card is None:  # pragma: no mutate
        return _undeclared(name, arguments)
    return {**approval, 'card': card}


def _undeclared(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {UNDECLARED: _every_argument(name, arguments), 'card': own_card(name, arguments)}


def _services_card(
    services: Sequence['KitService'], name: str, arguments: dict[str, Any], *, after_outside: bool
) -> Card | None:
    declaration = next((found for service in services if (found := service.declaration_of(name))), None)
    if declaration is None:
        # A tool the service no longer has; asked about like any it never put in words.
        return own_card(name, arguments)
    if declaration.reads:
        # A read of the member's own source is never asked about (MAR-322); any other read only after outside content.
        return own_card(name, arguments) if after_outside and not declaration.own_source else None
    return declaration.card(arguments) or own_card(name, arguments)


def call_not_sent(who: str) -> str:
    """What the AI is told of a call after one that broke the connection. The next message opens a new one."""
    return (
        f'The connection to the {who} broke earlier, so this call was not sent. '
        'Tell the person, who can try again with their next message.'
    )


def _tell_marcels_own(told: set[str], name: str, who: str) -> None:
    """Logs, once, that a service offers a tool named like one of Marcel's own, which is kept (KIT-8b)."""
    if f'own {name}' in told:
        return
    told.add(f'own {name}')
    _log.warning("%s offers a tool named %s, like one of Marcel's own: that tool is left out.", who, name)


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


class SignedProof(_Caller):
    """Puts a newly signed proof on every request, as its bearer token. A proof lasts a minute and a
    turn can last fifteen, so one proof per turn would not do."""

    def __init__(
        self,
        proofs: Proofs,
        *,
        member: str,
        role: str,
        audience: str,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._sign = functools.partial(proofs.signed, member=member, role=role, audience=audience)
        self._clock = clock

    def _bearer(self) -> str:
        return self._sign(now=self._clock())


# The service, one group at a time.


@dataclass(frozen=True)
class ForHelper:
    """How a group is used whose tools are small steps, for a helper with a goal (MAR-278): the one tool Marcel sees
    in their place and its description, what the helper is told of the steps, and the step that ends a task. `starts`:
    the step that begins a task at a site Marcel names, signed in there, if the group has one (MAR-359)."""

    tool: str
    description: str
    how: str
    ends: str
    starts: str | None = None


@dataclass(frozen=True)
class Group:
    """One group of the service, as the service describes it: its id, its one line for the AI,
    who may have it, and whether it is for a helper."""

    id: str
    description: str | None
    audience: str
    helper: ForHelper | None = None

    def offered_to(self, role: Role) -> bool:
        return role in _OFFERED_TO[self.audience]


@dataclass(frozen=True)
class Copy:
    """What marcel-agent last read of the service: its groups, in its own order, and its tools."""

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


@dataclass(frozen=True)
class _Kept:
    """The copy as it is kept on disk, with the name of the service it is of."""

    service: str
    copy: Copy


_KEPT = TypeAdapter(_Kept)

KIT = 'marcel/kit'
"""Where a kit service describes itself: a key of MCP's `experimental` capability."""


def _group(entry: object) -> Group | None:
    if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not _GROUP_ID.fullmatch(entry['id']):
        return None
    helper = _for_helper(entry['helper']) if 'helper' in entry else None
    if 'helper' in entry and helper is None:
        # Its steps are not for Marcel's own conversation, and how to use them cannot be read.
        return None
    return Group(entry['id'], _text(entry.get('description')), _audience(entry.get('for')), helper)


def _for_helper(said: object) -> ForHelper | None:
    if not isinstance(said, dict):
        return None
    parts = [part for key in ('tool', 'description', 'how', 'ends') if (part := _text(said.get(key))) is not None]
    if len(parts) != len(dataclasses.fields(ForHelper)) - 1 or not _GROUP_ID.fullmatch(parts[0]):
        return None
    starts = said.get('starts')
    return ForHelper(*parts, starts=starts if isinstance(starts, str) and _GROUP_ID.fullmatch(starts) else None)


def _starts_loaded(tool: mcp_types.Tool) -> bool:
    return (tool.meta or {}).get('marcel/startsLoaded') is True


class _Group(_ConnectionService):
    """One group of the service, at the group's own address, built from the copy without connecting.
    The service is opened at the first call."""

    _listed = False
    """Whether it has given its list in this turn. A connection that is gone after that broke later, at a call
    or at a next list; one that never gave a list is a service that does not answer."""

    def __init__(self, url: str, *, service: str, **settings: Any) -> None:
        super().__init__(url, who=f'{service} service', **settings)
        # The list is not kept by the library, so each call is judged by what the service says at that moment
        # (MAR-296). The library only looks whether this is true, so no test can tell False from None. MAR-325.
        self.cache_tools = False  # pragma: no mutate
        self._url = url
        self._service = service

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        # Asked from the copy first: a tool the copy has as writing is not sent to the service at all.
        self._ask_first(name, tool_args, ctx, declared(tool.tool_def))
        try:
            # Opened on its own, so the time for the list does not cut short a service that opens slowly.
            await self._ensure_session()
            if self._listed and not self.client.is_connected():
                raise ToolFailed(call_not_sent(self._who))
            # Asked for before every call. The MCP library needs the list too, to check an answer, and would
            # ask for it after the call, without our limit. Asked for here, a service that hangs on it has not
            # done anything yet.
            listed = await self.list_tools()
            self._listed = True
        except Exception as error:
            if not _by_the_service(error):
                raise
            _log.warning('%s could not be reached at %s', name, self._url, exc_info=error)
            raise ToolFailed(not_answering(self._service)) from error
        # What the service says now decides whether to ask, not the copy: it may have changed since it was read.
        current = next((found for found in listed if found.name == name), None)
        if current is None:
            raise ToolFailed(tool_gone(self._service, name))
        self._ask_first(name, tool_args, ctx, _declared_now(current))
        self._ask_after_outside(current, tool_args, ctx)
        return await super().call_tool(name, tool_args, ctx, tool)

    def _ask_after_outside(
        self, current: mcp_types.Tool, tool_args: dict[str, Any], ctx: RunContext[MemberDeps]
    ) -> None:
        """The rule on outside content went by the copy, which may still call a tool the member's own source when the
        service no longer does (MAR-322). Asked here then, as that rule asks."""
        if _no_own_source(current) and not ctx.tool_call_approved and read_outside_this_turn(ctx.messages):
            raise ApprovalRequired(metadata={UNDECLARED: _every_argument(current.name, tool_args)})


def tool_gone(service: str, name: str) -> str:
    """What the AI is told when the service no longer has the tool it was asked to call."""
    return (
        f'The {service} service no longer offers the tool {name}, so it was not called and nothing was done. '
        'Tell the person.'
    )


def not_answering(service: str) -> str:
    """What the AI is told when the connection service does not answer."""
    return (
        f'The {service} service is not answering, so its tools cannot be used right now. '
        'Nothing was done. Tell the person, and try again later.'
    )


def answering_again(service: str) -> str:
    return f'The {service} service is answering again. Its groups are offered from the next message.'


NOT_ANSWERING_LINE = 'Not answering right now. Load it to try again.'
"""The one line the AI is shown for the service while marcel-agent could not read its tools."""


class KitService:
    """The family's connection service, built with the kit, offered one group at a time.

    The AI is shown one line per group the member may have, in the service's own order, and the
    tools marked to start loaded. It loads a group when it needs it (the library's deferred
    capabilities and its `load_capability` tool); then that group's tools are offered, at the
    group's own address. All of it comes from `copy`, read when marcel-agent starts, so showing
    the AI its tools needs no call to the service, and what is sent stays the same from turn to turn.

    The copy is read again when there is none (the service was down) and when a load finds the
    group's tools changed. A service that does not answer is said to be unavailable, plainly, in
    the answer to the load or the call.

    The copy is also kept on disk. When the service is out of reach from the start, its groups are offered
    from there: a tool the conversation called before is then still known, and a call to it is answered in
    words. An unknown tool would end the turn without an answer (MAR-171). With nothing kept either, whatever the
    AI calls that nobody has is taken for a tool of the service, and answered the same (`_NothingKept`).
    """

    def __init__(
        self,
        url: str,
        *,
        service: str,
        proofs: Proofs,
        kept: Path | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
        answers_within: float = ANSWERS_WITHIN,
    ) -> None:
        """`kept`: the file the copy is kept in. Left out, a restart forgets it.
        `transport`: how the connection screens' requests travel. Left out, over the network."""
        self.url = url.rstrip('/')
        self.service = service
        self._proofs = proofs
        self._transport = transport
        self._answers_within = answers_within
        self.lists_within = LISTS_WITHIN
        self._told: set[str] = set()
        self.copy: Copy | None = None
        self._kept = kept
        self._from_before = self._read_kept()

    def _read_kept(self) -> Copy | None:
        """The copy an earlier start kept, if it is of this service."""
        if self._kept is None or not self._kept.exists():
            return None
        try:
            kept = _KEPT.validate_json(self._kept.read_bytes())
        except (OSError, ValidationError) as error:
            # Only a help for when the service is out of reach: it is made again once the service answers.
            _log.warning('The kept tools in %s could not be read', self._kept, exc_info=error)
            return None
        return kept.copy if kept.service == self.service else None

    def _keep(self, copy: Copy) -> None:
        if self._kept is None:
            return
        try:
            write_whole(self._kept, _KEPT.dump_json(_Kept(self.service, copy)))
        except OSError as error:
            _log.warning('The tools of %s could not be kept in %s', self.service, self._kept, exc_info=error)

    def _latest(self) -> Copy | None:
        """What was read since the start, or else what an earlier start kept."""
        return self.copy or self._from_before

    def declaration_of(self, tool: str) -> Declaration | None:
        """What the service declares of this tool, from the latest copy; None when it has no such tool."""
        latest = self._latest()
        found = next((listed for listed in latest.tools if listed.name == tool), None) if latest else None
        return None if found is None else _declared_now(found)

    def _proof(self, member: str, role: str) -> 'SignedProof':
        return SignedProof(self._proofs, member=member, role=role, audience=self.service)

    def _reader(self, address: str, proof: 'SignedProof') -> _ConnectionService:
        """To read the service's tools with at this address, outside any turn's tools."""
        return _ConnectionService(
            address,
            who=f'{self.service} service',
            auth=proof,
            init_timeout=self._answers_within,
            lists_within=self.lists_within,
        )

    async def refresh(self) -> bool:
        """Read the service's groups and tools at its address for all groups. False if it did not answer;
        the last copy is kept then. Read as the owner, who may have every group; the copy is filtered
        per member."""
        reader = self._reader(self.url, self._proof(ISSUER, 'owner'))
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
        self._keep(self.copy)
        return True

    def capability(self) -> AbstractCapability[MemberDeps]:
        """What the agent is given: built anew for each turn, for the member it runs for."""
        return DynamicCapability(self._for_turn)

    async def _for_turn(self, ctx: RunContext[MemberDeps]) -> AbstractCapability[MemberDeps]:
        if self.copy is None:
            await self.refresh()
        copy = self._latest()
        if copy is None:
            # One line for the whole service, so the AI can say it is unavailable when asked for it.
            line = Capability[MemberDeps](id=self.service, description=NOT_ANSWERING_LINE, defer_loading=True)
            return CombinedCapability([_NothingKept(self), line])
        return self._offered(copy, ctx.deps)

    def _offered(self, copy: Copy, member: MemberDeps) -> AbstractCapability[MemberDeps]:
        """The member's groups, one deferred capability each, and the tools that start loaded."""
        proof = self._proof(member.member_id, member.role)
        groups = [group for group in copy.groups if group.offered_to(member.role) and group.helper is None]
        many = len(groups) > MANY_GROUPS
        for name in self.names() & TAKEN_TOOL_NAMES:
            _tell_marcels_own(self._told, name, f'The connection service {self.service}')

        def own(group: str) -> list[mcp_types.Tool]:
            return [tool for tool in copy.tools_of(group) if tool.name not in TAKEN_TOOL_NAMES]

        first: list[AbstractToolset[MemberDeps]] = [FunctionToolset([_finder(self.service, groups)])] if many else []
        first += [self._toolset(group.id, own(group.id), proof, starting=True) for group in groups]
        deferred = [
            Capability[MemberDeps](
                id=self._id(group.id),
                description=None if many else group.description,
                toolsets=[self._toolset(group.id, own(group.id), proof, starting=False)],
                defer_loading=True,
            )
            for group in groups
        ]
        return CombinedCapability([_Loads(self, first), *deferred])

    def names(self) -> frozenset[str]:
        """The names of every tool in the copy, whoever may have it. Empty while there is no copy."""
        copy = self._latest()
        return frozenset() if copy is None else frozenset(tool.name for tool in copy.tools)

    def _id(self, group: str) -> str:
        """The group's name as the AI sees it: the service's name and the group's, so a group named like one of
        Marcel's own capabilities never clashes."""
        return f'{self.service}/{group}'

    def _toolset(self, group: str, tools: list[mcp_types.Tool], proof: 'SignedProof', *, starting: bool) -> _Group:
        """The group's tools that start loaded, or the others."""
        return self._steps(group, [tool for tool in tools if _starts_loaded(tool) is starting], proof)

    def _steps(self, group: str, tools: list[mcp_types.Tool], proof: 'SignedProof') -> _Group:
        """These tools of the group, at the group's own address."""
        return _Group(
            f'{self.url}/{group}',
            service=self.service,
            auth=proof,
            tools=tools,
            tool_error_behavior='failed',
            init_timeout=self._answers_within,
            lists_within=self.lists_within,
        )

    # The groups for a helper (MAR-278), which are never offered to Marcel's own conversation.

    def helpers(self) -> list['HelpersGroup']:
        """The groups whose steps are for a helper, whoever may have them. One whose tool has a name that is taken is
        left out."""
        copy = self._latest()
        if copy is None:
            return []
        taken = TAKEN_TOOL_NAMES | self.names()
        return [
            HelpersGroup(self, group, group.helper, outside=any(map(_reaches_outside, copy.tools_of(group.id))))
            for group in copy.groups
            if group.helper is not None and group.helper.tool not in taken
        ]

    def steps_of(self, group: 'HelpersGroup', member: MemberDeps) -> AbstractToolset[MemberDeps]:
        """The steps of this group for the member, besides the one that ends a task: that is for Marcel's code."""
        copy = self._latest()
        # The group was read from a copy, so there is one; the [] is for the type (MAR-278).
        tools = copy.tools_of(group.id) if copy else []  # pragma: no mutate
        steps = [tool for tool in tools if tool.name not in (group.helper.ends, group.helper.starts)]
        return self._steps(group.id, steps, self._proof(member.member_id, member.role))

    async def end_task(self, group: 'HelpersGroup', member: MemberDeps) -> None:
        """Ends what the member's last task in this group left open. A service that does not answer ends it itself."""
        address = f'{self.url}/{group.id}'
        reader = self._reader(address, self._proof(member.member_id, member.role))
        try:
            async with asyncio.timeout(CALL_ANSWERS_WITHIN), reader:
                # No arguments and None go out as the same call (MAR-278).
                await reader.direct_call_tool(group.helper.ends, {})  # pragma: no mutate
        except Exception as error:
            _log.warning('A task could not be ended at %s', address, exc_info=error)

    async def start_task(self, group: 'HelpersGroup', member: MemberDeps, site: str) -> str | None:
        """Begin the member's task at a site they keep a sign-in for: the service signs in there, by code, before the
        helper starts (MAR-359). None when it did; else what the AI is told, in the service's fixed words."""
        starts = group.helper.starts
        if starts is None:
            return _NO_SITES
        address = f'{self.url}/{group.id}'
        reader = self._reader(address, self._proof(member.member_id, member.role))
        try:
            async with asyncio.timeout(START_WITHIN), reader:
                result = await reader.direct_call_tool(starts, {'site': site, 'alone': member.unattended})
        except Exception as error:
            # The service's own sentence, such as that the password did not work, comes as the error's text.
            said = str(error).strip()
            _log.info('A task at a site was not started at %s', address)
            return said or _NOT_STARTED
        return None if result is not None else _NOT_STARTED

    async def loaded(self, capability: object, ctx: RunContext[MemberDeps]) -> str | None:
        """Called when the AI loaded a capability. What to tell it instead of the library's words, if anything."""
        if capability == self.service:
            return answering_again(self.service) if await self.refresh() else not_answering(self.service)
        copy = self._latest()
        if copy is None:
            return None
        group = next((group.id for group in copy.groups if self._id(group.id) == capability), None)
        if group is None:
            return None
        address = f'{self.url}/{group}'
        checker = self._reader(address, self._proof(ctx.deps.member_id, ctx.deps.role))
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

    async def screens(
        self,
        path: str,
        *,
        member: str,
        role: str,
        body: bytes | None = None,
        language: Language = ENGLISH,
        wait: float = 0.0,
    ) -> 'Relayed':
        """Ask the service's connection screens at `path` (under /connections) for this member: GET
        without a body, POST with one. The body and the answer are passed on unchanged, and so is
        the answer's status when it is one the kit promises. The member's app token never travels:
        only a proof signed for them. The member's `language` goes along as `Accept-Language`, and
        marcel-agent's own sentences here are in it (MAR-250)."""
        method = 'GET' if body is None else 'POST'
        # Header names are the same in any case (RFC 9110), so a planted change of case changes nothing.
        headers = {**_JSON, 'Accept-Language': language}  # pragma: no mutate
        async with httpx2.AsyncClient(
            auth=self._proof(member, role), transport=self._transport, timeout=wait or SCREENS_WAIT
        ) as client:
            try:
                answer = await client.request(method, f'{self.origin}{path}', content=body, headers=headers)
            except httpx2.HTTPError as error:
                _log.warning('%s did not answer %s %s at %s', self.service, method, path, self.origin, exc_info=error)
                return Relayed.error(503, SCREENS_NOT_ANSWERING.in_(language))
        if answer.status_code not in _PASSED_ON and not _kit_cannot_read(answer):
            _log.warning('%s answered %s %s with %s', self.service, method, path, answer.status_code)
            return Relayed.error(503, SCREENS_CANNOT_USE.in_(language))
        return Relayed(answer.status_code, answer.content)

    async def health(self) -> bytes:
        """What the service says at /health, which answers anyone: no proof is sent. Raises httpx2.HTTPError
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


@dataclass(frozen=True)
class HelpersGroup:
    """A group of this service whose steps are for a helper."""

    service: KitService
    group: Group
    helper: ForHelper
    outside: bool
    """Whether any of its steps reaches outside the family."""

    @property
    def id(self) -> str:
        return self.group.id

    def offered_to(self, member: MemberDeps) -> bool:
        """Whether this member may have it: not what reaches outside, for one with the web switched off (WEB-1)."""
        return self.group.offered_to(member.role) and (member.web or not self.outside)

    def steps(self, member: MemberDeps) -> AbstractToolset[MemberDeps]:
        return self.service.steps_of(self, member)

    async def end(self, member: MemberDeps) -> None:
        await self.service.end_task(self, member)

    async def start(self, member: MemberDeps, site: str) -> str | None:
        return await self.service.start_task(self, member, site)

    async def not_answering(self, ctx: RunContext[MemberDeps]) -> str | None:
        """What to tell the AI when the service does not answer; None when it does. Its tools are read again if they
        changed."""
        return await self.service.loaded(f'{self.service.service}/{self.id}', ctx)


START_WITHIN = 120.0
"""Seconds a sign-in at a kept site may take before the helper starts: it opens pages and waits for the site."""
_NO_SITES = 'This browser keeps no sign-ins, so it cannot be signed in at a site. Leave out the site.'
_NOT_STARTED = 'The sign-in at that site could not be started. Try again later, or leave out the site.'
SCREENS_WAIT = 20.0
"""Seconds the service is given to answer a connection screen. A sign-in may ask an outside service first."""
SCREENS_NOT_ANSWERING = Said(
    'The connection service is not answering right now. Nothing was changed. Try again in a moment.',
    'De verbindingsdienst antwoordt nu niet. Er is niets veranderd. Probeer het zo meteen opnieuw.',
)
SCREENS_CANNOT_USE = Said(
    'The connection service gave an answer Marcel could not use. Nothing is known to have changed. '
    'If it keeps happening, tell whoever looks after the family server.',
    'De verbindingsdienst gaf een antwoord waar Marcel niets mee kan. Voor zover bekend is er niets veranderd. '
    'Blijft het gebeuren, laat het dan weten aan wie Marcel thuis beheert.',
)
_PASSED_ON = frozenset({200, 400, 403, 404, 422})
"""The statuses the kit promises its connection screens answer with, other than 401 and, with a sentence, 500."""


def _kit_cannot_read(answer: httpx2.Response) -> bool:
    """Whether this is the kit saying, in a sentence for the app, that it cannot read its kept sign-ins because
    its key changed. A service that crashed answers 500 as well, but not with such a sentence."""
    if answer.status_code != httpx2.codes.INTERNAL_SERVER_ERROR:
        return False
    try:
        said = json.loads(answer.content)
    except ValueError:
        return False
    return isinstance(said, dict) and isinstance(said.get('error'), str)


SITES_WAIT = 120.0
"""Seconds a screen of the kept sites may take (MAR-359): adding a site opens its pages and signs in there."""
_SET_UP = re.compile(r'[0-9a-f]{32}')
_SITE = re.compile(r'[0-9a-f]{12}')
SET_UP_STEPS = frozenset({'sign-in', 'name', 'code', 'done', 'cancel'})
SITE_STEPS = frozenset({'password', 'code', 'forget'})


def a_sites_path(*, set_up: str | None = None, site: str | None = None, step: str = '') -> bool:
    """Whether the kit could have given this set-up or site its id, and has this step: nothing else is sent on."""
    if set_up is not None:
        return _SET_UP.fullmatch(set_up) is not None and step in SET_UP_STEPS
    return site is not None and _SITE.fullmatch(site) is not None and step in SITE_STEPS


NO_SUCH_CONNECTION = Said('There is no connection with that name.', 'Er is geen verbinding met die naam.')
NO_SUCH_ENTRY = Said('There is no list or entry with that name.', 'Er is geen lijst of item met die naam.')
NO_SUCH_SITE = Said('There is no such site, or it was closed.', 'Die site bestaat niet, of ze werd gesloten.')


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
    """The part of the service that is always there: the tools that start loaded, and a word on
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


class _NothingKept(_Loads):
    """The same while nothing is known of the service's tools: not read since the start, and none kept. The
    conversation may still hold calls to them, and the AI may make one again."""

    def get_wrapper_toolset(self, toolset: AbstractToolset[MemberDeps]) -> AbstractToolset[MemberDeps]:
        return _WithToolsCalledBefore(toolset, self._kit.service)

    async def before_tool_execute(
        self, ctx: RunContext[MemberDeps], *, call: ToolCallPart, tool_def: ToolDefinition, args: dict[str, Any]
    ) -> dict[str, Any]:
        # A group the conversation knows. The library would not know it, and end the turn if the AI insists.
        if tool_def.name == 'load_capability' and args['id'].startswith(f'{self._kit.service}/'):
            raise ToolFailed(not_answering(self._kit.service))
        return args


@dataclass
class _WithToolsCalledBefore(WrapperToolset[MemberDeps]):
    """Marcel's tools, and every tool called in the conversation that is not among them, which answers that the
    service is not answering. The first call of a name the conversation does not hold is refused by the library;
    it is in the conversation from then on."""

    service: str

    async def get_tools(self, ctx: RunContext[MemberDeps]) -> dict[str, ToolsetTool[MemberDeps]]:
        tools = await super().get_tools(ctx)
        called = [
            part.tool_name for message in ctx.messages for part in message.parts if isinstance(part, ToolCallPart)
        ]
        # In the order they were first called, so what the AI is shown stays the same from turn to turn.
        for name in called:
            if name not in tools and name not in TAKEN_TOOL_NAMES:
                tools[name] = _CalledBefore(
                    toolset=self,
                    tool_def=ToolDefinition(name=name, description=not_answering(self.service)),
                    max_retries=ctx.max_retries,
                    args_validator=TOOL_SCHEMA_VALIDATOR,
                )
        return tools

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        if isinstance(tool, _CalledBefore):
            raise ToolFailed(not_answering(self.service))
        return await super().call_tool(name, tool_args, ctx, tool)


class _CalledBefore(ToolsetTool[MemberDeps]):
    """A tool known only from a call in the conversation."""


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


# Offering a connection with a card in the conversation (MAR-8).

CONNECTION_OFFER = 'connection_offer'
"""The kind of card the app shows when Marcel offers one of the member's connections (MAR-8)."""

_CAN_HAVE = frozenset({'on', 'off', 'stopped', 'waiting-for-owner'})
"""The states, as the kit lists them, of a connection the member can have. Not `owner-only` nor `not-for-children`,
and not a state this version does not know: a newer kit's could be one more the member cannot have."""


@dataclass(frozen=True)
class _Offered:
    """One connection the member can have, as their list says it: its id, its name, and its state."""

    id: str
    name: str
    state: str


class OfferConnections(AbstractCapability[MemberDeps]):
    """The tool with which Marcel puts a card in the conversation to switch on one of the member's connections.

    The card names the connection, and its Connect button opens the app's own sign-in for it: the card asks for
    nothing, and the AI never sees a sign-in. marcel-agent offers only a connection the member can have, as the
    family's connection service lists it for them at that moment (`GET /connections` with their proof); anything else
    is refused, and no card is shown. The card goes to the app as an AG-UI activity with the tool's result, written by
    the server, as a job's line is (JOB-3): never sent to the model.
    """

    def __init__(self, services: Sequence[KitService]) -> None:
        super().__init__()
        # A fixed id, so its tool is described the same way every turn and the prompt cache holds.
        self.id = OFFER_CONNECTION
        self._services = tuple(services)

    async def prepare_tools(self, ctx: RunContext[MemberDeps], tool_defs: list[ToolDefinition]) -> list[ToolDefinition]:
        """A job running on its own is not offered it: nobody is there to tap Connect, and its results are not in the
        member's conversation."""
        if not ctx.deps.unattended:
            return tool_defs
        return [tool for tool in tool_defs if tool.name != OFFER_CONNECTION]

    def get_toolset(self) -> FunctionToolset[MemberDeps]:
        services = self._services

        async def offer_connection(ctx: RunContext[MemberDeps], connection: str) -> ToolReturn:
            """Put a card under your words with which the person can switch on one of their connections (their mail,
            calendar or another the family's connection service has) themselves. Use it when what they ask needs a
            connection that is not on yet, or has stopped, and they want it.

            The card names the connection. Its Connect button opens the app's own sign-in, where the person signs in
            themselves: never ask them for a password, key or code yourself.

            Args:
                connection: The connection's id: the name of its group without the service's name, as `mail` for a
                    group named `family/mail`.
            """
            listed = await _members_connections(services, ctx.deps)
            found = next((offered for offered in listed if offered.id == connection), None)
            if found is None:
                can = ', '.join(f'`{offered.id}`' for offered in listed) or 'none'
                raise ToolFailed(
                    f'{connection} is not a connection this person can have. No card was shown. '
                    f'The connections they can have: {can}.'
                )
            card = {
                'type': 'ACTIVITY_SNAPSHOT',
                'messageId': f'{ctx.tool_call_id}-offer',
                'activityType': CONNECTION_OFFER,
                'content': {'connection': found.id, 'name': found.name, 'text': f'Offered to connect {found.name}.'},
            }
            return ToolReturn(_offered_line(found), metadata=card)

        return FunctionToolset([Tool(offer_connection)])


def _offered_line(offered: _Offered) -> str:
    now = f'{offered.name} is already on.' if offered.state == 'on' else f'{offered.name} is {offered.state} now.'
    return (
        f'A card to connect {offered.name} is shown under your words. {now} With its Connect button the person signs '
        'in themselves, in the app: never ask them for a password, key or code yourself, and never repeat one they '
        'give you.'
    )


async def _members_connections(services: Sequence[KitService], member: MemberDeps) -> list[_Offered]:
    """The connections the member can have, from each service's list for them. A list that cannot be read offers
    none; a service that does not answer is said to the AI."""
    listed: list[_Offered] = []
    for service in services:
        relayed = await service.screens('/connections', member=member.member_id, role=member.role)
        if relayed.status == SERVICE_UNAVAILABLE:
            raise ToolFailed(f'{not_answering(service.service)} No card was shown.')
        if relayed.status == httpx2.codes.OK:
            listed += _can_have(relayed.content)
    return listed


SERVICE_UNAVAILABLE = 503
"""The status marcel-agent gives a connection screen the service did not answer, or not in a way it could use."""


def _can_have(content: bytes) -> list[_Offered]:
    """Read cautiously: an entry that is not exactly as the kit writes it is left out."""
    try:
        said = json.loads(content)
    except ValueError:
        return []
    entries = said.get('connections') if isinstance(said, dict) else None
    return [
        _Offered(entry['id'], entry['name'], entry['state'])
        for entry in (entries if isinstance(entries, list) else [])
        if isinstance(entry, dict)
        and all(isinstance(entry.get(key), str) for key in ('id', 'name', 'state'))
        and entry['state'] in _CAN_HAVE
    ]
