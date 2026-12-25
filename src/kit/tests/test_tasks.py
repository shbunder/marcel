"""KIT-13: a connector's own background tasks, on the kit's clock.

Technical background work belongs to the connector, with the clock in the kit (owner, 2026-12-17):
a connector declares a task with `@connector.every('30m')` or `every('daily 03:00')`, on the
family's clock. It never shows in Marcel's job list, and the AI never sees it. A task is handed
what a tool is handed; on a connector a member connects to, it runs once for each connected
member. What it fetches it keeps in the service's data folder (`Folder`), the member's own where
the data is theirs, and the connector's tools read it from there.

Every test runs on a stand-in clock: time moves only when the test moves it.
"""

import functools
import hashlib
import logging
import os
import threading
import time
from collections.abc import AsyncGenerator, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict
from zoneinfo import ZoneInfo

import anyio
import httpx2
import pytest
from cryptography.fernet import Fernet

from marcel_kit import (
    Caller,
    Connector,
    DeclarationError,
    Entries,
    Field,
    Folder,
    Form,
    Keep,
    Service,
    SignIn,
    SignInRefused,
    TaskFailed,
)
from marcel_kit import serve as serve_
from marcel_kit.clock import TIME_ZONE, family_clock
from marcel_kit.testing import StandInClock, connect, running

PNG = Path(__file__).with_name('icon.png')

pytestmark = pytest.mark.anyio

ZONE = ZoneInfo('Europe/Brussels')
START = datetime(2026, 12, 18, 10, 0, tzinfo=ZONE)
ANN, BEN = Caller('ann', 'owner'), Caller('ben', 'member')
IN_THE_LOG = "(the details are in the service's log)"
RUNS: list[tuple[str, str | None]] = []
"""Every run of a task, by task and member (None: the family), in the order they ran."""
OUTSIDE: dict[str, Any] = {}
"""The pretend outside world: whether the news site and the bank are down or broken, which passwords it refuses."""


# A family connector: the news, fetched every half hour and kept for the whole family.

news = Connector('news', 'The headlines of the day', for_='everyone', png=PNG)


class Headlines(TypedDict):
    fetched: int


@news.every('30m')
async def news_refresh(folder: Folder) -> None:
    """Fetch the headlines, and keep how many times they were fetched."""
    RUNS.append(('news_refresh', None))
    if OUTSIDE['news_down']:
        raise ConnectionError('news.example did not answer')
    folder.write('headlines.json', {'fetched': (folder.read('headlines.json') or {'fetched': 0})['fetched'] + 1})


@news.tool(read_only=True, summary='I read the headlines', open_world=False)
def news_headlines(folder: Folder) -> Headlines:
    """The headlines, as last fetched."""
    return folder.read('headlines.json') or {'fetched': 0}


# A member's connector: the bank, which lets a connector reach back only a little, so the task
# keeps a longer history and asks the bank only for what is newer. Once a night, on the family's clock.


@dataclass
class Bank:
    username: str
    password: str

    @classmethod
    def from_sign_in(cls, sign_in: SignIn) -> 'Bank':
        return cls(sign_in['username'], sign_in['password'])

    def newer_than(self, seen: int) -> list[int]:
        if self.password in OUTSIDE['refused']:
            raise SignInRefused('the bank no longer accepts that password')
        if OUTSIDE['bank_down']:
            raise TaskFailed(f'the bank turned away {self.username} with password {self.password}\nat noon')
        if OUTSIDE['bank_broken']:
            raise ConnectionError(f'https://bank.example/login?user={self.username}&pass={self.password} answered 500')
        return [seen + 1]


bank = Connector(
    'bank',
    'Your bank account: what came in and went out',
    for_='adults',
    png=PNG,
    sign_in=Form(
        fields=[
            Field('username', 'Username', 'The name you use at the bank'),
            Field('password', 'Password', 'An app password made for Marcel', secret=True),
        ]
    ),
    client=Bank.from_sign_in,
)


class Transactions(TypedDict):
    transactions: list[int]


@bank.every('daily 03:00')
async def bank_fetch(bank: Bank, caller: Caller, folder: Folder) -> None:
    """Ask the bank for what is newer than what is kept, and keep it."""
    RUNS.append(('bank_fetch', caller.member))
    kept = folder.read('transactions.json') or []
    folder.write('transactions.json', kept + bank.newer_than(len(kept)))


@bank.tool(read_only=True, summary='I look at your transactions', open_world=False)
def bank_transactions(folder: Folder) -> Transactions:
    """The member's transactions, as kept."""
    return {'transactions': folder.read('transactions.json') or []}


SERVICE = serve_('example-family', news, bank, kit=1)


@pytest.fixture(autouse=True)
def server_far_from_the_family() -> Iterator[None]:
    """The server's own clock in another time zone than the family's, so the kit cannot mix the two up unseen."""
    before = os.environ.get('TZ')
    os.environ['TZ'] = 'Pacific/Auckland'
    time.tzset()
    yield
    if before is None:
        del os.environ['TZ']
    else:
        os.environ['TZ'] = before
    time.tzset()


@pytest.fixture(autouse=True)
def nothing_ran_yet() -> None:
    RUNS.clear()
    OUTSIDE.update(news_down=False, bank_down=False, bank_broken=False, refused=set())


@pytest.fixture
def keep(tmp_path: Path) -> Keep:
    return Keep(tmp_path / 'data', Fernet.generate_key())


@pytest.fixture
def clock() -> StandInClock:
    return StandInClock(START)


def runs_of(task: str, member: str | None = None) -> int:
    return RUNS.count((task, member))


@asynccontextmanager
async def up(keep: Keep, clock: StandInClock, service: Service = SERVICE) -> AsyncGenerator[httpx2.AsyncClient]:
    """The service up on the stand-in clock, its tasks running, with everything due at the start done."""
    async with running(service, keep=keep, clock=clock) as web:
        await clock.advance()
        yield web


async def sign_in(keep: Keep, caller: Caller, password: str = 'app-password-1', username: str = '') -> None:
    """The member signs in to the bank in the app. No clock is given, so no task runs meanwhile."""
    values = {'username': username or f'{caller.member}-at-bank', 'password': password}
    async with running(SERVICE, caller=caller, keep=keep) as web:
        answer = await web.post('/connections/bank/sign-in', json={'values': values})
    assert answer.status_code == 200, answer.text


async def looks(keep: Keep, caller: Caller) -> dict[str, Any]:
    """The member opens the app's connection screens: the bank, as they are shown it."""
    async with running(SERVICE, caller=caller, keep=keep) as web:
        answer = await web.get('/connections')
    return next(shown for shown in answer.json()['connections'] if shown['id'] == 'bank')


async def call(keep: Keep, caller: Caller, tool: str) -> Any:
    async with connect(SERVICE, caller=caller, keep=keep) as client:
        answer = await client.call_tool(tool, {}, raise_on_error=False)
    return str(answer.content) if answer.is_error else answer.structured_content


async def health(web: httpx2.AsyncClient) -> list[dict[str, Any]]:
    answer = await web.get('/health')
    assert answer.status_code == 200
    assert answer.json()['status'] == 'ok'
    return answer.json()['tasks']


def row(rows: list[dict[str, Any]], task: str, member: str | None = None) -> dict[str, Any]:
    [found] = [shown for shown in rows if (shown['task'], shown['member']) == (task, member)]
    return found


def at(moment: datetime) -> str:
    return moment.isoformat()


# A task for the whole family.


async def test_a_family_task_runs_at_the_start_and_then_on_its_clock(keep: Keep, clock: StandInClock) -> None:
    async with up(keep, clock):
        assert runs_of('news_refresh') == 1
        await clock.advance(timedelta(minutes=29))
        assert runs_of('news_refresh') == 1
        await clock.advance(timedelta(minutes=1))
        assert runs_of('news_refresh') == 2
        await clock.advance(timedelta(hours=1))
        assert runs_of('news_refresh') == 4


async def test_a_tool_reads_what_the_task_kept(keep: Keep, clock: StandInClock) -> None:
    async with up(keep, clock):
        await clock.advance(timedelta(minutes=30))

    assert await call(keep, BEN, 'news_headlines') == {'fetched': 2}
    assert await call(keep, ANN, 'news_headlines') == {'fetched': 2}


async def test_without_a_clock_no_task_runs(keep: Keep) -> None:
    async with running(SERVICE, keep=keep) as web:
        answer = await web.get('/health')

    assert RUNS == []
    assert answer.json() == {'status': 'ok'}


async def test_a_task_never_shows_as_a_tool(keep: Keep, clock: StandInClock) -> None:
    async with connect(SERVICE, keep=keep, clock=clock) as client:
        names = sorted(tool.name for tool in await client.list_tools())

    assert names == ['bank_transactions', 'news_headlines']


# A task for each member who connected.


async def test_a_member_task_runs_for_each_connected_member_and_keeps_their_data_apart(
    keep: Keep, clock: StandInClock
) -> None:
    await sign_in(keep, BEN)
    await looks(keep, ANN)  # ann uses the service, but has not connected her bank

    async with up(keep, clock) as web:
        assert (runs_of('bank_fetch', 'ann'), runs_of('bank_fetch', 'ben')) == (0, 1)
        await sign_in(keep, ANN)
        await clock.advance(timedelta(minutes=1))
        assert (runs_of('bank_fetch', 'ann'), runs_of('bank_fetch', 'ben')) == (1, 1)
        await clock.advance(timedelta(minutes=1))
        assert (runs_of('bank_fetch', 'ann'), runs_of('bank_fetch', 'ben')) == (1, 1)
        assert [(shown['task'], shown['member']) for shown in await health(web)] == [
            ('news_refresh', None),
            ('bank_fetch', 'ann'),
            ('bank_fetch', 'ben'),
        ]

    assert await call(keep, ANN, 'bank_transactions') == {'transactions': [1]}
    assert await call(keep, BEN, 'bank_transactions') == {'transactions': [1]}


async def test_a_member_task_is_handed_the_members_own_client_caller_and_sign_in(
    keep: Keep, clock: StandInClock
) -> None:
    handed: list[tuple[str, str, str, threading.Thread]] = []
    bank_seen = Connector(
        'seen', 'What a task is handed', for_='everyone', png=PNG, sign_in=bank.sign_in, client=Bank.from_sign_in
    )

    @bank_seen.every('1h')
    def seen_who(bank: Bank, caller: Caller, sign_in: SignIn) -> None:
        """A plain task: it runs in a worker thread, and takes a moment, as real work does."""
        time.sleep(0.02)
        handed.append(
            (bank.username, f'{caller.member}/{caller.role}', sign_in['password'], threading.current_thread())
        )

    service = serve_('example-family', bank_seen, kit=1)
    async with running(service, caller=BEN, keep=keep) as web:
        await web.post('/connections/seen/sign-in', json={'values': {'username': 'b', 'password': 'pw-ben'}})

    async with up(keep, clock, service) as web:
        shown = row(await health(web), 'seen_who', 'ben')

    [(username, caller, password, thread)] = handed
    assert (username, caller, password) == ('b', 'ben/member', 'pw-ben')
    assert thread is not threading.main_thread()
    assert shown['lastSuccess'] == at(START)


async def test_a_member_task_runs_once_a_day_at_its_hour_on_the_familys_clock(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN)

    async with up(keep, clock):
        assert runs_of('bank_fetch', 'ann') == 1
        await clock.advance(datetime(2026, 12, 19, 2, 59, tzinfo=ZONE) - START)
        assert runs_of('bank_fetch', 'ann') == 1
        await clock.advance(timedelta(minutes=1))
        assert runs_of('bank_fetch', 'ann') == 2
        await clock.advance(timedelta(minutes=1))
        assert runs_of('bank_fetch', 'ann') == 2
        await clock.advance(datetime(2026, 12, 20, 3, 0, tzinfo=ZONE) - clock.now())
        assert runs_of('bank_fetch', 'ann') == 3

    assert await call(keep, ANN, 'bank_transactions') == {'transactions': [1, 2, 3]}


@pytest.mark.parametrize(('every', 'started'), [('daily 03:30', 1), ('daily 20:00', 15)])
async def test_a_daily_task_started_before_its_hour_runs_again_at_that_hour_the_same_day(
    keep: Keep, every: str, started: int
) -> None:
    early = Connector('early', 'Fetched later the same day', for_='everyone', png=PNG)

    @early.every(every)
    async def early_fetch() -> None:
        """Counts its runs."""
        RUNS.append(('early_fetch', None))

    clock = StandInClock(datetime(2026, 12, 19, started, 0, tzinfo=ZONE))
    hour, minute = (int(part) for part in every.removeprefix('daily ').split(':'))
    async with up(keep, clock, serve_('example-family', early, kit=1)):
        await clock.advance(datetime(2026, 12, 19, hour, minute, tzinfo=ZONE) - timedelta(minutes=1) - clock.now())
        assert runs_of('early_fetch') == 1
        await clock.advance(timedelta(minutes=1))
        assert runs_of('early_fetch') == 2
        await clock.advance(timedelta(minutes=1))
        assert runs_of('early_fetch') == 2


async def test_a_member_who_switches_off_loses_the_kept_data_and_the_task_stops(
    keep: Keep, clock: StandInClock
) -> None:
    await sign_in(keep, ANN)
    async with up(keep, clock):
        pass
    async with running(SERVICE, caller=ANN, keep=keep) as web:
        await web.post('/connections/bank/switch-off', json={})
    await sign_in(keep, ANN)

    assert await call(keep, ANN, 'bank_transactions') == {'transactions': []}


async def test_a_member_who_switched_off_is_no_longer_run_nor_shown(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN)
    async with up(keep, clock) as web:
        assert [shown['member'] for shown in await health(web)] == [None, 'ann']
        async with running(SERVICE, caller=ANN, keep=keep) as app:
            await app.post('/connections/bank/switch-off', json={})
        await clock.advance(timedelta(days=1))

        assert runs_of('bank_fetch', 'ann') == 1
        assert [shown['member'] for shown in await health(web)] == [None]


async def test_a_member_who_switches_off_while_a_run_is_going_gets_no_data_back(
    keep: Keep, clock: StandInClock, caplog: pytest.LogCaptureFixture
) -> None:
    gate = anyio.Event()
    gated = Connector('gated', 'A bank that answers slowly', for_='everyone', png=PNG, sign_in=bank.sign_in)

    @gated.every('1h')
    async def gated_fetch(folder: Folder) -> None:
        """Keeps what the slow bank answers."""
        await gate.wait()
        folder.write('transactions.json', [1])

    service = serve_('example-family', gated, kit=1)
    async with running(service, caller=ANN, keep=keep) as web:
        await web.post('/connections/gated/sign-in', json={'values': {'username': 'ann-at-bank', 'password': 'pw'}})

    with caplog.at_level(logging.WARNING, logger='marcel_kit'):
        async with up(keep, clock, service):
            await clock.advance(timedelta(hours=1))
            async with running(service, caller=ANN, keep=keep) as app:
                await app.post('/connections/gated/switch-off', json={})
            gate.set()
            await clock.advance()

    assert not (keep.data / 'connectors' / 'gated' / hashlib.sha256(b'ann').hexdigest()).exists()
    assert 'gated_fetch for ann was still running at 2026-12-18T11:00:00+01:00, so that run was skipped' in (
        caplog.messages
    )


async def test_a_member_who_is_now_a_child_no_longer_has_the_adults_task(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, BEN)

    async with up(keep, clock) as web:
        async with running(SERVICE, caller=Caller('ben', 'child'), keep=keep) as app:
            await app.get('/connections')
        await clock.advance(timedelta(days=1))
        members = [shown['member'] for shown in await health(web)]

    assert (runs_of('bank_fetch', 'ben'), members) == (1, [None])


# One run at a time.


async def test_a_run_still_going_when_the_next_is_due_is_skipped_and_noted(
    keep: Keep, clock: StandInClock, caplog: pytest.LogCaptureFixture
) -> None:
    gate = anyio.Event()
    slow = Connector('slow', 'A task that takes long', for_='everyone', png=PNG)

    @slow.every('30m')
    async def slow_crawl() -> None:
        """Waits for the test to let it finish."""
        RUNS.append(('slow_crawl', None))
        await gate.wait()

    async with up(keep, clock, serve_('example-family', slow, kit=1)) as web:
        await clock.advance(timedelta(minutes=30))
        shown = row(await health(web), 'slow_crawl')
        assert (runs_of('slow_crawl'), shown['lastRun'], shown['lastSkipped'], shown['lastSuccess']) == (
            1,
            at(START),
            at(START + timedelta(minutes=30)),
            None,
        )
        gate.set()
        await clock.advance()
        assert row(await health(web), 'slow_crawl')['lastSuccess'] == at(START + timedelta(minutes=30))
        await clock.advance(timedelta(minutes=29))
        assert runs_of('slow_crawl') == 1
        await clock.advance(timedelta(minutes=1))
        assert runs_of('slow_crawl') == 2

    assert 'slow_crawl was still running at 2026-12-18T10:30:00+01:00, so that run was skipped' in caplog.messages


async def test_a_plain_task_still_going_does_not_hold_up_stopping_the_service(keep: Keep, clock: StandInClock) -> None:
    stuck, started = threading.Event(), threading.Event()
    slow = Connector('slow', 'A plain task that hangs', for_='everyone', png=PNG)

    @slow.every('30m')
    def slow_hang() -> None:
        """Hangs for three seconds, unless the test lets it go sooner."""
        started.set()
        stuck.wait(3)

    try:
        # Waiting for the task's thread would take three seconds: stopping must take less than two.
        with anyio.fail_after(2):
            async with running(serve_('example-family', slow, kit=1), keep=keep, clock=clock):
                assert await anyio.to_thread.run_sync(started.wait, 1)
    finally:
        stuck.set()


# A run missed while the service was down.


async def test_a_run_cut_off_when_the_service_stops_runs_again_at_the_start(keep: Keep, clock: StandInClock) -> None:
    slow = Connector('slow', 'A task that takes long', for_='everyone', png=PNG)

    @slow.every('daily 03:00')
    async def slow_crawl() -> None:
        """Never finishes before the service stops."""
        RUNS.append(('slow_crawl', None))
        await anyio.sleep_forever()

    service = serve_('example-family', slow, kit=1)
    async with up(keep, clock, service):
        pass
    async with up(keep, StandInClock(START + timedelta(minutes=5)), service) as web:
        shown = row(await health(web), 'slow_crawl')

    assert (runs_of('slow_crawl'), shown['lastRun']) == (2, at(START + timedelta(minutes=5)))


async def test_a_run_missed_while_the_service_was_down_runs_once_at_the_start(keep: Keep) -> None:
    await sign_in(keep, ANN)
    async with up(keep, StandInClock(START)):
        pass

    later = StandInClock(datetime(2026, 12, 21, 5, 0, tzinfo=ZONE))
    async with up(keep, later):
        assert (runs_of('news_refresh'), runs_of('bank_fetch', 'ann')) == (2, 2)
        await later.advance(timedelta(minutes=29))
        assert (runs_of('news_refresh'), runs_of('bank_fetch', 'ann')) == (2, 2)
        await later.advance(timedelta(minutes=1))
        assert (runs_of('news_refresh'), runs_of('bank_fetch', 'ann')) == (3, 2)


async def test_a_task_no_longer_declared_leaves_health_at_the_start(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN)
    async with up(keep, clock):
        pass

    async with up(keep, clock, serve_('example-family', bank, kit=1)) as web:
        assert [shown['task'] for shown in await health(web)] == ['bank_fetch']


async def test_a_run_not_yet_due_does_not_run_at_the_start(keep: Keep) -> None:
    await sign_in(keep, ANN)
    async with up(keep, StandInClock(START)):
        pass

    later = StandInClock(START + timedelta(minutes=20))
    async with up(keep, later):
        assert (runs_of('news_refresh'), runs_of('bank_fetch', 'ann')) == (1, 1)
        await later.advance(timedelta(minutes=10))
        assert (runs_of('news_refresh'), runs_of('bank_fetch', 'ann')) == (2, 1)


# A run cut off by a hard stop: the service killed, out of memory, or the power gone.


def crawler(ends: list[str]) -> Service:
    """A service with one nightly task. Each run ends as the next of `ends` says; with none left, it goes on and on."""
    slow = Connector('slow', 'A task that takes long', for_='everyone', png=PNG)

    @slow.every('daily 03:00')
    async def slow_crawl() -> None:
        """Goes on until the service stops, unless told how to end."""
        RUNS.append(('slow_crawl', None))
        end = ends.pop(0) if ends else 'goes on'
        if end == 'fails':
            raise TaskFailed('the site is down')
        if end == 'goes on':
            await anyio.sleep_forever()

    return serve_('example-family', slow, kit=1)


async def killed(keep: Keep, start: datetime, service: Service) -> list[dict[str, Any]]:
    """The service started at `start` and killed while its task runs: what it wrote down until then is what is left.

    Gives what /health showed just before. A service in a test can only be stopped normally, so
    what the normal stop writes is undone.
    """
    async with up(keep, StandInClock(start), service) as web:
        shown = await health(web)
        left = (keep.data / 'tasks.json').read_bytes()
    (keep.data / 'tasks.json').write_bytes(left)
    return shown


async def test_a_run_cut_off_by_a_hard_stop_is_made_up_once_at_the_start(keep: Keep) -> None:
    ends: list[str] = []
    service = crawler(ends)
    await killed(keep, START, service)
    ends.append('works')

    clock = StandInClock(START + timedelta(minutes=5))
    async with up(keep, clock, service) as web:
        shown = row(await health(web), 'slow_crawl')
        await clock.advance(timedelta(minutes=2))
        assert runs_of('slow_crawl') == 2
    async with up(keep, clock, service):
        assert runs_of('slow_crawl') == 2

    assert shown == {
        'connector': 'slow',
        'task': 'slow_crawl',
        'every': 'daily 03:00',
        'member': None,
        'lastRun': at(START + timedelta(minutes=5)),
        'lastSuccess': at(START + timedelta(minutes=5)),
        'lastError': None,
        'failedInARow': 0,
        'lastSkipped': None,
    }


async def test_a_made_up_run_cut_off_by_a_hard_stop_too_failed_and_waits_for_its_next_time(
    keep: Keep, caplog: pytest.LogCaptureFixture
) -> None:
    service = crawler([])
    await killed(keep, START, service)
    made_up = row(await killed(keep, START + timedelta(minutes=5), service), 'slow_crawl')
    assert (runs_of('slow_crawl'), made_up['failedInARow'], made_up['lastError']) == (2, 0, None)

    clock = StandInClock(START + timedelta(minutes=10))
    async with up(keep, clock, service) as web:
        shown = row(await health(web), 'slow_crawl')
        await clock.advance(datetime(2026, 12, 19, 2, 59, tzinfo=ZONE) - clock.now())
        assert runs_of('slow_crawl') == 2
        await clock.advance(timedelta(minutes=1))
        assert runs_of('slow_crawl') == 3

    assert (shown['lastRun'], shown['lastSuccess'], shown['failedInARow'], shown['lastError']) == (
        at(START + timedelta(minutes=5)),
        None,
        1,
        {'at': at(START + timedelta(minutes=10)), 'error': 'the service was cut off during this run, twice in a row'},
    )
    assert caplog.messages.count('slow_crawl was cut off twice in a row, so it waits for its next time') == 1


async def test_a_failure_by_hard_stops_is_still_shown_and_not_counted_again_at_the_next_start(keep: Keep) -> None:
    service = crawler([])
    await killed(keep, START, service)
    await killed(keep, START + timedelta(minutes=5), service)

    async with up(keep, StandInClock(START + timedelta(minutes=10)), service) as web:
        before = await health(web)
    async with up(keep, StandInClock(START + timedelta(minutes=15)), service) as web:
        after = await health(web)

    assert (runs_of('slow_crawl'), after) == (2, before)


@pytest.mark.parametrize('end', ['works', 'fails', 'is cut off too'])
async def test_once_a_made_up_run_is_over_a_later_run_cut_off_is_made_up_again(keep: Keep, end: str) -> None:
    ends: list[str] = []
    service = crawler(ends)
    await killed(keep, START, service)
    if end == 'is cut off too':
        await killed(keep, START + timedelta(minutes=5), service)
    else:
        ends.append(end)
        async with up(keep, StandInClock(START + timedelta(minutes=5)), service):
            pass
    assert runs_of('slow_crawl') == 2

    night = datetime(2026, 12, 19, 3, 0, tzinfo=ZONE)
    await killed(keep, night, service)
    assert runs_of('slow_crawl') == 3
    async with up(keep, StandInClock(night + timedelta(minutes=5)), service):
        assert runs_of('slow_crawl') == 4


async def test_a_made_up_run_cut_off_by_a_normal_stop_runs_again_and_is_still_the_only_one(keep: Keep) -> None:
    service = crawler([])
    await killed(keep, START, service)
    async with up(keep, StandInClock(START + timedelta(minutes=5)), service):
        assert runs_of('slow_crawl') == 2

    await killed(keep, START + timedelta(minutes=10), service)
    assert runs_of('slow_crawl') == 3
    async with up(keep, StandInClock(START + timedelta(minutes=15)), service) as web:
        shown = row(await health(web), 'slow_crawl')

    assert (runs_of('slow_crawl'), shown['failedInARow']) == (3, 1)


async def test_a_run_cut_off_by_a_normal_stop_does_not_use_up_the_one_made_up_run(keep: Keep) -> None:
    service = crawler([])
    async with up(keep, StandInClock(START), service):
        pass
    await killed(keep, START + timedelta(minutes=5), service)
    async with up(keep, StandInClock(START + timedelta(minutes=10)), service) as web:
        shown = row(await health(web), 'slow_crawl')

    assert (runs_of('slow_crawl'), shown['failedInARow']) == (3, 0)


async def test_only_the_run_that_was_going_is_made_up_not_those_of_other_tasks_and_members(keep: Keep) -> None:
    slow = Connector('slow', 'A site that is slow for ben', for_='everyone', png=PNG, sign_in=bank.sign_in)

    @slow.every('daily 03:00')
    async def slow_crawl(caller: Caller) -> None:
        """Done at once for ann; for ben it goes on until the service stops."""
        RUNS.append(('slow_crawl', caller.member))
        if caller == BEN:
            await anyio.sleep_forever()

    service = serve_('example-family', news, slow, kit=1)
    for member in (ANN, BEN):
        async with running(service, caller=member, keep=keep) as web:
            await web.post('/connections/slow/sign-in', json={'values': {'username': 'ann-at-bank', 'password': 'pw'}})
    await killed(keep, START, service)
    assert sorted(RUNS, key=str) == [('news_refresh', None), ('slow_crawl', 'ann'), ('slow_crawl', 'ben')]
    RUNS.clear()

    async with up(keep, StandInClock(START + timedelta(minutes=5)), service):
        assert RUNS == [('slow_crawl', 'ben')]


async def test_what_an_older_kit_wrote_down_still_reads(keep: Keep) -> None:
    keep.data.mkdir()
    (keep.data / 'tasks.json').write_text(
        '[{"connector": "slow", "task": "slow_crawl", "member": null, "handled": "2026-12-18T10:00:00+01:00",'
        ' "lastRun": "2026-12-18T10:00:00+01:00", "lastSuccess": "2026-12-17T03:00:00+01:00",'
        ' "lastError": {"at": "2026-12-18T10:00:00+01:00", "error": "the site is down"}, "failedInARow": 1,'
        ' "lastSkipped": null}]'
    )

    service = crawler([])
    async with up(keep, StandInClock(START + timedelta(minutes=5)), service) as web:
        shown = row(await health(web), 'slow_crawl')

    assert RUNS == []
    assert (shown['lastRun'], shown['lastSuccess'], shown['failedInARow'], shown['lastError']) == (
        at(START),
        '2026-12-17T03:00:00+01:00',
        1,
        {'at': at(START), 'error': 'the site is down'},
    )

    # The first run cut off after that is made up for, as any other.
    night = datetime(2026, 12, 19, 3, 0, tzinfo=ZONE)
    await killed(keep, night, service)
    async with up(keep, StandInClock(night + timedelta(minutes=5)), service):
        assert runs_of('slow_crawl') == 2


# What /health shows.


async def test_health_after_a_success(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN)

    async with up(keep, clock) as web:
        rows = await health(web)

    assert rows == [
        {
            'connector': 'news',
            'task': 'news_refresh',
            'every': '30m',
            'member': None,
            'lastRun': '2026-12-18T10:00:00+01:00',
            'lastSuccess': '2026-12-18T10:00:00+01:00',
            'lastError': None,
            'failedInARow': 0,
            'lastSkipped': None,
        },
        {
            'connector': 'bank',
            'task': 'bank_fetch',
            'every': 'daily 03:00',
            'member': 'ann',
            'lastRun': '2026-12-18T10:00:00+01:00',
            'lastSuccess': '2026-12-18T10:00:00+01:00',
            'lastError': None,
            'failedInARow': 0,
            'lastSkipped': None,
        },
    ]


async def test_health_after_a_failure_says_what_went_wrong_in_words_and_never_a_secret(
    keep: Keep, clock: StandInClock
) -> None:
    # The username is inside the password, and sorts after it: the longest is taken out first.
    await sign_in(keep, ANN, username='zed', password='pw-zed-9')
    async with up(keep, clock):
        pass
    OUTSIDE['bank_down'] = True

    async with up(keep, clock) as web:
        await clock.advance(datetime(2026, 12, 19, 3, 0, tzinfo=ZONE) - START)
        shown = row(await health(web), 'bank_fetch', 'ann')

    assert shown == {
        'connector': 'bank',
        'task': 'bank_fetch',
        'every': 'daily 03:00',
        'member': 'ann',
        'lastRun': '2026-12-19T03:00:00+01:00',
        'lastSuccess': '2026-12-18T10:00:00+01:00',
        'lastError': {
            'at': '2026-12-19T03:00:00+01:00',
            'error': 'the bank turned away ••• with password ••• at noon',
        },
        'failedInARow': 1,
        'lastSkipped': None,
    }


async def test_an_unexpected_error_shows_only_its_kind_as_its_message_may_hold_a_secret(
    keep: Keep, clock: StandInClock, caplog: pytest.LogCaptureFixture
) -> None:
    await sign_in(keep, ANN, password='hunter2')
    OUTSIDE['bank_broken'] = True

    async with up(keep, clock) as web:
        shown = row(await health(web), 'bank_fetch', 'ann')

    assert shown['lastError'] == {'at': at(START), 'error': f'ConnectionError {IN_THE_LOG}'}
    assert 'bank_fetch for ann failed' in caplog.messages
    assert 'https://bank.example/login?user=ann-at-bank&pass=hunter2 answered 500' in caplog.text


async def test_an_error_in_words_is_cut_at_300_characters(keep: Keep, clock: StandInClock) -> None:
    long = Connector('long', 'A task that says much', for_='everyone', png=PNG)

    @long.every('1h')
    async def long_run() -> None:
        """Fails, at length."""
        raise TaskFailed('x' * 299 + 'yz')

    async with up(keep, clock, serve_('example-family', long, kit=1)) as web:
        assert row(await health(web), 'long_run')['lastError'] == {'at': at(START), 'error': 'x' * 299 + 'y'}


async def test_an_entry_of_a_list_is_never_in_an_error(keep: Keep, clock: StandInClock) -> None:
    feeds = Connector(
        'feeds',
        'News feeds you follow by link',
        for_='everyone',
        png=PNG,
        lists=[Entries('feeds', 'Feeds', 'Feeds you follow', value='Link', secret=True)],
    )

    @feeds.every('1h')
    async def feeds_fetch(sign_in: SignIn) -> None:
        """The feed with a token in its link refuses."""
        [entry] = sign_in.entries('feeds')
        raise SignInRefused(f'{entry.value} said no')

    service = serve_('example-family', feeds, kit=1)
    async with running(service, caller=BEN, keep=keep) as web:
        added = await web.post(
            '/connections/feeds/lists/feeds/entries', json={'name': 'Work', 'value': 'https://feeds.example/t0k3n'}
        )
        assert added.status_code == 200

    async with up(keep, clock, service) as web:
        assert row(await health(web), 'feeds_fetch', 'ben')['lastError'] == {'at': at(START), 'error': '••• said no'}

    assert 'stopped' not in keep.entry('ben', 'feeds')  # there is no sign-in to stop


async def test_health_counts_the_failed_runs_in_a_row_until_one_succeeds(keep: Keep, clock: StandInClock) -> None:
    OUTSIDE['news_down'] = True

    async with up(keep, clock) as web:
        await clock.advance(timedelta(minutes=30))
        failed = row(await health(web), 'news_refresh')
        OUTSIDE['news_down'] = False
        await clock.advance(timedelta(minutes=30))
        worked = row(await health(web), 'news_refresh')

    assert (failed['failedInARow'], failed['lastSuccess'], failed['lastError']) == (
        2,
        None,
        {'at': at(START + timedelta(minutes=30)), 'error': f'ConnectionError {IN_THE_LOG}'},
    )
    assert (worked['failedInARow'], worked['lastSuccess'], worked['lastError']) == (
        0,
        at(START + timedelta(hours=1)),
        failed['lastError'],
    )


async def test_health_keeps_what_it_showed_across_a_restart(keep: Keep) -> None:
    new_york = ZoneInfo('America/New_York')
    start = datetime(2026, 12, 18, 4, 0, tzinfo=new_york)
    gate = anyio.Event()
    slow = Connector('slow', 'A task that takes long', for_='everyone', png=PNG)

    @slow.every('30m')
    async def slow_crawl() -> None:
        """Waits for the test to let it finish."""
        await gate.wait()

    service = serve_('example-family', news, slow, kit=1)
    OUTSIDE['news_down'] = True
    clock = StandInClock(start)
    async with up(keep, clock, service) as web:
        await clock.advance(timedelta(minutes=30))
        gate.set()
        await clock.advance()
        before = await health(web)

    async with up(keep, StandInClock(start + timedelta(minutes=35)), service) as web:
        after = await health(web)

    assert after == before
    assert [(shown['lastRun'], shown['lastError'], shown['failedInARow'], shown['lastSkipped']) for shown in after] == [
        (
            '2026-12-18T04:30:00-05:00',
            {'at': '2026-12-18T04:30:00-05:00', 'error': f'ConnectionError {IN_THE_LOG}'},
            2,
            None,
        ),
        ('2026-12-18T04:00:00-05:00', None, 0, '2026-12-18T04:30:00-05:00'),
    ]


async def test_nothing_is_written_down_in_a_minute_when_nothing_ran(keep: Keep, clock: StandInClock) -> None:
    async with up(keep, clock):
        written = (keep.data / 'tasks.json').stat().st_ino
        await clock.advance(timedelta(minutes=1))

        assert (keep.data / 'tasks.json').stat().st_ino == written


async def test_an_error_without_words_is_named_by_its_kind_too(keep: Keep, clock: StandInClock) -> None:
    broken = Connector('broken', 'A task that breaks', for_='everyone', png=PNG)

    @broken.every('1h')
    async def broken_run() -> None:
        """Fails without saying why."""
        raise RuntimeError

    async with up(keep, clock, serve_('example-family', broken, kit=1)) as web:
        assert row(await health(web), 'broken_run')['lastError'] == {
            'at': at(START),
            'error': f'RuntimeError {IN_THE_LOG}',
        }


async def test_the_bank_refusing_the_sign_in_stops_the_members_connection(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN, password='old-password')
    OUTSIDE['refused'] = {'old-password'}

    async with up(keep, clock) as web:
        await clock.advance(timedelta(days=1))
        shown = row(await health(web), 'bank_fetch', 'ann')

    assert (shown['lastError'], shown['failedInARow']) == (
        {'at': at(START), 'error': 'the bank no longer accepts that password'},
        1,
    )
    assert runs_of('bank_fetch', 'ann') == 1
    seen = await looks(keep, ANN)
    assert (seen['state'], seen['stopped']['reason']) == ('stopped', 'the bank no longer accepts that password')


async def test_a_task_that_refuses_a_sign_in_its_connector_does_not_have_is_an_error(
    keep: Keep, clock: StandInClock
) -> None:
    odd = Connector('odd', 'A task that says a sign-in was refused', for_='everyone', png=PNG)

    @odd.every('1h')
    async def odd_run() -> None:
        """There is no sign-in to refuse."""
        raise SignInRefused('refused')

    async with up(keep, clock, serve_('example-family', odd, kit=1)) as web:
        assert row(await health(web), 'odd_run')['lastError'] == {'at': at(START), 'error': 'refused'}


async def test_a_changed_key_stops_the_member_tasks_and_says_so_on_the_server_alone(
    keep: Keep, clock: StandInClock, caplog: pytest.LogCaptureFixture
) -> None:
    await sign_in(keep, ANN)
    other = Keep(keep.data, Fernet.generate_key())

    with caplog.at_level(logging.ERROR, logger='marcel_kit'):
        async with up(other, clock):
            pass

    assert (runs_of('news_refresh'), runs_of('bank_fetch', 'ann')) == (1, 0)
    assert hashlib.sha256(b'ann').hexdigest() in caplog.text


async def test_a_family_setting_the_key_cannot_open_stops_that_connectors_tasks_alone(
    keep: Keep, clock: StandInClock, caplog: pytest.LogCaptureFixture
) -> None:
    await sign_in(keep, ANN)
    Keep(keep.data, Fernet.generate_key()).put(None, 'bank', {'branch': 'Gent'})

    async with up(keep, clock):
        await clock.advance(timedelta(minutes=30))

    assert (runs_of('news_refresh'), runs_of('bank_fetch', 'ann')) == (2, 0)
    assert 'sign-ins/family cannot be read' in caplog.text


async def test_a_service_that_cannot_write_down_its_tasks_keeps_running_them(
    keep: Keep, clock: StandInClock, caplog: pytest.LogCaptureFixture
) -> None:
    async with up(keep, clock) as web:
        (keep.data / 'tasks.json').unlink()
        (keep.data / 'tasks.json').mkdir()  # a folder where the file should be: every write fails
        await clock.advance(timedelta(minutes=30))
        shown = row(await health(web), 'news_refresh')

    assert (runs_of('news_refresh'), shown['lastSuccess']) == (2, at(START + timedelta(minutes=30)))
    assert f'could not write down how the tasks went, in {keep.data}' in caplog.messages
    assert sorted(path.name for path in keep.data.iterdir()) == ['connectors', 'tasks.json']


# The data folder.


def test_a_folder_keeps_json_under_a_plain_name(tmp_path: Path) -> None:
    folder = Folder(tmp_path)

    assert folder.read('headlines.json') is None
    folder.write('headlines.json', {'fetched': 1})
    folder.write('headlines.json', {'fetched': 2})

    assert folder.read('headlines.json') == {'fetched': 2}
    assert sorted(path.name for path in folder.path.iterdir()) == ['headlines.json']


def test_a_folder_that_was_removed_is_not_made_again_by_a_write(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Folder(tmp_path / 'removed').write('headlines.json', {})

    assert not (tmp_path / 'removed').exists()


@pytest.mark.parametrize('name', ['../escape.json', 'sub/file.json', '.hidden', '', 'a\x00b'])
def test_a_folder_refuses_a_name_that_is_not_a_plain_file_name(tmp_path: Path, name: str) -> None:
    folder = Folder(tmp_path)

    with pytest.raises(ValueError, match='a plain file name'):
        folder.write(name, {})
    with pytest.raises(ValueError, match='a plain file name'):
        folder.read(name)


async def test_the_service_writes_down_whom_it_met_once_and_on_a_tool_call_too(keep: Keep) -> None:
    met = keep.data / 'sign-ins' / hashlib.sha256(b'ben').hexdigest()
    await call(keep, BEN, 'news_headlines')
    written = met.stat().st_ino
    await looks(keep, BEN)

    assert keep.met() == [BEN]
    assert met.stat().st_ino == written
    assert (keep.data / 'sign-ins').stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize(
    ('method', 'path'),
    [
        ('GET', '/connections'),
        ('POST', '/connections/bank/sign-in'),
        ('POST', '/connections/bank/switch-off'),
        ('POST', '/connections/bank/lists/cards/entries'),
        ('POST', '/connections/bank/lists/cards/entries/1f0c9a2b7d3e/rename'),
        ('POST', '/connections/bank/lists/cards/entries/1f0c9a2b7d3e/remove'),
    ],
)
async def test_every_connection_screen_writes_down_whom_the_service_met(keep: Keep, method: str, path: str) -> None:
    """Even a request that is refused: the door let the member in, so their tasks may run for them."""
    async with running(SERVICE, caller=BEN, keep=keep) as web:
        await web.request(method, path, json={})

    assert keep.met() == [BEN]


async def test_a_members_folder_is_theirs_alone_on_the_server(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN)
    async with up(keep, clock):
        pass

    [member] = (keep.data / 'connectors' / 'bank').iterdir()
    assert member.name == hashlib.sha256(b'ann').hexdigest()
    assert member.stat().st_mode & 0o777 == 0o700
    assert [file.stat().st_mode & 0o777 for file in member.iterdir()] == [0o600]


# Declaring a task.


def refusal(declare: Callable[[], Any]) -> str:
    with pytest.raises(DeclarationError) as refused:
        declare()
    return str(refused.value)


@pytest.mark.parametrize('every', ['30', '0m', '30s', '1d', 'daily 3:00', 'daily 24:00', 'daily 03:60', 'weekly', ''])
def test_a_task_on_a_clock_the_kit_does_not_know_is_refused(every: str) -> None:
    connector = Connector('news', 'The news', for_='everyone', png=PNG)

    def news_refresh() -> None:
        """Fetch."""

    assert refusal(lambda: connector.every(every)(news_refresh)) == (
        f"news.news_refresh: every={every!r} must be minutes or hours such as '30m' or '2h', "
        "or a time of day on the family's clock such as 'daily 03:00'"
    )


@pytest.mark.parametrize('every', ['1m', '30m', '2h', 'daily 00:00', 'daily 23:59'])
def test_a_task_on_a_clock_the_kit_knows_is_declared(every: str) -> None:
    connector = Connector('news', 'The news', for_='everyone', png=PNG)

    @connector.every(every)
    def news_refresh() -> None:
        """Fetch."""

    [task] = connector.tasks
    assert (task.name, task.every.text) == ('news_refresh', every)


def test_a_task_takes_only_what_the_kit_hands_it() -> None:
    connector = Connector('news', 'The news', for_='everyone', png=PNG)

    def news_refresh(topic: str, folder: Folder) -> None:
        """Fetch."""

    assert refusal(lambda: connector.every('1h')(news_refresh)) == (
        'news.news_refresh: a task takes only what the kit hands it (Caller, SignIn, Folder, its client), '
        'and topic is none of these'
    )


@pytest.mark.parametrize('takes', [Caller, SignIn])
def test_a_family_task_has_no_caller_and_no_sign_in(takes: type) -> None:
    connector = Connector('news', 'The news', for_='everyone', png=PNG)

    def news_refresh(handed: Any) -> None:
        """Fetch."""

    news_refresh.__annotations__['handed'] = takes
    assert refusal(lambda: connector.every('1h')(news_refresh)) == (
        "news.news_refresh: connector 'news' has no sign-in and no list, so its task runs once for the family "
        'and is handed no Caller and no SignIn'
    )


def test_a_task_is_named_after_its_connector_and_once() -> None:
    connector = Connector('news', 'The news', for_='everyone', png=PNG)

    def refresh() -> None:
        """Fetch."""

    def news_refresh() -> None:
        """Fetch."""

    assert refusal(lambda: connector.every('1h')(refresh)) == (
        "news.refresh: task name 'refresh' must be news_<verb>: lowercase letters, digits and _"
    )
    connector.every('1h')(news_refresh)
    assert refusal(lambda: connector.every('2h')(news_refresh)) == (
        "news.news_refresh: connector 'news' already has a task named 'news_refresh'"
    )


async def test_the_ai_is_never_asked_for_a_tools_folder(keep: Keep, clock: StandInClock) -> None:
    async with connect(SERVICE, keep=keep) as client:
        [tool] = [tool for tool in await client.list_tools() if tool.name == 'news_headlines']

    assert tool.input_schema.get('properties', {}) == {}


# The family's clock, as the service's settings say.


def test_the_familys_clock_is_in_the_familys_time_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(TIME_ZONE, 'Europe/Brussels')

    assert family_clock().now().tzinfo == ZoneInfo('Europe/Brussels')


@pytest.mark.parametrize('zone', [None, ''])
def test_the_familys_clock_is_utc_when_not_set(monkeypatch: pytest.MonkeyPatch, zone: str | None) -> None:
    monkeypatch.delenv(TIME_ZONE, raising=False)
    if zone is not None:
        monkeypatch.setenv(TIME_ZONE, zone)

    assert family_clock().zone == ZoneInfo('UTC')


@pytest.mark.parametrize('zone', ['Mars/Olympus', ' ', '../etc'])
def test_a_time_zone_the_kit_does_not_know_stops_the_start(monkeypatch: pytest.MonkeyPatch, zone: str) -> None:
    monkeypatch.setenv(TIME_ZONE, zone)

    with pytest.raises(ValueError, match='MARCEL_KIT_TIMEZONE must be a time zone name such as Europe/Brussels'):
        family_clock()


async def test_the_familys_clock_sleeps_for_real() -> None:
    with anyio.fail_after(1):
        await family_clock().sleep(0)


async def test_an_interval_counts_real_minutes_when_the_clocks_go_back(keep: Keep) -> None:
    before = datetime(2025, 10, 26, 2, 45, tzinfo=ZONE)  # summer time; at 03:00 it is 02:00 again
    clock = StandInClock(before)

    async with up(keep, clock, serve_('example-family', news, kit=1)):
        await clock.advance(timedelta(minutes=30))
        assert runs_of('news_refresh') == 2

    assert clock.now().astimezone(UTC) == before.astimezone(UTC) + timedelta(minutes=30)
    assert clock.now().isoformat() == '2025-10-26T02:15:00+01:00'


async def test_a_stand_in_clock_wakes_each_sleeper_at_its_time_and_no_sooner() -> None:
    clock = StandInClock(START)
    woke: list[tuple[str, datetime]] = []

    async def sleeper(name: str, seconds: float) -> None:
        await clock.sleep(seconds)
        woke.append((name, clock.now()))

    with anyio.fail_after(5):
        async with anyio.create_task_group() as group:
            group.start_soon(sleeper, 'later', 90)
            group.start_soon(sleeper, 'sooner', 60)
            await clock.advance(timedelta(seconds=59))
            assert (woke, clock.now()) == ([], START + timedelta(seconds=59))
            await clock.advance(timedelta(seconds=40))

    assert woke == [('sooner', START + timedelta(seconds=60)), ('later', START + timedelta(seconds=90))]
    assert clock.now() == START + timedelta(seconds=99)


def test_a_stand_in_clock_starts_in_the_familys_time_zone() -> None:
    with pytest.raises(ValueError) as refused:
        StandInClock(datetime(2026, 12, 18, 10, 0))

    assert str(refused.value) == (
        "a stand-in clock starts at a time in the family's time zone, such as tzinfo=ZoneInfo(...)"
    )


async def test_a_stand_in_clock_says_so_when_something_sleeps_for_no_time_over_and_over() -> None:
    clock = StandInClock(START)

    async def spinning() -> None:
        while True:
            await clock.sleep(0)

    with anyio.fail_after(10), pytest.raises(ExceptionGroup) as stuck:
        async with anyio.create_task_group() as group:
            group.start_soon(spinning)
            await clock.advance(timedelta(minutes=1))

    [error] = stuck.value.exceptions
    assert str(error) == 'something sleeps for no time over and over: the clock cannot move on'


async def test_a_stand_in_clock_lets_a_sleeper_wake_a_thousand_times_at_one_moment() -> None:
    clock = StandInClock(START)
    done: list[datetime] = []

    async def busy() -> None:
        for _ in range(2):  # at the start, then once the time moved on
            for _ in range(1000):
                await clock.sleep(0)
            await clock.sleep(60)
        done.append(clock.now())

    with anyio.fail_after(30):
        async with anyio.create_task_group() as group:
            group.start_soon(busy)
            await clock.advance(timedelta(minutes=3))

    assert done == [START + timedelta(minutes=2)]


async def test_a_stand_in_clock_says_so_when_a_worker_thread_never_finishes() -> None:
    clock = StandInClock(START)
    stuck = threading.Event()

    try:
        with anyio.fail_after(30), pytest.raises(ExceptionGroup) as waited:
            async with anyio.create_task_group() as group:
                group.start_soon(functools.partial(anyio.to_thread.run_sync, stuck.wait, abandon_on_cancel=True))
                await clock.advance()
    finally:
        stuck.set()

    [error] = waited.value.exceptions
    assert str(error) == 'a worker thread is still going after 10 seconds: the clock cannot move on'


@pytest.mark.parametrize('keeps', ['a task', 'a tool that takes a folder'])
def test_a_service_that_keeps_data_needs_its_data_folder(monkeypatch: pytest.MonkeyPatch, keeps: str) -> None:
    monkeypatch.delenv('MARCEL_KIT_DATA', raising=False)
    weather = Connector('weather', 'The weather', for_='everyone', png=PNG)
    if keeps == 'a task':

        @weather.every('1h')
        def weather_fetch() -> None:
            """Fetches."""

    else:

        @weather.tool(read_only=True, summary='I read the weather')
        def weather_read(folder: Folder) -> Headlines:
            """Reads."""
            return {'fetched': 0}

    with pytest.raises(ValueError, match='MARCEL_KIT_DATA'):
        serve_('example-family', weather, kit=1).app()


def test_a_service_with_a_task_starts_on_the_familys_clock_from_its_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv('MARCEL_KIT_DATA', str(tmp_path))
    monkeypatch.setenv('MARCEL_KIT_SECRET_KEY', Fernet.generate_key().decode())
    monkeypatch.setenv(TIME_ZONE, 'Mars/Olympus')

    with pytest.raises(ValueError, match=TIME_ZONE):
        serve_('example-family', news, kit=1).app()


# A sign-in that changes while a run or a tool is still going on the old one (MAR-204).


class Checked(TypedDict):
    checked: int


def slow_bank(name: str) -> Connector:
    """A bank with the bank's sign-in, whose tasks and tools the test makes wait."""
    return Connector(name, 'A bank that answers slowly', for_='everyone', png=PNG, sign_in=bank.sign_in)


async def test_a_run_on_older_values_that_is_refused_leaves_the_newer_sign_in_on(
    keep: Keep, clock: StandInClock
) -> None:
    gate = anyio.Event()
    slow = slow_bank('slow')

    @slow.every('1h')
    async def slow_fetch(sign_in: SignIn) -> None:
        """Waits at the bank, then is refused on the old password."""
        await gate.wait()
        if sign_in['password'] == 'old-password':
            raise SignInRefused('the bank no longer accepts that password')

    service = serve_('example-family', slow, kit=1)
    async with running(service, caller=ANN, keep=keep) as web:
        await web.post(
            '/connections/slow/sign-in', json={'values': {'username': 'ann-at-bank', 'password': 'old-password'}}
        )

    async with up(keep, clock, service) as web:
        async with running(service, caller=ANN, keep=keep) as app:
            await app.post(
                '/connections/slow/sign-in', json={'values': {'username': 'ann-at-bank', 'password': 'new-password'}}
            )
        gate.set()
        await clock.advance()
        shown = row(await health(web), 'slow_fetch', 'ann')

    assert shown['lastError']['error'] == 'the bank no longer accepts that password'
    assert keep.entry(ANN.member, 'slow')['values'] == {'username': 'ann-at-bank', 'password': 'new-password'}
    assert 'stopped' not in keep.entry(ANN.member, 'slow')


async def test_a_tool_refused_on_older_values_leaves_the_newer_sign_in_on(keep: Keep) -> None:
    started, gate = anyio.Event(), anyio.Event()
    slow = slow_bank('slow')

    @slow.tool(read_only=True, summary='I check the sign-in', open_world=False)
    async def slow_check(sign_in: SignIn) -> Checked:
        """Checks the sign-in at the bank."""
        started.set()
        await gate.wait()
        if sign_in['password'] == 'old-password':
            raise SignInRefused('the bank no longer accepts that password')
        return {'checked': 1}

    service = serve_('example-family', slow, kit=1)
    async with running(service, caller=ANN, keep=keep) as web:
        await web.post(
            '/connections/slow/sign-in', json={'values': {'username': 'ann-at-bank', 'password': 'old-password'}}
        )
    answers: list[Any] = []

    async def check() -> None:
        async with connect(service, caller=ANN, keep=keep) as client:
            answers.append(await client.call_tool('slow_check', {}, raise_on_error=False))

    async with anyio.create_task_group() as group:
        group.start_soon(check)
        await started.wait()
        async with running(service, caller=ANN, keep=keep) as app:
            await app.post(
                '/connections/slow/sign-in', json={'values': {'username': 'ann-at-bank', 'password': 'new-password'}}
            )
        gate.set()

    [answer] = answers
    assert answer.is_error
    assert [part.text for part in answer.content] == [
        'Slow refused the sign-in this call used, and ann has signed in again since. Nothing was done.'
    ]
    assert keep.entry(ANN.member, 'slow')['values'] == {'username': 'ann-at-bank', 'password': 'new-password'}
    assert 'stopped' not in keep.entry(ANN.member, 'slow')


async def test_after_switching_off_a_refused_run_leaves_nothing_behind(keep: Keep, clock: StandInClock) -> None:
    gate = anyio.Event()
    slow = slow_bank('slow')

    @slow.every('1h')
    async def slow_fetch(sign_in: SignIn) -> None:
        """Waits at the bank, then is refused on the old password."""
        await gate.wait()
        if sign_in['password'] == 'old-password':
            raise SignInRefused('the bank no longer accepts that password')

    service = serve_('example-family', slow, kit=1)
    async with running(service, caller=ANN, keep=keep) as web:
        await web.post(
            '/connections/slow/sign-in', json={'values': {'username': 'ann-at-bank', 'password': 'old-password'}}
        )

    async with up(keep, clock, service):
        async with running(service, caller=ANN, keep=keep) as app:
            await app.post('/connections/slow/switch-off', json={})
        gate.set()
        await clock.advance()

    assert keep.entry(ANN.member, 'slow') == {}
    assert not (keep.data / 'connectors' / 'slow' / hashlib.sha256(b'ann').hexdigest()).exists()


@pytest.mark.parametrize(('unreadable', 'other'), [('ann', 'ben'), ('ben', 'ann')])
async def test_one_unreadable_member_file_does_not_stop_the_others_tasks(
    keep: Keep, clock: StandInClock, caplog: pytest.LogCaptureFixture, unreadable: str, other: str
) -> None:
    await sign_in(keep, ANN)
    await sign_in(keep, BEN)
    broken = keep.folder / hashlib.sha256(unreadable.encode()).hexdigest()
    broken.write_bytes(b'')  # what a power cut can leave behind

    with caplog.at_level(logging.ERROR, logger='marcel_kit'):
        async with up(keep, clock):
            pass

    assert (runs_of('news_refresh'), runs_of('bank_fetch', other), runs_of('bank_fetch', unreadable)) == (1, 1, 0)
    assert str(broken) in caplog.text
    assert broken.read_bytes() == b''


async def test_a_file_that_is_no_members_does_not_stop_the_members_tasks(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN)
    # What a Mac leaves in a folder it looked into. Its name comes before every member's.
    (keep.folder / '.DS_Store').write_bytes(b'')

    async with up(keep, clock):
        pass

    assert runs_of('bank_fetch', 'ann') == 1


async def test_a_changed_key_is_noticed_and_overwrites_no_kept_file(keep: Keep, clock: StandInClock) -> None:
    await sign_in(keep, ANN)
    before = {path.name: path.read_bytes() for path in keep.folder.iterdir()}
    other = Keep(keep.data, Fernet.generate_key())

    async with up(other, clock):
        await clock.advance(timedelta(days=1))
    answer = await call(other, ANN, 'bank_transactions')

    assert 'key changed' in str(answer)
    assert {path.name: path.read_bytes() for path in keep.folder.iterdir()} == before


def test_a_kept_file_is_on_the_disk_before_it_replaces_the_old(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, 'fsync', lambda descriptor: (order.append('fsync'), real_fsync(descriptor)))
    monkeypatch.setattr(os, 'replace', lambda source, target: (order.append('replace'), real_replace(source, target)))

    Folder(tmp_path).write('headlines.json', {'fetched': 1})

    assert order == ['fsync', 'replace']
