"""A backup of a service's data folder and its key: `python -m marcel_kit.backup` (KIT-14).

It first checks that the key opens every kept sign-in. A key that does not is no backup: the
command fails, copies nothing and touches no stamp. When the copy worked, it touches
`<stamps>/<name>.last-backup`, which marcel-agent watches (OPS-8).
"""

import os
import runpy
import sys
from datetime import date
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from marcel_kit.backup import BackupError, back_up, main
from marcel_kit.caller import Caller
from marcel_kit.kept import Keep

KEY = Fernet.generate_key().decode()
DAY = date(2026, 12, 24)


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """A service's data folder with a member's sign-in, the family's settings and a connector's data."""
    folder = tmp_path / 'data'
    keep = Keep(folder, KEY)
    keep.put('ben', 'vault', {'username': 'ben', 'password': 'secret'})
    keep.put(None, 'vault', {'server': 'https://vault.example'})
    keep.meet(Caller('ben', 'member'))
    keep.folder_of('ben', 'bank').path.mkdir(parents=True)
    keep.folder_of('ben', 'bank').write('transactions.json', [{'amount': 12}])
    return folder


def run(tmp_path: Path, data: Path, *argv: str, key: str = KEY) -> tuple[int, Path, Path]:
    copies, stamps = tmp_path / 'copies', tmp_path / 'stamps'
    stamps.mkdir(exist_ok=True)
    environ = {'MARCEL_KIT_DATA': str(data), 'MARCEL_KIT_SECRET_KEY': key}
    arguments = [str(copies), '--stamp-in', str(stamps), '--name', 'family-kit', *argv]
    return main(arguments, environ, today=DAY), copies, stamps


def test_a_backup_copies_the_data_folder_and_the_key_into_a_dated_copy(tmp_path: Path, data: Path) -> None:
    code, copies, _ = run(tmp_path, data)

    assert code == 0
    copy = copies / '2026-12-24'
    assert (copy / 'key').read_text() == KEY + '\n'
    kept = Keep(copy / 'data', (copy / 'key').read_text().strip())
    assert kept.entry('ben', 'vault')['values'] == {'username': 'ben', 'password': 'secret'}
    assert kept.entry(None, 'vault')['values'] == {'server': 'https://vault.example'}
    assert kept.folder_of('ben', 'bank').read('transactions.json') == [{'amount': 12}]


def test_the_copy_is_readable_by_its_own_user_alone(tmp_path: Path, data: Path) -> None:
    _, copies, _ = run(tmp_path, data)

    copy = copies / '2026-12-24'
    assert copies.stat().st_mode & 0o777 == 0o700
    assert copy.stat().st_mode & 0o777 == 0o700
    assert (copy / 'key').stat().st_mode & 0o777 == 0o600


def test_a_backup_that_worked_touches_its_stamp(tmp_path: Path, data: Path) -> None:
    code, _, stamps = run(tmp_path, data)

    assert code == 0
    assert (stamps / 'family-kit.last-backup').read_bytes() == b''


def test_the_stamp_takes_the_time_of_the_newest_copy(tmp_path: Path, data: Path) -> None:
    stamps = tmp_path / 'stamps'
    stamps.mkdir()
    stamp = stamps / 'family-kit.last-backup'
    stamp.touch()
    os.utime(stamp, (0, 0))

    run(tmp_path, data)

    assert stamp.stat().st_mtime > 0


def test_a_key_that_does_not_open_every_sign_in_fails_and_touches_no_stamp(
    tmp_path: Path, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    Keep(data, Fernet.generate_key()).put('ann', 'vault', {'username': 'ann'})

    code, copies, stamps = run(tmp_path, data)

    assert code == 1
    assert not (stamps / 'family-kit.last-backup').exists()
    assert not copies.exists() or not any(copies.iterdir())
    error = capsys.readouterr().err
    assert 'cannot open 1 of the 3 kept sign-ins' in error
    assert 'Nothing was copied' in error


def test_a_key_that_fails_leaves_the_earlier_copy_and_stamp_alone(tmp_path: Path, data: Path) -> None:
    run(tmp_path, data)
    stamp = tmp_path / 'stamps' / 'family-kit.last-backup'
    os.utime(stamp, (0, 0))

    code, copies, _ = run(tmp_path, data, key=Fernet.generate_key().decode())

    assert code == 1
    assert stamp.stat().st_mtime == 0
    assert (copies / '2026-12-24' / 'key').read_text() == KEY + '\n'


def test_a_copy_that_fails_touches_no_stamp(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, stamps = run(tmp_path, tmp_path / 'no-such-folder')

    assert code == 1
    assert not (stamps / 'family-kit.last-backup').exists()
    assert 'no-such-folder' in capsys.readouterr().err


def test_a_backup_without_the_services_settings_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stamps = tmp_path / 'stamps'
    stamps.mkdir()

    code = main([str(tmp_path / 'copies'), '--stamp-in', str(stamps), '--name', 'family-kit'], {}, today=DAY)

    assert code == 1
    assert 'MARCEL_KIT_SECRET_KEY' in capsys.readouterr().err
    assert not (stamps / 'family-kit.last-backup').exists()


def test_a_key_that_is_no_fernet_key_fails(tmp_path: Path, data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, stamps = run(tmp_path, data, key='not-a-key')

    assert code == 1
    assert 'Fernet' in capsys.readouterr().err
    assert not (stamps / 'family-kit.last-backup').exists()


@pytest.mark.parametrize('name', ['marcel', 'Harry kit', '../harry', ''])
def test_a_name_the_watch_cannot_take_is_refused(
    tmp_path: Path, data: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    stamps = tmp_path / 'stamps'
    stamps.mkdir()
    environ = {'MARCEL_KIT_DATA': str(data), 'MARCEL_KIT_SECRET_KEY': KEY}

    code = main([str(tmp_path / 'copies'), '--stamp-in', str(stamps), '--name', name], environ, today=DAY)

    assert code == 1
    assert capsys.readouterr().err == (
        f'The backup failed, and {name}.last-backup was not touched. {name!r} cannot name a backup: use letters, '
        'digits, - and _, starting with one of the first two, and not marcel.\n'
    )
    assert not (tmp_path / 'copies').exists()
    assert list(stamps.iterdir()) == []


def test_a_second_backup_on_the_same_day_replaces_the_first(tmp_path: Path, data: Path) -> None:
    run(tmp_path, data)
    Keep(data, KEY).remove('ben', 'bank')

    run(tmp_path, data)

    copy = tmp_path / 'copies' / '2026-12-24'
    assert not Keep(copy / 'data', KEY).folder_of('ben', 'bank').path.exists()
    assert [path.name for path in (tmp_path / 'copies').iterdir()] == ['2026-12-24']


def test_only_the_newest_days_are_kept(tmp_path: Path, data: Path) -> None:
    for day in range(1, 5):
        back_up(data, KEY, tmp_path / 'copies', day=date(2026, 12, day), keep=2)

    assert sorted(path.name for path in (tmp_path / 'copies').iterdir()) == ['2026-12-03', '2026-12-04']


def test_a_folder_in_the_copies_that_is_no_day_is_left_alone(tmp_path: Path, data: Path) -> None:
    (tmp_path / 'copies' / 'notes').mkdir(parents=True)

    back_up(data, KEY, tmp_path / 'copies', day=DAY, keep=1)
    back_up(data, KEY, tmp_path / 'copies', day=date(2026, 12, 25), keep=1)

    assert sorted(path.name for path in (tmp_path / 'copies').iterdir()) == ['2026-12-25', 'notes']


def test_a_data_folder_without_sign_ins_is_copied(tmp_path: Path) -> None:
    data = tmp_path / 'data'
    (data / 'connectors').mkdir(parents=True)

    copy = back_up(data, KEY, tmp_path / 'copies', day=DAY, keep=14)

    assert (copy / 'data' / 'connectors').is_dir()


def test_back_up_names_what_the_key_cannot_open(tmp_path: Path, data: Path) -> None:
    Keep(data, Fernet.generate_key()).put('ann', 'vault', {'username': 'ann'})

    with pytest.raises(BackupError) as refused:
        back_up(data, KEY, tmp_path / 'copies', day=DAY, keep=14)

    assert str(data / 'sign-ins') in str(refused.value)


def test_the_backup_prints_where_the_copy_is(tmp_path: Path, data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, data)

    assert capsys.readouterr().out == f'Backed up to {tmp_path / "copies" / "2026-12-24"}\n'


def test_run_as_a_module_it_exits_with_mains_answer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, 'argv', ['backup', str(tmp_path / 'copies'), '--stamp-in', str(tmp_path), '--name', 'x'])
    monkeypatch.delenv('MARCEL_KIT_SECRET_KEY', raising=False)
    monkeypatch.delitem(sys.modules, 'marcel_kit.backup')

    with pytest.raises(SystemExit) as exited:
        runpy.run_module('marcel_kit.backup', run_name='__main__')

    assert exited.value.code == 1


@pytest.mark.parametrize('keep', ['0', '-1', 'many'])
def test_keep_must_be_a_number_of_days(tmp_path: Path, keep: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        main([str(tmp_path), '--stamp-in', str(tmp_path), '--name', 'x', '--keep', keep], {}, today=DAY)

    assert refused.value.code == 2
    assert f"argument --keep: '{keep}' is not a number of days, 1 or more" in capsys.readouterr().err


def test_keep_one_keeps_the_newest_day_only(tmp_path: Path, data: Path) -> None:
    run(tmp_path, data)
    stamps = tmp_path / 'stamps'
    environ = {'MARCEL_KIT_DATA': str(data), 'MARCEL_KIT_SECRET_KEY': KEY}
    arguments = [str(tmp_path / 'copies'), '--stamp-in', str(stamps), '--name', 'family-kit', '--keep', '1']

    assert main(arguments, environ, today=date(2026, 12, 25)) == 0

    assert [path.name for path in (tmp_path / 'copies').iterdir()] == ['2026-12-25']


def test_without_a_day_the_copy_is_named_after_today(tmp_path: Path, data: Path) -> None:
    stamps = tmp_path / 'stamps'
    stamps.mkdir()
    environ = {'MARCEL_KIT_DATA': str(data), 'MARCEL_KIT_SECRET_KEY': KEY}

    main([str(tmp_path / 'copies'), '--stamp-in', str(stamps), '--name', 'family-kit'], environ)

    assert (tmp_path / 'copies' / date.today().isoformat() / 'key').exists()


@pytest.mark.parametrize('setting', ['MARCEL_KIT_DATA', 'MARCEL_KIT_SECRET_KEY'])
def test_a_backup_without_either_setting_fails(
    tmp_path: Path, data: Path, setting: str, capsys: pytest.CaptureFixture[str]
) -> None:
    stamps = tmp_path / 'stamps'
    stamps.mkdir()
    environ = {'MARCEL_KIT_DATA': str(data), 'MARCEL_KIT_SECRET_KEY': KEY}
    del environ[setting]

    code = main([str(tmp_path / 'copies'), '--stamp-in', str(stamps), '--name', 'family-kit'], environ, today=DAY)

    assert code == 1
    assert capsys.readouterr().err == (
        "The backup failed, and family-kit.last-backup was not touched. It needs the service's settings "
        'MARCEL_KIT_SECRET_KEY and MARCEL_KIT_DATA: run it where the service runs.\n'
    )


def test_the_help_says_what_each_argument_is(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['--help'], {})

    shown = ' '.join(capsys.readouterr().out.split()) + ' '
    assert shown.startswith('usage: python -m marcel_kit.backup')
    assert " A backup of the service's data folder and its key, into a dated copy (KIT-14). positional" in shown
    assert ' copies where the dated copies go; keep it secret, as it holds the key ' in shown
    assert ' STAMP_IN the folder marcel-agent watches for stamps ' in shown
    assert ' NAME what the stamp, and what the owner is told, calls this backup ' in shown
    assert ' KEEP how many days of copies to keep [14] ' in shown


def test_a_stamp_folder_that_is_not_there_fails_before_anything_is_copied(
    tmp_path: Path, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    environ = {'MARCEL_KIT_DATA': str(data), 'MARCEL_KIT_SECRET_KEY': KEY}

    code = main([str(tmp_path / 'copies'), '--stamp-in', str(tmp_path / 'nowhere'), '--name', 'x'], environ, today=DAY)

    assert code == 1
    assert 'nowhere is not a folder' in capsys.readouterr().err
    assert not (tmp_path / 'copies').exists()


@pytest.mark.parametrize('left_out', ['--stamp-in', '--name'])
def test_the_stamp_folder_and_the_name_must_be_given(
    tmp_path: Path, left_out: str, capsys: pytest.CaptureFixture[str]
) -> None:
    given = {'--stamp-in': str(tmp_path), '--name': 'family-kit'}
    del given[left_out]

    with pytest.raises(SystemExit) as refused:
        main([str(tmp_path), *[part for pair in given.items() for part in pair]], {}, today=DAY)

    assert refused.value.code == 2
    assert f'the following arguments are required: {left_out}' in capsys.readouterr().err


def test_the_copy_holds_the_data_folder_and_the_key_by_those_names(tmp_path: Path, data: Path) -> None:
    copy = back_up(data, KEY, tmp_path / 'copies', day=DAY, keep=14)

    # Compared as names: a Mac's disk finds `DATA` when asked for `data`.
    assert sorted(path.name for path in copy.iterdir()) == ['data', 'key']


def test_the_copies_folder_is_made_with_the_folders_above_it(tmp_path: Path, data: Path) -> None:
    copy = back_up(data, KEY, tmp_path / 'server' / 'copies', day=DAY, keep=14)

    assert (copy / 'key').exists()


def test_a_copy_left_unfinished_by_an_earlier_run_is_made_again(tmp_path: Path, data: Path) -> None:
    unfinished = tmp_path / 'copies' / '.2026-12-24.unfinished'
    (unfinished / 'data').mkdir(parents=True)

    copy = back_up(data, KEY, tmp_path / 'copies', day=DAY, keep=14)

    assert (copy / 'key').read_text() == KEY + '\n'
    assert not unfinished.exists()


def test_a_link_in_the_data_folder_is_copied_as_a_link(tmp_path: Path, data: Path) -> None:
    outside = tmp_path / 'outside.txt'
    outside.write_text("not the service's")
    (data / 'connectors' / 'outside.txt').symlink_to(outside)

    copy = back_up(data, KEY, tmp_path / 'copies', day=DAY, keep=14)

    assert (copy / 'data' / 'connectors' / 'outside.txt').is_symlink()


def test_without_settings_given_it_reads_the_processs_own(
    tmp_path: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_KIT_DATA', str(data))
    monkeypatch.setenv('MARCEL_KIT_SECRET_KEY', KEY)

    code = main([str(tmp_path / 'copies'), '--stamp-in', str(tmp_path), '--name', 'family-kit'], today=DAY)

    assert code == 0
    assert (tmp_path / 'family-kit.last-backup').exists()
