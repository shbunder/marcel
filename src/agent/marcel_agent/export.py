"""A member's data to take along (DATA-4). Run on request:  python -m marcel_agent.export <member id> <folder>

Makes a new folder with the member's conversation as Markdown, as their app shows it, each side
chat as Markdown in `side-chats/`, and a copy of everything else in their folder: their notes,
their files and their jobs. Made only when asked and never kept up to date: a copy that falls
behind is worse than none (owner, 2026-12-15). Nothing is written into the data folder.
"""

import argparse
import asyncio
import re
import shutil
import sys
from collections.abc import Callable, Sequence
from datetime import date, datetime
from functools import partial
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai_harness.conversation_store import SqliteConversationStore

from marcel_agent.config import Settings
from marcel_agent.conversations import CONVERSATION
from marcel_agent.family import FamilyFile, Member
from marcel_agent.files import MEMBERS, folder_of
from marcel_agent.history import for_the_app
from marcel_agent.pictures import OUTPUTS, PICTURE
from marcel_agent.side_chats import is_side_chat

SIDE_CHATS = 'side-chats'
_UNSAFE = re.compile(r'[^\w ,-]+')


class ExportError(Exception):
    """The copy cannot be made. The message says why, in a sentence for the owner."""


def export(member_id: str, to: Path, *, family: FamilyFile, data: Path, members: Path, timezone: ZoneInfo) -> Path:
    """Make the folder `to` with everything that is the member's, and return it.

    `data`: the data folder, where the copy may not go. `members`: the members folder in it."""
    member = next((member for member in family.members() if member.id == member_id), None)
    if member is None:
        raise ExportError(f'The family has no member with the id {member_id!r}.')
    if to.exists():
        raise ExportError(f'{to} already exists: name a folder that does not')
    if any(to.resolve().is_relative_to(kept.resolve()) for kept in (data, members)):
        # In a member's folder the copy would hold itself, or reach another member's Marcel.
        raise ExportError(f'{to} is in the data folder: name a folder outside it')
    own = folder_of(members, member.id)
    to.mkdir(mode=0o700)
    try:
        if own.is_dir():
            shutil.copytree(own, to, symlinks=True, ignore=_not_copied(own), dirs_exist_ok=True)
            # The copy takes the modes of the member's folder; closed before anything more is written.
            _close(to)
        asyncio.run(_write_conversations(member, own / CONVERSATION, to, timezone))
    except BaseException:
        # Half a copy is no copy, and would stand in the way of the next try.
        shutil.rmtree(to)
        raise
    return to


def as_markdown(
    entries: Sequence[ConversationEntry], *, title: str, member: str, assistant: str, timezone: ZoneInfo
) -> str:
    """A conversation as Markdown: what the app shows, under a heading for each day in the family's time zone."""
    so_far = for_the_app(entries)
    blocks = [f'# {title}'] if so_far['messages'] else [f'# {title}', 'No messages yet.']
    # Each day's heading goes above the first message said that day.
    first_of_day: dict[date, str] = {}
    for message in so_far['messages']:
        said = so_far['times'].get(str(message['id']))
        when = None if said is None else datetime.fromisoformat(said).astimezone(timezone)
        if when is not None and first_of_day.setdefault(when.date(), str(message['id'])) == message['id']:
            blocks.append(f'## {when:%A} {when.day} {when:%B %Y}')
        blocks += _shown(message, member=member, assistant=assistant, at='' if when is None else f', {when:%H:%M}')
    return '\n\n'.join(blocks) + '\n'


def _shown(message: dict[str, Any], *, member: str, assistant: str, at: str) -> list[str]:
    """The message as Markdown blocks, each to be set apart by an empty line."""
    role = message['role']
    if role == 'user':
        return [f'**{member}**{at}', *_words(message['content'])]
    if role == 'assistant':
        said = [f'**{assistant}**{at}', message['content']] if message.get('content') else []
        return said + [f'*{assistant} used {call["function"]["name"]}.*' for call in message.get('toolCalls') or []]
    if role == 'activity':
        return [_activity(message['activityType'], message['content'], at=at)]
    # What a tool returned, and anything else the app does not show as words.
    return []


def _words(content: str | list[dict[str, Any]]) -> list[str]:
    if isinstance(content, str):
        return [content]
    return [part['text'] if part['type'] == 'text' else _kind_of(part) for part in content]


def _kind_of(part: dict[str, Any]) -> str:
    return '*(a picture)*' if part['type'] == 'image' else '*(a file)*'


def _activity(kind: str, content: dict[str, Any], *, at: str) -> str:
    if kind == 'side_chat_note':
        # A side chat is named after its first typed words; one sent from before it had any has no name.
        named = 'a side chat' if content['title'] is None else f'the side chat "{content["title"]}"'
        return _quoted(f'Sent from {named}{at}\n\n{content["text"]}')
    # Without an instruction it is the line about a turn that was cut off (BE-7).
    if kind == 'job_note' and 'instruction' in content:
        return _quoted(f'Done for the job "{content["instruction"]}"{at}\n\n{content["text"]}')
    if kind == PICTURE:
        # The member's outputs/ is copied beside the conversation, so the picture is found where it says.
        return _quoted(f'A picture{at}: {OUTPUTS}/{content["name"]}')
    # What is left is a line of its own: also a job added or cancelled (JOB_LINE).
    return _quoted(content['text'])


def _quoted(text: str) -> str:
    return '\n'.join(f'> {line}' if line else '>' for line in text.split('\n'))


async def _write_conversations(member: Member, database: Path, to: Path, timezone: ZoneInfo) -> None:
    """The member's conversation and each side chat, as Markdown. A member who never talked to Marcel
    has no database, and none is made for them."""
    write = partial(as_markdown, member=member.name, assistant=member.assistant.name, timezone=timezone)
    if not database.exists():
        _write(to / 'conversation.md', write([], title=_title(member)))
        return
    store = SqliteConversationStore(database=database)
    # The member's own database holds no one else's conversations, so the scopes here cannot change
    # what is read. Kept as a second lock, as everywhere the store is read (DATA-2).
    records = await store.list_conversations(scope=member.id)  # pragma: no mutate
    side_chats = sorted(filter(is_side_chat, records), key=lambda record: record.updated_at)
    # None when the member only ever talked in side chats. The scope is a second lock here too: the
    # database is the member's own, so no test can tell. DATA-4.
    said = await store.load_entries(member.id, scope=member.id) or []  # pragma: no mutate
    _write(to / 'conversation.md', write(said, title=_title(member)))
    for number, record in enumerate(side_chats, start=1):
        # A side chat is named after its first message; one with nothing said yet has no name.
        title = record.title or 'Side chat'
        (to / SIDE_CHATS).mkdir(mode=0o700, exist_ok=True)
        # The scope is a second lock here too: the database is the member's own, so no test can tell. DATA-4.
        said = await store.load_entries(record.conversation_id, scope=member.id) or []  # pragma: no mutate
        _write(to / SIDE_CHATS / f'{number:02d} {_file_name(title)}.md', write(said, title=title))


def _title(member: Member) -> str:
    return f"{member.name}'s conversation with {member.assistant.name}"


def _file_name(title: str) -> str:
    """Letters, digits, spaces, commas and dashes only, so no title names a place outside the folder."""
    return _UNSAFE.sub('', title).strip() or 'side chat'


def _not_copied(own: Path) -> Callable[[str, list[str]], set[str]]:
    def ignore(folder: str, names: list[str]) -> set[str]:
        # The conversation database is written out as Markdown above; dot folders hold the library's own workings.
        top = Path(folder) == own
        return {name for name in names if top and (name.startswith(CONVERSATION) or name.startswith('.'))}

    return ignore


def _write(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(0o600)


def _close(folder: Path) -> None:
    """Readable by the owner only, whatever the modes in the member's folder."""
    for path in [folder, *folder.rglob('*')]:
        if not path.is_symlink():
            path.chmod(0o700 if path.is_dir() else 0o600)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('member')
    parser.add_argument('folder', type=Path)
    wanted = parser.parse_args(argv)
    settings = Settings()
    family = FamilyFile(settings.data_dir / 'family.json')
    try:
        folder = export(
            wanted.member,
            wanted.folder,
            family=family,
            data=settings.data_dir,
            members=settings.data_dir / MEMBERS,
            timezone=ZoneInfo(settings.timezone),
        )
    except ExportError as error:
        sys.exit(str(error))
    side_chats = len(list((folder / SIDE_CHATS).glob('*.md')))
    name = next(member.name for member in family.members() if member.id == wanted.member)
    # Printing is the point here: the owner reads where the copy went.
    print(f"Wrote {name}'s conversation, {side_chats} side chats and files to {folder}")  # noqa: T201


# Not covered: this line only runs when the file is started as a command. The tests call main() directly.
if __name__ == '__main__':  # pragma: no cover
    main()
