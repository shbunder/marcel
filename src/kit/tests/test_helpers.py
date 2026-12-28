"""A connector whose tools are steps, which Marcel hands to a helper with a goal (MAR-278); and a tool that gives
a picture."""

from datetime import date
from pathlib import Path
from typing import Any, TypedDict

import mcp.types as mt
import pytest

from marcel_kit import Connector, DeclarationError, Helper, Picture, Service, serve
from marcel_kit.rules import helper_problems
from marcel_kit.testing import ServiceCheckError, check, connect

PNG = Path(__file__).with_name('icon.png')
A_PNG = b'\x89PNG a picture'

pytestmark = pytest.mark.anyio


class Seen(TypedDict):
    address: str


def digging(**changed: str) -> Helper:
    return Helper(
        **{'tool': 'dig', 'description': 'Dig for something.', 'how': 'One spade at a time.', 'ends': 'garden_stop'}
        | changed
    )


def garden(helper: Helper | None) -> Connector:
    made = Connector('garden', 'The garden', for_='everyone', png=PNG, helper=helper)

    @made.tool(read_only=True, summary='I look at the garden')
    def garden_look() -> Picture:
        """A picture of the garden."""
        return Picture(address='https://garden.test/', png=A_PNG)

    @made.tool(read_only=True, summary='I stop digging')
    def garden_stop() -> Seen:
        """Stop digging."""
        return {'address': 'none'}

    return made


async def groups(service: Service) -> list[dict[str, Any]]:
    async with connect(service) as client:
        capabilities = client.session.server_capabilities
        assert capabilities is not None and capabilities.experimental is not None
        return capabilities.experimental['marcel/kit']['groups']


async def test_a_connector_for_a_helper_says_so_to_the_client() -> None:
    [described] = await groups(serve('family', garden(digging()), kit=1))

    assert described['helper'] == {
        'tool': 'dig',
        'description': 'Dig for something.',
        'how': 'One spade at a time.',
        'ends': 'garden_stop',
    }


async def test_any_other_connector_says_nothing_of_a_helper() -> None:
    [described] = await groups(serve('family', garden(None), kit=1))

    assert 'helper' not in described


def test_a_service_with_a_helper_follows_the_rules() -> None:
    check(serve('family', garden(digging()), kit=1))


@pytest.mark.parametrize(
    ('changed', 'said'),
    [
        ({'tool': 'Dig it'}, "helper: tool 'Dig it' must be lowercase letters, digits and _, starting with a letter"),
        ({'description': ' '}, 'helper: needs a description, which Marcel reads'),
        ({'how': ''}, 'helper: needs how, what the helper is told about its steps'),
    ],
)
def test_a_helper_that_says_too_little_is_refused(changed: dict[str, str], said: str) -> None:
    with pytest.raises(DeclarationError) as refused:
        garden(digging(**changed))

    assert str(refused.value) == f"connector 'garden': {said}"


def test_the_tool_that_ends_a_task_must_be_a_reading_tool_of_the_same_connector() -> None:
    with pytest.raises(DeclarationError) as refused:
        serve('family', garden(digging(ends='garden_leave')), kit=1)

    assert str(refused.value) == (
        "service 'family': connector 'garden': helper: ends 'garden_leave' is not a reading tool of this connector"
    )


def test_a_helpers_tool_may_not_have_the_name_of_another_tool() -> None:
    with pytest.raises(DeclarationError) as refused:
        serve('family', garden(digging(tool='garden_look')), kit=1)

    assert str(refused.value) == "service 'family': two tools are named 'garden_look'"


def test_the_check_reads_the_helper_off_what_a_client_receives() -> None:
    service = serve('family', garden(digging()), kit=1)
    service.connectors[0].helper = digging(how=' ')

    with pytest.raises(ServiceCheckError, match='helper: needs how'):
        check(service)


@pytest.mark.parametrize('sent', [None, 'dig', {}, {'tool': 1, 'description': 2, 'how': 3}])
def test_a_helper_that_is_not_as_the_kit_writes_it_breaks_the_rules(sent: object) -> None:
    assert helper_problems(sent)


async def test_a_picture_reaches_the_client_as_a_picture_and_not_as_text() -> None:
    async with connect(serve('family', garden(None), kit=1)) as client:
        [look, _] = await client.list_tools()
        answer = await client.call_tool('garden_look', {})

    assert look.output_schema is not None
    assert set(look.output_schema['properties']) == {'address'}
    [picture, words] = answer.content
    assert isinstance(picture, mt.ImageContent)
    assert (picture.mime_type, picture.data) == ('image/png', 'iVBORyBhIHBpY3R1cmU=')
    assert isinstance(words, mt.TextContent)
    assert words.text == '{"address":"https://garden.test/"}'
    assert answer.structured_content == {'address': 'https://garden.test/'}


class Snapshot(Picture):
    taken: date


async def test_what_a_picture_says_beside_its_address_reaches_the_client_as_json() -> None:
    made = Connector('garden', 'The garden', for_='everyone', png=PNG)

    @made.tool(read_only=True, summary='I look at the garden')
    def garden_look() -> Snapshot:
        """A picture of the garden, with its day."""
        return Snapshot(address='https://garden.test/', png=A_PNG, taken=date(2026, 12, 28))

    async with connect(serve('family', made, kit=1)) as client:
        answer = await client.call_tool('garden_look', {})

    assert answer.structured_content == {'address': 'https://garden.test/', 'taken': '2026-12-28'}


async def test_an_answer_that_is_no_picture_where_one_was_promised_is_an_error() -> None:
    made = Connector('garden', 'The garden', for_='everyone', png=PNG)

    @made.tool(read_only=True, summary='I look at the garden')
    def garden_look() -> Picture:
        """A picture of the garden."""
        return {'address': 'x'}  # type: ignore[return-value]  # pyrefly: ignore[bad-return]

    async with connect(serve('family', made, kit=1)) as client:
        answer = await client.call_tool('garden_look', {}, raise_on_error=False)

    assert answer.is_error
    assert 'garden_look gave an answer that does not fit its declared shape, at: the whole answer.' in str(
        answer.content
    )
