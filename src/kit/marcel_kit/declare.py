"""How a family declares its tools: connectors, each with its own tools, and `serve` to put them together.

A connector is what a member connects: one audience, one sign-in, a few tools. It is built on its
own, in its own module, and needs no service first. `serve` lists the family's connectors and
checks the rules that span them.

A connector may name a client: how it reaches the outside, as plain Python. The kit builds it for
each call, from the calling member's sign-in, and hands it to any tool that asks for it by its
type. Not every method of a client becomes a tool: a tool is one of the few things a member
would ask for.

A broken declaration is an error the moment it is written (when the module is imported), so a
tool that changes something can never slip through without its question.
"""

import inspect
import typing
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, overload

import anyio
from pydantic import BaseModel
from starlette.applications import Starlette

from marcel_kit import rules
from marcel_kit.caller import Caller, Door
from marcel_kit.kept import Keep
from marcel_kit.signins import Form, OAuth, SignIn

F = typing.TypeVar('F', bound=Callable[..., Any])

READS_ASK_NOTHING = 'only reads, so it takes no ask=, button=, may_stand=, destructive= or idempotent='


class DeclarationError(ValueError):
    """A service, connector or tool that breaks one of the kit's rules. The message says which."""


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
    client: str | None = None
    """The parameter the tool is handed its connector's client in, if it takes one."""

    @property
    def name(self) -> str:
        return self.function.__name__

    @property
    def description(self) -> str:
        return inspect.getdoc(self.function) or ''


class Connector:
    """What a member connects: one audience, one sign-in, its own tools, at most ten.

    `for_`: everyone, adults, owner or children-with-permission. `name`: what the member calls it,
    made from the id if left out. `sign_in`: what each member signs in with, `Form(...)` or
    `OAuth(...)`; left out, it needs no sign-in. `icon`: the name of the Apple SF Symbol the app
    shows for it, such as "calendar"; left out, a plain plug. `client`: a function that builds
    the client the tools reach the outside with, from the member's `SignIn` (or from nothing,
    without a sign-in). Its return type is how a tool asks for it.
    """

    def __init__(  # noqa: PLR0913 -- each argument is a separate, named part of the declaration
        self,
        connector_id: str,
        description: str,
        *,
        for_: str,
        name: str | None = None,
        icon: str | None = None,
        sign_in: Form | OAuth | None = None,
        client: Callable[..., Any] | None = None,
        main: bool = False,
        opt_in: bool = False,
    ) -> None:
        client_type, client_problems = _client(client, sign_in)
        _refuse(
            f'connector {connector_id!r}',
            rules.connector_id_problems(connector_id)
            + rules.one_line_problems('description', description)
            + ([] if name is None else rules.one_line_problems('name', name))
            + rules.audience_problems(for_)
            + rules.icon_problems(icon)
            + _sign_in_problems(sign_in)
            + client_problems,
        )
        self.id = connector_id
        self.description = description
        self.for_ = for_
        self.name = name or _title(connector_id)
        self.icon = icon
        self.sign_in = sign_in
        self.client = client
        self.client_type = client_type
        self.main = main
        self.opt_in = opt_in
        self.tools: list[Declared] = []

    @overload
    def tool(
        self,
        *,
        read_only: Literal[True],
        summary: str,
        title: str | None = None,
        open_world: bool = True,
        starts_loaded: bool = False,
    ) -> Callable[[F], F]: ...

    @overload
    def tool(
        self,
        *,
        read_only: Literal[False],
        summary: str,
        ask: str,
        button: str,
        may_stand: bool = False,
        destructive: bool = True,
        idempotent: bool = False,
        open_world: bool = True,
        title: str | None = None,
    ) -> Callable[[F], F]: ...

    def tool(  # noqa: PLR0913 -- each argument is a separate, named part of the declaration
        self,
        *,
        read_only: bool,
        summary: str,
        ask: str | None = None,
        button: str | None = None,
        may_stand: bool | None = None,
        destructive: bool | None = None,
        idempotent: bool | None = None,
        open_world: bool = True,
        title: str | None = None,
        starts_loaded: bool = False,
    ) -> Callable[[F], F]:
        """A tool. `read_only=True`: it only reads, and runs without asking the member.

        `read_only=False`: it changes something, and Marcel asks the member first, with `ask` and
        `button`. `ask` may use {argument} blanks and [optional parts]. `may_stand`: whether "yes,
        and do not ask again" may be offered; never for sending, deleting, paying or reaching
        outside. `destructive` starts at True, the careful side, as in MCP.

        `open_world`: whether it reaches outside the family (a website, a shop). `starts_loaded`:
        offer a reading tool to the AI from the start; at most one tool in a service may.
        """

        def declare(function: F) -> F:
            where = f'{self.id}.{function.__name__}'
            if read_only:
                given = (ask, button, may_stand, destructive, idempotent)
                _refuse(where, [READS_ASK_NOTHING] if any(value is not None for value in given) else [])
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
            arguments = set(inspect.signature(function).parameters) - set(self._hidden(function).values())
            loaded = ['changes something, and only a reading tool may start loaded'] if starts_loaded else []
            _refuse(where, rules.asks_problems(ask, arguments) + rules.button_problems(button) + loaded)
            self._add(
                function,
                kind='writes',
                summary=summary,
                title=title,
                destructive=destructive is not False,
                idempotent=idempotent is True,
                open_world=open_world,
                asks=ask,
                button=button,
                may_stand=may_stand is True,
            )
            return function

        return declare

    def _add(
        self, function: Callable[..., Any], *, title: str | None, starts_loaded: bool = False, **declared: Any
    ) -> None:
        name = function.__name__
        problems = rules.summary_problems(declared['summary']) + rules.tool_name_problems(name, self.id)
        if not (inspect.getdoc(function) or '').strip():
            problems.append('needs a docstring: it is the description for the AI')
        if len(self.tools) >= rules.MAX_TOOLS_PER_CONNECTOR:
            problems.append(f'connector {self.id!r} may hold at most {rules.MAX_TOOLS_PER_CONNECTOR} tools')
        hidden = self._hidden(function)
        if hidden['sign_in'] is not None and not isinstance(self.sign_in, Form):
            problems.append(f'takes a SignIn, but connector {self.id!r} declares no form sign-in')
        _refuse(f'{self.id}.{name}', problems)
        self.tools.append(
            Declared(
                function=function,
                shape=_shape(function, f'{self.id}.{name}'),
                title=title or _title(name),
                starts_loaded=starts_loaded,
                caller=hidden['caller'],
                sign_in=hidden['sign_in'],
                client=hidden['client'],
                **declared,
            )
        )

    def _hidden(self, function: Callable[..., Any]) -> dict[str, str | None]:
        """The parameters the kit fills in, by their type: the caller, their sign-in, the client. The AI sees none."""
        hints = typing.get_type_hints(function)
        names = inspect.signature(function).parameters

        def typed(kind: type | None) -> str | None:
            return next((name for name in names if kind is not None and hints.get(name) is kind), None)

        return {'caller': typed(Caller), 'sign_in': typed(SignIn), 'client': typed(self.client_type)}

    async def open(self, values: dict[str, str]) -> Any:
        """The client, built for one call from the member's sign-in values. May raise SignInRefused.

        A plain (not async) builder runs in a worker thread, like a plain tool: signing in to the
        outside may take a while, and must not hold up the other members' calls.
        """
        # Only tells the type checker what asking for the client already made sure of: there is one. KIT-10.
        client = typing.cast(Callable[..., Any], self.client)  # pragma: no mutate
        given = () if self.sign_in is None else (SignIn(values),)
        if inspect.iscoroutinefunction(client):
            return await client(*given)
        return await anyio.to_thread.run_sync(client, *given)

    async def check(self, sign_in: SignIn) -> None:
        """The form's check, handed the sign-in, or the client built from it if that is what it asks for."""
        # Only tells the type checker what signing in already made sure of: there is a form. KIT-10.
        form = typing.cast(Form, self.sign_in)  # pragma: no mutate
        if form.check is None:
            return
        # A check's types are read only when there is a client to hand it: some callables have none to read.
        takes_client = self.client_type is not None and self.client_type in typing.get_type_hints(form.check).values()
        checked = form.check(await self.open(dict(sign_in.values)) if takes_client else sign_in)
        if inspect.isawaitable(checked):
            await checked


def _client(client: Callable[..., Any] | None, sign_in: object) -> tuple[type | None, list[str]]:
    """The type a tool asks for the client by, and what is wrong with the client builder, if anything."""
    if client is None:
        return None, []
    made = _made_by(client)
    if made is None:
        return None, [
            'client= needs a return type, so a tool can ask for the client by it '
            '(a lambda has none: write a def, or give the class itself)'
        ]
    parameters = inspect.signature(client).parameters.values()
    takes = sum(parameter.default is inspect.Parameter.empty for parameter in parameters)
    if sign_in is None:
        return made, [] if takes == 0 else ['without a sign-in, client= takes no argument']
    return made, [] if takes == 1 else ["client= takes one argument, the member's SignIn"]


def _made_by(client: Callable[..., Any]) -> type | None:
    """What the builder makes: a class makes itself; a function or method says so in its return type."""
    if inspect.isclass(client):
        return client
    made = typing.get_type_hints(client).get('return')
    if made is typing.Self and inspect.ismethod(client):
        made = client.__self__
    return made if isinstance(made, type) else None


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


def _twice(names: Sequence[str]) -> list[str]:
    return sorted({name for name in names if names.count(name) > 1})


def _across_connectors(connectors: Sequence[Connector]) -> list[str]:
    """Each connector named once, and at most one the main one."""
    problems = [f'two connectors are named {id_!r}' for id_ in _twice([connector.id for connector in connectors])]
    if sum(connector.main for connector in connectors) > 1:
        problems.append('a service has at most one main connector')
    return problems


def _across_tools(tools: Sequence[Declared]) -> list[str]:
    """Each tool named once in the whole service, and at most one that starts loaded."""
    problems = [f'two tools are named {name!r}' for name in _twice([tool.name for tool in tools])]
    loaded = [tool.name for tool in tools if tool.starts_loaded]
    if len(loaded) > 1:
        problems.append(f'only one tool may start loaded, and these do: {", ".join(loaded)}')
    return problems


def _clients_not_built(connectors: Sequence[Connector]) -> list[str]:
    """A tool that asks for another connector's client, which its own connector does not build.

    Its parameter would not be filled in by the kit, so the AI would be asked for it instead.
    """
    clients = [connector.client_type for connector in connectors if connector.client_type is not None]
    return [
        f'{tool.name} asks for {made.__name__}, which connector {connector.id!r} does not build: give it client='
        for connector in connectors
        for tool in connector.tools
        for made in _asked_for(tool.function)
        if made is not connector.client_type and any(made is client for client in clients)
    ]


def _asked_for(function: Callable[..., Any]) -> list[Any]:
    """The types of a tool's parameters (not of its answer)."""
    hints = typing.get_type_hints(function)
    return [hints.get(name) for name in inspect.signature(function).parameters]


@dataclass
class Service:
    """A family's connection service: its connectors and their tools, served as plain MCP. Made by `serve`."""

    name: str
    kit: int
    connectors: list[Connector] = field(default_factory=list)

    def __post_init__(self) -> None:
        _refuse(
            f'service {self.name!r}',
            rules.kit_problems(self.kit)
            + rules.one_line_problems('name', self.name)
            + _across_connectors(self.connectors)
            + _across_tools([tool for connector in self.connectors for tool in connector.tools])
            + _clients_not_built(self.connectors),
        )

    def app(self, door: Door | None = None, keep: Keep | None = None) -> Starlette:
        """The service as one web app: /mcp, /mcp/<connector>, /connections and /health. Hand it to uvicorn.

        `door` decides who may call it. Left out, it is set from the service's environment
        (see caller.py), and without settings no one gets in. `keep` is where the members'
        sign-ins are kept. Left out, it is set from the environment too (see kept.py), and a
        service with a form sign-in does not start without those settings.
        """
        from marcel_kit.app import build_app
        from marcel_kit.caller import door as door_from_environment
        from marcel_kit.kept import keep as keep_from_environment

        if keep is None and any(isinstance(connector.sign_in, Form) for connector in self.connectors):
            keep = keep_from_environment()
        return build_app(self, door or door_from_environment(self.name), keep)


def serve(name: str, *connectors: Connector, kit: int) -> Service:
    """The family's service: its name, its connectors in the order the app lists them, and the kit it is built for.

    Checks the rules that span connectors: each connector and each tool named once, at most one
    main connector, at most one tool that starts loaded. Hand what it returns to `check()` in a
    test, and its `app` to uvicorn.
    """
    return Service(name, kit, list(connectors))
