import asyncio

from pydantic_ai.models.test import TestModel

from tests.support.app_driver import AppDriver, events_in


def test_the_token_must_be_sent_as_a_bearer_token(marcel: AppDriver) -> None:
    body = {'threadId': 't', 'runId': 'r', 'messages': [], 'tools': [], 'context': []}

    bare = marcel.client.post('/agent', json=body, headers={'Authorization': 'ann-app-token'})
    basic = marcel.client.post('/agent', json=body, headers={'Authorization': 'Basic ann-app-token'})

    assert bare.status_code == 401
    assert basic.status_code == 401
    assert bare.json() == {'detail': 'unknown or missing app token'}


def test_the_reply_is_an_event_stream(marcel: AppDriver) -> None:
    response = marcel.post_turn('Hello', token='ann-app-token')

    assert response.headers['content-type'].startswith('text/event-stream')
    assert '"type":"RUN_FINISHED"' in response.text


def test_the_conversation_is_stored_on_the_server_under_the_members_id(marcel: AppDriver) -> None:
    marcel.say('ben', 'Hello')

    assert asyncio.run(marcel.conversations.load('ben', scope='ben')) is not None
    assert asyncio.run(marcel.conversations.load('ben', scope='ann')) is None
    assert asyncio.run(marcel.conversations.load('from-the-app', scope='ben')) is None


def test_a_long_conversation_is_not_cut_off_by_a_request_cap(marcel: AppDriver) -> None:
    # The library's default cap is 50 model requests over the whole conversation.
    for turn in range(52):
        marcel.say('ann', f'Message {turn}')

    assert marcel.say('ann', 'Still there?') == 'Heard 53. Last: Still there?'


def test_the_backend_does_not_publish_a_description_of_itself(marcel: AppDriver) -> None:
    assert marcel.client.get('/openapi.json').status_code == 404
    assert marcel.client.get('/docs').status_code == 404


def test_the_bearer_scheme_is_accepted_in_any_letter_case(marcel: AppDriver) -> None:
    body = {'threadId': 't', 'runId': 'r', 'messages': [], 'tools': [], 'context': []}

    response = marcel.client.post('/agent', json=body, headers={'Authorization': 'bearer nobody'})

    assert response.json() == {'detail': 'unknown or missing app token'}


def test_a_phone_that_pairs_is_told_who_it_belongs_to(marcel: AppDriver) -> None:
    marcel.say('ann', 'Something of my own')
    marcel.say('ben', 'And something of mine')
    link = marcel.add_member('Cas')

    response = marcel.try_to_pair(link)

    assert response.status_code == 200
    answer = response.json()
    assert answer == {'token': answer['token'], 'member': {'id': 'cas', 'name': 'Cas', 'role': 'member'}}
    # A conversation of its own: Ann and Ben have each been heard once already.
    assert marcel.say_with(answer['token'], 'Hello') == 'Heard 1. Last: Hello'
    assert marcel.say_with(answer['token'], 'Again') == 'Heard 2. Last: Again'
    assert marcel.say('ann', 'Me again') == 'Heard 2. Last: Me again'


def test_a_wrong_used_or_late_pairing_code_gets_the_same_plain_answer(marcel: AppDriver) -> None:
    used = marcel.add_member('Cas')
    marcel.pair(used)
    late = marcel.add_member('Dee')
    marcel.clock.passes(hours=24, seconds=1)

    for link in (used, late, 'https://marcel.test/pair#never-given-out'):
        response = marcel.try_to_pair(link)
        assert response.status_code == 404
        assert response.json() == {'detail': 'unknown, used or expired pairing code'}


def test_pairing_needs_a_code(marcel: AppDriver) -> None:
    assert marcel.client.post('/pair', json={}).status_code == 422
    assert marcel.client.post('/pair', json={'code': 7}).status_code == 422


def test_a_pairing_code_far_longer_than_any_real_one_is_refused_unread(marcel: AppDriver) -> None:
    # Anyone on the internet can call this address, so it does not take in whatever it is sent.
    assert marcel.client.post('/pair', json={'code': 'x' * 200}).status_code == 404
    assert marcel.client.post('/pair', json={'code': 'x' * 201}).status_code == 422


def test_a_member_added_while_the_backend_runs_does_not_disturb_the_others(marcel: AppDriver) -> None:
    marcel.say('ann', 'Before')

    marcel.pair(marcel.add_member('Cas'))

    assert marcel.say('ann', 'After') == 'Heard 2. Last: After'
    assert marcel.say('ben', 'Hello') == 'Heard 1. Last: Hello'


def test_a_tool_that_declared_its_question_is_asked_in_those_words_with_its_button(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_book_the_plumber('ann')

    assert question['message'] == 'Book the plumber for a?'
    assert question['metadata'] == {'question': 'Book the plumber for a?', 'button': 'Book'}
    assert marcel.outbox == []


def test_a_declared_question_is_answered_like_any_other(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_book_the_plumber('ann')

    marcel.answer('ann', question['id'], approve=False, tool='book_plumber')
    assert marcel.outbox == []

    # In Ben's conversation: in Ann's the stand-in model has already had its answer.
    question = marcel.ask_marcel_to_book_the_plumber('ben')
    marcel.answer('ben', question['id'], approve=True, tool='book_plumber')
    assert marcel.outbox == ['plumber on a']


def test_a_question_without_declared_words_keeps_the_libraries_message(marcel: AppDriver) -> None:
    with marcel.agent.override(model=TestModel(call_tools=['send_mail'])):
        response = marcel.post_turn('Mail the plumber', token='ann-app-token')

    [question] = events_in(response.text)[-1]['outcome']['interrupts']
    assert question['message'] == 'Approve send_mail({"to":"a"})?'
    assert 'metadata' not in question


def test_the_public_key_connection_services_check_notes_with_is_published(marcel: AppDriver) -> None:
    response = marcel.client.get('/.well-known/jwks.json')

    assert response.status_code == 200
    assert response.json() == marcel.notes.public_keys()
    [key] = response.json()['keys']
    assert 'd' not in key
