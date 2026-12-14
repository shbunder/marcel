"""How a family declares its tools: a service, its groups, and two decorators, reads and writes.

A broken declaration is an error the moment it is written (when the service module is imported),
so a tool that changes something can never slip through without its question.
"""

import inspect
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel
from starlette.applications import Starlette

from marcel_kit import rules
from marcel_kit.caller import Caller, Door

F = typing.TypeVar('F', bound=Callable[..., Any])


class DeclarationError(ValueError):
    """A service, group or tool that breaks one of the kit's rules. The message says which."""


def _refuse(where: str, problems: list[str]) -> None:
    if problems:
        raise DeclarationError(f'{where}: ' + '; '.join(problems))


@dataclass(frozen=True)
class Declared:
    """One tool, as declared. What travels in MCP is built from this (see app.py)."""

    function: Callable[..., Any]
    kind: Literal['reads', 'writes']
    summary: str
    title: str
    shape: type
    destructive: bool
    idempotent: bool
    open_world: bool
    starts_loaded: bool = False
    asks: str | None = None
    button: str | None = None
    may_stand: bool = False
    caller: str | None = None
    """The parameter the tool is handed its caller in, if it takes one."""

    @property
    def name(self) -> str:
        return self.function.__name__

    @property
    def description(self) -> str:
        return inspect.getdoc(self.function) or ''


@dataclass
class Group:
    """Tools that belong together, at most ten. A member, or Claude, adds a group at a time."""

    service: 'Service'
    id: str
    description: str
    for_: str
    main: bool = False
    opt_in: bool = False
    tools: list[Declared] = field(default_factory=list)

    def reads(
        self, summary: str, *, title: str | None = None, open_world: bool = True, starts_loaded: bool = False
    ) -> Callable[[F], F]:
        """A tool that only reads. It runs without asking the member.

        `open_world`: whether it reaches outside the family (a website, a shop). `starts_loaded`:
        offer it to the AI from the start; at most one tool in a service may.
        """

        def declare(function: F) -> F:
            self._add(
                function,
                kind='reads',
                summary=summary,
                title=title,
                destructive=False,
                idempotent=True,
                open_world=open_world,
                starts_loaded=starts_loaded,
            )
            return function

        return declare

    def writes(  # noqa: PLR0913 -- each argument is a separate, named part of the declaration
        self,
        summary: str,
        *,
        asks: str | None = None,
        button: str | None = None,
        may_stand: bool = False,
        destructive: bool = True,
        idempotent: bool = False,
        open_world: bool = True,
        title: str | None = None,
    ) -> Callable[[F], F]:
        """A tool that changes something. Marcel asks the member first, with `asks` and `button`.

        `asks` may use {argument} blanks and [optional parts]. `may_stand`: whether "yes, and do
        not ask again" may be offered; never for sending, deleting, paying or reaching outside.
        `destructive` starts at True, the careful side, as in MCP.
        """

        def declare(function: F) -> F:
            arguments = set(inspect.signature(function).parameters) - {_caller_parameter(function)}
            _refuse(
                f'{self.id}.{function.__name__}',
                rules.asks_problems(asks, arguments) + rules.button_problems(button),
            )
            self._add(
                function,
                kind='writes',
                summary=summary,
                title=title,
                destructive=destructive,
                idempotent=idempotent,
                open_world=open_world,
                asks=asks,
                button=button,
                may_stand=may_stand,
            )
            return function

        return declare

    def _add(
        self, function: Callable[..., Any], *, title: str | None, starts_loaded: bool = False, **declared: Any
    ) -> None:
        name = function.__name__
        where = f'{self.id}.{name}'
        problems = rules.summary_problems(declared['summary']) + rules.tool_name_problems(name, self.id)
        if not (inspect.getdoc(function) or '').strip():
            problems.append('needs a docstring: it is the description for the AI')
        if len(self.tools) >= rules.MAX_TOOLS_PER_GROUP:
            problems.append(f'group {self.id!r} may hold at most {rules.MAX_TOOLS_PER_GROUP} tools')
        _refuse(where, problems)
        shape = _shape(function, where)
        self.service._claim(name, starts_loaded=starts_loaded)
        self.tools.append(
            Declared(
                function=function,
                shape=shape,
                title=title or _title(name),
                caller=_caller_parameter(function),
                starts_loaded=starts_loaded,
                **declared,
            )
        )


def _caller_parameter(function: Callable[..., Any]) -> str | None:
    """The name of the parameter typed `Caller`, if the tool takes one: the kit fills it in."""
    hints = typing.get_type_hints(function)
    return next((name for name in inspect.signature(function).parameters if hints.get(name) is Caller), None)


def _shape(function: Callable[..., Any], where: str) -> type:
    """The declared shape of the answer: a TypedDict or a pydantic model."""
    shape = typing.get_type_hints(function).get('return')
    if isinstance(shape, type) and (typing.is_typeddict(shape) or issubclass(shape, BaseModel)):
        return shape
    raise DeclarationError(f'{where}: its return type must be a typed shape (a TypedDict or a pydantic model)')


def _title(name: str) -> str:
    return name.replace('_', ' ').capitalize()


class Service:
    """A family's connection service: its groups and their tools, served as plain MCP."""

    def __init__(self, name: str, kit: int) -> None:
        _refuse(f'service {name!r}', rules.kit_problems(kit) + rules.one_line_problems('name', name))
        self.name = name
        self.kit = kit
        self.groups: list[Group] = []
        self._names: set[str] = set()
        self._starts_loaded: str | None = None

    def group(self, group_id: str, description: str, *, for_: str, main: bool = False, opt_in: bool = False) -> Group:
        """A group of tools. `for_`: everyone, adults, owner or children-with-permission."""
        problems = (
            rules.group_id_problems(group_id)
            + rules.one_line_problems('description', description)
            + rules.audience_problems(for_)
        )
        if any(group.id == group_id for group in self.groups):
            problems.append(f'the service already has a group {group_id!r}')
        if main and any(group.main for group in self.groups):
            problems.append('a service has at most one main group')
        _refuse(f'group {group_id!r}', problems)
        group = Group(self, group_id, description, for_, main, opt_in)
        self.groups.append(group)
        return group

    def _claim(self, name: str, *, starts_loaded: bool) -> None:
        if name in self._names:
            raise DeclarationError(f'{name}: the service already has a tool {name!r}')
        if starts_loaded and self._starts_loaded is not None:
            raise DeclarationError(f'{name}: only one tool may start loaded, and {self._starts_loaded} already does')
        self._names.add(name)
        if starts_loaded:
            self._starts_loaded = name

    def app(self, door: 'Door | None' = None) -> Starlette:
        """The service as one web app: /mcp, /mcp/<group> and /health. Hand it to uvicorn.

        `door` decides who may call it. Left out, it is set from the service's environment
        (see caller.py), and without settings no one gets in.
        """
        from marcel_kit.app import build_app
        from marcel_kit.caller import door as from_environment

        return build_app(self, door or from_environment(self.name))
