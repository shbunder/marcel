"""MAR-95: a file Marcel writes whole leaves nothing half made behind, not on a full disk and not after a crash.

No test fills a disk: the step that would fail is made to fail.
"""

import asyncio
import errno
import fcntl
import io
import os
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from marcel_agent import backup_watch, task_watch
from marcel_agent.files import PARTS, MemoryFolder, clear_staged, write_whole
from marcel_agent.jobs import Jobs

LEFT = f'.memory-tmp-{"0a1b2c3d" * 4}-'
"""How the name of a file starts that write_whole left behind."""

type Write = Callable[[Path, str], None]


@pytest.fixture
def members(tmp_path: Path) -> Path:
    folder = tmp_path / 'data' / 'members'
    folder.mkdir(parents=True, mode=0o700)
    return folder


def _files(folder: Path) -> dict[str, bytes]:
    return {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob('*') if path.is_file()}


def _job(members: Path, text: str) -> None:
    Jobs(members, 'Europe/Brussels').add('ann', text, datetime(2099, 12, 21, 8, 0), 'once')


def _memory(name: str) -> Write:
    def write(members: Path, text: str) -> None:
        asyncio.run(MemoryFolder(members).write_bytes(str(members / name), text.encode()))

    return write


def _backups_told(members: Path, text: str) -> None:
    backup_watch._write(members.parent / 'backups-told.json', {text})


def _tasks_told(members: Path, text: str) -> None:
    # Only its file matters here: nothing is looked at and no one is told.
    unused: Any = None
    watch = task_watch.TaskWatch(
        services=(),
        told=members.parent / 'tasks-told.json',
        family=unused,
        conversations=unused,
        turns=unused,
        push=unused,
    )
    watch._write(task_watch._Kept(notices=[task_watch._Notice(owner='ann', body=text)]))


EVERY_KIND = {
    'jobs': _job,
    'a note': _memory('ann/memory/MEMORY.md'),
    'a note in a folder': _memory('ann/memory/people/ben.md'),
    "the memory library's record": _memory('.memory-operations.json'),
    'backups told': _backups_told,
    'tasks told': _tasks_told,
}


class _FullDisk(io.BufferedWriter):
    """A new file of which only the start still fits."""

    def write(self, data: Any, /) -> int:
        super().write(data[:2])
        raise OSError(errno.ENOSPC, 'No space left on device')


@pytest.mark.parametrize('step', ['fdopen', 'fsync', 'replace'])
@pytest.mark.parametrize('write', EVERY_KIND.values(), ids=EVERY_KIND.keys())
def test_a_failed_write_leaves_the_old_file_whole_and_nothing_beside_it(
    members: Path, monkeypatch: pytest.MonkeyPatch, write: Write, step: str
) -> None:
    write(members, 'Old.')
    before = _files(members.parent)

    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, 'No space left on device')

    with monkeypatch.context() as disk:
        disk.setattr(os, step, full if step != 'fdopen' else lambda new, _: _FullDisk(io.FileIO(new, 'wb')))
        for _ in range(3):
            with pytest.raises(OSError, match='No space left on device'):
                write(members, 'New.')

    assert len(before) == 1
    assert _files(members.parent) == before
    write(members, 'New.')
    assert _files(members.parent).keys() == before.keys()
    assert _files(members.parent) != before


def test_the_caller_is_told_why_the_write_failed_even_when_the_rest_cannot_be_removed(
    members: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(why: str) -> Callable[..., None]:
        def fail(*_: object, **__: object) -> None:
            raise OSError(why)

        return fail

    monkeypatch.setattr(os, 'fsync', fails('full'))
    monkeypatch.setattr(Path, 'unlink', fails('read-only'))

    with pytest.raises(OSError, match=r'^full$'):
        write_whole(members / 'jobs.json', b'New.')


def test_what_a_stopped_server_left_is_removed_wherever_it_lies_and_nothing_else(members: Path, tmp_path: Path) -> None:
    left = [
        f'{LEFT}.memory-operations.json',
        f'ann/{LEFT}jobs.json',
        f'ann/memory/{LEFT}MEMORY.md',
        f'ann/memory/people/{LEFT}ben.md',
        # Only the member's own parts, right in their folder, are left alone: not a notes folder named like one.
        f'ann/memory/work/{LEFT}plan\nb.md',
        f'ben/{LEFT}jobs.json',
        # A member may be called like one of the parts.
        f'work/{LEFT}jobs.json',
    ]
    stays = [
        'ann/jobs.json',
        'ann/memory/MEMORY.md',
        # Exactly such a name, but where only the member and the model library keep files.
        *(f'ann/{part}/{LEFT}plan.md' for part in PARTS),
        f'ann/work/trip/{LEFT}plan.md',
        f'ann/.pydantic-ai-harness/tool-output/{LEFT}result',
        # Names that only look like it.
        'ann/.memory-tmp-3-plan.md',
        'ann/memory/.memory-tmp-ideas.md',
        f'ann/memory/{LEFT}',
        f'ann/memory/{LEFT.upper()}MEMORY.txt',
        f'ann/memory/my{LEFT}MEMORY.md',
        f'ann/memory/.memory-tmp-{"0" * 31}-MEMORY.md',
        f'ann/memory/xmemory-tmp-{"0" * 32}-MEMORY.md',
    ]
    for name in (*left, *stays):
        (members / name).parent.mkdir(parents=True, exist_ok=True)
        (members / name).write_text('Text.')
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / f'{LEFT}jobs.json').write_text('Not in a member folder.')
    (members / 'ann' / 'memory' / 'elsewhere').symlink_to(outside)
    link = members / 'ann' / f'{LEFT}link'
    link.symlink_to(outside / f'{LEFT}jobs.json')

    clear_staged(members)

    assert _files(members).keys() == {*stays, f'ann/{LEFT}link'}
    assert link.is_symlink()
    assert (outside / f'{LEFT}jobs.json').exists()


def test_the_name_write_whole_gives_is_one_the_next_start_removes(
    members: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server stops dead halfway: nothing after that moment runs, not even the cleaning up."""
    (members / 'ann').mkdir()

    with monkeypatch.context() as stopped:

        def stop(_: int) -> None:
            stopped.setattr(Path, 'unlink', lambda *_: None)
            raise KeyboardInterrupt

        stopped.setattr(os, 'fsync', stop)
        with pytest.raises(KeyboardInterrupt):
            write_whole(members / 'ann' / 'jobs.json', b'New.')
    [name] = _files(members)
    assert re.fullmatch(r'ann/\.memory-tmp-[0-9a-f]{32}-jobs\.json', name)
    assert (members / name).stat().st_mode & 0o777 == 0o600

    clear_staged(members)

    assert _files(members) == {}


@pytest.mark.parametrize('step', ['fsync', 'replace'])
def test_a_file_being_written_is_left_alone_by_another_servers_start(
    members: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    (members / 'ann').mkdir()
    real: Callable[..., None] = getattr(os, step)
    seen: list[list[bytes]] = []

    def another_starts(*given: Any) -> None:
        clear_staged(members)
        seen.append(list(_files(members).values()))
        real(*given)

    monkeypatch.setattr(os, step, another_starts)

    write_whole(members / 'ann' / 'jobs.json', b'New.')

    # All of it is in the new file by then, so a full disk shows before the old file is replaced.
    assert seen == [[b'New.']]
    assert _files(members) == {'ann/jobs.json': b'New.'}


def test_a_start_just_before_the_new_file_is_locked_does_not_lose_the_write(
    members: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (members / 'ann').mkdir()
    lock = fcntl.flock
    starts = [clear_staged]

    def late(file: Any, how: int) -> None:
        if starts:
            starts.pop()(members)
            assert _files(members) == {}
        lock(file, how)

    monkeypatch.setattr(fcntl, 'flock', late)

    write_whole(members / 'ann' / 'jobs.json', b'New.')

    assert _files(members) == {'ann/jobs.json': b'New.'}


def test_a_half_made_file_another_start_removes_first_does_not_stop_this_one(
    members: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Both are gone once the first is opened: one at its lock, the other before it can be opened.
    left = [members / f'{LEFT}{name}' for name in ('jobs.json', 'MEMORY.md')]
    for path in left:
        path.write_text('Half.')
    lock = fcntl.flock

    def other_was_first(file: Any, how: int) -> None:
        for path in left:
            path.unlink(missing_ok=True)
        lock(file, how)

    monkeypatch.setattr(fcntl, 'flock', other_was_first)

    clear_staged(members)

    assert _files(members) == {}
