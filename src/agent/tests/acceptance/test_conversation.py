"""What Marcel must do, seen from the phone. These tests are the agreement with the owner.

Coding agents may not edit this folder (a hook blocks it). Change it only on the owner's say-so.
"""

from collections.abc import AsyncIterator

import httpx2
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.connections import KitService
from marcel_agent.proofs import Proofs
from marcel_agent.push import PushAddress
from tests.support.app_driver import AppDriver, start_marcel

ANN = {'Authorization': 'Bearer ann-app-token'}


def test_a_family_member_gets_an_answer(marcel: AppDriver) -> None:
    assert marcel.say('ann', 'Hello Marcel') == 'Heard 1. Last: Hello Marcel'


def test_the_conversation_continues_from_one_message_to_the_next(marcel: AppDriver) -> None:
    marcel.say('ann', 'Remember the plumber comes Tuesday')

    assert marcel.say('ann', 'When does he come?') == 'Heard 2. Last: When does he come?'


def test_each_member_has_their_own_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'A secret for Ann only')

    assert marcel.say('ben', 'What did Ann say?') == 'Heard 1. Last: What did Ann say?'


def test_the_app_cannot_pick_or_fork_a_conversation(marcel: AppDriver) -> None:
    marcel.post_turn('First', token='ann-app-token', thread='thread-a')

    second = marcel.post_turn('Second', token='ann-app-token', thread='thread-b')

    assert 'Heard 2. ' in second.text


def test_a_dropped_connection_does_not_lose_the_turn(marcel: AppDriver) -> None:
    assert marcel.say_and_lose_the_connection('ann', 'Book the plumber') == 'Heard 1. '

    assert marcel.catch_up('ann') == 'Heard 1. Last: Book the plumber'
    assert marcel.say('ann', 'Thanks') == 'Heard 2. Last: Thanks'


def test_the_owner_adds_a_member_and_their_phone_pairs_with_the_link(marcel: AppDriver) -> None:
    link = marcel.add_member('Cas')

    cas = marcel.pair(link)

    assert marcel.say_with(cas, 'Hello, I am new here') == 'Heard 1. Last: Hello, I am new here'
    assert marcel.say_with(cas, 'Do you know me now?') == 'Heard 2. Last: Do you know me now?'
    assert marcel.say('ann', 'And I am not new') == 'Heard 1. Last: And I am not new'


def test_a_pairing_link_works_once(marcel: AppDriver) -> None:
    link = marcel.add_member('Cas')
    marcel.pair(link)

    assert marcel.try_to_pair(link).status_code == 404


def test_a_member_who_taps_the_pairing_link_is_told_to_paste_it_in_the_app(marcel: AppDriver) -> None:
    link = marcel.add_member('Cas')

    page = marcel.tap(link)

    assert page.status_code == 200
    assert 'Open the Marcel app and paste this link' in page.text
    # Looking at the page does not use the link up.
    assert marcel.say_with(marcel.pair(link), 'Hello') == 'Heard 1. Last: Hello'


def test_marcel_asks_first_and_acts_once_the_member_agrees(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    assert marcel.outbox == []

    marcel.answer('ann', question, approve=True)

    assert marcel.outbox == ['a']


def test_marcel_does_not_do_what_the_member_refused(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    marcel.answer('ann', question, approve=False)
    # And a no cannot be turned into a yes afterwards.
    too_late = marcel.answer('ann', question, approve=True)

    assert too_late['type'] == 'RUN_ERROR'
    assert marcel.outbox == []


def test_a_yes_to_something_marcel_never_asked_is_not_acted_on(marcel: AppDriver) -> None:
    made_up = marcel.answer('ann', 'int-pyd_ai_tool_call_id__send_mail', approve=True)

    assert made_up['type'] == 'RUN_ERROR'
    assert marcel.outbox == []


def test_one_member_cannot_say_yes_for_another(marcel: AppDriver) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')

    not_theirs = marcel.answer('ben', question, approve=True)

    assert not_theirs['type'] == 'RUN_ERROR'
    assert marcel.outbox == []
    # Ann's own yes still works.
    marcel.answer('ann', question, approve=True)
    assert marcel.outbox == ['a']


def test_someone_without_a_valid_token_is_refused(marcel: AppDriver) -> None:
    assert marcel.post_turn('Hello', token=None).status_code == 401
    assert marcel.post_turn('Hello', token='not-a-family-token').status_code == 401


def test_the_backend_reports_that_it_is_up(marcel: AppDriver) -> None:
    response = marcel.client.get('/health')

    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}


def test_a_member_makes_their_assistant_their_own_and_nobody_elses_changes(marcel: AppDriver) -> None:
    ann = {'Authorization': 'Bearer ann-app-token'}
    ben = {'Authorization': 'Bearer ben-app-token'}
    juno = {'name': 'Juno', 'tone': 'playful', 'avatar': 'frog-00k8-0jeq'}

    assert marcel.client.patch('/assistant', json=juno, headers=ann).status_code == 200
    # Changing one thing later leaves the rest as it was.
    assert marcel.client.patch('/assistant', json={'avatar': 'duck-00k8-0jeq'}, headers=ann).status_code == 200

    assert marcel.client.get('/conversation', headers=ann).json()['assistant'] == {**juno, 'avatar': 'duck-00k8-0jeq'}
    theirs = marcel.client.get('/conversation', headers=ben).json()['assistant']
    assert theirs == {'name': 'Marcel', 'tone': 'plain', 'avatar': None}


def test_someone_without_a_valid_token_cannot_change_an_assistant(marcel: AppDriver) -> None:
    nobody = {'Authorization': 'Bearer not-a-family-token'}

    assert marcel.client.patch('/assistant', json={'name': 'Juno'}).status_code == 401
    assert marcel.client.patch('/assistant', json={'name': 'Juno'}, headers=nobody).status_code == 401


def test_the_owner_hears_once_when_a_connections_background_task_keeps_failing_and_once_when_it_works_again() -> None:
    failed = 3

    def health(_: httpx2.Request) -> httpx2.Response:
        success = '2026-12-13T09:00:00+00:00'
        error = {'at': success, 'error': 'the bank did not answer'}
        row = {'connector': 'bank', 'task': 'bank_fetch', 'member': None, 'lastSuccess': success, 'lastSkipped': None}
        return httpx2.Response(200, json={'tasks': [{**row, 'failedInARow': failed, 'lastError': error}]})

    def harry(proofs: Proofs) -> KitService:
        stand_in = httpx2.MockTransport(health)
        return KitService('http://harry:7430/mcp', service='harry', proofs=proofs, transport=stand_in)

    with start_marcel(kit=harry) as marcel:
        for member, phone in (('ann', 'a' * 64), ('ben', 'b' * 64)):
            headers = {'Authorization': f'Bearer {member}-app-token'}
            marcel.client.put('/push', json={'address': phone, 'sandbox': False}, headers=headers)

        marcel.look_at_the_tasks()
        marcel.look_at_the_tasks()
        failed = 0
        marcel.look_at_the_tasks()
        marcel.look_at_the_tasks()

        # Only Ann, the owner, and without the error: it passes through Apple.
        anns_phone = PushAddress('a' * 64, sandbox=False)
        assert marcel.pushed == [
            (anns_phone, 'Marcel', 'The background task bank_fetch of harry keeps failing.'),
            (anns_phone, 'Marcel', 'The background task bank_fetch of harry works again.'),
        ]
        told = {
            member: marcel.client.get('/conversation', headers={'Authorization': f'Bearer {member}-app-token'}).text
            for member in ('ann', 'ben')
        }
        assert 'the bank did not answer' in told['ann']
        assert 'bank_fetch' not in told['ben']


def test_a_job_that_watches_for_something_is_silent_until_there_is_news(marcel: AppDriver) -> None:
    ends: list[str | DeltaToolCalls] = [{0: DeltaToolCall(name='nothing_new', json_args='{}')}, 'It has shipped.']

    async def looks(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        yield ends.pop(0)

    phone = {'address': 'a1' * 32, 'sandbox': True}
    marcel.client.put('/push', json=phone, headers=ANN)
    marcel.jobs.add('ann', 'Tell Ann when her parcel ships.', marcel.jobs.now(), 'daily')

    with marcel.agent.override(model=FunctionModel(stream_function=looks)):
        marcel.run_due_jobs()
        silent = (list(marcel.pushed), marcel.client.get('/conversation', headers=ANN).json()['messages'])
        marcel.clock.passes(days=1)
        marcel.run_due_jobs()

    assert silent == ([], [])
    assert len(marcel.pushed) == 1
    [note] = marcel.client.get('/conversation', headers=ANN).json()['messages']
    assert note['content']['text'] == 'It has shipped.'
