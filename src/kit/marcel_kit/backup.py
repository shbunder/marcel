"""A backup of the service's data folder and its key, into a dated copy (KIT-14).

    python -m marcel_kit.backup <copies> --stamp-in <backups> --name <name> [--keep 14]

Run it where the service's settings are: it reads the data folder from `MARCEL_KIT_DATA` and the
key from `MARCEL_KIT_SECRET_KEY`. First it checks that the key opens every kept sign-in: a copy
whose key does not is no backup. Then it copies the data folder and the key into
`<copies>/<day>/data` and `<copies>/<day>/key`, readable by its own user alone, and keeps the newest
`--keep` days. A second copy on the same day replaces the first. The passwords kept for sites, their sessions and
what opens them (`sites/`, sites.py) are never copied: after the server is lost, members type them again (MAR-359).
Last, and only when all of that
worked, it touches `<backups>/<name>.last-backup`, the stamp marcel-agent watches to tell the owner
when a backup stops working (OPS-8). A run that fails leaves earlier copies and the stamp as they were.
"""

import argparse
import os
import re
import shutil
import sys
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

from marcel_kit.kept import DATA, SECRET_KEY, Keep
from marcel_kit.sites import FOLDER as SITES

STAMP = '.last-backup'
KEEP = 14
# As marcel-agent's watch reads a stamp's name; `marcel` is its own backup's.
_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*')
_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')


class BackupError(Exception):
    """The backup was not made. The message is the sentence the owner reads."""


def back_up(data: Path, key: str, copies: Path, *, day: date, keep: int) -> Path:
    """Copy the data folder and the key into copies/<day>, then keep only the newest `keep` days. Returns the copy.

    The copy is made in a folder beside it and takes the day's place only once it is whole, so a
    failed run never spoils an earlier copy.
    """
    if not data.is_dir():
        raise BackupError(f'{data} is not a folder: there is nothing to back up. Nothing was copied.')
    kept = Keep(data, key)
    files = kept.files()
    unopened = [path for path in files if not kept.opens(path)]
    if unopened:
        raise BackupError(
            f'The key cannot open {len(unopened)} of the {len(files)} kept sign-ins in {kept.folder}: '
            f'was {SECRET_KEY} changed? Nothing was copied.'
        )
    copies.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = copies / day.isoformat()
    unfinished = copies / f'.{target.name}.unfinished'
    shutil.rmtree(unfinished, ignore_errors=True)
    unfinished.mkdir(mode=0o700)
    shutil.copytree(data, unfinished / 'data', symlinks=True, ignore=_not_the_sites(data))
    with os.fdopen(os.open(unfinished / 'key', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
        file.write(key + '\n')
    shutil.rmtree(target, ignore_errors=True)
    unfinished.rename(target)
    days = sorted(path for path in copies.iterdir() if path.is_dir() and _DAY.fullmatch(path.name))
    for old in days[:-keep]:
        shutil.rmtree(old)
    return target


def _not_the_sites(data: Path) -> Callable[[str, list[str]], list[str]]:
    """Leaves out the kept sites' folder, at the top of the data folder only."""

    def left_out(folder: str, names: list[str]) -> list[str]:
        return [SITES] if Path(folder) == data and SITES in names else []

    return left_out


def main(argv: list[str] | None = None, environ: Mapping[str, str] | None = None, today: date | None = None) -> int:
    arguments = _parser().parse_args(argv)
    settings = os.environ if environ is None else environ
    try:
        copy = _run(arguments, settings, today or date.today())
    except (BackupError, OSError) as failed:
        sys.stderr.write(f'The backup failed, and {arguments.name}{STAMP} was not touched. {failed}\n')
        return 1
    sys.stdout.write(f'Backed up to {copy}\n')
    return 0


def _run(arguments: argparse.Namespace, settings: Mapping[str, str], today: date) -> Path:
    name = arguments.name
    if not _NAME.fullmatch(name) or name.casefold() == 'marcel':
        raise BackupError(
            f'{name!r} cannot name a backup: use letters, digits, - and _, '
            'starting with one of the first two, and not marcel.'
        )
    if not arguments.stamp_in.is_dir():
        raise BackupError(f'{arguments.stamp_in} is not a folder, so the stamp cannot go there. Nothing was copied.')
    key, data = settings.get(SECRET_KEY), settings.get(DATA)
    if not key or not data:
        raise BackupError(f"It needs the service's settings {SECRET_KEY} and {DATA}: run it where the service runs.")
    try:
        copy = back_up(Path(data), key, arguments.copies, day=today, keep=arguments.keep)
    except ValueError:
        raise BackupError(f'{SECRET_KEY} must be a key made with Fernet.generate_key(). Nothing was copied.') from None
    (arguments.stamp_in / f'{name}{STAMP}').touch()
    return copy


def _days(given: str) -> int:
    if not given.isdigit() or int(given) < 1:
        raise argparse.ArgumentTypeError(f'{given!r} is not a number of days, 1 or more')
    return int(given)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='python -m marcel_kit.backup', description=__doc__.split('\n')[0])
    parser.add_argument('copies', type=Path, help='where the dated copies go; keep it secret, as it holds the key')
    parser.add_argument('--stamp-in', type=Path, required=True, help='the folder marcel-agent watches for stamps')
    parser.add_argument('--name', required=True, help='what the stamp, and what the owner is told, calls this backup')
    parser.add_argument('--keep', type=_days, default=KEEP, help=f'how many days of copies to keep [{KEEP}]')
    return parser


if __name__ == '__main__':
    sys.exit(main())
