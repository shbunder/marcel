"""Copies everything Marcel keeps into a dated folder. Run it nightly:  python -m marcel_agent.backup

That is the databases, the family file, the key Marcel signs its notes to connection services
with, and each member's folder of files.

Databases are copied with SQLite's own backup, so a copy taken while Marcel is answering is
still whole, and each copy is checked before it counts. A run that fails leaves the earlier
copies as they were.
"""

import re
import shutil
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from marcel_agent.config import Settings
from marcel_agent.files import MEMBERS

_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
_CHECK_FOR_DAMAGE = 'PRAGMA integrity_check'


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
    copies = [_copy_database(database, unfinished / database.name) for database in sorted(data_dir.glob('*.sqlite'))]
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


def _copy_database(source: Path, copy: Path) -> Path:
    with closing(sqlite3.connect(source)) as original, closing(sqlite3.connect(copy)) as duplicate:
        original.backup(duplicate)
        verdict = duplicate.execute(_CHECK_FOR_DAMAGE).fetchone()[0]
    if verdict != 'ok':
        raise BackupError(f'the copy of {source.name} failed its integrity check')
    return copy


def _copy_members_files(source: Path, copy: Path) -> list[Path]:
    """Copy every member's folder as it is, folder modes included. Returns the files copied.

    A link is copied as a link: followed, it could pull a place outside the data folder into the backup.
    """
    if not source.is_dir():
        return []
    copied: list[Path] = []

    def copy_file(original: str, duplicate: str) -> None:
        copied.append(Path(shutil.copy2(original, duplicate)))

    shutil.copytree(source, copy, symlinks=True, copy_function=copy_file)
    return copied


def _drop_old_days(backup_dir: Path, keep: int) -> None:
    days = sorted(path for path in backup_dir.iterdir() if path.is_dir() and _DAY.fullmatch(path.name))
    for old in days[:-keep]:
        shutil.rmtree(old)


def main() -> None:
    settings = Settings()
    copies = back_up(settings.data_dir, settings.backup_dir, day=date.today(), keep=settings.backups_to_keep)
    # Printing is the point here: this one line is what the nightly job's log shows.
    print(f'Backed up to {copies[0].parent}, files: {len(copies)}')  # noqa: T201


# Not covered: this line only runs when the file is started as a command. The tests call main() directly.
if __name__ == '__main__':  # pragma: no cover
    main()
