import asyncio

from tests.support.app_driver import AppDriver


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
