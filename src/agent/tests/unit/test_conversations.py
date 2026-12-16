"""DATA-2: each member's conversation and side chats in their own database, in their own folder.

And the one database all members shared before DATA-2, split into theirs once at start.
"""

import asyncio
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from pydantic_ai import Conversation
from pydantic_ai.messages import BinaryContent, ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai_harness.conversation_store import SqliteConversationStore

from marcel_agent.conversations import MemberConversations, SplitError, split_shared_conversations

# Kept outside the database above a size, the media store's own default: 64 KiB.
PHOTO = BinaryContent(data=b'\x89PNG' + bytes(70_000), media_type='image/png')


def exchange(said: str, answered: str) -> list[ModelMessage]:
    return [ModelRequest(parts=[UserPromptPart(content=said)]), ModelResponse(parts=[TextPart(content=answered)])]


def words(messages: list[ModelMessage]) -> list[str]:
    """What was said, part by part, without the times the parts were made at."""
    return [
        str(part.content)
        for message in messages
        for part in message.parts
        if isinstance(part, UserPromptPart | TextPart)
    ]


def keep(store: SqliteConversationStore, conversation_id: str, messages: list[ModelMessage], scope: str | None) -> None:
    asyncio.run(store.save(Conversation(conversation_id=conversation_id, messages=messages), scope=scope))


def said_in(store: SqliteConversationStore, conversation_id: str, scope: str) -> list[ModelMessage]:
    kept = asyncio.run(store.load(conversation_id, scope=scope))
    assert kept is not None
    return kept.messages


def words_in(database: Path) -> bytes:
    """Everything in the database file, as it lies on disk: what anyone with the file could read."""
    return database.read_bytes() + b''.join(
        path.read_bytes() for path in database.parent.glob(f'{database.name}-*') if path.is_file()
    )


@pytest.fixture
def members_dir(tmp_path: Path) -> Path:
    folder = tmp_path / 'members'
    folder.mkdir()
    return folder


def test_each_members_conversation_is_kept_in_their_own_folder(members_dir: Path) -> None:
    conversations = MemberConversations(members_dir)

    keep(conversations.of('ann'), 'ann', exchange('Chez Lola', 'Noted'), scope='ann')
    keep(conversations.of('ben'), 'ben', exchange('Hello', 'Hi Ben'), scope='ben')

    assert said_in(conversations.of('ann'), 'ann', 'ann') == said_in(
        MemberConversations(members_dir).of('ann'), 'ann', 'ann'
    )
    assert b'Chez Lola' in words_in(members_dir / 'ann' / 'conversation.sqlite')
    assert b'Chez Lola' not in words_in(members_dir / 'ben' / 'conversation.sqlite')
    assert asyncio.run(conversations.of('ben').load('ann')) is None


def test_the_same_member_always_gets_the_same_store(members_dir: Path) -> None:
    conversations = MemberConversations(members_dir)

    assert conversations.of('ann') is conversations.of('ann')
    assert conversations.of('ann') is not conversations.of('ben')


def test_a_members_folder_is_made_closed_to_everyone_else(members_dir: Path) -> None:
    MemberConversations(members_dir).of('ann')

    assert (members_dir / 'ann').stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize('member_id', ['', '.', '..', '../ann', 'ann/memory'])
def test_a_member_id_that_names_no_plain_folder_is_refused(members_dir: Path, member_id: str) -> None:
    with pytest.raises(ValueError, match='cannot name a folder'):
        MemberConversations(members_dir).of(member_id)


def test_a_member_who_never_spoke_has_no_conversation(members_dir: Path) -> None:
    conversations = MemberConversations(members_dir)
    keep(conversations.of('ann'), 'ann', exchange('Hello', 'Hi'), scope='ann')
    conversations.of('ben')

    assert conversations.members() == ['ann']


# The split, once at start.


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / 'data'
    (folder / 'members').mkdir(parents=True)
    return folder


def shared(data: Path) -> SqliteConversationStore:
    return SqliteConversationStore(database=data / 'conversations.sqlite')


def test_each_members_conversations_move_into_their_own_database(data: Path) -> None:
    before = shared(data)
    keep(
        before,
        'ann',
        exchange('The restaurant was Chez Lola', 'Noted') + exchange('And the wine?', 'A Brouilly'),
        scope='ann',
    )
    keep(before, 'side-1', exchange('Quick question', 'Sure'), scope='ann')
    asyncio.run(before.update('side-1', title='A quick question', metadata={'kind': 'side chat'}, scope='ann'))
    keep(before, 'ben', exchange('Hello', 'Hi Ben'), scope='ben')
    ann_said = said_in(before, 'ann', 'ann')
    ann_side = asyncio.run(before.read_record('side-1'))

    split_shared_conversations(data)

    after = MemberConversations(data / 'members')
    assert said_in(after.of('ann'), 'ann', 'ann') == ann_said
    assert len(ann_said) == 4
    assert words(said_in(after.of('ann'), 'side-1', 'ann')) == words(exchange('Quick question', 'Sure'))
    assert asyncio.run(after.of('ann').read_record('side-1')) == ann_side
    assert words(said_in(after.of('ben'), 'ben', 'ben')) == words(exchange('Hello', 'Hi Ben'))
    assert [record.conversation_id for record in asyncio.run(after.of('ann').list_conversations())] == [
        'side-1',
        'ann',
    ]
    assert b'Hi Ben' not in words_in(data / 'members' / 'ann' / 'conversation.sqlite')
    assert b'Chez Lola' not in words_in(data / 'members' / 'ben' / 'conversation.sqlite')


def test_a_member_keeps_talking_where_the_shared_database_left_off(data: Path) -> None:
    before = shared(data)
    keep(before, 'ann', exchange('Hello', 'Hi'), scope='ann')

    split_shared_conversations(data)
    store = MemberConversations(data / 'members').of('ann')
    kept = asyncio.run(store.load('ann', scope='ann'))
    assert kept is not None
    kept.messages.extend(exchange('Still there?', 'Yes'))
    asyncio.run(store.save(kept, scope='ann'))

    assert words(said_in(store, 'ann', 'ann')) == words(exchange('Hello', 'Hi') + exchange('Still there?', 'Yes'))


def test_a_photo_kept_beside_the_messages_moves_with_its_member_only(data: Path) -> None:
    before = shared(data)
    photo = [ModelRequest(parts=[UserPromptPart(content=['Look', PHOTO])]), ModelResponse(parts=[TextPart('Nice')])]
    keep(before, 'ann', photo, scope='ann')
    keep(before, 'ben', exchange('Hello', 'Hi Ben'), scope='ben')
    ann_said = said_in(before, 'ann', 'ann')

    split_shared_conversations(data)

    after = MemberConversations(data / 'members')
    assert said_in(after.of('ann'), 'ann', 'ann') == ann_said
    assert ann_said[0].parts[0].content[1].data == PHOTO.data  # type: ignore[index,union-attr]
    with closing(sqlite3.connect(data / 'members' / 'ben' / 'conversation.sqlite')) as ben:
        assert ben.execute('SELECT count(*) FROM media').fetchone()[0] == 0
    with closing(sqlite3.connect(data / 'members' / 'ann' / 'conversation.sqlite')) as ann:
        assert ann.execute('SELECT count(*) FROM media').fetchone()[0] == 1


def test_the_shared_database_is_kept_under_another_name_and_the_split_happens_once(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')

    split_shared_conversations(data)
    store = MemberConversations(data / 'members').of('ann')
    keep(store, 'side-2', exchange('Later', 'Yes'), scope='ann')
    split_shared_conversations(data)

    assert not (data / 'conversations.sqlite').exists()
    old = SqliteConversationStore(database=data / 'conversations.sqlite.split')
    assert words(said_in(old, 'ann', 'ann')) == words(exchange('Hello', 'Hi'))
    assert [r.conversation_id for r in asyncio.run(store.list_conversations())] == ['side-2', 'ann']
    assert sorted(path.name for path in data.iterdir()) == ['conversations.sqlite.split', 'members']
    assert sorted(path.name for path in (data / 'members' / 'ann').iterdir()) == ['conversation.sqlite']


def test_each_members_new_database_is_closed_to_everyone_else(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')

    split_shared_conversations(data)

    assert (data / 'members' / 'ann').stat().st_mode & 0o777 == 0o700
    assert (data / 'members' / 'ann' / 'conversation.sqlite').stat().st_mode & 0o777 == 0o600


def test_conversations_of_nobody_stay_in_the_old_database_and_are_counted(
    data: Path, caplog: pytest.LogCaptureFixture
) -> None:
    before = shared(data)
    keep(before, 'ann', exchange('Hello', 'Hi'), scope='ann')
    keep(before, 'loose', exchange('Whose is this?', 'Nobody'), scope=None)
    keep(before, 'odd', exchange('Up', 'There'), scope='../up')

    with caplog.at_level(logging.INFO, logger='marcel_agent.conversations'):
        split_shared_conversations(data)

    assert sorted(path.name for path in (data / 'members').iterdir()) == ['ann']
    assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
        (logging.INFO, "Moved the conversations of 1 members into each member's own database"),
        (logging.WARNING, '2 conversations in conversations.sqlite.split belong to no member and were not moved'),
    ]


def test_a_split_cut_off_before_the_old_database_was_renamed_is_finished_at_the_next_start(data: Path) -> None:
    before = shared(data)
    keep(before, 'ann', exchange('Hello', 'Hi'), scope='ann')
    keep(before, 'ben', exchange('Hey', 'Hi Ben'), scope='ben')
    split_shared_conversations(data)
    # As if the server stopped after Ann's database was made and before the old one was renamed.
    (data / 'conversations.sqlite.split').rename(data / 'conversations.sqlite')
    (data / 'members' / 'ben' / 'conversation.sqlite').unlink()

    split_shared_conversations(data)

    after = MemberConversations(data / 'members')
    assert words(said_in(after.of('ann'), 'ann', 'ann')) == words(exchange('Hello', 'Hi'))
    assert words(said_in(after.of('ben'), 'ben', 'ben')) == words(exchange('Hey', 'Hi Ben'))
    assert not (data / 'conversations.sqlite').exists()


def test_a_member_who_already_talked_in_their_own_database_stops_the_start_and_nothing_is_changed(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    keep(MemberConversations(data / 'members').of('ann'), 'ann', exchange('Other', 'Words'), scope='ann')

    with pytest.raises(SplitError, match=r'members/ann/conversation\.sqlite'):
        split_shared_conversations(data)

    assert words(said_in(shared(data), 'ann', 'ann')) == words(exchange('Hello', 'Hi'))
    assert words(said_in(MemberConversations(data / 'members').of('ann'), 'ann', 'ann')) == words(
        exchange('Other', 'Words')
    )


def test_a_shared_database_with_tables_this_version_does_not_know_stops_the_start(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    with closing(sqlite3.connect(data / 'conversations.sqlite')) as database:
        database.execute('CREATE TABLE conversation_tags (conversation_id TEXT, tag TEXT)')
        database.execute('CREATE TABLE pins (conversation_id TEXT)')

    with pytest.raises(SplitError) as refused:
        split_shared_conversations(data)

    assert str(refused.value) == (
        'conversations.sqlite holds tables this version of Marcel does not know (conversation_tags, pins), so it '
        "cannot be split into the members' own databases safely. Nothing was changed."
    )

    assert (data / 'conversations.sqlite').exists()
    assert not (data / 'members' / 'ann').exists()


def test_a_known_table_with_other_columns_stops_the_start(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    with closing(sqlite3.connect(data / 'conversations.sqlite')) as database:
        database.execute('ALTER TABLE conversation_records ADD COLUMN pinned INTEGER')

    with pytest.raises(SplitError) as refused:
        split_shared_conversations(data)

    assert str(refused.value) == (
        'In conversations.sqlite the table conversation_records has other columns than this version of Marcel '
        "knows, so it cannot be split into the members' own databases safely. Nothing was changed."
    )

    assert not (data / 'members' / 'ann').exists()


def test_without_a_shared_database_there_is_nothing_to_split(data: Path) -> None:
    split_shared_conversations(data)

    assert sorted(path.name for path in data.iterdir()) == ['members']


def test_a_shared_database_that_is_not_whole_stops_the_start_and_leaves_no_half_made_database(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    with closing(sqlite3.connect(data / 'conversations.sqlite')) as database:
        database.execute(
            'DELETE FROM conversation_messages WHERE rowid = (SELECT min(rowid) FROM conversation_messages)'
        )
        database.commit()

    with pytest.raises(SplitError, match="ann's conversations"):
        split_shared_conversations(data)

    assert (data / 'conversations.sqlite').exists()
    assert sorted(path.name for path in (data / 'members' / 'ann').iterdir()) == []


def test_a_members_own_database_that_holds_nothing_yet_is_given_their_conversations(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    (data / 'members' / 'ann').mkdir()
    (data / 'members' / 'ann' / 'conversation.sqlite').touch()

    split_shared_conversations(data)

    kept = said_in(MemberConversations(data / 'members').of('ann'), 'ann', 'ann')
    assert words(kept) == words(exchange('Hello', 'Hi'))


def test_a_branch_the_conversation_left_moves_with_it(data: Path) -> None:
    before = shared(data)
    keep(before, 'ann', exchange('First', 'One') + exchange('Second', 'Two'), scope='ann')
    loaded = asyncio.run(before.load('ann', scope='ann'))
    assert loaded is not None
    asyncio.run(before.branch('ann', at=2, expected_revision=loaded.revision, scope='ann'))
    record = asyncio.run(before.read_record('ann'))
    assert record is not None
    [left] = record.branches
    left_said = [entry.message for entry in asyncio.run(before.read_history(left))]

    split_shared_conversations(data)

    after = MemberConversations(data / 'members').of('ann')
    assert asyncio.run(after.read_record('ann')) == record
    assert [entry.message for entry in asyncio.run(after.read_history(left))] == left_said
    assert words(left_said) == words(exchange('First', 'One') + exchange('Second', 'Two'))


def test_a_half_made_database_left_by_a_start_that_stopped_is_made_again(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    (data / 'members' / 'ann').mkdir()
    with closing(sqlite3.connect(data / 'members' / 'ann' / 'conversation.sqlite.unfinished')) as half:
        half.execute('CREATE TABLE conversation_messages (sha256 TEXT, message TEXT)')

    split_shared_conversations(data)

    kept = said_in(MemberConversations(data / 'members').of('ann'), 'ann', 'ann')
    assert words(kept) == words(exchange('Hello', 'Hi'))
    assert sorted(path.name for path in (data / 'members' / 'ann').iterdir()) == ['conversation.sqlite']


def test_every_member_is_checked_before_anyone_is_moved(data: Path) -> None:
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    keep(shared(data), 'ben', exchange('Hey', 'Hi Ben'), scope='ben')
    keep(MemberConversations(data / 'members').of('ben'), 'ben', exchange('Other', 'Words'), scope='ben')

    with pytest.raises(SplitError, match='ben'):
        split_shared_conversations(data)

    assert not (data / 'members' / 'ann' / 'conversation.sqlite').exists()


def test_a_shared_database_put_back_after_the_split_does_not_overwrite_the_one_kept(data: Path) -> None:
    # A backup from before the update put back: the kept file may hold what nothing else holds.
    keep(shared(data), 'ann', exchange('Hello', 'Hi'), scope='ann')
    split_shared_conversations(data)
    kept_before = (data / 'conversations.sqlite.split').read_bytes()
    keep(shared(data), 'ann', exchange('Put back', 'From a backup'), scope='ann')

    with pytest.raises(SplitError, match=r'conversations\.sqlite\.split'):
        split_shared_conversations(data)

    assert (data / 'conversations.sqlite.split').read_bytes() == kept_before
    assert (data / 'conversations.sqlite').exists()
