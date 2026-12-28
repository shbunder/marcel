"""marcel-agent and a real service built with the connection kit, proven together.

The kit's own example service (`src/kit/example/service.py`) is started as its own program, on
a free port, given marcel-agent's public key as the family would give it. marcel-agent is
assembled the way the server starts it and pointed at it. Only the model is a stand-in: it calls
the tool the member's message names if it is offered, and otherwise loads the tool's group from
the list it was shown, then says what came back. It keeps everything it is shown, so a test can
see what the model saw.
"""

import asyncio
import base64
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import urllib.request
from collections.abc import AsyncIterator, Callable, Generator, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, cast

import httpx2
import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic_ai import RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelRequestPart,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.tools import ToolDefinition

from marcel_agent.agent import MarcelAgent, MemberDeps
from marcel_agent.connections import KitService, SignedProof
from marcel_agent.family import Assistant, hash_token
from marcel_agent.main import CONNECTIONS_KEPT, build_backend
from marcel_agent.proofs import KEY_FILE, Proofs
from tests.support.app_driver import events_in, reply_text, turn_body
from tests.support.held_port import address_of, hold_a_port, refusing

# Looked for upwards, because mutation testing runs these tests from a copy one folder deeper.
KIT = next(folder / 'src' / 'kit' for folder in Path(__file__).parents if (folder / 'src' / 'kit').is_dir())
SERVICE = 'example-family'

# What the stand-in model does for each message: the group it loads, and the call it makes.
CALLS: dict[str, tuple[str, str, dict[str, Any]]] = {
    'Is Up here?': ('media', 'media_search', {'title': 'up'}),
    'Ask for Up, the series': ('media', 'media_request', {'title': 'Up', 'kind': 'series'}),
    'Ask for Up': ('media', 'media_request', {'title': 'Up'}),
    'What do the notes say?': ('notes', 'notes_list', {}),
    'Add milk to the notes': ('notes', 'notes_add', {'line': 'milk'}),
    'How much does the service hold?': ('admin', 'admin_status', {}),
    'How much do the notes hold?': ('notes', 'admin_status', {}),
    'What is in my vault?': ('vault', 'vault_list', {}),
}
EVERY_TOOL = {
    'media_search',
    'media_request',
    'notes_list',
    'notes_add',
    'admin_status',
    'vault_list',
    'vault_add',
}
"""Every tool of the example service."""

CATALOGUE = 'The following capabilities are deferred and can be loaded using the `load_capability` tool.'
"""How the model library starts the list of groups it shows the model."""


@pytest.fixture
def nobody() -> Generator[str]:
    """An address for MCP where every caller is refused, and where no other program can start to."""
    with refusing() as address:
        yield f'{address}/mcp'


@pytest.fixture(scope='module')
def marcels_key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """marcel-agent's signing key, made the way marcel-agent makes it. Gives the file it is kept in."""
    folder = tmp_path_factory.mktemp('key')
    Proofs.in_folder(folder).public_keys()
    return folder / KEY_FILE


def _the_example(fd: int) -> list[str]:
    return ['uvicorn', '--factory', 'example.service:service.app', '--fd', str(fd)]


class Running:
    """The kit's example service, running as its own program, knowing marcel-agent's public key."""

    def __init__(
        self, key: Path, held: socket.socket | None = None, *, program: Callable[[int], list[str]] | None = None
    ) -> None:
        """`held`: the port to run on; left out, a free one. `program`: what to run, given the
        file descriptor of the socket it listens on; left out, the kit's example service."""
        self._held = held or hold_a_port()
        self.port: int = self._held.getsockname()[1]
        self._base = address_of(self._held)
        self.address = f'{self._base}/mcp'
        # A folder of its own: each start has a new family key, which could not read another's files.
        self.data = Path(tempfile.mkdtemp(prefix='kit-data-', dir=key.parent))
        self._started = subprocess.Popen(
            ['uv', 'run', '--quiet', '--project', str(KIT), *(program or _the_example)(self._held.fileno())],
            pass_fds=[self._held.fileno()],
            cwd=KIT,
            # Its own group: the service runs under `uv`, so a signal to the group reaches the service itself.
            start_new_session=True,
            env={
                **os.environ,
                'MARCEL_KIT_AGENT_KEYS': json.dumps(Proofs(key).public_keys()),
                # The example keeps sign-ins, so it starts only with a family key and a folder.
                'MARCEL_KIT_SECRET_KEY': base64.urlsafe_b64encode(os.urandom(32)).decode(),
                'MARCEL_KIT_DATA': str(self.data),
            },
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            self._wait_until_up()
        except BaseException:
            self.stop()
            raise

    def _wait_until_up(self) -> None:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            assert self._started.poll() is None, 'the kit service stopped while starting'
            try:
                with urllib.request.urlopen(f'{self._base}/health', timeout=1) as answer:
                    if json.load(answer)['status'] == 'ok':
                        return
            except OSError:
                time.sleep(0.2)
        pytest.fail('the kit service did not come up within a minute')

    def freeze(self) -> None:
        """Stops the program where it is, as a service that takes requests and never answers them (MAR-170)."""
        os.killpg(self._started.pid, signal.SIGSTOP)

    def stop(self) -> None:
        if self._started.poll() is None:
            # Continued first, in case a test froze it, so that it can be asked to end.
            os.killpg(self._started.pid, signal.SIGCONT)
            self._started.terminate()
            self._started.wait(timeout=10)
        self._held.close()


@pytest.fixture(scope='module')
def kit_service(marcels_key: Path) -> Generator[str]:
    """The example service, for every test of this file that does not stop it. Gives its address for MCP."""
    running = Running(marcels_key)
    try:
        yield running.address
    finally:
        running.stop()


@pytest.fixture
def own_service(marcels_key: Path) -> Generator[Running]:
    """An example service of the test's own, which the test may stop."""
    running = Running(marcels_key)
    try:
        yield running
    finally:
        running.stop()


@dataclass(frozen=True)
class Shown:
    """What the model was shown for one answer: its instructions and the tools it was offered.
    `since`: what the model library added to the conversation since, in its own voice, such as a
    changed list of groups. It leaves the instructions as they were, so the prompt cache holds."""

    instructions: str
    tools: tuple[ToolDefinition, ...]
    since: str = field(default='', compare=False)

    @property
    def names(self) -> set[str]:
        return {tool.name for tool in self.tools}

    @property
    def groups(self) -> list[str]:
        """The latest list of groups, one line each, as the model library wrote it."""
        found = re.findall(re.escape(CATALOGUE) + r'[^\n]*\n((?:- [^\n]*\n?)*)', f'{self.instructions}\n{self.since}')
        return found[-1].splitlines() if found else []


SEEN: list[ModelMessage] = []
"""Every message the stand-in model was sent, in this test."""
SHOWN: list[Shown] = []
"""What the stand-in model was shown for each answer, in this test."""
ADDRESSES: list[str] = []
"""The path of every request marcel-agent sent the service, in order."""
CALLERS: list[tuple[str, str]] = []
"""Who the proof on each of those requests named: the member and their role."""


@pytest.fixture(autouse=True)
def addresses_are_noted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every request to a kit service carries a signed proof, so the proof's signer sees its address."""
    signs = SignedProof.auth_flow

    def noting(self: SignedProof, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        signed = next(signs(self, request))
        claims = jwt.decode(
            signed.headers['Authorization'].removeprefix('Bearer '), options={'verify_signature': False}
        )
        ADDRESSES.append(signed.url.path)
        CALLERS.append((claims['sub'], claims['role']))
        yield signed

    ADDRESSES.clear()
    CALLERS.clear()
    monkeypatch.setattr(SignedProof, 'auth_flow', noting)


@dataclass
class Marcel:
    client: TestClient
    services: tuple[KitService, ...]
    agent: MarcelAgent


@pytest.fixture
def marcel(kit_service: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Marcel]:
    """marcel-agent, assembled the way the server starts it, pointed at the running kit service by
    its address and its name. Ann is the family's owner, Ben a member."""
    yield from _marcel(kit_service, SERVICE, marcels_key, tmp_path, monkeypatch)


def _marcel(address: str, service: str, key: Path, data: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Marcel]:
    family = [_member('ann', 'owner'), _member('ben', 'member')]
    (data / 'family.json').write_text(json.dumps(family))
    shutil.copy2(key, data / KEY_FILE)
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', address)
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', service)
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    SEEN.clear()
    SHOWN.clear()
    backend = build_backend()
    # A model that cannot search for tools by itself, as a model without the provider's own search.
    stand_in = FunctionModel(
        stream_function=_streams_its_answer, profile=ModelProfile(supported_native_tools=frozenset())
    )
    with backend.agent.override(model=stand_in), TestClient(backend.app) as client:
        yield Marcel(client, backend.services, backend.agent)


def _member(member_id: str, role: str) -> dict[str, str]:
    return {
        'id': member_id,
        'name': member_id.title(),
        'role': role,
        'token_sha256': hash_token(f'{member_id}-app'),
    }


async def _streams_its_answer(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
    """The same answer, streamed the way the app's endpoint asks for it."""
    SEEN.extend(messages)
    since = '\n'.join(
        part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, UserPromptPart) and isinstance(part.content, str) and part.content.startswith('<system>')
    )
    shown = Shown(info.instructions or '', tuple(info.function_tools), since)
    SHOWN.append(shown)
    [part] = _loads_and_calls_the_tool(messages, shown).parts
    if isinstance(part, TextPart):
        yield part.content
    else:
        assert isinstance(part, ToolCallPart)
        yield {0: DeltaToolCall(name=part.tool_name, json_args=part.args_as_json_str())}


def _loads_and_calls_the_tool(messages: list[ModelMessage], shown: Shown) -> ModelResponse:
    """Calls the tool if it is offered. If not, loads its group, or else the service, if either is
    in the list. Then says what came back."""
    this_turn = _since_the_last_message_of_the_member(messages)
    [asked] = [
        part.content for part in this_turn[0].parts if isinstance(part, UserPromptPart) and _from_the_member(part)
    ]
    group, tool, arguments = CALLS[str(asked)]
    answered = {
        part.tool_name: part.content
        for message in this_turn
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }
    loaded: dict[str, str] | None = answered.get('load_capability')  # pyrefly: ignore[bad-assignment]  (a load answers a dict)
    if tool in answered:
        return ModelResponse(parts=[TextPart(f'The service says: {json.dumps(answered[tool])}')])
    if loaded is not None and not loaded['message'].startswith("Capability '"):
        return ModelResponse(parts=[TextPart(f'Loading said: {loaded["message"]}')])
    if tool in shown.names:
        return ModelResponse(parts=[ToolCallPart(tool, arguments)])
    if loaded is not None:
        return ModelResponse(parts=[TextPart(f'No {tool} after loading.')])
    for line in shown.groups:
        name = line[2:].split(':')[0]
        # The tool's group, or a service shown as one line because its groups could not be read.
        if name == f'{SERVICE}/{group}' or '/' not in name:
            return ModelResponse(parts=[ToolCallPart('load_capability', {'id': name})])
    return ModelResponse(parts=[TextPart(f'No {group} for me. Groups: {" ".join(shown.groups)}')])


def _since_the_last_message_of_the_member(messages: list[ModelMessage]) -> list[ModelMessage]:
    starts = max(
        index
        for index, message in enumerate(messages)
        if isinstance(message, ModelRequest) and any(_from_the_member(part) for part in message.parts)
    )
    return messages[starts:]


def _from_the_member(part: ModelRequestPart) -> bool:
    """A message of the member's, not one the model library writes in the user's place, such as
    `<system>The following tool(s) are now available ...` after a load."""
    return type(part) is UserPromptPart and not str(part.content).startswith('<system>')


def _ask(marcel: Marcel, member: str, text: str) -> str:
    reply = marcel.client.post('/agent', json=turn_body(text), headers={'Authorization': f'Bearer {member}-app'})
    assert reply.status_code == 200, reply.text
    return reply.text


def _says_yes(marcel: Marcel, member: str, question: str) -> str:
    body = turn_body('')
    body['messages'] = []
    body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': {'approved': True}}]
    reply = marcel.client.post('/agent', json=body, headers={'Authorization': f'Bearer {member}-app'})
    assert reply.status_code == 200, reply.text
    return reply.text


MEDIA = f'- {SERVICE}/media: Films and series: look one up, ask for one'
NOTES = f'- {SERVICE}/notes: The family notes: read them, add a line'
ADMIN = f'- {SERVICE}/admin: Looking after this service: what it holds'
VAULT = f'- {SERVICE}/vault: A pretend outside vault, for trying sign-ins: one test password opens it'


# What the model sees first.


def test_no_other_program_can_take_the_port_while_the_service_starts(marcels_key: Path) -> None:
    """The moment between choosing the port and using it, on a computer where other sessions test too (MAR-43)."""
    refused: list[int] = []

    def while_another_wants_it(fd: int) -> list[str]:
        with socket.socket(fileno=os.dup(fd)) as handed:
            port = handed.getsockname()[1]
        with pytest.raises(OSError, match='Address already in use'):
            HTTPServer(('127.0.0.1', port), BaseHTTPRequestHandler)
        refused.append(port)
        return _the_example(fd)

    running = Running(marcels_key, program=while_another_wants_it)
    running.stop()

    assert refused == [running.port]


def test_before_loading_the_model_sees_one_line_per_group_the_member_may_have_and_the_tool_that_starts_loaded(
    marcel: Marcel,
) -> None:
    _ask(marcel, 'ben', 'Is Up here?')

    first = SHOWN[0]
    assert first.groups == [MEDIA, NOTES, VAULT]
    assert first.names & EVERY_TOOL == {'media_search'}
    assert 'load_capability' in first.names


def test_the_owner_sees_the_group_for_the_owner_as_well(marcel: Marcel) -> None:
    _ask(marcel, 'ann', 'Is Up here?')

    assert SHOWN[0].groups == [MEDIA, NOTES, ADMIN, VAULT]
    assert SHOWN[0].names & EVERY_TOOL == {'media_search'}


def test_what_the_model_sees_first_is_the_same_from_one_turn_to_the_next_and_needs_no_call_to_the_service(
    marcel: Marcel,
) -> None:
    ADDRESSES.clear()  # The copy of the service's tools was read when marcel-agent started.

    _ask(marcel, 'ben', 'Is Up here?')
    first_turn = SHOWN[0]
    SHOWN.clear()
    _ask(marcel, 'ben', 'Is Up here?')

    assert SHOWN[0] == first_turn
    # Only the two calls of media_search reached the service; nothing was asked to show the model its tools.
    assert set(ADDRESSES) == {'/mcp/media'}


def test_marcel_agent_reads_the_services_tools_when_it_starts(marcel: Marcel) -> None:
    [service] = marcel.services

    assert service.copy is not None
    assert [group.id for group in service.copy.groups] == ['media', 'notes', 'admin', 'vault']
    assert {tool.name for tool in service.copy.tools} == EVERY_TOOL
    # Read once, at the address for all groups, by marcel-agent itself as the owner, who may have every group.
    assert ADDRESSES and set(ADDRESSES) == {'/mcp'}
    assert set(CALLERS) == {('marcel-agent', 'owner')}


# Loading a group.


def test_loading_a_group_offers_exactly_that_groups_tools(marcel: Marcel) -> None:
    _ask(marcel, 'ben', 'What do the notes say?')

    before, after = SHOWN[0], SHOWN[1]
    assert after.names - before.names == {'notes_list', 'notes_add'}
    assert after.groups == before.groups


def test_a_tool_is_called_at_its_groups_own_address(marcel: Marcel) -> None:
    ADDRESSES.clear()
    CALLERS.clear()

    reply = _ask(marcel, 'ann', 'How much does the service hold?')

    # The service names Ann: marcel-agent's proof for her arrived and was accepted.
    assert reply_text(reply) == 'The service says: {"films": 3, "notes": 0, "asked_by": "ann"}'
    # Loading the group checked its tools there, and the call went there, for Ann.
    assert set(ADDRESSES) == {'/mcp/admin'}
    assert set(CALLERS) == {('ann', 'owner')}


def test_a_group_for_the_owner_is_not_offered_to_a_member(marcel: Marcel) -> None:
    reply = _ask(marcel, 'ben', 'How much does the service hold?')

    assert reply_text(reply) == f'No admin for me. Groups: {MEDIA} {NOTES} {VAULT}'


def test_a_load_that_finds_the_services_tools_changed_reads_them_again(marcel: Marcel) -> None:
    [service] = marcel.services
    assert service.copy is not None
    # As if the service had added notes_add since marcel-agent read its tools.
    service.copy = type(service.copy)(
        service.copy.groups, tuple(tool for tool in service.copy.tools if tool.name != 'notes_add')
    )

    first = _ask(marcel, 'ann', 'Add milk to the notes')
    second = _ask(marcel, 'ann', 'Add milk to the notes')

    assert reply_text(first) == 'No notes_add after loading.'
    assert {tool.name for tool in service.copy.tools} == EVERY_TOOL
    [question] = events_in(second)[-1]['outcome']['interrupts']
    assert question['message'] == 'Add "milk" to the family notes?'


def test_a_groups_address_answers_only_for_that_groups_tools(marcel: Marcel) -> None:
    [service] = marcel.services
    assert service.copy is not None
    # As if marcel-agent's copy put admin_status in the notes group: it is then called at /mcp/notes.
    moved = [
        tool.model_copy(update={'meta': {**(tool.meta or {}), 'marcel/group': 'notes'}})
        if tool.name == 'admin_status'
        else tool
        for tool in service.copy.tools
    ]
    service.copy = type(service.copy)(service.copy.groups, tuple(moved))

    reply = _ask(marcel, 'ann', 'How much do the notes hold?')

    # The failure reaches the model as a failed result, which it can tell the member about. The group's list does
    # not have the tool, so it is said in words before anything is called (MAR-201).
    assert 'no longer offers the tool admin_status' in reply_text(reply)
    [answer] = [
        part
        for message in SEEN
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == 'admin_status'
    ][-1:]
    assert answer.outcome == 'failed'


# Asking first, and who is calling.


def test_a_tool_that_reads_runs_without_asking(marcel: Marcel) -> None:
    reply = _ask(marcel, 'ben', 'Is Up here?')

    assert reply_text(reply) == ('The service says: {"films": [{"title": "Up", "year": 2009, "status": "available"}]}')
    assert events_in(reply)[-1]['outcome'] == {'type': 'success'}


def test_a_tool_that_writes_asks_in_its_declared_words_with_its_button(marcel: Marcel) -> None:
    reply = _ask(marcel, 'ben', 'Ask for Up, the series')

    outcome = events_in(reply)[-1]['outcome']
    assert outcome['type'] == 'interrupt', outcome
    [question] = outcome['interrupts']
    assert question['message'] == 'Request “Up” as a “series” for the family?'
    assert question['metadata'] == {
        'question': 'Request “Up” as a “series” for the family?',
        'button': 'Request',
        # MAR-10: the card the app draws, the connection's words and the values apart.
        'card': {
            'says': [
                {'words': 'Request '},
                {'value': 'Up'},
                {'words': ' as a '},
                {'value': 'series'},
                {'words': ' for the family?'},
            ],
            'button': 'Request',
            'details': [{'name': 'title', 'value': 'Up'}, {'name': 'kind', 'value': 'series'}],
        },
    }


def test_an_optional_part_of_the_question_is_left_out_when_the_call_does_not_fill_it(marcel: Marcel) -> None:
    [question] = events_in(_ask(marcel, 'ben', 'Ask for Up'))[-1]['outcome']['interrupts']

    assert question['message'] == 'Request “Up” for the family?'


def test_a_writing_tool_of_a_loaded_group_runs_at_its_groups_address_once_the_member_says_yes(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        [question] = events_in(_ask(marcel, 'ann', 'Add milk to the notes'))[-1]['outcome']['interrupts']
        ADDRESSES.clear()

        reply = _says_yes(marcel, 'ann', question['id'])

        assert reply_text(reply) == 'The service says: {"line": "milk", "count": 1}'
        assert set(ADDRESSES) == {'/mcp/notes'}


def test_the_proof_never_reaches_the_model(marcel: Marcel) -> None:
    _ask(marcel, 'ann', 'How much does the service hold?')

    seen = ModelMessagesTypeAdapter.dump_json(SEEN).decode()
    assert '"asked_by":"ann"' in seen.replace(' ', ''), 'the model did not see the tool answer at all'
    # Every signed proof starts with these letters: its header, '{"', written in base64.
    assert 'eyJ' not in seen
    assert 'ann-connections' not in seen


# A service that does not answer.

NOT_ANSWERING = (
    f'The {SERVICE} service is not answering, so its tools cannot be used right now. '
    'Nothing was done. Tell the person, and try again later.'
)


def test_a_service_that_stopped_leaves_marcel_answering_and_a_load_says_so_plainly(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        own_service.stop()

        reply = _ask(marcel, 'ben', 'What do the notes say?')

        assert reply_text(reply) == f'Loading said: {NOT_ANSWERING}'
        assert events_in(reply)[-1]['outcome'] == {'type': 'success'}


def test_a_service_that_stopped_after_a_group_was_loaded_fails_the_call_with_a_plain_sentence(
    own_service: Running,
    marcels_key: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        _ask(marcel, 'ben', 'What do the notes say?')
        own_service.stop()
        caplog.clear()

        reply = _ask(marcel, 'ben', 'What do the notes say?')

        assert reply_text(reply) == f'The service says: {json.dumps(NOT_ANSWERING)}'
        assert events_in(reply)[-1]['outcome'] == {'type': 'success'}
        [logged] = [record for record in caplog.records if record.name == 'marcel_agent.connections']
        assert logged.getMessage() == f'notes_list could not be reached at {own_service.address}/notes'
        assert logged.exc_info is not None


def test_a_service_that_freezes_after_a_group_was_loaded_ends_the_turn_in_words(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Takes the request and never answers it: the turn is answered in seconds, not held to the turn's limit."""
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        _ask(marcel, 'ben', 'What do the notes say?')
        own_service.freeze()

        reply = _ask(marcel, 'ben', 'What do the notes say?')

        assert reply_text(reply) == f'The service says: {json.dumps(NOT_ANSWERING)}'
        assert events_in(reply)[-1]['outcome'] == {'type': 'success'}


def test_a_service_that_is_down_when_marcel_starts_shows_one_line_and_loading_it_says_so_plainly(
    nobody: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for marcel in _marcel(nobody, SERVICE, marcels_key, tmp_path, monkeypatch):
        reply = _ask(marcel, 'ben', 'Is Up here?')

        assert SHOWN[0].groups == [f'- {SERVICE}: Not answering right now. Load it to try again.']
        assert SHOWN[0].names & EVERY_TOOL == set()
        assert reply_text(reply) == f'Loading said: {NOT_ANSWERING}'
        assert events_in(reply)[-1]['outcome'] == {'type': 'success'}
        logged = [record for record in caplog.records if record.name == 'marcel_agent.connections']
        # At the start, at the start of the turn, and when the AI loaded the service's line.
        assert [record.getMessage() for record in logged] == [
            f'The tools of {SERVICE} could not be read at {nobody}'
        ] * 3
        assert all(record.exc_info is not None for record in logged)


async def _calls_what_it_called_before(
    messages: list[ModelMessage], _: AgentInfo
) -> AsyncIterator[str | DeltaToolCalls]:
    """A model that calls a tool it knows from the conversation, offered or not, until it is told something of it."""
    answers = [str(part.content) for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
    told = [answer for answer in answers if not answer.startswith('Unknown tool')]
    if told:
        yield f'The service says: {json.dumps(told[0])}'
    else:
        yield {0: DeltaToolCall(name='notes_list', json_args='{}')}


def test_after_a_restart_with_the_service_down_a_tool_called_before_is_answered_in_words(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The conversation holds a call to a tool of the service, and marcel-agent starts while it is out of reach
    (MAR-171). Such a call was one to an unknown tool, and the member got no answer."""
    before = ''
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        assert reply_text(_ask(marcel, 'ben', 'What do the notes say?')).startswith('The service says: ')
        before = SHOWN[-1].instructions
    own_service.stop()

    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        with marcel.agent.override(model=FunctionModel(stream_function=_calls_what_it_called_before)):
            insists = _ask(marcel, 'ben', 'What do the notes say?')
        other = _ask(marcel, 'ben', 'Is Up here?')

        assert marcel.services[0].copy is None
        assert reply_text(insists) == f'The service says: {json.dumps(NOT_ANSWERING)}'
        assert events_in(insists)[-1]['outcome'] == {'type': 'success'}
        assert NOT_ANSWERING in reply_text(other)
        # What the AI is shown is what it was shown before the restart, so the prompt cache holds.
        assert SHOWN[-1].instructions == before


def test_after_a_restart_with_the_service_down_and_no_kept_tools_a_tool_called_before_is_answered_in_words(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first start of a version that keeps the tools, or one after the file was removed (MAR-171)."""
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        assert reply_text(_ask(marcel, 'ben', 'What do the notes say?')).startswith('The service says: ')
    own_service.stop()
    (tmp_path / CONNECTIONS_KEPT).unlink()

    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        with marcel.agent.override(model=FunctionModel(stream_function=_calls_what_it_called_before)):
            insists = _ask(marcel, 'ben', 'What do the notes say?')
        other = _ask(marcel, 'ben', 'Is Up here?')

        assert reply_text(insists) == f'The service says: {json.dumps(NOT_ANSWERING)}'
        assert events_in(insists)[-1]['outcome'] == {'type': 'success'}
        assert NOT_ANSWERING in reply_text(other)


def test_a_yes_after_such_a_restart_is_told_that_nothing_was_done(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question: dict[str, Any] = {}
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        [question] = events_in(_ask(marcel, 'ann', 'Add milk to the notes'))[-1]['outcome']['interrupts']
    own_service.stop()
    (tmp_path / CONNECTIONS_KEPT).unlink()

    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        reply = _says_yes(marcel, 'ann', question['id'])

        assert reply_text(reply) == f'The service says: {json.dumps(NOT_ANSWERING)}'
        assert events_in(reply)[-1]['outcome'] == {'type': 'success'}


def test_a_service_that_comes_up_after_marcel_is_offered_from_the_next_message(
    marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = hold_a_port()
    for marcel in _marcel(f'{address_of(held)}/mcp', SERVICE, marcels_key, tmp_path, monkeypatch):
        while_down = _ask(marcel, 'ben', 'Is Up here?')
        running = Running(marcels_key, held)
        try:
            SHOWN.clear()
            once_up = _ask(marcel, 'ben', 'Is Up here?')
        finally:
            running.stop()

        assert reply_text(while_down) == f'Loading said: {NOT_ANSWERING}'
        assert SHOWN[0].groups == [MEDIA, NOTES, VAULT]
        assert reply_text(once_up).startswith('The service says: {"films": [{"title": "Up"')


def test_loading_the_line_of_a_service_that_came_up_meanwhile_says_its_groups_follow(
    own_service: Running, marcels_key: Path
) -> None:
    service = KitService(own_service.address, service=SERVICE, proofs=Proofs(marcels_key))
    ben = MemberDeps(
        member_id='ben',
        role='member',
        daily_budget_usd=None,
        assistant=Assistant(),
    )

    said = asyncio.run(service.loaded(SERVICE, cast(RunContext[MemberDeps], type('Ctx', (), {'deps': ben})())))

    assert said == f'The {SERVICE} service is answering again. Its groups are offered from the next message.'
    assert service.copy is not None
    assert [group.id for group in service.copy.groups] == ['media', 'notes', 'admin', 'vault']


def test_a_service_that_marcel_agent_signs_for_by_the_wrong_name_lets_nothing_in(
    kit_service: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(kit_service, 'another-family', marcels_key, tmp_path, monkeypatch):
        reply = _ask(marcel, 'ann', 'Is Up here?')

        assert marcel.services[0].copy is None
        assert 'The service says' not in reply_text(reply)
        assert 'another-family service is not answering' in reply_text(reply)


# The app's connection screens, relayed for the member.

PASSWORD = 'open-sesame'
"""The one password the example's pretend vault accepts."""
VAULT_LOGIN = {'username': 'ben-at-the-vault', 'password': PASSWORD}


def _screen(marcel: Marcel, member: str, path: str, body: dict[str, Any] | None = None) -> httpx2.Response:
    headers = {'Authorization': f'Bearer {member}-app'}
    if body is None:
        return marcel.client.get(path, headers=headers)
    return marcel.client.post(path, json=body, headers=headers)


def _states(answer: httpx2.Response) -> dict[str, str]:
    assert answer.status_code == 200, answer.text
    return {connection['id']: connection['state'] for connection in answer.json()['connections']}


def test_the_app_lists_a_members_connections_through_marcel(marcel: Marcel) -> None:
    ADDRESSES.clear()
    CALLERS.clear()

    ben = _screen(marcel, 'ben', '/connections')
    ann = _screen(marcel, 'ann', '/connections')

    assert _states(ben) == {'media': 'on', 'notes': 'on', 'admin': 'owner-only', 'vault': 'off'}
    assert _states(ann) == {'media': 'on', 'notes': 'on', 'admin': 'on', 'vault': 'off'}
    [vault] = [connection for connection in ben.json()['connections'] if connection['id'] == 'vault']
    assert [field['name'] for field in vault['signIn']['fields']] == ['username', 'password']
    assert ADDRESSES == ['/connections', '/connections']
    assert CALLERS == [('ben', 'member'), ('ann', 'owner')]


def test_a_member_signs_in_sees_it_on_and_switches_it_off_and_no_answer_holds_the_password(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        signed_in = _screen(marcel, 'ben', '/connections/vault/sign-in', {'values': VAULT_LOGIN})
        listed = _screen(marcel, 'ben', '/connections')
        switched_off = _screen(marcel, 'ben', '/connections/vault/switch-off', {'forget': True})
        afterwards = _screen(marcel, 'ben', '/connections')

        assert (signed_in.status_code, signed_in.json()['connection']['state']) == (200, 'on')
        assert _states(listed)['vault'] == 'on'
        assert (switched_off.status_code, switched_off.json()['connection']['state']) == (200, 'off')
        assert _states(afterwards)['vault'] == 'off'
        for answer in (signed_in, listed, switched_off, afterwards):
            assert PASSWORD not in answer.text
        # Ann's connections are her own: Ben's sign-in is not hers.
        assert _states(_screen(marcel, 'ann', '/connections'))['vault'] == 'off'


def test_a_sign_in_the_outside_refuses_gives_its_reason_and_not_the_password(marcel: Marcel) -> None:
    refused = _screen(
        marcel, 'ben', '/connections/vault/sign-in', {'values': {'username': 'ben', 'password': 'not-it'}}
    )

    assert (refused.status_code, refused.json()) == (422, {'refused': 'the vault did not accept that password'})
    assert 'not-it' not in refused.text
    assert _states(_screen(marcel, 'ben', '/connections'))['vault'] == 'off'


def test_the_services_own_refusals_pass_through_unchanged(marcel: Marcel) -> None:
    missing = _screen(marcel, 'ben', '/connections/nothing_here/sign-in', {'values': {}})
    unfit = _screen(marcel, 'ben', '/connections/vault/sign-in', {'values': {'username': 'ben'}})

    assert (missing.status_code, missing.json()) == (404, {'error': "there is no connection 'nothing_here'"})
    assert unfit.status_code == 400
    assert list(unfit.json()) == ['error']


def test_a_service_whose_key_changed_says_so_to_the_app_in_its_own_words(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        assert _screen(marcel, 'ben', '/connections/vault/sign-in', {'values': VAULT_LOGIN}).status_code == 200
        for kept in own_service.data.rglob('*'):
            if re.fullmatch('[0-9a-f]{64}', kept.name):
                kept.write_bytes(b'written with another key')

        listed = _screen(marcel, 'ben', '/connections')

        assert (listed.status_code, listed.json()) == (
            500,
            {
                'error': "The service cannot read its kept sign-ins: the service's key changed. "
                'The owner needs to set it back, or everyone signs in again.'
            },
        )


def test_a_sign_in_through_the_app_never_reaches_the_model(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        assert _screen(marcel, 'ben', '/connections/vault/sign-in', {'values': VAULT_LOGIN}).status_code == 200

        reply = _ask(marcel, 'ben', 'Is Up here?')

        assert reply_text(reply).startswith('The service says: {"films": [{"title": "Up"')
        seen = ModelMessagesTypeAdapter.dump_json(SEEN).decode()
        assert 'Is Up here?' in seen, 'the model was not shown the message at all'
        # The group's own description speaks of sign-ins; the request itself never appears.
        for trace in (PASSWORD, 'ben-at-the-vault', '/sign-in', '/connections', '"values"', 'username'):
            assert trace not in seen
            assert all(trace not in shown.instructions for shown in SHOWN)


SPARE_KEY = 'key-ben-office-7731'


def _keys(answer: httpx2.Response) -> list[dict[str, Any]]:
    """The entries of the vault's spare keys, as an answer about the vault shows them."""
    assert answer.status_code == 200, answer.text
    [keys] = answer.json()['connection']['lists']
    return keys['entries']


def test_a_member_adds_renames_and_removes_a_spare_key_through_marcel_and_no_answer_holds_it(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        added = _screen(marcel, 'ben', '/connections/vault/lists/keys/entries', {'name': 'Office', 'value': SPARE_KEY})
        [entry] = _keys(added)
        entries = f'/connections/vault/lists/keys/entries/{entry["id"]}'
        renamed = _screen(marcel, 'ben', f'{entries}/rename', {'name': 'Work'})
        not_anns = _screen(marcel, 'ann', f'{entries}/remove', {})
        removed = _screen(marcel, 'ben', f'{entries}/remove', {})

        assert (entry['name'], entry['value']) == ('Office', None)
        assert [(kept['name'], kept['value']) for kept in _keys(renamed)] == [('Work', None)]
        # Ben's keys are his own: for Ann, his entry does not exist.
        assert (not_anns.status_code, not_anns.json()) == (404, {'error': f'Spare keys has no entry {entry["id"]!r}'})
        assert _keys(removed) == []
        for answer in (added, renamed, not_anns, removed):
            assert SPARE_KEY not in answer.text


def test_a_spare_key_the_vault_does_not_know_is_refused_with_its_reason(marcel: Marcel) -> None:
    refused = _screen(marcel, 'ann', '/connections/vault/lists/keys/entries', {'name': 'Old', 'value': 'not-a-key'})

    assert (refused.status_code, refused.json()) == (422, {'refused': 'the vault does not know that key'})
    assert 'not-a-key' not in refused.text
    [vault] = [
        shown for shown in _screen(marcel, 'ann', '/connections').json()['connections'] if shown['id'] == 'vault'
    ]
    assert vault['lists'][0]['entries'] == []


def test_a_spare_key_never_reaches_the_model(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        added = _screen(marcel, 'ben', '/connections/vault/lists/keys/entries', {'name': 'Office', 'value': SPARE_KEY})
        assert added.status_code == 200, added.text

        assert _screen(marcel, 'ben', '/connections/vault/sign-in', {'values': VAULT_LOGIN}).status_code == 200

        reply = _ask(marcel, 'ben', 'What is in my vault?')

        # The vault's own tools were loaded and called: the key would show there if anywhere.
        assert reply_text(reply).startswith('The service says: {"username": "ben-at-the-vault"')
        assert any('vault_list' in shown.names for shown in SHOWN)
        seen = ModelMessagesTypeAdapter.dump_json(SEEN).decode()
        for trace in (SPARE_KEY, 'Office', '/lists/', 'Spare keys'):
            assert trace not in seen
            assert all(trace not in shown.instructions for shown in SHOWN)


def test_the_services_not_connected_sentence_reaches_the_model_whole(marcel: Marcel) -> None:
    reply = _ask(marcel, 'ben', 'What is in my vault?')

    said = 'ben has not connected Vault yet. They can switch it on in the Marcel app. Nothing was done.'
    assert reply_text(reply) == f'The service says: {json.dumps(said)}'
    [answer] = [
        part
        for message in SEEN
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == 'vault_list'
    ]
    assert (answer.outcome, answer.content) == ('failed', said)


def test_without_an_answer_from_the_service_the_app_is_told_plainly(
    own_service: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(own_service.address, SERVICE, marcels_key, tmp_path, monkeypatch):
        own_service.stop()

        listed = _screen(marcel, 'ben', '/connections')
        signed_in = _screen(marcel, 'ben', '/connections/vault/sign-in', {'values': VAULT_LOGIN})

        sentence = 'The connection service is not answering right now. Nothing was changed. Try again in a moment.'
        assert (listed.status_code, listed.json()) == (503, {'error': sentence})
        assert (signed_in.status_code, signed_in.json()) == (503, {'error': sentence})
