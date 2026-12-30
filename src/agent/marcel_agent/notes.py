"""What a member's Marcel remembers, as the app's Memory page shows it (MAR-240, ADR-030).

A note is one memory file, members/<id>/memory/<name>, about one subject, whose first line says what it is about.
`MEMORY.md` is the short index of the notes. The Memory page shows one line for each note, in the groups of the
index: a note named under a heading of the index (`## People`) stands in that group. A note the index names under no
heading, the index itself, and a note it does not name, stand first, without a group.

"Forget this" deletes the note's file, and takes the index's lines that name it out with it: those lines say what it
was about. A real deletion; nothing keeps a copy. Every call names the member, and a name is only ever looked for in
that member's own memory.

When Marcel writes a note, the server keeps a "remembered" mark with the tool's result: an AG-UI activity, sent to
the app as it happens and shown again when the conversation is loaded. It is written by the server, never by the
model, and is never sent to the model.
"""

import posixpath
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, TypedDict

from pydantic_ai import RunContext, ToolReturn
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition
from pydantic_ai_harness.memory import MemoryStore

REMEMBERED = 'memory_saved'
"""The kind of AG-UI activity the "remembered" mark goes to the app as, and is kept as."""

INDEX = 'MEMORY.md'
"""The short index of a member's notes, which the model library shows Marcel at the start of each turn."""

_FOLDER = 'memory'
"""Where a member's notes are kept, inside their namespace: as `agent.MEMORY`."""

_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}')
"""A note's name as the model library allows it: no slash, so never a path into another folder."""

_MOST_NOTES = 1000
"""More notes than a member has: the model library keeps each note under 64 KB, and the index short."""

_LONGEST = 1_000_000
"""More characters than a note holds (the library's limit is 65,536), so a note is always read whole."""

_LONGEST_LINE = 200
"""A note's line on the Memory page is cut here: it is one line, and a first line can be a whole paragraph."""

_MARKS = '#->*+ \t'
"""What Markdown puts before the words of a line: headings, list items, quotes."""


@dataclass(frozen=True)
class Note:
    name: str
    text: str

    @property
    def line(self) -> str:
        """What the note is about: its first line with words, without Markdown's marks. Its name when it has none."""
        for line in self.text.splitlines():
            if words := line.lstrip(_MARKS).strip():
                return words[:_LONGEST_LINE]
        return self.name.removesuffix('.md')


class NoteShown(TypedDict):
    name: str
    line: str


class Group(TypedDict):
    # The heading of the index the notes stand under; None for those under none.
    title: str | None
    notes: list[NoteShown]


def grouped(notes: Sequence[Note]) -> list[Group]:
    """The notes in the groups of the index, in its order. Those under no heading come first, by name. The index names a
    note by its name, such as `people.md`, anywhere in a line."""
    by_name = {note.name: note for note in notes}
    index = by_name.get(INDEX)
    titles: dict[str, str] = {}
    heading: str | None = None
    for line in index.text.splitlines() if index is not None else ():
        if line.startswith('##'):
            heading = line.lstrip('#').strip() or None
        elif line.startswith('#'):
            heading = None
        elif heading is not None:
            for name in by_name:
                if name != INDEX and name in line:
                    titles.setdefault(name, heading)
    groups: dict[str | None, list[NoteShown]] = {None: []}
    for name in [*titles, *sorted(set(by_name) - set(titles))]:
        groups.setdefault(titles.get(name), []).append({'name': name, 'line': by_name[name].line})
    return [Group(title=title, notes=shown) for title, shown in groups.items() if shown]


class MemberNotes:
    """A member's notes, read and forgotten for the app. Each call names the member; nothing reaches past their own."""

    def __init__(self, store: MemoryStore) -> None:
        self._store = store

    async def of(self, member_id: str) -> list[Note]:
        """The member's notes, by name."""
        folder = _folder(member_id)
        paths = await self._store.list_paths(f'{folder}/', limit=_MOST_NOTES)
        found = [await self.one(member_id, posixpath.basename(path)) for path in paths]
        return sorted((note for note in found if note is not None), key=lambda note: note.name)

    async def one(self, member_id: str, name: str) -> Note | None:
        """The member's note of this name; None when they have none, or the name could be no note's."""
        if not is_a_name(name):
            return None
        kept = await self._store.read(f'{_folder(member_id)}/{name}', max_chars=_LONGEST)
        return None if kept is None else Note(name, kept.content)

    async def forget(self, member_id: str, name: str) -> bool:
        """Deletes the member's note of this name, and the lines of their index that name it. False when there was
        no such note."""
        path = f'{_folder(member_id)}/{name}'
        kept = await self._store.read(path, max_chars=_LONGEST) if is_a_name(name) else None
        if kept is None:
            return False
        # A note Marcel changes at this very moment is not deleted: the store refuses, and the member is told it failed.
        await self._store.delete(path, expected_version=kept.version)
        if name != INDEX:
            await self._out_of_the_index(member_id, name)
        return True

    async def _out_of_the_index(self, member_id: str, name: str) -> None:
        path = f'{_folder(member_id)}/{INDEX}'
        index = await self._store.read(path, max_chars=_LONGEST)
        if index is None:
            return
        lines = index.content.splitlines(keepends=True)
        kept = [line for line in lines if name not in line]
        if kept != lines:
            await self._store.write(path, ''.join(kept), expected_version=index.version)


def is_a_name(name: str) -> bool:
    """Whether this could be a note's name. A path, or a name with `..`, never is."""
    return _NAME.fullmatch(name) is not None and '..' not in name


def _folder(member_id: str) -> str:
    return f'{member_id}/{_FOLDER}'


class Learned(TypedDict):
    # The id of the "remembered" mark, as the app knows it from the conversation.
    message_id: str
    # When the note was written there; None when the message has no time.
    at: str | None


def learned_in(messages: Sequence[dict[str, object]], times: dict[str, str], name: str) -> Learned | None:
    """Where in these messages, as the app is given them, the note of this name was last written. None when it was
    written in none of them, as a note from before the marks were kept."""
    marks = [
        message['id']
        for message in messages
        if message.get('activityType') == REMEMBERED
        and isinstance(content := message.get('content'), dict)
        and content.get('note') == name
    ]
    if not marks:
        return None
    newest = str(marks[-1])
    return {'message_id': newest, 'at': times.get(newest)}


@dataclass(kw_only=True)
class KeepRemembered(AbstractCapability[Any]):
    """Keeps the "remembered" mark with the result of each note Marcel writes. Its words are what was written, so the
    app can say what was remembered, and the note's name, so a tap opens it. The model is sent the result as before."""

    async def after_tool_execute(
        self, ctx: RunContext[Any], *, call: ToolCallPart, tool_def: ToolDefinition, args: Any, result: Any
    ) -> Any:
        # A write that only took text out remembered nothing.
        if tool_def.name != 'write_memory' or not isinstance(result, dict) or not args['content'].strip():
            return result
        written = Note(result['file'], args['content'])
        mark = {
            'type': 'ACTIVITY_SNAPSHOT',
            'messageId': f'{call.tool_call_id}-remembered',
            'activityType': REMEMBERED,
            'content': {'note': written.name, 'text': written.line},
        }
        return ToolReturn(result, metadata=mark)
