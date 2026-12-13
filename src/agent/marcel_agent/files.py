"""Each member's own folder, and the AI's file tools on it.

The folder is picked from the member the turn runs for, never from anything the model says:
MARCEL_DATA_DIR/members/<member id>/, holding inbox/ (what arrived from outside; read-only to
the AI), work/ and outputs/. The tools are the model library's own; this module only points them
at the right folder and keeps them from starting programs on the server.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.tools import AgentDepsT, ToolDefinition
from pydantic_ai.workspaces import FileEntry, LocalWorkspaceBackend, WorkspaceBackend, WorkspaceRef
from pydantic_ai_harness.file_system import FileSystem

MEMBERS = 'members'
"""The folder inside the data folder that holds one folder per member."""

PARTS = ('inbox', 'work', 'outputs')

_ABOUT_THE_FOLDER = (
    "Paths are relative to the member's own folder: inbox/ holds what arrived and is read-only; "
    'work/ and outputs/ can be written.'
)


@dataclass(kw_only=True)
class MemberFiles(FileSystem[AgentDepsT]):
    """The library's file tools, on the folder of the member the turn runs for.

    Only the three parts of the folder can be reached at all, and inbox/ only read. No tool deletes.
    """

    members_dir: Path
    member: Callable[[RunContext[AgentDepsT]], str]
    allowed_patterns: Sequence[str] = tuple(pattern for part in PARTS for pattern in (part, f'{part}/*'))
    read_only_patterns: Sequence[str] = (*FileSystem.read_only_patterns, 'inbox')
    # A file's hash lets two writers notice each other's changes. The AI is the only one writing
    # in work/ and outputs/, so the hashes would only cost words on every read.
    content_hashes: bool = False
    id: str | None = field(default='member_files')

    def get_workspace(self, ctx: RunContext[AgentDepsT], *, ref: WorkspaceRef | None) -> WorkspaceBackend | None:
        # A conversation that last used another folder is refused by the model library itself.
        return MemberFolder(self.members_dir, self.member(ctx))

    async def for_run(self, ctx: RunContext[AgentDepsT]) -> AbstractCapability[AgentDepsT]:
        # The library would add a line naming the folder's full path to what the model is told
        # before each turn. That line would differ per member and is not needed: paths are relative.
        return self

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
        if member_id in ('', '.', '..') or '/' in member_id:
            raise ValueError(f'the member id {member_id!r} cannot name a folder')
        self._members_dir = members_dir
        self._folder = members_dir / member_id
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
