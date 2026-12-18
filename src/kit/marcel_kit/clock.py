"""The kit's clock: when a connector's task is due, on the family's clock.

A task says how often it runs (`Every`): every so many minutes or hours ('30m', '2h'), or once a
day at a time on the family's clock ('daily 03:00'). The family's clock is in the time zone the
setting `MARCEL_KIT_TIMEZONE` names, such as Europe/Brussels; left out, UTC.

The kit reads the time and waits through a `Clock`, so a test can hand it a stand-in clock that
moves only when the test moves it (`marcel_kit.testing.StandInClock`).
"""

import os
import re
import typing
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, tzinfo
from typing import Protocol
from zoneinfo import ZoneInfo

import anyio

TIME_ZONE = 'MARCEL_KIT_TIMEZONE'
_INTERVAL = re.compile(r'([1-9][0-9]*)([mh])')
_DAILY = re.compile(r'daily ([01][0-9]|2[0-3]):([0-5][0-9])')
_UNITS = {'m': 'minutes', 'h': 'hours'}
EVERY_HELP = (
    "must be minutes or hours such as '30m' or '2h', or a time of day on the family's clock such as 'daily 03:00'"
)


class Clock(Protocol):
    """The time now, in the family's time zone, and a way to wait."""

    @property
    def zone(self) -> tzinfo: ...

    def now(self) -> datetime: ...

    async def sleep(self, seconds: float) -> None: ...


@dataclass(frozen=True)
class FamilyClock:
    """The real clock, in the family's time zone."""

    zone: tzinfo

    def now(self) -> datetime:
        return datetime.now(self.zone)

    async def sleep(self, seconds: float) -> None:
        await anyio.sleep(seconds)


def family_clock() -> FamilyClock:
    """The real clock, in the time zone the service's settings name (empty: UTC).

    A name it does not know stops the start.
    """
    name = os.environ.get(TIME_ZONE) or 'UTC'
    try:
        return FamilyClock(ZoneInfo(name))
    except (ValueError, KeyError):
        # ZoneInfo raises ValueError for a malformed name and ZoneInfoNotFoundError (a KeyError) for an unknown one.
        raise ValueError(f'{TIME_ZONE} must be a time zone name such as Europe/Brussels, not {name!r}') from None


@dataclass(frozen=True)
class Every:
    """How often a task runs, as declared: `text` is what the family wrote."""

    text: str
    interval: timedelta | None
    at: time | None

    @classmethod
    def parse(cls, text: str) -> 'Every':
        """Raises ValueError, saying what it must be, for a text the kit does not know."""
        if found := _INTERVAL.fullmatch(text):
            return cls(text, timedelta(**{_UNITS[found[2]]: int(found[1])}), None)
        if found := _DAILY.fullmatch(text):
            return cls(text, None, time(int(found[1]), int(found[2])))
        raise ValueError(f'every={text!r} {EVERY_HELP}')

    def next_after(self, moment: datetime, zone: tzinfo) -> datetime:
        """When the task is next due after a run (or a skipped run) at `moment`."""
        if self.interval is not None:
            # Counted in real time: on the wall clock, the night the clocks go back has an hour twice. Any
            # fixed offset counts real time, and the kit compares times in UTC, so UTC or the server's own
            # zone (None) give the same answer: no test can tell. KIT-13.
            return moment.astimezone(UTC) + self.interval  # pragma: no mutate
        # Only tells the type checker what parse already made sure of: without an interval, a time of day. KIT-13.
        at = typing.cast(time, self.at)  # pragma: no mutate
        local = moment.astimezone(zone)
        today = datetime.combine(local.date(), at, tzinfo=zone)
        return today if today > local else datetime.combine(local.date() + timedelta(days=1), at, tzinfo=zone)
