"""The marcel-agent the app is tried against on the laptop (APP-TEST-1): the real backend, the scripted model."""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.function import AgentInfo

from marcel_agent.family import FamilyFile
from tests.support.app_driver import (
    PATIENCE,
    events_in,
    move_the_loops_clock,
    nothing_else_moves,
    reply_text,
    turn_body,
)
from tests.support.stand_in_backend import HELD, PHONE_SAID, PUSHED, HeldBack, main, start


def test_pairs_a_phone_and_answers_with_the_scripted_model(tmp_path: Path) -> None:
    app, link = start(tmp_path, port=7466)
    address, _, code = link.partition('/pair#')
    assert address == 'http://127.0.0.1:7466'
    with TestClient(app) as client:
        paired = client.post('/pair', json={'code': code})
        assert paired.status_code == 200, paired.text
        token = paired.json()['token']
        first = client.post('/agent', json=turn_body('Hello'), headers={'Authorization': f'Bearer {token}'})
        second = client.post('/agent', json=turn_body('And again'), headers={'Authorization': f'Bearer {token}'})
    assert reply_text(first.text) == 'Heard 1. Last: Hello'
    assert reply_text(second.text) == 'Heard 2. Last: And again'


def test_a_notification_is_written_down_for_the_phone_that_did_not_show_the_reply(tmp_path: Path) -> None:
    """MAR-306: two phones of Tess, each with its own address; the one that showed the reply is not told."""
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        phone = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        code = FamilyFile(tmp_path / 'family.json').another_phone('tess')
        ipad = client.post('/pair', json={'code': code}).json()['token']
        for token, address in ((phone, 'a1' * 32), (ipad, 'b2' * 32)):
            given = client.put('/push', json={'address': address, 'sandbox': True}, headers=_bearer(token))
            assert given.status_code == 204
        shown = client.post('/agent', json=turn_body('Hello'), headers=_bearer(phone)).text
        [run_id] = [event['runId'] for event in events_in(shown) if event['type'] == 'RUN_STARTED']
        assert client.post('/agent/seen', json={'runId': run_id}, headers=_bearer(phone)).status_code == 204
        deadline = time.monotonic() + 30
        while not (tmp_path / PUSHED).exists():
            assert time.monotonic() < deadline, 'nothing was written down'
            time.sleep(0.1)
    assert [json.loads(line) for line in (tmp_path / PUSHED).read_text().splitlines()] == [
        {'address': 'b2' * 32, 'sandbox': True, 'title': 'Marcel', 'body': 'Answered your message.'}
    ]


def _bearer(token: str) -> dict[str, str]:
    return {'Authorization': f'Bearer {token}'}


def test_the_family_is_one_member_called_tess_whose_marcel_has_no_avatar_yet(tmp_path: Path) -> None:
    start(tmp_path, port=7466)
    [member] = json.loads((tmp_path / 'family.json').read_text())
    assert (member['name'], member['role']) == ('Tess', 'owner')
    assert member['assistant'] == {'name': 'Marcel', 'tone': 'plain', 'avatar': None}


def test_a_new_start_makes_a_new_family_in_an_empty_folder(tmp_path: Path) -> None:
    start(tmp_path, port=7466)
    with pytest.raises(FileExistsError):
        start(tmp_path, port=7466)


def test_no_model_named_in_the_shell_is_ever_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A shell that loaded the family's settings names real models; the stand-in backend uses none of them, side chats
    included."""
    for setting in ('MARCEL_MODEL', 'MARCEL_FALLBACK_MODEL', 'MARCEL_SIDE_CHAT_MODEL', 'MARCEL_JOB_MODEL'):
        monkeypatch.setenv(setting, 'anthropic:claude-opus-5-5')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        side_chat = client.post('/side-chats', headers=headers).json()['id']
        on_the_side = client.post(f'/side-chats/{side_chat}/agent', json=turn_body('Hi'), headers=headers)
        main_turn = client.post('/agent', json=turn_body('Hello'), headers=headers)
    assert events_in(on_the_side.text)[-1]['type'] == 'RUN_FINISHED'
    assert reply_text(main_turn.text) == 'Heard 1. Last: Hello'


def test_a_side_chat_answers_as_the_scripted_model_and_asks_the_phone_for_nothing(tmp_path: Path) -> None:
    """BAR-1: a side chat is answered by the scripted model too, not by the library's stand-in that calls every tool."""
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        side_chat = client.post('/side-chats', headers=headers).json()['id']
        on_the_side = client.post(
            f'/side-chats/{side_chat}/agent', json=turn_body('Is it dry where I am'), headers=headers
        )
    assert reply_text(on_the_side.text) == 'Heard 1. Last: Is it dry where I am'
    assert [event for event in events_in(on_the_side.text) if event['type'].startswith('TOOL_CALL')] == []


def test_a_note_added_from_outside_is_in_the_conversation_of_a_running_backend(tmp_path: Path) -> None:
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        client.post('/agent', json=turn_body('Hello'), headers=headers)
        main(['--folder', str(tmp_path), '--add-note', 'The bins go out tonight.'], serve=never)
        *_, last = client.get('/conversation', headers=headers).json()['messages']
        after = client.post('/agent', json=turn_body('And again'), headers=headers)
    assert last['activityType'] == 'job_note'
    assert last['content']['text'] == 'The bins go out tonight.'
    assert reply_text(after.text) == 'Heard 2. Last: And again'


def test_it_asks_the_phone_where_it_is_and_takes_the_answer_later(tmp_path: Path) -> None:
    """MAR-119: so the app can be tried on a question about the place."""
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        client.post('/agent', json=turn_body('Is it dry where I am'), headers=headers)
        [call] = client.get('/conversation', headers=headers).json()['messages'][-1]['toolCalls']
        answer = turn_body('')
        answer['messages'] = [{'id': 'a', 'role': 'tool', 'toolCallId': call['id'], 'content': '{"place": "Gent"}'}]
        answered = client.post('/agent', json=answer, headers=headers)
    assert call['function'] == {'name': 'phone_location', 'arguments': '{}'}
    assert reply_text(answered.text) == 'Heard 1. Last: Is it dry where I am'
    assert (tmp_path / PHONE_SAID).read_text() == '{"place":"Gent"}\n'


def test_it_asks_the_phone_for_the_calendar_and_takes_the_answer_later(tmp_path: Path) -> None:
    """MAR-113: the app reads the open question from the conversation, and answers it when it can."""
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        client.post('/agent', json=turn_body('What is in my calendar'), headers=headers)
        message, waiting = client.get('/conversation', headers=headers).json()['messages']
        [call] = waiting['toolCalls']
        answer = turn_body('')
        answer['messages'] = [{'id': 'a', 'role': 'tool', 'toolCallId': call['id'], 'content': '{"events": []}'}]
        answered = client.post('/agent', json=answer, headers=headers)
        after = client.get('/conversation', headers=headers).json()['messages']
    assert call['function'] == {'name': 'phone_calendar', 'arguments': '{}'}
    assert reply_text(answered.text) == 'Heard 1. Last: What is in my calendar'
    assert [said['role'] for said in after] == ['user', 'assistant', 'tool', 'assistant']
    assert after[0] == message


ANNA = {
    'people': [
        {'name': 'Anna Peeters', 'phones': [{'label': 'mobile', 'number': '+32 470 12 34 56'}], 'mails': []},
    ]
}


def _answer(client: TestClient, headers: dict[str, str], content: str) -> tuple[str, dict[str, Any]]:
    """The phone answers the question the conversation ends with. Gives the answer's stream, and the conversation."""
    [call] = client.get('/conversation', headers=headers).json()['messages'][-1]['toolCalls']
    answer = turn_body('')
    answer['messages'] = [{'id': 'a', 'role': 'tool', 'toolCallId': call['id'], 'content': content}]
    answered = client.post('/agent', json=answer, headers=headers)
    return answered.text, call


def test_text_someone_finds_them_in_the_contacts_then_hands_off_the_message(tmp_path: Path) -> None:
    """MAR-231: the find-then-hand-off journey. The phone gets both questions; the member sends, so the answer comes as
    always once the phone has opened the message."""
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        client.post('/agent', json=turn_body('Text Anna I am late'), headers=headers)
        found, find = _answer(client, headers, json.dumps(ANNA))
        answered, hand_off = _answer(client, headers, '{"opened":"message"}')
    assert find['function'] == {'name': 'phone_contacts', 'arguments': '{"name":"Anna"}'}
    assert [event['toolCallName'] for event in events_in(found) if event['type'] == 'TOOL_CALL_START'] == [
        'phone_hand_off'
    ]
    assert hand_off['function']['name'] == 'phone_hand_off'
    assert json.loads(hand_off['function']['arguments']) == {
        'kind': 'message',
        'to': '+32 470 12 34 56',
        'text': 'I am late',
    }
    assert reply_text(answered) == 'Heard 1. Last: Text Anna I am late'
    assert (tmp_path / PHONE_SAID).read_text() == json.dumps(ANNA, separators=(',', ':')) + '\n{"opened":"message"}\n'


@pytest.mark.parametrize(
    'phone_says',
    [
        '{"error":"The member has not allowed Marcel to see their contacts."}',
        '{"people":[]}',
        '{"people":[{"name":"Anna Peeters","phones":[],"mails":["anna@example.com"]}]}',
    ],
)
def test_without_a_number_to_text_it_answers_at_once(tmp_path: Path, phone_says: str) -> None:
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        client.post('/agent', json=turn_body('Text Anna I am late'), headers=headers)
        answered, _ = _answer(client, headers, phone_says)
    assert reply_text(answered) == 'Heard 1. Last: Text Anna I am late'
    assert (tmp_path / PHONE_SAID).read_text() == phone_says + '\n'


def test_find_someone_asks_the_contacts_by_the_name_typed(tmp_path: Path) -> None:
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        client.post('/agent', json=turn_body('Find Anna'), headers=headers)
        answered, find = _answer(client, headers, json.dumps(ANNA))
    assert find['function'] == {'name': 'phone_contacts', 'arguments': '{"name":"Anna"}'}
    assert reply_text(answered) == 'Heard 1. Last: Find Anna'


def test_remember_that_writes_a_note_and_the_app_sees_it_remembered(tmp_path: Path) -> None:
    """MAR-240: the journey through the Memory page needs a note Marcel wrote."""
    app, link = start(tmp_path, port=7466)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        reply = client.post('/agent', json=turn_body('Remember that Tess likes tea'), headers=headers)
        memory = client.get('/memory', headers=headers).json()
    marks = [event['content'] for event in events_in(reply.text) if event.get('activityType') == 'memory_saved']
    assert marks == [{'note': 'notes.md', 'text': 'Tess likes tea'}]
    assert reply_text(reply.text) == 'Heard 1. Last: Remember that Tess likes tea'
    assert memory == {'groups': [{'title': None, 'notes': [{'name': 'notes.md', 'line': 'Tess likes tea'}]}]}


def test_an_answer_is_held_back_as_long_as_the_file_says(tmp_path: Path) -> None:
    app, link = start(tmp_path, port=7466)
    held = tmp_path / HELD
    held.write_text('0\n')
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        headers = {'Authorization': f'Bearer {token}'}
        with ThreadPoolExecutor() as phone:
            asked = phone.submit(client.post, '/agent', json=turn_body('Hello'), headers=headers)
            for pieces in ('1\n', None):
                _wait_until_running(client, headers)
                # A held answer cannot end; the pause only gives an answer that is not held time to end.
                time.sleep(0.3)
                assert not asked.done()
                assert client.get('/conversation', headers=headers).json()['running'] is True
                held.unlink() if pieces is None else held.write_text(pieces)
            answer = asked.result(timeout=PATIENCE)
    assert reply_text(answer.text) == 'Heard 1. Last: Hello'


def _wait_until_running(client: TestClient, headers: dict[str, str]) -> None:
    """Waits until the backend shows the turn as running: the phone's request has reached the turn, however long
    that took on a busy machine. Fails after the patience (`PATIENCE`), when it never does."""
    deadline = time.monotonic() + PATIENCE
    while not client.get('/conversation', headers=headers).json()['running']:
        assert time.monotonic() < deadline, 'the turn never showed as running'
        time.sleep(0.01)


@pytest.mark.anyio
async def test_the_file_says_how_many_pieces_of_an_answer_may_come(tmp_path: Path) -> None:
    file = tmp_path / HELD
    info = AgentInfo(
        function_tools=[], allow_text_output=True, output_tools=[], model_settings=None,
        model_request_parameters=ModelRequestParameters(), instructions=None,
    )  # fmt: skip
    for says, comes in (('', 0), ('0', 0), ('1', 1)):
        file.write_text(says)
        answer = HeldBack(tmp_path).reply([ModelRequest(parts=[UserPromptPart('Hello')])], info)
        came = [await asyncio.wait_for(anext(answer), PATIENCE) for _ in range(comes)]
        assert came == ['Heard 1. '][:comes]
        assert not await _comes_while_the_file_stays(answer), f'a piece came while the file said {says!r}'


async def _comes_while_the_file_stays(answer: AsyncIterator[str]) -> bool:
    """Whether the answer's next piece comes while the file stays as it is. The held answer looks at the file again
    and again: the loop's clock is moved on past many of its looks, so how slow the machine is decides nothing."""
    next_piece = asyncio.ensure_future(anext(answer))
    for _ in range(20):
        await nothing_else_moves()
        move_the_loops_clock(1)
    await nothing_else_moves()
    came = next_piece.done()
    next_piece.cancel()
    return came


def test_a_note_needs_the_folder_of_a_backend(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['--add-note', 'The bins go out tonight.'], serve=never)
    assert '--add-note needs --folder' in capsys.readouterr().err


def never(*_: object, **__: object) -> None:
    raise AssertionError('it served')


Served = list[tuple[object, str, int]]


def serve_into(served: Served) -> Callable[..., None]:
    return lambda app, host, port: served.append((app, host, port))


def test_main_prints_the_link_and_serves_on_this_machine_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served: Served = []
    main(['--port', '7499', '--folder', str(tmp_path)], serve=serve_into(served))
    [(_, host, port)] = served
    assert (host, port) == ('127.0.0.1', 7499)
    out = capsys.readouterr().out
    link = out.split('\n')[0].removeprefix('Pair the app with: ')
    assert link.startswith('http://127.0.0.1:7499/pair#')
    assert out == f'Pair the app with: {link}\nIts data is in {tmp_path}\n'
    assert (tmp_path / 'family.json').exists()


def test_main_serves_on_7466_in_a_new_folder_that_goes_when_it_stops(capsys: pytest.CaptureFixture[str]) -> None:
    folders: list[Path] = []

    def serve(app: object, host: str, port: int) -> None:
        assert port == 7466
        folder = Path(capsys.readouterr().out.split('Its data is in ')[1].strip())
        assert folder.name.startswith('marcel-stand-in-')
        [member] = json.loads((folder / 'family.json').read_text())
        assert member['name'] == 'Tess'
        folders.append(folder)

    main([], serve=serve)
    [folder] = folders
    assert not folder.exists()
