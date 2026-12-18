"""Every answer is checked against its declared shape before it leaves the service."""

from pathlib import Path
from typing import Any, TypedDict

import pytest
from pydantic import BaseModel

from marcel_kit import Caller, Connector, Service, serve
from marcel_kit.testing import connect

PNG = Path(__file__).with_name('icon.png')

pytestmark = pytest.mark.anyio

SECRET = 'the-members-secret-1999'
CHANGED = 'The change may already have happened: check before trying again.'
UNCHANGED = 'It only reads, so nothing was changed.'


class Film(TypedDict):
    title: str
    year: int


class Found(TypedDict):
    films: list[Film]


class Requested(BaseModel):
    title: str
    status: str


class Asker(TypedDict):
    member: str
    role: str


# What each tool hands back, set by the test. The tools pass it through unchecked.
ANSWERS: dict[str, Any] = {}


@pytest.fixture
def family() -> Service:
    """Declared inside each test, so mutation testing links declaring to these tests."""
    media = Connector('media', 'Films', for_='everyone', png=PNG)

    @media.tool(read_only=True, summary='I look up films')
    def media_search(title: str) -> Found:
        """Find a film."""
        return ANSWERS['media_search']

    @media.tool(read_only=False, summary='I ask for a film', ask='Request {title}?', button='Request')
    def media_request(title: str) -> Requested:
        """Ask for a film."""
        return ANSWERS['media_request']

    @media.tool(read_only=True, summary='I look up films, slowly')
    async def media_wait(title: str) -> Found:
        """Find a film, from a tool that waits."""
        return ANSWERS['media_wait']

    @media.tool(read_only=True, summary='I say who asks, slowly')
    async def media_asker(title: str, asker: Caller) -> Asker:
        """Who asks, from a tool that waits."""
        return {'member': asker.member, 'role': asker.role}

    return serve('test-family', media, kit=1)


async def call(family: Service, tool: str, answer: Any = None) -> tuple[bool, str, Any]:
    ANSWERS[tool] = answer
    async with connect(family, caller=Caller('ben', 'member')) as client:
        result = await client.call_tool(tool, {'title': 'Up'}, raise_on_error=False)
    text = ' '.join(getattr(block, 'text', '') for block in result.content)
    return result.is_error, text, result.structured_content


async def test_a_right_answer_passes_unchanged(family: Service) -> None:
    is_error, _, content = await call(family, 'media_search', {'films': [{'title': 'Up', 'year': 2009}]})

    assert (is_error, content) == (False, {'films': [{'title': 'Up', 'year': 2009}]})


async def test_a_wrong_answer_becomes_an_error_that_names_the_place_and_not_the_value(family: Service) -> None:
    answer = await call(family, 'media_search', {'films': [{'title': 'Up', 'year': SECRET}]})

    assert answer == (
        True,
        f'media_search gave an answer that does not fit its declared shape, at: films.0.year. {UNCHANGED}',
        None,
    )


async def test_every_wrong_place_is_named(family: Service) -> None:
    _, text, _ = await call(family, 'media_search', {'films': [{'title': 7, 'year': SECRET}]})

    assert text == (
        f'media_search gave an answer that does not fit its declared shape, at: films.0.title, films.0.year. '
        f'{UNCHANGED}'
    )


async def test_the_answer_is_checked_strictly_so_a_number_written_as_text_is_wrong(family: Service) -> None:
    is_error, text, _ = await call(family, 'media_search', {'films': [{'title': 'Up', 'year': '2009'}]})

    assert (is_error, text) == (
        True,
        f'media_search gave an answer that does not fit its declared shape, at: films.0.year. {UNCHANGED}',
    )


async def test_a_missing_part_is_named_by_its_place(family: Service) -> None:
    _, text, _ = await call(family, 'media_search', {'films': [{'title': SECRET}]})

    assert text == f'media_search gave an answer that does not fit its declared shape, at: films.0.year. {UNCHANGED}'


async def test_a_wrong_answer_from_a_writing_tool_says_the_change_may_already_have_happened(family: Service) -> None:
    _, text, _ = await call(family, 'media_request', {'title': SECRET})

    assert text == f'media_request gave an answer that does not fit its declared shape, at: status. {CHANGED}'


async def test_a_pydantic_model_answer_is_checked_too(family: Service) -> None:
    is_error, _, content = await call(family, 'media_request', Requested(title='Up', status='requested'))

    assert (is_error, content) == (False, {'title': 'Up', 'status': 'requested'})


async def test_a_tool_that_waits_has_its_answer_checked_too(family: Service) -> None:
    _, text, _ = await call(family, 'media_wait', {'films': SECRET})

    assert text == f'media_wait gave an answer that does not fit its declared shape, at: films. {UNCHANGED}'


async def test_an_answer_of_the_wrong_kind_altogether_is_named_as_the_whole_answer(family: Service) -> None:
    _, text, _ = await call(family, 'media_search', [SECRET])

    assert text == (
        f'media_search gave an answer that does not fit its declared shape, at: the whole answer. {UNCHANGED}'
    )


async def test_an_answer_that_is_not_data_at_all_is_named_as_the_whole_answer(family: Service) -> None:
    _, text, _ = await call(family, 'media_search', object())

    assert text == (
        f'media_search gave an answer that does not fit its declared shape, at: the whole answer. {UNCHANGED}'
    )


async def test_a_tool_that_waits_is_handed_its_caller_and_the_ai_does_not_see_it(family: Service) -> None:
    async with connect(family) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

    assert list(tools['media_asker'].input_schema['properties']) == ['title']
    assert await call(family, 'media_asker') == (
        False,
        '{"member":"ben","role":"member"}',
        {'member': 'ben', 'role': 'member'},
    )
