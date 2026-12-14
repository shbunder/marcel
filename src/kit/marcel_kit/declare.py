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
from marcel_kit.kept import Keep
from marcel_kit.signins import Form, OAuth, SignIn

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
    sign_in: str | None = None
    """The parameter the tool is handed the caller's sign-in in, if it takes one."""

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
    name: str = ''
    """What the member calls it, in the app and in "ben has not connected <name> yet"."""
    sign_in: Form | OAuth | None = None
    icon: str | None = None
    """The Apple SF Symbol the app shows for it, such as "calendar". None: the app shows a plain plug."""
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
            arguments = set(inspect.signature(function).parameters) - set(_hidden(function).values())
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
        hidden = _hidden(function)
        if hidden['sign_in'] is not None and not isinstance(self.sign_in, Form):
            problems.append(f'takes a SignIn, but group {self.id!r} declares no form sign-in')
        _refuse(where, problems)
        shape = _shape(function, where)
        self.service._claim(name, starts_loaded=starts_loaded)
        self.tools.append(
            Declared(
                function=function,
                shape=shape,
                title=title or _title(name),
                starts_loaded=starts_loaded,
                caller=hidden['caller'],
                sign_in=hidden['sign_in'],
                **declared,
            )
        )


def _hidden(function: Callable[..., Any]) -> dict[str, str | None]:
    """The parameters the kit fills in, by what they are typed: the caller and their sign-in. The AI sees neither."""
    hints = typing.get_type_hints(function)
    names = inspect.signature(function).parameters

    def typed(kind: type) -> str | None:
        return next((name for name in names if hints.get(name) is kind), None)

    return {'caller': typed(Caller), 'sign_in': typed(SignIn)}


def _sign_in_problems(sign_in: object) -> list[str]:
    if isinstance(sign_in, Form):
        names = [field.name for field in sign_in.fields]
        problems = [] if names else ['a form sign-in needs at least one field']
        for field_ in sign_in.fields:
            problems += rules.field_problems(field_.name, field_.label, field_.help, field_.link, field_.per)
            problems += rules.example_problems(field_.name, field_.example, field_.secret)
        return problems + [
            f'two fields are named {name!r}' for name in sorted({n for n in names if names.count(n) > 1})
        ]
    if isinstance(sign_in, OAuth):
        return rules.https_problems('authorize_url', sign_in.authorize_url) + rules.https_problems(
            'token_url', sign_in.token_url
        )
    return [] if sign_in is None else ['sign_in must be Form(...), OAuth(...) or left out']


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

    def group(  # noqa: PLR0913 -- each argument is a separate, named part of the declaration
        self,
        group_id: str,
        description: str,
        *,
        for_: str,
        main: bool = False,
        opt_in: bool = False,
        name: str | None = None,
        sign_in: Form | OAuth | None = None,
        icon: str | None = None,
    ) -> Group:
        """A group of tools. `for_`: everyone, adults, owner or children-with-permission.

        `name`: what the member calls it, made from the id if left out. `sign_in`: what each member
        signs in with, `Form(...)` or `OAuth(...)`; left out, the group needs no sign-in. `icon`: the
        name of the Apple SF Symbol the app shows for it, such as "calendar"; left out, a plain plug.
        """
        problems = (
            rules.group_id_problems(group_id)
            + rules.one_line_problems('description', description)
            + ([] if name is None else rules.one_line_problems('name', name))
            + rules.audience_problems(for_)
            + rules.icon_problems(icon)
            + _sign_in_problems(sign_in)
        )
        if any(group.id == group_id for group in self.groups):
            problems.append(f'the service already has a group {group_id!r}')
        if main and any(group.main for group in self.groups):
            problems.append('a service has at most one main group')
        _refuse(f'group {group_id!r}', problems)
        group = Group(self, group_id, description, for_, main, opt_in, name or _title(group_id), sign_in, icon=icon)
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

    def app(self, door: Door | None = None, keep: Keep | None = None) -> Starlette:
        """The service as one web app: /mcp, /mcp/<group>, /connections and /health. Hand it to uvicorn.

        `door` decides who may call it. Left out, it is set from the service's environment
        (see caller.py), and without settings no one gets in. `keep` is where the members'
        sign-ins are kept. Left out, it is set from the environment too (see kept.py), and a
        service with a form sign-in does not start without those settings.
        """
        from marcel_kit.app import build_app
        from marcel_kit.caller import door as door_from_environment
        from marcel_kit.kept import keep as keep_from_environment

        if keep is None and any(isinstance(group.sign_in, Form) for group in self.groups):
            keep = keep_from_environment()
        return build_app(self, door or door_from_environment(self.name), keep)
