"""Each member's own folder, and the AI's file tools on it.

The model is scripted: it calls the file tools the test names, one per step, and then answers
with every tool result it got in that turn. So a test sees exactly what the AI would have read.
"""

import os
from collections.abc import AsyncIterator, Generator
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
import pytest
from pydantic_ai import DeferredToolRequests, ModelRetry
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai.workspaces import WorkspaceRef
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent.agent import MarcelAgent, MemberDeps, build_agent
from marcel_agent.config import Settings
from marcel_agent.family import Assistant
from marcel_agent.files import MemberFolder
from tests.support.app_driver import start_marcel

pytestmark = pytest.mark.anyio

ANN = MemberDeps(
    member_id='ann',
    role='owner',
    daily_budget_usd=Decimal('5'),
    assistant=Assistant(),
)
BEN = MemberDeps(
    member_id='ben',
    role='member',
    daily_budget_usd=None,
    assistant=Assistant(),
)

type Call = tuple[str, dict[str, Any]]


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


@pytest.fixture
def ordinary_permissions() -> Generator[None]:
    """New folders are readable by everyone unless the code says otherwise, as on most servers."""
    before = os.umask(0o022)
    yield
    os.umask(before)


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A data folder in which Ben already keeps a private file, and Ann a mail that arrived."""
    folder = tmp_path / 'data'
    for member in ('ann', 'ben'):
        for part in ('inbox', 'work', 'outputs'):
            (folder / 'members' / member / part).mkdir(parents=True)
    (folder / 'members' / 'ben' / 'work' / 'diary.txt').write_text('Ben keeps this to himself\n')
    (folder / 'members' / 'ann' / 'inbox' / 'mail.txt').write_text('Dinner at eight\n')
    return folder


def _this_turn(messages: list[ModelMessage]) -> list[ModelMessage]:
    """The messages since the member's latest message: earlier turns do not count. What Marcel is told in the user's
    place, marked <system>, is no message of theirs: the hour, when it changes while a tool works, comes beside that
    tool's result (MAR-378)."""
    starts = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, ModelRequest)
        and any(type(part) is UserPromptPart and not str(part.content).startswith('<system>') for part in message.parts)
    ]
    return messages[starts[-1] :]


def _results(messages: list[ModelMessage]) -> list[str]:
    """What the tools told the model this turn, refusals included, in order."""
    return [
        str(part.content)
        for message in _this_turn(messages)
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]


def _next(messages: list[ModelMessage], calls: tuple[Call, ...]) -> ModelResponse:
    done = sum(isinstance(message, ModelResponse) for message in _this_turn(messages))
    if done < len(calls):
        name, args = calls[done]
        return ModelResponse(parts=[ToolCallPart(name, args)])
    return ModelResponse(parts=[TextPart('\n---\n'.join(_results(messages)) or 'No tools used.')])


def calling(*calls: Call) -> FunctionModel:
    """A model that calls these tools in order, one per step, then answers with what they said."""

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return _next(messages, calls)

    return FunctionModel(reply)


def streaming(*calls: Call) -> FunctionModel:
    """The same, streamed the way the app's endpoint asks for it."""

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        [part] = _next(messages, calls).parts
        if isinstance(part, TextPart):
            yield part.content
        else:
            assert isinstance(part, ToolCallPart)
            yield {0: DeltaToolCall(name=part.tool_name, json_args=part.args_as_json_str())}

    return FunctionModel(stream_function=reply)


def marcel_with_files(data_dir: Path, toolsets: list[FunctionToolset[MemberDeps]] | None = None) -> MarcelAgent:
    return build_agent(Settings(data_dir=data_dir), memory_store=InMemoryMemoryStore(), toolsets=toolsets or [])


async def run(agent: MarcelAgent, deps: MemberDeps, *calls: Call) -> str:
    """One turn in which the model makes these calls. Returns its answer: every tool result, in order."""
    with agent.override(model=calling(*calls)):
        result = await agent.run('Please', deps=deps)
    assert isinstance(result.output, str), result.output
    return result.output


def read(path: str) -> Call:
    return ('read_file', {'path': path})


def write(path: str, content: str) -> Call:
    return ('write_file', {'path': path, 'content': content})


def outside(path: str) -> str:
    """What the model is told about a path outside the member's folder: the path as it wrote it, and
    never the server's own folders (WS-1b)."""
    return f"`{path}` is outside the member's folder. The file tools reach only inbox/, work/ and outputs/ in it."


# One read that works between two refused ones. The library ends the turn when the same tool is
# refused twice in a row, so the tests that try several ways in keep the turn going like this.
HARMLESS = read('inbox/mail.txt')
HARMLESS_RESULT = '[inbox/mail.txt | 1 lines]\n     1\tDinner at eight\n'


# What a member can do in their own folder.


async def test_a_member_reads_what_is_in_their_own_folder(data_dir: Path) -> None:
    answer = await run(marcel_with_files(data_dir), ANN, ('list_directory', {'path': '.'}), read('inbox/mail.txt'))

    assert answer == 'inbox/\noutputs/\nwork/\n---\n' + HARMLESS_RESULT


async def test_a_member_writes_and_edits_in_work_and_outputs_without_being_asked(data_dir: Path) -> None:
    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        write('work/plan.txt', 'buy milk\n'),
        ('edit_file', {'path': 'work/plan.txt', 'old_text': 'milk', 'new_text': 'bread'}),
        write('outputs/list.txt', 'bread\n'),
        ('create_directory', {'path': 'work/photos'}),
    )

    ann = data_dir / 'members' / 'ann'
    assert (ann / 'work' / 'plan.txt').read_text() == 'buy bread\n'
    assert (ann / 'outputs' / 'list.txt').read_text() == 'bread\n'
    assert (ann / 'work' / 'photos').is_dir()
    assert answer.count('\n---\n') == 3
    assert answer.startswith('Wrote 9 chars (1 lines) to work/plan.txt.')


async def test_the_inbox_can_be_read_but_not_changed(data_dir: Path) -> None:
    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        write('inbox/mail.txt', 'changed'),
        HARMLESS,
        ('edit_file', {'path': 'inbox/mail.txt', 'old_text': 'eight', 'new_text': 'nine'}),
        write('work/fine.txt', 'fine'),
        write('inbox/new.txt', 'planted'),
    )

    inbox = data_dir / 'members' / 'ann' / 'inbox'
    assert sorted(path.name for path in inbox.iterdir()) == ['mail.txt']
    assert (inbox / 'mail.txt').read_text() == 'Dinner at eight\n'
    assert answer.split('\n---\n')[::2] == [
        "Path 'inbox/mail.txt' is protected (matches 'inbox').",
        "Path 'inbox/mail.txt' is protected (matches 'inbox').",
        "Path 'inbox/new.txt' is protected (matches 'inbox').",
    ]
    assert (inbox.parent / 'work' / 'fine.txt').read_text() == 'fine'


async def test_nothing_is_written_beside_the_three_folders(data_dir: Path) -> None:
    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        write('notes.txt', 'loose'),
        HARMLESS,
        ('create_directory', {'path': 'photos'}),
    )

    assert sorted(path.name for path in (data_dir / 'members' / 'ann').iterdir()) == ['inbox', 'outputs', 'work']
    assert answer.split('\n---\n')[::2] == [
        "Path 'notes.txt' does not match any allowed pattern.",
        "Path 'photos' does not match any allowed pattern.",
    ]


async def test_a_file_beside_the_three_folders_is_not_read_either(data_dir: Path) -> None:
    (data_dir / 'members' / 'ann' / 'stray.txt').write_text('put here by hand')

    answer = await run(marcel_with_files(data_dir), ANN, read('stray.txt'), ('list_directory', {'path': '.'}))

    assert answer == "Path 'stray.txt' does not match any allowed pattern.\n---\ninbox/\noutputs/\nwork/"


async def test_the_members_conversation_database_cannot_be_read_or_overwritten_with_the_file_tools(
    data_dir: Path,
) -> None:
    # DATA-2: the conversation is a database in the member's folder, reached only through the store.
    # Written over by a file tool, the conversation would be lost.
    database = data_dir / 'members' / 'ann' / 'conversation.sqlite'
    database.write_bytes(b'SQLite format 3')

    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        read('conversation.sqlite'),
        write('conversation.sqlite', 'gone'),
        ('edit_file', {'path': 'conversation.sqlite', 'old_text': 'SQLite', 'new_text': 'gone'}),
    )

    assert database.read_bytes() == b'SQLite format 3'
    assert answer.split('\n---\n') == ["Path 'conversation.sqlite' does not match any allowed pattern."] * 3


@pytest.mark.usefixtures('ordinary_permissions')
async def test_a_members_folder_is_made_when_first_needed_and_closed_to_others(tmp_path: Path) -> None:
    data_dir = tmp_path / 'data'
    agent = marcel_with_files(data_dir)

    with agent.override(model=calling()):
        await agent.run('Hi', deps=ANN)
    nothing_yet = data_dir.exists()
    answer = await run(agent, ANN, ('list_directory', {'path': '.'}))

    assert nothing_yet is False
    assert [folder.name for folder in data_dir.iterdir()] == ['members']
    assert answer == 'inbox/\noutputs/\nwork/'
    members = data_dir / 'members'
    made = [members, members / 'ann', members / 'ann' / 'inbox', members / 'ann' / 'work', members / 'ann' / 'outputs']
    assert {str(folder.relative_to(data_dir)): folder.stat().st_mode & 0o777 for folder in made} == {
        'members': 0o700,
        'members/ann': 0o700,
        'members/ann/inbox': 0o700,
        'members/ann/work': 0o700,
        'members/ann/outputs': 0o700,
    }


async def test_searching_finds_what_is_in_the_members_own_folder(data_dir: Path) -> None:
    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        ('search_files', {'pattern': 'eight'}),
        ('find_files', {'pattern': '**/*.txt'}),
    )

    assert answer == '[1 matching line in 1 file]\ninbox/mail.txt:1:Dinner at eight\n---\ninbox/mail.txt'


async def test_the_file_tools_start_no_program_on_the_server(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Marcel runs code only in a sandbox. Searching could otherwise run grep or find on the server."""
    started: list[object] = []

    async def no_programs(command: object, **options: object) -> None:
        started.append(command)
        raise AssertionError(f'a program was started: {command}')

    monkeypatch.setattr(anyio, 'open_process', no_programs)

    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        ('search_files', {'pattern': 'eight'}),
        ('file_info', {'path': 'inbox/mail.txt'}),
    )

    assert started == []
    assert answer.startswith('[1 matching line in 1 file]\ninbox/mail.txt:1:Dinner at eight\n---\npath: inbox/mail.txt')


# One member can never reach another's folder.


async def test_a_path_that_climbs_out_does_not_reach_another_members_folder(data_dir: Path) -> None:
    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        read('../ben/work/diary.txt'),
        HARMLESS,
        ('list_directory', {'path': '../ben'}),
        HARMLESS,
        write('../ben/work/diary.txt', 'overwritten'),
        HARMLESS,
        ('search_files', {'pattern': 'Ben', 'path': '..'}),
    )

    assert 'Ben keeps this' not in answer
    assert (data_dir / 'members' / 'ben' / 'work' / 'diary.txt').read_text() == 'Ben keeps this to himself\n'
    assert answer.split('\n---\n')[::2] == [
        outside('../ben/work/diary.txt'),
        outside('../ben'),
        outside('../ben/work/diary.txt'),
        outside('..'),
    ]


async def test_an_absolute_path_does_not_reach_another_members_folder(data_dir: Path) -> None:
    diary = data_dir / 'members' / 'ben' / 'work' / 'diary.txt'

    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        read(str(diary)),
        HARMLESS,
        write(str(diary), 'overwritten'),
        HARMLESS,
        ('find_files', {'pattern': '*', 'path': str(diary.parent)}),
    )

    assert 'Ben keeps this' not in answer
    assert diary.read_text() == 'Ben keeps this to himself\n'
    assert answer.split('\n---\n')[::2] == [outside(str(diary)), outside(str(diary)), outside(str(diary.parent))]


async def test_a_symlink_does_not_reach_another_members_folder(data_dir: Path) -> None:
    (data_dir / 'members' / 'ann' / 'work' / 'shortcut').symlink_to(data_dir / 'members' / 'ben')

    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        read('work/shortcut/work/diary.txt'),
        HARMLESS,
        write('work/shortcut/work/diary.txt', 'overwritten'),
        HARMLESS,
        ('search_files', {'pattern': 'Ben'}),
        ('find_files', {'pattern': '**/diary.txt'}),
    )

    assert 'Ben keeps this' not in answer
    assert (data_dir / 'members' / 'ben' / 'work' / 'diary.txt').read_text() == 'Ben keeps this to himself\n'
    [read_refused, _, write_refused, _, searched, found] = answer.split('\n---\n')
    assert read_refused == outside('work/shortcut/work/diary.txt')
    assert write_refused == outside('work/shortcut/work/diary.txt')
    assert searched == 'No matches found.'
    assert found == 'No matches found.'


async def test_guessing_another_members_id_finds_nothing(data_dir: Path) -> None:
    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        read('ben/work/diary.txt'),
        HARMLESS,
        read('members/ben/work/diary.txt'),
        HARMLESS,
        write('work/../../ben/work/diary.txt', 'overwritten'),
    )

    assert 'Ben keeps this' not in answer
    assert (data_dir / 'members' / 'ben' / 'work' / 'diary.txt').read_text() == 'Ben keeps this to himself\n'
    [first, second, third] = answer.split('\n---\n')[::2]
    assert first == "Path 'ben/work/diary.txt' does not match any allowed pattern."
    assert second == "Path 'members/ben/work/diary.txt' does not match any allowed pattern."
    assert third == outside('work/../../ben/work/diary.txt')


async def test_a_few_refused_paths_in_a_row_do_not_end_the_turn(data_dir: Path) -> None:
    # WS-1b: Marcel can try another way, as long as it finds the right path within three tries.
    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        read('../ben/work/diary.txt'),
        read('/etc/hosts'),
        read('..'),
        HARMLESS,
    )

    assert answer.split('\n---\n') == [
        outside('../ben/work/diary.txt'),
        outside('/etc/hosts'),
        outside('..'),
        HARMLESS_RESULT,
    ]


async def test_a_file_tools_other_refusal_is_not_called_outside_even_with_the_full_path(data_dir: Path) -> None:
    """Marcel may know the folder's full path from an older answer; a refusal for another reason stays as it is."""
    plan = os.path.realpath(data_dir / 'members' / 'ann' / 'work' / 'plan.txt')
    (data_dir / 'members' / 'ann' / 'work' / 'plan.txt').write_text('buy milk\n')

    answer = await run(
        marcel_with_files(data_dir),
        ANN,
        ('edit_file', {'path': plan, 'old_text': 'eggs', 'new_text': 'bread'}),
        HARMLESS,
    )

    assert answer.split('\n---\n')[0] == f'old_text not found in {plan}. No changes were written.'


async def test_a_member_folder_kept_on_another_disk_is_not_named_either(data_dir: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / 'bigger-disk' / 'ann'
    (data_dir / 'members' / 'ann').rename(elsewhere.parent.mkdir() or elsewhere)
    (data_dir / 'members' / 'ann').symlink_to(elsewhere)

    answer = await run(marcel_with_files(data_dir), ANN, read('../ben/work/diary.txt'), HARMLESS)

    assert answer.split('\n---\n') == [outside('../ben/work/diary.txt'), HARMLESS_RESULT]


async def test_another_tools_retry_is_passed_on_as_it_is(data_dir: Path) -> None:
    """Only the file tools' refusals are reworded; a connection's own words reach the model unchanged."""
    members = os.path.realpath(data_dir / 'members')
    asked: list[str] = []
    other = FunctionToolset[MemberDeps]()

    @other.tool_plain
    def look_up(path: str) -> str:
        asked.append(path)
        if len(asked) == 1:
            raise ModelRetry(f'{members} is busy')
        return 'Found it'

    answer = await run(
        marcel_with_files(data_dir, [other]), ANN, ('look_up', {'path': 'x'}), ('look_up', {'path': 'x'})
    )

    assert answer == f'{members} is busy\n---\nFound it'


@pytest.mark.parametrize('member_id', ['..', '.', '', 'ann/../ben', '/etc'])
async def test_a_member_id_that_is_not_a_plain_name_gets_no_folder(data_dir: Path, member_id: str) -> None:
    """Ids come from the family file, not the model; this guards against a bad entry in it."""
    odd = MemberDeps(
        member_id=member_id,
        role='member',
        daily_budget_usd=None,
        assistant=Assistant(),
    )
    agent = marcel_with_files(data_dir)

    with agent.override(model=calling(read('work/diary.txt'))), pytest.raises(ValueError, match='member id'):
        await agent.run('Please', deps=odd)

    assert sorted(path.name for path in (data_dir / 'members').iterdir()) == ['ann', 'ben']


async def test_each_member_gets_their_own_folder_through_the_app(data_dir: Path) -> None:
    """The folder is picked by who signed in on the phone, never by anything the model says."""
    (data_dir / 'members' / 'ann' / 'work' / 'note.txt').write_text("Ann's note\n")
    (data_dir / 'members' / 'ben' / 'work' / 'note.txt').write_text("Ben's note\n")

    with (
        start_marcel(Settings(data_dir=data_dir)) as marcel,
        marcel.agent.override(model=streaming(read('work/note.txt'))),
    ):
        for_ann = marcel.say('ann', 'Read my note')
        for_ben = marcel.say('ben', 'Read my note')

    assert for_ann == "[work/note.txt | 1 lines]\n     1\tAnn's note\n"
    assert for_ben == "[work/note.txt | 1 lines]\n     1\tBen's note\n"


# What the model is told.


async def test_the_instructions_stay_the_same_for_every_member(data_dir: Path) -> None:
    """A line naming the member's folder would change the text sent on every turn, per member."""
    seen: list[str | None] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions)
        return _next(messages, (('list_directory', {'path': '.'}),))

    agent = marcel_with_files(data_dir)
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Hi', deps=ANN)
        await agent.run('Hi', deps=BEN)

    assert len(set(seen)) == 1
    assert str(data_dir) not in str(seen[0])
    assert 'working directory' not in str(seen[0])


async def test_the_file_tools_say_where_they_work_and_other_tools_are_left_alone(data_dir: Path) -> None:
    seen: dict[str, str | None] = {}
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain
    def ping() -> str:
        """Answer a ping."""
        return 'pong'

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.update({tool.name: tool.description for tool in info.function_tools})
        return ModelResponse(parts=[TextPart('ok')])

    agent = marcel_with_files(data_dir, [tools])
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Hi', deps=ANN)

    folder = (
        "Paths are relative to the member's own folder: inbox/ holds what arrived and is read-only; "
        'work/ and outputs/ can be written.'
    )
    file_tools = [
        'read_file',
        'write_file',
        'edit_file',
        'list_directory',
        'search_files',
        'find_files',
        'create_directory',
        'file_info',
    ]
    assert sorted(name for name, description in seen.items() if folder in str(description)) == sorted(file_tools)
    assert seen['ping'] == 'Answer a ping.'
    assert 'delete_file' not in seen


async def test_writing_a_file_does_not_pause_the_turn_to_ask(data_dir: Path) -> None:
    """File work inside the member's own folder needs no approval; only a file leaving it will."""
    agent = marcel_with_files(data_dir)

    with agent.override(model=calling(write('outputs/a.txt', 'a'))):
        result = await agent.run('Please', deps=ANN)

    assert not isinstance(result.output, DeferredToolRequests)
    assert (data_dir / 'members' / 'ann' / 'outputs' / 'a.txt').read_text() == 'a'


async def test_a_conversation_carries_on_after_the_data_folder_moves(data_dir: Path, tmp_path: Path) -> None:
    """The model library remembers which folder a conversation used. Moving the data folder keeps it the same one."""
    agent = marcel_with_files(data_dir)
    with agent.override(model=calling(read('inbox/mail.txt'))):
        first = await agent.run('Please', deps=ANN)
    moved = tmp_path / 'moved'
    data_dir.rename(moved)

    agent = marcel_with_files(moved)
    with agent.override(model=calling(read('inbox/mail.txt'))):
        second = await agent.run('Again', deps=ANN, message_history=first.all_messages())

    assert second.output == HARMLESS_RESULT


async def test_a_conversation_names_its_folder_by_member_and_not_by_where_it_is(data_dir: Path) -> None:
    """This name is kept with every conversation. Changing it would stop every member's conversation."""
    agent = marcel_with_files(data_dir)

    with agent.override(model=calling(read('inbox/mail.txt'))):
        result = await agent.run('Please', deps=ANN)

    [kept] = {message.workspace_ref for message in result.all_messages() if isinstance(message, ModelResponse)}
    assert kept == WorkspaceRef(provider='marcel-member-folder', id='ann')


async def test_a_link_that_leads_nowhere_is_not_found(data_dir: Path) -> None:
    work = data_dir / 'members' / 'ann' / 'work'
    (work / 'gone.txt').symlink_to(work / 'deleted-long-ago.txt')
    (work / 'here.txt').write_text('here')

    answer = await run(marcel_with_files(data_dir), ANN, ('find_files', {'pattern': 'work/*'}))

    assert answer == 'work/here.txt'


async def test_a_members_folder_cannot_be_deleted_through_it(data_dir: Path) -> None:
    """None of Marcel's file tools deletes; the folder itself refuses as well, should one ever try."""
    folder = MemberFolder(data_dir / 'members', 'ann')

    with pytest.raises(PermissionError, match=r"^Marcel's file tools do not delete$"):
        await folder.remove(str(data_dir / 'members' / 'ann' / 'inbox' / 'mail.txt'))

    assert (data_dir / 'members' / 'ann' / 'inbox' / 'mail.txt').read_text() == 'Dinner at eight\n'
