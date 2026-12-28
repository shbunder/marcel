"""MAR-162: a question for the phone answered twice, as from two phones of one member, keeps one answer.

The second sender hears that it was answered already, not that something went wrong, and the conversation goes on."""

import asyncio
import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from httpx2 import Response
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.test import TestModel

from marcel_agent.config import Settings
from marcel_agent.sent_before import SentBefore
from tests.support.app_driver import PATIENCE, AppDriver, events_in, reply_text, start_marcel, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}

ANSWERED_ALREADY = (
    409,
    {'detail': 'Marcel no longer waits for this answer. Load the conversation to see what was answered.'},
)
STILL_ANSWERING = (409, {'detail': 'Marcel is still answering your last message'})


# Claude keeps one copy of a conversation; any other provider keeps two, with Marcel's own summaries (TwoCopies).
@pytest.fixture(params=['anthropic:claude-opus-5-5', 'openai:gpt-5'], ids=['one copy', 'two copies'])
def marcel(request: pytest.FixtureRequest) -> Generator[AppDriver]:
    with start_marcel(Settings(model=request.param, fallback_model='none')) as marcel:
        yield marcel


def _ask_where(marcel: AppDriver) -> str:
    """Have Marcel ask the phone where it is. Returns the id of the question."""
    with marcel.agent.override(model=TestModel(call_tools=['phone_location'])):
        response = marcel.post_turn('Where am I?', token='ann-app-token')
    [asked] = [event for event in events_in(response.text) if event['type'] == 'TOOL_CALL_START']
    return asked['toolCallId']


def _place(question: str, place: str) -> dict[str, Any]:
    """The app's answer to the question, with ids of its own as each phone gives."""
    message = {'id': str(uuid.uuid4()), 'role': 'tool', 'toolCallId': question, 'content': place}
    return {**turn_body(''), 'messages': [message]}


def _post(marcel: AppDriver, body: dict[str, Any]) -> Response:
    return marcel.client.post('/agent', json=body, headers=ANN)


def _refusal(response: Response) -> tuple[int, Any]:
    return response.status_code, response.json()


def _kept_answers(marcel: AppDriver) -> list[Any]:
    portal = marcel.client.portal
    assert portal is not None
    kept = portal.call(marcel.conversations.of('ann').load, 'ann')
    assert kept is not None
    return [part.content for message in kept.messages for part in message.parts if isinstance(part, ToolReturnPart)]


def test_an_answer_after_the_first_is_told_so_and_the_first_stays(marcel: AppDriver) -> None:
    question = _ask_where(marcel)
    first = _post(marcel, _place(question, 'Gent'))

    second = _post(marcel, _place(question, 'Brugge'))

    assert reply_text(first.text) == 'Heard 1. Last: Where am I?'
    assert _refusal(second) == ANSWERED_ALREADY
    assert _kept_answers(marcel) == ['Gent']
    assert len(marcel.model.sent) == 1
    assert marcel.say('ann', 'Next') == 'Heard 2. Last: Next'


def test_an_answer_while_marcel_goes_on_with_the_first_is_refused_and_the_first_stays(marcel: AppDriver) -> None:
    question = _ask_where(marcel)
    marcel.model.hold()
    with marcel.client.stream('POST', '/agent', json=_place(question, 'Gent'), headers=ANN) as first:
        next(first.iter_text())

    second = _post(marcel, _place(question, 'Brugge'))
    marcel.let_marcel_finish()
    marcel.catch_up('ann')

    assert _refusal(second) == STILL_ANSWERING
    assert _kept_answers(marcel) == ['Gent']
    assert marcel.say('ann', 'Next') == 'Heard 2. Last: Next'


def test_of_two_answers_at_the_same_moment_the_one_that_comes_through_last_is_told_so(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both find the question open; the first is answered to its end before the second gets any further."""
    question = _ask_where(marcel)
    found_open = threading.Event()
    go_on = asyncio.Event()
    look = SentBefore.waiting_for

    async def look_and_be_overtaken(self: SentBefore, member_id: str, conversation_id: str) -> set[str]:
        waiting = await look(self, member_id, conversation_id)
        if not found_open.is_set():
            found_open.set()
            await go_on.wait()
        return waiting

    monkeypatch.setattr(SentBefore, 'waiting_for', look_and_be_overtaken)
    portal = marcel.client.portal
    assert portal is not None
    with ThreadPoolExecutor(1) as other_phone:
        overtaken = other_phone.submit(_post, marcel, _place(question, 'Brugge'))
        try:
            assert found_open.wait(PATIENCE)
            first = _post(marcel, _place(question, 'Gent'))
        finally:
            portal.call(go_on.set)
        second = overtaken.result(PATIENCE)

    assert reply_text(first.text) == 'Heard 1. Last: Where am I?'
    assert _refusal(second) == ANSWERED_ALREADY
    assert _kept_answers(marcel) == ['Gent']
    assert marcel.say('ann', 'Next') == 'Heard 2. Last: Next'


def test_the_same_answer_sent_again_gets_the_reply_there_already_is(marcel: AppDriver) -> None:
    answer = _place(_ask_where(marcel), 'Gent')
    first = _post(marcel, answer)

    again = _post(marcel, answer)

    assert (again.status_code, again.text) == (200, first.text)


def test_an_answer_whose_turn_failed_can_be_given_again(marcel: AppDriver) -> None:
    """Nothing of the failed turn was kept, so the question is still open: "Try again" asks the phone afresh."""
    question = _ask_where(marcel)
    marcel.model.break_next_reply()
    failed = _post(marcel, _place(question, 'Gent'))

    again = _post(marcel, _place(question, 'Brugge'))

    assert events_in(failed.text)[-1]['type'] == 'RUN_ERROR'
    assert reply_text(again.text) == 'Heard 1. Last: Where am I?'
    assert _kept_answers(marcel) == ['Brugge']


# The library says that it dropped the late answer: here that is what should happen.
@pytest.mark.filterwarnings('ignore:1 client-submitted tool result:UserWarning')
def test_a_new_message_beside_a_late_answer_is_answered(marcel: AppDriver) -> None:
    question = _ask_where(marcel)
    _post(marcel, _place(question, 'Gent'))
    both = _place(question, 'Brugge')
    both['messages'].append({'id': str(uuid.uuid4()), 'role': 'user', 'content': 'Next'})

    response = _post(marcel, both)

    assert reply_text(response.text) == 'Heard 2. Last: Next'
    assert _kept_answers(marcel) == ['Gent']


def test_an_answer_to_a_conversation_that_never_began_is_told_so(marcel: AppDriver) -> None:
    assert _refusal(_post(marcel, _place('never-asked', 'Gent'))) == ANSWERED_ALREADY
