"""marcel-agent and a real service built with the connection kit, proven together.

The kit's own example service (`src/kit/example/service.py`) is started as its own program, on
a free port, given marcel-agent's public key as the family would give it. marcel-agent is
assembled the way the server starts it and pointed at it. Only the model is a stand-in: it
searches for the tool the member's message names, calls it if it was found, and says what came
back. It keeps every message it is sent, so a test can see what the model saw.
"""

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from collections.abc import AsyncIterator, Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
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
from marcel_agent.notes import KEY_FILE, Notes
from tests.support.app_driver import events_in, reply_text, turn_body

# Looked for upwards, because mutation testing runs these tests from a copy one folder deeper.
KIT = next(folder / 'src' / 'kit' for folder in Path(__file__).parents if (folder / 'src' / 'kit').is_dir())

# What the stand-in model does for each message: the call it makes, and the words it searches with.
CALLS: dict[str, tuple[str, dict[str, Any], str]] = {
    'Is Up here?': ('media_search', {'title': 'up'}, 'find a film'),
    'Ask for Up, the series': ('media_request', {'title': 'Up', 'kind': 'series'}, 'ask for a film'),
    'Ask for Up': ('media_request', {'title': 'Up'}, 'ask for a film'),
    'How much does the service hold?': ('admin_status', {}, 'how many films and notes'),
}


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


@pytest.fixture(scope='module')
def marcels_key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """marcel-agent's signing key, made the way marcel-agent makes it. Gives the file it is kept in."""
    folder = tmp_path_factory.mktemp('key')
    Notes.in_folder(folder).public_keys()
    return folder / KEY_FILE


@pytest.fixture(scope='module')
def kit_service(marcels_key: Path) -> Generator[str]:
    """The kit's example service, running as its own program, knowing marcel-agent's public key.
    Gives its address for MCP."""
    port = _free_port()
    public_keys = Notes(marcels_key).public_keys()
    started = subprocess.Popen(
        [
            *('uv', 'run', '--quiet', '--project', str(KIT)),
            *('uvicorn', '--factory', 'example.service:service.app', '--host', '127.0.0.1', '--port', str(port)),
        ],
        cwd=KIT,
        env={**os.environ, 'MARCEL_KIT_AGENT_KEYS': json.dumps(public_keys)},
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
        assert started.poll() is None, 'the kit service stopped while starting'
        try:
            with urllib.request.urlopen(health, timeout=1) as answer:
                if json.load(answer)['status'] == 'ok':
                    return
        except OSError:
            time.sleep(0.2)
    pytest.fail('the kit service did not come up within a minute')


SEEN: list[ModelMessage] = []
"""Every message the stand-in model was sent, in this test."""


@pytest.fixture
def marcel(
    kit_service: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient]:
    """marcel-agent, assembled the way the server starts it, pointed at the running kit service by
    its address and its name. Ann is the family's owner, Ben a member."""
    yield from _marcel(kit_service, 'example-family', marcels_key, tmp_path, monkeypatch)


def _marcel(
    address: str, service: str, key: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient]:
    family = [_member('ann', 'owner'), _member('ben', 'member')]
    (data / 'family.json').write_text(json.dumps(family))
    shutil.copy2(key, data / KEY_FILE)
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', address)
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', service)
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', '')
    SEEN.clear()
    backend = build_backend()
    # A model that cannot search for tools by itself, so it uses the search marcel-agent offers.
    stand_in = FunctionModel(
        stream_function=_streams_its_answer, profile=ModelProfile(supported_native_tools=frozenset())
    )
    with backend.agent.override(model=stand_in), TestClient(backend.app) as client:
        yield client


def _member(member_id: str, role: str) -> dict[str, str]:
    return {
        'id': member_id,
        'name': member_id.title(),
        'role': role,
        'token_sha256': hash_token(f'{member_id}-app'),
        'connections_token': f'{member_id}-connections',
    }


async def _streams_its_answer(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
    """The same answer, streamed the way the app's endpoint asks for it."""
    SEEN.extend(messages)
    [part] = _finds_and_calls_the_tool(messages).parts
    if isinstance(part, TextPart):
        yield part.content
    else:
        assert isinstance(part, ToolCallPart)
        yield {0: DeltaToolCall(name=part.tool_name, json_args=part.args_as_json_str())}


def _finds_and_calls_the_tool(messages: list[ModelMessage]) -> ModelResponse:
    first = messages[0]
    assert isinstance(first, ModelRequest)
    [asked] = [part.content for part in first.parts if type(part) is UserPromptPart]
    tool, arguments, words = CALLS[str(asked)]
    answered = {
        part.tool_name: part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }
    if 'search_tools' not in answered:
        return ModelResponse(parts=[ToolCallPart('search_tools', {'queries': [words]})])
    searched: dict[str, Any] = answered['search_tools']  # pyrefly: ignore[bad-assignment]  (a search returns a dict)
    found = [match['name'] for match in searched['discovered_tools']]
    if tool not in found:
        return ModelResponse(parts=[TextPart(f'No {tool} for me. Found: {", ".join(sorted(found))}')])
    if tool not in answered:
        return ModelResponse(parts=[ToolCallPart(tool, arguments)])
    return ModelResponse(parts=[TextPart(f'The service says: {json.dumps(answered[tool])}')])


def _ask(marcel: TestClient, member: str, text: str) -> str:
    reply = marcel.post('/agent', json=turn_body(text), headers={'Authorization': f'Bearer {member}-app'})
    assert reply.status_code == 200, reply.text
    return reply.text


def test_a_tool_that_reads_runs_without_asking(marcel: TestClient) -> None:
    reply = _ask(marcel, 'ben', 'Is Up here?')

    assert reply_text(reply) == ('The service says: {"films": [{"title": "Up", "year": 2009, "status": "available"}]}')
    assert events_in(reply)[-1]['outcome'] == {'type': 'success'}


def test_a_tool_that_writes_asks_in_its_declared_words_with_its_button(marcel: TestClient) -> None:
    reply = _ask(marcel, 'ben', 'Ask for Up, the series')

    outcome = events_in(reply)[-1]['outcome']
    assert outcome['type'] == 'interrupt', outcome
    [question] = outcome['interrupts']
    assert question['message'] == 'Request Up as a series for the family?'
    assert question['metadata'] == {'question': 'Request Up as a series for the family?', 'button': 'Request'}


def test_an_optional_part_of_the_question_is_left_out_when_the_call_does_not_fill_it(marcel: TestClient) -> None:
    [question] = events_in(_ask(marcel, 'ben', 'Ask for Up'))[-1]['outcome']['interrupts']

    assert question['message'] == 'Request Up for the family?'


def test_a_group_for_the_owner_is_not_offered_to_a_member(marcel: TestClient) -> None:
    reply = _ask(marcel, 'ben', 'How much does the service hold?')

    assert reply_text(reply) == 'No admin_status for me. Found: media_search, notes_add, notes_list'


def test_a_group_for_the_owner_is_offered_to_the_owner_and_the_tool_sees_who_is_calling(marcel: TestClient) -> None:
    reply = _ask(marcel, 'ann', 'How much does the service hold?')

    # The service names Ann: marcel-agent's note for her arrived and was accepted.
    assert reply_text(reply) == 'The service says: {"films": 3, "notes": 0, "asked_by": "ann"}'


def test_the_note_never_reaches_the_model(marcel: TestClient) -> None:
    _ask(marcel, 'ann', 'How much does the service hold?')

    seen = ModelMessagesTypeAdapter.dump_json(SEEN).decode()
    assert '"asked_by":"ann"' in seen.replace(' ', ''), 'the model did not see the tool answer at all'
    # Every signed note starts with these letters: its header, '{"', written in base64.
    assert 'eyJ' not in seen
    assert 'ann-connections' not in seen


def test_a_service_that_marcel_agent_signs_for_by_the_wrong_name_lets_nothing_in(
    kit_service: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(kit_service, 'another-family', marcels_key, tmp_path, monkeypatch):
        reply = _ask(marcel, 'ann', 'Is Up here?')

        assert events_in(reply)[-1]['type'] == 'RUN_ERROR'
        assert 'The service says' not in reply_text(reply)
