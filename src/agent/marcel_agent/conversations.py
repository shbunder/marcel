"""DATA-2: each member's conversation and side chats in their own database, in their own folder.

members/<member id>/conversation.sqlite, through the model library's store, which replays Claude's
messages exactly as they were kept and refuses a save made from a stale copy. What is a member's
lives in their folder (Kairos, design/data): taking a member along or removing them is their
folder, and a key can lock one folder (PRIV-1).

Before DATA-2 all members shared conversations.sqlite at the top of the data folder.
split_shared_conversations moves each member's part into their own database, once, at start.
"""

import logging
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic_ai import AgentRunResult, Conversation
from pydantic_ai.conversation_store import (
    ConversationConflict,
    ConversationDetails,
    ConversationEntry,
    ConversationRecord,
    ConversationStore,
)
from pydantic_ai.messages import CompactionPart, ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai_harness.conversation_store import SqliteConversationStore

from marcel_agent.files import MEMBERS, folder_of
from marcel_agent.summaries import from_anthropics_summary, without_claudes_reasoning
from marcel_agent.view_changes import ViewChanges

logger = logging.getLogger(__name__)

CONVERSATION = 'conversation.sqlite'
"""A member's own database, in their folder."""

SHARED = 'conversations.sqlite'
"""The database all members shared before DATA-2, at the top of the data folder."""

SPLIT = 'conversations.sqlite.split'
"""Its name once split. Kept, so nothing is lost; removed by the owner once checked (DATA-5)."""


PAGE_WINDOW = 4
"""MAR-107: how much more of the conversation a page is read from, each time the page is not yet in what was read."""


def _starts_a_row(entry: ConversationEntry) -> bool:
    """Whether a page may begin with this entry: a request from the member or a note, never a tool's answer
    (a reply's words and tool calls are one row with its answers, so a page cut between them would split it)."""
    message = entry.message
    return isinstance(message, ModelRequest) and not any(isinstance(part, ToolReturnPart) for part in message.parts)


def _end_of_page(entries: list[ConversationEntry], before: str | None) -> int | None:
    """Where a page ends: the newest entry's place past it when `before` is None, else the place of `before`. None when
    `before` is not among the entries read."""
    if before is None:
        return len(entries)
    return next((at for at, entry in enumerate(entries) if entry.id == before), None)


def _start_of_page(entries: list[ConversationEntry], end: int, limit: int) -> int:
    """Where a page starts: `limit` entries before its end, moved back to where a row begins."""
    # A bounded search: it can never loop for ever, so a broken step fails at once (MAR-107).
    for at in range(max(0, end - limit), 0, -1):
        if _starts_a_row(entries[at]):
            return at
    return 0


async def page_of(
    store: ConversationStore, conversation_id: str, *, scope: str, limit: int, before: str | None
) -> tuple[list[ConversationEntry], str | None]:
    """MAR-107: up to about `limit` entries that end just before the entry `before` (the newest when None), and the
    id of the entry the page begins with, when there are older ones. A page begins where a row begins, so it can
    hold a little more than `limit`. An unknown `before` in a whole conversation gives nothing."""
    # MAR-107, exempt by the owner (2026-12-19): the numbers of the first window are a choice, not a rule.
    # Another number reads more or less of the conversation at once, never a different page.
    window = max(4 * limit, 100)  # pragma: no mutate
    while True:
        entries = await store.load_entries(conversation_id, limit=window, scope=scope) or []
        whole = len(entries) < window
        end = _end_of_page(entries, before)
        if end is None:
            if whole:
                return [], None
            window *= PAGE_WINDOW
            continue
        start = _start_of_page(entries, end, limit)
        if start == 0 and not whole:
            # The page may start further back than what was read: read more.
            # MAR-107, exempt by the owner (2026-12-19): the growth factor is a choice, not a rule.
            # No test tells another factor from this one. A factor of 1 stops the growth: the same entries again.
            window *= PAGE_WINDOW  # pragma: no mutate
            continue
        return entries[start:end], (entries[start].id if start > 0 else None)


MODELS_COPY = '/for-the-model'
"""Added to a conversation's id and scope for the copy the model continues from, so it is listed nowhere."""


class MemberConversations:
    """Each member's own conversation store. The member is named by the server, never by the app or the model."""

    def __init__(self, members_dir: Path) -> None:
        self.members_dir = members_dir
        self._stores: dict[str, SqliteConversationStore] = {}
        # MAR-161: the number of each change to what the app is shown, in the same database.
        self.changes = ViewChanges(lambda member_id: folder_of(members_dir, member_id) / CONVERSATION)

    def of(self, member_id: str) -> SqliteConversationStore:
        """The member's store. Their folder is made, closed to everyone else, if it is not there yet."""
        store = self._stores.get(member_id)
        if store is None:
            folder = folder_of(self.members_dir, member_id)
            folder.mkdir(mode=0o700, exist_ok=True)
            store = self._stores[member_id] = SqliteConversationStore(database=folder / CONVERSATION)
        return store

    def for_the_model(self, member_id: str) -> ConversationStore:
        """The member's store for what continues a conversation of theirs: a turn, a job's outcome, a side
        chat's note, a side chat's turn. It keeps two copies, for Marcel's own summaries (MODEL-1b). What only
        reads, such as the app's history, the search and the export, uses `of`."""
        return TwoCopies(self.of(member_id))

    def members(self) -> list[str]:
        """The members who have a conversation kept."""
        return sorted(database.parent.name for database in self.members_dir.glob(f'*/{CONVERSATION}'))


class TwoCopies(ConversationStore):
    """MODEL-1b: a member's whole conversation, and beside it the copy the model continues from.

    The model library writes Marcel's own summary into the conversation after the messages it kept,
    and a stored conversation read back is sent whole again: only before a provider's own summary
    are older messages left out. So the whole conversation is kept as before, for the app, the
    search and the export, and beside it the messages the run itself went on with
    (`AgentRunResult.all_messages()`: the summary, the messages it kept, then what came after). A
    turn is handed that copy. The store keeps each message once, whichever copy holds it.

    Everything but `load` and `save` is the member's own store.
    """

    def __init__(self, store: ConversationStore) -> None:
        self._store = store

    async def load(
        self, conversation_id: str, *, limit: int | None = None, scope: str | None = None
    ) -> Conversation | None:
        """The whole conversation, its messages those of the model's copy, caught up with what was added
        past it. The whole conversation's when there is no copy, or a copy not of this conversation. A summary
        Anthropic wrote of it before MODEL-1e is taken up as Marcel's own."""
        whole = await super().load(conversation_id, limit=limit, scope=scope)
        if whole is None or limit is not None:
            # A window is of the whole conversation, as the member's own store gives it.
            return whole
        copy = await super().load(conversation_id + MODELS_COPY, scope=_copy_scope(scope))
        caught_up = None if copy is None else _caught_up(copy.messages, whole.messages)
        messages = from_anthropics_summary(whole.messages if caught_up is None else caught_up)
        return replace(whole, messages=messages, new_message_index=len(messages))

    async def save(
        self, conversation: Conversation | AgentRunResult[Any], *, scope: str | None = None
    ) -> list[ConversationEntry]:
        """What was added after the model's copy, added to the whole conversation; then the copy replaced."""
        if isinstance(conversation, AgentRunResult):
            went_on_with, conversation = conversation.all_messages(), conversation.conversation
        else:
            went_on_with = conversation.messages
        # The saves below check the scope as well, so this one cannot change what is kept. Kept as a
        # second lock. MODEL-1b.
        whole = await super().load(conversation.conversation_id, scope=scope)  # pragma: no mutate
        if whole is None:
            # Nothing kept yet: all of it is new.
            entries = await super().save(conversation, scope=scope)
        else:
            # `whole` was loaded in this scope, so the save's own check of it cannot fail. MODEL-1b.
            entries = await self._add_to(whole, conversation, scope)  # pragma: no mutate
        await self._replace_the_copy(conversation.conversation_id, went_on_with, scope)
        return entries

    async def _add_to(
        self, whole: Conversation, conversation: Conversation, scope: str | None
    ) -> list[ConversationEntry]:
        """The messages after where `conversation` was loaded, added to the end of the whole conversation."""
        start = conversation.new_message_index
        if start is None:
            # A turn sent again, which the app never does: where it starts is not known in the whole
            # conversation, and guessing could cut messages from it.
            raise ConversationConflict(conversation.conversation_id, message=_SENT_AGAIN)
        added = replace(
            conversation,
            messages=[*whole.messages, *_not_kept_yet(whole.messages, conversation.messages[start:])],
            # Without it the store compares every stored message instead, and adds the same ones. MODEL-1b.
            new_message_index=len(whole.messages),  # pragma: no mutate
        )
        # `whole` was loaded in this scope, so the save's own check of it cannot fail. MODEL-1b.
        entries = await super().save(added, scope=scope)  # pragma: no mutate
        # As the library's own save leaves it: saved up to here, so saving it again adds only what follows.
        conversation.revision = added.revision
        conversation.new_message_index = len(conversation.messages)
        return entries

    async def _replace_the_copy(self, conversation_id: str, messages: list[ModelMessage], scope: str | None) -> None:
        copy_id = conversation_id + MODELS_COPY
        try:
            # The save below refuses a copy kept in another scope either way. Kept as a second lock. MODEL-1b.
            copy = await super().load(copy_id, scope=_copy_scope(scope))  # pragma: no mutate
            replaced = Conversation(
                conversation_id=copy_id, messages=list(messages), revision=None if copy is None else copy.revision
            )
            await super().save(replaced, scope=_copy_scope(scope))
        except ConversationConflict:
            # The whole conversation is saved. The next turn finds the copy behind it and catches up.
            logger.warning('The copy of conversation %s for the model was not replaced', conversation_id)

    async def delete(self, conversation_id: str, *, scope: str | None = None) -> None:
        """The conversation, and its copy for the model if it has one, by the member's own store."""
        await self._store.delete(conversation_id, scope=scope)
        if await self.read_record(conversation_id + MODELS_COPY) is not None:
            await self._store.delete(conversation_id + MODELS_COPY, scope=_copy_scope(scope))

    async def read_record(self, conversation_id: str) -> ConversationRecord | None:
        return await self._store.read_record(conversation_id)

    async def read_records(self, *, scope: str | None = None, limit: int | None = None) -> Sequence[ConversationRecord]:
        return await self._store.read_records(scope=scope, limit=limit)

    async def write_record(
        self,
        record: ConversationRecord,
        *,
        new_entries: Sequence[ConversationEntry] = (),
        expected_revision: str | None,
    ) -> None:
        await self._store.write_record(record, new_entries=new_entries, expected_revision=expected_revision)

    async def write_details(
        self,
        conversation_id: str,
        details: ConversationDetails,
        *,
        expected_revision: str,
        expected: ConversationDetails | None = None,
    ) -> ConversationRecord:
        return await self._store.write_details(
            conversation_id, details, expected_revision=expected_revision, expected=expected
        )

    async def delete_record(self, conversation_id: str, *, expected_revision: str) -> None:
        await self._store.delete_record(conversation_id, expected_revision=expected_revision)

    async def read_entry(self, entry_id: str) -> ConversationEntry:
        return await self._store.read_entry(entry_id)

    async def read_history(self, head_id: str | None, *, limit: int | None = None) -> list[ConversationEntry]:
        return await self._store.read_history(head_id, limit=limit)


_SENT_AGAIN = 'A message the conversation already holds was sent again. Send it as a new message.'


def _not_kept_yet(kept: list[ModelMessage], added: Sequence[ModelMessage]) -> list[ModelMessage]:
    """`added`, as the whole conversation keeps it, when old tool results were left out of what is sent
    (MODEL-1f). Without the cleared copies of messages already kept, which the model library can hand back
    too: a copy holds a result for the same call at the same time as one already kept, since a server may
    use a call's id again. And without the note that results were left out: in the whole conversation,
    which may be sent whole again, none were. Nor the copies of answers that Claude's reasoning was left out
    of (MODEL-1e): each answer is kept once, as it came."""
    answered = {_answer(part) for message in kept for part in message.parts if isinstance(part, ToolReturnPart)}
    bare = [without for message in (*kept, *added) if (without := without_claudes_reasoning(message)) is not message]
    new: list[ModelMessage] = []
    for message in added:
        if message in bare:
            continue
        results = {_answer(part) for part in message.parts if isinstance(part, ToolReturnPart)}
        if results & answered or any(_left_out_note(part) for part in message.parts):
            continue
        answered |= results
        new.append(message)
    return new


def _left_out_note(part: object) -> bool:
    """Whether `part` is the library's note that messages or results were left out, not a summary."""
    return isinstance(part, CompactionPart) and part.kind == 'truncation'


def _answer(result: ToolReturnPart) -> tuple[str, datetime]:
    """Which call a result answers, and when: what a copy of it keeps."""
    return result.tool_call_id, result.timestamp


def _caught_up(copy: list[ModelMessage], whole: list[ModelMessage]) -> list[ModelMessage] | None:
    """The copy, and after it what the whole conversation holds past the copy's last message, as when
    saving the copy failed after a turn. None when the whole conversation does not hold that message."""
    if not copy or copy[-1] not in whole:
        return None
    return [*copy, *whole[whole.index(copy[-1]) + 1 :]]


def _copy_scope(scope: str | None) -> str | None:
    return None if scope is None else scope + MODELS_COPY


class SplitError(Exception):
    """The shared database cannot be split safely. Marcel does not start; the message says why."""


# The library's tables, with their columns in order: a row is copied whole, so the columns must be these.
_TABLES = {
    'conversation_messages': ('sha256', 'message'),
    'conversation_entries': ('id', 'parent_id', 'kind', 'sha256'),
    'conversation_records': (
        'conversation_id',
        'revision',
        'head_id',
        'scope',
        'updated_at',
        'record',
        'title',
        'metadata',
    ),
    'conversation_branches': ('conversation_id', 'entry_id'),
    # Pictures and other large parts, kept beside the messages and named in them by their checksum.
    'media': ('sha256', 'media_type', 'bytes', 'size_bytes', 'metadata'),
}

_MOVE_RECORDS = 'INSERT INTO member.conversation_records SELECT * FROM main.conversation_records WHERE scope = ?'

# Every entry a member's conversations reach: from each one's last entry and each branch it lists,
# back to the first.
_MOVE_ENTRIES = """
WITH RECURSIVE reached (id) AS (
    SELECT head_id FROM member.conversation_records WHERE head_id IS NOT NULL
    UNION
    SELECT entry_id FROM main.conversation_branches
    WHERE conversation_id IN (SELECT conversation_id FROM member.conversation_records)
    UNION
    SELECT entry.parent_id FROM main.conversation_entries AS entry JOIN reached ON entry.id = reached.id
    WHERE entry.parent_id IS NOT NULL
)
INSERT INTO member.conversation_entries SELECT * FROM main.conversation_entries WHERE id IN reached
"""

_MOVE_MESSAGES = """
INSERT INTO member.conversation_messages SELECT * FROM main.conversation_messages
WHERE sha256 IN (SELECT sha256 FROM member.conversation_entries)
"""

_MOVE_BRANCHES = """
INSERT INTO member.conversation_branches SELECT * FROM main.conversation_branches
WHERE conversation_id IN (SELECT conversation_id FROM member.conversation_records)
"""

_MOVE_MEDIA = """
INSERT INTO member.media SELECT * FROM main.media
WHERE EXISTS (
    SELECT 1 FROM member.conversation_messages AS kept
    WHERE instr(kept.message, 'media+sha256://' || media.sha256) > 0
)
"""


def split_shared_conversations(data: Path) -> None:
    """Moves each member's conversations from the shared database into their own, then renames the
    shared one, so this happens once. Each member's database is made beside its place and only takes
    it once whole. A member whose own database already holds the same conversations was moved by a
    start that stopped before the rename, and is left as it is; one whose own database holds nothing
    yet is given the move.

    The shared database is left as it is, and Marcel does not start, when the split cannot be done
    safely: tables this version does not know, a member who already talked in their own database,
    a shared database that is not whole, or one split before whose kept copy is still there."""
    shared = data / SHARED
    if not shared.exists():
        return
    if (data / SPLIT).exists():
        # Put back from a backup made before the split, most likely. The kept copy may hold what nothing
        # else does, such as conversations of no member, so it is never written over.
        raise SplitError(
            f'{SHARED} and {SPLIT} are both in the data folder. Marcel does not start rather than write over '
            f'{SPLIT}: move it somewhere else, then start Marcel again.'
        )
    members_dir = data / MEMBERS
    with closing(sqlite3.connect(shared)) as db:
        tables = _known_tables(db)
        moves: list[tuple[str, Path]] = []
        loose = 0
        by_member = (
            # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
            'SELECT scope, count(*) FROM conversation_records GROUP BY scope ORDER BY scope'  # pragma: no mutate
        )
        for scope, count in db.execute(by_member).fetchall():
            target = _target(members_dir, scope)
            if target is None:
                loose += count
            elif not target.exists() or not (kept := _kept_in(target)):
                moves.append((scope, target))
            elif kept != _kept_of(db, scope):
                raise SplitError(
                    f'{target.relative_to(data)} already holds a conversation, and {SHARED} holds one of the same '
                    f'member. Marcel does not start rather than choose: keep one of the two files and remove the other.'
                )
        for scope, target in moves:
            _move(db, tables, scope, target)
    # Closing the last connection folds SQLite's side file back into the database, so the rename takes it all.
    shared.rename(data / SPLIT)
    logger.info("Moved the conversations of %d members into each member's own database", len(moves))
    if loose:
        logger.warning('%d conversations in %s belong to no member and were not moved', loose, SPLIT)


def _known_tables(db: sqlite3.Connection) -> list[str]:
    """The library's tables in the shared database. Any other table, or other columns, stops the split."""
    # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
    query = "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"  # pragma: no mutate
    tables = [name for (name,) in db.execute(query)]
    unknown = [name for name in tables if name not in _TABLES]
    if unknown:
        raise SplitError(
            f'{SHARED} holds tables this version of Marcel does not know ({", ".join(unknown)}), so it cannot be '
            "split into the members' own databases safely. Nothing was changed."
        )
    known = [name for name in tables if name in _TABLES]
    for name in known:
        _check_columns(db, name)
    return known


def _check_columns(db: sqlite3.Connection, table: str) -> None:
    columns = tuple(row[1] for row in db.execute(f'PRAGMA table_info({table})'))
    if columns != _TABLES[table]:
        raise SplitError(
            f'In {SHARED} the table {table} has other columns than this version of Marcel knows, so it cannot '
            "be split into the members' own databases safely. Nothing was changed."
        )


def _target(members_dir: Path, scope: str | None) -> Path | None:
    """Where a member's conversations go, or None for conversations that name no member's folder."""
    if scope is None:
        return None
    try:
        return folder_of(members_dir, scope) / CONVERSATION
    except ValueError:
        return None


def _kept_of(db: sqlite3.Connection, scope: str) -> set[tuple[str, str]]:
    # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
    query = 'SELECT conversation_id, revision FROM conversation_records WHERE scope = ?'  # pragma: no mutate
    return set(db.execute(query, (scope,)))


def _kept_in(database: Path) -> set[tuple[str, str]]:
    with closing(sqlite3.connect(f'file:{database}?mode=ro', uri=True)) as db:
        # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
        query = "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?"  # pragma: no mutate
        has_records = db.execute(query, ('conversation_records',)).fetchone()[0]
        if not has_records:
            return set()
        # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
        return set(db.execute('SELECT conversation_id, revision FROM conversation_records'))  # pragma: no mutate


def _move(db: sqlite3.Connection, tables: list[str], scope: str, target: Path) -> None:
    target.parent.mkdir(mode=0o700, exist_ok=True)
    unfinished = target.with_name(f'{CONVERSATION}.unfinished')
    unfinished.unlink(missing_ok=True)
    marks = ', '.join('?' for _ in tables)
    with closing(sqlite3.connect(unfinished)) as new:
        for (sql,) in db.execute(
            # Tables before their indexes. An index SQLite makes itself has no statement and comes with its table.
            f"SELECT sql FROM sqlite_master WHERE tbl_name IN ({marks}) AND sql IS NOT NULL ORDER BY type = 'index'",
            tables,
        ):
            new.execute(sql)
        new.commit()
    unfinished.chmod(0o600)
    # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
    db.execute('ATTACH DATABASE ? AS member', (str(unfinished),))  # pragma: no mutate
    try:
        with db:
            db.execute(_MOVE_RECORDS, (scope,))
            db.execute(_MOVE_ENTRIES)
            db.execute(_MOVE_MESSAGES)
            db.execute(_MOVE_BRANCHES)
            if 'media' in tables:
                db.execute(_MOVE_MEDIA)
            # Every entry, message and branch a record or entry names must have come along.
            # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
            missing = db.execute('PRAGMA member.foreign_key_check').fetchall()  # pragma: no mutate
            if missing:
                raise SplitError(
                    f"{scope}'s conversations in {SHARED} name entries or messages that are not there, so they "
                    f'cannot be moved whole. {SHARED} was left as it is. Put back the latest backup of the data folder.'
                )
    except SplitError:
        # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
        db.execute('DETACH DATABASE member')  # pragma: no mutate
        unfinished.unlink()
        raise
    # SQL reads its words in any letter case: no test can tell this line from one in other letters. DATA-2.
    db.execute('DETACH DATABASE member')  # pragma: no mutate
    unfinished.rename(target)
