"""The owner hears when a nightly backup did not happen (OPS-8).

Every so often marcel-agent looks at the backups folder: at its own nightly copies (folders named by
their day, as `backup.py` makes them), and at the stamp each other backup on the server touches there
when it has made a copy: `<name>.last-backup`, an empty file whose time is that of the copy. Those
backups keep their copies elsewhere, so marcel-agent never sees a kit service's data. A backup whose
newest copy is more than 26 hours old did not happen, whether it failed or never ran. The owner's
phone is told once, and once more when a new copy appears. What was told is kept in the data
folder, so a restart does not tell it again.

The sentence passes through Apple, so it names only the backup and the day of its last copy: never
an error. The server's log says the same. A backup with no copy at all yet (a new install before its
first night) is not looked at.
"""

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from marcel_agent.family import FamilyFile
from marcel_agent.files import write_whole
from marcel_agent.push import Push
from marcel_agent.words import Said, day_and_month_in_both

_log = logging.getLogger('marcel_agent')

LATE_AFTER = timedelta(hours=26)
"""A night's copy and some slack: a backup that runs at 03:40 is late by 05:40 the next day."""
LOOK_EVERY = 3600.0
"""How often the server looks, in seconds: an hour late at most, and nothing to see in between."""
OWN = 'Marcel'
"""What marcel-agent's own backup is called in what the owner is told."""
STAMP = '.last-backup'
"""The end of the name of the stamp another backup touches in the backups folder when it made a copy."""
_DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*')


@dataclass(frozen=True, kw_only=True)
class BackupWatch:
    """Looks at the backups in `backups`: marcel-agent's own, and each other one that leaves its stamp
    there. `told`: the file that keeps which ones the owner was last told had stopped."""

    backups: Path
    told: Path
    family: FamilyFile
    push: Push
    timezone: ZoneInfo
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    async def look(self) -> None:
        """Tell the owner of each backup that turned late, or worked again, since the last look."""
        newest = {OWN: _newest_copy(self.backups), **_stamps(self.backups)}
        kept = _read(self.told)
        # A backup whose stamp is gone was taken away: it is forgotten, and told anew if it comes back.
        late = kept & newest.keys()
        if late != kept:
            _write(self.told, late)
        for name, made in newest.items():
            if made is None:
                continue
            now_late = self.clock() - made > LATE_AFTER
            if now_late == (name in late):
                continue
            if now_late:
                local = made.astimezone(self.timezone)
                since = day_and_month_in_both(local)
                said = _LATE.format(name=name, en=since.en, nl=since.nl)
                _log.warning(said.en)
            else:
                said = _AGAIN.format(name=name)
                _log.info(said.en)
            # Noted only once Apple took it: one it did not take is tried again at the next look.
            if not await self._tell_the_owner(said):
                continue
            if now_late:
                late.add(name)
            else:
                late.discard(name)
            _write(self.told, late)

    async def _tell_the_owner(self, said: Said) -> bool:
        """True when every owner's phone was told."""
        told = True
        for member in self.family.members():
            if member.role == 'owner':
                told = await self.push.answered(member, body=said) and told
        return told


# What the owner's phone is told, in its language (MAR-250). The day is filled in for each.
_LATE = Said(
    'The nightly backup of {name} has not worked since {en}.',
    'De nachtelijke back-up van {name} werkt niet meer sinds {nl}.',
)
_AGAIN = Said('The nightly backup of {name} works again.', 'De nachtelijke back-up van {name} werkt weer.')


def _newest_copy(folder: Path) -> datetime | None:
    """When the newest copy in `folder` was made: the newest of its folders named by a day."""
    if not folder.is_dir():
        return None
    made = [entry.stat().st_mtime for entry in folder.iterdir() if entry.is_dir() and _DAY.fullmatch(entry.name)]
    return datetime.fromtimestamp(max(made), UTC) if made else None


def _stamps(folder: Path) -> dict[str, datetime]:
    """When each other backup last made a copy, by the name of its stamp. A stamp named like Marcel's own,
    or not plainly, is left out."""
    if not folder.is_dir():
        return {}
    return {
        stamp.name.removesuffix(STAMP): datetime.fromtimestamp(stamp.stat().st_mtime, UTC)
        for stamp in sorted(folder.glob(f'*{STAMP}'))
        if stamp.is_file()
        and _NAME.fullmatch(stamp.name.removesuffix(STAMP))
        and stamp.name.removesuffix(STAMP).casefold() != OWN.casefold()
    }


def _read(path: Path) -> set[str]:
    return set(json.loads(path.read_text())['late']) if path.exists() else set()


def _write(path: Path, late: set[str]) -> None:
    write_whole(path, json.dumps({'late': sorted(late)}).encode())


class Looks(Protocol):
    """Something the server looks at every so often."""

    async def look(self) -> None: ...


@contextlib.asynccontextmanager
async def watching(
    watch: Looks | None, seconds: float | None = LOOK_EVERY, *, at: str = 'the backups'
) -> AsyncGenerator[None]:
    """While the server runs, `watch` looks at once and every `seconds` after. None, for the watch or the
    seconds: never on its own. `at`: what it looks at, for the log."""
    task = None if watch is None or seconds is None else asyncio.create_task(_every(watch, seconds, at))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


async def _every(watch: Looks, seconds: float, at: str) -> None:
    while True:
        try:
            await watch.look()
        except Exception:
            _log.exception('Looking at %s failed; trying again later', at)
        await asyncio.sleep(seconds)
