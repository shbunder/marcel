"""Side chats (ADR-017): kept, several per member, behind the swipe, apart from the one conversation."""

import asyncio
import json
from datetime import datetime, timedelta
from decimal import Decimal

from pydantic_ai.messages import (
    CompactionPart,
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness.spend_limits import InMemorySpendStore, SpendLimits

from marcel_agent.config import Settings
from tests.support.app_driver import (
    MAIN_MODEL,
    SIDE_CHAT_MODEL,
    AppDriver,
    events_in,
    reply_text,
    start_marcel,
    turn_body,
)

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}


def _stored(marcel: AppDriver, conversation: str, scope: str) -> list[ModelMessage]:
    loaded = asyncio.run(marcel.conversations.of(scope).load(conversation, scope=scope))
    assert loaded is not None
    return loaded.messages


def _dump(messages: list[ModelMessage]) -> bytes:
    return ModelMessagesTypeAdapter.dump_json(messages)


def _side_chats(marcel: AppDriver, headers: dict[str, str] = ANN) -> list[dict[str, object]]:
    response = marcel.client.get('/side-chats', headers=headers)
    assert response.status_code == 200, response.text
    return response.json()['side_chats']


def _seen_by_the_model(messages: list[ModelMessage]) -> str:
    """Everything the model was sent in user voice, as one text, to look for what it was told."""
    return _dump(messages).decode()


# Starting, continuing, listing, reading, deleting


def test_a_new_side_chat_is_listed_without_a_title_until_its_first_message(marcel: AppDriver) -> None:
    response = marcel.client.post('/side-chats', headers=ANN)

    assert response.status_code == 201
    started = response.json()
    assert set(started) == {'id', 'title', 'updated'}
    assert started['title'] is None
    assert _side_chats(marcel) == [started]


def test_a_side_chat_continues_from_one_message_to_the_next(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    assert marcel.say_on_the_side('ann', side, 'Quick question') == 'Heard 1. Last: Quick question'
    assert marcel.say_on_the_side('ann', side, 'And another') == 'Heard 2. Last: And another'


def test_each_side_chat_is_a_conversation_of_its_own(marcel: AppDriver) -> None:
    first, second = marcel.start_side_chat('ann'), marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', first, 'One')

    assert first != second
    assert marcel.say_on_the_side('ann', second, 'Two') == 'Heard 1. Last: Two'
    assert marcel.say_on_the_side('ann', first, 'Three') == 'Heard 2. Last: Three'


def test_the_title_is_the_first_words_of_the_first_message_and_stays(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'Can you   help me plan a birthday party for Cas next month?')
    marcel.say_on_the_side('ann', side, 'Something else entirely')

    [listed] = _side_chats(marcel)
    assert listed['title'] == 'Can you help me plan…'


def test_a_short_first_message_is_the_whole_title(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, ' Trains? ')

    assert _side_chats(marcel)[0]['title'] == 'Trains?'


def test_a_title_is_at_most_forty_characters(marcel: AppDriver) -> None:
    long_words, one_long_word = marcel.start_side_chat('ann'), marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', long_words, 'Extraordinarily complicated questionnaire about something')
    marcel.say_on_the_side('ann', one_long_word, 'x' * 50)

    titles = {chat['id']: chat['title'] for chat in _side_chats(marcel)}
    assert titles[long_words] == 'Extraordinarily complicated…'
    assert titles[one_long_word] == 'x' * 40 + '…'


def test_a_title_of_exactly_forty_characters_is_kept_whole(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'x' * 40)

    assert _side_chats(marcel)[0]['title'] == 'x' * 40


def test_a_first_message_in_several_pieces_is_titled_by_its_text(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    body = turn_body('')
    body['messages'] = [
        {
            'id': 'm1',
            'role': 'user',
            'content': [{'type': 'text', 'text': 'Train times'}, {'type': 'text', 'text': 'to Ghent'}],
        }
    ]

    assert marcel.client.post(f'/side-chats/{side}/agent', json=body, headers=ANN).status_code == 200

    assert _side_chats(marcel)[0]['title'] == 'Train times to Ghent'


def test_a_turn_that_brings_no_new_message_leaves_the_side_chat_untitled(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    body = turn_body('')
    body['messages'] = []

    marcel.client.post(f'/side-chats/{side}/agent', json=body, headers=ANN)

    assert _side_chats(marcel)[0]['title'] is None
    assert marcel.say_on_the_side('ann', side, 'Now a question') == 'Heard 1. Last: Now a question'
    assert _side_chats(marcel)[0]['title'] == 'Now a question'


def test_a_first_message_of_only_spaces_leaves_the_side_chat_untitled(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    marcel.post_side_turn(side, '   ', token='ann-app-token')

    assert _side_chats(marcel)[0]['title'] is None


def test_a_side_chat_message_the_backend_cannot_read_is_refused_and_blocks_nothing(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    unreadable = marcel.client.post(f'/side-chats/{side}/agent', json={'nonsense': True}, headers=ANN)

    assert unreadable.status_code == 422
    assert _side_chats(marcel)[0]['title'] is None
    assert marcel.say_on_the_side('ann', side, 'Hello') == 'Heard 1. Last: Hello'


def test_side_chats_are_listed_by_their_last_change_newest_first(marcel: AppDriver) -> None:
    older, newer = marcel.start_side_chat('ann'), marcel.start_side_chat('ann')
    assert [chat['id'] for chat in _side_chats(marcel)] == [newer, older]

    marcel.say_on_the_side('ann', older, 'Back to this one')

    listed = _side_chats(marcel)
    assert [chat['id'] for chat in listed] == [older, newer]
    assert str(listed[0]['updated']) > str(listed[1]['updated'])


def test_the_main_conversation_is_not_a_side_chat(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    assert _side_chats(marcel) == []
    assert marcel.client.get('/side-chats/ann', headers=ANN).status_code == 404
    assert marcel.post_side_turn('ann', 'Sneaky', token='ann-app-token').status_code == 404


def test_a_side_chat_is_read_back_like_the_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'In the main conversation')
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'On the side')

    response = marcel.client.get(f'/side-chats/{side}', headers=ANN)

    assert response.status_code == 200
    read = response.json()
    [listed] = _side_chats(marcel)
    assert {key: read[key] for key in ('id', 'title', 'updated')} == listed
    assert read['running'] is False
    # What the side chat was told about the main conversation at its start is not shown.
    assert [(message['role'], message['content']) for message in read['messages']] == [
        ('user', 'On the side'),
        ('assistant', 'Heard 1. Last: On the side'),
    ]
    assert set(read['times']) == {message['id'] for message in read['messages']}


def test_reading_a_side_chat_gives_its_newest_messages_up_to_the_limit(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'One')
    marcel.say_on_the_side('ann', side, 'Two')

    read = marcel.client.get(f'/side-chats/{side}', headers=ANN, params={'limit': 2}).json()

    assert [message['content'] for message in read['messages']] == ['Two', 'Heard 2. Last: Two']
    assert marcel.client.get(f'/side-chats/{side}', headers=ANN, params={'limit': 0}).status_code == 422
    assert marcel.client.get(f'/side-chats/{side}', headers=ANN, params={'limit': 201}).status_code == 422


def test_a_deleted_side_chat_is_gone(marcel: AppDriver) -> None:
    kept, deleted = marcel.start_side_chat('ann'), marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', deleted, 'Forget this')

    response = marcel.client.delete(f'/side-chats/{deleted}', headers=ANN)

    assert response.status_code == 204
    assert [chat['id'] for chat in _side_chats(marcel)] == [kept]
    assert marcel.client.get(f'/side-chats/{deleted}', headers=ANN).status_code == 404
    assert marcel.post_side_turn(deleted, 'Again', token='ann-app-token').status_code == 404
    assert asyncio.run(marcel.conversations.of('ann').load(deleted)) is None
    assert marcel.client.delete(f'/side-chats/{deleted}', headers=ANN).status_code == 404


def test_a_side_chat_is_kept_until_it_is_deleted(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Keep me')
    marcel.clock.passes(days=400)
    marcel.say('ann', 'Much later')

    assert [chat['id'] for chat in _side_chats(marcel)] == [side]


def test_an_unknown_side_chat_is_not_found(marcel: AppDriver) -> None:
    for answer in (
        marcel.client.get('/side-chats/no-such-chat', headers=ANN),
        marcel.client.delete('/side-chats/no-such-chat', headers=ANN),
        marcel.client.get('/side-chats/no-such-chat/agent', headers=ANN),
        marcel.post_side_turn('no-such-chat', 'Hello', token='ann-app-token'),
        marcel.send_to_the_conversation('ann', 'no-such-chat', 'A note'),
    ):
        assert answer.status_code == 404
        assert answer.json() == {'detail': 'There is no side chat with that id.'}
    # Nothing was made on the way: a side chat is only ever started by asking for one.
    assert _side_chats(marcel) == []


def test_side_chats_need_a_valid_token(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    nobody = {'Authorization': 'Bearer nobody'}

    for headers in ({}, nobody):
        assert marcel.client.get('/side-chats', headers=headers).status_code == 401
        assert marcel.client.post('/side-chats', headers=headers).status_code == 401
        assert marcel.client.get(f'/side-chats/{side}', headers=headers).status_code == 401
        assert marcel.client.delete(f'/side-chats/{side}', headers=headers).status_code == 401
        assert marcel.client.get(f'/side-chats/{side}/agent', headers=headers).status_code == 401
        assert (
            marcel.client.post(f'/side-chats/{side}/to-conversation', json={'text': 'x'}, headers=headers).status_code
            == 401
        )
    assert marcel.post_side_turn(side, 'Hello', token=None).status_code == 401
    assert marcel.post_side_turn(side, 'Hello', token='nobody').status_code == 401


# Turns: one at a time, replayed, limited in time


def say_on_the_side_and_hang_up(marcel: AppDriver, side_chat: str, text: str) -> str:
    """Send Ann's message in a side chat and hang up as soon as Marcel's first words arrive. Returns those words.
    Marcel stays mid-sentence until `let_marcel_finish()`."""
    marcel.model.hold()
    arrived = ''
    with marcel.client.stream('POST', f'/side-chats/{side_chat}/agent', json=turn_body(text), headers=ANN) as response:
        for piece in response.iter_text():
            arrived += piece
            if 'TEXT_MESSAGE_CONTENT' in arrived:
                break
    return reply_text(arrived)


def test_a_second_message_in_a_side_chat_is_refused_while_it_is_still_answering(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    say_on_the_side_and_hang_up(marcel, side, 'First')

    refused = marcel.post_side_turn(side, 'Second', token='ann-app-token')
    still_reading = marcel.client.get(f'/side-chats/{side}', headers=ANN).json()

    assert refused.status_code == 409
    assert refused.json() == {'detail': 'Marcel is still answering your last message in this side chat'}
    assert still_reading['running'] is True
    # Nor can it be deleted under the turn's feet.
    assert marcel.client.delete(f'/side-chats/{side}', headers=ANN).status_code == 409
    # Neither the main conversation nor another side chat is held up.
    assert marcel.say('ann', 'Main') == 'Heard 1. Last: Main'
    assert marcel.say_on_the_side('ann', marcel.start_side_chat('ann'), 'Other') == 'Heard 1. Last: Other'

    marcel.let_marcel_finish()
    replay = marcel.client.get(f'/side-chats/{side}/agent', headers=ANN)
    assert reply_text(replay.text) == 'Heard 1. Last: First'
    assert marcel.say_on_the_side('ann', side, 'Second') == 'Heard 2. Last: Second'


def test_a_side_chat_turn_is_replayed_exactly_and_separately_from_the_main_one(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    first = marcel.post_side_turn(side, 'On the side', token='ann-app-token')
    marcel.say('ann', 'In the main conversation')

    again = marcel.client.get(f'/side-chats/{side}/agent', headers=ANN)

    assert again.status_code == 200
    assert again.text == first.text
    assert marcel.catch_up('ann') == 'Heard 1. Last: In the main conversation'
    assert marcel.client.get(f'/side-chats/{marcel.start_side_chat("ann")}/agent', headers=ANN).status_code == 204


def test_a_side_chat_turn_that_takes_too_long_is_ended() -> None:
    # The test says when the ten minutes are over, and only once Marcel's first words are out, so the computer's
    # speed decides nothing. Less than the standard limit, so a turn that kept to that one fails.
    ten_minutes = 600
    with start_marcel(Settings(max_seconds_per_turn=ten_minutes)) as marcel:
        side = marcel.start_side_chat('ann')
        assert say_on_the_side_and_hang_up(marcel, side, 'This one never finishes') == 'Heard 1. '
        assert not marcel.model.stopped_mid_reply

        marcel.let_the_server_wait(ten_minutes)
        stuck = marcel.client.get(f'/side-chats/{side}/agent', headers=ANN)

        assert reply_text(stuck.text) == 'Heard 1. '
        told = events_in(stuck.text)[-1]
        assert told['code'] == 'took_too_long'
        # Unlike a turn of the member's own conversation, a side chat's keeps nothing of a turn cut short.
        assert told['message'] == (
            'Marcel took too long to answer and was stopped. '
            'Its words were not kept, and what it did may have been done.'
        )
        assert marcel.model.stopped_mid_reply
        assert marcel.say_on_the_side('ann', side, 'Again') == 'Heard 1. Last: Again'


# Its model, memory, tools and spending


def test_a_side_chat_is_answered_by_the_side_chat_model(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'On the side')
    marcel.say('ann', 'In the main conversation')

    [side_answer] = [m for m in _stored(marcel, side, 'ann') if isinstance(m, ModelResponse)]
    [main_answer] = [m for m in _stored(marcel, 'ann', 'ann') if isinstance(m, ModelResponse)]
    assert side_answer.model_name == SIDE_CHAT_MODEL
    assert main_answer.model_name == MAIN_MODEL


def test_a_side_chat_has_the_same_instructions_tools_and_memory_as_the_main_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'Main')
    main_instructions, _ = marcel.model.sent[-1]
    side = marcel.start_side_chat('ann')

    with marcel.agent.override(model=TestModel(call_tools=['write_memory'])):
        marcel.say_on_the_side('ann', side, 'Remember that I like trains')
    marcel.say_on_the_side('ann', side, 'And now?')
    side_instructions, _ = marcel.model.sent[-1]
    marcel.say('ann', 'Main again')
    _, main_sent = marcel.model.sent[-1]

    # The fixed text, the member's assistant and the hour: the same bytes in both.
    assert side_instructions == main_instructions
    # What the side chat wrote to memory (the stand-in model writes "a") is what the main
    # conversation is now given as memory.
    assert '<memory>\n### MEMORY.md\n\na\n</memory>' in _texts(main_sent[-1])
    _, first_main_sent = marcel.model.sent[0]
    assert 'MEMORY.md' not in _texts(first_main_sent[-1])


def _texts(message: ModelMessage) -> str:
    """The text of every piece of a message, joined, as the model reads it."""
    pieces: list[str] = []
    for part in message.parts:
        content = getattr(part, 'content', '')
        pieces.extend([content] if isinstance(content, str) else [getattr(c, 'content', '') for c in content])
    return ''.join(pieces)


def test_a_member_at_their_daily_limit_is_stopped_in_a_side_chat_too(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ben')
    marcel.family.change('ben', daily_budget_usd=Decimal('0'))

    stopped = marcel.post_side_turn(side, 'Hello', token='ben-app-token')

    told = events_in(stopped.text)[-1]
    assert told['type'] == 'RUN_ERROR'
    assert told['code'] == 'daily_limit'
    assert marcel.model.sent == []


def test_side_chats_count_on_the_same_daily_counter_as_the_main_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'Main')
    marcel.say_on_the_side('ann', marcel.start_side_chat('ann'), 'On the side')

    assert _requests_counted_today(marcel, 'ann') == 2


def _requests_counted_today(marcel: AppDriver, member: str) -> int:
    [limits] = [c for c in marcel.agent.root_capability.capabilities if isinstance(c, SpendLimits)]
    key = f'daily|day|{member}|{marcel.model.sent[-1][1][-1].timestamp:%Y-%m-%d}'
    assert isinstance(limits.store, InMemorySpendStore)
    spent = asyncio.run(limits.store.get_many([key]))
    return spent[key].requests


# What a side chat sees of the main conversation


def test_a_side_chat_sees_the_last_two_messages_of_the_main_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'An early message')
    marcel.say('ann', 'Plans for Friday')
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'What did I just ask?')

    _, sent = marcel.model.sent[-1]
    seen = _seen_by_the_model(sent)
    assert 'The person: Plans for Friday' in seen
    assert 'You: Heard 2. Last: Plans for Friday' in seen
    assert 'An early message' not in seen
    assert '<main_conversation>' in seen
    assert 'This is a side chat' in seen


def test_the_last_two_messages_are_what_was_said_not_the_tool_steps_between(marcel: AppDriver) -> None:
    marcel.say('ann', 'An early message')
    marcel.say('ann', 'Plans for Friday')
    _stored_after(marcel, 'ann', ModelResponse(parts=[TextPart('Friday is '), TextPart('free.')]))
    _stored_after(marcel, 'ann', ModelResponse(parts=[ToolCallPart('send_mail', {'to': 'x'})]))
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'Hi')

    _, sent = marcel.model.sent[-1]
    # An answer in several pieces is read as one; the tool step after it is no message.
    assert (
        'The last two messages of the main conversation:\\nYou: Heard 2. Last: Plans for Friday\\nYou: Friday is free.'
    ) in _seen_by_the_model(sent)


def test_a_side_chat_sees_the_latest_summary_of_the_main_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    _summarised(marcel, 'ann', 'An old summary.')
    _summarised(marcel, 'ann', 'A newer summary.')
    _summarised(marcel, 'ann', 'Ann is planning a party on Friday.')
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'What is on?')

    _, sent = marcel.model.sent[-1]
    seen = _seen_by_the_model(sent)
    assert (
        'The latest summary of the main conversation:\\nAnn is planning a party on Friday.\\n\\n'
        'The last two messages of the main conversation:\\nYou: ok\\nYou: ok'
    ) in seen
    assert 'An old summary.' not in seen
    assert 'A newer summary.' not in seen


def test_a_side_chat_started_before_any_conversation_is_told_nothing_of_one(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'Hello')

    _, sent = marcel.model.sent[-1]
    assert '<main_conversation' not in _seen_by_the_model(sent)
    [first, *_] = _stored(marcel, side, 'ann')
    assert isinstance(first, ModelRequest)
    part = first.parts[0]
    assert isinstance(part, UserPromptPart)
    assert part.content == 'Hello'


def test_what_a_side_chat_was_sent_stays_the_same_whatever_happens_in_the_main_conversation(
    marcel: AppDriver,
) -> None:
    """Its own prompt cache holds: the start is given once and never rewritten."""
    marcel.say('ann', 'Before the side chat')
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'First on the side')
    instructions_before, sent_before = marcel.model.sent[-1]

    marcel.say('ann', 'Something new in the main conversation')
    marcel.say_on_the_side('ann', side, 'Second on the side')

    instructions_after, sent_after = marcel.model.sent[-1]
    assert instructions_after == instructions_before
    assert _model_view(sent_after[: len(sent_before)]) == _model_view(sent_before)
    assert 'Something new in the main conversation' not in _seen_by_the_model(sent_after)


def test_a_side_chat_never_changes_the_main_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    before = _dump(_stored(marcel, 'ann', 'ann'))
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'On the side')
    marcel.client.delete(f'/side-chats/{side}', headers=ANN)

    assert _dump(_stored(marcel, 'ann', 'ann')) == before
    assert marcel.say('ann', 'Main again') == 'Heard 2. Last: Main again'


# "Send this to the conversation"


def test_a_note_from_a_side_chat_is_shown_in_the_conversation_as_its_own_kind_of_entry(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'When does the plumber come?')

    response = marcel.send_to_the_conversation('ann', side, 'The plumber comes on Tuesday at nine.')

    assert response.status_code == 201
    note = response.json()
    conversation = marcel.client.get('/conversation', headers=ANN).json()
    assert conversation['messages'][-1] == note
    assert note == {
        'id': note['id'],
        'role': 'activity',
        'activityType': 'side_chat_note',
        'content': {
            'side_chat_id': side,
            'title': 'When does the plumber come?',
            'text': 'The plumber comes on Tuesday at nine.',
        },
    }
    assert datetime.fromisoformat(conversation['times'][note['id']]).utcoffset() == timedelta(0)
    assert [message['role'] for message in conversation['messages']] == ['user', 'assistant', 'activity']
    # The same note, with the same id, on the next load.
    assert marcel.client.get('/conversation', headers=ANN).json()['messages'][-1] == note


def test_the_main_conversation_sees_the_note_from_then_on(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Plumber?')
    marcel.send_to_the_conversation('ann', side, 'The plumber comes on Tuesday.')

    assert marcel.say('ann', 'When is the plumber here?') == 'Heard 2. Last: When is the plumber here?'
    _, sent = marcel.model.sent[-1]
    seen = _seen_by_the_model(sent)
    assert '<side_chat_note title=\\"Plumber?\\">' in seen
    assert 'The plumber comes on Tuesday.' in seen

    marcel.say('ann', 'And later?')
    _, later = marcel.model.sent[-1]
    assert 'The plumber comes on Tuesday.' in _seen_by_the_model(later)


def test_a_note_leaves_what_the_main_conversation_sent_before_byte_for_byte_unchanged(marcel: AppDriver) -> None:
    """The main conversation's prompt cache holds, and Claude accepts its stored history."""
    marcel.say('ann', 'Hello')
    marcel.say('ann', 'Again')
    stored_before = _dump(_stored(marcel, 'ann', 'ann'))
    instructions_before, sent_before = marcel.model.sent[-1]
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Plumber?')

    marcel.send_to_the_conversation('ann', side, 'The plumber comes on Tuesday.')
    marcel.say('ann', 'Third')
    instructions_with_note, sent_with_note = marcel.model.sent[-1]
    marcel.say('ann', 'Fourth')
    instructions_after, sent_after = marcel.model.sent[-1]

    # Everything sent before the note, exactly as it was sent.
    assert instructions_with_note == instructions_after == instructions_before
    assert _dump(sent_with_note[: len(sent_before)]) == _dump(sent_before)
    # The note is a new part at the end, after what was there.
    assert _dump(_stored(marcel, 'ann', 'ann')).startswith(stored_before[:-1])
    # And what the turn with the note sent is sent the same again on the next turn.
    assert _model_view(sent_after[: len(sent_with_note)]) == _model_view(sent_with_note)


def test_a_note_can_start_the_conversation(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Hi')

    assert marcel.send_to_the_conversation('ann', side, 'From the side.').status_code == 201

    assert marcel.say('ann', 'Hello') == 'Heard 1. Last: Hello'
    assert [m['role'] for m in marcel.client.get('/conversation', headers=ANN).json()['messages']] == [
        'activity',
        'user',
        'assistant',
    ]


def test_a_note_is_refused_while_the_main_conversation_is_answering(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Hi')
    marcel.say_and_lose_the_connection('ann', 'Main', marcel_finishes=False)

    refused = marcel.send_to_the_conversation('ann', side, 'Not now')

    assert refused.status_code == 409
    assert refused.json() == {
        'detail': 'Marcel is still answering in your conversation. Send it again when the answer is done.'
    }
    marcel.let_marcel_finish()
    assert marcel.catch_up('ann') == 'Heard 1. Last: Main'
    assert marcel.send_to_the_conversation('ann', side, 'Now').status_code == 201


def test_a_note_is_refused_while_the_main_conversation_waits_for_an_answer(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Hi')
    question = marcel.ask_marcel_to_send_a_mail('ann')

    refused = marcel.send_to_the_conversation('ann', side, 'Not now')

    assert refused.status_code == 409
    assert refused.json() == {
        'detail': 'Your conversation is waiting for your answer to a question. Answer it, then send this again.'
    }
    # The question can still be answered.
    assert marcel.answer('ann', question, approve=True)['outcome'] == {'type': 'success'}


def test_a_note_needs_some_text_and_not_too_much(marcel: AppDriver) -> None:
    side = marcel.start_side_chat('ann')

    for text in ('', '   ', 'x' * 4001):
        assert marcel.send_to_the_conversation('ann', side, text).status_code == 422
    assert marcel.send_to_the_conversation('ann', side, 'x' * 4000).status_code == 201
    assert marcel.client.post(f'/side-chats/{side}/to-conversation', json={}, headers=ANN).status_code == 422


# A member's side chats are theirs only


def test_another_member_cannot_list_read_send_to_send_from_or_delete_a_side_chat(marcel: AppDriver) -> None:
    marcel.say('ben', 'Bens own')
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Private')
    ann_before = marcel.client.get(f'/side-chats/{side}', headers=ANN).json()
    ben_main_before = _dump(_stored(marcel, 'ben', 'ben'))

    assert _side_chats(marcel, BEN) == []
    for answer in (
        marcel.client.get(f'/side-chats/{side}', headers=BEN),
        marcel.client.get(f'/side-chats/{side}/agent', headers=BEN),
        marcel.post_side_turn(side, 'Let me in', token='ben-app-token'),
        marcel.send_to_the_conversation('ben', side, 'Stolen'),
        marcel.client.delete(f'/side-chats/{side}', headers=BEN),
    ):
        assert answer.status_code == 404
        assert answer.json() == {'detail': 'There is no side chat with that id.'}

    assert marcel.client.get(f'/side-chats/{side}', headers=ANN).json() == ann_before
    assert _dump(_stored(marcel, 'ben', 'ben')) == ben_main_before
    assert asyncio.run(marcel.conversations.of('ann').load('ann', scope='ann')) is None
    assert marcel.say_on_the_side('ann', side, 'Still mine') == 'Heard 2. Last: Still mine'


def test_a_side_chat_turn_sees_its_own_members_main_conversation_only(marcel: AppDriver) -> None:
    marcel.say('ben', 'Bens secret plan')
    marcel.say('ann', 'Anns plan')
    side = marcel.start_side_chat('ann')

    marcel.say_on_the_side('ann', side, 'Hi')

    _, sent = marcel.model.sent[-1]
    assert 'Bens secret plan' not in _seen_by_the_model(sent)
    assert 'Anns plan' in _seen_by_the_model(sent)


# Helpers


def _summarised(marcel: AppDriver, member: str, summary: str) -> None:
    """Store a summary in the member's conversation, as summarising old history does."""
    parts = [CompactionPart(summary, id='c1', provider_name='anthropic'), TextPart('ok')]
    _stored_after(marcel, member, ModelResponse(parts=parts, model_name='summariser'))


def _stored_after(marcel: AppDriver, member: str, message: ModelMessage) -> None:
    """Add a message to the end of the member's stored conversation, as a model's answer would be."""

    async def add() -> None:
        conversation = await marcel.conversations.of(member).load(member, scope=member)
        assert conversation is not None
        conversation.messages.append(message)
        await marcel.conversations.of(member).save(conversation, scope=member)

    portal = marcel.client.portal
    assert portal is not None
    portal.call(add)


def _model_view(messages: list[ModelMessage]) -> list[dict[str, object]]:
    """Each message as a model is sent it: without the library's own bookkeeping (which run and
    which conversation a request came from), which no model is sent."""
    view = json.loads(_dump(messages))
    for message in view:
        for bookkeeping in ('run_id', 'conversation_id', 'metadata'):
            message.pop(bookkeeping, None)
    return view


def test_a_first_message_sent_as_parts_is_titled_by_its_words(marcel: AppDriver) -> None:
    # A message the app sends as parts of text, not one string, is titled by its text (api._first_words_typed).
    side = marcel.start_side_chat('ann')
    body = turn_body('unused')
    body['messages'] = [
        {
            'id': 'parts-1',
            'role': 'user',
            'content': [{'type': 'text', 'text': 'Trains to Antwerp'}, {'type': 'text', 'text': 'tomorrow'}],
        }
    ]
    marcel.client.post(f'/side-chats/{side}/agent', json=body, headers={'Authorization': 'Bearer ann-app-token'})

    [listed] = _side_chats(marcel)
    assert listed['title'] == 'Trains to Antwerp tomorrow'
