"""WS-1c: a long tool result is kept as a file in the member's own folder, not sent to the model whole.

The model gets a short note with a path inside the member's folder, never the server's own folders,
and reads the rest with its file tools when it needs it. The files go after a week, at the nightly
backup.
"""

import os
import time
from pathlib import Path

import pytest
from pydantic_ai.toolsets import FunctionToolset

from marcel_agent.agent import MemberDeps
from marcel_agent.backup import main as back_up_tonight
from marcel_agent.files import MEMBERS, forget_old_long_results
from tests.unit.test_files import ANN, BEN, marcel_with_files, read, run, write

pytestmark = pytest.mark.anyio

PAGE = ''.join(f'line {number} of a long page\n' for number in range(1, 801))
"""A tool result of 19,092 characters: over the 10,000 at which a result is kept as a file."""

KEPT = '.pydantic-ai-harness/tool-output/'


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    for member in ('ann', 'ben'):
        (tmp_path / MEMBERS / member / 'inbox').mkdir(parents=True)
    return tmp_path


def a_long_page() -> FunctionToolset[MemberDeps]:
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain
    def fetch_page() -> str:
        return PAGE

    @tools.tool_plain
    def fetch_short() -> str:
        return 'A short answer.'

    return tools


def kept_path(note: str) -> str:
    """The path the note names, as the model would copy it."""
    return note.split("handle '", 1)[1].split("'", 1)[0]


async def test_a_long_result_reaches_the_model_as_a_short_note_naming_a_path_in_the_members_folder(
    data_dir: Path,
) -> None:
    [note] = (await run(marcel_with_files(data_dir, [a_long_page()]), ANN, ('fetch_page', {}))).split('\n---\n')

    path = kept_path(note)
    assert path.startswith(KEPT)
    assert note.startswith(
        f"[Tool output too large (19,092 chars); stored to handle '{path}'. Read it with read_file(path='{path}').]"
    )
    assert len(note) < 2_000
    assert str(data_dir) not in note
    assert os.path.realpath(data_dir) not in note
    assert (data_dir / MEMBERS / 'ann' / path).read_text() == PAGE


async def test_marcel_reads_the_kept_result_back_with_its_file_tools(data_dir: Path) -> None:
    agent = marcel_with_files(data_dir, [a_long_page()])
    path = kept_path(await run(agent, ANN, ('fetch_page', {})))

    page = await run(agent, ANN, ('read_file', {'path': path, 'offset': 400, 'limit': 2}))

    assert (
        page == f'[{path} | 800 lines]\n'
        '   400\tline 400 of a long page\n'
        '   401\tline 401 of a long page\n'
        '... (399 more lines. Use offset=402 to continue reading.)\n'
    )


async def test_a_short_result_reaches_the_model_as_it_is(data_dir: Path) -> None:
    assert await run(marcel_with_files(data_dir, [a_long_page()]), ANN, ('fetch_short', {})) == 'A short answer.'


async def test_marcel_cannot_change_a_kept_result(data_dir: Path) -> None:
    agent = marcel_with_files(data_dir, [a_long_page()])
    path = kept_path(await run(agent, ANN, ('fetch_page', {})))

    refused = await run(agent, ANN, write(path, 'changed'), read('inbox'))

    assert refused.split('\n---\n')[0] == f"Path '{path}' is protected (matches '**/.pydantic-ai-harness/**')."
    assert (data_dir / MEMBERS / 'ann' / path).read_text() == PAGE


async def test_another_member_cannot_read_a_kept_result(data_dir: Path) -> None:
    path = kept_path(await run(marcel_with_files(data_dir, [a_long_page()]), ANN, ('fetch_page', {})))

    tried = await run(marcel_with_files(data_dir), BEN, read(f'../ann/{path}'), read('inbox'))

    assert 'line 1 of a long page' not in tried
    assert tried.split('\n---\n')[0] == (
        f"`../ann/{path}` is outside the member's folder. The file tools reach only inbox/, work/ and outputs/ in it."
    )


def keep_a_result(members: Path, member: str, name: str, days_old: float) -> Path:
    kept = members / member / KEPT / 'a-run' / name
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(PAGE)
    then = time.time() - days_old * 24 * 3600
    os.utime(kept, (then, then))
    return kept


def test_kept_results_older_than_a_week_are_forgotten_and_newer_ones_stay(tmp_path: Path) -> None:
    members = tmp_path / MEMBERS
    old = keep_a_result(members, 'ann', 'old.0', days_old=7.1)
    recent = keep_a_result(members, 'ann', 'recent.0', days_old=6.9)
    bens_old = keep_a_result(members, 'ben', 'old.0', days_old=30)
    (members / 'ann' / 'work').mkdir()
    a_week_old_note = members / 'ann' / 'work' / 'note.txt'
    a_week_old_note.write_text('Not a kept result')
    os.utime(a_week_old_note, (0, 0))

    forget_old_long_results(members, now=time.time())

    assert (old.exists(), recent.exists(), bens_old.exists(), a_week_old_note.exists()) == (False, True, False, True)
    # The emptied folder of Ben's run goes too.
    assert not bens_old.parent.exists()


def test_a_result_exactly_a_week_old_stays(tmp_path: Path) -> None:
    kept = keep_a_result(tmp_path / MEMBERS, 'ann', 'a-week.0', days_old=0)

    forget_old_long_results(tmp_path / MEMBERS, now=kept.lstat().st_mtime + 7 * 24 * 3600)

    assert kept.read_text() == PAGE


def test_folders_left_empty_go_at_any_depth_and_the_results_folder_itself_stays(tmp_path: Path) -> None:
    members = tmp_path / MEMBERS
    deep = members / 'ann' / KEPT / 'a-run' / 'deeper' / 'old.0'
    deep.parent.mkdir(parents=True)
    deep.write_text(PAGE)
    os.utime(deep, (0, 0))

    forget_old_long_results(members, now=time.time())

    assert list((members / 'ann' / KEPT).iterdir()) == []


@pytest.mark.parametrize('linked', ['.pydantic-ai-harness', '.pydantic-ai-harness/tool-output'])
def test_a_linked_folder_on_the_way_to_the_kept_results_is_not_followed(tmp_path: Path, linked: str) -> None:
    """The library never keeps a result through a link, so what a link leads to is not a kept result."""
    members = tmp_path / MEMBERS
    elsewhere = keep_a_result(tmp_path / 'elsewhere', 'x', 'old.0', days_old=30)
    (members / 'ann' / linked).parent.mkdir(parents=True, exist_ok=True)
    (members / 'ann' / linked).symlink_to(tmp_path / 'elsewhere' / 'x' / linked, target_is_directory=True)
    bens_old = keep_a_result(members, 'ben', 'old.0', days_old=30)

    forget_old_long_results(members, now=time.time())

    assert elsewhere.read_text() == PAGE
    # The next member's are still forgotten.
    assert not bens_old.exists()


def test_forgetting_with_no_members_folder_does_nothing(tmp_path: Path) -> None:
    forget_old_long_results(tmp_path / MEMBERS, now=time.time())

    assert not (tmp_path / MEMBERS).exists()


def test_the_nightly_backup_forgets_old_kept_results_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / 'data'
    (data / MEMBERS / 'ann' / 'work').mkdir(parents=True)
    (data / 'family.json').write_text('[]')
    old = keep_a_result(data / MEMBERS, 'ann', 'old.0', days_old=8)
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))
    monkeypatch.setenv('MARCEL_BACKUP_DIR', str(tmp_path / 'backups'))

    back_up_tonight()

    assert not old.exists()
    [day] = (tmp_path / 'backups').iterdir()
    assert not any(path.name == 'old.0' for path in day.rglob('*'))
