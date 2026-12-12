import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.conversation_store import SqliteConversationStore

from marcel_agent.agent import MemberDeps
from marcel_agent.config import Settings
from marcel_agent.family import hash_token
from marcel_agent.main import assemble, build
from tests.support.app_driver import turn_body

ANN = {'Authorization': 'Bearer ann-token'}


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    family = [
        {
            'id': 'ann',
            'name': 'Ann',
            'role': 'owner',
            'token_sha256': hash_token('ann-token'),
            'connections_token': 'ann-gateway',
        }
    ]
    (tmp_path / 'family.json').write_text(json.dumps(family))
    return tmp_path


def _say(data_dir: Path, text: str) -> str:
    """Start a fresh backend on the data folder, as after a restart, and run one turn."""
    backend = assemble(Settings(fallback_model='', data_dir=data_dir), toolsets=[])
    # A stand-in model that stores one memory note and then answers.
    with backend.agent.override(model=TestModel(call_tools=['write_memory'])):
        response = TestClient(backend.app).post('/agent', json=turn_body(text), headers=ANN)
    assert response.status_code == 200
    return response.text


def _stored_messages(data_dir: Path) -> int:
    store = SqliteConversationStore(database=data_dir / 'conversations.sqlite')
    conversation = asyncio.run(store.load('ann', scope='ann'))
    return 0 if conversation is None else len(conversation.messages)


def test_a_turn_runs_end_to_end_with_everything_kept_in_the_data_folder(data_dir: Path) -> None:
    stream = _say(data_dir, 'Hello')

    assert '"outcome":{"type":"success"}' in stream
    # Exact names: the Mac's file system ignores letter case, the NUC's does not.
    assert {'conversations.sqlite', 'memory.sqlite', 'family.json'} <= {path.name for path in data_dir.iterdir()}
    assert (data_dir / 'conversations.sqlite').stat().st_size > 0
    assert (data_dir / 'memory.sqlite').stat().st_size > 0


def test_the_assembled_agent_uses_the_tools_it_is_handed(data_dir: Path) -> None:
    calls: list[str] = []
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain
    def ping() -> str:
        """Answer a ping."""
        calls.append('ping')
        return 'pong'

    backend = assemble(Settings(fallback_model='', data_dir=data_dir), toolsets=[tools])
    with backend.agent.override(model=TestModel(call_tools=['ping'])):
        TestClient(backend.app).post('/agent', json=turn_body('Ping'), headers=ANN)

    assert calls == ['ping']


def test_the_conversation_survives_a_restart(data_dir: Path) -> None:
    _say(data_dir, 'Before the restart')
    before = _stored_messages(data_dir)

    _say(data_dir, 'After the restart')

    assert before > 0
    assert _stored_messages(data_dir) > before


def test_the_real_backend_starts_from_its_environment(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data_dir))

    client = TestClient(build())

    assert client.get('/health').json() == {'status': 'ok'}
    assert client.post('/agent', json={}).status_code == 401


def test_starting_without_a_family_file_fails_loudly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))

    with pytest.raises(FileNotFoundError, match=r'family\.json'):
        build()
