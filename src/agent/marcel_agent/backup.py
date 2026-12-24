"""Copies everything Marcel keeps into a dated folder. Run it nightly:  python -m marcel_agent.backup

That is the databases, the family file, the key Marcel signs its proofs to connection services
with, and each member's folder: their files, their own conversation database (DATA-2) among them.

Databases, wherever they are in the folder, are copied with SQLite's own backup, so a copy
taken while Marcel is answering is still whole, and each copy is checked before it counts.
A run that fails leaves the earlier copies as they were.
"""

import re
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from marcel_agent.config import Settings
from marcel_agent.files import MEMBERS, forget_old_long_results

_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
_CHECK_FOR_DAMAGE = 'PRAGMA integrity_check'
_DATABASE = '.sqlite'
_SIDE_FILES = tuple(f'{_DATABASE}-{side}' for side in ('wal', 'shm', 'journal'))


class BackupError(Exception):
    """The backup cannot be trusted. The message says which part."""


def back_up(data_dir: Path, backup_dir: Path, *, day: date, keep: int) -> list[Path]:
    """Copy the data folder into backup_dir/<day>, then keep only the newest `keep` days. Returns the copies.

    The copies are made in a folder beside it and only take the day's place once every one of
    them is good, so a failed run never spoils an earlier copy or pushes out an earlier day.
    """
    target = backup_dir / day.isoformat()
    unfinished = backup_dir / f'.{target.name}.unfinished'
    shutil.rmtree(unfinished, ignore_errors=True)
    unfinished.mkdir(mode=0o700, parents=True)
    copies = [
        _copy_database(database, unfinished / database.name, database.name)
        for database in sorted(data_dir.glob(f'*{_DATABASE}'))
    ]
    copies += [Path(shutil.copy2(file, unfinished / file.name)) for file in sorted(data_dir.glob('*.json'))]
    copies += [Path(shutil.copy2(file, unfinished / file.name)) for file in sorted(data_dir.glob('*.pem'))]
    # Apple's push key (PUSH-1): Apple lets the owner download it once only.
    copies += [Path(shutil.copy2(file, unfinished / file.name)) for file in sorted(data_dir.glob('*.p8'))]
    copies += _copy_members_files(data_dir / MEMBERS, unfinished / MEMBERS)
    if not copies:
        raise BackupError(f'nothing to back up in {data_dir}')
    shutil.rmtree(target, ignore_errors=True)
    unfinished.rename(target)
    _drop_old_days(backup_dir, keep)
    return [target / copy.relative_to(unfinished) for copy in copies]


def _copy_database(source: Path, copy: Path, name: str) -> Path:
    """`name`: the database's place in the data folder, for the error. The copy is the owner's alone."""
    with closing(sqlite3.connect(source)) as original, closing(sqlite3.connect(copy)) as duplicate:
        try:
            original.backup(duplicate)
        except sqlite3.DatabaseError as error:
            raise BackupError(f'{name} is not a database SQLite can read') from error
        verdict = duplicate.execute(_CHECK_FOR_DAMAGE).fetchone()[0]
    copy.chmod(0o600)
    if verdict != 'ok':
        raise BackupError(f'the copy of {name} failed its integrity check')
    return copy


def _copy_members_files(source: Path, copy: Path) -> list[Path]:
    """Copy every member's folder as it is, folder modes included. Returns the files copied.

    Every database in it, however deep, goes through SQLite's own backup: a plain copy of a
    database Marcel is writing to can catch it and its side file at different moments.
    A link is copied as a link: followed, it could pull a place outside the data folder into the backup.
    """
    if not source.is_dir():
        return []
    copied: list[Path] = []

    def copy_file(original: str, duplicate: str) -> None:
        if original.endswith(_DATABASE):
            name = f'{MEMBERS}/{Path(original).relative_to(source)}'
            copied.append(_copy_database(Path(original), Path(duplicate), name))
        else:
            copied.append(Path(shutil.copy2(original, duplicate)))

    def but_not_sqlites_side_files(_folder: str, names: list[str]) -> set[str]:
        # What they hold is in the copy SQLite makes of the database itself.
        return {name for name in names if name.endswith(_SIDE_FILES)}

    shutil.copytree(source, copy, symlinks=True, copy_function=copy_file, ignore=but_not_sqlites_side_files)
    return copied


def _drop_old_days(backup_dir: Path, keep: int) -> None:
    days = sorted(path for path in backup_dir.iterdir() if path.is_dir() and _DAY.fullmatch(path.name))
    for old in days[:-keep]:
        shutil.rmtree(old)


def main() -> None:
    settings = Settings()
    forget_old_long_results(settings.data_dir / MEMBERS, now=time.time())
    copies = back_up(settings.data_dir, settings.backup_dir, day=date.today(), keep=settings.backups_to_keep)
    # Printing is the point here: this one line is what the nightly job's log shows.
    print(f'Backed up to {copies[0].parent}, files: {len(copies)}')  # noqa: T201


# Not covered: this line only runs when the file is started as a command. The tests call main() directly.
if __name__ == '__main__':  # pragma: no cover
    main()
