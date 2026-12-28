"""What a real MCP client receives from the example service, at its address for everything."""

from pathlib import Path
from typing import Any, Literal, TypedDict

import pytest

from marcel_kit import Connector, Service, serve
from marcel_kit.testing import connect

PNG = Path(__file__).with_name('icon.png')

pytestmark = pytest.mark.anyio


async def listed(service: Service) -> dict[str, dict[str, Any]]:
    async with connect(service) as client:
        return {tool.name: tool.model_dump(by_alias=True, exclude_none=True) for tool in await client.list_tools()}


def marcel_meta(tool: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in tool.get('_meta', {}).items() if key.startswith('marcel/')}


async def test_a_reading_tool_carries_the_standard_hints_saying_it_only_reads(service: Service) -> None:
    tool = (await listed(service))['media_search']

    assert tool['annotations'] == {
        'readOnlyHint': True,
        'destructiveHint': False,
        'idempotentHint': True,
        'openWorldHint': False,
    }


async def test_a_writing_tool_carries_the_standard_hints_it_declared(service: Service) -> None:
    tool = (await listed(service))['media_request']

    assert tool['annotations'] == {
        'readOnlyHint': False,
        'destructiveHint': False,
        'idempotentHint': False,
        'openWorldHint': False,
    }


async def test_a_writing_tool_left_to_its_defaults_is_careful_destructive_reaching_outside_never_standing() -> None:
    class Sent(TypedDict):
        sent: bool

    mail = Connector('mail', 'Mail', for_='adults', png=PNG)

    @mail.tool(read_only=False, summary='I send a mail', ask='Send it?', button='Send')
    def mail_send(to: str) -> Sent:
        """Send a mail."""
        return {'sent': True}

    [tool] = (await listed(serve('test-family', mail, kit=1))).values()

    assert tool['title'] == 'Mail send'
    assert tool['annotations'] == {
        'readOnlyHint': False,
        'destructiveHint': True,
        'idempotentHint': False,
        'openWorldHint': True,
    }
    assert marcel_meta(tool) == {
        'marcel/summary': 'I send a mail',
        'marcel/group': 'mail',
        'marcel/for': 'adults',
        'marcel/startsLoaded': False,
        'marcel/asks': 'Send it?',
        'marcel/button': 'Send',
        'marcel/mayStand': False,
    }


async def test_a_reading_tool_left_to_its_defaults_reaches_outside_and_does_not_start_loaded() -> None:
    class Weather(TypedDict):
        degrees: int

    weather = Connector('weather', 'Weather', for_='everyone', png=PNG)

    @weather.tool(read_only=True, summary='I look up the weather')
    def weather_today(place: str) -> Weather:
        """Today's weather."""
        return {'degrees': 12}

    [tool] = (await listed(serve('test-family', weather, kit=1))).values()

    assert tool['annotations'] == {
        'readOnlyHint': True,
        'destructiveHint': False,
        'idempotentHint': True,
        'openWorldHint': True,
    }
    assert marcel_meta(tool) == {
        'marcel/summary': 'I look up the weather',
        'marcel/group': 'weather',
        'marcel/for': 'everyone',
        'marcel/startsLoaded': False,
    }


async def test_a_reading_tool_of_the_members_own_source_says_so_and_still_reaches_outside() -> None:
    class Mail(TypedDict):
        subjects: list[str]

    mail = Connector('mail', 'Mail', for_='adults', png=PNG)

    @mail.tool(read_only=True, summary='I read your mail', own_source=True)
    def mail_list() -> Mail:
        """The newest mail."""
        return {'subjects': []}

    [tool] = (await listed(serve('test-family', mail, kit=1))).values()

    assert tool['annotations']['openWorldHint'] is True
    assert marcel_meta(tool) == {
        'marcel/summary': 'I read your mail',
        'marcel/group': 'mail',
        'marcel/for': 'adults',
        'marcel/startsLoaded': False,
        'marcel/ownSource': True,
    }


async def test_a_connector_left_to_its_defaults_is_not_main_and_not_opt_in() -> None:
    family = serve('test-family', Connector('weather', 'Weather', for_='everyone', png=PNG), kit=1)

    async with connect(family) as client:
        capabilities = client.session.server_capabilities

    assert capabilities is not None
    assert capabilities.experimental == {
        'marcel/kit': {
            'kit': 1,
            'groups': [{'id': 'weather', 'description': 'Weather', 'for': 'everyone', 'main': False, 'optIn': False}],
        }
    }


async def test_a_tool_has_a_title_given_or_made_from_its_name(service: Service) -> None:
    tools = await listed(service)

    assert tools['media_search']['title'] == 'Find a film'
    assert tools['notes_add']['title'] == 'Notes add'


async def test_the_description_for_the_ai_is_the_docstring(service: Service) -> None:
    tool = (await listed(service))['notes_add']

    assert tool['description'] == 'Add one line at the end of the family notes. Lines are never changed or removed.'


async def test_the_answer_shape_travels_as_the_standard_output_schema(service: Service) -> None:
    tools = await listed(service)

    assert tools['media_request']['outputSchema']['required'] == ['title', 'kind', 'status']
    assert tools['media_request']['outputSchema']['properties']['kind'] == {
        'enum': ['film', 'series'],
        'type': 'string',
    }
    assert tools['notes_list']['outputSchema']['properties']['lines']['type'] == 'array'


async def test_a_reading_tool_carries_marcels_additions_in_meta(service: Service) -> None:
    tool = (await listed(service))['media_search']

    assert marcel_meta(tool) == {
        'marcel/summary': 'I look up which films and series are here or on their way',
        'marcel/group': 'media',
        'marcel/for': 'everyone',
        'marcel/startsLoaded': True,
    }


async def test_a_writing_tool_carries_its_question_and_button_in_meta(service: Service) -> None:
    tools = await listed(service)

    assert marcel_meta(tools['media_request']) == {
        'marcel/summary': 'I ask for a film or series to be added for the family',
        'marcel/group': 'media',
        'marcel/for': 'everyone',
        'marcel/startsLoaded': False,
        'marcel/asks': 'Request {title}[ as a {kind}] for the family?',
        'marcel/button': 'Request',
        'marcel/mayStand': False,
    }
    assert marcel_meta(tools['notes_add'])['marcel/mayStand'] is True
    assert marcel_meta(tools['notes_add'])['marcel/for'] == 'adults'


async def test_a_tool_of_an_owner_only_connector_says_so(service: Service) -> None:
    assert marcel_meta((await listed(service))['admin_status'])['marcel/for'] == 'owner'


async def test_yes_and_no_travel_as_json_booleans(service: Service) -> None:
    for tool in (await listed(service)).values():
        flags = {
            key: value for key, value in marcel_meta(tool).items() if key in {'marcel/startsLoaded', 'marcel/mayStand'}
        }
        assert flags, tool['name']
        assert all(type(value) is bool for value in flags.values()), flags


@pytest.mark.parametrize('mode', ['legacy', 'auto'])
async def test_the_service_describes_itself_and_its_groups_in_either_protocol_era(
    service: Service, mode: Literal['legacy', 'auto']
) -> None:
    async with connect(service, mode=mode) as client:
        capabilities = client.session.server_capabilities

    assert capabilities is not None
    assert capabilities.experimental == {
        'marcel/kit': {
            'kit': 1,
            'groups': [
                {
                    'id': 'media',
                    'description': 'Films and series: look one up, ask for one',
                    'for': 'everyone',
                    'main': True,
                    'optIn': False,
                },
                {
                    'id': 'notes',
                    'description': 'The family notes: read them, add a line',
                    'for': 'adults',
                    'main': False,
                    'optIn': True,
                },
                {
                    'id': 'admin',
                    'description': 'Looking after this service: what it holds',
                    'for': 'owner',
                    'main': False,
                    'optIn': False,
                },
                {
                    'id': 'vault',
                    'description': 'A pretend outside vault, for trying sign-ins: one test password opens it',
                    'for': 'adults',
                    'main': False,
                    'optIn': False,
                },
            ],
        }
    }


async def test_an_answer_arrives_as_structured_content(service: Service) -> None:
    async with connect(service) as client:
        result = await client.call_tool('media_search', {'title': 'up'})

    assert result.structured_content == {'films': [{'title': 'Up', 'year': 2009, 'status': 'available'}]}


async def test_a_writing_tool_answers_with_its_declared_shape(service: Service) -> None:
    async with connect(service) as client:
        result = await client.call_tool('media_request', {'title': 'Up', 'kind': 'series'})

    assert result.structured_content == {'title': 'Up', 'kind': 'series', 'status': 'requested'}


@pytest.mark.parametrize('mode', ['legacy', 'auto'])
@pytest.mark.parametrize(
    ('path', 'instructions'),
    [
        (
            '/mcp',
            'Media: Films and series: look one up, ask for one\n'
            'Notes: The family notes: read them, add a line\n'
            'Admin: Looking after this service: what it holds\n'
            'Vault: A pretend outside vault, for trying sign-ins: one test password opens it',
        ),
        ('/mcp/notes', 'Notes: The family notes: read them, add a line'),
    ],
)
async def test_every_address_says_what_its_connectors_are_for_in_the_standard_instructions(
    service: Service, path: str, instructions: str, mode: Literal['legacy', 'auto']
) -> None:
    async with connect(service, path, mode=mode) as client:
        said = client.instructions

    assert said == instructions


@pytest.mark.parametrize('path', ['/mcp', '/mcp/media'])
async def test_every_address_gives_the_services_name(service: Service, path: str) -> None:
    async with connect(service, path) as client:
        assert client.server_info is not None
        name = client.server_info.name

    assert name == 'example-family'


async def test_the_whole_docstring_travels_as_written_even_with_a_section_for_the_arguments() -> None:
    weather = Connector('weather', 'Weather', for_='everyone', png=PNG)

    @weather.tool(
        read_only=False, summary='I set the place', ask='Set {place}?', button='Set it', title='Set the place'
    )
    def weather_set(place: str) -> Weather:
        """Set the place the weather is for.

        Args:
            place: a town or village.
        """
        return {'degrees': 12}

    [tool] = (await listed(serve('test-family', weather, kit=1))).values()

    assert (tool['title'], tool['description']) == (
        'Set the place',
        'Set the place the weather is for.\n\nArgs:\n    place: a town or village.',
    )


class Weather(TypedDict):
    degrees: int
