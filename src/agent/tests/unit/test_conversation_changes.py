"""MAR-161: the app can ask for a member's conversation in pages, and for what changed after a number.

`GET /conversation` gives the newest page with `latest`: the newest change's number and the entry it put in the
conversation. `GET /conversation?after=<number>&after_entry=<entry>` gives what came after that number, each change
with its messages, or `fits: false` when the phone's copy does not match the server's log (a restore from an older
backup, or a conversation that was given another history since).
"""

import asyncio
import sqlite3
import threading
import time
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart

from marcel_agent import view_changes
from marcel_agent.backup import back_up
from marcel_agent.conversations import CONVERSATION
from marcel_agent.view_changes import Change
from tests.support.app_driver import AppDriver

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}


def _get(marcel: AppDriver, query: str, headers: dict[str, str] = ANN) -> dict:
    return marcel.client.get(f'/conversation?{query}', headers=headers).json()


def _latest(page: dict) -> tuple[int, str | None]:
    return page['latest']['number'], page['latest']['entry']


def _exchange(said: str, answered: str) -> list:
    return [ModelRequest(parts=[UserPromptPart(content=said)]), ModelResponse(parts=[TextPart(content=answered)])]


def _keep(marcel: AppDriver, member: str, messages: list, scope: str | None = None) -> list:
    store = marcel.conversations.of(member)
    return asyncio.run(store.save(Conversation(conversation_id=member, messages=messages), scope=scope or member))


def _first_message_id(marcel: AppDriver) -> str:
    return _get(marcel, 'limit=200')['messages'][0]['id']


def _texts(changes: list[dict]) -> list[str]:
    return [str(change['messages']) for change in changes]


def test_the_newest_page_says_the_number_and_entry_of_the_latest_change(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    page = _get(marcel, 'limit=50')

    number, entry = _latest(page)
    assert number > 0
    assert entry is not None


def test_several_hundred_messages_page_back_to_the_very_first_message(marcel: AppDriver) -> None:
    _keep(marcel, 'ann', [m for turn in range(300) for m in _exchange(f'Question {turn}', f'Answer {turn}')])

    ids: list[str] = []
    page = _get(marcel, 'limit=50')
    ids[:0] = [message['id'] for message in page['messages']]
    while page['older'] is not None:
        page = _get(marcel, f'limit=50&before={page["older"]}')
        ids[:0] = [message['id'] for message in page['messages']]

    assert len(ids) == 600
    assert len(set(ids)) == 600
    assert page['messages'][0]['content'] == 'Question 0'


def test_after_a_number_only_what_was_added_since_comes_back(marcel: AppDriver) -> None:
    marcel.say('ann', 'Before the phone looked')
    number, entry = _latest(_get(marcel, 'limit=50'))

    marcel.say('ann', 'Said since')
    since = _get(marcel, f'after={number}&after_entry={entry}')

    assert since['fits'] is True
    assert since['latest']['number'] > number
    assert [change['op'] for change in since['changes']] == ['add', 'add']
    assert 'Said since' in _texts(since['changes'])[0]
    assert 'Before the phone looked' not in str(since['changes'])


def test_a_replaced_answer_is_removed_and_its_replacement_added(marcel: AppDriver) -> None:
    saved = _keep(marcel, 'ann', _exchange('Tell me a joke', 'The first one'))
    number, entry = _latest(_get(marcel, 'limit=50'))
    store = marcel.conversations.of('ann')
    record = asyncio.run(store.read_record('ann'))
    assert record is not None
    branched = asyncio.run(store.branch('ann', from_entry=saved[0].id, expected_revision=record.revision, scope='ann'))
    branched.messages.append(ModelResponse(parts=[TextPart(content='The second one')]))
    asyncio.run(store.save(branched, scope='ann'))

    since = _get(marcel, f'after={number}&after_entry={entry}')

    assert since['fits'] is True
    removed, added = since['changes']
    # The first answer left the history: its entry, and the one message it showed, are named.
    assert (removed['op'], removed['entry'], removed['messages']) == ('remove', saved[1].id, [f'{saved[1].id}.0'])
    # The second answer came in, with its text.
    assert added['op'] == 'add'
    assert [message['content'] for message in added['messages']] == ['The second one']


def test_a_restore_from_an_older_backup_does_not_fit_a_copy_made_after_it(marcel: AppDriver, tmp_path: Path) -> None:
    marcel.say('ann', 'Said before the backup')
    database = marcel.conversations.members_dir / 'ann' / CONVERSATION
    backup = tmp_path / 'backup.sqlite'
    _copy(database, backup)
    backup_number, backup_entry = _latest(_get(marcel, 'limit=50'))
    marcel.say('ann', 'Said after the backup')
    phone_number, phone_entry = _latest(_get(marcel, 'limit=50'))

    _copy(backup, database)
    since = _get(marcel, f'after={phone_number}&after_entry={phone_entry}')

    assert since['fits'] is False
    assert since['changes'] == []
    assert _get(marcel, f'after={backup_number}&after_entry={backup_entry}')['fits'] is True


def test_a_restore_that_was_said_past_does_not_fit_either(marcel: AppDriver, tmp_path: Path) -> None:
    marcel.say('ann', 'Said before the backup')
    database = marcel.conversations.members_dir / 'ann' / CONVERSATION
    backup = tmp_path / 'backup.sqlite'
    _copy(database, backup)
    marcel.say('ann', 'Said after the backup')
    phone_number, phone_entry = _latest(_get(marcel, 'limit=50'))

    _copy(backup, database)
    for turn in range(5):
        marcel.say('ann', f'Said after the restore {turn}')
    since = _get(marcel, f'after={phone_number}&after_entry={phone_entry}')

    assert since['latest']['number'] > phone_number
    assert since['fits'] is False
    assert since['changes'] == []


def test_a_copy_asking_for_a_number_the_server_never_gave_does_not_fit(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    number, _ = _latest(_get(marcel, 'limit=50'))

    since = _get(marcel, f'after={number + 1000}&after_entry=made-up')

    assert since['fits'] is False


def test_from_number_zero_every_change_comes_back(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    since = _get(marcel, 'after=0')

    assert since['fits'] is True
    assert len(since['changes']) >= 2
    assert all(change['op'] == 'add' for change in since['changes'])


def test_one_member_never_gets_anothers_changes(marcel: AppDriver) -> None:
    marcel.say('ann', 'Ann only')
    number, entry = _latest(_get(marcel, 'limit=50'))
    marcel.say('ben', 'Ben only')

    since = _get(marcel, f'after={number}&after_entry={entry}', headers=ANN)
    ben_page = _get(marcel, 'limit=50', headers=BEN)

    assert 'Ben only' not in str(since)
    assert 'Ann only' not in str(ben_page)
    assert _get(marcel, f'after={number}&after_entry={entry}', headers=BEN)['fits'] is False


def _copy(source: Path, target: Path) -> None:
    """Copies a database whole, as SQLite's own backup does, so a write-ahead log is not left behind."""
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)


def _add_exchange(marcel: AppDriver, member: str, said: str, answered: str) -> None:
    """Adds an exchange to the end of a member's conversation, as a turn does when it is saved."""
    store = marcel.conversations.of(member)
    conversation = asyncio.run(store.load(member, scope=member))
    assert conversation is not None
    conversation.messages.extend(_exchange(said, answered))
    asyncio.run(store.save(conversation, scope=member))


def test_a_message_saved_while_the_newest_page_is_read_is_not_lost(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The number is read first and the page after it, so what was saved in between is on the page or after the number.
    marcel.say('ann', 'Before')
    real_latest = marcel.conversations.changes.latest

    def saved_between_the_two(member_id: str) -> Change | None:
        _add_exchange(marcel, member_id, 'Saved meanwhile', 'Answer meanwhile')
        return real_latest(member_id)

    monkeypatch.setattr(marcel.conversations.changes, 'latest', saved_between_the_two)
    page = _get(marcel, 'limit=50')
    monkeypatch.undo()

    number, entry = _latest(page)
    since = _get(marcel, f'after={number}&after_entry={entry}')
    assert 'Saved meanwhile' in str(page['messages']) or 'Saved meanwhile' in str(since['changes'])


def test_the_nightly_backup_takes_the_change_log_along_and_a_restore_does_not_fit_a_newer_copy(
    marcel: AppDriver, tmp_path: Path
) -> None:
    # ADR-026, point 7: the backup holds the change log with the conversation, so a restore brings back the old numbers.
    marcel.say('ann', 'Said before the backup')
    # The data folder keeps the members' folders under members/, as the server does; the fixture's are elsewhere.
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'members').symlink_to(marcel.conversations.members_dir, target_is_directory=True)
    back_up(data, tmp_path / 'backups', day=date(2026, 12, 19), keep=14)
    backup_number, backup_entry = _latest(_get(marcel, 'limit=50'))
    marcel.say('ann', 'Said after the backup')
    phone_number, phone_entry = _latest(_get(marcel, 'limit=50'))
    marcel.say('ann', 'And more, so the server is past the phone')
    assert _latest(_get(marcel, 'limit=50'))[0] > phone_number

    # The owner puts the backup's conversation back.
    restored = tmp_path / 'backups' / '2026-12-19' / 'members' / 'ann' / CONVERSATION
    _copy(restored, marcel.conversations.members_dir / 'ann' / CONVERSATION)

    assert _get(marcel, f'after={phone_number}&after_entry={phone_entry}')['fits'] is False
    assert _get(marcel, f'after={backup_number}&after_entry={backup_entry}')['fits'] is True


def test_a_read_with_nothing_new_does_not_wait_for_another_writer(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    # MAR-175: a read writes only when something is new to write down, so it takes no write lock when nothing is.
    marcel.say('ann', 'Before the lock')
    _get(marcel, 'limit=50')
    monkeypatch.setattr(view_changes, '_BUSY_SECONDS', 0.1)
    database = marcel.conversations.members_dir / 'ann' / CONVERSATION
    holder = sqlite3.connect(database, isolation_level=None)
    holder.execute('BEGIN IMMEDIATE')
    try:
        page = _get(marcel, 'limit=50')
    finally:
        holder.execute('ROLLBACK')
        holder.close()

    assert len(page['messages']) == 2


def test_a_read_with_something_new_waits_for_another_writer_and_gives_the_right_number(marcel: AppDriver) -> None:
    # A save by the library holds the database for a moment; a read that must write waits for it and is not refused.
    marcel.say('ann', 'Before the lock')
    _add_exchange(marcel, 'ann', 'Not yet in the log', 'Answer not yet in the log')
    database = marcel.conversations.members_dir / 'ann' / CONVERSATION
    holder = sqlite3.connect(database, isolation_level=None, timeout=5)
    holder.execute('BEGIN IMMEDIATE')
    result: list[dict] = []
    reader = threading.Thread(target=lambda: result.append(_get(marcel, 'limit=50')))
    reader.start()
    time.sleep(0.5)
    holder.execute('COMMIT')
    holder.close()
    reader.join(timeout=20)

    assert len(result) == 1
    assert _latest(result[0])[0] > 0
    assert len(result[0]['messages']) == 4


def test_while_one_members_read_waits_for_its_database_another_members_read_answers(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each member's read has its own lock: a read waiting on Ann's database does not hold up Ben's.
    marcel.say('ann', 'Ann before the lock')
    marcel.say('ben', 'Ben before the lock')
    _add_exchange(marcel, 'ann', 'Ann not yet in the log', 'Answer')
    _add_exchange(marcel, 'ben', 'Ben not yet in the log', 'Answer')
    monkeypatch.setattr(view_changes, '_BUSY_SECONDS', 5)
    holder = sqlite3.connect(marcel.conversations.members_dir / 'ann' / CONVERSATION, isolation_level=None)
    holder.execute('BEGIN IMMEDIATE')
    ann_read: list[dict] = []
    reader = threading.Thread(target=lambda: ann_read.append(_get(marcel, 'limit=50', headers=ANN)))
    reader.start()
    try:
        time.sleep(0.5)
        ben_page = _get(marcel, 'limit=50', headers=BEN)
        ann_still_waiting = reader.is_alive()
    finally:
        holder.execute('ROLLBACK')
        holder.close()
        reader.join(timeout=20)

    assert ann_still_waiting
    assert 'Ben not yet in the log' in str(ben_page['messages'])
    assert 'Ann not yet in the log' not in str(ben_page['messages'])
    assert len(ann_read) == 1


def test_reads_and_saves_at_the_same_time_leave_the_log_whole(marcel: AppDriver) -> None:
    marcel.say('ann', 'Before the threads')
    store = marcel.conversations.of('ann')
    errors: list[BaseException] = []

    def save(turn: int) -> None:
        try:
            _add_exchange(marcel, 'ann', f'Said at once {turn}', f'Answer at once {turn}')
        except BaseException as error:
            errors.append(error)

    def read() -> None:
        try:
            for _ in range(5):
                _get(marcel, 'limit=50')
        except BaseException as error:
            errors.append(error)

    # The app's turns for one member come one after the other, so one writer; the readers run beside it.
    threads = [threading.Thread(target=lambda: [save(turn) for turn in range(10)])]
    threads += [threading.Thread(target=read) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert errors == []

    # Everything the store holds is in the log exactly once: a read from the start gives each message once.
    everything = _get(marcel, 'after=0')
    added = [change['entry'] for change in everything['changes'] if change['op'] == 'add']
    assert len(added) == len(set(added))
    assert everything['latest']['number'] == len(everything['changes'])
    kept = asyncio.run(store.load_entries('ann', scope='ann'))
    assert kept is not None
    assert len(added) == len(kept)


def test_a_member_who_never_spoke_has_no_changes_and_a_copy_from_zero_fits(marcel: AppDriver) -> None:
    # Nothing is kept for Ben yet: from number 0 his copy fits and is given nothing; from any other number it does not.
    assert _get(marcel, 'after=0', headers=BEN) == {
        'fits': True,
        'latest': {'number': 0, 'entry': None},
        'changes': [],
    }
    assert _get(marcel, 'after=3&after_entry=made-up', headers=BEN)['fits'] is False


def test_each_change_says_its_number_operation_entry_messages_and_times(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    changes = _get(marcel, 'after=0')['changes']

    assert [change['number'] for change in changes] == [1, 2]
    assert [change['op'] for change in changes] == ['add', 'add']
    assert set(changes[0]) == {'number', 'op', 'entry', 'messages', 'times'}
    assert [message['content'] for message in changes[0]['messages']] == ['Hello']
    assert list(changes[0]['times']) == [changes[0]['messages'][0]['id']]


def test_a_change_whose_entry_the_store_no_longer_holds_names_no_messages(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = _keep(marcel, 'ann', _exchange('Tell me a joke', 'The first one'))
    number, entry = _latest(_get(marcel, 'limit=50'))
    store = marcel.conversations.of('ann')
    record = asyncio.run(store.read_record('ann'))
    assert record is not None
    branched = asyncio.run(store.branch('ann', from_entry=saved[0].id, expected_revision=record.revision, scope='ann'))
    branched.messages.append(ModelResponse(parts=[TextPart(content='The second one')]))
    asyncio.run(store.save(branched, scope='ann'))

    async def gone(entry_id: str) -> None:
        raise KeyError(entry_id)

    monkeypatch.setattr(store, 'read_entry', gone)
    since = _get(marcel, f'after={number}&after_entry={entry}')

    assert since['fits'] is True
    removed = since['changes'][0]
    assert (removed['op'], removed['entry'], removed['messages']) == ('remove', saved[1].id, [])


def test_an_entry_still_in_the_conversation_is_given_without_reading_it_again(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    _keep(marcel, 'ann', _exchange('Hello there', 'Hi'))
    store = marcel.conversations.of('ann')

    async def not_again(entry_id: str) -> None:
        raise KeyError(entry_id)

    monkeypatch.setattr(store, 'read_entry', not_again)
    changes = _get(marcel, 'after=0')['changes']

    assert [change['messages'][0]['content'] for change in changes] == ['Hello there', 'Hi']


def test_a_read_gives_up_when_another_writer_keeps_the_database_longer_than_the_wait(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    marcel.say('ann', 'Before the lock')
    monkeypatch.setattr(view_changes, '_BUSY_SECONDS', 0.1)
    database = marcel.conversations.members_dir / 'ann' / CONVERSATION
    holder = sqlite3.connect(database, isolation_level=None, check_same_thread=False)
    holder.execute('BEGIN IMMEDIATE')
    # Closing the holder rolls its transaction back, which lets the read go on after one second.
    release = threading.Timer(1.0, holder.close)
    release.start()
    try:
        with pytest.raises(sqlite3.OperationalError, match='locked'):
            _get(marcel, 'limit=50')
    finally:
        release.join()


def test_a_member_who_never_spoke_does_not_fit_any_number_but_zero(marcel: AppDriver) -> None:
    # Asked first, before anything else creates the member's database: the copy does not fit, whatever number it says.
    assert _get(marcel, 'after=3&after_entry=made-up', headers=BEN)['fits'] is False


def test_a_write_that_fails_halfway_is_rolled_back_and_the_next_read_writes_all_of_it(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    # MAR-161: a failed write leaves the log as it was, with no number used up, and the next read writes it whole.
    _keep(marcel, 'ann', _exchange('Hello there', 'Hi'))
    real_write = view_changes._write
    calls: list[str] = []

    def fail_on_the_second(db: sqlite3.Connection, op: str, entry: str) -> None:
        calls.append(entry)
        if len(calls) == 2:
            raise RuntimeError('disk full')
        real_write(db, op, entry)

    monkeypatch.setattr(view_changes, '_write', fail_on_the_second)
    with pytest.raises(RuntimeError, match='disk full'):
        _get(marcel, 'limit=50')
    monkeypatch.undo()

    changes = _get(marcel, 'after=0')['changes']

    assert [change['number'] for change in changes] == [1, 2]


def _database_with(path: Path, tables: list[str]) -> Path:
    """A database file holding only the named library tables: how the library leaves it while it makes its schema."""
    with closing(sqlite3.connect(path)) as db:
        for table in tables:
            if table == 'conversation_entries':
                db.execute('CREATE TABLE conversation_entries (id TEXT PRIMARY KEY, parent_id TEXT)')
            else:
                db.execute('CREATE TABLE conversation_records (conversation_id TEXT, scope TEXT, head_id TEXT)')
        db.commit()
    return path


@pytest.mark.parametrize('made', [[], ['conversation_entries'], ['conversation_records']])
def test_a_database_whose_library_tables_are_still_being_made_reads_as_nothing_said(tmp_path: Path, made: list) -> None:
    # The library creates the file, then its tables one statement at a time. A read in between is not a server error.
    database = _database_with(tmp_path / 'conversation.sqlite', made)
    log = view_changes.ViewChanges(lambda _: database)

    assert log.latest('ann') is None
    assert log.since('ann', 0, None) == view_changes.Since(None, [])


def test_a_database_that_was_in_use_and_lost_a_library_table_is_still_an_error(tmp_path: Path) -> None:
    database = _database_with(tmp_path / 'conversation.sqlite', ['conversation_entries', 'conversation_records'])
    log = view_changes.ViewChanges(lambda _: database)
    assert log.latest('ann') is None  # in use: the log is made beside the library's tables
    with closing(sqlite3.connect(database)) as db:
        db.execute('DROP TABLE conversation_entries')
        db.commit()

    with pytest.raises(sqlite3.OperationalError, match='no such table: conversation_entries'):
        log.latest('ann')
