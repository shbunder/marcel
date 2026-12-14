"""Who is calling: nothing reaches a tool without a signed note from marcel-agent or a personal token.

The notes here are signed the way marcel-agent signs them (a JWT, EdDSA with an Ed25519 key, its
public key given to the service as a key set), but by the test, so the kit is checked on its own.
"""

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastmcp import Client
from jwt.algorithms import OKPAlgorithm
from starlette.applications import Starlette

from example.service import NOTES, service
from marcel_kit import Caller, Door
from marcel_kit.caller import door
from marcel_kit.testing import client_on, connect

pytestmark = pytest.mark.anyio

MARCEL = Ed25519PrivateKey.generate()
SOMEONE_ELSE = Ed25519PrivateKey.generate()


def key_set(key: Ed25519PrivateKey, kid: str = 'marcels-key') -> dict[str, Any]:
    jwk = OKPAlgorithm.to_jwk(key.public_key(), as_dict=True)
    return {'keys': [{**jwk, 'kid': kid, 'alg': 'EdDSA', 'use': 'sig'}]}


def note(*, key: Ed25519PrivateKey = MARCEL, kid: str = 'marcels-key', **changed: Any) -> str:
    """A note as marcel-agent writes it, for Ann the owner, with any claim changed or (as None) left out."""
    now = datetime.now(UTC)
    claims = {
        'iss': 'marcel-agent',
        'sub': 'ann',
        'role': 'owner',
        'aud': 'example-family',
        'iat': now,
        'exp': now + timedelta(minutes=1),
    } | changed
    return jwt.encode(
        {name: value for name, value in claims.items() if value is not None},
        key,
        algorithm='EdDSA',
        headers={'kid': kid},
    )


def the_door(**personal: Caller) -> Door:
    return Door('example-family', agent_keys=key_set(MARCEL), personal_tokens=personal)


def app(guard: Door | None = None) -> Starlette:
    return service.app(door=guard or the_door())


@asynccontextmanager
async def calling(token: str | None, guard: Door | None = None) -> AsyncGenerator[Client]:
    served = app(guard)
    async with served.router.lifespan_context(served), client_on(served, '/mcp', token=token) as client:
        yield client


async def status_as(token: str | None, guard: Door | None = None) -> dict[str, Any] | None:
    async with calling(token, guard) as client:
        return (await client.call_tool('admin_status', {})).structured_content


async def raw(token: str | None, method: str, params: dict[str, Any], guard: Door | None = None) -> httpx2.Response:
    """One MCP request sent straight over HTTP, so the status of the answer can be seen."""
    served = app(guard)
    headers = {'Accept': 'application/json, text/event-stream', 'Content-Type': 'application/json'}
    if token is not None:
        headers['Authorization'] = f'Bearer {token}'
    body = {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}
    transport = httpx2.ASGITransport(app=served)
    async with (
        served.router.lifespan_context(served),
        httpx2.AsyncClient(transport=transport, base_url='http://service.test') as web,
    ):
        return await web.post('/mcp', json=body, headers=headers)


HELLO = {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '1'}}


async def refused(token: str | None, guard: Door | None = None) -> int:
    """Try a real MCP client with this token, which must get nowhere, and give the status it was answered with."""
    # The client wraps the refusal in its own errors, which differ by handshake; the status says what happened.
    with pytest.raises(Exception):  # noqa: B017
        await status_as(token, guard)
    return (await raw(token, 'initialize', HELLO, guard)).status_code


async def test_a_call_with_a_valid_note_reaches_the_tool_and_the_tool_sees_who_is_calling() -> None:
    assert await status_as(note()) == {'films': 3, 'notes': len(NOTES), 'asked_by': 'ann'}


async def test_the_tool_sees_the_member_and_role_the_note_names() -> None:
    async with calling(note(sub='ben', role='member')) as client:
        result = await client.call_tool('admin_status', {})

    assert result.structured_content is not None
    assert result.structured_content['asked_by'] == 'ben'


@pytest.mark.parametrize(
    'token',
    [
        pytest.param(note(exp=datetime.now(UTC) - timedelta(seconds=1)), id='expired'),
        pytest.param(note(aud='another-family'), id='for another service'),
        pytest.param(note(aud=None), id='for no service'),
        pytest.param(note(key=SOMEONE_ELSE), id='signed with another key'),
        pytest.param(note(key=SOMEONE_ELSE, kid='someone-elses-key'), id='signed with a key the service does not know'),
        pytest.param(note(iss='someone-else'), id='from someone else'),
        pytest.param(note(iss=None), id='from nobody'),
        pytest.param(note(exp=None), id='without an expiry'),
        pytest.param(note(sub=None), id='naming no member'),
        pytest.param(note(role=None), id='naming no role'),
        pytest.param(note(role=['owner']), id='a role that is not text'),
        pytest.param(note(sub=7), id='a member that is not text'),
        pytest.param(note()[:-4] + 'AAAA', id='changed after signing'),
        pytest.param(
            jwt.encode({'iss': 'marcel-agent', 'sub': 'ann', 'role': 'owner', 'aud': 'example-family'}, '', 'none'),
            id='not signed at all',
        ),
        pytest.param('not-a-note', id='nonsense'),
        pytest.param('', id='empty'),
    ],
)
async def test_a_wrong_note_is_refused_through_a_real_mcp_client(token: str) -> None:
    assert await refused(token) == 401


async def test_a_call_without_a_note_is_refused() -> None:
    assert await refused(None) == 401


async def test_a_valid_note_is_answered_where_a_wrong_one_is_refused() -> None:
    assert (await raw(note(), 'initialize', HELLO)).status_code == 200


async def test_a_refused_call_is_answered_401_before_any_tool_runs() -> None:
    before = list(NOTES)

    answer = await raw(note(aud='another-family'), 'tools/call', {'name': 'notes_add', 'arguments': {'line': 'x'}})

    assert answer.status_code == 401
    assert before == NOTES


async def test_a_personal_token_lets_its_member_in_as_who_it_names() -> None:
    guard = the_door(**{'bens-claude-token': Caller('ben', 'member')})

    assert (await status_as('bens-claude-token', guard) or {})['asked_by'] == 'ben'


async def test_a_token_that_is_not_one_of_the_personal_tokens_is_refused() -> None:
    guard = the_door(**{'bens-claude-token': Caller('ben', 'member')})

    assert await refused('bens-claude-token-but-longer', guard) == 401


async def test_a_service_given_no_key_and_no_tokens_lets_no_one_in() -> None:
    assert await refused(note(), Door('example-family')) == 401


async def test_the_test_helper_calls_as_the_owner_unless_told_otherwise() -> None:
    async with connect(service) as client:
        owner = (await client.call_tool('admin_status', {})).structured_content
    async with connect(service, caller=Caller('cas', 'member')) as client:
        member = (await client.call_tool('admin_status', {})).structured_content

    assert (owner or {})['asked_by'] == 'owner'
    assert (member or {})['asked_by'] == 'cas'


async def test_the_caller_is_handed_to_the_tool_and_is_not_an_argument_the_ai_sees() -> None:
    async with connect(service) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

    assert tools['admin_status'].input_schema['properties'] == {}


def test_a_tool_called_directly_is_handed_its_caller_like_any_argument() -> None:
    from example.service import admin_status

    assert admin_status(Caller('ann', 'owner'))['asked_by'] == 'ann'


# The service's settings, as the family sets them for its container.


def test_the_door_is_set_from_the_services_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_KIT_AGENT_KEYS', json.dumps(key_set(MARCEL)))
    monkeypatch.setenv('MARCEL_KIT_PERSONAL_TOKENS', json.dumps({'anns-claude': {'member': 'ann', 'role': 'owner'}}))

    guard = door('example-family')

    assert guard.audience == 'example-family'
    assert guard.personal_tokens == {'anns-claude': Caller('ann', 'owner')}
    assert guard.agent_keys == key_set(MARCEL)


async def test_a_service_started_from_its_environment_checks_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_KIT_AGENT_KEYS', json.dumps(key_set(MARCEL)))
    served = service.app()

    async with served.router.lifespan_context(served), client_on(served, '/mcp', token=note()) as client:
        result = await client.call_tool('admin_status', {})

    assert result.structured_content is not None
    assert result.structured_content['asked_by'] == 'ann'


def test_without_settings_the_door_lets_no_one_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('MARCEL_KIT_AGENT_KEYS', raising=False)
    monkeypatch.delenv('MARCEL_KIT_PERSONAL_TOKENS', raising=False)

    guard = door('example-family')

    assert (guard.agent_keys, guard.personal_tokens) == (None, {})


@pytest.mark.parametrize(
    ('name', 'value', 'message'),
    [
        ('MARCEL_KIT_AGENT_KEYS', 'not json', 'MARCEL_KIT_AGENT_KEYS must be the key set marcel-agent publishes'),
        ('MARCEL_KIT_AGENT_KEYS', '{"keys": []}', 'MARCEL_KIT_AGENT_KEYS must be the key set marcel-agent publishes'),
        (
            'MARCEL_KIT_PERSONAL_TOKENS',
            '{"t": {"member": "ann"}}',
            'MARCEL_KIT_PERSONAL_TOKENS must map each token to {"member": ..., "role": ...}',
        ),
        (
            'MARCEL_KIT_PERSONAL_TOKENS',
            '["t"]',
            'MARCEL_KIT_PERSONAL_TOKENS must map each token to {"member": ..., "role": ...}',
        ),
    ],
)
def test_a_setting_that_cannot_be_read_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str, message: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError) as stopped:
        door('example-family')

    assert str(stopped.value) == message


def test_asking_who_is_calling_outside_a_call_says_so() -> None:
    from marcel_kit.caller import calling

    with pytest.raises(LookupError) as outside:
        calling()

    assert str(outside.value) == 'no caller: this runs outside a call to the service'


def test_a_question_cannot_name_the_caller_as_a_blank() -> None:
    from typing import TypedDict

    from marcel_kit import DeclarationError, Service

    class Added(TypedDict):
        line: str

    family = Service('test-family', kit=1)
    notes = family.group('notes', 'Notes', for_='adults')

    with pytest.raises(DeclarationError) as refused:

        @notes.writes(summary='I add a line', asks='Add {line} for {caller}?', button='Add')
        def notes_add(line: str, caller: Caller) -> Added:
            """Add a line."""
            return {'line': line}

    assert "{caller} is not one of this tool's arguments (line)" in str(refused.value)
