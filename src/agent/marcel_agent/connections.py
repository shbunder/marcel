"""The door to the outside world.

Every connection (mail, calendar, ...) lives in a connection service: marcel-conn today, or a
family's own service built with the connection kit (`src/kit`). This module is the only place
that knows such a service exists. The agent just receives a set of tools.

Who is calling travels in each request's header, never through the model: a kit service gets a
note signed for the member and the service (notes.py), marcel-conn the member's own token.

A kit service says more about each tool than plain MCP does, in the tool's `_meta` under
`marcel/`: the question a writing tool asks and the words on its button, and who may have it.
Those are read here, cautiously: whatever is missing or not exactly right counts as "changes
something, asks first". A server that does not describe itself as a kit service is treated as
plain MCP: a tool asks first unless it carries the standard read-only hint.
"""

import functools
import json
import re
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Any

import httpx2
from pydantic_ai import ApprovalRequired, RunContext
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, ToolsetTool

from marcel_agent.agent import MemberDeps
from marcel_agent.family import Role
from marcel_agent.notes import Notes

KIT = 'marcel/kit'
"""Where a kit service describes itself: a key of MCP's `experimental` capability."""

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

    def _is_kit(self) -> bool:
        return KIT in (self.capabilities.experimental or [])

    async def get_tools(self, ctx: RunContext[MemberDeps]) -> dict[str, ToolsetTool[MemberDeps]]:
        """Only the tools this member may have. The others are not offered, so not even found."""
        tools = await super().get_tools(ctx)
        kit = self._is_kit()
        return {
            name: tool for name, tool in tools.items() if declared(tool.tool_def, kit=kit).offered_to(ctx.deps.role)
        }

    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[MemberDeps], tool: ToolsetTool[MemberDeps]
    ) -> Any:
        """Ask the member first, unless the tool only reads, in the tool's own words if it has them."""
        declaration = declared(tool.tool_def, kit=self._is_kit())
        if not declaration.reads and not ctx.tool_call_approved:
            raise ApprovalRequired(metadata=declaration.approval(tool_args))
        # The library reads `ctx` here only for tools with a page of their own (MCP Apps), which no
        # connection service offers yet, so no test can tell it from None. KIT-1b.
        return await super().call_tool(name, tool_args, ctx, tool)  # pragma: no mutate


def connections_toolset(url: str, *, service: str, notes: Notes) -> AbstractToolset[MemberDeps]:
    """Tools from the connection service, opened per turn as the member the turn runs for.

    `service`: the name of the kit service at `url`, or empty for marcel-conn (see `caller`).
    Tools are found by search instead of being listed up front, so the list sent to the model
    stays the same whatever a member has connected.
    """
    connected = _ConnectionService(
        url, id='connections', auth=caller(service=service, notes=notes), tool_error_behavior='failed'
    )
    return connected.defer_loading()


def caller(*, service: str, notes: Notes) -> Callable[[RunContext[MemberDeps]], str | httpx2.Auth]:
    """How each turn tells the connection service who is calling.

    A kit service gets a note signed for the member and for that service, made fresh for every
    request. marcel-conn gets the member's own connections token. Either way it travels in the
    request's header, and the model never sees it.
    """

    def for_the_turn(ctx: RunContext[MemberDeps]) -> str | httpx2.Auth:
        if not service:
            return ctx.deps.connections_token
        return SignedNote(notes, member=ctx.deps.member_id, role=ctx.deps.role, audience=service)

    return for_the_turn


class SignedNote(httpx2.Auth):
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

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        request.headers[_AUTHORIZATION] = f'Bearer {self._sign(now=self._clock())}'
        yield request
