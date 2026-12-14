"""marcel-agent and a real marcel-conn, proven together. Nothing stands in for either service.

marcel-conn is started as its own program, on a free port, with two small tools of its own
(in `capabilities/` beside this file): one that only reads and tells who is asking, and one
that changes something. Only the model is a stand-in, so the test costs nothing.
"""

import json
import os
import socket
import subprocess
import time
import urllib.request
from collections.abc import AsyncIterator, Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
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
from pydantic_ai.profiles import ModelProfile

from marcel_agent.family import hash_token
from marcel_agent.main import build_backend
from tests.support.app_driver import events_in, reply_text, turn_body

# Looked for upwards, because mutation testing runs these tests from a copy one folder deeper.
CONN = next(folder / 'src' / 'conn' for folder in Path(__file__).parents if (folder / 'src' / 'conn').is_dir())
CAPABILITIES = Path(__file__).parent / 'capabilities'
CONN_TOKEN = 'ann-token-for-marcel-conn'


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


@pytest.fixture(scope='module')
def marcel_conn(tmp_path_factory: pytest.TempPathFactory) -> Generator[str]:
    """A running marcel-conn that lets in one token, CONN_TOKEN. Gives its address for MCP."""
    port, data = _free_port(), tmp_path_factory.mktemp('conn')
    (data / 'settings').mkdir()
    settings = {
        'HARRY_PORT': str(port),
        'HARRY_API_TOKEN': CONN_TOKEN,
        'HARRY_DATA_DIR': str(data / 'data'),
        'HARRY_CAPABILITIES_DIR': str(CAPABILITIES),
        # An empty folder: none of the real connections' sign-ins on this machine are read.
        'HARRY_CAPABILITY_SETTINGS_DIR': str(data / 'settings'),
        'HARRY_SCHEDULER_ENABLED': 'false',
    }
    started = subprocess.Popen(
        ['uv', 'run', '--quiet', '--project', str(CONN), 'python', '-m', 'marcel_conn'],
        cwd=CONN,
        env={**os.environ, **settings},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_until_up(f'http://127.0.0.1:{port}/health', started)
        yield f'http://127.0.0.1:{port}/mcp'
    finally:
        started.terminate()
        started.wait(timeout=10)


def _wait_until_up(health: str, started: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        assert started.poll() is None, 'marcel-conn stopped while starting'
        try:
            with urllib.request.urlopen(health, timeout=1) as answer:
                if json.load(answer)['status'] == 'ok':
                    return
        except OSError:
            time.sleep(0.2)
    pytest.fail('marcel-conn did not come up within a minute')


@pytest.fixture
def marcel(marcel_conn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    """marcel-agent, assembled the way the server starts it, pointed at the running marcel-conn.

    Ann's connections token is the one marcel-conn lets in. Ben's is not.
    """
    family = [
        _member('ann', 'owner', CONN_TOKEN),
        _member('ben', 'member', 'not-a-token-marcel-conn-knows'),
    ]
    (tmp_path / 'family.json').write_text(json.dumps(family))
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', marcel_conn)
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', '')
    backend = build_backend()
    # A model that cannot search for tools by itself, so it uses the search marcel-agent offers.
    stand_in = FunctionModel(
        stream_function=_streams_its_answer, profile=ModelProfile(supported_native_tools=frozenset())
    )
    with backend.agent.override(model=stand_in), TestClient(backend.app) as client:
        yield client


def _member(member_id: str, role: str, connections_token: str) -> dict[str, str]:
    return {
        'id': member_id,
        'name': member_id.title(),
        'role': role,
        'token_sha256': hash_token(f'{member_id}-app'),
        'connections_token': connections_token,
    }


async def _streams_its_answer(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
    """The same answer, streamed the way the app's endpoint asks for it."""
    [part] = _finds_and_calls_a_tool(messages, info).parts
    if isinstance(part, TextPart):
        yield part.content
    else:
        assert isinstance(part, ToolCallPart)
        yield {0: DeltaToolCall(name=part.tool_name, json_args=part.args_as_json_str())}


def _finds_and_calls_a_tool(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    """Searches for marcel-conn's tools, calls the one the member asked for, then says what came back."""
    answered = {
        part.tool_name: part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }
    if 'search_tools' not in answered:
        return ModelResponse(parts=[ToolCallPart('search_tools', {'queries': ['account', 'notes']})])
    if 'notes_add' in answered:
        # Reached only if the note was added without asking: say so once, instead of adding it again.
        return ModelResponse(parts=[TextPart(f'Added without asking: {json.dumps(answered["notes_add"])}')])
    if 'account_whoami' not in answered:
        asked = (
            ' '.join(str(part.content) for part in messages[0].parts if isinstance(part, UserPromptPart))
            if isinstance(messages[0], ModelRequest)
            else ''
        )
        if 'note' in asked:
            return ModelResponse(parts=[ToolCallPart('notes_add', {'line': 'milk'})])
        return ModelResponse(parts=[ToolCallPart('account_whoami', {})])
    return ModelResponse(parts=[TextPart(f'marcel-conn says: {json.dumps(answered["account_whoami"])}')])


def test_a_tool_that_only_reads_runs_without_asking_with_the_members_own_token(marcel: TestClient) -> None:
    reply = marcel.post(
        '/agent', json=turn_body('Who am I to marcel-conn?'), headers={'Authorization': 'Bearer ann-app'}
    )

    assert reply.status_code == 200, reply.text
    # marcel-conn answered as whoever its one token belongs to, so Ann's own token arrived.
    assert reply_text(reply.text) == 'marcel-conn says: {"id": "owner", "name": "the owner"}'
    assert events_in(reply.text)[-1]['outcome'] == {'type': 'success'}


def test_a_tool_that_changes_something_pauses_the_turn_to_ask_the_member(marcel: TestClient) -> None:
    reply = marcel.post('/agent', json=turn_body('Add a note: milk'), headers={'Authorization': 'Bearer ann-app'})

    outcome = events_in(reply.text)[-1]['outcome']
    assert outcome['type'] == 'interrupt', outcome
    [question] = outcome['interrupts']
    assert question['message'].startswith('Approve notes_add(')


def test_a_member_whose_token_marcel_conn_does_not_know_gets_nothing_from_it(marcel: TestClient) -> None:
    reply = marcel.post(
        '/agent', json=turn_body('Who am I to marcel-conn?'), headers={'Authorization': 'Bearer ben-app'}
    )

    assert events_in(reply.text)[-1]['type'] == 'RUN_ERROR'
    assert 'marcel-conn says' not in reply_text(reply.text)
