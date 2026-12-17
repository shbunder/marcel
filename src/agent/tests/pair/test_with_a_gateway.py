"""marcel-agent and a gateway like the older Harry, reached with each member's own token.

The gateway (`gateway.py` beside this file) is started as its own program, on a free port, with
two small tools: one that only reads and tells who is asking, and one that changes something.
It and the model are the only stand-ins, so the test costs nothing.
"""

import json
import os
import socket
import subprocess
import sys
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

# The folder `tests` is in, found upwards, because mutation testing runs these tests from a copy.
AGENT = Path(__file__).parents[2]

CONN_TOKEN = 'ann-token-for-the-gateway'


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


@pytest.fixture(scope='module')
def gateway() -> Generator[str]:
    """A running gateway that lets in one token, CONN_TOKEN. Gives its address for MCP."""
    port = _free_port()
    started = subprocess.Popen(
        [sys.executable, '-m', 'tests.pair.gateway'],
        cwd=AGENT,
        env={**os.environ, 'GATEWAY_PORT': str(port), 'GATEWAY_TOKEN': CONN_TOKEN},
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
        assert started.poll() is None, 'the gateway stopped while starting'
        try:
            with urllib.request.urlopen(health, timeout=1) as answer:
                if json.load(answer)['status'] == 'ok':
                    return
        except OSError:
            time.sleep(0.2)
    pytest.fail('the gateway did not come up within a minute')


@pytest.fixture
def marcel(gateway: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    """marcel-agent, assembled the way the server starts it, pointed at the running gateway.

    Ann's connections token is the one the gateway lets in. Ben's is not.
    """
    family = [
        _member('ann', 'owner', CONN_TOKEN),
        _member('ben', 'member', 'not-a-token-the-gateway-knows'),
    ]
    (tmp_path / 'family.json').write_text(json.dumps(family))
    monkeypatch.setenv('MARCEL_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', gateway)
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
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
    """Searches for the gateway's tools, calls the one the member asked for, then says what came back."""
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
    return ModelResponse(parts=[TextPart(f'the gateway says: {json.dumps(answered["account_whoami"])}')])


def test_a_tool_that_only_reads_runs_without_asking_with_the_members_own_token(marcel: TestClient) -> None:
    reply = marcel.post(
        '/agent', json=turn_body('Who am I to the gateway?'), headers={'Authorization': 'Bearer ann-app'}
    )

    assert reply.status_code == 200, reply.text
    # The gateway answered as whoever its one token belongs to, so Ann's own token arrived.
    assert reply_text(reply.text) == 'the gateway says: {"id": "owner", "name": "the owner"}'
    assert events_in(reply.text)[-1]['outcome'] == {'type': 'success'}


def test_a_tool_that_changes_something_pauses_the_turn_to_ask_the_member(marcel: TestClient) -> None:
    reply = marcel.post('/agent', json=turn_body('Add a note: milk'), headers={'Authorization': 'Bearer ann-app'})

    outcome = events_in(reply.text)[-1]['outcome']
    assert outcome['type'] == 'interrupt', outcome
    [question] = outcome['interrupts']
    assert question['message'].startswith('Approve notes_add(')


def test_a_member_whose_token_the_gateway_does_not_know_gets_nothing_from_it(marcel: TestClient) -> None:
    reply = marcel.post(
        '/agent', json=turn_body('Who am I to the gateway?'), headers={'Authorization': 'Bearer ben-app'}
    )

    assert events_in(reply.text)[-1]['type'] == 'RUN_ERROR'
    assert 'the gateway says' not in reply_text(reply.text)
