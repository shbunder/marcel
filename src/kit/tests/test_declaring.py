"""The rules a declaration must follow. A broken one fails when the service is written, not later.

These run at declaration time, before any client exists, so they are tested on the declaration
itself. What the same rules look like to a client is in test_check.py.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict

import pytest
from pydantic import BaseModel

from marcel_kit import Connector, DeclarationError, serve

PNG = Path(__file__).with_name('icon.png')


class Answer(TypedDict):
    ok: bool


class ModelAnswer(BaseModel):
    ok: bool


def a_connector(connector_id: str = 'media', *, main: bool = False) -> Connector:
    return Connector(connector_id, 'Films and series', for_='everyone', png=PNG, main=main)


def declare_reader(
    connector: Connector, name: str = 'media_search', summary: str = 'I look up films', starts_loaded: bool = False
) -> None:
    def tool(title: str) -> Answer:
        """Find a film."""
        return {'ok': True}

    tool.__name__ = name
    connector.tool(read_only=True, summary=summary, starts_loaded=starts_loaded)(tool)


def refusal(declare: Callable[[], Any]) -> str:
    """The whole message a declaration is refused with."""
    with pytest.raises(DeclarationError) as refused:
        declare()
    return str(refused.value)


def declare_writer(connector: Connector, ask: str = 'Request {title}?', button: str = 'Request') -> None:
    def media_request(title: str, kind: str = 'film') -> Answer:
        """Ask for a film."""
        return {'ok': True}

    connector.tool(read_only=False, summary='I ask for a film', ask=ask, button=button)(media_request)


# --- The service ----------------------------------------------------------------------------


def test_a_service_for_a_kit_version_that_does_not_exist_is_refused() -> None:
    assert refusal(lambda: serve('test-family', kit=2)) == (
        "service 'test-family': built for kit 2, and this kit speaks kit 1"
    )


@pytest.mark.parametrize('name', ['', '   ', 'test\nfamily'])
def test_a_service_name_is_one_line_that_is_not_empty(name: str) -> None:
    assert refusal(lambda: serve(name, kit=1)) == f'service {name!r}: name must be one line that is not empty'


def test_every_problem_with_a_service_is_named_at_once() -> None:
    assert refusal(lambda: serve('', kit=2)) == (
        "service '': built for kit 2, and this kit speaks kit 1; name must be one line that is not empty"
    )


def test_a_service_keeps_its_name_and_kit() -> None:
    service = serve('test-family', kit=1)

    assert (service.name, service.kit) == ('test-family', 1)


# --- Connectors -----------------------------------------------------------------------------


@pytest.mark.parametrize('connector_id', ['Media', '1media', 'me-dia', '', 'a' * 33])
def test_a_connector_id_is_lowercase_letters_digits_and_underscores_at_most_32(connector_id: str) -> None:
    assert refusal(lambda: a_connector(connector_id)) == (
        f'connector {connector_id!r}: connector id {connector_id!r} must be lowercase letters, digits and _, '
        'start with a letter, at most 32 long'
    )


def test_a_connector_id_of_exactly_32_characters_is_fine() -> None:
    assert a_connector('a' * 32).id == 'a' * 32


def test_two_connectors_may_not_share_an_id() -> None:
    first, second = a_connector(), a_connector()

    assert refusal(lambda: serve('test-family', first, second, kit=1)) == (
        "service 'test-family': two connectors are named 'media'"
    )


def test_a_connector_says_who_may_have_it_from_the_four_audiences() -> None:
    assert refusal(lambda: Connector('media', 'Films', for_='kids', png=PNG)) == (
        "connector 'media': for 'kids' must be one of everyone, adults, owner, children-with-permission"
    )


@pytest.mark.parametrize('audience', ['everyone', 'adults', 'owner', 'children-with-permission'])
def test_each_of_the_four_audiences_is_accepted(audience: str) -> None:
    assert Connector('media', 'Films', for_=audience, png=PNG).for_ == audience


@pytest.mark.parametrize('description', ['', '   ', 'Films\nand series'])
def test_a_connector_description_is_one_line_that_is_not_empty(description: str) -> None:
    assert refusal(lambda: Connector('media', description, for_='everyone', png=PNG)) == (
        "connector 'media': description must be one line that is not empty"
    )


def test_a_service_has_at_most_one_main_connector() -> None:
    media = Connector('media', 'Films', for_='everyone', png=PNG, main=True)
    notes = Connector('notes', 'Notes', for_='everyone', png=PNG, main=True)

    assert refusal(lambda: serve('test-family', media, notes, kit=1)) == (
        "service 'test-family': a service has at most one main connector"
    )


def test_a_connector_keeps_what_it_was_declared_with() -> None:
    connector = Connector('notes', 'The family notes', for_='adults', png=PNG, main=True, opt_in=True)

    assert (connector.id, connector.description, connector.for_, connector.main, connector.opt_in, connector.tools) == (
        'notes',
        'The family notes',
        'adults',
        True,
        True,
        [],
    )
    assert serve('test-family', connector, kit=1).connectors == [connector]


# --- Every tool ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('summary', 'wrong'),
    [
        ('Looks up films', 'summary must start with "I ", in Marcel\'s voice'),
        ('I look up films\nand series', 'summary must be one line that is not empty'),
        ('I ' + 'x' * 159, 'summary must be at most 160 characters, it has 161'),
        (
            'looks up\nfilms',
            'summary must be one line that is not empty; summary must start with "I ", in Marcel\'s voice',
        ),
    ],
)
def test_a_summary_is_one_line_of_at_most_160_characters_that_starts_with_i(summary: str, wrong: str) -> None:
    assert refusal(lambda: declare_reader(a_connector(), summary=summary)) == f'media.media_search: {wrong}'


def test_a_summary_of_exactly_160_characters_is_fine() -> None:
    declare_reader(a_connector(), summary='I ' + 'x' * 158)


def test_a_writing_tool_follows_the_summary_rules_too() -> None:
    connector = a_connector()

    def media_request(title: str) -> Answer:
        """Ask for a film."""
        return {'ok': True}

    assert refusal(
        lambda: connector.tool(read_only=False, summary='Asks for a film', ask='Request {title}?', button='Request')(
            media_request
        )
    ) == ('media.media_request: summary must start with "I ", in Marcel\'s voice')


@pytest.mark.parametrize('docstring', [None, '', '   '])
def test_a_tool_needs_a_description_for_the_ai(docstring: str | None) -> None:
    def media_search(title: str) -> Answer:
        return {'ok': True}

    media_search.__doc__ = docstring

    assert refusal(lambda: a_connector().tool(read_only=True, summary='I look up films')(media_search)) == (
        'media.media_search: needs a docstring: it is the description for the AI'
    )


def test_a_tool_without_a_return_type_is_refused() -> None:
    def media_search(title: str):
        """Find a film."""
        return {'ok': True}

    assert refusal(lambda: a_connector().tool(read_only=True, summary='I look up films')(media_search)) == (
        'media.media_search: its return type must be a typed shape (a TypedDict or a pydantic model)'
    )


@pytest.mark.parametrize('shape', [dict, str, list[str], None])
def test_a_tool_whose_answer_is_not_a_typed_shape_is_refused(shape: object) -> None:
    def media_search(title: str):
        """Find a film."""

    media_search.__annotations__['return'] = shape

    assert refusal(lambda: a_connector().tool(read_only=True, summary='I look up films')(media_search)) == (
        'media.media_search: its return type must be a typed shape (a TypedDict or a pydantic model)'
    )


def test_a_pydantic_model_is_a_typed_shape() -> None:
    def media_search(title: str) -> ModelAnswer:
        """Find a film."""
        return ModelAnswer(ok=True)

    assert a_connector().tool(read_only=True, summary='I look up films')(media_search) is media_search


@pytest.mark.parametrize('name', ['search', 'notes_search', 'media_', 'media_Search', 'media_search-all'])
def test_a_tool_is_named_after_its_connector_then_a_verb(name: str) -> None:
    assert refusal(lambda: declare_reader(a_connector(), name=name)) == (
        f'media.{name}: tool name {name!r} must be media_<verb>: lowercase letters, digits and _'
    )


def test_tool_names_are_unique_across_the_whole_service() -> None:
    media_x, media = a_connector('media_x'), a_connector('media')
    declare_reader(media_x, name='media_x_list')
    declare_reader(media, name='media_x_list')

    assert refusal(lambda: serve('test-family', media_x, media, kit=1)) == (
        "service 'test-family': two tools are named 'media_x_list'"
    )


def test_a_connector_holds_at_most_ten_tools() -> None:
    connector = a_connector()
    for number in range(10):
        declare_reader(connector, name=f'media_tool{number}')

    assert refusal(lambda: declare_reader(connector, name='media_tool10')) == (
        "media.media_tool10: connector 'media' may hold at most 10 tools"
    )


def test_at_most_one_reading_tool_in_a_service_starts_loaded() -> None:
    media, notes = a_connector('media'), a_connector('notes')
    declare_reader(media, starts_loaded=True)
    declare_reader(notes, name='notes_list', starts_loaded=True)

    assert refusal(lambda: serve('test-family', media, notes, kit=1)) == (
        "service 'test-family': only one tool may start loaded, and these do: media_search, notes_list"
    )


def test_a_writing_tool_does_not_take_the_one_place_to_start_loaded() -> None:
    media, notes = a_connector('media'), a_connector('notes')
    declare_writer(media)
    declare_reader(notes, name='notes_list', starts_loaded=True)

    service = serve('test-family', media, notes, kit=1)

    assert [tool.starts_loaded for connector in service.connectors for tool in connector.tools] == [False, True]


def test_a_tool_that_changes_something_is_never_the_members_own_source() -> None:
    def media_request(title: str) -> Answer:
        """Ask for a film."""
        return {'ok': True}

    connector: Any = a_connector()
    declare = connector.tool(
        read_only=False, summary='I ask for a film', ask='Request {title}?', button='Request', own_source=True
    )

    assert refusal(lambda: declare(media_request)) == (
        "media.media_request: changes something, and only a reading tool may be the member's own source"
    )
    assert connector.tools == []


def test_the_decorator_gives_back_the_function_itself_so_it_can_still_be_called() -> None:
    def media_search(title: str) -> Answer:
        """Find a film."""
        return {'ok': True}

    assert a_connector().tool(read_only=True, summary='I look up films')(media_search)('Up') == {'ok': True}


# --- Writing tools: the question and the button ------------------------------------------------


@pytest.mark.parametrize(
    ('missing', 'wrong'),
    [
        ('ask', 'needs ask=, the question the member is asked'),
        ('button', 'needs button=, the words on the yes button'),
    ],
)
def test_a_writing_tool_without_its_question_or_button_is_refused(missing: str, wrong: str) -> None:
    def media_request(title: str) -> Answer:
        """Ask for a film."""
        return {'ok': True}

    settings = {'ask': 'Request {title}?', 'button': 'Request'}
    del settings[missing]
    tool: Any = a_connector().tool

    assert refusal(lambda: tool(read_only=False, summary='I ask for a film', **settings)(media_request)) == (
        f'media.media_request: {wrong}'
    )


def test_a_question_of_at_most_200_characters_is_fine_and_201_is_not() -> None:
    declare_writer(a_connector(), ask='R' * 200)

    assert refusal(lambda: declare_writer(a_connector(), ask='R' * 201)) == (
        'media.media_request: ask must be at most 200 characters, it has 201'
    )


@pytest.mark.parametrize(
    ('ask', 'wrong'),
    [
        ('Request {name}?', "ask: {name} is not one of this tool's arguments (kind, title)"),
        ('Request {0}?', "ask: {0} is not one of this tool's arguments (kind, title)"),
        ('Request {title!r}?', "ask: {title!r} is not one of this tool's arguments (kind, title)"),
        ('Request {title:>5}?', "ask: {title:>5} is not one of this tool's arguments (kind, title)"),
        ('Request {}?', "ask: {} is not one of this tool's arguments (kind, title)"),
        ('Request {title?', 'ask has an unmatched {'),
        ('Request title}?', 'ask has an unmatched }'),
        ('Request {title}[ as a [{kind}]]?', 'ask has an optional part inside another; ask has an unmatched ]'),
        ('Request {title}[ as a {kind}?', 'ask has an unclosed ['),
        ('Request {title}] as a {kind}?', 'ask has an unmatched ]'),
        ('Request [it] now]?', 'ask has an unmatched ]'),
    ],
)
def test_a_question_uses_only_argument_blanks_and_optional_parts(ask: str, wrong: str) -> None:
    assert refusal(lambda: declare_writer(a_connector(), ask=ask)) == f'media.media_request: {wrong}'


def test_a_question_with_an_optional_part_naming_an_argument_is_fine() -> None:
    declare_writer(a_connector(), ask='Request {title}[ as a {kind}] for the family?')


@pytest.mark.parametrize(
    ('button', 'wrong'),
    [
        ('Yes please request it', 'button must be at most 3 words'),
        ('Requestrequestrequest now', 'button must be at most 24 characters'),
        ('No', "button 'No' must say yes: not a negation"),
        ("Don't send", 'button "Don\'t send" must say yes: not a negation'),
        ('Cancel', "button 'Cancel' must say yes: not a negation"),
        ('Never mind', "button 'Never mind' must say yes: not a negation"),
        ('Do not add', "button 'Do not add' must say yes: not a negation"),
        ('', 'needs button=, the words on the yes button'),
    ],
)
def test_a_button_is_a_few_words_and_never_a_negation(button: str, wrong: str) -> None:
    assert refusal(lambda: declare_writer(a_connector(), button=button)) == f'media.media_request: {wrong}'


def test_a_button_of_three_words_and_24_characters_is_fine() -> None:
    declare_writer(a_connector(), button='Request this filmmmmmmmm')
