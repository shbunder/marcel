"""What a real MCP client receives from the example service, at its address for everything."""

from typing import Any, Literal

import pytest

from example.service import service
from marcel_kit.testing import connect

pytestmark = pytest.mark.anyio


async def listed() -> dict[str, dict[str, Any]]:
    async with connect(service) as client:
        return {tool.name: tool.model_dump(by_alias=True, exclude_none=True) for tool in await client.list_tools()}


def marcel_meta(tool: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in tool.get('_meta', {}).items() if key.startswith('marcel/')}


async def test_a_reading_tool_carries_the_standard_hints_saying_it_only_reads() -> None:
    tool = (await listed())['media_search']

    assert tool['annotations'] == {
        'readOnlyHint': True,
        'destructiveHint': False,
        'idempotentHint': True,
        'openWorldHint': False,
    }


async def test_a_writing_tool_carries_the_standard_hints_it_declared() -> None:
    tool = (await listed())['media_request']

    assert tool['annotations'] == {
        'readOnlyHint': False,
        'destructiveHint': False,
        'idempotentHint': False,
        'openWorldHint': False,
    }


async def test_a_writing_tool_is_destructive_and_reaches_outside_unless_it_says_otherwise() -> None:
    from typing import TypedDict

    from marcel_kit import Service

    class Sent(TypedDict):
        sent: bool

    family = Service('test-family', kit=1)
    mail = family.group('mail', 'Mail', for_='adults')

    @mail.writes(summary='I send a mail', asks='Send it?', button='Send')
    def mail_send(to: str) -> Sent:
        """Send a mail."""
        return {'sent': True}

    async with connect(family) as client:
        [tool] = await client.list_tools()

    assert tool.annotations is not None
    assert (tool.annotations.destructive_hint, tool.annotations.open_world_hint) == (True, True)
    assert tool.annotations.idempotent_hint is False


async def test_a_reading_tool_reaches_outside_unless_it_says_otherwise() -> None:
    from typing import TypedDict

    from marcel_kit import Service

    class Weather(TypedDict):
        degrees: int

    family = Service('test-family', kit=1)
    weather = family.group('weather', 'Weather', for_='everyone')

    @weather.reads(summary='I look up the weather')
    def weather_today(place: str) -> Weather:
        """Today's weather."""
        return {'degrees': 12}

    async with connect(family) as client:
        [tool] = await client.list_tools()

    assert tool.annotations is not None
    assert tool.annotations.open_world_hint is True


async def test_a_tool_has_a_title_given_or_made_from_its_name() -> None:
    tools = await listed()

    assert tools['media_search']['title'] == 'Find a film'
    assert tools['notes_add']['title'] == 'Notes add'


async def test_the_description_for_the_ai_is_the_docstring() -> None:
    tool = (await listed())['notes_add']

    assert tool['description'] == 'Add one line at the end of the family notes. Lines are never changed or removed.'


async def test_the_answer_shape_travels_as_the_standard_output_schema() -> None:
    tools = await listed()

    assert tools['media_request']['outputSchema']['required'] == ['title', 'kind', 'status']
    assert tools['media_request']['outputSchema']['properties']['kind'] == {
        'enum': ['film', 'series'],
        'type': 'string',
    }
    assert tools['notes_list']['outputSchema']['properties']['lines']['type'] == 'array'


async def test_a_reading_tool_carries_marcels_additions_in_meta() -> None:
    tool = (await listed())['media_search']

    assert marcel_meta(tool) == {
        'marcel/summary': 'I look up which films and series are here or on their way',
        'marcel/group': 'media',
        'marcel/for': 'everyone',
        'marcel/startsLoaded': True,
    }


async def test_a_writing_tool_carries_its_question_and_button_in_meta() -> None:
    tools = await listed()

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


async def test_a_tool_of_an_owner_only_group_says_so() -> None:
    assert marcel_meta((await listed())['admin_status'])['marcel/for'] == 'owner'


async def test_yes_and_no_travel_as_json_booleans() -> None:
    for tool in (await listed()).values():
        flags = {
            key: value for key, value in marcel_meta(tool).items() if key in {'marcel/startsLoaded', 'marcel/mayStand'}
        }
        assert flags, tool['name']
        assert all(type(value) is bool for value in flags.values()), flags


@pytest.mark.parametrize('mode', ['legacy', 'auto'])
async def test_the_service_describes_itself_and_its_groups_in_either_protocol_era(
    mode: Literal['legacy', 'auto'],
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
            ],
        }
    }


async def test_an_answer_arrives_as_structured_content() -> None:
    async with connect(service) as client:
        result = await client.call_tool('media_search', {'title': 'up'})

    assert result.structured_content == {'films': [{'title': 'Up', 'year': 2009, 'status': 'available'}]}


async def test_a_writing_tool_answers_with_its_declared_shape() -> None:
    async with connect(service) as client:
        result = await client.call_tool('media_request', {'title': 'Up', 'kind': 'series'})

    assert result.structured_content == {'title': 'Up', 'kind': 'series', 'status': 'requested'}
