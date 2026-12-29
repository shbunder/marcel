"""Each member's memory as plain files in their own folder (MEM-1): members/<id>/memory/.

The model is scripted: it calls the memory tools the test names, one per step, and then answers
with every tool result it got in that turn, as in test_files.py.
"""

import ast
import os
from collections.abc import Generator
from pathlib import Path

import anyio
import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.tools import ToolDefinition
from pydantic_ai_harness.memory import MemoryStore, SqliteMemoryStore

from marcel_agent.agent import MarcelAgent, build_agent
from marcel_agent.config import Settings
from marcel_agent.files import STAGED, MemoryFolder, memory_store
from marcel_agent.replaced_notes import WRITE_BACK
from tests.unit.test_files import ANN, BEN, Call, _next, run

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


@pytest.fixture(autouse=True)
def ordinary_permissions() -> Generator[None]:
    """New files are readable by everyone unless the code says otherwise, as on most servers."""
    before = os.umask(0o022)
    yield
    os.umask(before)


@pytest.fixture
def members(tmp_path: Path) -> Path:
    folder = tmp_path / 'data' / 'members'
    folder.mkdir(parents=True, mode=0o700)
    return folder


def marcel(members: Path) -> MarcelAgent:
    return build_agent(Settings(data_dir=members.parent), memory_store=memory_store(members), toolsets=[])


def remember(content: str, file: str = 'MEMORY.md') -> Call:
    return ('write_memory', {'content': content, 'file': file})


def _files(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob('*') if path.is_file())


async def test_a_note_is_a_file_in_the_members_folder_closed_to_others_and_no_program_starts(
    members: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Writing memory could otherwise run `mv` on the server: Marcel starts no program there."""
    started: list[object] = []

    async def no_programs(command: object, **options: object) -> None:
        started.append(command)
        raise AssertionError(f'a program was started: {command}')

    monkeypatch.setattr(anyio, 'open_process', no_programs)

    await run(marcel(members), ANN, remember('Ann likes tea.'), remember('Ben is her brother.', 'people.md'))

    assert started == []
    memory = members / 'ann' / 'memory'
    assert (memory / 'MEMORY.md').read_text() == 'Ann likes tea.\n'
    assert (memory / 'people.md').read_text() == 'Ben is her brother.\n'
    modes = {str(path.relative_to(members)): path.stat().st_mode & 0o777 for path in [members, *members.rglob('*')]}
    assert modes == {
        '.': 0o700,
        'ann': 0o700,
        'ann/memory': 0o700,
        'ann/memory/MEMORY.md': 0o600,
        'ann/memory/people.md': 0o600,
        '.memory-operations.json': 0o600,
    }


async def test_a_note_is_replaced_whole_and_nothing_is_left_beside_it(
    members: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As in the container, marcel-agent's working folder is not its to write in.
    closed = tmp_path / 'app'
    closed.mkdir(mode=0o500)
    monkeypatch.chdir(closed)
    agent = marcel(members)
    await run(agent, ANN, remember('Ann likes tea.'))

    await run(agent, ANN, ('write_memory', {'content': 'coffee', 'old_text': 'tea', 'file': 'MEMORY.md'}))

    assert (members / 'ann' / 'memory' / 'MEMORY.md').read_text() == 'Ann likes coffee.\n'
    assert _files(members) == ['.memory-operations.json', 'ann/memory/MEMORY.md']


def replace_text(old: str, new: str) -> Call:
    return ('write_memory', {'content': new, 'old_text': old})


async def test_a_note_written_over_with_another_fact_is_shown_to_marcel_who_can_write_it_back(members: Path) -> None:
    """MAR-350: Marcel replaced a whole note by a fact on something else, and the answer said only "updated"."""
    agent = marcel(members)
    note = members / 'ann' / 'memory' / 'MEMORY.md'
    await run(agent, ANN, remember('- The shed key hangs in the hall.'))

    told = await run(agent, ANN, replace_text('- The shed key hangs in the hall.', '- The shed is painted on 3 May.'))

    assert note.read_text() == '- The shed is painted on 3 May.\n'
    answer = ast.literal_eval(told)
    assert answer['status'] == 'updated'
    assert answer['taken_out'] == '- The shed key hangs in the hall.'
    assert answer['check'] == WRITE_BACK

    await run(agent, ANN, remember(answer['taken_out']))

    assert note.read_text() == '- The shed is painted on 3 May.\n- The shed key hangs in the hall.\n'


async def test_a_correction_still_replaces_the_old_fact(members: Path) -> None:
    agent = marcel(members)
    await run(agent, ANN, remember('- The shed is painted on 3 May.'), remember('- Ann likes tea.'))

    told = await run(agent, ANN, replace_text('painted on 3 May', 'painted on 10 May'))

    assert (members / 'ann' / 'memory' / 'MEMORY.md').read_text() == (
        '- The shed is painted on 10 May.\n- Ann likes tea.\n'
    )
    assert ast.literal_eval(told)['taken_out'] == 'painted on 3 May'


@pytest.mark.parametrize('nothing', ['', ' \n'])
async def test_a_fact_the_member_wants_gone_is_removed_and_marcel_is_not_asked_to_write_it_back(
    members: Path, nothing: str
) -> None:
    agent = marcel(members)
    await run(agent, ANN, remember('- Ann likes tea.'), remember('- The shed is green.'))

    told = await run(agent, ANN, replace_text('- Ann likes tea.\n', nothing))

    assert (members / 'ann' / 'memory' / 'MEMORY.md').read_text().lstrip() == '- The shed is green.\n'
    assert set(ast.literal_eval(told)) == {'file', 'version', 'replayed', 'status'}


async def test_marcel_is_never_told_to_write_back_the_part_of_a_note_the_member_wants_gone(members: Path) -> None:
    """The part that stays is written as new text, so this answer shows the forgotten part: it must say to leave it."""
    agent = marcel(members)
    await run(agent, ANN, remember('- Ann likes tea. The shed is green.'))

    told = await run(agent, ANN, replace_text('- Ann likes tea. The shed is green.', '- The shed is green.'))

    assert (members / 'ann' / 'memory' / 'MEMORY.md').read_text() == '- The shed is green.\n'
    assert 'Never add back what the member asked you to forget' in ast.literal_eval(told)['check']


@pytest.mark.parametrize(
    'call',
    [
        remember('- The shed is green.'),
        # The old text stands whole in the new: nothing went away.
        replace_text('- Ann likes tea.\n', '- Ann likes tea.\n- The shed is green.\n'),
        replace_text('- Ann likes tea.\n', '- Ann likes tea. - The shed is green.\n'),
    ],
)
async def test_a_write_that_takes_nothing_out_is_answered_as_before(members: Path, call: Call) -> None:
    agent = marcel(members)
    await run(agent, ANN, remember('- Ann likes tea.'))

    told = await run(agent, ANN, call)

    kept = (members / 'ann' / 'memory' / 'MEMORY.md').read_text()
    assert kept.split() == ['-', 'Ann', 'likes', 'tea.', '-', 'The', 'shed', 'is', 'green.']
    assert set(ast.literal_eval(told)) == {'file', 'version', 'replayed', 'status'}


async def test_a_replacement_that_was_refused_says_nothing_was_taken_out(members: Path) -> None:
    agent = marcel(members)
    await run(agent, ANN, remember('- Ann likes tea.'))

    told = await run(agent, ANN, replace_text('- Ann likes coffee.', '- The shed is green.'))

    assert 'was not found' in told
    assert 'taken_out' not in told


async def test_a_note_marcel_forgets_is_gone_from_the_folder(members: Path) -> None:
    agent = marcel(members)
    await run(agent, ANN, remember('Ann likes tea.', 'drinks.md'))

    await run(agent, ANN, ('delete_memory', {'file': 'drinks.md'}))

    assert not (members / 'ann' / 'memory' / 'drinks.md').exists()


async def test_anns_memory_tools_never_reach_bens_notes(members: Path) -> None:
    ben = members / 'ben' / 'memory' / 'MEMORY.md'
    await run(marcel(members), BEN, remember('Ben keeps a secret.'))

    answer = await run(
        marcel(members),
        ANN,
        remember('Ann was here.'),
        ('read_memory', {'file': '../../ben/memory/MEMORY.md'}),
        ('read_memory', {'file': 'MEMORY.md'}),
        ('read_memory', {'file': str(ben)}),
        ('search_memory', {'query': 'secret'}),
        remember('Ann was here.', '../../ben/memory/MEMORY.md'),
    )

    # Every refusal names the path it was given, never what is in Ben's note.
    assert 'keeps' not in answer
    assert ben.read_text() == 'Ben keeps a secret.\n'
    assert _files(members) == ['.memory-operations.json', 'ann/memory/MEMORY.md', 'ben/memory/MEMORY.md']


async def test_the_model_is_sent_the_same_instructions_and_memory_tools_as_with_the_old_database(
    members: Path,
) -> None:
    """Otherwise the switch would make every member's next message start without the prompt cache."""

    async def sent(store: MemoryStore) -> tuple[str | None, list[ToolDefinition]]:
        seen: list[tuple[str | None, list[ToolDefinition]]] = []

        def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            seen.append((info.instructions, info.function_tools))
            return _next(messages, ())

        agent = build_agent(Settings(data_dir=members.parent), memory_store=store, toolsets=[])
        with agent.override(model=FunctionModel(reply)):
            await agent.run('Hi', deps=ANN)
        [first] = seen
        return first

    before = await sent(SqliteMemoryStore(database=members.parent / 'memory.sqlite'))
    after = await sent(memory_store(members))

    assert after == before
    assert {tool.name for tool in after[1]} >= {'read_memory', 'write_memory', 'delete_memory', 'search_memory'}


async def test_the_memory_folder_writes_nothing_outside_the_members_folder(members: Path, tmp_path: Path) -> None:
    folder = MemoryFolder(members)
    outside = tmp_path / 'outside.md'

    with pytest.raises(PermissionError, match=f"^'{outside.parent}' is outside the members folder$"):
        await folder.write_bytes(str(outside), b'Not here.')
    with pytest.raises(PermissionError, match=f"^'{tmp_path / 'elsewhere'}' is outside the members folder$"):
        await folder.make_dir(str(tmp_path / 'elsewhere'))

    assert not outside.exists()
    assert not (tmp_path / 'elsewhere').exists()
    assert _files(tmp_path) == []


async def test_the_memory_folder_answers_about_a_note_like_any_folder(members: Path) -> None:
    folder = MemoryFolder(members)
    note = str(members / 'ann' / 'memory' / 'MEMORY.md')

    missing = await folder.exists(note)
    await folder.write_bytes(note, b'Ann likes tea.')

    assert missing is False
    assert await folder.exists(note) is True
    entry = await folder.stat(note)
    assert (entry.name, entry.is_dir, entry.size) == ('MEMORY.md', False, 14)


async def test_a_note_that_leads_out_of_the_members_folder_is_not_written_through(
    members: Path, tmp_path: Path
) -> None:
    outside = tmp_path / 'outside.md'
    outside.write_text('Not for Marcel.')
    note = members / 'ann' / 'memory' / 'MEMORY.md'
    note.parent.mkdir(parents=True)
    note.symlink_to(outside)

    with pytest.raises(PermissionError, match=f"^'{tmp_path}' is outside the members folder$"):
        await MemoryFolder(members).write_bytes(str(note), b'Ann likes tea.')

    assert outside.read_text() == 'Not for Marcel.'
    assert note.is_symlink()


async def test_a_note_half_made_by_a_crash_is_never_shown_as_a_note(members: Path) -> None:
    """Such a file is hidden because its name starts the way the library's own staged files do."""
    memory = members / 'ann' / 'memory'
    memory.mkdir(parents=True)
    (memory / f'{STAGED}0a1b-MEMORY.md').write_text('Half a junk note.')

    answer = await run(marcel(members), ANN, ('search_memory', {'query': 'junk'}))

    assert 'junk note' not in answer
