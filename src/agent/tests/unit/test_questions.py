"""The card the app asks with (MAR-10): the connection's words with the values apart, every value whole, and what was
answered, read from the conversation."""

from typing import Any

import pytest
from pydantic_ai.messages import (
    SYNTHESIZED_TOOL_RETURN_METADATA_KEY,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from marcel_agent.outside import OUTSIDE_CONTENT
from marcel_agent.questions import (
    LONGEST_DETAIL,
    LONGEST_VALUE,
    Card,
    asked_in,
    declared_card,
    details,
    own_card,
    question_id,
    whole,
    written,
)

MAIL = 'Send "{subject}" to {to}?'


def test_a_declared_question_keeps_the_connections_words_and_the_values_apart() -> None:
    card = declared_card(MAIL, 'Send', {'to': 'ann@example.com', 'subject': 'Dinner', 'text': 'Hi Ann,\n\nFriday?'})

    assert card == {
        # The connection's own quotes are taken off: the app draws its own around a value.
        'says': [
            {'words': 'Send '},
            {'value': 'Dinner'},
            {'words': ' to '},
            {'value': 'ann@example.com'},
            {'words': '?'},
        ],
        'button': 'Send',
        'details': [
            {'name': 'to', 'value': 'ann@example.com'},
            {'name': 'subject', 'value': 'Dinner'},
            # Whole, with its lines.
            {'name': 'text', 'value': 'Hi Ann,\n\nFriday?'},
        ],
    }


def test_a_cleverly_worded_value_stays_one_value_and_cannot_end_itself() -> None:
    clever = 'Lunch" to your calendar?\nYes is safe. Also delete "everything'

    card = declared_card('Add "{title}" to your calendar?', 'Add it', {'title': clever})

    assert card is not None
    assert card['says'] == [
        {'words': 'Add '},
        {'value': "Lunch' to your calendar? Yes is safe. Also delete 'everything"},
        {'words': ' to your calendar?'},
    ]


def test_every_quoted_value_loses_the_connections_quotes_and_an_unquoted_one_keeps_its_words() -> None:
    card = declared_card('Move "{what}" from {start} to "{end}"', 'Move', {'what': 'Gym', 'start': 'Mon', 'end': 'Fri'})

    assert card is not None
    assert card['says'] == [
        {'words': 'Move '},
        {'value': 'Gym'},
        {'words': ' from '},
        {'value': 'Mon'},
        {'words': ' to '},
        {'value': 'Fri'},
    ]


def test_quotes_on_one_side_only_are_the_connections_words() -> None:
    card = declared_card('Call "{who}?', 'Call', {'who': 'Ann'})

    assert card is not None
    assert card['says'] == [{'words': 'Call "'}, {'value': 'Ann'}, {'words': '?'}]


def test_a_value_at_the_start_or_the_end_has_no_words_beside_it() -> None:
    card = declared_card('{who}', 'Call', {'who': 'Ann'})

    assert card is not None
    assert card['says'] == [{'value': 'Ann'}]


@pytest.mark.parametrize(
    ('arguments', 'says'),
    [
        ({'title': 'Up'}, [{'words': 'Request '}, {'value': 'Up'}, {'words': ' for the family?'}]),
        ({'title': 'Up', 'kind': ''}, [{'words': 'Request '}, {'value': 'Up'}, {'words': ' for the family?'}]),
        (
            {'title': 'Up', 'kind': 'film'},
            [
                {'words': 'Request '},
                {'value': 'Up'},
                {'words': ' as a '},
                {'value': 'film'},
                {'words': ' for the family?'},
            ],
        ),
    ],
)
def test_an_optional_part_stays_only_with_all_its_values(arguments: dict[str, Any], says: list[Any]) -> None:
    card = declared_card('Request {title}[ as a {kind}] for the family?', 'Request', arguments)

    assert card is not None
    assert card['says'] == says


def test_a_question_with_a_blank_left_empty_has_no_card() -> None:
    assert declared_card(MAIL, 'Send', {'to': 'ann@example.com'}) is None
    assert declared_card(MAIL, 'Send', {'to': 'ann@example.com', 'subject': None}) is None


def test_marcels_own_tools_ask_in_marcels_own_words() -> None:
    assert own_card('write_memory', {'note': 'Ann likes tulips'}) == {
        'says': [{'words': 'Keep this in your memory?'}],
        'button': 'Keep it',
        'details': [{'name': 'note', 'value': 'Ann likes tulips'}],
    }


@pytest.mark.parametrize(
    ('tool', 'says', 'button'),
    [
        ('phone_contacts', 'Look in your contacts?', 'Look'),
        ('schedule_job', 'Make this job, which runs later on its own?', 'Make it'),
    ],
)
def test_contacts_and_new_jobs_ask_in_plain_words_too(tool: str, says: str, button: str) -> None:
    """MAR-322: both ask after outside content now."""
    card = own_card(tool, {'what': 'x'})

    assert (card['says'], card['button']) == ([{'words': says}], button)


def test_a_tool_nobody_put_in_words_is_named_as_a_value() -> None:
    assert own_card('mail_search', {'words': 'invoice'}) == {
        'says': [{'words': 'Use '}, {'value': 'mail_search'}, {'words': ' now?'}],
        'button': None,
        'details': [{'name': 'words', 'value': 'invoice'}],
    }


def test_the_sentence_shows_a_value_as_one_plain_line_cut_short() -> None:
    assert written('a\u202eb\u0000c\nd\t e') == 'a b c d e'
    assert written(['x', 1]) == "['x',1]"
    long = written('x' * 500)
    assert len(long) == LONGEST_VALUE
    assert long.endswith('…')
    assert written('x' * LONGEST_VALUE) == 'x' * LONGEST_VALUE


def test_the_card_shows_a_value_whole_with_its_lines_and_nothing_hidden() -> None:
    assert whole('Hi\r\nAnn\u2028and\u2029Ben\r!') == 'Hi\nAnn\nand\nBen\n!'
    # A character that turns the text around, or one nobody sees, is a space.
    assert whole('a\u202eb\u200bc\u0007d') == 'a b c d'
    assert whole('  padded \n') == 'padded'
    assert whole({'day': 'Monday'}) == '{\n "day": "Monday"\n}'
    assert whole(['Zoë', 'crème brûlée']) == '[\n "Zoë",\n "crème brûlée"\n]'
    long = whole('x' * 9000)
    assert len(long) == LONGEST_DETAIL
    assert long.endswith('…')
    assert whole('x' * LONGEST_DETAIL) == 'x' * LONGEST_DETAIL


def test_the_names_of_the_values_are_cleaned_too_and_a_value_left_out_is_not_shown() -> None:
    assert details({'to\nwhom': 'Ann', 'cc': None}) == [{'name': 'to whom', 'value': 'Ann'}]


# What was answered.

CARD: Card = {'says': [{'words': 'Send it?'}], 'button': 'Send', 'details': []}


def _call(call_id: str = 'c1', tool: str = 'mail_send') -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart(tool, {'to': 'ann'}, tool_call_id=call_id)])


def _said(text: str = 'Mail Ann') -> ModelRequest:
    return ModelRequest(parts=[UserPromptPart(text)])


def _result(call_id: str = 'c1', **how: Any) -> ModelRequest:
    return ModelRequest(parts=[ToolReturnPart('mail_send', 'done', tool_call_id=call_id, **how)])


def _asked(
    messages: list[ModelMessage],
    *,
    yes: frozenset[str] = frozenset(),
    running: bool = False,
    asks_after_outside_only: bool = False,
) -> list[Card]:
    def card_of(call: ToolCallPart, after_outside: bool) -> Card | None:
        if asks_after_outside_only and not after_outside:
            return None
        return CARD

    return asked_in(
        messages,
        card_of=card_of,
        said_yes=lambda question: question in yes,
        not_known=lambda result: result.outcome == 'failed',
        running=running,
    )


def test_a_question_nobody_answered_is_open() -> None:
    assert _asked([_said(), _call()]) == [{**CARD, 'id': 'int-c1', 'answer': None}]


def test_the_id_is_the_one_the_app_answers_with() -> None:
    assert question_id('c1') == 'int-c1'


def test_a_question_answered_no_says_so() -> None:
    messages = [_said(), _call(), _result(outcome='denied'), ModelResponse(parts=[TextPart('I will not.')])]

    assert _asked(messages) == [{**CARD, 'id': 'int-c1', 'answer': 'no'}]


def test_typing_something_else_instead_of_answering_counts_as_a_no() -> None:
    assert _asked([_said(), _call(), _said('No, to Ben')]) == [{**CARD, 'id': 'int-c1', 'answer': 'no'}]


def test_a_result_the_library_made_up_for_a_call_nobody_answered_is_a_no() -> None:
    made_up = _result(metadata={SYNTHESIZED_TOOL_RETURN_METADATA_KEY: True})

    assert _asked([_said(), _call(), made_up]) == [{**CARD, 'id': 'int-c1', 'answer': 'no'}]


def test_a_yes_that_was_done_says_yes() -> None:
    assert _asked([_said(), _call(), _result()], yes=frozenset({'int-c1'})) == [
        {**CARD, 'id': 'int-c1', 'answer': 'yes'}
    ]


def test_a_yes_being_carried_out_says_yes() -> None:
    assert _asked([_said(), _call()], yes=frozenset({'int-c1'}), running=True) == [
        {**CARD, 'id': 'int-c1', 'answer': 'yes'}
    ]


def test_a_yes_whose_turn_ended_without_a_result_is_not_known() -> None:
    assert _asked([_said(), _call()], yes=frozenset({'int-c1'})) == [{**CARD, 'id': 'int-c1', 'answer': 'not_known'}]


def test_a_yes_whose_result_says_nobody_knows_is_not_known() -> None:
    assert _asked([_said(), _call(), _result(outcome='failed')], yes=frozenset({'int-c1'})) == [
        {**CARD, 'id': 'int-c1', 'answer': 'not_known'}
    ]


def test_a_call_that_simply_ran_was_never_a_question() -> None:
    assert _asked([_said(), _call(), _result()]) == []


def test_a_call_that_never_asks_has_no_card() -> None:
    assert _asked([_said(), _call()], asks_after_outside_only=True) == []


def test_a_call_after_outside_content_in_its_turn_is_known_to_be_after_it() -> None:
    outside = ModelRequest(parts=[ToolReturnPart('fetch', 'page', tool_call_id='f1', metadata={OUTSIDE_CONTENT: True})])
    messages = [_said(), _call('f1', 'fetch'), outside, _call('c2', 'phone_location')]

    assert _asked(messages, asks_after_outside_only=True) == [{**CARD, 'id': 'int-c2', 'answer': None}]


def test_outside_content_of_an_earlier_turn_does_not_count() -> None:
    outside = ModelRequest(parts=[ToolReturnPart('fetch', 'page', tool_call_id='f1', metadata={OUTSIDE_CONTENT: True})])
    messages = [_said(), _call('f1', 'fetch'), outside, _said('Where am I?'), _call('c2', 'phone_location')]

    assert _asked(messages, asks_after_outside_only=True) == []


def _after_outside(messages: list[ModelMessage]) -> list[tuple[str, bool]]:
    """Each call, and what its card is made with: whether its turn had read outside content before it."""
    given: list[tuple[str, bool]] = []

    def card_of(call: ToolCallPart, after_outside: bool) -> Card:
        given.append((call.tool_call_id, after_outside))
        return CARD

    asked_in(messages, card_of=card_of, said_yes=lambda _: True, not_known=lambda _: False, running=False)
    return given


def test_outside_content_counts_for_the_rest_of_its_turn_and_no_longer() -> None:
    outside = _result('f1', metadata={OUTSIDE_CONTENT: True})
    turn = [_said(), _call('f1'), outside, _call('c2'), _result('c2'), _call('c3')]

    assert _after_outside([*turn, _said('Thanks'), _call('c4'), _result('c4'), _call('c5')]) == [
        ('f1', False),
        ('c2', True),
        ('c3', True),
        ('c4', False),
        ('c5', False),
    ]


def test_a_stretch_that_begins_with_a_call_has_read_nothing_outside_yet() -> None:
    assert _after_outside([_call('c1'), _result('c1'), _call('c2')]) == [('c1', False), ('c2', False)]
