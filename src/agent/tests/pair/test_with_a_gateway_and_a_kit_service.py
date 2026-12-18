"""marcel-agent with a gateway and a kit service at once, each its own running program (KIT-8).

As during the move from the older Harry to the one built with the kit: a stand-in gateway plays
the older Harry (a gateway, reached with each member's own token, in the two older settings) and
the kit's example service for the new one (in MARCEL_CONNECTIONS). Both offer a tool named
notes_add. The model and the gateway are the stand-ins.
"""

import functools
import json
import shutil
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.profiles import ModelProfile

from marcel_agent import main
from marcel_agent.connections import KitService
from marcel_agent.family import hash_token
from marcel_agent.main import build_backend
from marcel_agent.notes import KEY_FILE
from tests.pair.test_with_a_gateway import CONN_TOKEN, gateway
from tests.pair.test_with_a_kit_service import CATALOGUE, kit_service, marcels_key, nobody
from tests.support.app_driver import events_in, reply_text, turn_body
from tests.support.held_port import never_accepting, silent
from tests.support.listing_service import listing_service

__all__ = ['gateway', 'kit_service', 'marcels_key', 'nobody']  # Fixtures, used by name.

SERVICE = 'example-family'

# What the stand-in model does for each message, step by step: the words it searches the gateway
# with, the group it loads, and the tool it calls. A step whose tool is not offered is skipped.
STEPS: dict[str, list[tuple[str, dict[str, Any]]]] = {
    'Who am I?': [('search_tools', {'queries': ['account', 'notes']}), ('account_whoami', {})],
    'Add milk to the notes': [
        ('search_tools', {'queries': ['notes']}),
        ('load_capability', {'id': f'{SERVICE}/notes'}),
        ('notes_add', {'line': 'milk'}),
    ],
    'Is Up here?': [('media_search', {'title': 'up'})],
}

SHOWN: list[tuple[str, set[str]]] = []
"""What the model was shown for each answer: its instructions and the names of the tools offered."""


async def _answers(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
    offered = {tool.name for tool in info.function_tools}
    SHOWN.append((info.instructions or '', offered))
    parts = [part for message in messages if isinstance(message, ModelRequest) for part in message.parts]
    # Each test asks once, so the conversation holds one message typed by Ann. The model library's own
    # lines, such as the one after a load, are marked <system>.
    [asked] = [
        part.content for part in parts if type(part) is UserPromptPart and not str(part.content).startswith('<system>')
    ]
    steps = STEPS[str(asked)]
    done = [part for part in parts if isinstance(part, ToolReturnPart)]
    for name, arguments in steps[len(done) :]:
        if name in offered:
            yield {0: DeltaToolCall(name=name, json_args=json.dumps(arguments))}
            return
    yield f'Said: {json.dumps(done[-1].content) if done else "nothing"}'


def _marcel(gateway: str, kit: str, key: Path, data: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    family = [
        {
            'id': 'ann',
            'name': 'Ann',
            'role': 'owner',
            'token_sha256': hash_token('ann-app'),
            'connections_token': CONN_TOKEN,
        }
    ]
    (data / 'family.json').write_text(json.dumps(family))
    shutil.copy2(key, data / KEY_FILE)
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', gateway)
    monkeypatch.setenv('MARCEL_CONNECTIONS', json.dumps([{'url': kit, 'service': SERVICE}]))
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    SHOWN.clear()
    backend = build_backend()
    stand_in = FunctionModel(stream_function=_answers, profile=ModelProfile(supported_native_tools=frozenset()))
    with backend.agent.override(model=stand_in), TestClient(backend.app) as client:
        yield client


@pytest.fixture
def marcel(
    gateway: str, kit_service: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    yield from _marcel(gateway, kit_service, marcels_key, tmp_path, monkeypatch)


def _ask(marcel: TestClient, text: str) -> str:
    reply = marcel.post('/agent', json=turn_body(text), headers={'Authorization': 'Bearer ann-app'})
    assert reply.status_code == 200, reply.text
    return reply.text


def _groups(instructions: str) -> list[str]:
    _, _, after = instructions.partition(CATALOGUE)
    return [line.split(':')[0] for line in after.splitlines() if line.startswith('- ')]


def test_the_gateways_tools_are_found_by_search_beside_the_kit_services_groups(marcel: TestClient) -> None:
    reply = _ask(marcel, 'Who am I?')

    assert reply_text(reply) == 'Said: {"id": "owner", "name": "the owner"}'
    instructions, offered = SHOWN[0]
    assert _groups(instructions) == [f'- {SERVICE}/{group}' for group in ('media', 'notes', 'admin', 'vault')]
    assert {'search_tools', 'load_capability', 'media_search'} <= offered
    # The search found the gateway's account_whoami, and not its notes_add, which the kit service has too.
    assert 'account_whoami' in SHOWN[1][1]
    assert 'notes_add' not in SHOWN[1][1]


def test_a_tool_the_kit_service_and_the_gateway_both_have_is_the_kit_services(marcel: TestClient) -> None:
    outcome = events_in(_ask(marcel, 'Add milk to the notes'))[-1]['outcome']

    # The kit service's own question, not the gateway's "Approve notes_add(...)".
    assert outcome['type'] == 'interrupt', outcome
    [question] = outcome['interrupts']
    assert question['message'] == 'Add "milk" to the family notes?'


def test_a_gateway_that_is_down_leaves_the_kit_service_answering_and_the_model_is_told(
    nobody: str, kit_service: str, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for marcel in _marcel(nobody, kit_service, marcels_key, tmp_path, monkeypatch):
        reply = _ask(marcel, 'Is Up here?')

        assert reply_text(reply).startswith('Said: {"films": [{"title": "Up"')
        assert events_in(reply)[-1]['outcome'] == {'type': 'success'}
        assert (
            f'The connection service at {nobody} is not answering, so the tools it gives cannot be found or used '
            'right now. Tell the person if they ask for something it does.'
        ) in SHOWN[0][0]


# A service that hangs instead of refusing (MAR-58). Only the hanging one is given a short time to
# answer, so the test does not wait for real seconds and a busy computer does not fail the other.
HANGS = pytest.mark.parametrize('hanging', [silent, never_accepting])


@HANGS
def test_a_gateway_that_hangs_leaves_the_kit_service_answering_and_the_model_is_told(
    hanging: Callable[[], AbstractContextManager[str]],
    kit_service: str,
    marcels_key: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, 'connections_toolset', functools.partial(main.connections_toolset, answers_within=0.2))
    with hanging() as address:
        for marcel in _marcel(f'{address}/mcp', kit_service, marcels_key, tmp_path, monkeypatch):
            reply = _ask(marcel, 'Is Up here?')

            assert reply_text(reply).startswith('Said: {"films": [{"title": "Up"')
            assert events_in(reply)[-1]['outcome'] == {'type': 'success'}
            assert (
                f'The connection service at {address}/mcp is not answering, so the tools it gives cannot be found '
                'or used right now. Tell the person if they ask for something it does.'
            ) in SHOWN[0][0]


@HANGS
def test_a_kit_service_that_hangs_leaves_the_gateway_answering_and_the_model_is_told(
    hanging: Callable[[], AbstractContextManager[str]],
    gateway: str,
    marcels_key: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, 'KitService', functools.partial(main.KitService, answers_within=0.2))
    with hanging() as address:
        for marcel in _marcel(gateway, f'{address}/mcp', marcels_key, tmp_path, monkeypatch):
            reply = _ask(marcel, 'Who am I?')

            assert reply_text(reply) == 'Said: {"id": "owner", "name": "the owner"}'
            assert events_in(reply)[-1]['outcome'] == {'type': 'success'}
            assert f'- {SERVICE}: Not answering right now. Load it to try again.' in SHOWN[0][0].splitlines()


# A service that opens its session and only then hangs, on its list of tools (MAR-59). The other one keeps
# its five seconds here too.
ERAS = pytest.mark.parametrize('era', ['modern', 'older'])
AT_ONCE = 0.05


@ERAS
def test_a_gateway_that_hangs_on_its_list_leaves_the_kit_service_answering_and_the_model_is_told(
    era: Literal['modern', 'older'],
    kit_service: str,
    marcels_key: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, 'connections_toolset', functools.partial(main.connections_toolset, lists_within=AT_ONCE))
    with listing_service(era=era) as service:
        service.listing = 'hangs'
        for marcel in _marcel(service.url, kit_service, marcels_key, tmp_path, monkeypatch):
            reply = _ask(marcel, 'Is Up here?')

            assert reply_text(reply).startswith('Said: {"films": [{"title": "Up"')
            assert events_in(reply)[-1]['outcome'] == {'type': 'success'}
            assert (
                f'The connection service at {service.url} is not answering, so the tools it gives cannot be found '
                'or used right now. Tell the person if they ask for something it does.'
            ) in SHOWN[0][0]
    # It did open its session: what hung is the list.
    assert 'server/discover' in service.asked


@ERAS
def test_a_kit_service_that_hangs_on_its_list_leaves_the_gateway_answering_and_the_model_is_told(
    era: Literal['modern', 'older'],
    gateway: str,
    marcels_key: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def impatient(url: str, **settings: Any) -> KitService:
        kit = KitService(url, **settings)
        kit.lists_within = AT_ONCE
        return kit

    monkeypatch.setattr(main, 'KitService', impatient)
    with listing_service(era=era) as service:
        service.listing = 'hangs'
        for marcel in _marcel(gateway, service.url, marcels_key, tmp_path, monkeypatch):
            reply = _ask(marcel, 'Who am I?')

            assert reply_text(reply) == 'Said: {"id": "owner", "name": "the owner"}'
            assert events_in(reply)[-1]['outcome'] == {'type': 'success'}
            assert f'- {SERVICE}: Not answering right now. Load it to try again.' in SHOWN[0][0].splitlines()
    assert 'server/discover' in service.asked
