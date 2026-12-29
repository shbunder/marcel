"""MAR-259: the member can stop their running turn.

Since BE-2 hanging up no longer stops a turn: it belongs to the server. So the app asks the server to stop it. What
Marcel wrote so far is kept, marked as stopped, and the model is asked for nothing more.
"""

import time
from collections.abc import AsyncIterator

import pytest
from pydantic_ai import Conversation
from pydantic_ai.conversation_store import ConversationConflict, InMemoryConversationStore
from pydantic_ai.exceptions import RunCancelled
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.at_the_limit import NOT_FINISHED
from marcel_agent.introduction import IntroductionPart
from marcel_agent.stopped import keep_what_was_written
from tests.support.app_driver import AppDriver, events_in, reply_text, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}


def test_a_stop_ends_the_running_turn_and_keeps_what_was_written_marked_as_stopped(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    assert marcel.say_and_lose_the_connection('ann', 'Tell me a long story', marcel_finishes=False) == 'Heard 2. '
    asked_so_far = len(marcel.model.sent)

    stopped = marcel.client.post('/agent/stop', headers=ANN)

    # The answer comes once the turn is over, so the app can send its next message at once.
    assert stopped.status_code == 204
    assert not marcel.server.state.turns.running('ann')
    # Further spending ends: the model's reply was broken off, and it is asked for nothing more.
    assert marcel.model.stopped_mid_reply
    assert len(marcel.model.sent) == asked_so_far
    # The reply ends as one that was stopped, in AG-UI's own words for it: neither finished nor failed.
    replay = marcel.get_turn(token='ann-app-token').text
    assert reply_text(replay) == 'Heard 2. '
    last = events_in(replay)[-1]
    assert (last['type'], last['outcome']) == ('RUN_FINISHED', {'type': 'cancelled'})
    # The conversation keeps the message and what Marcel wrote of its answer, marked as stopped.
    shown = marcel.client.get('/conversation', headers=ANN).json()
    said = [(message['role'], message.get('content'), message.get('stopped')) for message in shown['messages']]
    assert said == [
        ('user', 'Hello', None),
        ('assistant', 'Heard 1. Last: Hello', None),
        ('user', 'Tell me a long story', None),
        ('assistant', 'Heard 2. ', True),
    ]
    assert shown['running'] is False
    # The model goes on from it: the stopped message is the second one it heard.
    assert marcel.say('ann', 'A short one then') == 'Heard 3. Last: A short one then'


def test_a_stopped_first_message_after_the_introduction_stays_once_under_it(marcel: AppDriver) -> None:
    """MAR-362: the library sends the introduction and the member's first message to the model as one request. Stopped,
    that request was kept as it was, so the introduction showed twice and the member's message not at all."""
    marcel.client.post('/assistant/introduction', headers=ANN)
    marcel.say_and_lose_the_connection('ann', 'Tell me a long story', marcel_finishes=False)

    marcel.client.post('/agent/stop', headers=ANN)

    shown = marcel.client.get('/conversation', headers=ANN).json()
    said = [(message['role'], str(message.get('content'))[:9], message.get('stopped')) for message in shown['messages']]
    assert said == [
        ('assistant', "Hi, I'm M", None),
        ('user', 'Tell me a', None),
        ('assistant', 'Heard 1. ', True),
    ]
    # Stored as a finished turn stores it: the introduction once, then the member's message in a request of its own.
    portal = marcel.client.portal
    assert portal is not None
    stored = portal.call(marcel.conversations.of('ann').load, 'ann')
    assert stored is not None
    assert sum(isinstance(part, IntroductionPart) for message in stored.messages for part in message.parts) == 1
    assert marcel.say('ann', 'A short one then') == 'Heard 2. Last: A short one then'


def test_what_a_stopped_turn_wrote_is_kept_in_the_conversation_as_the_model_library_marks_it(
    marcel: AppDriver,
) -> None:
    marcel.say_and_lose_the_connection('ann', 'The very first message', marcel_finishes=False)

    marcel.client.post('/agent/stop', headers=ANN)

    portal = marcel.client.portal
    assert portal is not None
    stored = portal.call(marcel.conversations.of('ann').load, 'ann')
    assert stored is not None
    *_, written = stored.messages
    assert isinstance(written, ModelResponse)
    assert written.state == 'interrupted'


def test_a_stopped_reply_is_not_announced_on_the_phone(marcel: AppDriver) -> None:
    """The member stopped it, so they saw where it ended."""
    phone = {'address': 'a1' * 32, 'sandbox': True}
    assert marcel.client.put('/push', json=phone, headers=ANN).status_code == 204
    marcel.say_and_lose_the_connection('ann', 'Plan my week', marcel_finishes=False)

    marcel.client.post('/agent/stop', headers=ANN)
    assert not marcel.server.state.turns.running('ann')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == []


def test_a_stop_when_no_turn_runs_changes_nothing(marcel: AppDriver) -> None:
    nothing_yet = marcel.client.post('/agent/stop', headers=ANN)
    marcel.say('ann', 'Hello')
    before = marcel.client.get('/conversation', headers=ANN).json()

    after_the_end = marcel.client.post('/agent/stop', headers=ANN)

    assert (nothing_yet.status_code, after_the_end.status_code) == (204, 204)
    assert marcel.client.get('/conversation', headers=ANN).json() == before
    assert events_in(marcel.get_turn(token='ann-app-token').text)[-1].get('outcome') != {'type': 'cancelled'}
    assert marcel.say('ann', 'Again') == 'Heard 2. Last: Again'


def test_a_member_cannot_stop_another_members_turn(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)

    by_ben = marcel.client.post('/agent/stop', headers=BEN)

    assert by_ben.status_code == 204
    assert marcel.server.state.turns.running('ann')
    assert not marcel.model.stopped_mid_reply
    marcel.let_marcel_finish()
    assert marcel.catch_up('ann') == 'Heard 1. Last: Hello'


def test_only_a_paired_phone_may_stop_a_turn(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)

    assert marcel.client.post('/agent/stop').status_code == 401
    assert marcel.client.post('/agent/stop', headers={'Authorization': 'Bearer made-up'}).status_code == 401
    assert marcel.server.state.turns.running('ann')
    marcel.let_marcel_finish()


def test_the_connection_that_asked_hears_the_reply_end_as_stopped(marcel: AppDriver) -> None:
    marcel.model.hold()
    with marcel.client.stream('POST', '/agent', json=turn_body('Count to a hundred'), headers=ANN) as asked:
        pieces = asked.iter_text()
        heard = ''
        while 'TEXT_MESSAGE_CONTENT' not in heard:
            heard += next(pieces)
        assert marcel.client.post('/agent/stop', headers=ANN).status_code == 204
        still_running = marcel.server.state.turns.running('ann')
        # One that was not stopped still has to end, or this would wait for it for ever.
        marcel.let_marcel_finish()
        heard += ''.join(pieces)

    assert not still_running
    assert reply_text(heard) == 'Heard 1. '
    assert events_in(heard)[-1]['outcome'] == {'type': 'cancelled'}


def test_a_stop_after_the_reply_ended_leaves_its_announcement_alone(marcel: AppDriver) -> None:
    """A reply that ended after the app hung up is announced. A stop that comes too late changes nothing of that."""
    phone = {'address': 'a1' * 32, 'sandbox': True}
    assert marcel.client.put('/push', json=phone, headers=ANN).status_code == 204
    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    over_by = time.monotonic() + 5
    while marcel.server.state.turns.running('ann') and time.monotonic() < over_by:
        time.sleep(0.01)

    assert marcel.client.post('/agent/stop', headers=ANN).status_code == 204
    marcel.wait_for_the_reply('ann')

    assert len(marcel.pushed) == 1


async def _mail_the_plumber(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
    """Marcel wants to send a mail, whatever came before in the conversation."""
    del info
    if any(isinstance(part, ToolReturnPart) for part in messages[-1].parts):
        yield 'Sent.'
    else:
        yield {0: DeltaToolCall(name='send_mail', json_args='{"to": "a"}')}


def test_marcel_asks_with_a_card_after_a_stopped_reply(marcel: AppDriver) -> None:
    """MAR-10 with MAR-259: a stopped reply leaves no question behind, and the next one is asked as always."""
    marcel.say_and_lose_the_connection('ann', 'Tell me a long story', marcel_finishes=False)
    marcel.client.post('/agent/stop', headers=ANN)

    with marcel.agent.override(model=FunctionModel(stream_function=_mail_the_plumber)):
        asked = marcel.post_turn('Mail the plumber', token='ann-app-token')
        outcome = events_in(asked.text)[-1]['outcome']
        assert outcome['type'] == 'interrupt', outcome
        [question] = outcome['interrupts']
        shown = marcel.client.get('/conversation', headers=ANN).json()
        assert shown['questions'] == [{**question['metadata']['card'], 'id': question['id'], 'answer': None}]
        assert shown['messages'][1]['stopped'] is True
        body = turn_body('')
        body['messages'] = []
        body['resume'] = [{'interruptId': question['id'], 'status': 'resolved', 'payload': {'approved': True}}]
        answered = marcel.client.post('/agent', json=body, headers=ANN)

    assert reply_text(answered.text) == 'Sent.'
    assert marcel.outbox == ['a']


class _WatchedStore(InMemoryConversationStore):
    """Keeps what each load gave."""

    def __init__(self) -> None:
        super().__init__()
        self.given: list[Conversation | None] = []

    async def load(
        self, conversation_id: str, *, limit: int | None = None, scope: str | None = None
    ) -> Conversation | None:
        self.given.append(await super().load(conversation_id, limit=limit, scope=scope))
        return self.given[-1]


@pytest.mark.anyio
async def test_what_a_stopped_turn_wrote_is_never_added_to_a_conversation_of_somebody_else() -> None:
    store = _WatchedStore()
    bens = Conversation(conversation_id='ann', messages=[ModelRequest.user_text_prompt('Of Ben')])
    await store.save(bens, scope='ben')

    with pytest.raises(ConversationConflict):
        await keep_what_was_written(store, 'ann', RunCancelled('stopped'))

    # Not even read.
    assert store.given == [None]


def _stopped_during_a_step() -> RunCancelled:
    """A turn stopped while its one step ran: the step has no result."""
    asked = ModelRequest(parts=[UserPromptPart('Look it up')], run_id='r')
    called = ModelResponse(parts=[ToolCallPart('look_up', {}, tool_call_id='c')], run_id='r')
    return RunCancelled('stopped', messages=[asked, called], run_id='r')


@pytest.mark.anyio
async def test_a_step_under_way_when_the_member_stops_is_kept_as_it_was() -> None:
    store = InMemoryConversationStore()
    stopped = _stopped_during_a_step()

    # The member stopped it: the library closes the step itself, as interrupted, when the conversation goes on.
    assert await keep_what_was_written(store, 'ann', stopped) == []

    kept = await store.load('ann', scope='ann')
    assert kept is not None
    assert kept.messages == stopped.all_messages()


@pytest.mark.anyio
async def test_a_step_under_way_when_the_time_ran_out_is_kept_as_broken_off_in_its_own_run() -> None:
    store = InMemoryConversationStore()
    stopped = _stopped_during_a_step()

    [hung] = await keep_what_was_written(store, 'ann', stopped, hung=True)

    kept = await store.load('ann', scope='ann')
    assert kept is not None
    *_, broken = kept.messages
    assert isinstance(broken, ModelRequest)
    assert (hung.tool_call_id, broken.run_id) == ('c', 'r')
    assert [part.content for part in broken.parts if isinstance(part, ToolReturnPart)] == [NOT_FINISHED]
