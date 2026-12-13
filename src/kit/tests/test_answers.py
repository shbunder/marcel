"""Every answer is checked against its declared shape before it leaves the service."""

from typing import Any, TypedDict

import pytest
from pydantic import BaseModel

from marcel_kit import Service
from marcel_kit.testing import connect

pytestmark = pytest.mark.anyio

SECRET = 'the-members-secret-1999'


class Film(TypedDict):
    title: str
    year: int


class Found(TypedDict):
    films: list[Film]


class Requested(BaseModel):
    title: str
    status: str


family = Service('test-family', kit=1)
media = family.group('media', 'Films', for_='everyone')

# What each tool hands back, set by the test. The tools pass it through unchecked.
ANSWERS: dict[str, Any] = {}


@media.reads(summary='I look up films')
def media_search(title: str) -> Found:
    """Find a film."""
    return ANSWERS['media_search']


@media.writes(summary='I ask for a film', asks='Request {title}?', button='Request')
def media_request(title: str) -> Requested:
    """Ask for a film."""
    return ANSWERS['media_request']


@media.reads(summary='I look up films, slowly')
async def media_wait(title: str) -> Found:
    """Find a film, from a tool that waits."""
    return ANSWERS['media_wait']


async def call(tool: str, answer: Any) -> tuple[bool, str, Any]:
    ANSWERS[tool] = answer
    async with connect(family) as client:
        result = await client.call_tool(tool, {'title': 'Up'}, raise_on_error=False)
    text = ' '.join(getattr(block, 'text', '') for block in result.content)
    return result.is_error, text, result.structured_content


async def test_a_right_answer_passes_unchanged() -> None:
    is_error, _, content = await call('media_search', {'films': [{'title': 'Up', 'year': 2009}]})

    assert (is_error, content) == (False, {'films': [{'title': 'Up', 'year': 2009}]})


async def test_a_wrong_answer_becomes_an_error_that_names_the_place_and_not_the_value() -> None:
    is_error, text, _ = await call('media_search', {'films': [{'title': 'Up', 'year': SECRET}]})

    assert is_error is True
    assert 'films.0.year' in text
    assert SECRET not in text
    assert 'may already have happened' not in text


async def test_a_missing_part_is_named_by_its_place() -> None:
    is_error, text, _ = await call('media_search', {'films': [{'title': SECRET}]})

    assert is_error is True
    assert 'films.0.year' in text
    assert SECRET not in text


async def test_a_wrong_answer_from_a_writing_tool_says_the_change_may_already_have_happened() -> None:
    is_error, text, _ = await call('media_request', {'title': SECRET})

    assert is_error is True
    assert 'status' in text
    assert 'may already have happened' in text
    assert SECRET not in text


async def test_a_pydantic_model_answer_is_checked_too() -> None:
    is_error, _, content = await call('media_request', Requested(title='Up', status='requested'))

    assert (is_error, content) == (False, {'title': 'Up', 'status': 'requested'})


async def test_a_tool_that_waits_has_its_answer_checked_too() -> None:
    is_error, text, _ = await call('media_wait', {'films': SECRET})

    assert is_error is True
    assert 'films' in text
    assert SECRET not in text


async def test_an_answer_that_is_not_data_at_all_is_named_as_the_whole_answer() -> None:
    is_error, text, _ = await call('media_search', object())

    assert is_error is True
    assert 'the whole answer' in text
