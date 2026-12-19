"""Each member's own folder, and the AI's file tools on it.

The folder is picked from the member the turn runs for, never from anything the model says:
MARCEL_DATA_DIR/members/<member id>/, holding inbox/ (what arrived from outside; read-only to
the AI), work/ and outputs/. The tools are the model library's own; this module only points them
at the right folder and keeps them from starting programs on the server.
"""

import fcntl
import os
import posixpath
import re
import uuid
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.capabilities.abstract import ValidatedToolArgs, WrapToolExecuteHandler
from pydantic_ai.exceptions import ToolRetryError
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import AgentDepsT, ToolDefinition
from pydantic_ai.workspaces import FileEntry, LocalWorkspaceBackend, Workspace, WorkspaceBackend, WorkspaceRef
from pydantic_ai_harness.file_system import FileSystem
from pydantic_ai_harness.memory import FileMemoryStore
from pydantic_ai_harness.tool_output_limits import WorkspaceOverflowStore

MEMBERS = 'members'
"""The folder inside the data folder that holds one folder per member."""

PARTS = ('inbox', 'work', 'outputs')

# Where the model library keeps a long tool result, in the member's folder (WS-1c). The library's
# file tools keep its own folder read-only to the AI.
LONG_RESULTS = '.pydantic-ai-harness/tool-output'
# A long result is kept this long, in seconds; the nightly backup forgets older ones.
KEEP_LONG_RESULTS = 7 * 24 * 3600

# Said instead of the library's own refusal of a path outside the folder, which names the server's
# full folder path and suggests a shell Marcel does not have (WS-1b).
_OUTSIDE = "`{path}` is outside the member's folder. The file tools reach only inbox/, work/ and outputs/ in it."

_ABOUT_THE_FOLDER = (
    "Paths are relative to the member's own folder: inbox/ holds what arrived and is read-only; "
    'work/ and outputs/ can be written.'
)


def folder_of(members_dir: Path, member_id: str) -> Path:
    """The member's own folder. A member id that is not a plain name is refused, so no folder outside is named."""
    if member_id in ('', '.', '..') or '/' in member_id:
        raise ValueError(f'the member id {member_id!r} cannot name a folder')
    return members_dir / member_id


@dataclass(kw_only=True)
class MemberFiles(FileSystem[AgentDepsT]):
    """The library's file tools, on the folder of the member the turn runs for.

    Only the three parts of the folder can be reached at all, and inbox/ only read. No tool deletes.
    """

    members_dir: Path
    member: Callable[[RunContext[AgentDepsT]], str]
    allowed_patterns: Sequence[str] = tuple(
        pattern for part in (*PARTS, LONG_RESULTS) for pattern in (part, f'{part}/*')
    )
    read_only_patterns: Sequence[str] = (*FileSystem.read_only_patterns, 'inbox')
    # A file's hash lets two writers notice each other's changes. The AI is the only one writing
    # in work/ and outputs/, so the hashes would only cost words on every read.
    content_hashes: bool = False
    # The library's default allows one retry, so a second refused path in a row ended the member's
    # turn with an error. A few tries let Marcel find the right path (WS-1b).
    max_retries: int | None = 3
    id: str | None = field(default='member_files')

    def get_workspace(self, ctx: RunContext[AgentDepsT], *, ref: WorkspaceRef | None) -> WorkspaceBackend | None:
        # A conversation that last used another folder is refused by the model library itself.
        return MemberFolder(self.members_dir, self.member(ctx))

    async def for_run(self, ctx: RunContext[AgentDepsT]) -> AbstractCapability[AgentDepsT]:
        # The library would add a line naming the folder's full path to what the model is told
        # before each turn. That line would differ per member and is not needed: paths are relative.
        return self

    async def wrap_tool_execute(
        self,
        ctx: RunContext[AgentDepsT],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: ValidatedToolArgs,
        handler: WrapToolExecuteHandler,
    ) -> Any:
        try:
            return await handler(args)
        except ToolRetryError as refused:
            told = refused.tool_retry
            # Only the file tools' refusal of a path outside the folder, which names the member's folder
            # by its real path; each of these tools takes a path. Other refusals may repeat a full path
            # Marcel wrote itself, and are true as they are.
            folder = os.path.realpath(folder_of(self.members_dir, self.member(ctx)))
            if call.tool_name not in self.tools or f'outside the project root `{folder}`' not in str(told.content):
                raise
            raise ToolRetryError(replace(told, content=_OUTSIDE.format(path=args['path']))) from refused

    async def prepare_tools(self, ctx: RunContext[AgentDepsT], tool_defs: list[ToolDefinition]) -> list[ToolDefinition]:
        return [
            replace(tool, description=f'{tool.description}\n\n{_ABOUT_THE_FOLDER}') if tool.name in self.tools else tool
            for tool in tool_defs
        ]


class MemberFolder:
    """One member's folder, made when first used, with file access only: it runs no programs.

    The library's own local workspace can also run commands, and its file tools then search by
    running grep or find on the server. Without that ability they search the files themselves.
    """

    def __init__(self, members_dir: Path, member_id: str) -> None:
        self._members_dir = members_dir
        self._folder = folder_of(members_dir, member_id)
        self._files = LocalWorkspaceBackend(self._folder)
        # The model library stores this with the conversation and refuses to carry on in a folder
        # with another name. Named by member rather than by full path, so moving the data folder
        # does not stop every member's conversation.
        self.ref = WorkspaceRef(provider='marcel-member-folder', id=member_id)

    async def working_dir(self) -> str:
        # Every file tool asks for this before its first file, so this is where the folder is made.
        # Closed to everyone but the service user from the moment each part exists.
        for folder in (self._members_dir, self._folder, *(self._folder / part for part in PARTS)):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        return await self._files.working_dir()

    async def realpath(self, path: str) -> str:
        return await self._files.realpath(path)

    async def read_bytes(self, path: str) -> bytes:
        return await self._files.read_bytes(path)

    async def write_bytes(self, path: str, data: bytes) -> None:
        await self._files.write_bytes(path, data)

    async def stat(self, path: str) -> FileEntry:
        return await self._files.stat(path)

    async def list_dir(self, path: str) -> Sequence[FileEntry]:
        return await self._files.list_dir(path)

    async def make_dir(self, path: str) -> None:
        await self._files.make_dir(path)

    async def exists(self, path: str) -> bool:
        return await self._files.exists(path)

    async def remove(self, path: str) -> None:
        # The library's file access needs this to exist. None of the tools Marcel has calls it.
        raise PermissionError("Marcel's file tools do not delete")


class MemoryFolder:
    """Every member's memory notes, members/<id>/memory/<note>, for the model library's file store.

    File access only, like MemberFolder: it runs no programs. Without that ability the store would
    write a note in place; here each write goes to a new file beside the note that then takes its
    place, so a note is never half written. Folders and notes are closed to everyone but the
    service user from the moment they exist. Nothing outside the members folder is written.
    """

    def __init__(self, members_dir: Path) -> None:
        self._files = LocalWorkspaceBackend(members_dir)

    # The store is given this folder outright, so nothing stored with a conversation names it.
    ref = None

    async def working_dir(self) -> str:
        # Made, closed to others, when marcel-agent starts.
        return await self._files.working_dir()

    async def realpath(self, path: str) -> str:
        return await self._files.realpath(path)

    async def read_bytes(self, path: str) -> bytes:
        return await self._files.read_bytes(path)

    async def write_bytes(self, path: str, data: bytes) -> None:
        note = await self._files.realpath(path)
        await self.make_dir(posixpath.dirname(note))
        write_whole(Path(note), data)

    async def stat(self, path: str) -> FileEntry:
        return await self._files.stat(path)

    async def list_dir(self, path: str) -> Sequence[FileEntry]:
        return await self._files.list_dir(path)

    async def make_dir(self, path: str) -> None:
        root = Path(await self.working_dir())
        folder = Path(await self._files.realpath(path))
        if not folder.is_relative_to(root):
            raise PermissionError(f'{path!r} is outside the members folder')
        for part in folder.relative_to(root).parts:
            root /= part
            root.mkdir(mode=0o700, exist_ok=True)

    async def exists(self, path: str) -> bool:
        return await self._files.exists(path)

    async def remove(self, path: str) -> None:
        # The store deletes a note Marcel is asked to forget.
        await self._files.remove(path)


STAGED = '.memory-tmp-'
"""The start of a new note's name until it takes the old one's place. The store hides such files:
the library names its own staged files the same way."""


_STAGED_NAME = re.compile(re.escape(STAGED) + r'[0-9a-f]{32}-.+', re.DOTALL)
"""A whole name as write_whole makes it. A name that only starts the same is someone's own file."""

_NEVER_STAGED = (*PARTS, posixpath.dirname(LONG_RESULTS))
"""What in a member's folder write_whole never writes in: there any name is the member's or the library's own."""


def write_whole(path: Path, data: bytes) -> None:
    """Writes `data` to a new file beside `path`, which then takes its place: `path` is never half
    written, not even after a power cut. Closed to everyone but the service user. When it fails, the
    new file is removed again: on a full disk, one would otherwise stay behind at every try (MAR-95)."""
    staged = path.with_name(f'{STAGED}{uuid.uuid4().hex}-{path.name}')
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, 'wb') as file:
            # Held until the file has its place, so that another server's start leaves it alone (clear_staged).
            fcntl.flock(file, fcntl.LOCK_EX)
            if not os.fstat(descriptor).st_nlink:
                # That start came just before the lock and removed the file: once more, with a new one.
                return write_whole(path, data)
            file.write(data)
            # On disk before it takes the old one's place: a power cut or a full disk leaves the old one whole.
            file.flush()
            os.fsync(descriptor)
            os.replace(staged, path)
    finally:
        # Gone already when all went well. The caller is told why the write failed, not this.
        with suppress(OSError):
            staged.unlink()


def clear_staged(members_dir: Path) -> None:
    """Removes the files a stopped server left half made, at start: nothing else would. Wherever
    write_whole can write in the members folder, and only files it named itself. No link is followed."""
    for folder, inside, names in os.walk(members_dir):
        if Path(folder).parent == members_dir:
            inside[:] = [name for name in inside if name not in _NEVER_STAGED]
        for name in names:
            if _STAGED_NAME.fullmatch(name):
                _clear(Path(folder, name))


def _clear(staged: Path) -> None:
    """Removes one half-made file, unless it is still being written: its writer then holds its lock,
    which ends with the writer, however that stops."""
    if staged.is_symlink():
        return  # write_whole makes none.
    # Gone by now: its writer just finished, or another server starts too.
    with suppress(FileNotFoundError), open(staged) as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        staged.unlink()


def memory_store(members_dir: Path) -> FileMemoryStore:
    """Plain Markdown files in each member's own folder (MEM-1). Not in MemberFiles' reach, so only the
    memory tools change them."""
    return FileMemoryStore('.', workspace=MemoryFolder(members_dir))


class MemberLongResults(WorkspaceOverflowStore):
    """Keeps a long tool result as a file in the member's folder, where the library puts it, and names
    it by its path inside that folder: the library's own name is the server's full path (WS-1c).
    The AI reads it back with its file tools, which reach that folder read-only."""

    async def write(self, workspace: Workspace, key: str, data: bytes) -> str:
        path = await super().write(workspace, key, data)
        return posixpath.relpath(path, await workspace.working_dir())


def forget_old_long_results(members_dir: Path, *, now: float) -> None:
    """Removes the long tool results kept longer than a week, in every member's folder, and the
    folders that leaves empty. Nothing else is touched, and no link is followed, not even one in
    place of the folder the results are kept in."""
    for kept in sorted(members_dir.glob(f'*/{LONG_RESULTS}')):
        if kept.is_symlink() or kept.parent.is_symlink():
            continue  # The library never keeps a result through a link: what it leads to is not one.
        # Deepest folders first, so a folder emptied of results goes too. os.walk takes None for False, so a
        # planted None changes nothing a test can see (WS-1c).
        for folder, _, names in os.walk(kept, topdown=False):  # pragma: no mutate
            for name in names:
                path = Path(folder, name)
                if now - path.lstat().st_mtime > KEEP_LONG_RESULTS:
                    path.unlink()
            if folder != str(kept) and not os.listdir(folder):
                os.rmdir(folder)
