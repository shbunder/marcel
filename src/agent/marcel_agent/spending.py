"""What each member has spent, kept in the data folder so a restart does not reset a daily limit (BE-4).

The model library counts spending through a store it is handed; its own store keeps the counts in
memory only. This one keeps them in a small SQLite file. A count stops counting when its window ends
(the library gives each count how long it may be kept), and a reply the library presents twice is
counted once, as the library's own store does.
"""

import sqlite3
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from pydantic_ai_harness.spend_limits import SpendEntry, Spent

REMEMBER_A_REPLY = timedelta(hours=1)
"""How long a counted reply is recognised if it is presented again: the library's own default."""

_TABLES = """
create table if not exists spent (
    key text primary key, usd text not null, tokens integer not null, requests integer not null,
    unpriced integer not null, ends real
);
create table if not exists counted (
    key text not null, reply text not null, ends real not null, primary key (key, reply)
);
"""
_FORGET_ENDED_COUNTS = 'delete from spent where ends <= ?'
_FORGET_ENDED_REPLIES = 'delete from counted where ends <= ?'
_READ = 'select usd, tokens, requests, unpriced from spent where key = ?'
_CLAIM_REPLY = 'insert or ignore into counted values (?, ?, ?)'
_WRITE = 'insert or replace into spent values (?, ?, ?, ?, ?, ?)'


class SqliteSpendStore:
    """The library's spending store (`BatchSpendStore`), in one SQLite file."""

    def __init__(self, path: Path, *, now: Callable[[], float] = time.time) -> None:
        """`now`: the time in seconds, as `time.time` gives it."""
        self._path = path
        self._now = now
        self._lock = threading.Lock()
        with self._open() as db:
            db.executescript(_TABLES)

    def _open(self) -> closing[sqlite3.Connection]:
        return closing(sqlite3.connect(self._path))

    async def get_many(self, keys: Sequence[str]) -> Mapping[str, Spent]:
        with self._lock, self._open() as db, db:
            _forget_what_ended(db, self._now())
            return {key: _spent(db, key) for key in keys}

    async def add_many(self, entries: Sequence[SpendEntry]) -> Mapping[str, Spent]:
        """All of a reply's counts in one write: a failure part-way leaves none of them changed."""
        with self._lock, self._open() as db, db:
            now = self._now()
            _forget_what_ended(db, now)
            return {entry.key: _add(db, entry, now) for entry in entries}


def _forget_what_ended(db: sqlite3.Connection, now: float) -> None:
    db.execute(_FORGET_ENDED_COUNTS, (now,))
    db.execute(_FORGET_ENDED_REPLIES, (now,))


def _spent(db: sqlite3.Connection, key: str) -> Spent:
    row = db.execute(_READ, (key,)).fetchone()
    if row is None:
        return Spent()
    usd, tokens, requests, unpriced = row
    return Spent(usd=Decimal(usd), tokens=tokens, requests=requests, unpriced_requests=unpriced)


def _add(db: sqlite3.Connection, entry: SpendEntry, now: float) -> Spent:
    so_far = _spent(db, entry.key)
    if entry.token is not None:
        remembered = REMEMBER_A_REPLY if entry.ttl is None else min(REMEMBER_A_REPLY, entry.ttl)
        claimed = db.execute(_CLAIM_REPLY, (entry.key, entry.token, now + remembered.total_seconds()))
        if claimed.rowcount == 0:
            return so_far
    total = Spent(
        usd=so_far.usd + entry.usd,
        tokens=so_far.tokens + entry.tokens,
        requests=so_far.requests + entry.requests,
        unpriced_requests=so_far.unpriced_requests + entry.unpriced,
    )
    ends = None if entry.ttl is None else now + entry.ttl.total_seconds()
    db.execute(_WRITE, (entry.key, str(total.usd), total.tokens, total.requests, total.unpriced_requests, ends))
    return total
