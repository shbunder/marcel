"""OPS-8: the owner is told when a nightly backup did not happen, and again when it works again.

Owner, 2026-12-17: "Yes, warn me about a failed back up". marcel-agent looks at the backups folder:
its own nightly copies, and the stamp each other backup on the server touches there when it made a
copy (on the home server, the connection service Harry's). Those keep their copies elsewhere:
marcel-agent sees only the stamp, never a kit service's data. A backup whose newest copy is older
than 26 hours did not happen, whether it failed or never ran. The owner's phone is told once, in a
fixed sentence (it passes through Apple: no error text), and once more when a new copy appears.
"""

import asyncio
import logging
import os
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from marcel_agent.backup_watch import BackupWatch, watching
from marcel_agent.family import FamilyFile
from marcel_agent.push import Push, PushAddress, PushAddresses
from tests.support.app_driver import Clock
from tests.support.apple_over_http import AppleOverHttp

pytestmark = pytest.mark.anyio

ANNS_PHONE = PushAddress(address='ann-phone', sandbox=True)
BENS_PHONE = PushAddress(address='ben-phone', sandbox=True)


class Home:
    """The data folder and the backups folder of one family, with Ann the owner and Ben a member, both with a phone."""

    def __init__(self, tmp_path: Path) -> None:
        self.backups = tmp_path / 'backups'
        self.backups.mkdir()
        self.data = tmp_path / 'data'
        self.data.mkdir()
        self.clock = Clock()
        family = FamilyFile(self.data / 'family.json')
        family.add(name='Ann', connections_token='a')
        family.add(name='Ben', connections_token='b')
        self.family = family
        addresses = PushAddresses(self.data / 'push.json')
        for member, phone in (('ann', ANNS_PHONE), ('ben', BENS_PHONE)):
            [found] = [kept for kept in family.members() if kept.id == member]
            addresses.keep(member, phone, token_sha256=found.token_sha256)
        # The real sender, reaching Apple over HTTP: what Apple refuses or cannot take is what these tests see.
        self.apple = AppleOverHttp()
        self.push = Push(addresses, self.apple.sender())

    def watch(self, *, push: Push | None = None) -> BackupWatch:
        return BackupWatch(
            backups=self.backups,
            told=self.data / 'backups-told.json',
            family=self.family,
            push=push or self.push,
            timezone=ZoneInfo('Europe/Brussels'),
            clock=self.clock,
        )

    def copy(self, hours_ago: float) -> Path:
        """Marcel's own nightly copy, made `hours_ago`: a folder named by its day."""
        made = self.clock.now - timedelta(hours=hours_ago)
        day = self.backups / f'{made:%Y-%m-%d}'
        day.mkdir(exist_ok=True)
        os.utime(day, (made.timestamp(), made.timestamp()))
        return day

    def stamp(self, name: str, hours_ago: float) -> Path:
        """The stamp another backup touched `hours_ago`, when it last made a copy."""
        made = (self.clock.now - timedelta(hours=hours_ago)).timestamp()
        stamp = self.backups / f'{name}.last-backup'
        stamp.touch()
        os.utime(stamp, (made, made))
        return stamp

    def told(self) -> list[tuple[str, str, str]]:
        return list(self.apple.sent)


@pytest.fixture
def home(tmp_path: Path) -> Home:
    return Home(tmp_path)


LATE = 'The nightly backup of Marcel has not worked since Saturday 12 December.'


async def test_a_backup_made_last_night_tells_no_one(home: Home) -> None:
    home.copy(hours_ago=5)

    await home.watch().look()

    assert home.told() == []


async def test_a_backup_older_than_26_hours_is_told_to_the_owner_once(home: Home) -> None:
    # The clock is at 09:00 UTC on 13 December: a copy 27 hours old was made on the 12th at 07:00 in Brussels.
    home.copy(hours_ago=27)
    watch = home.watch()

    await watch.look()
    await watch.look()

    assert home.told() == [('ann-phone', 'Marcel', LATE)]


async def test_a_backup_just_inside_26_hours_is_not_late(home: Home) -> None:
    home.copy(hours_ago=25.9)

    await home.watch().look()

    assert home.told() == []


async def test_a_backup_exactly_26_hours_old_is_not_late_yet(home: Home) -> None:
    home.copy(hours_ago=26)

    await home.watch().look()

    assert home.told() == []


async def test_the_day_of_the_last_copy_is_the_familys_day_not_utcs(home: Home) -> None:
    # 23:30 UTC on Friday 11 December is 00:30 on Saturday 12 December in Brussels.
    home.copy(hours_ago=33.5)

    await home.watch().look()

    assert home.told() == [('ann-phone', 'Marcel', LATE)]


async def test_the_owner_is_told_again_once_when_a_new_copy_appears(home: Home) -> None:
    home.copy(hours_ago=30)
    watch = home.watch()
    await watch.look()

    home.copy(hours_ago=1)
    await watch.look()
    await watch.look()

    assert home.told() == [
        ('ann-phone', 'Marcel', LATE),
        ('ann-phone', 'Marcel', 'The nightly backup of Marcel works again.'),
    ]


async def test_what_was_told_is_kept_so_a_restart_does_not_tell_it_again(home: Home) -> None:
    home.copy(hours_ago=30)
    await home.watch().look()

    await home.watch().look()

    assert home.told() == [('ann-phone', 'Marcel', LATE)]


async def test_another_backup_is_told_by_the_name_of_its_stamp(home: Home) -> None:
    home.copy(hours_ago=2)
    home.stamp('harry', hours_ago=50)

    await home.watch().look()

    assert home.told() == [
        ('ann-phone', 'Marcel', 'The nightly backup of harry has not worked since Friday 11 December.'),
    ]


async def test_each_backup_is_told_on_its_own(home: Home) -> None:
    home.copy(hours_ago=30)
    home.stamp('harry', hours_ago=30)
    watch = home.watch()
    await watch.look()

    home.stamp('harry', hours_ago=1)
    await watch.look()

    assert [body for _, _, body in home.told()] == [
        LATE,
        'The nightly backup of harry has not worked since Saturday 12 December.',
        'The nightly backup of harry works again.',
    ]


async def test_the_newest_copy_counts_and_folders_not_named_a_day_are_left_out(home: Home) -> None:
    home.copy(hours_ago=80)
    home.copy(hours_ago=30)
    for other in ('ann-2026-12-13', '.2026-12-13.partial-7', 'harry-legacy', '2026-12-13-old'):
        (home.backups / other).mkdir()
    (home.backups / '2026-12-14').write_text('a file, not a copy')

    await home.watch().look()

    assert home.told() == [('ann-phone', 'Marcel', LATE)]


async def test_another_backup_is_looked_at_while_marcels_own_has_no_copy_yet(home: Home) -> None:
    home.stamp('harry', hours_ago=30)

    await home.watch().look()

    assert home.told() == [
        ('ann-phone', 'Marcel', 'The nightly backup of harry has not worked since Saturday 12 December.')
    ]


async def test_without_any_copy_yet_nothing_is_told(home: Home) -> None:
    # A new install has no copy until its first night, and no other backup has left a stamp yet.
    await home.watch().look()

    assert home.told() == []


async def test_a_stamp_not_named_plainly_or_named_marcel_is_left_out(home: Home) -> None:
    home.copy(hours_ago=1)
    for name in ('Marcel', 'marcel', '', 'two words', '.hidden'):
        home.stamp(name, hours_ago=50)
    (home.backups / 'folder.last-backup').mkdir()

    await home.watch().look()

    assert home.told() == []


async def test_a_backup_whose_stamp_is_removed_is_forgotten(home: Home) -> None:
    home.copy(hours_ago=1)
    stamp = home.stamp('harry', hours_ago=30)
    watch = home.watch()
    await watch.look()

    stamp.unlink()
    await watch.look()
    home.stamp('harry', hours_ago=40)
    await watch.look()

    late = 'The nightly backup of harry has not worked since Saturday 12 December.'
    assert [body for _, _, body in home.told()] == [
        late,
        'The nightly backup of harry has not worked since Friday 11 December.',
    ]


async def test_only_the_owner_is_told(home: Home) -> None:
    home.family.change('ben', role='parent')
    home.copy(hours_ago=30)

    await home.watch().look()

    assert [to for to, _, _ in home.told()] == ['ann-phone']


async def test_what_the_owner_is_told_is_written_in_the_servers_log(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    home.stamp('harry', hours_ago=30)
    home.copy(hours_ago=1)
    watch = home.watch()

    with caplog.at_level(logging.INFO, logger='marcel_agent'):
        await watch.look()
        home.stamp('harry', hours_ago=1)
        await watch.look()

    # Only marcel_agent's own lines: the push's are its own.
    assert [(record.levelname, record.getMessage()) for record in caplog.records if record.name == 'marcel_agent'] == [
        ('WARNING', 'The nightly backup of harry has not worked since Saturday 12 December.'),
        ('INFO', 'The nightly backup of harry works again.'),
    ]


async def test_a_push_apple_cannot_be_reached_for_is_told_once_at_a_later_look(home: Home) -> None:
    home.copy(hours_ago=30)
    home.apple.down = True
    watch = home.watch()

    await watch.look()
    assert home.told() == []

    home.apple.down = False
    await watch.look()
    await watch.look()

    assert home.told() == [('ann-phone', 'Marcel', LATE)]


async def test_a_backup_that_works_again_while_apple_is_out_is_told_at_the_next_look(home: Home) -> None:
    home.copy(hours_ago=30)
    watch = home.watch()
    await watch.look()
    home.copy(hours_ago=1)
    home.apple.down = True

    await watch.look()
    assert home.told() == [('ann-phone', 'Marcel', LATE)]

    home.apple.down = False
    await watch.look()
    await watch.look()

    assert home.told() == [
        ('ann-phone', 'Marcel', LATE),
        ('ann-phone', 'Marcel', 'The nightly backup of Marcel works again.'),
    ]


async def test_an_address_apple_says_is_gone_is_forgotten_and_the_new_phone_is_told_once(home: Home) -> None:
    home.copy(hours_ago=30)
    home.apple.gone.add('ann-phone')
    watch = home.watch()

    await watch.look()
    await watch.look()
    assert home.told() == []
    [owner] = [member for member in home.family.members() if member.role == 'owner']
    assert home.push.addresses.of('ann', token_sha256=owner.token_sha256) is None

    new_phone = PushAddress(address='ann-new-phone', sandbox=True)
    home.push.addresses.keep('ann', new_phone, token_sha256=owner.token_sha256)
    await watch.look()
    await watch.look()

    assert home.told() == [('ann-new-phone', 'Marcel', LATE)]


async def test_without_apples_key_nothing_is_sent_until_there_is_one(home: Home) -> None:
    home.copy(hours_ago=30)
    quiet = Push(home.push.addresses, None)

    await home.watch(push=quiet).look()
    assert home.told() == []

    await home.watch().look()
    assert home.told() == [('ann-phone', 'Marcel', LATE)]


# While the server runs.


async def test_while_the_server_runs_the_backups_are_looked_at_every_so_often(home: Home) -> None:
    home.copy(hours_ago=30)

    async with watching(home.watch(), seconds=0.01):
        for _ in range(100):
            if home.told():
                break
            await asyncio.sleep(0.01)

    assert home.told() == [('ann-phone', 'Marcel', LATE)]


async def test_a_look_that_fails_is_logged_and_tried_again_later(home: Home, caplog: pytest.LogCaptureFixture) -> None:
    home.copy(hours_ago=30)
    looks = 0

    def busy_once() -> datetime:
        nonlocal looks
        looks += 1
        if looks == 1:
            raise OSError('the disk is busy')
        return home.clock()

    watch = replace(home.watch(), clock=busy_once)
    with caplog.at_level(logging.ERROR, logger='marcel_agent'):
        async with watching(watch, seconds=0.01):
            for _ in range(100):
                if home.told():
                    break
                await asyncio.sleep(0.01)

    assert caplog.messages == ['Looking at the backups failed; trying again later']
    assert home.told() == [('ann-phone', 'Marcel', LATE)]


async def test_without_a_time_the_backups_are_not_looked_at_on_their_own(home: Home) -> None:
    home.copy(hours_ago=30)

    async with watching(home.watch(), seconds=None):
        await asyncio.sleep(0.05)

    assert home.told() == []


async def test_without_a_watch_nothing_is_looked_at(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR, logger='marcel_agent'):
        async with watching(None, seconds=0.01):
            await asyncio.sleep(0.05)

    assert caplog.text == ''
