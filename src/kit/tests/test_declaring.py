"""The rules a declaration must follow. A broken one fails when the service is written, not later.

These run at declaration time, before any client exists, so they are tested on the declaration
itself. What the same rules look like to a client is in test_check.py.
"""

import re
from typing import TypedDict

import pytest
from pydantic import BaseModel

from marcel_kit import DeclarationError, Group, Service


class Answer(TypedDict):
    ok: bool


class ModelAnswer(BaseModel):
    ok: bool


def a_group(service: Service | None = None, group_id: str = 'media') -> Group:
    return (service or Service('test-family', kit=1)).group(group_id, 'Films and series', for_='everyone')


def declare_reader(
    group: Group, name: str = 'media_search', summary: str = 'I look up films', starts_loaded: bool = False
) -> None:
    def tool(title: str) -> Answer:
        """Find a film."""
        return {'ok': True}

    tool.__name__ = name
    group.reads(summary=summary, starts_loaded=starts_loaded)(tool)


def declare_writer(group: Group, asks: str = 'Request {title}?', button: str = 'Request') -> None:
    def media_request(title: str, kind: str = 'film') -> Answer:
        """Ask for a film."""
        return {'ok': True}

    group.writes(summary='I ask for a film', asks=asks, button=button)(media_request)


# --- The service ----------------------------------------------------------------------------


def test_a_service_for_a_kit_version_that_does_not_exist_is_refused() -> None:
    with pytest.raises(DeclarationError, match='kit 2'):
        Service('test-family', kit=2)


# --- Groups ---------------------------------------------------------------------------------


@pytest.mark.parametrize('group_id', ['Media', '1media', 'me-dia', '', 'a' * 33])
def test_a_group_id_is_lowercase_letters_digits_and_underscores_at_most_32(group_id: str) -> None:
    with pytest.raises(DeclarationError, match='group id'):
        a_group(group_id=group_id)


def test_a_group_id_of_exactly_32_characters_is_fine() -> None:
    assert a_group(group_id='a' * 32).id == 'a' * 32


def test_two_groups_may_not_share_an_id() -> None:
    service = Service('test-family', kit=1)
    a_group(service)
    with pytest.raises(DeclarationError, match="already has a group 'media'"):
        a_group(service)


def test_a_group_says_who_may_have_it_from_the_four_audiences() -> None:
    with pytest.raises(DeclarationError, match="'kids'"):
        Service('test-family', kit=1).group('media', 'Films', for_='kids')


@pytest.mark.parametrize('audience', ['everyone', 'adults', 'owner', 'children-with-permission'])
def test_each_of_the_four_audiences_is_accepted(audience: str) -> None:
    assert Service('test-family', kit=1).group('media', 'Films', for_=audience).for_ == audience


@pytest.mark.parametrize('description', ['', '   ', 'Films\nand series'])
def test_a_group_description_is_one_line_that_is_not_empty(description: str) -> None:
    with pytest.raises(DeclarationError, match='description'):
        Service('test-family', kit=1).group('media', description, for_='everyone')


def test_a_service_has_at_most_one_main_group() -> None:
    service = Service('test-family', kit=1)
    service.group('media', 'Films', for_='everyone', main=True)
    with pytest.raises(DeclarationError, match='main group'):
        service.group('notes', 'Notes', for_='everyone', main=True)


# --- Every tool ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('summary', 'wrong'),
    [
        ('Looks up films', 'start with "I "'),
        ('I look up films\nand series', 'one line'),
        ('I ' + 'x' * 159, 'at most 160'),
    ],
)
def test_a_summary_is_one_line_of_at_most_160_characters_that_starts_with_i(summary: str, wrong: str) -> None:
    with pytest.raises(DeclarationError, match=wrong):
        declare_reader(a_group(), summary=summary)


def test_a_summary_of_exactly_160_characters_is_fine() -> None:
    declare_reader(a_group(), summary='I ' + 'x' * 158)


def test_a_writing_tool_follows_the_summary_rules_too() -> None:
    group = a_group()

    def media_request(title: str) -> Answer:
        """Ask for a film."""
        return {'ok': True}

    with pytest.raises(DeclarationError, match='start with "I "'):
        group.writes(summary='Asks for a film', asks='Request {title}?', button='Request')(media_request)


@pytest.mark.parametrize('docstring', [None, '', '   '])
def test_a_tool_needs_a_description_for_the_ai(docstring: str | None) -> None:
    def media_search(title: str) -> Answer:
        return {'ok': True}

    media_search.__doc__ = docstring
    with pytest.raises(DeclarationError, match='docstring'):
        a_group().reads(summary='I look up films')(media_search)


def test_a_tool_without_a_return_type_is_refused() -> None:
    def media_search(title: str):
        """Find a film."""
        return {'ok': True}

    with pytest.raises(DeclarationError, match='typed shape'):
        a_group().reads(summary='I look up films')(media_search)


@pytest.mark.parametrize('shape', [dict, str, list[str], None])
def test_a_tool_whose_answer_is_not_a_typed_shape_is_refused(shape: object) -> None:
    def media_search(title: str):
        """Find a film."""

    media_search.__annotations__['return'] = shape
    with pytest.raises(DeclarationError, match='typed shape'):
        a_group().reads(summary='I look up films')(media_search)


def test_a_pydantic_model_is_a_typed_shape() -> None:
    def media_search(title: str) -> ModelAnswer:
        """Find a film."""
        return ModelAnswer(ok=True)

    assert a_group().reads(summary='I look up films')(media_search) is media_search


@pytest.mark.parametrize('name', ['search', 'notes_search', 'media_', 'media_Search', 'media_search-all'])
def test_a_tool_is_named_after_its_group_then_a_verb(name: str) -> None:
    with pytest.raises(DeclarationError, match='media_<verb>'):
        declare_reader(a_group(), name=name)


def test_tool_names_are_unique_across_the_whole_service() -> None:
    service = Service('test-family', kit=1)
    declare_reader(a_group(service, 'media_x'), name='media_x_list')
    with pytest.raises(DeclarationError, match="already has a tool 'media_x_list'"):
        declare_reader(a_group(service, 'media'), name='media_x_list')


def test_a_group_holds_at_most_ten_tools() -> None:
    group = a_group()
    for number in range(10):
        declare_reader(group, name=f'media_tool{number}')
    with pytest.raises(DeclarationError, match='at most 10 tools'):
        declare_reader(group, name='media_tool10')


def test_at_most_one_reading_tool_in_a_service_starts_loaded() -> None:
    service = Service('test-family', kit=1)
    declare_reader(a_group(service, 'media'), starts_loaded=True)
    with pytest.raises(DeclarationError, match='start loaded'):
        declare_reader(a_group(service, 'notes'), name='notes_list', starts_loaded=True)


def test_the_decorator_gives_back_the_function_itself_so_it_can_still_be_called() -> None:
    def media_search(title: str) -> Answer:
        """Find a film."""
        return {'ok': True}

    assert a_group().reads(summary='I look up films')(media_search)('Up') == {'ok': True}


# --- Writing tools: the question and the button ------------------------------------------------


@pytest.mark.parametrize('missing', ['asks', 'button'])
def test_a_writing_tool_without_its_question_or_button_is_refused(missing: str) -> None:
    def media_request(title: str) -> Answer:
        """Ask for a film."""
        return {'ok': True}

    settings = {'asks': 'Request {title}?', 'button': 'Request'}
    del settings[missing]
    with pytest.raises(DeclarationError, match=f'needs {missing}='):
        a_group().writes(summary='I ask for a film', **settings)(media_request)


def test_a_question_of_at_most_200_characters_is_fine_and_201_is_not() -> None:
    declare_writer(a_group(), asks='R' * 200)
    with pytest.raises(DeclarationError, match='at most 200'):
        declare_writer(a_group(), asks='R' * 201)


@pytest.mark.parametrize(
    ('asks', 'wrong'),
    [
        ('Request {name}?', "{name} is not one of this tool's arguments"),
        ('Request {0}?', '{0} is not one of'),
        ('Request {title!r}?', '{title!r} is not one of'),
        ('Request {title:>5}?', '{title:>5} is not one of'),
        ('Request {title?', 'unmatched {'),
        ('Request title}?', 'unmatched }'),
        ('Request {}?', '{} is not one of'),
        ('Request {title}[ as a [{kind}]]?', 'inside another'),
        ('Request {title}[ as a {kind}?', 'unclosed ['),
        ('Request {title}] as a {kind}?', 'unmatched ]'),
    ],
)
def test_a_question_uses_only_argument_blanks_and_optional_parts(asks: str, wrong: str) -> None:
    with pytest.raises(DeclarationError, match=f'asks.*{re.escape(wrong)}'):
        declare_writer(a_group(), asks=asks)


def test_a_question_with_an_optional_part_naming_an_argument_is_fine() -> None:
    declare_writer(a_group(), asks='Request {title}[ as a {kind}] for the family?')


@pytest.mark.parametrize(
    ('button', 'wrong'),
    [
        ('Yes please request it', 'at most 3 words'),
        ('Requestrequestrequest now', 'at most 24 characters'),
        ('No', 'not a negation'),
        ("Don't send", 'not a negation'),
        ('Cancel', 'not a negation'),
        ('Never mind', 'not a negation'),
        ('Do not add', 'not a negation'),
        ('', 'button'),
    ],
)
def test_a_button_is_a_few_words_and_never_a_negation(button: str, wrong: str) -> None:
    with pytest.raises(DeclarationError, match=wrong):
        declare_writer(a_group(), button=button)


def test_a_button_of_three_words_and_24_characters_is_fine() -> None:
    declare_writer(a_group(), button='Request this filmmmmmmmm')
