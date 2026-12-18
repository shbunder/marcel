"""Who is calling: nothing reaches a tool without a signed note from marcel-agent or a personal token.

The notes here are signed the way marcel-agent signs them (a JWT, EdDSA with an Ed25519 key, its
public key given to the service as a key set), but by the test, so the kit is checked on its own.
"""

import hashlib
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any, TypedDict

import httpx2
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastmcp import Client
from jwt.algorithms import OKPAlgorithm, RSAAlgorithm
from starlette.applications import Starlette

from marcel_kit import Caller, Connector, Door, Service, serve
from marcel_kit.caller import door
from marcel_kit.testing import client_on, connect

PNG = Path(__file__).with_name('icon.png')

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def sign_ins_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The example service keeps sign-ins, so it needs their key and data folder to start."""
    monkeypatch.setenv('MARCEL_KIT_SECRET_KEY', Fernet.generate_key().decode())
    monkeypatch.setenv('MARCEL_KIT_DATA', str(tmp_path))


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


def app(service: Service, guard: Door | None = None) -> Starlette:
    return service.app(door=guard or the_door())


@asynccontextmanager
async def calling(service: Service, token: str | None, guard: Door | None = None) -> AsyncGenerator[Client]:
    served = app(service, guard)
    async with served.router.lifespan_context(served), client_on(served, '/mcp', token=token) as client:
        yield client


async def status_as(service: Service, token: str | None, guard: Door | None = None) -> dict[str, Any] | None:
    async with calling(service, token, guard) as client:
        return (await client.call_tool('admin_status', {})).structured_content


async def raw(
    service: Service, token: str | None, method: str, params: dict[str, Any], guard: Door | None = None
) -> httpx2.Response:
    """One MCP request sent straight over HTTP, so the status of the answer can be seen."""
    served = app(service, guard)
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


async def refused(service: Service, token: str | None, guard: Door | None = None) -> int:
    """Try a real MCP client with this token, which must get nowhere, and give the status it was answered with."""
    # The client wraps the refusal in its own errors, which differ by handshake; the status says what happened.
    with pytest.raises(Exception):  # noqa: B017
        await status_as(service, token, guard)
    return (await raw(service, token, 'initialize', HELLO, guard)).status_code


async def test_a_call_with_a_valid_note_reaches_the_tool_and_the_tool_sees_who_is_calling(service: Service) -> None:
    assert await status_as(service, note()) == {'films': 3, 'notes': 0, 'asked_by': 'ann'}


class Asker(TypedDict):
    member: str
    role: str


def who_asks() -> Service:
    """A service with one tool for everyone that says who asks: the example's admin_status is the owner's alone."""
    admin = Connector('admin', 'Who asks', for_='everyone', png=PNG)

    @admin.tool(read_only=True, summary='I say who asks')
    def admin_asker(asker: Caller) -> Asker:
        """Who asks."""
        return {'member': asker.member, 'role': asker.role}

    return serve('example-family', admin, kit=1)


async def asker_as(family: Service, token: str, guard: Door | None = None) -> dict[str, Any] | None:
    async with calling(family, token, guard) as client:
        return (await client.call_tool('admin_asker', {})).structured_content


async def test_the_tool_sees_the_member_and_role_the_note_names() -> None:
    assert await asker_as(who_asks(), note(sub='ben', role='member')) == {'member': 'ben', 'role': 'member'}


@pytest.mark.parametrize(
    'make',
    [
        pytest.param(lambda: note(exp=datetime.now(UTC) - timedelta(seconds=1)), id='expired'),
        pytest.param(lambda: note(aud='another-family'), id='for another service'),
        pytest.param(lambda: note(aud=None), id='for no service'),
        pytest.param(lambda: note(key=SOMEONE_ELSE), id='signed with another key'),
        pytest.param(
            lambda: note(key=SOMEONE_ELSE, kid='someone-elses-key'), id='signed with a key the service does not know'
        ),
        pytest.param(lambda: note(iss='someone-else'), id='from someone else'),
        pytest.param(lambda: note(iss=None), id='from nobody'),
        pytest.param(lambda: note(exp=None), id='without an expiry'),
        pytest.param(lambda: note(sub=None), id='naming no member'),
        pytest.param(lambda: note(role=None), id='naming no role'),
        pytest.param(lambda: note(role=['owner']), id='a role that is not text'),
        pytest.param(lambda: note(sub=7), id='a member that is not text'),
        pytest.param(lambda: note()[:-4] + 'AAAA', id='changed after signing'),
        pytest.param(
            lambda: jwt.encode(
                {'iss': 'marcel-agent', 'sub': 'ann', 'role': 'owner', 'aud': 'example-family'}, '', 'none'
            ),
            id='not signed at all',
        ),
        pytest.param(lambda: 'not-a-note', id='nonsense'),
        pytest.param(lambda: '', id='empty'),
    ],
)
async def test_a_wrong_note_is_refused_through_a_real_mcp_client(service: Service, make: Callable[[], str]) -> None:
    # Each note is made as its test runs: one made when the file loads expires during a long run
    # (mutation testing), and would then be refused for its age rather than for what is wrong with it.
    assert await refused(service, make()) == 401


async def test_only_ed25519_notes_get_in_even_when_the_key_set_holds_another_kind_of_key(service: Service) -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rsa_key = {**RSAAlgorithm.to_jwk(other.public_key(), as_dict=True), 'kid': 'rsa-key', 'alg': 'RS256', 'use': 'sig'}
    keys = {'keys': [*key_set(MARCEL)['keys'], rsa_key]}
    claims = {'iss': 'marcel-agent', 'sub': 'ann', 'role': 'owner', 'aud': 'example-family'}
    now = datetime.now(UTC)
    signed_with_rsa = jwt.encode(
        {**claims, 'iat': now, 'exp': now + timedelta(minutes=1)}, other, algorithm='RS256', headers={'kid': 'rsa-key'}
    )
    guard = Door('example-family', agent_keys=keys)

    assert await refused(service, signed_with_rsa, guard) == 401
    assert await status_as(service, note(), guard) == {'films': 3, 'notes': 0, 'asked_by': 'ann'}


@pytest.mark.parametrize('path', ['/mcp/media', '/mcp/notes', '/mcp/admin'])
async def test_every_connector_address_refuses_a_call_without_a_note(service: Service, path: str) -> None:
    served = app(service)
    transport = httpx2.ASGITransport(app=served)
    body = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': HELLO}
    headers = {'Accept': 'application/json, text/event-stream', 'Content-Type': 'application/json'}
    async with (
        served.router.lifespan_context(served),
        httpx2.AsyncClient(transport=transport, base_url='http://service.test') as web,
    ):
        answer = await web.post(path, json=body, headers=headers)

    assert answer.status_code == 401


async def test_the_tool_is_handed_the_member_and_the_role_the_note_names() -> None:
    assert await asker_as(who_asks(), note(sub='ben', role='parent')) == {'member': 'ben', 'role': 'parent'}


async def test_a_call_without_a_note_is_refused(service: Service) -> None:
    assert await refused(service, None) == 401


async def test_a_valid_note_is_answered_where_a_wrong_one_is_refused(service: Service) -> None:
    assert (await raw(service, note(), 'initialize', HELLO)).status_code == 200


async def test_a_refused_call_is_answered_401_before_any_tool_runs(example: ModuleType) -> None:
    call = {'name': 'notes_add', 'arguments': {'line': 'x'}}

    answer = await raw(example.service, note(aud='another-family'), 'tools/call', call)

    assert answer.status_code == 401
    assert example.NOTES == []


async def test_a_personal_token_lets_its_member_in_as_who_it_names() -> None:
    guard = the_door(**{'bens-claude-token': Caller('ben', 'member')})

    assert await asker_as(who_asks(), 'bens-claude-token', guard) == {'member': 'ben', 'role': 'member'}


async def test_a_token_that_is_not_one_of_the_personal_tokens_is_refused(service: Service) -> None:
    guard = the_door(**{'bens-claude-token': Caller('ben', 'member')})

    assert await refused(service, 'bens-claude-token-but-longer', guard) == 401


def hashed(token: str) -> str:
    return 'sha256:' + hashlib.sha256(token.encode()).hexdigest()


async def test_a_personal_token_kept_only_as_its_hash_lets_its_member_in() -> None:
    # KIT-5b: the service's settings then hold nothing a caller could send.
    guard = the_door(**{hashed('bens-claude-token'): Caller('ben', 'member')})

    assert await asker_as(who_asks(), 'bens-claude-token', guard) == {'member': 'ben', 'role': 'member'}


async def test_the_hash_itself_does_not_open_the_door(service: Service) -> None:
    guard = the_door(**{hashed('bens-claude-token'): Caller('ben', 'member')})

    assert await refused(service, hashed('bens-claude-token'), guard) == 401


async def test_a_token_that_is_not_plain_ascii_is_refused_not_a_crash() -> None:
    # A server hands the door the header as text, any letter included; the test client cannot send one.
    guard = the_door(**{'bens-claude-token': Caller('ben', 'member'), hashed('x'): Caller('cas', 'member')})

    assert await guard.verify_token('bens-claude-tokén') is None


async def test_a_service_given_no_key_and_no_tokens_lets_no_one_in(service: Service) -> None:
    assert await refused(service, note(), Door('example-family')) == 401


async def test_the_test_helper_calls_as_the_owner_unless_told_otherwise() -> None:
    family = who_asks()
    async with connect(family) as client:
        owner = (await client.call_tool('admin_asker', {})).structured_content
    async with connect(family, caller=Caller('cas', 'member')) as client:
        member = (await client.call_tool('admin_asker', {})).structured_content

    assert (owner, member) == ({'member': 'owner', 'role': 'owner'}, {'member': 'cas', 'role': 'member'})


async def test_the_caller_is_handed_to_the_tool_and_is_not_an_argument_the_ai_sees(service: Service) -> None:
    async with connect(service) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

    assert tools['admin_status'].input_schema['properties'] == {}


def test_a_tool_called_directly_is_handed_its_caller_like_any_argument(example: ModuleType) -> None:
    assert example.admin_status(Caller('ann', 'owner'))['asked_by'] == 'ann'


# The service's settings, as the family sets them for its container.


def test_the_door_is_set_from_the_services_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('MARCEL_KIT_AGENT_KEYS', json.dumps(key_set(MARCEL)))
    monkeypatch.setenv('MARCEL_KIT_PERSONAL_TOKENS', json.dumps({'anns-claude': {'member': 'ann', 'role': 'owner'}}))

    guard = door('example-family')

    assert guard.audience == 'example-family'
    assert guard.personal_tokens == {'anns-claude': Caller('ann', 'owner')}
    assert guard.agent_keys == key_set(MARCEL)


async def test_a_service_started_from_its_environment_checks_notes(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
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
            '{"sha256:abc": {"member": "ann", "role": "owner"}}',
            "MARCEL_KIT_PERSONAL_TOKENS: 'sha256:abc' is not a token's hash, which is sha256: and 64 of 0-9 and a-f",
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

    from marcel_kit import DeclarationError

    class Added(TypedDict):
        line: str

    notes = Connector('notes', 'Notes', for_='adults', png=PNG)

    with pytest.raises(DeclarationError) as refused:

        @notes.tool(read_only=False, summary='I add a line', ask='Add {line} for {caller}?', button='Add')
        def notes_add(line: str, caller: Caller) -> Added:
            """Add a line."""
            return {'line': line}

    assert "{caller} is not one of this tool's arguments (line)" in str(refused.value)
