"""A gateway that cannot be reached, stops in the middle of a turn, or goes away between turns (MAR-170).

The member's turn must end with words, never with an empty reply: the model hears what could not be
looked up and says so in its own words. The gateway is a real program (`tests.pair.gateway`) reached at
the address the connections use; the model is the only stand-in. Each test drives Marcel through the
app's endpoint, `POST /agent`.
"""

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.profiles import ModelProfile

from marcel_agent import connections
from marcel_agent.family import hash_token
from marcel_agent.main import build_backend
from tests.support.app_driver import Patience, events_in, impatient, turn_body
from tests.support.held_port import address_of, hold_a_port

AGENT = Path(__file__).parents[2]
TOKEN = 'ben-token-for-the-gateway'
GATEWAY_URL = 'http://127.0.0.1:9/mcp'


@contextmanager
def running_gateway() -> Generator[tuple[subprocess.Popen[bytes], str]]:
    """A gateway program that lets in Ben's token. Its process is given, so a test can stop it."""
    held = hold_a_port()
    started = subprocess.Popen(
        [sys.executable, '-m', 'tests.pair.gateway'],
        cwd=AGENT,
        env={**os.environ, 'GATEWAY_FD': str(held.fileno()), 'GATEWAY_TOKEN': TOKEN},
        pass_fds=[held.fileno()],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_until_up(f'{address_of(held)}/health', started)
        yield started, f'{address_of(held)}/mcp'
    finally:
        if started.poll() is None:
            # Continued first, in case a test froze it, so that it can be asked to end.
            os.kill(started.pid, signal.SIGCONT)
            started.terminate()
            started.wait(timeout=10)
        held.close()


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


@contextmanager
def marcel_with(tmp_path: Path, url: str, model: FunctionModel) -> Generator[TestClient]:
    """marcel-agent, started the way the server starts it, with its gateway at `url` and this stand-in model.
    A request still unanswered after ten seconds fails, so a hang fails the test rather than holding it up."""
    family = [
        {
            'id': 'ben',
            'name': 'Ben',
            'role': 'owner',
            'token_sha256': hash_token('ben-app'),
            'connections_token': TOKEN,
        }
    ]
    (tmp_path / 'family.json').write_text(json.dumps(family))
    env = {
        'MARCEL_DATA_DIR': str(tmp_path),
        'MARCEL_CONNECTIONS_URL': url,
        'MARCEL_CONNECTIONS_SERVICE': '',
        'MARCEL_FALLBACK_MODEL': 'none',
    }
    previous = {name: os.environ.get(name) for name in env}
    os.environ.update(env)
    try:
        backend = build_backend()
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    with backend.agent.override(model=model), TestClient(impatient(backend.app, Patience(seconds=10))) as client:
        yield client


def _ask(client: TestClient, text: str) -> str:
    response = client.post('/agent', json=turn_body(text), headers={'Authorization': 'Bearer ben-app'})
    assert response.status_code == 200, response.text
    return response.text


def _types(stream: str) -> list[str]:
    return [event['type'] for event in events_in(stream)]


def _words(stream: str) -> str:
    """The reply's words, as the app shows them."""
    return ''.join(event['delta'] for event in events_in(stream) if event['type'] == 'TEXT_MESSAGE_CONTENT')


def _stream_of(decide: Any) -> Any:
    """Streams what `decide` answers, the way the endpoint asks for it: a sentence, or a call."""

    async def stream(messages: Any, info: AgentInfo) -> Any:
        [part] = decide(messages, info).parts
        if isinstance(part, TextPart):
            yield part.content
        else:
            assert isinstance(part, ToolCallPart)
            yield {0: DeltaToolCall(name=part.tool_name, json_args=part.args_as_json_str())}

    return stream


def _model(decide: Any) -> FunctionModel:
    return FunctionModel(
        decide,
        stream_function=_stream_of(decide),
        profile=ModelProfile(supported_native_tools=frozenset()),
    )


def _answers_of(messages: list[Any]) -> dict[str, str]:
    """What the tools answered since the member's last message: the current turn only."""
    answered: dict[str, str] = {}
    for message in messages:
        if not isinstance(message, ModelRequest):
            continue
        if any(isinstance(part, UserPromptPart) for part in message.parts):
            answered = {}
        for part in message.parts:
            if isinstance(part, ToolReturnPart):
                answered[part.tool_name] = str(part.content)
    return answered


def _messages_from_the_member(messages: list[Any]) -> int:
    """How many messages the member has sent in this conversation so far."""
    return sum(
        1
        for message in messages
        if isinstance(message, ModelRequest) and any(isinstance(part, UserPromptPart) for part in message.parts)
    )


def test_a_gateway_that_stops_answering_in_the_middle_of_a_call_ends_the_turn_in_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, 'CALL_ANSWERS_WITHIN', 0.5, raising=False)
    with running_gateway() as (started, url):

        def decide(messages: list[Any], info: AgentInfo) -> ModelResponse:
            answered = _answers_of(messages)
            if 'search_tools' not in answered:
                return ModelResponse(parts=[ToolCallPart('search_tools', {'queries': ['account']})])
            if 'account_whoami' not in answered:
                # Frozen after its list came back: the call is sent to a service that takes it and never answers.
                os.kill(started.pid, signal.SIGSTOP)
                return ModelResponse(parts=[ToolCallPart('account_whoami', {})])
            return ModelResponse(parts=[TextPart(answered['account_whoami'])])

        with marcel_with(tmp_path, url, _model(decide)) as client:
            stream = _ask(client, 'Who am I to the gateway?')

    assert 'RUN_ERROR' not in _types(stream)
    assert _words(stream) == (
        f'The connection service at {url} did not answer this call as it should, so it is not known whether '
        'what was asked was done. Do not ask for it again on your own: tell the person, who can decide whether '
        'to try again.'
    )


def test_a_gateway_gone_after_an_earlier_turn_is_answered_in_words_not_by_an_error(tmp_path: Path) -> None:
    with running_gateway() as (started, url):

        def decide(messages: list[Any], info: AgentInfo) -> ModelResponse:
            answered = _answers_of(messages)
            if 'account_whoami' in answered:
                return ModelResponse(parts=[TextPart(answered['account_whoami'])])
            # The second message is asked for the tool by name, as a model does once it has seen it before.
            if 'search_tools' in answered or _messages_from_the_member(messages) == 2:
                return ModelResponse(parts=[ToolCallPart('account_whoami', {})])
            return ModelResponse(parts=[ToolCallPart('search_tools', {'queries': ['account']})])

        with marcel_with(tmp_path, url, _model(decide)) as client:
            first = _ask(client, 'Who am I to the gateway?')
            assert 'RUN_ERROR' not in _types(first)
            started.terminate()
            started.wait(timeout=10)
            second = _ask(client, 'Am I free to swim at five today?')

    assert 'RUN_ERROR' not in _types(second)
    assert _words(second) == (
        f'The connection service at {url} is not answering, so the tools it gives cannot be found or used right '
        'now. Tell the person if they ask for something it does.'
    )


def test_a_gateway_unreachable_from_the_start_leaves_the_turn_answered_in_words(tmp_path: Path) -> None:
    def decide(messages: list[Any], info: AgentInfo) -> ModelResponse:
        # The model is told in its instructions that the service is not answering, and answers in words.
        assert f'The connection service at {GATEWAY_URL} is not answering' in (info.instructions or '')
        return ModelResponse(parts=[TextPart('The calendar cannot be reached right now.')])

    with marcel_with(tmp_path, GATEWAY_URL, _model(decide)) as client:
        stream = _ask(client, 'Am I free to swim at five today?')

    assert 'RUN_ERROR' not in _types(stream)
    assert _words(stream) == 'The calendar cannot be reached right now.'
