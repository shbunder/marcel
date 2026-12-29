import asyncio
import json
import logging
import os
import sqlite3
import subprocess
import sys
from collections.abc import AsyncIterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from pydantic_ai import Conversation
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.conversation_store import SqliteConversationStore
from pydantic_ai_harness.memory import SqliteMemoryStore

from marcel_agent.agent import MemberDeps
from marcel_agent.config import Settings
from marcel_agent.connections import KitService
from marcel_agent.conversations import MODELS_COPY
from marcel_agent.family import FamilyFile, hash_token
from marcel_agent.main import apple_push, assemble, build, build_backend
from marcel_agent.members import main as add_member
from marcel_agent.proofs import Proofs
from marcel_agent.push import ApplePush, PushAddress, PushAddresses
from tests.support.app_driver import events_in, impatient, nothing_else_moves, reply_text, turn_body

ANN = {'Authorization': 'Bearer ann-token'}

PRICED = 'claude-sonnet-4-5'
"""A model the price list knows, so a stand-in's reply costs money against a daily limit."""


def settle(client: TestClient) -> None:
    """Wait until what the started server does on its own is done, counted in turns of its event loop rather than
    in seconds, so a busy machine decides nothing (MAR-24). Inside `with TestClient(...)`."""
    portal = client.portal
    assert portal is not None
    portal.call(nothing_else_moves)


@pytest.fixture(autouse=True)
def _the_default_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about Marcel's defaults: not the model a test run or the shell names."""
    monkeypatch.delenv('MARCEL_MODEL', raising=False)


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    family = [
        {
            'id': 'ann',
            'name': 'Ann',
            'role': 'owner',
            'token_sha256': hash_token('ann-token'),
        }
    ]
    (tmp_path / 'family.json').write_text(json.dumps(family))
    return tmp_path


def _say(data_dir: Path, text: str) -> str:
    """Start a fresh backend on the data folder, as after a restart, and run one turn."""
    backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])
    # A stand-in model that stores one memory note and then answers.
    with backend.agent.override(model=TestModel(call_tools=['write_memory'])):
        response = TestClient(backend.app).post('/agent', json=turn_body(text), headers=ANN)
    assert response.status_code == 200
    return response.text


def _stored_messages(data_dir: Path) -> int:
    store = SqliteConversationStore(database=data_dir / 'members' / 'ann' / 'conversation.sqlite')
    conversation = asyncio.run(store.load('ann', scope='ann'))
    return 0 if conversation is None else len(conversation.messages)


@pytest.mark.parametrize(('model', 'copy_kept'), [('openai:gpt-5', True), ('anthropic:claude-opus-4-8', False)])
def test_a_copy_for_the_model_is_kept_only_where_marcel_writes_its_own_summaries(
    data_dir: Path, model: str, copy_kept: bool
) -> None:
    backend = assemble(Settings(model=model, fallback_model='none', data_dir=data_dir), toolsets=[])
    with backend.agent.override(model=TestModel()):
        response = TestClient(backend.app).post('/agent', json=turn_body('Hello'), headers=ANN)
    assert response.status_code == 200

    store = SqliteConversationStore(database=data_dir / 'members' / 'ann' / 'conversation.sqlite')
    copy = asyncio.run(store.read_record(f'ann{MODELS_COPY}'))

    assert (copy is not None) == copy_kept


def test_a_turn_runs_end_to_end_with_everything_kept_in_the_data_folder(data_dir: Path) -> None:
    stream = _say(data_dir, 'Hello')

    assert '"outcome":{"type":"success"}' in stream
    # Exact names: the Mac's file system ignores letter case, the NUC's does not.
    assert 'family.json' in {path.name for path in data_dir.iterdir()}
    # The conversation is in the member's own database, in their folder (DATA-2).
    assert 'conversations.sqlite' not in {path.name for path in data_dir.iterdir()}
    assert 'conversation.sqlite' in {path.name for path in (data_dir / 'members' / 'ann').iterdir()}
    assert (data_dir / 'members' / 'ann' / 'conversation.sqlite').stat().st_size > 0
    # Memory is plain Markdown files in the member's own folder (MEM-1).
    notes = [path for path in (data_dir / 'members' / 'ann' / 'memory').rglob('*') if path.is_file()]
    assert [note.read_text() for note in notes if not note.name.startswith('.')]


def test_the_assembled_agent_uses_the_tools_it_is_handed(data_dir: Path) -> None:
    calls: list[str] = []
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain
    def ping() -> str:
        """Answer a ping."""
        calls.append('ping')
        return 'pong'

    backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[tools])
    with backend.agent.override(model=TestModel(call_tools=['ping'])):
        TestClient(backend.app).post('/agent', json=turn_body('Ping'), headers=ANN)

    assert calls == ['ping']


def test_the_conversation_survives_a_restart(data_dir: Path) -> None:
    _say(data_dir, 'Before the restart')
    before = _stored_messages(data_dir)

    _say(data_dir, 'After the restart')

    assert before > 0
    assert _stored_messages(data_dir) > before


def test_a_conversation_kept_in_the_shared_database_goes_on_in_the_members_own(data_dir: Path) -> None:
    """DATA-2: a server updated from before keeps every member's conversation."""
    shared = SqliteConversationStore(database=data_dir / 'conversations.sqlite')
    earlier = Conversation(conversation_id='ann', messages=[ModelRequest(parts=[UserPromptPart('Chez Lola')])])
    asyncio.run(shared.save(earlier, scope='ann'))

    _say(data_dir, 'And after the update')

    own = SqliteConversationStore(database=data_dir / 'members' / 'ann' / 'conversation.sqlite')
    kept = asyncio.run(own.load('ann', scope='ann'))
    assert kept is not None
    first = kept.messages[0].parts[0]
    assert isinstance(first, UserPromptPart)
    assert first.content == 'Chez Lola'
    assert len(kept.messages) > 1
    assert 'conversations.sqlite.split' in {path.name for path in data_dir.iterdir()}
    assert 'conversations.sqlite' not in {path.name for path in data_dir.iterdir()}


def test_the_assembled_backend_lets_marcel_search_the_stored_conversation(data_dir: Path) -> None:
    """CTX-2: the search reads the conversation the backend keeps in the data folder."""
    _say(data_dir, 'The restaurant was Chez Lola')

    async def search_then_say(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        found = [part.content for part in messages[-1].parts if part.part_kind == 'tool-return']
        if found:
            yield str(found[-1])
            return
        yield {0: DeltaToolCall(name='search_conversation_history', json_args=json.dumps({'query': 'Lola'}))}

    backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])
    with backend.agent.override(model=FunctionModel(stream_function=search_then_say)):
        response = TestClient(backend.app).post('/agent', json=turn_body('Which restaurant?'), headers=ANN)

    assert 'The restaurant was Chez Lola' in reply_text(response.text)


# MODEL-1: a model of another provider counts against the limit the same way.
@pytest.mark.parametrize('model', [PRICED, 'gpt-5', 'gemini-2.5-pro'])
def test_what_a_member_spent_today_still_counts_after_a_restart(data_dir: Path, model: str) -> None:
    """BE-4: a restart must not give a member a fresh daily limit."""
    # One short reply of each of these models costs $0.00004 or more, so one reply passes this limit.
    FamilyFile(data_dir / 'family.json').change('ann', daily_budget_usd=Decimal('0.00001'))

    async def priced(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        yield 'Done.'

    def turn(text: str) -> str:
        backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])
        with backend.agent.override(model=FunctionModel(stream_function=priced, model_name=model)):
            return TestClient(backend.app).post('/agent', json=turn_body(text), headers=ANN).text

    assert reply_text(turn('Before the restart')) == 'Done.'

    told = events_in(turn('After the restart'))[-1]

    assert (told['type'], told['code']) == ('RUN_ERROR', 'daily_limit')
    # Exact name, beside the other databases the nightly backup copies (the Mac ignores letter case).
    assert 'spending.sqlite' in {path.name for path in data_dir.iterdir()}


def test_the_real_backend_starts_from_its_environment(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))

    client = TestClient(build())

    assert client.get('/health').json() == {'status': 'ok'}
    assert client.post('/agent', json={}).status_code == 401


MODEL_SETTINGS = [
    'MARCEL_MODEL',
    'MARCEL_FALLBACK_MODEL',
    'MARCEL_SIDE_CHAT_MODEL',
    'MARCEL_JOB_MODEL',
    'MARCEL_HELPER_MODEL',
]


@pytest.mark.parametrize('key', [None, ''])
@pytest.mark.parametrize('setting', MODEL_SETTINGS)
def test_starting_without_an_anthropic_key_fails_with_one_sentence(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, key: str | None, setting: str
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('MARCEL_MODEL', 'test')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', 'test')
    monkeypatch.setenv(setting, 'anthropic:claude-sonnet-5-5')
    if key is None:
        monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    else:
        monkeypatch.setenv('ANTHROPIC_API_KEY', key)

    with pytest.raises(RuntimeError) as stopped:
        build()

    assert str(stopped.value) == (
        f"ANTHROPIC_API_KEY is empty, and {setting} ('anthropic:claude-sonnet-5-5') needs it. On the home "
        'server put it in .env.local beside docker-compose.yml; elsewhere export it in your shell. '
        'Then start Marcel again.'
    )


@pytest.mark.parametrize('empty', [False, True])
@pytest.mark.parametrize(
    ('model', 'key'),
    [
        ('openai:gpt-5', 'OPENAI_API_KEY'),
        ('google:gemini-2.5-pro', 'GOOGLE_API_KEY'),
        ('mistral:mistral-large-latest', 'MISTRAL_API_KEY'),
    ],
)
def test_a_family_on_another_provider_is_told_that_providers_key_is_missing(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, model: str, key: str, empty: bool
) -> None:
    # MODEL-1: the family chooses the provider (ADR-020); the start check knows every one the library knows.
    # A key left empty, as a blank line in .env.local leaves it, is as missing as one left out.
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('MARCEL_MODEL', model)
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', '')
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', '')
    for other_way_in in ('GEMINI_API_KEY', 'OPENAI_BASE_URL'):
        monkeypatch.delenv(other_way_in, raising=False)
    if empty:
        monkeypatch.setenv(key, '')
    else:
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(RuntimeError) as stopped:
        build()

    assert str(stopped.value) == (
        f'{key} is empty, and MARCEL_MODEL ({model!r}) needs it. On the home server put it in '
        '.env.local beside docker-compose.yml; elsewhere export it in your shell. Then start Marcel again.'
    )


def test_a_family_on_openai_starts_with_no_anthropic_key_and_gets_no_claude_fallback(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('MARCEL_MODEL', 'openai:gpt-5')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', '')
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', '')
    monkeypatch.setenv('OPENAI_API_KEY', 'a-key')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)

    assert TestClient(build()).get('/health').json() == {'status': 'ok'}


def test_a_model_the_model_library_cannot_use_stops_the_start_with_one_sentence(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'a-key')
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', 'nonsense:a-model')

    with pytest.raises(RuntimeError) as stopped:
        build()

    assert str(stopped.value) == (
        "MARCEL_SIDE_CHAT_MODEL is 'nonsense:a-model', which the model library cannot use: "
        'Unknown model: nonsense:a-model. Fix that, then start Marcel again.'
    )


def test_a_family_using_no_anthropic_model_needs_no_anthropic_key(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('MARCEL_MODEL', 'test')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', '')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)

    assert TestClient(build()).get('/health').json() == {'status': 'ok'}


@pytest.mark.parametrize('setting', MODEL_SETTINGS)
def test_starting_with_a_model_the_price_list_does_not_know_fails_with_one_sentence(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    # BE-16: such a model would count as free, so no daily limit would ever stop it.
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'a-key')
    monkeypatch.setenv('MARCEL_MODEL', 'anthropic:claude-sonnet-5-5')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'anthropic:claude-haiku-5-5')
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', 'anthropic:claude-opus-4-8')
    monkeypatch.setenv(setting, 'anthropic:claude-nova-9')

    with pytest.raises(RuntimeError) as stopped:
        build()

    assert str(stopped.value) == (
        f"{setting} is 'anthropic:claude-nova-9', a model the price list does not know, so the daily "
        'limits would count it as free. Choose a model it knows, or update marcel-agent. Then start Marcel again.'
    )


def test_a_known_model_under_a_provider_that_does_not_sell_it_has_no_price(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'a-key')
    monkeypatch.setenv('OPENAI_API_KEY', 'a-key')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'openai:claude-sonnet-5-5')

    with pytest.raises(RuntimeError) as stopped:
        build()

    assert str(stopped.value).startswith("MARCEL_FALLBACK_MODEL is 'openai:claude-sonnet-5-5', a model the price")


def test_the_key_for_signing_notes_is_made_at_the_first_start_and_kept(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))

    first = TestClient(build()).get('/.well-known/jwks.json').json()

    assert (data_dir / 'caller-key.pem').stat().st_mode & 0o777 == 0o600
    assert TestClient(build()).get('/.well-known/jwks.json').json() == first


def test_starting_without_a_family_file_fails_loudly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))

    with pytest.raises(FileNotFoundError) as stopped:
        build()

    # Nothing is made in a folder that is not a family's.
    assert list(tmp_path.iterdir()) == []
    assert str(stopped.value) == (
        f'{tmp_path / "family.json"} is missing. '
        'Add the first family member: python -m marcel_agent.members add "<name>"'
    )


def test_the_owners_command_and_the_running_backend_work_on_the_same_family(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """From the command, by the link it prints, to a phone that is let in. Nothing stands in."""
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('MARCEL_PUBLIC_URL', 'https://marcel.example.org')
    add_member(['add', 'Ann'])
    backend = TestClient(build())
    capsys.readouterr()

    add_member(['add', 'Cas'])
    [link] = [line.strip() for line in capsys.readouterr().out.splitlines() if '/pair#' in line]
    paired = backend.post('/pair', json={'code': link.removeprefix('https://marcel.example.org/pair#')})

    assert paired.status_code == 200
    assert paired.json()['member'] == {'id': 'cas', 'name': 'Cas', 'role': 'member'}
    let_in = backend.get('/agent', headers={'Authorization': f'Bearer {paired.json()["token"]}'})
    assert let_in.status_code == 204


def test_a_new_member_never_gets_what_a_removed_member_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MAR-202: with the owner's own command, the running backend and a real folder on the disk."""
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('MARCEL_PUBLIC_URL', 'https://marcel.example.org')
    add_member(['add', 'Ann'])
    backend = assemble(Settings(fallback_model='none', data_dir=tmp_path), toolsets=[])
    phone = TestClient(backend.app)

    def paired(*command: str) -> dict[str, str]:
        capsys.readouterr()
        add_member(['add', *command])
        [link] = [line.strip() for line in capsys.readouterr().out.splitlines() if '/pair#' in line]
        token = phone.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        return {'Authorization': f'Bearer {token}'}

    ben = paired('Ben')
    with backend.agent.override(model=TestModel(call_tools=['write_memory'])):
        assert phone.post('/agent', json=turn_body('my secret'), headers=ben).status_code == 200
    notes = {note: note.read_text() for note in (tmp_path / 'members/ben/memory').rglob('*.md')}
    assert notes
    add_member(['remove', 'ben'])

    with pytest.raises(SystemExit) as stopped:
        add_member(['add', 'Ben'])
    assert str(stopped.value) == (
        "Not added: the conversation and files of an earlier member with the id 'ben' are still on the server; "
        'add --same-person if this is that person coming back, or choose another id with --id'
    )
    assert [member.id for member in FamilyFile(tmp_path / 'family.json').members()] == ['ann']

    other = paired('Ben', '--id', 'ben-2')
    assert phone.get('/conversation', headers=other).json()['messages'] == []
    assert not list((tmp_path / 'members/ben-2').rglob('*.md'))

    back = paired('Ben', '--same-person')
    assert 'my secret' in phone.get('/conversation', headers=back).text
    assert {note: note.read_text() for note in (tmp_path / 'members/ben/memory').rglob('*.md')} == notes


def test_a_pairing_link_made_now_runs_out_a_day_from_now(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('MARCEL_PUBLIC_URL', 'https://marcel.example.org')
    before = datetime.now(UTC)

    add_member(['add', 'Ann'])

    [record] = json.loads((tmp_path / 'family.json').read_text())
    runs_out = datetime.fromisoformat(record['pairing']['expires'])
    assert runs_out.utcoffset() == timedelta(0), 'kept without saying which time zone'
    assert before + timedelta(hours=24) <= runs_out <= datetime.now(UTC) + timedelta(hours=24)


@pytest.mark.parametrize('content', ['', 'not json', '[{"id": "ann"}]'])
def test_starting_on_a_family_file_that_cannot_be_read_fails_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str
) -> None:
    """Otherwise the backend would report itself healthy and then fail every member's request."""
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    (tmp_path / 'family.json').write_text(content)

    with pytest.raises(ValueError):
        build()


def test_the_assembled_backend_ends_a_turn_that_takes_longer_than_the_setting_allows(data_dir: Path) -> None:
    async def never_answers(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        await asyncio.Event().wait()
        yield 'never said'

    backend = assemble(Settings(fallback_model='none', data_dir=data_dir, max_seconds_per_turn=0.2), toolsets=[])
    # `impatient`, so that a backend which does not end the turn fails this test instead of hanging it.
    with backend.agent.override(model=FunctionModel(stream_function=never_answers)):
        response = TestClient(impatient(backend.app)).post('/agent', json=turn_body('Hello'), headers=ANN)

    assert '"type":"RUN_ERROR"' in response.text
    assert 'Marcel took too long to answer' in response.text


def test_side_chats_are_answered_by_the_configured_side_chat_model(
    data_dir: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without a key, the real model fails at once with the provider's own error.
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    # The main model is a real one, which tests may not call. The side chat model is the model
    # library's stand-in "test", which calls every tool it is given: the side chat's reply holds
    # tool calls, which only the stand-in makes. A real model fails before any tool, as the main
    # one does here.
    backend = assemble(Settings(fallback_model='none', data_dir=data_dir, side_chat_model='test'), toolsets=[])
    client = TestClient(backend.app)
    side = client.post('/side-chats', headers=ANN).json()['id']

    side_reply = client.post(f'/side-chats/{side}/agent', json=turn_body('Hello'), headers=ANN).text
    client.post('/agent', json=turn_body('Hello'), headers=ANN)

    assert '"toolCallName":"read_file"' in side_reply
    [main_error] = [str(record.exc_info[1]) for record in caplog.records if record.exc_info]
    assert 'Anthropic provider' in main_error


def test_jobs_run_on_the_configured_job_model(data_dir: Path) -> None:
    # That a run is answered by the model it is given here is tested in test_job_runs.py.
    backend = assemble(Settings(data_dir=data_dir, job_model='anthropic:claude-haiku-5-5'), toolsets=[])

    assert backend.app.state.jobs.model == 'anthropic:claude-haiku-5-5'


# One connection service. Nothing listens at these addresses.

KIT = 'http://127.0.0.1:19/mcp'
ONE_SERVICE = (
    'MARCEL_CONNECTIONS is no longer read: Marcel uses one connection service, named by MARCEL_CONNECTIONS_URL and '
    'MARCEL_CONNECTIONS_SERVICE. Remove MARCEL_CONNECTIONS from .env.local and start again.'
)


def test_the_backend_uses_the_one_kit_service_named_in_the_settings(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', KIT)
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', 'harry')
    shown: list[str] = []

    async def model(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        shown.append(info.instructions or '')
        yield 'Still here.'

    backend = build_backend()
    with backend.agent.override(model=FunctionModel(stream_function=model)), TestClient(backend.app) as client:
        reply = client.post('/agent', json=turn_body('Hello'), headers=ANN)

    assert [(service.url, service.service) for service in backend.services] == [(KIT, 'harry')]
    assert reply_text(reply.text) == 'Still here.'
    [instructions] = shown
    assert [line for line in instructions.splitlines() if line.startswith('- ')] == [
        '- harry: Not answering right now. Load it to try again.',
    ]


def test_the_backend_can_be_built_from_settings_given_instead_of_the_environment(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As the real-model checks build each task's Marcel (EVAL-3), each with its own folder and service."""
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path / 'not-this-one'))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', KIT)

    backend = build_backend(Settings(data_dir=data_dir, connections_url=KIT, connections_service='made-up'))

    assert [(service.url, service.service) for service in backend.services] == [(KIT, 'made-up')]
    assert not (tmp_path / 'not-this-one').exists()


def test_marcel_connections_left_over_stops_the_start_with_one_sentence_and_no_traceback(data_dir: Path) -> None:
    """The real start, in its own process: the server's factory must end with the sentence and an error code."""
    env = {
        **os.environ,
        'MARCEL_DATA_DIR': str(data_dir),
        'MARCEL_CONNECTIONS_URL': KIT,
        'MARCEL_CONNECTIONS_SERVICE': 'harry',
        'MARCEL_CONNECTIONS': json.dumps([{'url': 'http://127.0.0.1:29/mcp', 'service': 'films'}]),
    }

    started = subprocess.run(
        [sys.executable, '-c', 'from marcel_agent.main import build; build()'],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert started.returncode == 1
    assert 'Traceback' not in started.stderr
    assert started.stderr.splitlines()[-1] == ONE_SERVICE
    assert sorted(path.name for path in data_dir.iterdir()) == ['family.json']


def test_a_settings_file_with_the_old_setting_stops_build_in_process_with_its_sentence_alone(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv('MARCEL_MODEL', 'test')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    monkeypatch.setenv('MARCEL_SIDE_CHAT_MODEL', 'test')
    monkeypatch.setenv('MARCEL_CONNECTIONS', json.dumps([{'url': 'http://127.0.0.1:29/mcp', 'service': 'films'}]))

    with pytest.raises(SystemExit) as stopped:
        build()

    assert stopped.value.code == ONE_SERVICE


@pytest.mark.parametrize('setting', ['MARCEL_MAX_USD_PER_TURN', 'MARCEL_MAX_USD_PER_JOB', 'MARCEL_MAX_USD_PER_TASK'])
def test_a_dollar_cap_of_0_stops_the_start_with_its_sentence_alone(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    monkeypatch.setenv(setting, '0')

    with pytest.raises(SystemExit) as stopped:
        build()

    assert stopped.value.code == (
        f'{setting} is 0, but it must be more than 0 dollars: change it in .env.local and start Marcel again.'
    )


def test_build_starts_with_the_settings_it_checked(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checked = Settings(model='test', fallback_model='none', side_chat_model='test', data_dir=data_dir)
    started: list[Settings | None] = []

    def build_the_backend(settings: Settings | None = None) -> SimpleNamespace:
        started.append(settings)
        return SimpleNamespace(app='the app')

    monkeypatch.setattr('marcel_agent.main.Settings', lambda: checked)
    monkeypatch.setattr('marcel_agent.main.build_backend', build_the_backend)

    assert build() == 'the app'
    assert len(started) == 1 and started[0] is checked


def test_the_real_backend_writes_marcels_own_log_lines_once_with_their_level_and_source(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """On the home server the usage line ('model answered: ...') never showed: nothing set up
    marcel_agent's logging, so Python printed warnings only, with no level or source."""
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    build()
    build()  # Started twice in one process, a line must still be written once.
    capsys.readouterr()

    logging.getLogger('marcel_agent.agent').info('model answered: %s', 'test')
    logging.getLogger('marcel_agent.agent').debug('not this')
    logging.getLogger('httpx').info('nor what other libraries say')

    assert capsys.readouterr().err == 'INFO marcel_agent.agent: model answered: test\n'


@pytest.mark.parametrize(('commit', 'says'), [('1a2b3c4d5e', '1a2b3c4d5e'), ('', 'not known'), (None, 'not known')])
def test_the_first_line_of_the_log_names_the_commit_also_of_a_start_that_is_refused(
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    commit: str | None,
    says: str,
) -> None:
    monkeypatch.delenv('MARCEL_COMMIT', raising=False)
    if commit is not None:
        monkeypatch.setenv('MARCEL_COMMIT', commit)
    first = f'INFO marcel_agent.main: marcel-agent starts, commit {says}'

    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))
    health = TestClient(build()).get('/health')
    assert capsys.readouterr().err.splitlines()[0] == first
    # That address answers anyone on the internet, so it says nothing of the version (MAR-78).
    assert health.json() == {'status': 'ok'}
    assert '1a2b3c4d5e' not in str(health.headers)

    monkeypatch.setenv('MARCEL_MODEL', 'anthropic:no-such-model')
    with pytest.raises(RuntimeError):
        build()
    assert capsys.readouterr().err.splitlines()[0] == first


def _apple_key(folder: Path) -> ec.EllipticCurvePrivateKey:
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    (folder / 'apple-push-key.p8').write_bytes(pem)
    return key


def test_with_the_familys_apple_key_and_its_two_ids_phones_are_told_through_apple(data_dir: Path) -> None:
    key = _apple_key(data_dir)
    settings = Settings(data_dir=data_dir, push_key_id='KEY1234567', push_team_id='TEAM123456')

    backend = assemble(settings.model_copy(update={'fallback_model': ''}), toolsets=[])
    apple = backend.push.sender if backend.push else None

    assert isinstance(apple, ApplePush)
    # Apple's push service speaks HTTP/2 only.
    assert apple.client._transport._pool._http2 is True  # type: ignore[attr-defined]  # No public way to ask.
    # Signed with the family's key, its id and the team's, for this app.
    seen: list[httpx2.Request] = []
    apple.client = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda r: seen.append(r) or httpx2.Response(200)))
    asyncio.run(apple.send(PushAddress('ab' * 32, sandbox=True), title='Marcel', body='Answered your message.'))
    token = seen[0].headers['authorization'].removeprefix('bearer ')
    assert jwt.get_unverified_header(token)['kid'] == 'KEY1234567'
    assert (
        jwt.decode(token, key.public_key(), algorithms=['ES256'], options={'verify_iat': False})['iss'] == 'TEAM123456'
    )
    assert seen[0].headers['apns-topic'] == 'com.shbunder.marcel'


@pytest.mark.parametrize(
    ('key', 'key_id', 'team_id'),
    [(False, 'KEY1234567', 'TEAM123456'), (True, '', 'TEAM123456'), (True, 'KEY1234567', '')],
)
def test_without_the_key_or_either_id_no_phone_is_told(tmp_path: Path, key: bool, key_id: str, team_id: str) -> None:
    if key:
        _apple_key(tmp_path)

    assert apple_push(Settings(data_dir=tmp_path, push_key_id=key_id, push_team_id=team_id)) is None


def test_the_app_is_named_to_apple_by_its_bundle_id() -> None:
    assert Settings().push_topic == 'com.shbunder.marcel'


def test_a_phones_push_address_is_kept_in_the_data_folder_even_before_the_key_is_there(data_dir: Path) -> None:
    """The owner may add Apple's key later; the phones have given their addresses by then."""
    backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])

    response = TestClient(backend.app).put('/push', json={'address': 'ab' * 32, 'sandbox': True}, headers=ANN)

    assert response.status_code == 204
    # Exact name: the Mac's file system ignores letter case, the NUC's does not.
    assert 'push.json' in {path.name for path in data_dir.iterdir()}
    assert backend.push is not None and backend.push.sender is None
    [ann] = [member for member in FamilyFile(data_dir / 'family.json').members() if member.id == 'ann']
    assert PushAddresses(data_dir / 'push.json').of(ann) == {
        hash_token('ann-token'): PushAddress('ab' * 32, sandbox=True)
    }


def test_the_pairing_page_of_the_assembled_backend_shows_the_line_the_owner_set(data_dir: Path) -> None:
    settings = Settings(fallback_model='none', data_dir=data_dir, get_the_app='Get Marcel from TestFlight')

    page = TestClient(assemble(settings).app).get('/pair').text

    assert '<p>Get Marcel from TestFlight</p>' in page


def _old_notes(data_dir: Path, notes: dict[str, str]) -> None:
    """Notes as the database kept them before MEM-1, under the scope `<member>/main`."""
    store = SqliteMemoryStore(database=data_dir / 'memory.sqlite')
    for path, content in notes.items():
        asyncio.run(store.write(path, content, expected_version=None))


def test_notes_in_the_old_database_become_files_in_the_members_folder(data_dir: Path) -> None:
    _old_notes(data_dir, {'ann/main/MEMORY.md': 'Zoë likes tea.', 'ann/main/people/ben.md': 'Ben is her brother.'})

    assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])

    memory = data_dir / 'members' / 'ann' / 'memory'
    assert (memory / 'MEMORY.md').read_bytes() == 'Zoë likes tea.'.encode()
    assert (memory / 'people' / 'ben.md').read_text() == 'Ben is her brother.'
    assert (memory / 'MEMORY.md').stat().st_mode & 0o777 == 0o600
    # Closed to everyone but the service user, every folder on the way.
    for folder in (data_dir / 'members', data_dir / 'members' / 'ann', memory, memory / 'people'):
        assert folder.stat().st_mode & 0o777 == 0o700, folder
    # Kept under another name, so nothing is lost, the copy is not done again, and the nightly
    # backup, which takes every *.sqlite, no longer takes it.
    assert not (data_dir / 'memory.sqlite').exists()
    assert (data_dir / 'memory.sqlite.copied').exists()


def test_a_note_forgotten_after_the_copy_stays_forgotten_after_a_restart(data_dir: Path) -> None:
    _old_notes(data_dir, {'ann/main/MEMORY.md': 'Ann likes tea.', 'ann/main/drinks.md': 'Tea, black.'})
    assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])
    (data_dir / 'members' / 'ann' / 'memory' / 'drinks.md').unlink()

    assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])

    assert [path.name for path in (data_dir / 'members' / 'ann' / 'memory').iterdir()] == ['MEMORY.md']


def test_the_copy_leaves_a_note_already_in_the_folder_alone(data_dir: Path) -> None:
    note = data_dir / 'members' / 'ann' / 'memory' / 'MEMORY.md'
    note.parent.mkdir(parents=True)
    note.write_text('Ann likes coffee now.')
    _old_notes(data_dir, {'ann/main/MEMORY.md': 'Ann likes tea.', 'ann/main/zoo.md': 'Ann loves the zoo.'})

    assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])

    assert note.read_text() == 'Ann likes coffee now.'
    assert (note.parent / 'zoo.md').read_text() == 'Ann loves the zoo.'


def test_files_a_crash_left_half_made_are_removed_at_start(data_dir: Path) -> None:
    """Which files count as left behind is in test_whole_files.py."""
    members = data_dir / 'members'
    for folder in ('ann/memory', 'ann/work'):
        (members / folder).mkdir(parents=True)
    name = f'.memory-tmp-{"0a1b2c3d" * 4}-MEMORY.md'
    left = [members / name, members / 'ann' / name, members / 'ann/memory' / name]
    mine = members / 'ann/work' / name
    for path in (*left, mine):
        path.write_text('Half written.')

    assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])

    assert [path.exists() for path in left] == [False, False, False]
    assert mine.read_text() == 'Half written.', "the member's own files are not Marcel's to remove"


def test_the_memory_marcel_reads_is_the_file_in_the_members_folder(data_dir: Path) -> None:
    note = data_dir / 'members' / 'ann' / 'memory' / 'MEMORY.md'
    note.parent.mkdir(parents=True)
    note.write_text("Ann's cat is called Mosa.")
    backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])
    seen: list[str] = []

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        seen.extend(str(getattr(part, 'content', '')) for message in messages for part in message.parts)
        yield 'Noted.'

    with backend.agent.override(model=FunctionModel(stream_function=answer)):
        response = TestClient(backend.app).post('/agent', json=turn_body('Hi'), headers=ANN)

    assert response.status_code == 200
    assert any("Ann's cat is called Mosa." in text for text in seen)


def test_only_a_members_own_notes_are_copied(data_dir: Path, caplog: pytest.LogCaptureFixture) -> None:
    # Notes without a member, kept by another agent, or with a path that would leave the member's
    # folder belong to no member's folder. Written straight into the table, as the library refuses
    # some of these paths itself.
    _old_notes(data_dir, {'ann/main/MEMORY.md': 'Ann likes tea.'})
    with closing(sqlite3.connect(data_dir / 'memory.sqlite')) as db, db:
        escaping = f'ann/main/{data_dir}/escaped.md'
        for path in (
            'MEMORY.md',
            'main/MEMORY.md',
            'ann/helper/MEMORY.md',
            'a/b/main/x.md',
            'ann/main/../x.md',
            escaping,
        ):
            db.execute(
                'INSERT INTO memory_files (path, content, version) VALUES (?, ?, 1)', (path, 'Not a note of Ann.')
            )

    with caplog.at_level(logging.WARNING, logger='marcel_agent.main'):
        assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[])

    copied = [path for path in data_dir.rglob('*') if path.is_file() and path.parent.name in ('memory', 'members')]
    assert copied == [data_dir / 'members' / 'ann' / 'memory' / 'MEMORY.md']
    assert not (data_dir / 'members' / 'ann' / 'x.md').exists()
    assert not (data_dir / 'escaped.md').exists()
    assert [record.getMessage() for record in caplog.records] == [
        "6 notes in the old memory database belong to no member's folder and were not copied"
    ]


def test_the_backend_keeps_jobs_in_the_members_folder_and_runs_them_on_its_own(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Fourteen hours ahead of UTC: a job kept or run in the wrong time zone is not due.
    settings = Settings(fallback_model='none', data_dir=data_dir, timezone='Pacific/Kiritimati')
    # The jobs' clock stands still, so the minute asked for cannot pass before the job is kept, however slow
    # the machine (MAR-24). 09:00 in UTC is 23:00 at the family's place: kept in UTC, the job would not be due.
    utc = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
    monkeypatch.setattr('marcel_agent.jobs._utc_now', lambda: utc)
    now = utc.astimezone(ZoneInfo(settings.timezone))
    backend = assemble(settings, toolsets=[])
    asked: list[int] = []

    async def asks_for_a_job(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        asked.append(1)
        if len(asked) == 1:
            arguments = json.dumps({'instruction': 'Say hello.', 'first_time': f'{now:%Y-%m-%d %H:%M}'})
            yield {0: DeltaToolCall(name='schedule_job', json_args=arguments)}
        else:
            yield 'Done.'

    with backend.agent.override(model=FunctionModel(stream_function=asks_for_a_job)):
        assert TestClient(backend.app).post('/agent', json=turn_body('Remind me'), headers=ANN).status_code == 200
    kept = json.loads((data_dir / 'members' / 'ann' / 'jobs.json').read_text())

    # Started again, the server looks for due jobs at once and every minute after; nobody asks it to.
    restarted = assemble(settings, toolsets=[])
    answers = TestModel(call_tools=[], custom_output_text='Hello, Ann.')
    with restarted.agent.override(model=answers), TestClient(restarted.app) as client:
        settle(client)
        so_far = client.get('/conversation', headers=ANN).json()['messages']

    assert [job['instruction'] for job in kept['jobs']] == ['Say hello.']
    assert so_far[-1]['content'] == {'instruction': 'Say hello.', 'text': 'Hello, Ann.'}


def test_the_server_looks_at_the_nightly_backups_on_its_own_from_the_start(
    data_dir: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    backups = tmp_path / 'backups'
    # 12:00 UTC on 1 December is 02:00 on 2 December at the family's place, fourteen hours ahead.
    long_ago = datetime(2026, 12, 1, 12, tzinfo=UTC).timestamp()
    # Marcel's own backup, and the stamp the connection service's backup touched when it made a copy.
    (backups / '2026-12-01').mkdir(parents=True)
    (backups / 'harry.last-backup').touch()
    for made in (backups / '2026-12-01', backups / 'harry.last-backup'):
        os.utime(made, (long_ago, long_ago))
    settings = Settings(fallback_model='none', data_dir=data_dir, backup_dir=backups, timezone='Pacific/Kiritimati')
    told = data_dir / 'backups-told.json'

    with (
        caplog.at_level(logging.WARNING, logger='marcel_agent'),
        TestClient(assemble(settings, toolsets=[]).app) as client,
    ):
        settle(client)

    assert 'The nightly backup of harry has not worked since Wednesday 2 December.' in caplog.messages
    # No phone is paired here, so nothing was sent, and nothing is noted as told (it is tried again at a later look).
    assert not told.exists()


def test_the_server_looks_at_the_connection_services_tasks_on_its_own_from_the_start(data_dir: Path) -> None:
    row = {
        'connector': 'bank',
        'task': 'bank_fetch',
        'member': None,
        'lastSuccess': None,
        'lastError': {'at': '2026-12-13T09:00:00+00:00', 'error': 'the bank did not answer'},
        'failedInARow': 3,
        'lastSkipped': None,
    }
    health = httpx2.MockTransport(lambda _: httpx2.Response(200, json={'status': 'ok', 'tasks': [row]}))
    # Nothing listens at this address, so its tools are left out; its /health is the stand-in's.
    kit = KitService('http://127.0.0.1:1/mcp', service='harry', proofs=Proofs.in_folder(data_dir), transport=health)
    backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[], services=[kit])

    with TestClient(backend.app) as client:
        settle(client)
        so_far = client.get('/conversation', headers=ANN).json()['messages']

    [note] = so_far
    assert note['activityType'] == 'task_note'
    assert (data_dir / 'tasks-told.json').exists()


@pytest.mark.parametrize('with_a_service', [True, False])
def test_marcel_can_offer_a_connection_only_where_the_family_has_a_connection_service(
    data_dir: Path, with_a_service: bool
) -> None:
    offered: set[str] = set()

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        offered.update(tool.name for tool in info.function_tools)
        yield 'ok'

    # Nothing listens at this address: the service's own tools are left out, the offer is not (MAR-8).
    kit = KitService('http://127.0.0.1:1/mcp', service='harry', proofs=Proofs.in_folder(data_dir))
    services = [kit] if with_a_service else []
    backend = assemble(Settings(fallback_model='none', data_dir=data_dir), toolsets=[], services=services)
    with backend.agent.override(model=FunctionModel(stream_function=reply)):
        response = TestClient(backend.app).post('/agent', json=turn_body('Hello'), headers=ANN)

    assert response.status_code == 200
    assert offered
    assert ('offer_connection' in offered) == with_a_service
