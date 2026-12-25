"""DATA-4: a member's data to take along, made on request as plain files."""

import asyncio
import os
import re
import shutil
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai import Conversation
from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelSource,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai_harness.conversation_store import SqliteConversationStore

from marcel_agent import export as export_module
from marcel_agent.cut_off import CutOffPart
from marcel_agent.export import ExportError, as_markdown, export, main
from marcel_agent.job_runs import JobNotePart
from marcel_agent.pictures import picture_line
from marcel_agent.side_chats import SideChatNotePart
from tests.support.app_driver import AppDriver
from tests.unit.test_job_lines import asked, schedule
from tests.unit.test_pictures import SVG, marcel_with_files, shown, write_and_show

BRUSSELS = ZoneInfo('Europe/Brussels')
SIX_PM = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)
"""18:00 in Brussels."""


def entries(*messages: ModelMessage) -> list[ConversationEntry]:
    return [
        ConversationEntry(id=f'entry-{n}', parent_id=f'entry-{n - 1}' if n else None, message=message)
        for n, message in enumerate(messages)
    ]


def asked_at(text: str, when: datetime) -> ModelRequest:
    return ModelRequest(parts=[UserPromptPart(text, timestamp=when)], timestamp=when)


def answered_at(text: str, when: datetime) -> ModelResponse:
    return ModelResponse(parts=[TextPart(text)], timestamp=when)


def written(*messages: ModelMessage, title: str = "Ann's conversation with Marcel") -> str:
    return as_markdown(entries(*messages), title=title, member='Ann', assistant='Marcel', timezone=BRUSSELS)


def test_what_the_member_and_marcel_said_is_written_under_its_day_with_the_time() -> None:
    assert written(
        asked_at('What time is it?', SIX_PM),
        answered_at('It is six.\n\nTime for dinner.', SIX_PM.replace(minute=1)),
    ) == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '## Monday 14 December 2026\n'
        '\n'
        '**Ann**, 18:00\n'
        '\n'
        'What time is it?\n'
        '\n'
        '**Marcel**, 18:01\n'
        '\n'
        'It is six.\n'
        '\n'
        'Time for dinner.\n'
    )


def test_each_day_in_the_familys_time_zone_gets_its_own_heading() -> None:
    late = datetime(2026, 12, 14, 22, 30, tzinfo=UTC)  # 23:30 in Brussels
    later = datetime(2026, 12, 14, 23, 30, tzinfo=UTC)  # 00:30 the next day in Brussels

    assert written(asked_at('Still up?', late), answered_at('Yes.', late), asked_at('Now?', later)) == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '## Monday 14 December 2026\n'
        '\n'
        '**Ann**, 23:30\n'
        '\n'
        'Still up?\n'
        '\n'
        '**Marcel**, 23:30\n'
        '\n'
        'Yes.\n'
        '\n'
        '## Tuesday 15 December 2026\n'
        '\n'
        '**Ann**, 00:30\n'
        '\n'
        'Now?\n'
    )


def test_a_message_kept_without_a_time_is_written_without_one() -> None:
    untimed = ModelRequest(parts=[UserPromptPart('Hello')], timestamp=None)

    assert written(untimed, answered_at('Hi.', SIX_PM)) == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '**Ann**\n'
        '\n'
        'Hello\n'
        '\n'
        '## Monday 14 December 2026\n'
        '\n'
        '**Marcel**, 18:00\n'
        '\n'
        'Hi.\n'
    )


def test_the_tools_marcel_used_are_named_and_what_they_returned_is_left_out() -> None:
    call = ToolCallPart('weather_forecast', {'days': 2}, tool_call_id='call-1')
    result = ToolReturnPart('weather_forecast', 'Rain all day, 4 degrees.', tool_call_id='call-1')

    assert written(
        ModelResponse(parts=[TextPart('Let me look.'), call], timestamp=SIX_PM),
        ModelRequest(parts=[result], timestamp=SIX_PM),
        answered_at('Bring an umbrella.', SIX_PM),
    ) == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '## Monday 14 December 2026\n'
        '\n'
        '**Marcel**, 18:00\n'
        '\n'
        'Let me look.\n'
        '\n'
        '*Marcel used weather_forecast.*\n'
        '\n'
        '**Marcel**, 18:00\n'
        '\n'
        'Bring an umbrella.\n'
    )


def test_a_picture_marcel_showed_is_named_by_where_it_lies_in_the_copy() -> None:
    call = ToolCallPart('show_picture', {'path': 'outputs/a.svg'}, tool_call_id='call-1')
    line = picture_line('a.svg', 'svg')
    result = ToolReturnPart(
        'show_picture', 'The person now sees outputs/a.svg in the conversation.', tool_call_id='call-1', metadata=line
    )

    assert written(
        ModelResponse(parts=[call], timestamp=SIX_PM), ModelRequest(parts=[result], timestamp=SIX_PM)
    ).endswith('*Marcel used show_picture.*\n\n> A picture, 18:00: outputs/a.svg\n')


def test_a_picture_the_member_sent_is_named_beside_their_words() -> None:
    picture = BinaryContent(data=b'\x89PNG', media_type='image/png')
    message = ModelRequest(parts=[UserPromptPart(['Look at this', picture, 'and this'])], timestamp=SIX_PM)

    assert written(message) == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '## Monday 14 December 2026\n'
        '\n'
        '**Ann**, 18:00\n'
        '\n'
        'Look at this\n'
        '\n'
        '*(a picture)*\n'
        '\n'
        'and this\n'
    )


def test_a_file_the_member_sent_that_is_no_picture_is_named_as_a_file() -> None:
    letter = BinaryContent(data=b'%PDF', media_type='application/pdf')
    message = ModelRequest(parts=[UserPromptPart(['Read this', letter])], timestamp=SIX_PM)

    assert written(message).endswith('**Ann**, 18:00\n\nRead this\n\n*(a file)*\n')


def test_a_note_from_a_side_chat_and_what_a_job_answered_are_quoted() -> None:
    side_note = SideChatNotePart(
        content='Book the dentist.\n\nOn Friday.',
        source=ModelSource('side_chat'),
        side_chat_id='side-1',
        title='Teeth',
    )
    job_note = JobNotePart(content='The bins go out tonight.', source=ModelSource('job'), instruction='Bins')

    assert written(
        ModelRequest(parts=[side_note], timestamp=SIX_PM), ModelRequest(parts=[job_note], timestamp=SIX_PM)
    ) == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '## Monday 14 December 2026\n'
        '\n'
        '> Sent from the side chat "Teeth", 18:00\n'
        '>\n'
        '> Book the dentist.\n'
        '>\n'
        '> On Friday.\n'
        '\n'
        '> Done for the job "Bins", 18:00\n'
        '>\n'
        '> The bins go out tonight.\n'
    )


def test_the_line_about_a_reply_that_was_cut_off_is_quoted() -> None:
    line = CutOffPart(content='It was cut off.', source=ModelSource('any'), run='r')

    assert written(ModelRequest(parts=[line], timestamp=SIX_PM)).endswith('2026\n\n> It was cut off.\n')


def test_a_note_from_a_side_chat_that_had_no_name_yet_says_so() -> None:
    note = SideChatNotePart(content='This picture.', source=ModelSource('side_chat'), side_chat_id='side-1', title=None)

    assert written(ModelRequest(parts=[note], timestamp=SIX_PM)).endswith(
        '> Sent from a side chat, 18:00\n>\n> This picture.\n'
    )


def test_a_conversation_without_messages_says_so() -> None:
    assert written(title='Teeth') == '# Teeth\n\nNo messages yet.\n'


# The command, on a family made through the app.


@pytest.fixture
def ordinary_permissions() -> Generator[None]:
    """The usual umask, so the copy's modes come from the code and not from the test's machine."""
    before = os.umask(0o022)
    yield
    os.umask(before)


def take_along(marcel: AppDriver, member: str, to: Path) -> Path:
    members = marcel.conversations.members_dir
    return export(member, to, family=marcel.family, data=members, members=members, timezone=BRUSSELS)


def tree(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob('*'))


def untimed(text: str) -> str:
    """The Markdown with each day and time left out: the app's messages are stamped with the real clock."""
    return re.sub(r', \d\d:\d\d', '', re.sub(r'## \w+ \d+ \w+ \d{4}', '## (day)', text))


def test_the_folder_holds_the_conversation_the_side_chats_and_a_copy_of_the_members_files(
    marcel: AppDriver, tmp_path: Path
) -> None:
    marcel.say('ann', 'Hello Marcel')
    asked(marcel, schedule())
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Which dentist?')
    marcel.send_to_the_conversation('ann', side, 'Book Dr. Peeters.')
    ann = marcel.conversations.members_dir / 'ann'
    (ann / 'work').mkdir()
    (ann / 'work' / 'plan.txt').write_text('buy bread')
    (ann / 'memory').mkdir()
    (ann / 'memory' / 'MEMORY.md').write_text('- Ann likes Brouilly.\n')
    (ann / '.pydantic-ai-harness').mkdir()
    (ann / '.pydantic-ai-harness' / 'long.txt').write_text('a long tool result')
    # SQLite's side files beside the database are not copied; such names deeper down are the member's own.
    (ann / 'conversation.sqlite-wal').write_bytes(b'')
    (ann / 'conversation.sqlite-journal').write_bytes(b'')
    (ann / 'work' / '.draft.txt').write_text('a draft')
    (ann / 'memory' / 'conversation.sqlite.txt').write_text('my own')

    folder = take_along(marcel, 'ann', tmp_path / 'ann-to-take-along')

    assert folder == tmp_path / 'ann-to-take-along'
    assert tree(folder) == [
        'conversation.md',
        'jobs.json',
        'memory',
        'memory/MEMORY.md',
        'memory/conversation.sqlite.txt',
        'side-chats',
        'side-chats/01 Which dentist.md',
        'work',
        'work/.draft.txt',
        'work/plan.txt',
    ]
    assert (folder / 'work' / 'plan.txt').read_text() == 'buy bread'
    assert (folder / 'memory' / 'MEMORY.md').read_text() == '- Ann likes Brouilly.\n'
    assert untimed((folder / 'conversation.md').read_text()) == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '## (day)\n'
        '\n'
        '**Ann**\n'
        '\n'
        'Hello Marcel\n'
        '\n'
        '**Marcel**\n'
        '\n'
        'Heard 1. Last: Hello Marcel\n'
        '\n'
        '**Ann**\n'
        '\n'
        'Please\n'
        '\n'
        '*Marcel used schedule_job.*\n'
        '\n'
        '> Job added: every Monday at 08:00, first on Monday 21 December 2026. Remind Ann to put the bins out.\n'
        '\n'
        '**Marcel**\n'
        '\n'
        'Done: every Monday at 08:00, first on Monday 21 December 2026. Its id is '
        f'{marcel.jobs.of("ann")[0].id}.\n'
        '\n'
        '> Sent from the side chat "Which dentist?"\n'
        '>\n'
        '> Book Dr. Peeters.\n'
    )
    assert untimed((folder / 'side-chats' / '01 Which dentist.md').read_text()) == (
        '# Which dentist?\n\n## (day)\n\n**Ann**\n\nWhich dentist?\n\n**Marcel**\n\nHeard 1. Last: Which dentist?\n'
    )


def test_a_picture_marcel_showed_is_named_in_the_conversation_and_copied_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with marcel_with_files(tmp_path, monkeypatch) as marcel:
        shown(marcel, *write_and_show())

        folder = take_along(marcel, 'ann', tmp_path / 'ann-to-take-along')

    assert '> A picture: outputs/chart.svg\n' in untimed((folder / 'conversation.md').read_text())
    assert (folder / 'outputs' / 'chart.svg').read_text() == SVG


def test_the_members_own_assistant_name_is_used(marcel: AppDriver, tmp_path: Path) -> None:
    marcel.family.change_assistant('ann', name='Juno')
    marcel.say('ann', 'Hello')

    text = (take_along(marcel, 'ann', tmp_path / 'out') / 'conversation.md').read_text()

    assert untimed(text).startswith("# Ann's conversation with Juno\n\n## (day)\n\n**Ann**\n\nHello\n\n**Juno**\n")


def test_side_chats_are_numbered_in_the_order_they_were_last_used_and_named_safely(
    marcel: AppDriver, tmp_path: Path
) -> None:
    first = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', first, 'Trip to ../../Paris?')
    second = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', second, '???')
    marcel.say_on_the_side('ann', first, 'And Lyon')

    folder = take_along(marcel, 'ann', tmp_path / 'out')

    assert tree(folder / 'side-chats') == ['01 side chat.md', '02 Trip to Paris.md']


def test_a_side_chat_with_nothing_said_yet_is_written_without_a_name(marcel: AppDriver, tmp_path: Path) -> None:
    marcel.start_side_chat('ann')

    folder = take_along(marcel, 'ann', tmp_path / 'out')

    assert (folder / 'side-chats' / '01 Side chat.md').read_text() == '# Side chat\n\nNo messages yet.\n'


def test_a_link_in_the_members_folder_is_copied_as_a_link_not_followed(marcel: AppDriver, tmp_path: Path) -> None:
    secret = tmp_path / 'outside.txt'
    secret.write_text("not the member's")
    secret.chmod(0o644)
    work = marcel.conversations.members_dir / 'ann' / 'work'
    work.mkdir(parents=True)
    (work / 'elsewhere').symlink_to(secret)

    folder = take_along(marcel, 'ann', tmp_path / 'out')

    assert (folder / 'work' / 'elsewhere').readlink() == secret
    assert secret.stat().st_mode & 0o777 == 0o644


@pytest.mark.usefixtures('ordinary_permissions')
def test_a_member_who_never_talked_to_marcel_gets_an_empty_conversation_and_the_data_folder_is_left_alone(
    marcel: AppDriver, tmp_path: Path
) -> None:
    members = marcel.conversations.members_dir
    before = tree(members)

    folder = take_along(marcel, 'ben', tmp_path / 'out')

    assert tree(folder) == ['conversation.md']
    assert (folder / 'conversation.md').read_text() == "# Ben's conversation with Marcel\n\nNo messages yet.\n"
    assert tree(members) == before
    assert (folder.stat().st_mode & 0o777, (folder / 'conversation.md').stat().st_mode & 0o777) == (0o700, 0o600)


def test_a_folder_that_already_exists_is_never_written_over(marcel: AppDriver, tmp_path: Path) -> None:
    marcel.say('ann', 'Hello')
    there = tmp_path / 'out'
    there.mkdir()
    (there / 'keep.txt').write_text('mine')

    with pytest.raises(ExportError, match=rf'^{re.escape(str(there))} already exists: name a folder that does not$'):
        take_along(marcel, 'ann', there)

    assert tree(there) == ['keep.txt']


def test_a_folder_in_a_members_folder_is_refused_so_no_member_can_reach_anothers_copy(
    marcel: AppDriver, tmp_path: Path
) -> None:
    marcel.say('ann', 'Hello')
    marcel.say('ben', 'Hello')
    inside = marcel.conversations.members_dir / 'ben' / 'work' / 'ann'
    before = tree(marcel.conversations.members_dir)

    with pytest.raises(
        ExportError, match=rf'^{re.escape(str(inside))} is in the data folder: name a folder outside it$'
    ):
        take_along(marcel, 'ann', inside)

    assert tree(marcel.conversations.members_dir) == before


def test_a_copy_that_fails_halfway_leaves_no_folder_behind(marcel: AppDriver, tmp_path: Path) -> None:
    work = marcel.conversations.members_dir / 'ann' / 'work'
    work.mkdir(parents=True)
    unreadable = work / 'plan.txt'
    unreadable.write_text('buy bread')
    unreadable.chmod(0o000)

    try:
        with pytest.raises(shutil.Error):
            take_along(marcel, 'ann', tmp_path / 'out')
    finally:
        unreadable.chmod(0o600)

    assert not (tmp_path / 'out').exists()


def test_a_conversation_the_app_does_not_list_as_a_side_chat_is_left_out(marcel: AppDriver, tmp_path: Path) -> None:
    store = marcel.conversations.of('ann')
    said: list[ModelMessage] = [asked_at('Half made', SIX_PM)]
    asyncio.run(store.save(Conversation(conversation_id='not-marked', messages=said), scope='ann'))

    folder = take_along(marcel, 'ann', tmp_path / 'out')

    assert tree(folder) == ['conversation.md']


def test_a_member_the_family_does_not_have_is_refused(marcel: AppDriver, tmp_path: Path) -> None:
    with pytest.raises(ExportError, match=r"^The family has no member with the id 'zoe'\.$"):
        take_along(marcel, 'zoe', tmp_path / 'out')

    assert not (tmp_path / 'out').exists()


@pytest.mark.usefixtures('ordinary_permissions')
def test_the_copy_is_readable_by_the_owner_only(marcel: AppDriver, tmp_path: Path) -> None:
    marcel.say('ann', 'Hello')
    side = marcel.start_side_chat('ann')
    marcel.say_on_the_side('ann', side, 'Aside')
    (marcel.conversations.members_dir / 'ann' / 'work').mkdir(mode=0o755)
    (marcel.conversations.members_dir / 'ann' / 'work' / 'plan.txt').write_text('buy bread')

    folder = take_along(marcel, 'ann', tmp_path / 'out')

    modes = {path: (folder / path).stat().st_mode & 0o777 for path in ['.', *tree(folder)]}
    assert modes == {
        '.': 0o700,
        'conversation.md': 0o600,
        'side-chats': 0o700,
        'side-chats/01 Aside.md': 0o600,
        'work': 0o700,
        'work/plan.txt': 0o600,
    }


def test_the_command_writes_the_members_folder_in_the_familys_time_zone_and_says_where(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tmp_path / 'data'
    ann = data / 'members' / 'ann'
    (ann / 'work').mkdir(parents=True)
    (ann / 'work' / 'plan.txt').write_text('buy bread')
    (data / 'family.json').write_text(
        '[{"id": "ann", "name": "Ann", "role": "owner", "token_sha256": "x", "connections_token": "y"}]'
    )

    async def kept() -> None:
        store = SqliteConversationStore(database=ann / 'conversation.sqlite')
        said = [asked_at('Up early?', SIX_PM), answered_at('Always.', SIX_PM)]
        await store.save(Conversation(conversation_id='ann', messages=said), scope='ann')
        await store.save(Conversation(conversation_id='side-1', messages=said), scope='ann')
        await store.update('side-1', title='Mornings', metadata={'kind': 'side_chat'}, scope='ann')

    asyncio.run(kept())
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))
    # 17:00 in London is 07:00 the next day on Kiritimati.
    monkeypatch.setenv('MARCEL_TIMEZONE', 'Pacific/Kiritimati')

    main(['ann', str(tmp_path / 'out')])

    assert capsys.readouterr().out == f"Wrote Ann's conversation, 1 side chats and files to {tmp_path / 'out'}\n"
    assert tree(tmp_path / 'out') == [
        'conversation.md',
        'side-chats',
        'side-chats/01 Mornings.md',
        'work',
        'work/plan.txt',
    ]
    assert (tmp_path / 'out' / 'conversation.md').read_text() == (
        "# Ann's conversation with Marcel\n"
        '\n'
        '## Tuesday 15 December 2026\n'
        '\n'
        '**Ann**, 07:00\n'
        '\n'
        'Up early?\n'
        '\n'
        '**Marcel**, 07:00\n'
        '\n'
        'Always.\n'
    )


def test_the_command_refuses_a_folder_in_the_data_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'family.json').write_text(
        '[{"id": "ann", "name": "Ann", "role": "owner", "token_sha256": "x", "connections_token": "y"}]'
    )
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))

    with pytest.raises(SystemExit, match=rf'^{re.escape(str(data / "ann-copy"))} is in the data folder'):
        main(['ann', str(data / 'ann-copy')])

    assert sorted(path.name for path in data.iterdir()) == ['family.json']


def test_the_command_stops_with_the_reason_when_it_cannot_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'family.json').write_text('[]')
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))

    with pytest.raises(SystemExit, match=r"^The family has no member with the id 'ann'\.$"):
        main(['ann', str(tmp_path / 'out')])


def test_the_command_reads_the_family_from_family_json_in_the_data_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The exact name, letter case too: a Mac's disk opens FAMILY.JSON as family.json, a Linux one does not.
    opened: list[Path] = []

    class Seen(export_module.FamilyFile):
        def __init__(self, path: Path) -> None:
            opened.append(path)
            super().__init__(path)

    data = tmp_path / 'data'
    data.mkdir()
    (data / 'family.json').write_text('[]')
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))
    monkeypatch.setattr(export_module, 'FamilyFile', Seen)

    with pytest.raises(SystemExit):
        main(['ann', str(tmp_path / 'out')])

    assert opened == [data / 'family.json']
