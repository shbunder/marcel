"""BE-4: what a member spent is kept in the data folder, as the model library counts it.

The library calls the store with `add_many` and `get_many`; these tests do the same.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic_ai_harness.spend_limits import SpendEntry, Spent

from marcel_agent.spending import SqliteSpendStore

DAY = timedelta(days=1)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)

    def __call__(self) -> float:
        return self.now.timestamp()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> SqliteSpendStore:
    return SqliteSpendStore(tmp_path / 'spending.sqlite', now=clock)


def entry(usd: str = '0.25', *, key: str = 'ann', ttl: timedelta | None = DAY, token: str | None = None) -> SpendEntry:
    return SpendEntry(key=key, usd=Decimal(usd), tokens=7, requests=2, unpriced=1, ttl=ttl, token=token)


@pytest.mark.anyio
async def test_what_was_spent_is_read_back_by_a_new_store_on_the_same_file(
    store: SqliteSpendStore, tmp_path: Path, clock: Clock
) -> None:
    await store.add_many([entry()])

    again = SqliteSpendStore(tmp_path / 'spending.sqlite', now=clock)

    assert await again.get_many(['ann', 'ben']) == {
        'ann': Spent(usd=Decimal('0.25'), tokens=7, requests=2, unpriced_requests=1),
        'ben': Spent(),
    }


@pytest.mark.anyio
async def test_each_reply_adds_to_what_was_spent(store: SqliteSpendStore) -> None:
    await store.add_many([entry('0.25')])

    total = await store.add_many([entry('0.50'), entry('-0.05', key='ben')])

    assert total == {
        'ann': Spent(usd=Decimal('0.75'), tokens=14, requests=4, unpriced_requests=2),
        'ben': Spent(usd=Decimal('-0.05'), tokens=7, requests=2, unpriced_requests=1),
    }


@pytest.mark.anyio
async def test_two_counts_for_one_window_in_one_reply_both_count(store: SqliteSpendStore) -> None:
    total = await store.add_many([entry('0.25'), entry('0.50')])

    assert total == {'ann': Spent(usd=Decimal('0.75'), tokens=14, requests=4, unpriced_requests=2)}


@pytest.mark.anyio
async def test_a_count_stops_counting_when_its_window_ends(store: SqliteSpendStore, clock: Clock) -> None:
    await store.add_many([entry('0.25')])

    clock.now += DAY - timedelta(seconds=1)
    assert (await store.get_many(['ann']))['ann'].usd == Decimal('0.25')

    clock.now += timedelta(seconds=1)
    assert await store.get_many(['ann']) == {'ann': Spent()}
    assert (await store.add_many([entry('0.10')]))['ann'].usd == Decimal('0.10')


@pytest.mark.anyio
async def test_a_count_without_an_end_is_kept(store: SqliteSpendStore, clock: Clock) -> None:
    await store.add_many([entry('0.25', ttl=None)])

    clock.now += 1000 * DAY

    assert (await store.get_many(['ann']))['ann'].usd == Decimal('0.25')


@pytest.mark.anyio
async def test_a_reply_presented_twice_is_counted_once_per_window(store: SqliteSpendStore) -> None:
    await store.add_many([entry('0.25', token='reply-1')])

    total = await store.add_many([entry('0.25', token='reply-1'), entry('0.25', key='ben', token='reply-1')])

    assert {key: spent.usd for key, spent in total.items()} == {'ann': Decimal('0.25'), 'ben': Decimal('0.25')}
    assert (await store.add_many([entry('0.25', token='reply-2')]))['ann'].usd == Decimal('0.50')


@pytest.mark.anyio
async def test_a_reply_to_a_count_without_an_end_is_also_counted_once(store: SqliteSpendStore) -> None:
    await store.add_many([entry('0.25', ttl=None, token='reply-1')])

    assert (await store.add_many([entry('0.25', ttl=None, token='reply-1')]))['ann'].usd == Decimal('0.25')


@pytest.mark.anyio
async def test_a_reply_without_a_name_is_counted_each_time(store: SqliteSpendStore) -> None:
    await store.add_many([entry('0.25')])

    assert (await store.add_many([entry('0.25')]))['ann'].usd == Decimal('0.50')


@pytest.mark.anyio
async def test_a_reply_is_recognised_for_an_hour(store: SqliteSpendStore, clock: Clock) -> None:
    await store.add_many([entry('0.25', token='reply-1')])

    clock.now += timedelta(minutes=59)
    assert (await store.add_many([entry('0.25', token='reply-1')]))['ann'].usd == Decimal('0.25')

    clock.now += timedelta(minutes=1)
    assert (await store.add_many([entry('0.25', token='reply-1')]))['ann'].usd == Decimal('0.50')


@pytest.mark.anyio
async def test_a_reply_is_not_recognised_after_its_window_ended(store: SqliteSpendStore, clock: Clock) -> None:
    """Else a replay into the new window would read as nothing spent."""
    short = timedelta(minutes=10)
    await store.add_many([entry('0.25', ttl=short, token='reply-1')])

    clock.now += short

    assert (await store.add_many([entry('0.25', ttl=short, token='reply-1')]))['ann'].usd == Decimal('0.25')
