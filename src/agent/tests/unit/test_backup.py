import os
import shutil
import sqlite3
import threading
from collections.abc import Generator
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Self

import pytest

from marcel_agent.backup import BackupError, back_up, main

TODAY = date(2026, 12, 12)


class Calendar(date):
    """A calendar that always says it is TODAY, so no test depends on when it runs."""

    @classmethod
    def today(cls) -> Self:
        return cls(TODAY.year, TODAY.month, TODAY.day)


def damage(database: Path) -> None:
    """Change one letter of one stored note, behind SQLite's back. The file still opens and reads."""
    content = database.read_bytes()
    assert content.count(b'note 00001') == 2  # once in the table, once in its index
    database.write_bytes(content.replace(b'note 00001', b'note 0000X', 1))


def make_database(path: Path, rows: int = 3) -> None:
    with closing(sqlite3.connect(path)) as database:
        database.execute('create table notes (id integer primary key, text text)')
        database.execute('create index notes_by_text on notes (text)')
        database.executemany('insert into notes (text) values (?)', [(f'note {n:05d}',) for n in range(rows)])
        database.commit()


def notes_in(path: Path) -> int:
    with closing(sqlite3.connect(path)) as database:
        return database.execute('select count(*) from notes').fetchone()[0]


def is_whole(path: Path) -> bool:
    with closing(sqlite3.connect(path)) as database:
        return database.execute('pragma integrity_check').fetchone()[0] == 'ok'


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    folder = tmp_path / 'data'
    folder.mkdir()
    (folder / 'family.json').write_text('[{"id": "ann"}]')
    make_database(folder / 'conversations.sqlite', rows=3)
    make_database(folder / 'memory.sqlite', rows=5)
    return folder


def test_a_backup_holds_every_database_and_the_family_file(data_dir: Path, tmp_path: Path) -> None:
    copies = back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    target = tmp_path / 'backups' / '2026-12-12'
    assert sorted(copies) == [target / 'conversations.sqlite', target / 'family.json', target / 'memory.sqlite']
    assert (target / 'family.json').read_text() == '[{"id": "ann"}]'
    assert notes_in(target / 'conversations.sqlite') == 3
    assert notes_in(target / 'memory.sqlite') == 5


def test_the_key_marcel_signs_its_notes_with_is_in_the_backup_closed_to_others(data_dir: Path, tmp_path: Path) -> None:
    # Without it, a Marcel put back from a backup would sign with a new key that no connection service knows.
    key = data_dir / 'caller-key.pem'
    key.write_text('the key')
    key.chmod(0o600)

    copies = back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    copy = tmp_path / 'backups' / '2026-12-12' / 'caller-key.pem'
    assert copy in copies
    assert copy.read_text() == 'the key'
    assert copy.stat().st_mode & 0o777 == 0o600


def test_apples_push_key_is_in_the_backup_closed_to_others(data_dir: Path, tmp_path: Path) -> None:
    # Apple lets the owner download it once only (PUSH-1).
    key = data_dir / 'apple-push-key.p8'
    key.write_text('the push key')
    key.chmod(0o600)

    copies = back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    copy = tmp_path / 'backups' / '2026-12-12' / 'apple-push-key.p8'
    assert copy in copies
    assert copy.read_text() == 'the push key'
    assert copy.stat().st_mode & 0o777 == 0o600


def test_each_members_files_are_in_the_backup(data_dir: Path, tmp_path: Path) -> None:
    (data_dir / 'members' / 'ann' / 'work').mkdir(parents=True)
    (data_dir / 'members' / 'ann' / 'work' / 'plan.txt').write_text('buy bread')
    (data_dir / 'members' / 'ben' / 'outputs' / 'list').mkdir(parents=True)
    (data_dir / 'members' / 'ben' / 'outputs' / 'list' / 'shopping.txt').write_text('milk')

    copies = back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    target = tmp_path / 'backups' / '2026-12-12'
    assert sorted(copies) == [
        target / 'conversations.sqlite',
        target / 'family.json',
        target / 'members' / 'ann' / 'work' / 'plan.txt',
        target / 'members' / 'ben' / 'outputs' / 'list' / 'shopping.txt',
        target / 'memory.sqlite',
    ]
    assert (target / 'members' / 'ann' / 'work' / 'plan.txt').read_text() == 'buy bread'
    assert (target / 'members' / 'ben' / 'outputs' / 'list' / 'shopping.txt').read_text() == 'milk'


def test_a_link_in_a_members_folder_is_kept_as_a_link_not_followed(data_dir: Path, tmp_path: Path) -> None:
    """A link to somewhere outside the data folder must not pull that place into the backup."""
    elsewhere = tmp_path / 'elsewhere.txt'
    elsewhere.write_text("not Marcel's to copy")
    (data_dir / 'members' / 'ann' / 'work').mkdir(parents=True)
    (data_dir / 'members' / 'ann' / 'work' / 'shortcut').symlink_to(elsewhere)

    back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    copied = tmp_path / 'backups' / '2026-12-12' / 'members' / 'ann' / 'work' / 'shortcut'
    assert copied.is_symlink()
    assert copied.readlink() == elsewhere


def test_a_database_marcel_is_writing_to_is_copied_whole(data_dir: Path, tmp_path: Path) -> None:
    # In this mode new rows sit in a side file until the database is closed. Copying only
    # the main file, as a plain file copy would, loses them.
    with closing(sqlite3.connect(data_dir / 'conversations.sqlite')) as in_use:
        in_use.execute('pragma journal_mode=wal')
        in_use.execute("insert into notes (text) values ('said a moment ago')")
        in_use.commit()

        back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    target = tmp_path / 'backups' / '2026-12-12'
    assert notes_in(target / 'conversations.sqlite') == 4
    assert sorted(path.name for path in target.iterdir()) == ['conversations.sqlite', 'family.json', 'memory.sqlite']


def test_a_members_conversation_database_is_copied_whole_while_marcel_writes_to_it(
    data_dir: Path, tmp_path: Path
) -> None:
    # DATA-2: each member's conversation is a database in their folder. A plain file copy, as the
    # rest of the folder gets, would miss what sits in SQLite's side file.
    folder = data_dir / 'members' / 'ann'
    folder.mkdir(parents=True)
    make_database(folder / 'conversation.sqlite', rows=2)
    with closing(sqlite3.connect(folder / 'conversation.sqlite')) as in_use:
        in_use.execute('pragma journal_mode=wal')
        in_use.execute("insert into notes (text) values ('said a moment ago')")
        in_use.commit()

        copies = back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    copy = tmp_path / 'backups' / '2026-12-12' / 'members' / 'ann'
    # Once, and through SQLite only: neither the database nor its side files as plain files.
    assert [path for path in copies if 'members' in path.parts] == [copy / 'conversation.sqlite']
    assert notes_in(copy / 'conversation.sqlite') == 3
    assert is_whole(copy / 'conversation.sqlite')
    assert sorted(path.name for path in copy.iterdir()) == ['conversation.sqlite']
    assert (copy / 'conversation.sqlite').stat().st_mode & 0o777 == 0o600


def test_every_database_in_a_members_folder_is_copied_through_sqlite_however_deep(
    data_dir: Path, tmp_path: Path
) -> None:
    # One Marcel made in the member's work folder, in use: its newest rows sit in SQLite's side file.
    ledger = data_dir / 'members' / 'ann' / 'work' / 'budget' / 'ledger.sqlite'
    ledger.parent.mkdir(parents=True)
    make_database(ledger, rows=2)
    with closing(sqlite3.connect(ledger)) as in_use:
        in_use.execute('pragma journal_mode=wal')
        in_use.execute("insert into notes (text) values ('paid the baker')")
        in_use.commit()

        copies = back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    copy = tmp_path / 'backups' / '2026-12-12' / 'members' / 'ann' / 'work' / 'budget'
    assert [path for path in copies if 'members' in path.parts] == [copy / 'ledger.sqlite']
    assert notes_in(copy / 'ledger.sqlite') == 3
    assert is_whole(copy / 'ledger.sqlite')
    assert sorted(path.name for path in copy.iterdir()) == ['ledger.sqlite']
    assert (copy / 'ledger.sqlite').stat().st_mode & 0o777 == 0o600


def test_a_members_conversation_written_to_all_through_the_backup_comes_out_whole(
    data_dir: Path, tmp_path: Path
) -> None:
    # Marcel answers while the nightly copy runs. A file-by-file copy can catch the database and
    # its side file at different moments; SQLite's own backup cannot.
    conversation = data_dir / 'members' / 'ann' / 'conversation.sqlite'
    conversation.parent.mkdir(parents=True)
    make_database(conversation, rows=2000)
    with closing(sqlite3.connect(conversation)) as database:
        database.execute('pragma journal_mode=wal')
    started, done = threading.Event(), threading.Event()
    written: list[int] = []

    def answer_all_the_while() -> None:
        with closing(sqlite3.connect(conversation, timeout=30)) as in_use:
            while not done.is_set() or not written:
                in_use.execute("insert into notes (text) values ('one more line')")
                in_use.commit()
                written.append(1)
                started.set()

    writer = threading.Thread(target=answer_all_the_while)
    writer.start()
    try:
        started.wait(timeout=10)
        back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)
    finally:
        done.set()
        writer.join()

    copy = tmp_path / 'backups' / '2026-12-12' / 'members' / 'ann' / 'conversation.sqlite'
    assert is_whole(copy)
    assert 2001 <= notes_in(copy) <= 2000 + len(written)


def test_a_file_in_a_members_folder_named_as_a_database_that_is_none_fails_the_backup_and_names_it(
    data_dir: Path, tmp_path: Path
) -> None:
    (data_dir / 'members' / 'ann' / 'work').mkdir(parents=True)
    (data_dir / 'members' / 'ann' / 'work' / 'plan.sqlite').write_text('not a database at all, just words')

    with pytest.raises(BackupError, match=r'^members/ann/work/plan\.sqlite is not a database SQLite can read$'):
        back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    assert not (tmp_path / 'backups' / '2026-12-12').exists()


def test_a_members_own_file_named_like_the_conversation_is_copied_as_any_file(data_dir: Path, tmp_path: Path) -> None:
    # Only a file ending in .sqlite is left to SQLite's backup.
    (data_dir / 'members' / 'ann' / 'work').mkdir(parents=True)
    (data_dir / 'members' / 'ann' / 'work' / 'conversation.sqlite.txt').write_text('my own notes')

    copies = back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    copy = tmp_path / 'backups' / '2026-12-12' / 'members' / 'ann' / 'work' / 'conversation.sqlite.txt'
    assert copy in copies
    assert copy.read_text() == 'my own notes'


def test_a_damaged_members_conversation_database_fails_the_backup_and_names_it(data_dir: Path, tmp_path: Path) -> None:
    folder = data_dir / 'members' / 'ann'
    folder.mkdir(parents=True)
    make_database(folder / 'conversation.sqlite', rows=3)
    damage(folder / 'conversation.sqlite')

    with pytest.raises(BackupError, match=r'members/ann/conversation\.sqlite'):
        back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    assert not (tmp_path / 'backups' / '2026-12-12').exists()


def test_a_damaged_database_fails_the_backup(data_dir: Path, tmp_path: Path) -> None:
    damage(data_dir / 'memory.sqlite')

    with pytest.raises(BackupError, match=r'memory\.sqlite'):
        back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)


def test_a_failed_backup_leaves_no_day_behind_and_removes_no_earlier_day(data_dir: Path, tmp_path: Path) -> None:
    backups = tmp_path / 'backups'
    for earlier in ('2026-12-10', '2026-12-11'):
        (backups / earlier).mkdir(parents=True)
    damage(data_dir / 'memory.sqlite')

    with pytest.raises(BackupError):
        back_up(data_dir, backups, day=TODAY, keep=1)

    assert sorted(path.name for path in backups.iterdir() if path.name[0] != '.') == ['2026-12-10', '2026-12-11']


def test_a_failed_backup_does_not_replace_a_good_copy_made_earlier_that_day(data_dir: Path, tmp_path: Path) -> None:
    backups = tmp_path / 'backups'
    back_up(data_dir, backups, day=TODAY, keep=14)
    damage(data_dir / 'memory.sqlite')
    (data_dir / 'family.json').write_text('[{"id": "changed after the good copy"}]')

    with pytest.raises(BackupError):
        back_up(data_dir, backups, day=TODAY, keep=14)

    target = backups / '2026-12-12'
    assert is_whole(target / 'memory.sqlite')
    assert (target / 'family.json').read_text() == '[{"id": "ann"}]'


def test_the_next_backup_after_a_failed_one_works_and_tidies_up(data_dir: Path, tmp_path: Path) -> None:
    backups = tmp_path / 'backups'
    good = (data_dir / 'memory.sqlite').read_bytes()
    damage(data_dir / 'memory.sqlite')
    with pytest.raises(BackupError):
        back_up(data_dir, backups, day=TODAY, keep=14)
    (data_dir / 'memory.sqlite').write_bytes(good)

    back_up(data_dir, backups, day=TODAY, keep=14)

    assert [path.name for path in backups.iterdir()] == ['2026-12-12']
    assert notes_in(backups / '2026-12-12' / 'memory.sqlite') == 5


def test_an_empty_data_folder_fails_the_backup(tmp_path: Path) -> None:
    empty = tmp_path / 'data'
    empty.mkdir()
    (empty / 'notes.txt').write_text('not something Marcel keeps')

    with pytest.raises(BackupError, match='nothing to back up'):
        back_up(empty, tmp_path / 'backups', day=TODAY, keep=14)


@pytest.fixture
def ordinary_permissions() -> Generator[None]:
    """New folders are readable by everyone unless the code says otherwise, as on most servers."""
    before = os.umask(0o022)
    yield
    os.umask(before)


@pytest.mark.usefixtures('ordinary_permissions')
def test_the_copies_are_readable_by_the_owner_only(data_dir: Path, tmp_path: Path) -> None:
    back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    assert (tmp_path / 'backups' / '2026-12-12').stat().st_mode & 0o777 == 0o700


@pytest.mark.usefixtures('ordinary_permissions')
def test_a_day_folder_that_was_open_to_everyone_is_closed(data_dir: Path, tmp_path: Path) -> None:
    target = tmp_path / 'backups' / '2026-12-12'
    target.mkdir(parents=True, mode=0o755)

    back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    assert target.stat().st_mode & 0o777 == 0o700


@pytest.mark.usefixtures('ordinary_permissions')
def test_the_copies_of_members_folders_are_readable_by_the_owner_only(data_dir: Path, tmp_path: Path) -> None:
    for part in ('members', 'members/ann', 'members/ann/work'):
        (data_dir / part).mkdir(mode=0o700)
    (data_dir / 'members' / 'ann' / 'work' / 'plan.txt').write_text('buy bread')

    back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    target = tmp_path / 'backups' / '2026-12-12'
    modes = {part: (target / part).stat().st_mode & 0o777 for part in ('members', 'members/ann', 'members/ann/work')}
    assert modes == {'members': 0o700, 'members/ann': 0o700, 'members/ann/work': 0o700}


def test_a_member_file_that_cannot_be_read_fails_the_backup_and_leaves_no_day(data_dir: Path, tmp_path: Path) -> None:
    backups = tmp_path / 'backups'
    (data_dir / 'members' / 'ann' / 'work').mkdir(parents=True)
    unreadable = data_dir / 'members' / 'ann' / 'work' / 'plan.txt'
    unreadable.write_text('buy bread')
    unreadable.chmod(0o000)

    try:
        with pytest.raises(shutil.Error):
            back_up(data_dir, backups, day=TODAY, keep=14)
    finally:
        unreadable.chmod(0o600)

    assert [path.name for path in backups.iterdir() if path.name[0] != '.'] == []


def test_a_second_backup_on_the_same_day_replaces_the_first(data_dir: Path, tmp_path: Path) -> None:
    back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)
    with closing(sqlite3.connect(data_dir / 'memory.sqlite')) as database:
        database.execute("insert into notes (text) values ('learned this afternoon')")
        database.commit()
    (data_dir / 'family.json').write_text('[{"id": "ann"}, {"id": "ben"}]')

    back_up(data_dir, tmp_path / 'backups', day=TODAY, keep=14)

    target = tmp_path / 'backups' / '2026-12-12'
    assert notes_in(target / 'memory.sqlite') == 6
    assert (target / 'family.json').read_text() == '[{"id": "ann"}, {"id": "ben"}]'


def test_only_the_newest_days_are_kept_and_nothing_else_is_touched(data_dir: Path, tmp_path: Path) -> None:
    backups = tmp_path / 'backups'
    for earlier in ('2026-12-09', '2026-12-10', '2026-12-11', 'restore-drill', '2026-12-01-by-hand'):
        (backups / earlier).mkdir(parents=True)
        (backups / earlier / 'family.json').write_text('[]')
    (backups / '2026-12-08').write_text('a file, not a day of backups')

    back_up(data_dir, backups, day=TODAY, keep=2)

    assert sorted(path.name for path in backups.iterdir()) == [
        '2026-12-01-by-hand',
        '2026-12-08',
        '2026-12-11',
        '2026-12-12',
        'restore-drill',
    ]


def test_the_command_backs_up_the_configured_folders(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    backups = tmp_path / 'elsewhere'
    for earlier in ('2020-01-01', '2020-01-02'):
        (backups / earlier).mkdir(parents=True)
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('MARCEL_BACKUP_DIR', str(backups))
    monkeypatch.setenv('MARCEL_BACKUPS_TO_KEEP', '2')
    monkeypatch.setattr('marcel_agent.backup.date', Calendar)

    main()

    target = backups / '2026-12-12'
    assert capsys.readouterr().out == f'Backed up to {target}, files: 3\n'
    assert notes_in(target / 'conversations.sqlite') == 3
    assert sorted(path.name for path in backups.iterdir()) == ['2020-01-02', '2026-12-12']


def test_the_command_also_works_before_marcel_has_said_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A fresh install has a family file and no databases yet.
    fresh = tmp_path / 'data'
    fresh.mkdir()
    (fresh / 'family.json').write_text('[]')
    monkeypatch.setenv('MARCEL_DATA_DIR', str(fresh))
    monkeypatch.setenv('MARCEL_BACKUP_DIR', str(tmp_path / 'backups'))
    monkeypatch.setattr('marcel_agent.backup.date', Calendar)

    main()

    target = tmp_path / 'backups' / '2026-12-12'
    assert capsys.readouterr().out == f'Backed up to {target}, files: 1\n'
    assert (target / 'family.json').read_text() == '[]'


def test_the_command_fails_when_the_backup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / 'data'
    empty.mkdir()
    monkeypatch.setenv('MARCEL_DATA_DIR', str(empty))
    monkeypatch.setenv('MARCEL_BACKUP_DIR', str(tmp_path / 'backups'))

    with pytest.raises(BackupError, match='nothing to back up'):
        main()

    assert capsys.readouterr().out == ''
