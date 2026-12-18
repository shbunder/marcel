"""marcel-agent and two real services built with the connection kit at once (KIT-8).

The first is the kit's own example service. The second is the same example run as its own program
under another name, with one group more: a diary each member signs in to. So the two share four
groups and every tool of them, as the older and the new Harry share weather during the move, and
the second has tools of its own. marcel-agent is assembled the way the server starts it: the first
in the two older settings, the second in MARCEL_CONNECTIONS. Only the model is a stand-in.
"""

import json
import shutil
from collections.abc import AsyncIterator, Generator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.profiles import ModelProfile

from marcel_agent.connections import KitService, SignedNote
from marcel_agent.family import hash_token
from marcel_agent.main import build_backend
from marcel_agent.notes import KEY_FILE
from tests.pair.test_with_a_kit_service import CATALOGUE, Running, marcels_key
from tests.support.app_driver import events_in, reply_text, turn_body

__all__ = ['marcels_key']  # A fixture, used by name.

FIRST = 'example-family'
SECOND = 'second-family'

SECOND_SERVICE = f"""
from pathlib import Path
from typing import TypedDict

import uvicorn

from example.service import service as example
from marcel_kit import Connector, Field, Form, SignIn, SignInRefused, serve


def diary_check(sign_in: SignIn) -> None:
    if sign_in['password'] != 'open-diary':
        raise SignInRefused('the diary did not accept that password')


diary = Connector(
    'diary',
    'A pretend diary, for trying a second service: one test password opens it',
    for_='adults',
    png=Path('tests/icon.png'),
    sign_in=Form(fields=[Field('password', 'Password', 'The diary password', secret=True)], check=diary_check),
)


class Page(TypedDict):
    lines: list[str]


@diary.tool(read_only=True, summary='I read your diary')
def diary_read(sign_in: SignIn) -> Page:
    '''What is in the member's diary.'''
    return {{'lines': ['Dear diary']}}


service = serve({SECOND!r}, *example.connectors, diary, kit=1)
uvicorn.run(service.app(), fd=int(__import__('sys').argv[1]), log_level='warning')
"""
"""The second service: the example, renamed, with a diary. Run inside the kit's own project."""


def _second(fd: int) -> list[str]:
    return ['python', '-c', SECOND_SERVICE, str(fd)]


@pytest.fixture(scope='module')
def first(marcels_key: Path) -> Generator[Running]:
    running = Running(marcels_key)
    try:
        yield running
    finally:
        running.stop()


@pytest.fixture
def second(marcels_key: Path) -> Generator[Running]:
    """Started for each test, as a test may stop it."""
    running = Running(marcels_key, program=_second)
    try:
        yield running
    finally:
        running.stop()


CALLED: list[tuple[int, str, str, str]] = []
"""Every request marcel-agent sent a kit service: its port, its path, and who the note named and for which service."""


@pytest.fixture(autouse=True)
def requests_are_noted(monkeypatch: pytest.MonkeyPatch) -> None:
    signs = SignedNote.auth_flow

    def noting(self: SignedNote, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        signed = next(signs(self, request))
        token = signed.headers['Authorization'].removeprefix('Bearer ')
        claims = jwt.decode(token, options={'verify_signature': False})
        CALLED.append((signed.url.port or 0, signed.url.path, claims['sub'], claims['aud']))
        yield signed

    CALLED.clear()
    monkeypatch.setattr(SignedNote, 'auth_flow', noting)


@dataclass(frozen=True)
class Shown:
    instructions: str
    tools: frozenset[str]

    @property
    def groups(self) -> list[str]:
        """The lines of the list of groups, as the model library wrote it."""
        _, _, after = self.instructions.partition(CATALOGUE)
        return [line for line in after.splitlines() if line.startswith('- ')]


SHOWN: list[Shown] = []

# What the stand-in model does for each message: the groups it loads, one at a time, until the tool
# is offered, and the call it then makes.
CALLS: dict[str, tuple[tuple[str, ...], str, dict[str, Any]]] = {
    'Is Up here?': ((), 'media_search', {'title': 'up'}),
    'Read my diary': ((f'{SECOND}/diary',), 'diary_read', {}),
    'What do the notes say?': ((f'{SECOND}/notes', f'{FIRST}/notes'), 'notes_list', {}),
}


async def _answers(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
    SHOWN.append(Shown(info.instructions or '', frozenset(tool.name for tool in info.function_tools)))
    turn = messages[_last_typed(messages) :]
    [asked] = [part.content for part in _parts(turn[:1]) if _typed(part)]
    groups, tool, arguments = CALLS[str(asked)]
    answered = {part.tool_name: part.content for part in _parts(turn) if isinstance(part, ToolReturnPart)}
    loads = [part.content['message'] for part in _parts(turn) if _a_load(part)]
    if tool in answered:
        yield f'Said: {json.dumps(answered[tool])}'
    elif loads and not loads[-1].startswith("Capability '"):
        yield f'Loading said: {loads[-1]}'
    elif tool in SHOWN[-1].tools:
        yield {0: DeltaToolCall(name=tool, json_args=json.dumps(arguments))}
    elif len(loads) < len(groups):
        yield {0: DeltaToolCall(name='load_capability', json_args=json.dumps({'id': groups[len(loads)]}))}
    else:
        yield f'No {tool} after loading.'


def _parts(messages: list[ModelMessage]) -> list[Any]:
    return [part for message in messages if isinstance(message, ModelRequest) for part in message.parts]


def _a_load(part: object) -> bool:
    return isinstance(part, ToolReturnPart) and part.tool_name == 'load_capability'


def _last_typed(messages: list[ModelMessage]) -> int:
    return max(index for index, message in enumerate(messages) if any(_typed(part) for part in _parts([message])))


def _typed(part: object) -> bool:
    """What the member typed, not a line the model library adds in their place, marked <system>."""
    return type(part) is UserPromptPart and not str(part.content).startswith('<system>')


@dataclass
class Marcel:
    client: TestClient
    services: tuple[KitService, ...]


def _marcel(
    first: Running, second: Running, key: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Marcel]:
    family = [
        {
            'id': member,
            'name': member.title(),
            'role': role,
            'token_sha256': hash_token(f'{member}-app'),
            'connections_token': f'{member}-connections',
        }
        for member, role in (('ann', 'owner'), ('ben', 'member'))
    ]
    (data / 'family.json').write_text(json.dumps(family))
    shutil.copy2(key, data / KEY_FILE)
    monkeypatch.setenv('MARCEL_DATA_DIR', str(data))
    monkeypatch.setenv('MARCEL_CONNECTIONS_URL', first.address)
    monkeypatch.setenv('MARCEL_CONNECTIONS_SERVICE', FIRST)
    monkeypatch.setenv('MARCEL_CONNECTIONS', json.dumps([{'url': second.address, 'service': SECOND}]))
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    SHOWN.clear()
    backend = build_backend()
    stand_in = FunctionModel(stream_function=_answers, profile=ModelProfile(supported_native_tools=frozenset()))
    with backend.agent.override(model=stand_in), TestClient(backend.app) as client:
        yield Marcel(client, backend.services)


@pytest.fixture
def marcel(
    first: Running, second: Running, marcels_key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Marcel]:
    yield from _marcel(first, second, marcels_key, tmp_path, monkeypatch)


def _ask(marcel: Marcel, member: str, text: str) -> str:
    reply = marcel.client.post('/agent', json=turn_body(text), headers={'Authorization': f'Bearer {member}-app'})
    assert reply.status_code == 200, reply.text
    assert events_in(reply.text)[-1]['outcome'] == {'type': 'success'}
    return reply_text(reply.text)


def _screen(marcel: Marcel, member: str, path: str, body: dict[str, Any] | None = None) -> httpx2.Response:
    headers = {'Authorization': f'Bearer {member}-app'}
    if body is None:
        return marcel.client.get(path, headers=headers)
    return marcel.client.post(path, json=body, headers=headers)


FIRST_GROUPS = [
    f'- {FIRST}/media: Films and series: look one up, ask for one',
    f'- {FIRST}/notes: The family notes: read them, add a line',
    f'- {FIRST}/vault: A pretend outside vault, for trying sign-ins: one test password opens it',
]
SECOND_GROUPS = [line.replace(FIRST, SECOND) for line in FIRST_GROUPS]
DIARY = f'- {SECOND}/diary: A pretend diary, for trying a second service: one test password opens it'


# What the model is offered.


def test_both_services_are_read_at_the_start_and_the_model_sees_the_groups_of_both_in_their_order(
    marcel: Marcel,
) -> None:
    _ask(marcel, 'ben', 'Is Up here?')

    assert [service.service for service in marcel.services] == [FIRST, SECOND]
    assert all(service.copy is not None for service in marcel.services)
    assert SHOWN[0].groups == [*FIRST_GROUPS, *SECOND_GROUPS, DIARY]
    assert 'media_search' in SHOWN[0].tools


def test_what_the_model_is_sent_first_is_the_same_from_one_turn_to_the_next(marcel: Marcel) -> None:
    _ask(marcel, 'ben', 'Is Up here?')
    first_turn = SHOWN[0]
    SHOWN.clear()

    _ask(marcel, 'ben', 'Is Up here?')

    assert SHOWN[0] == first_turn


def test_a_tool_only_the_second_service_has_is_called_there_with_a_note_for_that_service(
    marcel: Marcel, second: Running
) -> None:
    CALLED.clear()

    said = _ask(marcel, 'ben', 'Read my diary')

    not_connected = 'ben has not connected Diary yet. They can switch it on in the Marcel app. Nothing was done.'
    assert said == f'Said: {json.dumps(not_connected)}'
    assert set(CALLED) == {(second.port, '/mcp/diary', 'ben', SECOND)}


def test_a_tool_both_services_have_is_taken_from_the_one_listed_first(
    marcel: Marcel, first: Running, second: Running
) -> None:
    CALLED.clear()

    said = _ask(marcel, 'ben', 'What do the notes say?')

    assert said == 'Said: {"lines": []}'
    # Loading the second's notes group did not offer notes_list; loading the first's did.
    both = {'notes_list', 'notes_add'}
    assert [both & shown.tools for shown in SHOWN] == [set(), set(), both, both]
    # Loading checked each group's tools at its own address, the second's first; the call went to the first.
    assert list(dict.fromkeys((port, path, aud) for port, path, _, aud in CALLED)) == [
        (second.port, '/mcp/notes', SECOND),
        (first.port, '/mcp/notes', FIRST),
    ]
    assert CALLED[-1][::3] == (first.port, FIRST)


def test_a_service_that_stopped_leaves_the_other_answering_and_says_which_one_is_not(
    marcel: Marcel, second: Running
) -> None:
    second.stop()

    assert _ask(marcel, 'ben', 'Is Up here?').startswith('Said: {"films": [{"title": "Up"')
    assert _ask(marcel, 'ben', 'Read my diary') == (
        f'Loading said: The {SECOND} service is not answering, so its tools cannot be used right now. '
        'Nothing was done. Tell the person, and try again later.'
    )


# The app's connection screens over both.


def _listed(answer: httpx2.Response) -> list[tuple[str, str, str]]:
    assert answer.status_code == 200, answer.text
    return [(entry['service'], entry['id'], entry['state']) for entry in answer.json()['connections']]


def test_the_app_gets_one_list_of_both_services_connections(marcel: Marcel) -> None:
    listed = _listed(_screen(marcel, 'ben', '/connections'))

    assert listed == [
        (FIRST, 'media', 'on'),
        (FIRST, 'notes', 'on'),
        (FIRST, 'admin', 'owner-only'),
        (FIRST, 'vault', 'off'),
        (SECOND, 'diary', 'off'),
    ]


def test_signing_in_and_switching_off_reach_the_service_the_connection_belongs_to(
    marcel: Marcel, second: Running
) -> None:
    signed_in = _screen(marcel, 'ben', '/connections/diary/sign-in', {'values': {'password': 'open-diary'}})
    read = _ask(marcel, 'ben', 'Read my diary')
    switched_off = _screen(marcel, 'ben', '/connections/diary/switch-off', {'forget': True})

    assert (signed_in.status_code, signed_in.json()['connection']['state']) == (200, 'on')
    assert read == 'Said: {"lines": ["Dear diary"]}'
    assert (switched_off.status_code, switched_off.json()['connection']['state']) == (200, 'off')
    changes = [(port, path) for port, path, _, _ in CALLED if path.endswith(('/sign-in', '/switch-off'))]
    assert changes == [(second.port, '/connections/diary/sign-in'), (second.port, '/connections/diary/switch-off')]
    assert 'open-diary' not in signed_in.text


def test_when_one_service_does_not_answer_the_app_still_gets_the_others_connections(
    marcel: Marcel, second: Running
) -> None:
    second.stop()

    answer = _screen(marcel, 'ben', '/connections')

    assert [entry['id'] for entry in answer.json()['connections']] == ['media', 'notes', 'admin', 'vault']
    assert answer.json()['notAnswering'] == [SECOND]
