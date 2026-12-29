"""BE-7: a turn that a restart cuts off is told: one line in the conversation, and on the phone if the app is closed."""

import json
import logging
import re
from collections.abc import AsyncIterator, Generator
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import UserPromptPart
from pydantic_ai.models.test import TestModel

from marcel_agent import cut_off, sent_before
from marcel_agent.config import Settings
from marcel_agent.cut_off import CUT_OFF, RUNNING, cut_off_in
from marcel_agent.history import for_the_app, with_waiting_cut_offs
from tests.support import app_driver
from tests.support.app_driver import PATIENCE, AppDriver, events_in, start_marcel, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}
PHONE = 'a1' * 32
LINE = re.compile(
    r'My reply to your message of \w+day \d+ \w+ at \d\d:\d\d was cut off by a restart of the home server, '
    r'so what you asked may or may not have been done\.'
)
# A yes is told in the words a second yes is refused in (MAR-200).
LINE_AFTER_A_YES = re.compile(
    r'My reply to your yes of \w+day \d+ \w+ at \d\d:\d\d was cut off by a restart of the home server, '
    r'so what you said yes to may have been done, and it will not be done again\.'
)

# Claude keeps one copy of a conversation; any other provider keeps two (TwoCopies).
ONE_COPY = Settings(model='anthropic:claude-opus-5-5', fallback_model='none')
TWO_COPIES = Settings(model='openai:gpt-5', fallback_model='none')


@pytest.fixture(params=[ONE_COPY, TWO_COPIES], ids=['one copy', 'two copies'])
def settings(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Every Marcel of the test has the same members' folders: starting a second one is a restart."""
    monkeypatch.setattr(app_driver, 'members_folder', lambda: tmp_path)
    return request.param


@pytest.fixture
def marcel(settings: Settings) -> Generator[AppDriver]:
    """The Marcel before the restart. Left running, it is one that was killed: it never got to clean up."""
    with start_marcel(settings) as marcel:
        yield marcel


def loaded(marcel: AppDriver, query: str = '') -> dict[str, Any]:
    response = marcel.client.get(f'/conversation{query}', headers=ANN)
    assert response.status_code == 200, response.text
    return response.json()


def older_pages(marcel: AppDriver) -> list[dict[str, Any]]:
    """Every page before the newest, each as short as a page can be."""
    pages = [loaded(marcel, '?limit=1')]
    while (before := pages[-1]['older']) is not None:
        pages.append(loaded(marcel, f'?limit=1&before={before}'))
    return pages[1:]


def lines(marcel: AppDriver) -> list[str]:
    return [message['content']['text'] for message in loaded(marcel)['messages'] if message['role'] == 'activity']


def stored(marcel: AppDriver) -> list[str]:
    portal = marcel.client.portal
    assert portal is not None
    kept = portal.call(marcel.conversations.of('ann').load, 'ann')
    return [] if kept is None else [line.content for message in kept.messages if (line := cut_off_in(message))]


def phone(marcel: AppDriver) -> None:
    assert marcel.client.put('/push', json={'address': PHONE, 'sandbox': True}, headers=ANN).status_code == 204


def told(marcel: AppDriver) -> list[str]:
    return [body for _, _, body in marcel.pushed]


def logged(caplog: pytest.LogCaptureFixture, folder: Path, what: str) -> None:
    """The log names the file, and holds the cause."""
    [record] = [record for record in caplog.records if record.name == 'marcel_agent.cut_off']
    assert record.getMessage() == f'{folder / "ann" / RUNNING} {what}'
    assert record.exc_info
    assert isinstance(record.exc_info[1], (OSError, ValueError))


def kept(folder: Path) -> list[dict[str, Any]]:
    return json.loads((folder / 'ann' / RUNNING).read_text())


@pytest.mark.parametrize('stopped', ['killed', 'stopped'])
def test_a_reply_cut_off_by_a_restart_is_told_once_in_the_conversation_and_on_the_phone(
    settings: Settings, stopped: str, tmp_path: Path
) -> None:
    with ExitStack() as before:
        marcel = before.enter_context(start_marcel(settings))
        marcel.say('ann', 'Hello')
        marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)
        if stopped == 'stopped':
            before.close()

        with start_marcel(settings) as restarted:
            phone(restarted)
            [line] = stored(restarted)
            assert LINE.fullmatch(line)
            assert restarted.pushed == []
            restarted.look_at_the_cut_offs()
            restarted.look_at_the_cut_offs()
            assert told(restarted) == [CUT_OFF]
            assert restarted.pushed[0][1] == 'Marcel'
            assert [message['role'] for message in loaded(restarted)['messages']] == ['user', 'assistant', 'activity']
            assert lines(restarted) == [line]
            assert kept(tmp_path) == []

            restarted.say('ann', 'Was it done?')
            sent = str(restarted.model.sent[-1][1])
            assert '<cut_off>' in sent
            assert line in sent
            assert lines(restarted) == [line]

        before.close()
        with start_marcel(settings) as again:
            phone(again)
            again.look_at_the_cut_offs()
            assert (lines(again), again.pushed) == ([line], [])


def test_the_first_message_ever_cut_off_is_told_too(marcel: AppDriver, settings: Settings) -> None:
    marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)

    with start_marcel(settings) as restarted:
        [line] = lines(restarted)
        assert LINE.fullmatch(line)


def test_a_conversation_with_the_introduction_and_a_cut_off_line_is_read_back_whole(
    marcel: AppDriver, settings: Settings
) -> None:
    """MAR-6 beside BE-7: each is shown as what it is, in its place, and the model is sent both."""
    introduction = marcel.client.post('/assistant/introduction', headers=ANN).json()
    marcel.say('ann', 'Hello')
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)

    with start_marcel(settings) as restarted:
        so_far = loaded(restarted)
        first, hello, reply, line = so_far['messages']
        assert first == introduction
        assert first['content'].startswith("Hi, I'm Marcel, your own assistant.")
        assert (hello['role'], hello['content']) == ('user', 'Hello')
        assert reply['role'] == 'assistant'
        assert (line['role'], line['activityType']) == ('activity', 'job_note')
        assert LINE.fullmatch(line['content']['text'])
        assert set(so_far['times']) == {message['id'] for message in so_far['messages']}

        assert restarted.client.post('/assistant/introduction', headers=ANN).status_code == 204
        assert loaded(restarted) == so_far

        restarted.say('ann', 'Was it done?')
        sent = str(restarted.model.sent[-1][1])
        assert '<introduction>' in sent
        assert '<cut_off>' in sent
        assert loaded(restarted)['messages'][:4] == so_far['messages']


@pytest.mark.parametrize('breaks', [False, True], ids=['answered', 'failed'])
def test_a_turn_that_ended_gets_no_line(marcel: AppDriver, settings: Settings, breaks: bool) -> None:
    if breaks:
        marcel.model.break_next_reply()
    marcel.say('ann', 'Hello')
    marcel.wait_for_the_reply('ann')

    with start_marcel(settings) as restarted:
        phone(restarted)
        restarted.look_at_the_cut_offs()
        assert (lines(restarted), restarted.pushed) == ([], [])


def test_a_turn_saved_just_before_the_stop_gets_no_line(
    marcel: AppDriver, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Killed between the save and the turn's end."""
    monkeypatch.setattr(cut_off.CutOffTurns, 'ended', lambda *_, **__: None)
    marcel.say('ann', 'Hello')
    assert len(kept(tmp_path)) == 1

    with start_marcel(settings) as restarted:
        assert lines(restarted) == []
        assert kept(tmp_path) == []


@pytest.mark.parametrize('query', ['', '?after=0'])
def test_an_app_that_is_open_shows_the_line_and_the_phone_stays_quiet(
    marcel: AppDriver, settings: Settings, query: str
) -> None:
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)

    with start_marcel(settings) as restarted:
        phone(restarted)
        assert 'cut off by a restart' in str(loaded(restarted, query))
        restarted.look_at_the_cut_offs()
        assert restarted.pushed == []


def test_a_new_message_counts_as_an_open_app(marcel: AppDriver, settings: Settings) -> None:
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)

    with start_marcel(settings) as restarted:
        phone(restarted)
        restarted.say('ann', 'Hello?')
        restarted.look_at_the_cut_offs()
        assert restarted.pushed == []


def test_an_older_page_does_not_count_as_shown(marcel: AppDriver, settings: Settings) -> None:
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)

    with start_marcel(settings) as restarted:
        phone(restarted)
        loaded(restarted, '?before=unknown')
        restarted.look_at_the_cut_offs()
        assert told(restarted) == [CUT_OFF]


def test_the_phone_is_told_only_after_an_open_app_had_its_time(
    marcel: AppDriver, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)

    # The time is counted on the server's clock from its start, which real time moves on too. Half of it is
    # left after the first wait: far more than a busy machine takes for the rest of the test (MAR-301).
    monkeypatch.setattr(app_driver, 'CUT_OFF_SHOWN_WITHIN', 3600)
    with start_marcel(settings) as restarted:
        phone(restarted)
        portal = restarted.client.portal
        assert portal is not None
        looking = portal.start_task_soon(restarted.server.state.cut_off.look)
        try:
            restarted.say('ben', 'Hello')
            assert (looking.done(), restarted.pushed) == (False, [])
            restarted.let_the_server_wait(1800)
            restarted.say('ben', 'Hello')
            assert (looking.done(), restarted.pushed) == (False, [])
            restarted.let_the_server_wait(1801)
            looking.result(timeout=PATIENCE)
        finally:
            # One that still waits would keep the server from stopping.
            looking.cancel()
        assert told(restarted) == [CUT_OFF]


def test_a_phone_that_could_not_be_told_is_told_at_a_later_look(marcel: AppDriver, settings: Settings) -> None:
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)

    with start_marcel(settings) as restarted:
        restarted.look_at_the_cut_offs()
        phone(restarted)
        restarted.look_at_the_cut_offs()
        assert told(restarted) == [CUT_OFF]


def test_a_yes_that_was_cut_off_is_told_at_once_and_added_once_no_question_is_open(
    marcel: AppDriver, settings: Settings
) -> None:
    question = marcel.ask_marcel_to_send_a_mail('ann')
    body = turn_body('')
    body['messages'] = []
    body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': {'approved': True}}]
    marcel.model.hold()
    with marcel.client.stream('POST', '/agent', json=body, headers=ANN) as reply:
        for piece in reply.iter_text():
            if 'TEXT_MESSAGE_CONTENT' in piece:
                break
    assert marcel.outbox == ['a']

    with start_marcel(settings) as restarted:
        phone(restarted)
        assert stored(restarted) == []
        # An app that asks only what is new is not given the line, so the phone is told.
        assert 'cut off' not in str(loaded(restarted, '?after=0'))
        restarted.look_at_the_cut_offs()
        restarted.look_at_the_cut_offs()
        assert (told(restarted), stored(restarted)) == ([CUT_OFF], [])
        [line] = lines(restarted)
        assert LINE_AFTER_A_YES.fullmatch(line)
        # The card says so too, and offers no yes again (MAR-10).
        [card] = loaded(restarted)['questions']
        assert (card['id'], card['answer']) == (question, 'not_known')

        restarted.say('ann', 'Never mind')
        # Also on an older page that ends with the question: nothing there is still being carried out.
        [older] = [page for page in older_pages(restarted) if page['questions']]
        assert [(card['id'], card['answer']) for card in older['questions']] == [(question, 'not_known')]
        restarted.look_at_the_cut_offs()
        assert (lines(restarted), stored(restarted), told(restarted)) == ([line], [line], [CUT_OFF])


def test_the_line_waits_while_marcel_answers(marcel: AppDriver, settings: Settings, tmp_path: Path) -> None:
    marcel.say('ann', 'Hello')
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True}

    with start_marcel(settings) as restarted:
        restarted.say_and_lose_the_connection('ann', 'Swimming', marcel_finishes=False)
        (tmp_path / 'ann' / RUNNING).write_text(json.dumps([turn]))
        restarted.look_at_the_cut_offs()
        assert stored(restarted) == []
        restarted.let_marcel_finish()
        restarted.wait_for_the_reply('ann')
        restarted.look_at_the_cut_offs()
        [line] = stored(restarted)
        assert 'of Sunday 13 December at 09:00 was' in line


def test_a_line_added_just_before_a_stop_is_not_added_again(
    marcel: AppDriver, settings: Settings, tmp_path: Path
) -> None:
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)
    with start_marcel(settings) as restarted:
        [turn] = kept(tmp_path)
        (tmp_path / 'ann' / RUNNING).write_text(json.dumps([{**turn, 'added': False}]))
        # Said after the turn that was cut off: it does not make that one a turn that was saved.
        restarted.say('ann', 'Hello')
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([{**turn, 'added': False}]))

    with start_marcel(settings) as again:
        assert len(stored(again)) == 1
        [turn] = kept(tmp_path)
        assert turn['added']


def test_a_turn_that_runs_is_not_told_as_cut_off(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.say_and_lose_the_connection('ann', 'Swimming', marcel_finishes=False)
    marcel.look_at_the_cut_offs()
    assert (lines(marcel), marcel.pushed) == ([], [])


def test_no_turn_starts_while_the_line_is_added(
    marcel: AppDriver, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marcel.say('ann', 'Hello')
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True}
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([turn]))
    turns, real, busy = marcel.server.state.turns, cut_off.CutOffTurns._add_lines, []

    async def watched(*args: Any) -> bool:
        busy.append(turns.running('ann'))
        return await real(*args)

    monkeypatch.setattr(cut_off.CutOffTurns, '_add_lines', watched)
    marcel.look_at_the_cut_offs()
    assert (busy, turns.running('ann')) == ([True], False)


def test_the_line_has_the_time_it_was_added_and_members_without_one_are_passed_over(
    marcel: AppDriver, settings: Settings
) -> None:
    """Ben comes after Ann, who never had a turn."""
    marcel.say_and_lose_the_connection('ben', 'Hello', marcel_finishes=False)

    with start_marcel(settings) as restarted:
        given = restarted.client.get('/conversation', headers={'Authorization': 'Bearer ben-app-token'}).json()
        [line] = given['messages']
        added = datetime.fromisoformat(given['times'][line['id']])
        assert added.tzinfo is not None
        assert abs(datetime.now(UTC) - added) < timedelta(minutes=1)


def test_a_turn_begun_the_moment_its_last_message_was_said_was_saved(
    marcel: AppDriver, settings: Settings, tmp_path: Path
) -> None:
    marcel.say('ann', 'Hello')
    portal = marcel.client.portal
    assert portal is not None
    whole = portal.call(marcel.conversations.of('ann').load, 'ann')
    assert whole is not None
    last = max(message.timestamp for message in whole.messages if message.timestamp is not None)
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([{'run': 'r', 'at': last.isoformat()}]))

    with start_marcel(settings) as restarted:
        assert lines(restarted) == []


def test_the_time_is_that_of_the_family(marcel: AppDriver, settings: Settings, tmp_path: Path) -> None:
    marcel.say('ann', 'Hello')
    turn = {'run': 'r', 'at': '2026-12-13T23:30:00Z', 'cut_off': True}
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([turn]))

    with start_marcel(settings.model_copy(update={'timezone': 'Europe/Brussels'})) as restarted:
        [line] = lines(restarted)
        assert 'of Monday 14 December at 00:30 was' in line


def test_a_damaged_file_holds_nobody_up(
    marcel: AppDriver, settings: Settings, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    marcel.say('ann', 'Hello')
    (tmp_path / 'ann' / RUNNING).write_text('{')
    marcel.server.state.cut_off.waiting('ann')
    logged(caplog, tmp_path, 'cannot be read, so no turn in it is told as cut off')

    with start_marcel(settings) as restarted:
        assert lines(restarted) == []
        restarted.say('ann', 'Hello again')


def test_one_members_trouble_holds_up_neither_the_start_nor_the_others(
    marcel: AppDriver, settings: Settings, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    marcel.say('ann', 'Hello')
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True}
    marcel.say('ben', 'Hello')
    for member in ('ann', 'ben'):
        (tmp_path / member / RUNNING).write_text(json.dumps([turn]))
    (tmp_path / 'ann' / 'conversation.sqlite').write_text('not a database, and long enough to be seen as one' * 99)
    for beside in (tmp_path / 'ann').glob('conversation.sqlite-*'):
        beside.unlink()

    with caplog.at_level(logging.ERROR), start_marcel(settings) as restarted:
        shown = restarted.client.get('/conversation', headers={'Authorization': 'Bearer ben-app-token'}).json()
    assert 'cut off by a restart' in str(shown)
    said = [record.getMessage() for record in caplog.records if record.name == 'marcel_agent.cut_off']
    assert set(said) == {'A turn that was cut off could not be told; trying again later'}


def test_a_turn_that_cannot_be_kept_does_not_begin_and_can_be_sent_again(
    marcel: AppDriver, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    real, full = cut_off.write_whole, OSError('full')

    def on_a_full_disk(*_: object) -> None:
        raise full

    body = turn_body('Hello')
    monkeypatch.setattr(cut_off, 'write_whole', on_a_full_disk)
    refused = marcel.client.post('/agent', json=body, headers=ANN)
    assert (refused.status_code, marcel.model.sent) == (503, [])
    logged(caplog, tmp_path, 'cannot be written, so a message is not answered')

    monkeypatch.setattr(cut_off, 'write_whole', real)
    assert marcel.client.post('/agent', json=body, headers=ANN).status_code == 200


def test_when_the_fingerprints_cannot_be_kept_the_turn_is_not_taken_for_one_that_ran(
    marcel: AppDriver, tmp_path: Path
) -> None:
    (tmp_path / 'ann' / '.turns-begun').mkdir(parents=True)
    assert marcel.client.post('/agent', json=turn_body('Hello'), headers=ANN).status_code == 503
    assert not (tmp_path / 'ann' / RUNNING).exists() or kept(tmp_path) == []


@pytest.mark.parametrize('on_the_side', [False, True], ids=['conversation', 'side chat'])
def test_a_turn_whose_fingerprints_cannot_be_written_is_not_kept_as_running(
    marcel: AppDriver, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, on_the_side: bool
) -> None:
    """The disk is full after the turn itself was kept."""
    address = f'/side-chats/{marcel.start_side_chat("ann")}/agent' if on_the_side else '/agent'
    marcel.say('ann', 'Hello')

    def on_a_full_disk(*_: object) -> None:
        assert len(kept(tmp_path)) == 1
        raise OSError('full')

    monkeypatch.setattr(sent_before, 'write_whole', on_a_full_disk)
    assert marcel.client.post(address, json=turn_body('Swimming'), headers=ANN).status_code == 503
    assert kept(tmp_path) == []


@pytest.mark.parametrize('when', ['ended', 'shown'])
def test_a_full_disk_after_the_turn_breaks_nothing(
    marcel: AppDriver,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    when: str,
) -> None:
    def on_a_full_disk(*_: object) -> None:
        raise OSError('full')

    if when == 'ended':
        marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)
        monkeypatch.setattr(cut_off, 'write_whole', on_a_full_disk)
        marcel.let_marcel_finish()
        marcel.wait_for_the_reply('ann')
        assert len(loaded(marcel)['messages']) == 2
    else:
        turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True}
        marcel.say('ann', 'Hello')
        (tmp_path / 'ann' / RUNNING).write_text(json.dumps([turn]))
        monkeypatch.setattr(cut_off, 'write_whole', on_a_full_disk)
        assert len(lines(marcel)) == 1
    logged(caplog, tmp_path, 'cannot be written')


@pytest.mark.parametrize('side', [None, 's'], ids=['conversation', 'side chat'])
def test_a_reply_that_breaks_off_with_an_error_has_ended(marcel: AppDriver, tmp_path: Path, side: str | None) -> None:
    marcel.say('ann', 'Hello')
    turns = marcel.server.state.cut_off

    async def breaks() -> AsyncIterator[str]:
        yield 'Well'
        raise RuntimeError('gone')

    async def heard() -> None:
        turns.begin('ann', 'r', side_chat=side, yes=False)
        pieces = turns.until_ended('ann', 'r', breaks(), side_chat=side)
        assert await anext(pieces) == 'Well'
        assert len(kept(tmp_path)) == 1
        with pytest.raises(RuntimeError, match='gone'):
            await anext(pieces)

    portal = marcel.client.portal
    assert portal is not None
    portal.call(heard)
    assert kept(tmp_path) == []


def side_chat(marcel: AppDriver, side: str) -> list[tuple[str, str]]:
    """Who said what in a side chat, as the app is given it."""
    given = marcel.client.get(f'/side-chats/{side}', headers=ANN)
    assert given.status_code == 200, given.text
    return [
        (message['role'], message['content']['text'] if message['role'] == 'activity' else message.get('content', ''))
        for message in given.json()['messages']
    ]


def cut_off_on_the_side(marcel: AppDriver, side: str, body: dict[str, Any]) -> None:
    """Send a turn in a side chat that is still being answered when the test goes on."""
    marcel.model.hold()
    with marcel.client.stream('POST', f'/side-chats/{side}/agent', json=body, headers=ANN) as reply:
        assert reply.status_code == 200, reply.read()
        for piece in reply.iter_text():
            if 'TEXT_MESSAGE_CONTENT' in piece:
                break


@pytest.mark.parametrize('stopped', ['killed', 'stopped'])
def test_a_side_chats_reply_cut_off_by_a_restart_is_told_once_there_and_nowhere_else(
    settings: Settings, stopped: str, tmp_path: Path
) -> None:
    with ExitStack() as before:
        marcel = before.enter_context(start_marcel(settings))
        side = marcel.start_side_chat('ann')
        marcel.say_on_the_side('ann', side, 'Hello')
        body = turn_body('Book the plumber')
        cut_off_on_the_side(marcel, side, body)
        if stopped == 'stopped':
            before.close()

        with start_marcel(settings) as restarted:
            phone(restarted)
            restarted.look_at_the_cut_offs()
            *earlier, asked, (role, line) = side_chat(restarted, side)
            assert [who for who, _ in earlier] == ['user', 'assistant']
            assert asked == ('user', 'Book the plumber')
            assert role == 'activity'
            assert LINE.fullmatch(line)
            assert loaded(restarted)['messages'] == []
            assert restarted.pushed == []
            assert kept(tmp_path) == []

            # The app finds the message under the id it gave it, and it is not carried out a second time.
            given = restarted.client.get(f'/side-chats/{side}', headers=ANN).json()
            [sent] = body['messages']  # type: ignore[misc]
            assert given['messages'][2]['id'] == sent['id']
            again = restarted.client.post(f'/side-chats/{side}/agent', json=body, headers=ANN)
            assert again.status_code == 409

            assert restarted.say_on_the_side('ann', side, 'Was it done?') == 'Heard 3. Last: Was it done?'
            assert line in str(restarted.model.sent[-1][1])

        before.close()
        with start_marcel(settings) as once_more:
            once_more.look_at_the_cut_offs()
            said = side_chat(once_more, side)
            assert [text for _, text in said].count(line) == 1
            assert [text for _, text in said].count('Book the plumber') == 1
            assert loaded(once_more)['messages'] == []


def test_the_message_kept_in_a_side_chat_has_the_time_it_was_sent(marcel: AppDriver, settings: Settings) -> None:
    side = marcel.start_side_chat('ann')
    before = datetime.now(UTC)
    cut_off_on_the_side(marcel, side, turn_body('Hello'))
    after = datetime.now(UTC)

    with start_marcel(settings) as restarted:
        given = restarted.client.get(f'/side-chats/{side}', headers=ANN).json()
        asked = given['messages'][0]
        assert before <= datetime.fromisoformat(given['times'][asked['id']]) <= after

        portal = restarted.client.portal
        assert portal is not None
        whole = portal.call(restarted.conversations.of('ann').load, side)
        assert whole is not None
        [typed] = whole.messages[0].parts
        assert isinstance(typed, UserPromptPart)
        assert before <= typed.timestamp <= after


def test_every_message_a_cut_off_side_turn_answered_is_kept_by_its_words(marcel: AppDriver, settings: Settings) -> None:
    """One sent along from a turn that failed, one in pieces, one without words."""
    side = marcel.start_side_chat('ann')
    body = turn_body('First')
    body['messages'] = [
        {'id': 'a', 'role': 'user', 'content': 'First'},
        {'id': 'b', 'role': 'user', 'content': '  '},
        {'id': 'c', 'role': 'user', 'content': [{'type': 'text', 'text': 'Then'}, {'type': 'text', 'text': 'this'}]},
    ]
    cut_off_on_the_side(marcel, side, body)

    with start_marcel(settings) as restarted:
        assert side_chat(restarted, side)[:-1] == [('user', 'First'), ('user', 'Then this')]


def test_the_conversation_and_a_side_chat_cut_off_together_each_get_their_own_line(
    marcel: AppDriver, settings: Settings, tmp_path: Path
) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_and_lose_the_connection('ann', 'Book the plumber', marcel_finishes=False)
    cut_off_on_the_side(marcel, side, turn_body('Quick question'))
    assert [turn['side_chat'] for turn in kept(tmp_path)] == [None, side]

    with start_marcel(settings) as restarted:
        phone(restarted)
        # A message in the side chat does not show the line in the conversation: the phone is still told.
        restarted.say_on_the_side('ann', side, 'Hello?')
        restarted.look_at_the_cut_offs()
        assert told(restarted) == [CUT_OFF]
        assert [who for who, _ in side_chat(restarted, side)] == ['user', 'activity', 'user', 'assistant']
        assert len(lines(restarted)) == 1
        assert kept(tmp_path) == []


def test_a_side_turn_with_the_same_id_as_one_of_the_conversation_ends_on_its_own(
    marcel: AppDriver, tmp_path: Path
) -> None:
    turns = marcel.server.state.cut_off
    marcel.say('ann', 'Hello')
    turns.begin('ann', 'r', yes=False)
    turns.begin('ann', 'r', side_chat='s', yes=False)
    turns.ended('ann', 'r', side_chat='s')
    assert [(turn['run'], turn['side_chat']) for turn in kept(tmp_path)] == [('r', None)]


@pytest.mark.parametrize('breaks', [False, True], ids=['answered', 'failed'])
def test_a_side_turn_that_ended_leaves_nothing_behind(
    marcel: AppDriver, settings: Settings, tmp_path: Path, breaks: bool
) -> None:
    side = marcel.start_side_chat('ann')
    if breaks:
        marcel.model.break_next_reply()
    marcel.post_side_turn(side, 'Hello', token='ann-app-token')
    assert kept(tmp_path) == []

    with start_marcel(settings) as restarted:
        assert 'activity' not in [who for who, _ in side_chat(restarted, side)]


def test_a_side_turn_saved_just_before_the_stop_gets_no_line(
    marcel: AppDriver, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cut_off.CutOffTurns, 'ended', lambda *_, **__: None)
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Hello')
    assert len(kept(tmp_path)) == 1

    with start_marcel(settings) as restarted:
        assert [who for who, _ in side_chat(restarted, side)] == ['user', 'assistant']
        assert kept(tmp_path) == []


def ask_on_the_side(marcel: AppDriver, side: str) -> str:
    """Have Marcel ask in a side chat whether it may send a mail. Returns the question's id."""
    side_model = TestModel(call_tools=['send_mail'])
    with marcel.agent.override(model=side_model):
        response = marcel.post_side_turn(side, 'Mail the plumber', token='ann-app-token')
    [question] = events_in(response.text)[-1]['outcome']['interrupts']
    return question['id']


def test_while_a_question_is_open_in_a_side_chat_the_message_and_line_are_shown_and_stored_later(
    marcel: AppDriver, settings: Settings, tmp_path: Path
) -> None:
    side = marcel.start_side_chat('ann')
    ask_on_the_side(marcel, side)
    before = side_chat(marcel, side)
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True, 'told': True, 'side_chat': side}
    said = [{'id': 'm', 'text': 'Any news?'}]
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([{**turn, 'said': said}]))

    with start_marcel(settings) as restarted:
        restarted.look_at_the_cut_offs()
        shown = side_chat(restarted, side)
        assert shown[: len(before)] == before
        assert shown[len(before)] == ('user', 'Any news?')
        assert LINE.fullmatch(shown[-1][1])
        assert len(shown) == len(before) + 2
        given = restarted.client.get(f'/side-chats/{side}', headers=ANN).json()
        assert datetime.fromisoformat(given['times']['m']) == datetime(2026, 12, 13, 9, tzinfo=UTC)
        assert loaded(restarted)['messages'] == []
        assert len(kept(tmp_path)) == 1

        restarted.say_on_the_side('ann', side, 'Never mind')
        restarted.look_at_the_cut_offs()
        assert kept(tmp_path) == []
        assert side_chat(restarted, side)[-2:] == shown[-2:]


def test_a_line_added_to_a_side_chat_just_before_a_stop_is_not_added_again(marcel: AppDriver, tmp_path: Path) -> None:
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Hello')
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True, 'told': True, 'side_chat': side}
    for _ in range(2):
        (tmp_path / 'ann' / RUNNING).write_text(json.dumps([turn]))
        marcel.look_at_the_cut_offs()
        assert [who for who, _ in side_chat(marcel, side)] == ['user', 'assistant', 'activity']


@pytest.mark.parametrize('run', ['q', 'r'], ids=['another turn id', 'the same turn id'])
def test_a_line_waits_while_its_side_chat_is_answering_and_holds_up_no_other(
    marcel: AppDriver, tmp_path: Path, run: str
) -> None:
    marcel.say('ann', 'Hello')
    side = marcel.start_side_chat('ann')
    cut_off_on_the_side(marcel, side, turn_body('Swimming'))
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True, 'told': True}
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([{**turn, 'side_chat': side}, {**turn, 'run': run}]))

    marcel.look_at_the_cut_offs()
    assert [waits['side_chat'] for waits in kept(tmp_path)] == [side]
    assert len(stored(marcel)) == 1


def test_no_side_turn_starts_while_its_line_is_added(
    marcel: AppDriver, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    side = marcel.start_side_chat('ann')
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True, 'told': True, 'side_chat': side}
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([turn]))
    turns, real, busy = marcel.server.state.cut_off.side_turns, cut_off.CutOffTurns._add_lines, []

    async def watched(*args: Any) -> bool:
        busy.append(turns.running(side))
        return await real(*args)

    monkeypatch.setattr(cut_off.CutOffTurns, '_add_lines', watched)
    marcel.look_at_the_cut_offs()
    assert (busy, turns.running(side)) == ([True], False)


def test_a_deleted_side_chat_does_not_come_back_for_its_line(marcel: AppDriver, tmp_path: Path) -> None:
    side = marcel.start_side_chat('ann')
    turn = {'run': 'r', 'at': '2026-12-13T09:00:00Z', 'cut_off': True, 'told': True, 'side_chat': side}
    (tmp_path / 'ann' / RUNNING).write_text(json.dumps([turn]))
    assert marcel.client.delete(f'/side-chats/{side}', headers=ANN).status_code == 204

    marcel.look_at_the_cut_offs()
    portal = marcel.client.portal
    assert portal is not None
    assert portal.call(marcel.conversations.of('ann').load, side) is None
    assert kept(tmp_path) == []


@pytest.mark.parametrize('damage', ['{"text": "my secret"', '[{"run": 1, "said": [{"text": "my secret"}]}]'])
def test_a_damaged_file_puts_no_words_of_the_member_in_the_log(
    marcel: AppDriver, tmp_path: Path, caplog: pytest.LogCaptureFixture, damage: str
) -> None:
    marcel.say('ann', 'Hello')
    (tmp_path / 'ann' / RUNNING).write_text(damage)
    assert marcel.server.state.cut_off.waiting('ann') == []
    logged(caplog, tmp_path, 'cannot be read, so no turn in it is told as cut off')
    assert 'my secret' not in caplog.text


def test_a_line_added_while_the_conversation_was_read_is_shown_once() -> None:
    turn = cut_off.Begun(run='r', at=datetime(2026, 12, 13, 9, tzinfo=UTC), cut_off=True)
    content: dict[str, object] = {'text': 'It was cut off.'}
    so_far = for_the_app([])
    waiting = [(turn, 'It was cut off.')]

    [shown] = with_waiting_cut_offs(so_far, waiting)['messages']
    assert (shown['id'], shown['activityType'], shown['content']) == ('r', 'job_note', content)
    assert with_waiting_cut_offs({**so_far, 'messages': [shown]}, waiting)['messages'] == [shown]


def test_lines_that_wait_are_all_shown_after_what_was_typed_and_one_that_is_there_holds_up_no_other() -> None:
    at = datetime(2026, 12, 13, 9, tzinfo=UTC)
    waiting = [
        (cut_off.Begun(run=run, at=at, cut_off=True, said=[cut_off.Said(id=f'said-{run}', text=run)]), f'Line {run}')
        for run in ('a', 'b', 'c')
    ]
    added = with_waiting_cut_offs(for_the_app([]), waiting[:1])

    shown = with_waiting_cut_offs(added, waiting)
    assert [message['id'] for message in shown['messages']] == ['said-a', 'a', 'said-b', 'b', 'said-c', 'c']
    assert shown['times'] == dict.fromkeys(('said-a', 'said-b', 'said-c'), at.isoformat())
