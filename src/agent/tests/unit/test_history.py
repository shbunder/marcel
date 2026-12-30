"""The conversation so far, for an app that is starting or has been away."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models.test import TestModel

from marcel_agent.history import for_the_app
from tests.support.app_driver import AppDriver, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}
NOON = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def said(marcel: AppDriver, headers: dict[str, str] = ANN, **query: int) -> list[tuple[str, str]]:
    """Who said what, in order, as the app is given it."""
    response = marcel.client.get('/conversation', headers=headers, params=query)
    assert response.status_code == 200, response.text
    return [(message['role'], message.get('content', '')) for message in response.json()['messages']]


def test_the_app_is_given_the_conversation_so_far_in_the_order_it_was_said(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello Marcel')
    marcel.say('ann', 'And again')

    assert said(marcel) == [
        ('user', 'Hello Marcel'),
        ('assistant', 'Heard 1. Last: Hello Marcel'),
        ('user', 'And again'),
        ('assistant', 'Heard 2. Last: And again'),
    ]


def test_before_the_first_message_there_is_nothing_to_show(marcel: AppDriver) -> None:
    marcel.say('ben', 'Only Ben has spoken')

    response = marcel.client.get('/conversation', headers=ANN)

    assert response.status_code == 200
    assert response.json() == {
        'messages': [],
        'times': {},
        'running': False,
        'assistant': {'name': 'Marcel', 'tone': 'plain', 'avatar': None},
        'older': None,  # MAR-107: nothing before the first message
        'latest': {'number': 0, 'entry': None},  # MAR-161: no change to the conversation yet
        'questions': [],  # MAR-10: nothing asked yet
    }


def test_each_member_is_given_their_own_conversation_only(marcel: AppDriver) -> None:
    marcel.say('ann', 'For Ann')
    marcel.say('ben', 'For Ben')

    assert said(marcel, ANN) == [('user', 'For Ann'), ('assistant', 'Heard 1. Last: For Ann')]
    assert said(marcel, BEN) == [('user', 'For Ben'), ('assistant', 'Heard 1. Last: For Ben')]


def test_the_conversation_needs_a_valid_token(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    assert marcel.client.get('/conversation').status_code == 401
    assert marcel.client.get('/conversation', headers={'Authorization': 'Bearer nobody'}).status_code == 401


def test_loading_the_conversation_does_not_add_to_it_or_ask_the_model_anything(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    said(marcel)
    said(marcel)

    assert marcel.say('ann', 'Again') == 'Heard 2. Last: Again'


def test_what_the_member_typed_keeps_the_id_the_app_gave_it(marcel: AppDriver) -> None:
    """So the app can tell its own message, already on screen, from one it has not shown yet."""
    body = turn_body('Hello')
    body['messages'] = [{'id': 'the-apps-own-id', 'role': 'user', 'content': 'Hello'}]
    marcel.client.post('/agent', json=body, headers=ANN)

    [mine, _] = marcel.client.get('/conversation', headers=ANN).json()['messages']

    # Exactly this, with nothing empty beside it: the app is sent what a message has, not every
    # field a message could have.
    assert mine == {'id': 'the-apps-own-id', 'role': 'user', 'content': 'Hello'}


def test_every_message_keeps_the_same_id_from_one_load_to_the_next(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    marcel.say('ann', 'Again')

    first = [message['id'] for message in marcel.client.get('/conversation', headers=ANN).json()['messages']]
    second = [message['id'] for message in marcel.client.get('/conversation', headers=ANN).json()['messages']]

    assert first == second
    assert len(set(first)) == 4, 'two messages share an id'


def test_every_message_comes_with_the_time_it_was_said(marcel: AppDriver) -> None:
    """The app draws "Yesterday" and "Today" between messages, and a message itself carries no time."""
    before = datetime.now(UTC)
    marcel.say('ann', 'Hello')
    marcel.say('ann', 'Again')
    after = datetime.now(UTC)

    loaded = marcel.client.get('/conversation', headers=ANN).json()

    assert set(loaded['times']) == {message['id'] for message in loaded['messages']}
    times = [datetime.fromisoformat(loaded['times'][message['id']]) for message in loaded['messages']]
    assert times == sorted(times)
    assert all(moment.utcoffset() == timedelta(0) for moment in times), 'a time without its time zone'
    assert before <= times[0] and times[-1] <= after


def test_the_newest_messages_are_given_when_there_are_more_than_asked_for(marcel: AppDriver) -> None:
    for number in range(1, 4):
        marcel.say('ann', f'Message {number}')

    assert said(marcel, limit=2) == [('user', 'Message 3'), ('assistant', 'Heard 3. Last: Message 3')]
    # MAR-107: a page begins where a reply begins, so the newest reply comes with the message it answers.
    assert said(marcel, limit=1) == [('user', 'Message 3'), ('assistant', 'Heard 3. Last: Message 3')]


def test_fifty_messages_are_given_unless_the_app_asks_otherwise(marcel: AppDriver) -> None:
    for number in range(1, 28):
        marcel.say('ann', f'Message {number}')

    newest = said(marcel)

    assert len(newest) == 50
    assert newest[0] == ('user', 'Message 3')
    assert newest[-1] == ('assistant', 'Heard 27. Last: Message 27')


def test_the_app_can_ask_for_between_one_and_two_hundred_messages(marcel: AppDriver) -> None:
    for wrong in (0, -1, 201):
        assert marcel.client.get('/conversation', headers=ANN, params={'limit': wrong}).status_code == 422
    for fine in (1, 200):
        assert marcel.client.get('/conversation', headers=ANN, params={'limit': fine}).status_code == 200


def test_what_marcel_did_with_a_tool_is_in_the_conversation_and_its_own_notes_are_not(marcel: AppDriver) -> None:
    """The app can show "worked 2 steps" from the tool messages. What Marcel is told behind the
    scenes (its instructions, the notes it keeps about the member) is never handed to the app."""
    with marcel.agent.override(model=TestModel(call_tools=['write_memory'])):
        marcel.client.post('/agent', json=turn_body('Remember I like tea'), headers=ANN)
    marcel.say('ann', 'What do I like?')

    loaded = marcel.client.get('/conversation', headers=ANN).json()['messages']

    # The note written has the server's "remembered" mark after the tool step (MAR-240).
    roles = ['user', 'assistant', 'tool', 'activity', 'assistant', 'user', 'assistant']
    assert [message['role'] for message in loaded] == roles
    assert loaded[3]['activityType'] == 'memory_saved'
    [call] = loaded[1]['toolCalls']
    assert call['function']['name'] == 'write_memory'
    assert loaded[2]['toolCallId'] == call['id']
    everything = str(loaded)
    assert 'You are Marcel' not in everything
    assert '<system>' not in everything
    assert 'MEMORY.md' in loaded[2]['content'], 'the tool step itself is shown'
    assert [message['content'] for message in loaded if message['role'] == 'user'] == [
        'Remember I like tea',
        'What do I like?',
    ]


def test_a_stored_message_without_a_time_is_given_without_one() -> None:
    timed = ConversationEntry(
        id='entry-1', parent_id=None, message=ModelResponse(parts=[TextPart('With a time')], timestamp=NOON)
    )
    untimed = ConversationEntry(
        id='entry-2', parent_id='entry-1', message=ModelRequest(parts=[UserPromptPart('No time')], timestamp=None)
    )

    given = for_the_app([timed, untimed])

    assert [(message['role'], message['content']) for message in given['messages']] == [
        ('assistant', 'With a time'),
        ('user', 'No time'),
    ]
    assert given['times'] == {'entry-1.0': '2026-12-13T12:00:00+00:00'}
    assert given['running'] is False


def test_the_app_is_told_whether_marcel_is_still_answering(marcel: AppDriver) -> None:
    """An app started while a reply is still being written knows to follow it (GET /agent)."""
    marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)

    assert marcel.client.get('/conversation', headers=ANN).json()['running'] is True
    assert marcel.client.get('/conversation', headers=BEN).json()['running'] is False

    marcel.let_marcel_finish()
    marcel.catch_up('ann')
    assert marcel.client.get('/conversation', headers=ANN).json()['running'] is False


def test_the_app_is_given_the_current_name_and_tone_of_the_members_assistant(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    before = marcel.client.get('/conversation', headers=ANN).json()

    marcel.family.change('ann', assistant_name='Juno', tone='warm')
    marcel.say('ann', 'Renamed')

    after = marcel.client.get('/conversation', headers=ANN).json()
    until_changed = {'name': 'Marcel', 'tone': 'plain', 'avatar': None}
    assert before['assistant'] == until_changed
    assert after['assistant'] == {'name': 'Juno', 'tone': 'warm', 'avatar': None}
    assert marcel.client.get('/conversation', headers=BEN).json()['assistant'] == until_changed


def test_the_line_that_announces_a_rename_is_not_shown_to_the_member(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    marcel.family.change('ann', assistant_name='Juno')

    marcel.say('ann', 'Renamed')

    assert said(marcel) == [
        ('user', 'Hello'),
        ('assistant', 'Heard 1. Last: Hello'),
        ('user', 'Renamed'),
        ('assistant', 'Heard 2. Last: Renamed'),
    ]


def test_a_turn_that_ends_while_the_conversation_is_read_is_not_taken_for_one_that_never_was(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Told "not there, and not answering", the app would send the message again (MAR-98)."""
    marcel.say_and_lose_the_connection('ann', 'Buy milk', marcel_finishes=False)
    store = marcel.conversations.of('ann')
    read = store.load_entries

    async def read_just_before_the_end(
        conversation_id: str, *, limit: int | None = None, scope: str | None = None
    ) -> list[ConversationEntry] | None:
        entries = await read(conversation_id, limit=limit, scope=scope)
        marcel.model.release()
        turn = marcel.server.state.turns.latest('ann')
        # To the reply's end, which saves it; not to the announcement its end may set off, which waits for the app.
        async for _ in turn.follow():
            pass
        return entries

    monkeypatch.setattr(store, 'load_entries', read_just_before_the_end)

    given = marcel.client.get('/conversation', headers=ANN).json()

    assert (given['messages'], given['running']) == ([], True)
