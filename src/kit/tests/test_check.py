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
from fastmcp.tools import Tool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from example.service import service
from marcel_kit.testing import ServiceCheckError, check, find_problems

pytestmark = pytest.mark.anyio


class Answer(TypedDict):
    ok: bool


GROUP = {'id': 'media', 'description': 'Films', 'for': 'everyone', 'main': True, 'optIn': False}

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
    return Tool.from_function(
        function,
        name=spec['name'],
        title=spec['title'],
        description=spec['description'],
        annotations=mt.ToolAnnotations.model_validate(spec['annotations']),
        meta=spec['meta'],
        output_schema=None if not spec['typed'] else Tool.from_function(function).output_schema,
    )


class HandBuilt:
    """Something with an app(), like a Service, serving exactly the tools and description given."""

    def __init__(self, tools: list[dict[str, Any]], groups: list[dict[str, Any]] | None, kit: Any = 1) -> None:
        self.tools, self.groups, self.kit = tools, groups, kit

    def server(self, groups: list[dict[str, Any]] | None, group: str | None) -> FastMCP:
        described = {} if groups is None else {'marcel/kit': {'kit': self.kit, 'groups': groups}}
        server = FastMCP('hand-built', experimental_capabilities=described)
        for spec in self.tools:
            if group is None or spec['meta'].get('marcel/group') == group:
                server.add_tool(built(spec))
        return server

    def app(self) -> Starlette:
        apps = {'/mcp': self.server(self.groups, None).http_app(path='/mcp')}
        for group in self.groups or []:
            path = f'/mcp/{group["id"]}'
            apps[path] = self.server([group], group['id']).http_app(path=path)

        @contextlib.asynccontextmanager
        async def lifespan(_: Starlette) -> AsyncGenerator[None]:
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


async def test_the_example_service_passes_every_check() -> None:
    assert await find_problems(service) == []


def test_check_can_be_called_from_an_ordinary_test_and_passes_quietly() -> None:
    check(service)


def test_check_fails_with_every_problem_listed() -> None:
    broken = HandBuilt([changed(READER, meta__marcel_summary='looks up films')], [GROUP])

    with pytest.raises(ServiceCheckError, match=r'media_search.*"I "'):
        check(broken)


async def test_a_hand_built_server_that_follows_every_rule_passes() -> None:
    assert await find_problems(HandBuilt([READER, WRITER], [GROUP])) == []


@pytest.mark.parametrize(
    ('tool', 'expected'),
    [
        (changed(READER, meta__marcel_summary='looks up films'), 'start with "I "'),
        (changed(READER, meta__marcel_summary='I ' + 'x' * 159), 'at most 160'),
        (changed(READER, meta__marcel_summary=None), 'marcel/summary'),
        (changed(READER, description=''), 'description for the AI'),
        (changed(READER, typed=False), 'outputSchema'),
        (changed(READER, name='search'), 'media_<verb>'),
        (changed(READER, meta__marcel_group='films'), "group 'films'"),
        (changed(READER, meta__marcel_group=None), 'marcel/group'),
        (changed(READER, meta__marcel_for='adults'), "for 'adults'"),
        (changed(READER, meta__marcel_startsLoaded='true'), 'marcel/startsLoaded'),
        (changed(READER, annotations__openWorldHint=None), 'openWorldHint'),
        (changed(READER, annotations__destructiveHint=True), 'destructiveHint'),
        (changed(READER, meta__marcel_asks='Look up {title}?'), 'only reads'),
        (changed(WRITER, meta__marcel_asks=None), 'marcel/asks'),
        (changed(WRITER, meta__marcel_button=None), 'marcel/button'),
        (changed(WRITER, meta__marcel_mayStand=None), 'marcel/mayStand'),
        (changed(WRITER, meta__marcel_mayStand='no'), 'marcel/mayStand'),
        (changed(WRITER, meta__marcel_asks='Request {name}?'), '{name} is not one of'),
        (changed(WRITER, meta__marcel_asks='R' * 201), 'at most 200'),
        (changed(WRITER, meta__marcel_button='No'), 'not a negation'),
        (changed(WRITER, meta__marcel_button='Yes please request it'), 'at most 3 words'),
        (changed(WRITER, meta__marcel_startsLoaded=True), 'only a reading tool'),
    ],
)
async def test_a_tool_that_breaks_one_rule_is_named_with_the_rule(tool: dict[str, Any], expected: str) -> None:
    problems = await find_problems(HandBuilt([tool], [GROUP]))

    assert any(tool['name'] in problem and expected in problem for problem in problems), problems


async def test_at_most_one_tool_in_a_service_starts_loaded() -> None:
    first = changed(READER, meta__marcel_startsLoaded=True)
    second = changed(READER, name='media_list', meta__marcel_startsLoaded=True)

    problems = await find_problems(HandBuilt([first, second], [GROUP]))

    assert any('start loaded' in problem for problem in problems), problems


async def test_a_group_with_more_than_ten_tools_is_named() -> None:
    tools = [changed(READER, name=f'media_tool{number}') for number in range(11)]

    problems = await find_problems(HandBuilt(tools, [GROUP]))

    assert any("'media'" in problem and 'at most 10 tools' in problem for problem in problems), problems


async def test_ten_tools_in_a_group_are_fine() -> None:
    tools = [changed(READER, name=f'media_tool{number}') for number in range(10)]

    assert await find_problems(HandBuilt(tools, [GROUP])) == []


async def test_a_server_that_does_not_describe_itself_is_named() -> None:
    problems = await find_problems(HandBuilt([READER], None))

    assert any('marcel/kit' in problem for problem in problems), problems


@pytest.mark.parametrize('kit', [2, True, '1'])
async def test_a_server_built_for_another_kit_version_is_named(kit: object) -> None:
    problems = await find_problems(HandBuilt([READER], [GROUP], kit=kit))

    assert any(f'kit {kit}' in problem for problem in problems), problems


@pytest.mark.parametrize(
    ('group', 'expected'),
    [
        ({**GROUP, 'id': 'Media'}, 'group id'),
        ({**GROUP, 'for': 'kids'}, "'kids'"),
        ({**GROUP, 'description': 'Films\nand series'}, 'description'),
        ({**GROUP, 'main': 'yes'}, 'main'),
        ({**GROUP, 'optIn': None}, 'optIn'),
    ],
)
async def test_a_group_described_wrongly_is_named(group: dict[str, Any], expected: str) -> None:
    problems = await find_problems(HandBuilt([], [group]))

    assert any(expected in problem for problem in problems), problems


async def test_two_main_groups_are_named() -> None:
    groups = [GROUP, {**GROUP, 'id': 'notes'}]

    problems = await find_problems(HandBuilt([], groups))

    assert any('main group' in problem for problem in problems), problems


async def test_a_group_address_that_lists_another_groups_tool_is_named() -> None:
    class Leaky(HandBuilt):
        def server(self, groups: list[dict[str, Any]] | None, group: str | None) -> FastMCP:
            return super().server(groups, None)

    other = changed(READER, name='notes_list', meta__marcel_group='notes')
    groups = [GROUP, {**GROUP, 'id': 'notes', 'main': False}]

    problems = await find_problems(Leaky([READER, other], groups))

    assert any('/mcp/media' in problem and 'notes_list' in problem for problem in problems), problems


async def test_a_group_address_that_describes_other_groups_is_named() -> None:
    class Talkative(HandBuilt):
        def server(self, groups: list[dict[str, Any]] | None, group: str | None) -> FastMCP:
            return super().server(self.groups, group)

    groups = [GROUP, {**GROUP, 'id': 'notes', 'main': False}]

    problems = await find_problems(Talkative([READER], groups))

    assert any('/mcp/media' in problem and 'describe' in problem for problem in problems), problems


async def test_a_service_without_health_is_named() -> None:
    class Unwell(HandBuilt):
        def app(self) -> Starlette:
            app = super().app()
            app.router.routes = [route for route in app.router.routes if getattr(route, 'path', '') != '/health']
            return app

    problems = await find_problems(Unwell([READER], [GROUP]))

    assert any('/health' in problem for problem in problems), problems
