"""MAR-161: the number of each change to the messages a member's app is shown (ADR-026, points 5 and 7).

The model library's store has no order a phone can ask after: its entries link to the entry before them, and
nothing keeps what left a conversation's history when a branch replaced it. So Marcel keeps its own log, in the
member's own database beside the conversation (`view_changes`): one row for each entry that came into the
conversation's history (`add`) and each that left it (`remove`). A row's number comes from SQLite's AUTOINCREMENT,
so it only goes up for the member, also after a row is gone.

The log is caught up when it is read, not when a save happens: the entries of the conversation's current history
are compared with those the log holds as in view, and the difference is written, in one transaction. So nothing
is written inside the library's own save, and a change a crash cut off is written at the next read.

A phone says the number it has and the entry that number put into its copy. That fits only when the log's row for
that number is that same entry. The log is append-only, so a restore from an older backup gives it a prefix of
the old one: a number the server no longer has does not fit, and neither does one whose row now holds another
entry, once the server has said more since the restore. Either way the phone drops its copy and fills it again.
"""

import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

T = TypeVar('T')

_SCHEMA = (
    'CREATE TABLE IF NOT EXISTS view_changes ('
    '  number INTEGER PRIMARY KEY AUTOINCREMENT,'
    "  op TEXT NOT NULL CHECK (op IN ('add', 'remove')),"
    '  entry TEXT NOT NULL)',
    # The entries the log holds as in view. Its rowid is the order they came in.
    'CREATE TABLE IF NOT EXISTS view_entries (entry TEXT PRIMARY KEY)',
)

# The entries of a member's main conversation, from its head back to the first, oldest first. Read from the
# library's own tables in the member's database.
_CHAIN = """
WITH RECURSIVE chain (id, parent_id, depth) AS (
    SELECT id, parent_id, 0 FROM conversation_entries
    WHERE id = (SELECT head_id FROM conversation_records WHERE conversation_id = ? AND scope = ?)
    UNION ALL
    SELECT e.id, e.parent_id, chain.depth + 1
    FROM conversation_entries e JOIN chain ON e.id = chain.parent_id
)
SELECT id FROM chain ORDER BY depth DESC
"""

# The SQL the log runs, each text on a line of its own, so the statements that run it stay open to planted bugs
# (MAR-161).
_LATEST = 'SELECT number, op, entry FROM view_changes ORDER BY number DESC LIMIT 1'
_SINCE = 'SELECT number, op, entry FROM view_changes WHERE number > ? ORDER BY number'
_IS_THE_SAME = 'SELECT 1 FROM view_changes WHERE number = ? AND entry = ?'
_IN_VIEW = 'SELECT entry FROM view_entries ORDER BY rowid'
_BEGIN = 'BEGIN IMMEDIATE'
_ADD_CHANGE = 'INSERT INTO view_changes (op, entry) VALUES (?, ?)'
_ADD_ENTRY = 'INSERT INTO view_entries (entry) VALUES (?)'
_REMOVE_ENTRY = 'DELETE FROM view_entries WHERE entry = ?'
# A write waits this long for the library's own write to finish.
_BUSY_SECONDS = 30
# The library's tables this log reads, and the ones that tell it a database is in use (MAR-223).
_LIBRARY_TABLES = frozenset({'conversation_entries', 'conversation_records'})
_TABLES = "SELECT name FROM sqlite_master WHERE type = 'table'"


@dataclass(frozen=True)
class Change:
    number: int
    op: str
    """`add` when the entry came into the conversation's history, `remove` when it left it."""
    entry: str


@dataclass(frozen=True)
class Since:
    """`latest` is the newest change (None before any), and `changes` what came after the number asked for, or None
    when the phone's copy does not fit the server's log."""

    latest: Change | None
    changes: list[Change] | None


class ViewChanges:
    """The change log of each member's main conversation. Read and written under the member's own lock, in one
    transaction: a member's database is only ever waited for by that member's reads."""

    def __init__(self, database_of: Callable[[str], Path]) -> None:
        """`database_of` gives a member's conversation database, in their folder."""
        self._database_of = database_of
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def _lock_of(self, member_id: str) -> threading.Lock:
        """One lock for each member, so a read waiting for one member's database holds up no other member."""
        with self._locks_guard:
            return self._locks.setdefault(member_id, threading.Lock())

    def latest(self, member_id: str) -> Change | None:
        """The newest change, after catching the log up with the conversation."""
        return self._run(member_id, _latest, empty=None)

    def since(self, member_id: str, after: int, after_entry: str | None) -> Since:
        """What came after the number `after`, when the entry `after_entry` is the one that number put in place.
        Number 0 asks for every change, as a phone with no copy does."""
        empty = Since(None, [] if after == 0 else None)
        return self._run(member_id, lambda db: _since(db, after, after_entry), empty=empty)

    def _run(self, member_id: str, read: Callable[[sqlite3.Connection], T], *, empty: T) -> T:
        database = self._database_of(member_id)
        if not database.exists():
            # Nothing was said yet: no conversation, so no changes. Nothing is made for a member who never spoke.
            return empty
        with self._lock_of(member_id), closing(sqlite3.connect(database, timeout=_BUSY_SECONDS)) as db:
            if _being_made(db):
                # The library is still making its tables in this file: nothing is said yet, and nothing is written.
                return empty
            for statement in _SCHEMA:
                db.execute(statement)
            # A read writes only when there is something new to write down (MAR-175): then it alone takes the
            # database's write lock, so a read with nothing new never waits for a save of the library's.
            if _pending(db, member_id):
                _catch_up(db, member_id)
            return read(db)


def _being_made(db: sqlite3.Connection) -> bool:
    """True while the library has not yet made the tables this log reads, and this log has never been made beside
    them. The library makes its tables one statement at a time, so a read can meet the file before them. A log that
    exists was made when they were all there: a table gone from it later is an error, not a conversation not begun."""
    made = {name for (name,) in db.execute(_TABLES)}
    return 'view_changes' not in made and bool(_LIBRARY_TABLES - made)


def _pending(db: sqlite3.Connection, member_id: str) -> list[tuple[str, str]]:
    """What the log must write to be as the history is: the entries that left it, then those that came in."""
    chain = [entry for (entry,) in db.execute(_CHAIN, (member_id, member_id))]
    in_view = [entry for (entry,) in db.execute(_IN_VIEW)]
    now, held = set(chain), set(in_view)
    left = [('remove', entry) for entry in in_view if entry not in now]
    came = [('add', entry) for entry in chain if entry not in held]
    return left + came


def _catch_up(db: sqlite3.Connection, member_id: str) -> None:
    """Writes what is pending, in one transaction. What is pending is read again under the lock, as it may have
    changed meanwhile."""
    db.execute(_BEGIN)
    try:
        for op, entry in _pending(db, member_id):
            _write(db, op, entry)
    except BaseException:
        db.rollback()
        raise
    db.commit()


def _write(db: sqlite3.Connection, op: str, entry: str) -> None:
    db.execute(_ADD_CHANGE, (op, entry))
    if op == 'add':
        db.execute(_ADD_ENTRY, (entry,))
    else:
        db.execute(_REMOVE_ENTRY, (entry,))


def _latest(db: sqlite3.Connection) -> Change | None:
    row = db.execute(_LATEST).fetchone()
    return None if row is None else Change(*row)


def _since(db: sqlite3.Connection, after: int, after_entry: str | None) -> Since:
    latest = _latest(db)
    if after and not _is_the_same(db, after, after_entry):
        return Since(latest, None)
    rows = db.execute(_SINCE, (after,))
    return Since(latest, [Change(*row) for row in rows])


def _is_the_same(db: sqlite3.Connection, number: int, entry: str | None) -> bool:
    row = db.execute(_IS_THE_SAME, (number, entry)).fetchone()
    return row is not None
