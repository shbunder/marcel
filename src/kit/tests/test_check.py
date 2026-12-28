"""The check anyone can run on a service. It looks only at what a real client receives.

To prove it reads the wire and not the declaration, most cases here serve a hand-built MCP
server (plain FastMCP, no kit) whose tools break exactly one rule each.
"""

import contextlib
from collections.abc import AsyncGenerator
from typing import Any, TypedDict

import mcp.types as mt
import pytest
from fastmcp import FastMCP
from fastmcp.tools import FunctionTool, Tool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from marcel_kit import Service
from marcel_kit.testing import ServiceCheckError, check, find_problems

pytestmark = pytest.mark.anyio


class Answer(TypedDict):
    ok: bool


CONNECTOR = {'id': 'media', 'description': 'Films', 'for': 'everyone', 'main': True, 'optIn': False}

READER: dict[str, Any] = {
    'name': 'media_search',
    'title': 'Media search',
    'description': 'Find a film.',
    'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False},
    'meta': {
        'marcel/summary': 'I look up films',
        'marcel/group': 'media',
        'marcel/for': 'everyone',
        'marcel/startsLoaded': False,
    },
    'typed': True,
}

WRITER: dict[str, Any] = {
    'name': 'media_request',
    'title': 'Media request',
    'description': 'Ask for a film.',
    'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': False, 'openWorldHint': False},
    'meta': {
        'marcel/summary': 'I ask for a film',
        'marcel/group': 'media',
        'marcel/for': 'everyone',
        'marcel/startsLoaded': False,
        'marcel/asks': 'Request {title}?',
        'marcel/button': 'Request',
        'marcel/mayStand': False,
    },
    'typed': True,
}


def built(spec: dict[str, Any]) -> Tool:
    if spec['typed']:

        def typed(title: str) -> Answer:
            return {'ok': True}

        function: Any = typed
    else:

        def untyped(title: str) -> str:
            return 'ok'

        function = untyped
    annotations = spec.get('annotations')
    tool = Tool.from_function(
        function,
        name=spec['name'],
        title=spec['title'],
        description=spec.get('description'),
        annotations=None if annotations is None else mt.ToolAnnotations.model_validate(annotations),
        meta=spec.get('meta'),
        output_schema=None if not spec['typed'] else Tool.from_function(function).output_schema,
    )
    if spec.get('bare_input'):
        tool.parameters = {'type': 'object'}
    if spec.get('meta') is None:
        return WithoutMeta(**{name: getattr(tool, name) for name in type(tool).model_fields})
    return tool


class WithoutMeta(FunctionTool):
    """A tool as a server not built on FastMCP sends it: no _meta at all, not even FastMCP's own."""

    def get_meta(self) -> dict[str, Any] | None:  # pyrefly: ignore[bad-override] -- None is what leaves _meta out
        return None


class HandBuilt:
    """Something with an app(), like a Service, serving exactly the tools and description given."""

    def __init__(
        self,
        tools: list[dict[str, Any]],
        groups: list[dict[str, Any]] | None,
        kit: Any = 1,
        *,
        says_groups: bool = True,
    ) -> None:
        self.tools, self.groups, self.kit, self.says_groups = tools, groups, kit, says_groups

    def server(self, groups: list[dict[str, Any]] | None, group: str | None) -> FastMCP:
        about: dict[str, Any] = {'kit': self.kit, 'groups': groups} if self.says_groups else {'kit': self.kit}
        described = {} if groups is None else {'marcel/kit': about}
        server = FastMCP('hand-built', experimental_capabilities=described)
        for spec in self.tools:
            if group is None or (spec.get('meta') or {}).get('marcel/group') == group:
                server.add_tool(built(spec))
        return server

    def app(self) -> Starlette:
        apps = {'/mcp': self.server(self.groups, None).http_app(path='/mcp')}
        for group in self.groups or []:
            path = f'/mcp/{group["id"]}'
            apps[path] = self.server([group], group['id']).http_app(path=path)

        @contextlib.asynccontextmanager
        async def lifespan(app: Starlette) -> AsyncGenerator[None]:
            # A real service's start-up may use the app it is handed, so the check must hand it over.
            app.state.started = True
            async with contextlib.AsyncExitStack() as stack:
                for sub in apps.values():
                    await stack.enter_async_context(sub.router.lifespan_context(sub))
                yield

        async def health(_: Request) -> JSONResponse:
            return JSONResponse({'status': 'ok'})

        routes = [Route('/health', health), *(Route(path, sub) for path, sub in apps.items())]
        return Starlette(routes=routes, lifespan=lifespan)


def changed(spec: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """A copy of a good tool with some fields replaced; `meta__x` replaces one _meta key, None removes it."""
    copy = {**spec, 'meta': dict(spec['meta']), 'annotations': dict(spec['annotations'])}
    for key, value in changes.items():
        place, _, inner = key.partition('__')
        target = copy if not inner else copy[place]
        name = inner.replace('_', '/', 1) if place == 'meta' else (inner or key)
        if value is None:
            target.pop(name, None)
        else:
            target[name] = value
    return copy


async def test_the_example_service_passes_every_check(service: Service) -> None:
    assert await find_problems(service) == []


def test_check_can_be_called_from_an_ordinary_test_and_passes_quietly(service: Service) -> None:
    check(service)


VOICE = 'summary must start with "I ", in Marcel\'s voice'


def test_check_fails_with_every_problem_listed() -> None:
    broken = HandBuilt(
        [changed(READER, meta__marcel_summary='looks up films', annotations__openWorldHint=None)], [CONNECTOR]
    )

    with pytest.raises(ServiceCheckError) as failed:
        check(broken)

    assert str(failed.value) == (
        "The service breaks the kit's rules:\n"
        '- media_search: needs openWorldHint as true or false\n'
        f'- media_search: {VOICE}'
    )


async def test_a_hand_built_server_that_follows_every_rule_passes() -> None:
    assert await find_problems(HandBuilt([READER, WRITER], [CONNECTOR])) == []


@pytest.mark.parametrize(
    ('tool', 'expected'),
    [
        (changed(READER, meta__marcel_summary='looks up films'), VOICE),
        (changed(READER, meta__marcel_summary='I ' + 'x' * 159), 'summary must be at most 160 characters, it has 161'),
        (changed(READER, meta__marcel_summary='I look up\nfilms'), 'summary must be one line that is not empty'),
        (changed(READER, meta__marcel_summary=None), 'needs a marcel/summary'),
        (changed(READER, description=''), 'needs a description for the AI'),
        (changed(READER, description=None), 'needs a description for the AI'),
        (changed(READER, typed=False), 'needs an outputSchema: the shape of its answer'),
        (changed(READER, name='search'), "tool name 'search' must be media_<verb>: lowercase letters, digits and _"),
        (changed(READER, meta__marcel_group='films'), "names connector 'films', which the service does not describe"),
        (changed(READER, meta__marcel_group=None), 'needs marcel/group'),
        (changed(READER, meta__marcel_for='adults'), "says for 'adults', but its connector is for 'everyone'"),
        (changed(READER, meta__marcel_startsLoaded='true'), 'needs marcel/startsLoaded as true or false'),
        (changed(READER, annotations__openWorldHint=None), 'needs openWorldHint as true or false'),
        (changed(READER, annotations__destructiveHint=True), 'only reads, so destructiveHint must be false'),
        (
            changed(READER, meta__marcel_asks='Look up {title}?'),
            'only reads, so it must not carry marcel/asks, marcel/button or marcel/mayStand',
        ),
        (changed(READER, meta__marcel_ownSource='true'), 'needs marcel/ownSource as true or false'),
        (
            changed(WRITER, meta__marcel_ownSource=True),
            "changes something, and only a reading tool may be the member's own source",
        ),
        (changed(WRITER, meta__marcel_asks=None), 'changes something, so it needs marcel/asks'),
        (changed(WRITER, meta__marcel_button=None), 'changes something, so it needs marcel/button'),
        (changed(WRITER, meta__marcel_mayStand=None), 'needs marcel/mayStand as true or false'),
        (changed(WRITER, meta__marcel_mayStand='no'), 'needs marcel/mayStand as true or false'),
        (
            changed(WRITER, meta__marcel_asks='Request {name}?'),
            "ask: {name} is not one of this tool's arguments (title)",
        ),
        (changed(WRITER, meta__marcel_asks='R' * 201), 'ask must be at most 200 characters, it has 201'),
        (changed(WRITER, meta__marcel_button='No'), "button 'No' must say yes: not a negation"),
        (changed(WRITER, meta__marcel_button='Yes please request it'), 'button must be at most 3 words'),
        (
            changed(WRITER, meta__marcel_startsLoaded=True),
            'changes something, and only a reading tool may start loaded',
        ),
    ],
)
async def test_a_tool_that_breaks_one_rule_is_named_with_the_rule(tool: dict[str, Any], expected: str) -> None:
    assert await find_problems(HandBuilt([tool], [CONNECTOR])) == [f'{tool["name"]}: {expected}']


async def test_a_reading_tool_may_say_whether_it_is_the_members_own_source() -> None:
    for said in (True, False):
        assert await find_problems(HandBuilt([changed(READER, meta__marcel_ownSource=said)], [CONNECTOR])) == []


async def test_a_tool_that_carries_nothing_but_its_name_is_named_with_everything_it_lacks() -> None:
    bare = {**WRITER, 'meta': None, 'annotations': None, 'description': None}

    problems = await find_problems(HandBuilt([bare], [CONNECTOR]))

    assert problems == [
        f'media_request: {problem}'
        for problem in [
            'needs readOnlyHint as true or false',
            'needs destructiveHint as true or false',
            'needs idempotentHint as true or false',
            'needs openWorldHint as true or false',
            'needs a description for the AI',
            'needs a marcel/summary',
            'needs marcel/startsLoaded as true or false',
            'needs marcel/group',
            'changes something, so it needs marcel/asks',
            'changes something, so it needs marcel/button',
            'needs marcel/mayStand as true or false',
        ]
    ]


async def test_a_writing_tool_whose_input_lists_no_properties_has_no_arguments_for_its_blanks() -> None:
    fine = {**changed(WRITER, meta__marcel_asks='Request it?'), 'bare_input': True}
    blank = {**changed(WRITER, meta__marcel_asks='Request {title}?'), 'bare_input': True}

    assert await find_problems(HandBuilt([fine], [CONNECTOR])) == []
    assert await find_problems(HandBuilt([blank], [CONNECTOR])) == [
        "media_request: ask: {title} is not one of this tool's arguments ()"
    ]


async def test_at_most_one_tool_in_a_service_starts_loaded() -> None:
    first = changed(READER, meta__marcel_startsLoaded=True)
    second = changed(READER, name='media_list', meta__marcel_startsLoaded=True)

    problems = await find_problems(HandBuilt([first, second], [CONNECTOR]))

    assert problems == ['only one tool may start loaded, and these do: media_search, media_list']


async def test_a_connector_with_more_than_ten_tools_is_named() -> None:
    tools = [changed(READER, name=f'media_tool{number}') for number in range(11)]

    assert await find_problems(HandBuilt(tools, [CONNECTOR])) == [
        "connector 'media' may hold at most 10 tools, it has 11"
    ]


async def test_ten_tools_in_a_connector_are_fine() -> None:
    tools = [changed(READER, name=f'media_tool{number}') for number in range(10)]

    assert await find_problems(HandBuilt(tools, [CONNECTOR])) == []


async def test_a_server_that_does_not_describe_itself_is_named() -> None:
    assert await find_problems(HandBuilt([READER], None)) == [
        '/mcp: the service does not describe itself: no marcel/kit in its experimental capability'
    ]


async def test_a_server_that_describes_no_connectors_has_tools_in_connectors_it_does_not_describe() -> None:
    problems = await find_problems(HandBuilt([READER], [], says_groups=False))

    assert problems == ["media_search: names connector 'media', which the service does not describe"]


@pytest.mark.parametrize('kit', [2, True, '1'])
async def test_a_server_built_for_another_kit_version_is_named(kit: object) -> None:
    problems = await find_problems(HandBuilt([READER], [CONNECTOR], kit=kit))

    assert problems == [f'built for kit {kit}, and this kit speaks kit 1']


EVERYONE = 'everyone, adults, owner, children-with-permission'


@pytest.mark.parametrize(
    ('connector', 'expected'),
    [
        (
            {**CONNECTOR, 'id': 'Media'},
            "connector 'Media': connector id 'Media' must be lowercase letters, digits and _, "
            'start with a letter, at most 32 long',
        ),
        ({**CONNECTOR, 'for': 'kids'}, f"connector 'media': for 'kids' must be one of {EVERYONE}"),
        (
            {**CONNECTOR, 'description': 'Films\nand series'},
            "connector 'media': description must be one line that is not empty",
        ),
        ({**CONNECTOR, 'main': 'yes'}, "connector 'media': needs main as true or false"),
        ({**CONNECTOR, 'optIn': None}, "connector 'media': needs optIn as true or false"),
    ],
)
async def test_a_connector_described_wrongly_is_named(connector: dict[str, Any], expected: str) -> None:
    assert await find_problems(HandBuilt([], [connector])) == [expected]


async def test_every_connector_described_wrongly_is_named() -> None:
    groups = [{**CONNECTOR, 'for': 'kids'}, {**CONNECTOR, 'id': 'notes', 'main': False, 'optIn': 'no'}]

    assert await find_problems(HandBuilt([], groups)) == [
        f"connector 'media': for 'kids' must be one of {EVERYONE}",
        "connector 'notes': needs optIn as true or false",
    ]


async def test_two_main_connectors_are_named() -> None:
    groups = [CONNECTOR, {**CONNECTOR, 'id': 'notes'}]

    assert await find_problems(HandBuilt([], groups)) == ['a service has at most one main connector']


async def test_a_connector_address_that_lists_another_connectors_tool_is_named() -> None:
    class Leaky(HandBuilt):
        def server(self, groups: list[dict[str, Any]] | None, group: str | None) -> FastMCP:
            return super().server(groups, None)

    other = changed(READER, name='notes_list', meta__marcel_group='notes')
    groups = [CONNECTOR, {**CONNECTOR, 'id': 'notes', 'main': False}]

    assert await find_problems(Leaky([READER, other], groups)) == [
        "/mcp/media: must list exactly its own tools, ['media_search'], and lists ['media_search', 'notes_list']",
        "/mcp/notes: must list exactly its own tools, ['notes_list'], and lists ['media_search', 'notes_list']",
    ]


async def test_a_connector_address_that_describes_other_connectors_is_named() -> None:
    class Talkative(HandBuilt):
        def server(self, groups: list[dict[str, Any]] | None, group: str | None) -> FastMCP:
            return super().server(self.groups, group)

    groups = [CONNECTOR, {**CONNECTOR, 'id': 'notes', 'main': False}]

    assert await find_problems(Talkative([READER], groups)) == [
        '/mcp/media: must describe only its own connector',
        '/mcp/notes: must describe only its own connector',
    ]


async def test_a_service_without_health_is_named() -> None:
    class Unwell(HandBuilt):
        def app(self) -> Starlette:
            app = super().app()
            app.router.routes = [route for route in app.router.routes if getattr(route, 'path', '') != '/health']
            return app

    assert await find_problems(Unwell([READER], [CONNECTOR])) == ['/health must answer {"status": "ok"}']
