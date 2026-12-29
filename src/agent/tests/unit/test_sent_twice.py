"""MAR-110: a request that reaches Marcel twice loses nothing already said, and is not carried out again."""

import errno
import logging
import os
from collections.abc import AsyncIterator, Generator
from pathlib import Path
from typing import Any

import pytest
from httpx2 import Response
from pydantic_ai.capabilities import Toolset
from pydantic_ai.messages import (
    INTERRUPTED_TOOL_RETURN_CONTENT,
    SYNTHESIZED_TOOL_RETURN_METADATA_KEY,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolKind,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

from marcel_agent import sent_before
from marcel_agent.agent import MemberDeps
from marcel_agent.config import Settings
from marcel_agent.sent_before import FINGERPRINTS
from tests.support import app_driver
from tests.support.app_driver import AppDriver, events_in, reply_text, start_marcel, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}
MAIN = '/conversation', '/agent'

# Claude keeps one copy of a conversation; any other provider keeps two, with Marcel's own summaries (TwoCopies).
ONE_COPY = Settings(model='anthropic:claude-opus-5-5', fallback_model='none')
TWO_COPIES = Settings(model='openai:gpt-5', fallback_model='none')


@pytest.fixture(params=[ONE_COPY, TWO_COPIES], ids=['one copy', 'two copies'])
def settings(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Every Marcel of the test has the same members' folders: starting a second one is a restart."""
    monkeypatch.setattr(app_driver, 'members_folder', lambda: tmp_path)
    return request.param


@pytest.fixture
def marcel(settings: Settings) -> Generator[AppDriver]:
    with start_marcel(settings) as marcel:
        yield marcel


@pytest.fixture(params=['main conversation', 'side chat'])
def place(request: pytest.FixtureRequest, marcel: AppDriver) -> tuple[str, str]:
    """Where to load what was said, and where to post a turn."""
    if request.param == 'main conversation':
        return MAIN
    side_chat = f'/side-chats/{marcel.start_side_chat("ann")}'
    return side_chat, f'{side_chat}/agent'


def _post(marcel: AppDriver, place: tuple[str, str], body: dict[str, Any]) -> Response:
    return marcel.client.post(place[1], json=body, headers=ANN)


def _said(marcel: AppDriver, place: tuple[str, str]) -> list[tuple[str, Any]]:
    given = marcel.client.get(place[0], headers=ANN).json()
    return [(message['role'], message['content']) for message in given['messages']]


ALREADY_HERE = (
    409,
    {'detail': 'Marcel already has this message. Load the conversation to see it, or send it as a new message.'},
)

SWIMMING_AND_OTHER = [
    ('user', 'Swimming at five'),
    ('assistant', 'Heard 1. Last: Swimming at five'),
    ('user', 'Other'),
    ('assistant', 'Heard 2. Last: Other'),
]


def test_a_message_sent_again_after_another_cuts_nothing_and_is_not_answered_again(
    marcel: AppDriver, place: tuple[str, str]
) -> None:
    swimming = turn_body('Swimming at five')
    _post(marcel, place, swimming)
    _post(marcel, place, turn_body('Other'))
    asked_of_the_model = len(marcel.model.sent)

    again = _post(marcel, place, swimming)

    assert (again.status_code, again.json()) == ALREADY_HERE
    assert _said(marcel, place) == SWIMMING_AND_OTHER
    assert len(marcel.model.sent) == asked_of_the_model


def test_a_message_sent_again_after_a_restart_cuts_nothing_and_is_not_answered_again(
    marcel: AppDriver, place: tuple[str, str], settings: Settings
) -> None:
    swimming = turn_body('Swimming at five')
    _post(marcel, place, swimming)
    _post(marcel, place, turn_body('Other'))

    with start_marcel(settings) as restarted:
        assert _post(restarted, place, swimming).status_code == 409
        assert _said(restarted, place) == SWIMMING_AND_OTHER
        assert restarted.model.sent == []


def test_the_latest_message_sent_again_gets_the_reply_there_already_is(
    marcel: AppDriver, place: tuple[str, str]
) -> None:
    swimming = turn_body('Swimming at five')
    first = _post(marcel, place, swimming)

    again = _post(marcel, place, swimming)

    # The same events: a sign of life that a starved server sent the first time between them is no part of the reply.
    assert (again.status_code, events_in(again.text)) == (200, events_in(first.text))
    assert again.headers['content-type'] == first.headers['content-type']
    assert len(marcel.model.sent) == 1
    assert _said(marcel, place) == SWIMMING_AND_OTHER[:2]


def test_a_message_sent_again_while_it_is_being_answered_gets_that_answer(
    marcel: AppDriver, place: tuple[str, str]
) -> None:
    swimming = turn_body('Swimming at five')
    marcel.model.hold()
    with marcel.client.stream('POST', place[1], json=swimming, headers=ANN) as first:
        next(first.iter_text())

    with marcel.client.stream('POST', place[1], json=swimming, headers=ANN) as again:
        assert again.status_code == 200
        marcel.let_marcel_finish()
        heard = reply_text(''.join(again.iter_text()))

    assert heard == 'Heard 1. Last: Swimming at five'
    assert len(marcel.model.sent) == 1
    assert _said(marcel, place) == SWIMMING_AND_OTHER[:2]


def test_an_earlier_message_sent_again_while_another_is_being_answered_is_refused(
    marcel: AppDriver, place: tuple[str, str]
) -> None:
    swimming = turn_body('Swimming at five')
    _post(marcel, place, swimming)
    marcel.model.hold()
    with marcel.client.stream('POST', place[1], json=turn_body('Other'), headers=ANN) as other:
        next(other.iter_text())

    again = _post(marcel, place, swimming)
    marcel.let_marcel_finish()
    marcel.client.get(place[1], headers=ANN)

    assert (again.status_code, again.json()) == ALREADY_HERE
    assert _said(marcel, place) == SWIMMING_AND_OTHER


def test_a_message_whose_turn_failed_is_not_run_again_by_the_same_id(marcel: AppDriver, place: tuple[str, str]) -> None:
    """Nothing of a failed turn is in the conversation, but it may have done something outside."""
    swimming = turn_body('Swimming at five')
    marcel.model.break_next_reply()
    failed = _post(marcel, place, swimming)
    at_once = _post(marcel, place, swimming)
    _post(marcel, place, turn_body('Other'))

    later = _post(marcel, place, swimming)

    assert events_in(failed.text)[-1]['type'] == 'RUN_ERROR'
    assert events_in(at_once.text) == events_in(failed.text)
    assert (later.status_code, later.json()) == ALREADY_HERE
    assert len(marcel.model.sent) == 2
    # What the app's "Try again" does: the same words as a new message.
    assert reply_text(_post(marcel, place, turn_body('Swimming at five')).text) == 'Heard 2. Last: Swimming at five'


def test_a_message_whose_turn_was_cut_off_by_a_restart_is_not_run_again_by_the_same_id(
    marcel: AppDriver, place: tuple[str, str], settings: Settings
) -> None:
    swimming = turn_body('Swimming at five')
    marcel.model.hold()
    with marcel.client.stream('POST', place[1], json=swimming, headers=ANN) as first:
        next(first.iter_text())

    with start_marcel(settings) as restarted:
        again = _post(restarted, place, swimming)

        assert (again.status_code, again.json()) == ALREADY_HERE
        assert restarted.model.sent == []
        # Beside the line that the reply was cut off (BE-7): in a side chat the message, once (MAR-313), in the
        # conversation nothing. Nothing of the reply.
        shown = restarted.client.get(place[0], headers=ANN).json()['messages']
        kept = ['Swimming at five'] if place[0].startswith('/side-chats') else []
        assert [message['content'] for message in shown if message['role'] != 'activity'] == kept


def test_a_message_refused_because_marcel_was_busy_can_be_sent_again_by_the_same_id(
    marcel: AppDriver, place: tuple[str, str]
) -> None:
    """Its turn never began, so nothing was done."""
    other = turn_body('Other')
    marcel.model.hold()
    with marcel.client.stream('POST', place[1], json=turn_body('Swimming at five'), headers=ANN) as first:
        next(first.iter_text())
    assert _post(marcel, place, other).json()['detail'].startswith('Marcel is still answering your last message')
    marcel.let_marcel_finish()
    marcel.client.get(place[1], headers=ANN)

    _post(marcel, place, other)

    assert _said(marcel, place) == SWIMMING_AND_OTHER


def test_the_same_yes_twice_sends_one_mail(marcel: AppDriver) -> None:
    """An answer to a question carries no message: the request is known by its run id."""
    question = marcel.ask_marcel_to_send_a_mail('ann')
    yes = turn_body('')
    yes['messages'] = []
    yes['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': {'approved': True}}]
    with marcel.agent.override(model=TestModel(call_tools=['send_mail'])):
        first = _post(marcel, MAIN, yes)
        again = _post(marcel, MAIN, yes)

    assert len(marcel.outbox) == 1
    assert events_in(again.text) == events_in(first.text)


def test_the_same_no_twice_gets_the_reply_there_already_is(marcel: AppDriver) -> None:
    """A no carries no message and is not kept as a yes is: only its run id tells that it was had before."""
    no = _answer_body(marcel.ask_marcel_to_send_a_mail('ann'), {'approved': False})

    first = _post(marcel, MAIN, no)
    again = _post(marcel, MAIN, no)

    assert events_in(first.text)[-1]['type'] == 'RUN_FINISHED'
    # The same events: a sign of life that a starved server sent the first time between them is no part of the reply.
    assert (again.status_code, events_in(again.text)) == (200, events_in(first.text))
    assert marcel.outbox == []


async def _breaks(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """The model's service goes down after the mail went out."""
    raise RuntimeError('the model went away')


async def _breaks_stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    raise RuntimeError('the model went away')
    yield ''  # pragma: no cover


BROKEN = FunctionModel(_breaks, stream_function=_breaks_stream, model_name='broken')


async def _at_the_daily_limit(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """The member's day runs out on the model call after the mail went out."""
    raise SpendLimitExceeded("Budget 'daily' exceeded: spent $1.01 of $1.00")


async def _at_the_daily_limit_stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    raise SpendLimitExceeded("Budget 'daily' exceeded: spent $1.01 of $1.00")
    yield ''  # pragma: no cover


AT_THE_DAILY_LIMIT = FunctionModel(
    _at_the_daily_limit, stream_function=_at_the_daily_limit_stream, model_name='at the daily limit'
)


def _answer_body(question: str, payload: object) -> dict[str, Any]:
    """The app's answer to a question: no message, the question's id, and a run id of its own."""
    body = turn_body('')
    body['messages'] = []
    body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': payload}]
    return body


def _yes_body(question: str) -> dict[str, Any]:
    return _answer_body(question, {'approved': True})


def _no(marcel: AppDriver, question: str) -> Response:
    return marcel.client.post('/agent', json=_answer_body(question, {'approved': False}), headers=ANN)


def _yes(marcel: AppDriver, question: str) -> Response:
    """The member's yes, as a new request sends it: with a new run id."""
    return marcel.client.post('/agent', json=_yes_body(question), headers=ANN)


MAY_HAVE_BEEN_DONE = 'may have been done'


def test_a_yes_whose_turn_failed_after_the_mail_went_out_is_not_carried_out_again(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    with marcel.agent.override(model=BROKEN):
        failed = _yes(marcel, question)
        again = _yes(marcel, question)

    assert events_in(failed.text)[-1]['type'] == 'RUN_ERROR'
    assert len(marcel.outbox) == 1
    # Not "try again": the mail did go out.
    assert events_in(failed.text)[-1]['message'] == (
        "Something went wrong on Marcel's side, so this was not finished. "
        'What you said yes to may have been done, and it will not be done again.'
    )
    assert MAY_HAVE_BEEN_DONE in again.text


def test_a_yes_whose_turn_took_too_long_after_the_mail_went_out_is_not_carried_out_again(
    settings: Settings,
) -> None:
    ten_minutes = 600
    with start_marcel(
        Settings(model=settings.model, fallback_model='none', max_seconds_per_turn=ten_minutes)
    ) as marcel:
        question = marcel.ask_marcel_to_send_a_mail('ann')
        # The mail goes out on the yes; the scripted reply after it stays mid-sentence, as the time-limit test does.
        marcel.model.hold()
        arrived = ''
        with marcel.client.stream('POST', '/agent', json=_yes_body(question), headers=ANN) as started:
            for piece in started.iter_text():
                arrived += piece
                if 'TEXT_MESSAGE_CONTENT' in arrived:
                    break
        marcel.let_the_server_wait(ten_minutes)
        stuck = marcel.get_turn(token='ann-app-token')
        again = _yes(marcel, question)

    assert events_in(stuck.text)[-1]['type'] == 'RUN_ERROR'
    assert len(marcel.outbox) == 1
    # Not "try again": what was done is kept (MAR-226).
    assert events_in(stuck.text)[-1]['message'] == (
        'Marcel took too long to answer and was stopped. What it did and wrote so far is kept. '
        'What you said yes to may have been done, and it will not be done again.'
    )
    assert MAY_HAVE_BEEN_DONE in again.text


def test_a_yes_cut_off_by_a_restart_after_the_mail_went_out_is_not_carried_out_again(
    marcel: AppDriver, settings: Settings
) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    marcel.model.hold()
    # The mail goes out before Marcel's first words, which are waited for before the server stops.
    arrived = ''
    with marcel.client.stream('POST', '/agent', json=_yes_body(question), headers=ANN) as started:
        for piece in started.iter_text():
            arrived += piece
            if 'TEXT_MESSAGE_CONTENT' in arrived:
                break

    with start_marcel(settings) as restarted:
        shown = restarted.client.get('/conversation', headers=ANN).json()['messages']
        again = _yes(restarted, question)

    assert len(marcel.outbox) == 1
    assert restarted.outbox == []
    assert (again.status_code, MAY_HAVE_BEEN_DONE in again.text) == (409, True)
    # One account of it, not two that disagree: the line about the restart speaks of the yes, as the refusal does.
    lines = [message['content']['text'] for message in shown if message['role'] == 'activity']
    assert len(lines) == 1
    assert 'your yes of' in lines[0]
    assert 'what you said yes to may have been done, and it will not be done again' in lines[0]


def test_when_the_member_types_after_a_yes_that_failed_the_model_is_told_it_may_have_been_done(
    marcel: AppDriver,
) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    with marcel.agent.override(model=BROKEN):
        _yes(marcel, question)

    marcel.say('ann', 'Other')

    told = [
        part.content
        for message in marcel.model.sent[-1][1]
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]
    assert any(MAY_HAVE_BEEN_DONE in str(content) for content in told)
    assert not any('interrupted before a result' in str(content) for content in told)


def _tool_returns_told(marcel: AppDriver) -> list[str]:
    """What the model was told, in the last request, of the tool calls before it."""
    return [
        str(part.content)
        for message in marcel.model.sent[-1][1]
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]


NOT_DONE = 'was not done'


def test_when_the_member_types_past_a_question_the_model_is_told_it_was_not_done(marcel: AppDriver) -> None:
    marcel.ask_marcel_to_send_a_mail('ann')

    marcel.say('ann', 'Never mind, what is the weather')

    told = _tool_returns_told(marcel)
    assert marcel.outbox == []
    assert any(NOT_DONE in content for content in told), told
    assert not any(MAY_HAVE_BEEN_DONE in content for content in told), told


def test_a_question_typed_past_is_still_told_as_not_done_on_the_turn_after(marcel: AppDriver) -> None:
    """The library keeps its own words for the open call in the conversation; they are reworded on every turn."""
    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.say('ann', 'Never mind')

    marcel.say('ann', 'What is the weather')

    told = _tool_returns_told(marcel)
    assert any(NOT_DONE in content for content in told), told
    assert not any(MAY_HAVE_BEEN_DONE in content or 'interrupted before' in content for content in told), told


def test_a_yes_that_failed_is_still_told_as_maybe_done_on_the_turn_after(marcel: AppDriver) -> None:
    """By then the library's own words stand in the conversation, and the yes is looked up again by the call's id."""
    question = marcel.ask_marcel_to_send_a_mail('ann')
    with marcel.agent.override(model=BROKEN):
        _yes(marcel, question)
    marcel.say('ann', 'Other')

    marcel.say('ann', 'What is the weather')

    told = _tool_returns_told(marcel)
    assert any(MAY_HAVE_BEEN_DONE in content for content in told), told
    assert not any(NOT_DONE in content or INTERRUPTED_TOOL_RETURN_CONTENT in content for content in told), told


RESERVES_A_TABLE = ToolKind('marcel_tests', 'reserves_a_table')


def test_the_model_is_sent_a_closing_return_that_belongs_to_the_open_call_and_is_marked_as_made_up(
    settings: Settings,
) -> None:
    """All of the call it closes, not only the words: its tool, its kind and its moment. Marked as cut off, so it does
    not pass for a success, and as made up, so it does not pass for what a tool sent."""
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain(requires_approval=True, tool_kind=RESERVES_A_TABLE)
    def reserve_table() -> str:
        """Reserve a table."""
        return 'reserved'  # pragma: no cover

    with start_marcel(settings, connections=[Toolset(tools)]) as marcel:
        with marcel.agent.override(model=TestModel(call_tools=['reserve_table'])):
            _post(marcel, MAIN, turn_body('Reserve a table'))
        marcel.say('ann', 'Never mind')

    sent = marcel.model.sent[-1][1]
    [(response, call)] = [
        (message, part)
        for message in sent
        if isinstance(message, ModelResponse)
        for part in message.parts
        if isinstance(part, ToolCallPart)
    ]
    [closing] = [part for message in sent for part in message.parts if isinstance(part, ToolReturnPart)]
    assert (closing.tool_name, closing.tool_call_id) == ('reserve_table', call.tool_call_id)
    assert closing.tool_kind == RESERVES_A_TABLE.id
    assert closing.timestamp == response.timestamp
    assert closing.outcome == 'interrupted'
    assert closing.metadata == {SYNTHESIZED_TOOL_RETURN_METADATA_KEY: True}
    assert NOT_DONE in str(closing.content)


def test_what_a_tool_itself_said_is_not_reworded_even_in_the_words_of_the_library(settings: Settings) -> None:
    """The tool ran and this is its result: telling the model it was not done would be untrue."""
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain
    def ask_the_boiler() -> str:
        """Ask the boiler."""
        return INTERRUPTED_TOOL_RETURN_CONTENT

    with start_marcel(settings, connections=[Toolset(tools)]) as marcel:
        with marcel.agent.override(model=TestModel(call_tools=['ask_the_boiler'])):
            _post(marcel, MAIN, turn_body('How is the boiler?'))
        marcel.say('ann', 'And now?')

    assert _tool_returns_told(marcel) == [INTERRUPTED_TOOL_RETURN_CONTENT]


def test_a_no_after_a_yes_whose_turn_failed_is_refused_and_says_it_may_have_been_done(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    with marcel.agent.override(model=BROKEN):
        _yes(marcel, question)

    refused = _no(marcel, question)
    marcel.say('ann', 'Did it go?')

    assert (refused.status_code, MAY_HAVE_BEEN_DONE in refused.text) == (409, True)
    assert len(marcel.outbox) == 1
    told = _tool_returns_told(marcel)
    assert any(MAY_HAVE_BEEN_DONE in content for content in told), told
    assert not any('denied' in content for content in told), told


def test_a_no_with_no_yes_before_it_is_carried_out_as_a_no(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    with marcel.agent.override(model=TestModel(call_tools=[])):
        answered = _no(marcel, question)

    assert answered.status_code == 200
    assert events_in(answered.text)[-1]['type'] == 'RUN_FINISHED'
    assert marcel.outbox == []


def test_a_yes_whose_turn_ended_on_the_daily_limit_keeps_that_code_and_says_it_may_have_been_done(
    marcel: AppDriver,
) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    with marcel.agent.override(model=AT_THE_DAILY_LIMIT):
        stopped = _yes(marcel, question)

    told = events_in(stopped.text)[-1]
    assert (told['type'], told['code']) == ('RUN_ERROR', 'daily_limit')
    assert "today's spending limit" in told['message']
    assert MAY_HAVE_BEEN_DONE in told['message']
    assert len(marcel.outbox) == 1


def test_a_malformed_answer_is_not_kept_as_a_yes_and_a_yes_after_it_is_carried_out(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    malformed = marcel.client.post('/agent', json=_answer_body(question, {'approved': 'perhaps'}), headers=ANN)
    with marcel.agent.override(model=TestModel(call_tools=[])):
        yes = _yes(marcel, question)

    assert events_in(malformed.text)[-1]['type'] == 'RUN_ERROR'
    assert MAY_HAVE_BEEN_DONE not in malformed.text
    assert (yes.status_code, len(marcel.outbox)) == (200, 1)


@pytest.mark.parametrize('malformed_first', [True, False])
def test_a_yes_beside_a_malformed_answer_is_not_carried_out_and_can_be_said_again(
    marcel: AppDriver, malformed_first: bool
) -> None:
    """The model library ends such a run before it does anything, so nothing may have been done."""
    question = marcel.ask_marcel_to_send_a_mail('ann')
    both = _yes_body(question)
    other = {'interruptId': 'int-another-question', 'status': 'resolved', 'payload': {'approved': 'perhaps'}}
    both['resume'].insert(0 if malformed_first else 1, other)

    with marcel.agent.override(model=TestModel(call_tools=['send_mail'])):
        refused = _post(marcel, MAIN, both)
        assert marcel.outbox == []
        again = _yes(marcel, question)

    told = events_in(refused.text)[-1]
    assert (told['type'], MAY_HAVE_BEEN_DONE in told['message']) == ('RUN_ERROR', False)
    assert (again.status_code, len(marcel.outbox)) == (200, 1)


def test_a_message_from_before_the_fingerprints_is_known_too(marcel: AppDriver, tmp_path: Path) -> None:
    swimming = turn_body('Swimming at five')
    _post(marcel, MAIN, swimming)
    _post(marcel, MAIN, turn_body('Other'))
    (tmp_path / 'ann' / FINGERPRINTS).unlink()

    again = _post(marcel, MAIN, swimming | {'runId': 'another-run'})

    assert (again.status_code, again.json()) == ALREADY_HERE
    assert _said(marcel, MAIN) == SWIMMING_AND_OTHER


def test_the_same_id_is_another_message_for_another_member_and_in_another_chat(marcel: AppDriver) -> None:
    side_chat = f'/side-chats/{marcel.start_side_chat("ann")}'
    swimming = turn_body('Swimming at five')
    ben = {'Authorization': 'Bearer ben-app-token'}

    replies = [
        _post(marcel, MAIN, swimming),
        _post(marcel, (side_chat, f'{side_chat}/agent'), swimming),
        marcel.client.post('/agent', json=swimming, headers=ben),
    ]

    assert [reply_text(reply.text) for reply in replies] == ['Heard 1. Last: Swimming at five'] * 3
    assert len(marcel.model.sent) == 3


def test_a_client_that_sends_all_it_has_gets_its_new_message_answered(marcel: AppDriver) -> None:
    """As the protocol allows: only what comes after Marcel's last words is new."""
    swimming, other = turn_body('Swimming at five'), turn_body('Other')
    _post(marcel, MAIN, swimming)
    said = {'id': 'shown-by-the-client', 'role': 'assistant', 'content': 'Heard 1. Last: Swimming at five'}

    _post(marcel, MAIN, other | {'messages': [*_messages(swimming), said, *_messages(other)]})

    assert _said(marcel, MAIN) == SWIMMING_AND_OTHER


def test_after_a_failed_turn_such_a_client_gets_its_new_message_answered_too(marcel: AppDriver) -> None:
    """It sends the failed message along, still without an answer after it: the newest one says which turn it is."""
    swimming, other = turn_body('Swimming at five'), turn_body('Other')
    marcel.model.break_next_reply()
    _post(marcel, MAIN, swimming)
    both = other | {'messages': [*_messages(swimming), *_messages(other)]}

    answered = _post(marcel, MAIN, both)
    again = _post(marcel, MAIN, both | {'runId': 'another-run'})

    assert reply_text(answered.text).startswith('Heard ')
    assert events_in(answered.text)[-1]['type'] == 'RUN_FINISHED'
    assert events_in(again.text) == events_in(answered.text)
    # The first of the two went along with an answered turn now, so it is not answered on its own either.
    _post(marcel, MAIN, turn_body('More'))
    assert _post(marcel, MAIN, swimming | {'runId': 'a-third-run'}).json() == ALREADY_HERE[1]


def test_a_new_message_sent_after_one_the_conversation_holds_cuts_nothing(marcel: AppDriver) -> None:
    """Without Marcel's words between them, the model library would go back to the first of the two."""
    swimming, more = turn_body('Swimming at five'), turn_body('More')
    _post(marcel, MAIN, swimming)
    _post(marcel, MAIN, turn_body('Other'))

    _post(marcel, MAIN, more | {'messages': [*_messages(swimming), *_messages(more)]})

    assert _said(marcel, MAIN) == SWIMMING_AND_OTHER


def test_a_known_message_with_empty_words_of_marcel_after_it_cuts_nothing(marcel: AppDriver) -> None:
    """The model library passes over an answer without words, so the message before it counts as sent again."""
    swimming = turn_body('Swimming at five')
    _post(marcel, MAIN, swimming)
    _post(marcel, MAIN, turn_body('Other'))
    nothing_said = {'id': 'empty', 'role': 'assistant', 'content': ''}

    again = _post(marcel, MAIN, turn_body('') | {'messages': [*_messages(swimming), nothing_said]})

    assert again.status_code == 409
    assert _said(marcel, MAIN) == SWIMMING_AND_OTHER


def test_the_fingerprints_hold_no_words_and_no_ids_and_stay_few(
    marcel: AppDriver, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sent_before, 'KEPT', 3)
    bodies = [turn_body('Swimming at five'), turn_body('Other'), turn_body('More')]
    for body in bodies:
        _post(marcel, MAIN, body)

    kept = (tmp_path / 'ann' / FINGERPRINTS).read_text()

    assert [len(line) for line in kept.splitlines()] == [64] * 3
    assert 'Swimming' not in kept
    assert not any(str(body['runId']) in kept for body in bodies)
    # The newest are the ones kept: this one's turn is known without the conversation.
    before = sent_before.SentBefore(marcel.conversations)
    assert before.begun('ann', 'ann', {str(bodies[2]['runId'])})
    assert not before.begun('ann', 'ann', {str(bodies[0]['runId'])})


CANNOT_KEEP = (
    503,
    {'detail': 'Marcel cannot keep track of messages right now, so this one was not answered. Try again later.'},
)


def _refused_without_a_trace(
    marcel: AppDriver, place: tuple[str, str], body: dict[str, Any], log: pytest.LogCaptureFixture
) -> None:
    """The message gets the plain refusal, nothing began, and the owner finds the file in the log."""
    with log.at_level(logging.INFO):
        refused = _post(marcel, place, body)

    assert (refused.status_code, refused.json()) == CANNOT_KEEP
    assert marcel.model.sent == []
    assert marcel.client.get(place[1], headers=ANN).status_code == 204
    assert _said(marcel, place) == []
    [told] = [record for record in log.records if record.name == 'marcel_agent.sent_before']
    assert told.levelno == logging.ERROR
    assert told.getMessage().startswith(f'{marcel.conversations.members_dir / "ann" / FINGERPRINTS} cannot be used')
    assert told.exc_info is not None
    assert 'Swimming' not in log.text

    ben = marcel.client.post('/agent', json=body, headers={'Authorization': 'Bearer ben-app-token'})
    assert reply_text(ben.text) == 'Heard 1. Last: Swimming at five'


def test_while_the_fingerprints_cannot_be_read_a_message_is_refused_and_answered_once_they_can(
    marcel: AppDriver, place: tuple[str, str], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    swimming = turn_body('Swimming at five')
    in_the_way = tmp_path / 'ann' / FINGERPRINTS
    in_the_way.mkdir(parents=True)

    _refused_without_a_trace(marcel, place, swimming, caplog)

    in_the_way.rmdir()
    assert reply_text(_post(marcel, place, swimming).text) == 'Heard 1. Last: Swimming at five'


def test_while_the_fingerprints_cannot_be_written_a_message_is_refused_and_answered_once_they_can(
    marcel: AppDriver,
    place: tuple[str, str],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    swimming = turn_body('Swimming at five')
    replace = os.replace

    def full_for_ann(source: Path, target: Path) -> None:
        if Path(target) == tmp_path / 'ann' / FINGERPRINTS:
            raise OSError(errno.ENOSPC, 'No space left on device')
        replace(source, target)

    with monkeypatch.context() as patched:
        patched.setattr(os, 'replace', full_for_ann)
        _refused_without_a_trace(marcel, place, swimming, caplog)

    assert not (tmp_path / 'ann' / FINGERPRINTS).exists()
    assert reply_text(_post(marcel, place, swimming).text) == 'Heard 1. Last: Swimming at five'


@pytest.mark.parametrize(
    'damage',
    [b'\xff\x00 not a fingerprint \r\n', b'0123456789abcdef', b'{"a": 1}\n' * 2000],
    ids=['nonsense', 'half a line', 'many lines of nonsense'],
)
def test_damaged_lines_among_the_fingerprints_hold_up_nothing_and_are_dropped(
    marcel: AppDriver, tmp_path: Path, damage: bytes
) -> None:
    """The whole lines still count: a failed turn, known by nothing else, is not run again."""
    swimming = turn_body('Swimming at five')
    marcel.model.break_next_reply()
    _post(marcel, MAIN, swimming)
    _post(marcel, MAIN, turn_body('Other'))
    file = tmp_path / 'ann' / FINGERPRINTS
    file.write_bytes(file.read_bytes() + b'\n' + damage)

    more = _post(marcel, MAIN, turn_body('More'))

    assert reply_text(more.text) == 'Heard 2. Last: More'
    again = _post(marcel, MAIN, swimming)
    assert (again.status_code, again.json()) == ALREADY_HERE
    assert [len(line) for line in file.read_bytes().split(b'\n')] == [64] * 6


def _messages(body: dict[str, Any]) -> list[dict[str, object]]:
    return body['messages']
