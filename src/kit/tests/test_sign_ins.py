"""Each member's sign-ins: kept encrypted by the service, handed only to that member's calls, and
managed by the app over a small web interface outside MCP.

The example service's vault is a pretend outside service that accepts one test password. Every
call to it is written down in `OUTSIDE`, so a test can see that nothing outside was called.
"""

import dataclasses
import functools
import hashlib
import json
import logging
import os
import re
import stat
import threading
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any, TypedDict

import anyio
import anyio.to_thread
import httpx2
import jwt
import mcp.types as mt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastmcp.client.client import CallToolResult
from jwt.algorithms import OKPAlgorithm

from marcel_kit import Caller, Connector, Door, Field, Form, Keep, OAuth, Service, SignIn, SignInRefused, serve
from marcel_kit.testing import connect

PNG = Path(__file__).with_name('icon.png')

pytestmark = pytest.mark.anyio

KEY = Fernet.generate_key()
MARCEL = Ed25519PrivateKey.generate()
ANN, BEN, CAS = Caller('ann', 'owner'), Caller('ben', 'member'), Caller('cas', 'child')
TOKENS = {'ann-token': ANN, 'ben-token': BEN, 'cas-token': CAS}
ANNS = {'username': 'ann', 'password': 'open-sesame'}
BENS = {'username': 'ben', 'password': 'open-sesame'}
STAMP = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00')


@pytest.fixture
def keep(tmp_path: Path) -> Keep:
    return Keep(tmp_path / 'data', KEY)


def note(member: str, role: str) -> str:
    """A note as marcel-agent writes it, signed by the test."""
    now = datetime.now(UTC)
    claims = {'iss': 'marcel-agent', 'sub': member, 'role': role, 'aud': 'example-family'}
    return jwt.encode(
        {**claims, 'iat': now, 'exp': now + timedelta(minutes=1)}, MARCEL, algorithm='EdDSA', headers={'kid': 'k'}
    )


def door() -> Door:
    jwk = OKPAlgorithm.to_jwk(MARCEL.public_key(), as_dict=True)
    keys = {'keys': [{**jwk, 'kid': 'k', 'alg': 'EdDSA', 'use': 'sig'}]}
    return Door('example-family', agent_keys=keys, personal_tokens=TOKENS)


@asynccontextmanager
async def web(service: Service, keep: Keep) -> AsyncGenerator[httpx2.AsyncClient]:
    """A plain web client on the service, as marcel-agent relays the app's screens to it."""
    served = service.app(door=door(), keep=keep)
    transport = httpx2.ASGITransport(app=served)
    async with (
        served.router.lifespan_context(served),
        httpx2.AsyncClient(transport=transport, base_url='http://service.test') as client,
    ):
        yield client


def bearer(token: str) -> dict[str, str]:
    return {'Authorization': f'Bearer {token}'}


async def listing(service: Service, keep: Keep, token: str) -> dict[str, dict[str, Any]]:
    async with web(service, keep) as client:
        answer = await client.get('/connections', headers=bearer(token))
    assert answer.status_code == 200
    return {connection['id']: connection for connection in answer.json()['connections']}


async def post(service: Service, keep: Keep, token: str, path: str, body: Any) -> httpx2.Response:
    async with web(service, keep) as client:
        return await client.post(path, json=body, headers=bearer(token))


async def sign_in(service: Service, keep: Keep, token: str, values: Any, connection: str = 'vault') -> httpx2.Response:
    return await post(service, keep, token, f'/connections/{connection}/sign-in', {'values': values})


async def call(
    service: Service, keep: Keep, caller: Caller, tool: str, arguments: dict[str, Any] | None = None
) -> CallToolResult:
    async with connect(service, caller=caller, keep=keep) as client:
        return await client.call_tool(tool, arguments or {}, raise_on_error=False)


def text(result: CallToolResult) -> str:
    [content] = result.content
    assert isinstance(content, mt.TextContent)
    return content.text


def kept_file(keep_folder: Path, member: str) -> Path:
    return keep_folder / 'sign-ins' / hashlib.sha256(member.encode()).hexdigest()


BEN_MET = {'marcel/caller': {'member': 'ben', 'role': 'member'}}
"""Who the member is, as the service last met them: kept beside their sign-ins, for the connectors' tasks (KIT-13)."""

VAULT_OFF = {
    'id': 'vault',
    'name': 'Vault',
    'description': 'A pretend outside vault, for trying sign-ins: one test password opens it',
    'for': 'adults',
    'icon': 'lock',
    'state': 'off',
    'stopped': None,
    'reads': [{'tool': 'vault_list', 'summary': 'I look at what is in your vault'}],
    'writes': [{'tool': 'vault_add', 'summary': 'I put an item in your vault'}],
    'signIn': {
        'kind': 'form',
        'fields': [
            {
                'name': 'username',
                'label': 'Username',
                'help': 'The name you use at the vault',
                'example': 'name@vault.example',
                'link': None,
                'secret': False,
                'per': 'member',
            },
            {
                'name': 'password',
                'label': 'App password',
                'help': 'Not your own password: an app password made for Marcel',
                'example': None,
                'link': 'https://vault.example/app-passwords',
                'secret': True,
                'per': 'member',
            },
        ],
    },
    'lists': [
        {
            'id': 'keys',
            'label': 'Spare keys',
            'help': 'Keys to other vaults you can open',
            'value': {
                'label': 'Key',
                'help': 'The key the other vault gave you',
                'example': None,
                'link': None,
                'secret': True,
            },
            'entries': [],
        }
    ],
}


# What the app's screens are shown.


async def test_the_app_lists_every_connection_with_its_state_what_it_reads_and_writes_and_its_sign_in(
    service: Service, keep: Keep
) -> None:
    connections = await listing(service, keep, 'ann-token')

    assert list(connections) == ['media', 'notes', 'admin', 'vault']
    assert connections['vault'] == VAULT_OFF
    assert connections['media'] == {
        'id': 'media',
        'name': 'Media',
        'description': 'Films and series: look one up, ask for one',
        'for': 'everyone',
        'icon': 'film',
        'state': 'on',
        'stopped': None,
        'reads': [{'tool': 'media_search', 'summary': 'I look up which films and series are here or on their way'}],
        'writes': [{'tool': 'media_request', 'summary': 'I ask for a film or series to be added for the family'}],
        'signIn': {'kind': 'none'},
        'lists': [],
    }
    assert connections['admin']['state'] == 'on'
    assert {name: shown['icon'] for name, shown in connections.items()} == {
        'media': 'film',
        'notes': 'note.text',
        'admin': 'gearshape',
        'vault': 'lock',
    }


async def test_a_connection_without_an_icon_and_a_field_without_an_example_show_null_for_them(keep: Keep) -> None:
    family = serve(
        'example-family',
        Connector('mail', 'Mail', for_='everyone', png=PNG, sign_in=Form(fields=[Field('code', 'Code', 'A')])),
        kit=1,
    )

    shown = (await listing(family, keep, 'ann-token'))['mail']

    assert shown['icon'] is None
    assert shown['signIn']['fields'] == [
        {'name': 'code', 'label': 'Code', 'help': 'A', 'example': None, 'link': None, 'secret': False, 'per': 'member'}
    ]


async def test_a_connection_for_the_owner_shows_as_owner_only_to_anyone_else(service: Service, keep: Keep) -> None:
    states = {name: shown['state'] for name, shown in (await listing(service, keep, 'ben-token')).items()}

    assert states == {'media': 'on', 'notes': 'on', 'admin': 'owner-only', 'vault': 'off'}


async def test_a_connection_for_adults_shows_as_not_for_children_to_a_child(service: Service, keep: Keep) -> None:
    states = {name: shown['state'] for name, shown in (await listing(service, keep, 'cas-token')).items()}

    assert states == {'media': 'on', 'notes': 'not-for-children', 'admin': 'owner-only', 'vault': 'not-for-children'}


async def test_a_connection_a_child_needs_a_parents_permission_for_shows_as_not_for_children_for_now(
    keep: Keep,
) -> None:
    family = serve('example-family', Connector('games', 'Games', for_='children-with-permission', png=PNG), kit=1)

    for_cas = await listing(family, keep, 'cas-token')
    for_ben = await listing(family, keep, 'ben-token')

    assert (for_cas['games']['state'], for_ben['games']['state']) == ('not-for-children', 'on')


# Signing in with a form.


async def test_a_member_signs_in_and_the_connection_is_on(service: Service, keep: Keep) -> None:
    answer = await sign_in(service, keep, 'ben-token', BENS)

    assert (answer.status_code, answer.json()) == (200, {'connection': {**VAULT_OFF, 'state': 'on'}})
    assert (await listing(service, keep, 'ben-token'))['vault']['state'] == 'on'


async def test_a_wrong_password_is_refused_with_its_reason_and_nothing_is_kept(
    example: ModuleType, keep: Keep, tmp_path: Path
) -> None:
    answer = await sign_in(example.service, keep, 'ben-token', {'username': 'ben', 'password': 'guess'})

    assert (answer.status_code, answer.json()) == (422, {'refused': 'the vault did not accept that password'})
    assert example.OUTSIDE == ['ben']
    assert json.loads(Fernet(KEY).decrypt(kept_file(tmp_path / 'data', 'ben').read_bytes())) == BEN_MET
    assert (await listing(example.service, keep, 'ben-token'))['vault']['state'] == 'off'


async def test_the_values_are_encrypted_on_disk_with_the_familys_key_and_only_the_service_may_read_them(
    service: Service, keep: Keep, tmp_path: Path
) -> None:
    await sign_in(service, keep, 'ben-token', {'username': 'ben-at-the-vault', 'password': 'open-sesame'})
    [kept] = (tmp_path / 'data' / 'sign-ins').iterdir()
    written = kept.read_bytes()

    assert kept == kept_file(tmp_path / 'data', 'ben')
    assert b'open-sesame' not in written
    assert b'ben-at-the-vault' not in written
    assert json.loads(Fernet(KEY).decrypt(written)) == {
        'vault': {'values': {'username': 'ben-at-the-vault', 'password': 'open-sesame'}},
        **BEN_MET,
    }
    assert stat.S_IMODE(os.stat(kept).st_mode) == 0o600


async def test_kept_sign_ins_are_still_there_when_the_service_starts_again(service: Service, tmp_path: Path) -> None:
    await sign_in(service, Keep(tmp_path / 'data', KEY), 'ben-token', BENS)

    again = Keep(tmp_path / 'data', KEY.decode())

    assert (await listing(service, again, 'ben-token'))['vault']['state'] == 'on'


async def test_kept_sign_ins_cannot_be_read_with_another_key(service: Service, tmp_path: Path) -> None:
    await sign_in(service, Keep(tmp_path / 'data', KEY), 'ben-token', BENS)
    other = Keep(tmp_path / 'data', Fernet.generate_key())

    with pytest.raises(ValueError) as unreadable:
        other.entry('ben', 'vault')

    assert str(unreadable.value) == (
        f'{kept_file(tmp_path / "data", "ben")} cannot be read with MARCEL_KIT_SECRET_KEY: was the key changed?'
    )


KEY_CHANGED = (
    "cannot read its kept sign-ins: the service's key changed. "
    'The owner needs to set it back, or everyone signs in again.'
)


def kit_log(caplog: pytest.LogCaptureFixture) -> list[tuple[str, int, str]]:
    return [record for record in caplog.record_tuples if record[0] == 'marcel_kit']


def unreadable_said(tmp_path: Path, member: str) -> list[tuple[str, int, str]]:
    """What the server's log holds when a member's kept sign-ins cannot be opened: the full path, and why."""
    said = f'{kept_file(tmp_path / "data", member)} cannot be read with MARCEL_KIT_SECRET_KEY: was the key changed?'
    return [('marcel_kit', logging.ERROR, said)]


async def test_a_tool_whose_kept_sign_ins_the_key_cannot_open_says_so_plainly_without_the_folder(
    example: ModuleType, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    await sign_in(example.service, Keep(tmp_path / 'data', KEY), 'ben-token', BENS)
    example.OUTSIDE.clear()
    other = Keep(tmp_path / 'data', Fernet.generate_key())

    result = await call(example.service, other, BEN, 'vault_list')

    assert result.is_error is True
    assert text(result) == f'Vault {KEY_CHANGED} Nothing was done.'
    assert str(tmp_path) not in repr(result)
    assert example.OUTSIDE == []
    assert kit_log(caplog) == unreadable_said(tmp_path, 'ben')


@pytest.mark.parametrize(
    ('method', 'path', 'body'),
    [
        ('GET', '/connections', None),
        ('POST', '/connections/vault/sign-in', {'values': BENS}),
        ('POST', '/connections/vault/switch-off', {}),
    ],
    ids=['listing', 'signing in', 'switching off'],
)
async def test_the_connection_screens_say_plainly_the_key_cannot_open_the_kept_sign_ins_without_the_folder(
    example: ModuleType,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    method: str,
    path: str,
    body: Any,
) -> None:
    await sign_in(example.service, Keep(tmp_path / 'data', KEY), 'ben-token', BENS)
    example.OUTSIDE.clear()
    other = Keep(tmp_path / 'data', Fernet.generate_key())

    async with web(example.service, other) as client:
        answer = await client.request(method, path, json=body, headers=bearer('ben-token'))

    assert (answer.status_code, answer.json()) == (500, {'error': f'The service {KEY_CHANGED}'})
    assert str(tmp_path) not in answer.text
    assert example.OUTSIDE == []
    assert kit_log(caplog) == unreadable_said(tmp_path, 'ben')


@pytest.mark.parametrize(
    ('values', 'message'),
    [
        pytest.param({'username': 'ben'}, 'Vault takes exactly these fields: password, username', id='one missing'),
        pytest.param({**BENS, 'pin': '1'}, 'Vault takes exactly these fields: password, username', id='one too many'),
        pytest.param({**BENS, 'password': 7}, 'values must be an object of field names and text', id='not text'),
        pytest.param(['ben', 'open-sesame'], 'values must be an object of field names and text', id='not an object'),
    ],
)
async def test_a_form_that_does_not_fit_is_refused_saying_why_and_nothing_outside_is_called(
    example: ModuleType, keep: Keep, values: Any, message: str
) -> None:
    answer = await sign_in(example.service, keep, 'ben-token', values)

    assert (answer.status_code, answer.json()) == (400, {'error': message})
    assert example.OUTSIDE == []


@pytest.mark.parametrize('body', ['not json', '["values"]'], ids=['not json', 'not an object'])
async def test_a_body_that_is_not_a_json_object_is_refused(service: Service, keep: Keep, body: str) -> None:
    async with web(service, keep) as client:
        answer = await client.post('/connections/vault/sign-in', content=body, headers=bearer('ben-token'))

    assert (answer.status_code, answer.json()) == (400, {'error': 'the body must be a JSON object'})


async def test_signing_in_to_a_connection_that_does_not_exist_is_not_found(service: Service, keep: Keep) -> None:
    answer = await sign_in(service, keep, 'ben-token', BENS, connection='nothing')

    assert (answer.status_code, answer.json()) == (404, {'error': "there is no connection 'nothing'"})


@pytest.mark.parametrize(
    ('token', 'connection', 'status', 'message'),
    [
        ('ben-token', 'admin', 403, 'Admin is for the owner only.'),
        ('cas-token', 'vault', 403, 'Vault is not for children.'),
        ('ann-token', 'media', 400, 'Media needs no sign-in'),
    ],
)
async def test_signing_in_where_there_is_nothing_to_sign_in_to_is_refused(
    service: Service, keep: Keep, token: str, connection: str, status: int, message: str
) -> None:
    answer = await sign_in(service, keep, token, BENS, connection=connection)

    assert (answer.status_code, answer.json()) == (status, {'error': message})


# Tools: each member's own sign-in, and a plain answer without one.


async def test_each_member_s_tool_calls_get_their_own_sign_in_and_never_anothers(
    example: ModuleType, keep: Keep
) -> None:
    await sign_in(example.service, keep, 'ann-token', ANNS)
    await sign_in(example.service, keep, 'ben-token', BENS)

    await call(example.service, keep, ANN, 'vault_add', {'item': 'passport'})
    anns = await call(example.service, keep, ANN, 'vault_list')
    bens = await call(example.service, keep, BEN, 'vault_list')

    assert anns.structured_content == {'username': 'ann', 'items': ['passport']}
    assert bens.structured_content == {'username': 'ben', 'items': []}


async def test_a_member_who_has_not_signed_in_is_not_handed_another_members_sign_in(
    example: ModuleType, keep: Keep
) -> None:
    await sign_in(example.service, keep, 'ann-token', ANNS)
    example.OUTSIDE.clear()

    result = await call(example.service, keep, BEN, 'vault_list')

    assert result.is_error is True
    assert example.OUTSIDE == []


async def test_a_tool_without_its_sign_in_says_not_connected_and_calls_nothing_outside(
    example: ModuleType, keep: Keep
) -> None:
    result = await call(example.service, keep, BEN, 'vault_add', {'item': 'passport'})

    assert result.is_error is True
    assert text(result) == 'ben has not connected Vault yet. They can switch it on in the Marcel app. Nothing was done.'
    assert (result.meta or {})['marcel/notConnected'] == {'connection': 'vault', 'state': 'off', 'stopped': None}
    assert example.OUTSIDE == []
    assert example.VAULTS == {}


async def test_a_tool_of_a_connection_the_member_may_not_have_says_so(service: Service, keep: Keep) -> None:
    result = await call(service, keep, CAS, 'vault_list')

    assert text(result) == 'Vault is not for children. Nothing was done.'
    assert (result.meta or {})['marcel/notConnected']['state'] == 'not-for-children'


class Asked(TypedDict):
    asked_by: str


def watched_admin_status(example: ModuleType) -> list[Caller]:
    """Who the example's owner-only tool actually ran for, from now on."""
    ran: list[Caller] = []
    [declared] = example.admin.tools
    original = declared.function

    @functools.wraps(original)
    def admin_status(caller: Caller) -> Any:
        ran.append(caller)
        return original(caller)

    example.admin.tools[0] = dataclasses.replace(declared, function=admin_status)
    return ran


async def test_a_tool_of_an_owner_only_connector_without_a_sign_in_is_refused_to_a_member_and_never_runs(
    example: ModuleType, keep: Keep
) -> None:
    ran = watched_admin_status(example)

    result = await call(example.service, keep, BEN, 'admin_status')

    assert result.is_error is True
    assert text(result) == 'Admin is for the owner only. Nothing was done.'
    assert (result.meta or {})['marcel/notConnected'] == {'connection': 'admin', 'state': 'owner-only', 'stopped': None}
    assert ran == []


async def test_a_tool_of_an_owner_only_connector_without_a_sign_in_still_runs_for_the_owner(
    example: ModuleType, keep: Keep
) -> None:
    ran = watched_admin_status(example)

    result = await call(example.service, keep, ANN, 'admin_status')

    assert (result.is_error, result.structured_content) == (False, {'films': 3, 'notes': 0, 'asked_by': 'ann'})
    assert ran == [ANN]


async def test_a_tool_of_an_adults_connector_without_a_sign_in_is_refused_to_a_child_and_changes_nothing(
    example: ModuleType, keep: Keep
) -> None:
    result = await call(example.service, keep, CAS, 'notes_add', {'line': 'cas was here'})

    assert result.is_error is True
    assert text(result) == 'Notes is not for children. Nothing was done.'
    assert (result.meta or {})['marcel/notConnected'] == {
        'connection': 'notes',
        'state': 'not-for-children',
        'stopped': None,
    }
    assert example.NOTES == []


async def test_a_tool_of_a_connector_a_child_needs_permission_for_is_refused_to_a_child_and_runs_for_an_adult(
    keep: Keep,
) -> None:
    games = Connector('games', 'Games', for_='children-with-permission', png=PNG)
    ran: list[str] = []

    @games.tool(read_only=True, summary='I say who asks')
    def games_who(caller: Caller) -> Asked:
        """Who asks."""
        ran.append(caller.member)
        return {'asked_by': caller.member}

    family = serve('example-family', games, kit=1)

    for_cas = await call(family, keep, CAS, 'games_who')
    for_ben = await call(family, keep, BEN, 'games_who')

    assert text(for_cas) == 'Games is not for children. Nothing was done.'
    assert (for_ben.is_error, for_ben.structured_content) == (False, {'asked_by': 'ben'})
    assert ran == ['ben']


async def test_the_sign_in_is_handed_to_the_tool_and_is_not_an_argument_the_ai_sees(service: Service) -> None:
    async with connect(service) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

    assert tools['vault_list'].input_schema['properties'] == {}
    assert list(tools['vault_add'].input_schema['properties']) == ['item']


def test_a_tool_called_directly_is_handed_a_sign_in_like_any_argument(example: ModuleType) -> None:
    assert example.vault_list(SignIn(BENS)) == {'username': 'ben', 'items': []}


# A sign-in that stopped working.


async def test_a_sign_in_the_outside_refuses_later_shows_as_stopped_with_its_date_and_reason(
    example: ModuleType, keep: Keep, tmp_path: Path
) -> None:
    await sign_in(example.service, keep, 'ben-token', BENS)
    example.ACCEPTED['password'] = 'changed'
    before = datetime.now(UTC).replace(microsecond=0)

    result = await call(example.service, keep, BEN, 'vault_list')
    stopped = (await listing(example.service, keep, 'ben-token'))['vault']

    assert stopped['state'] == 'stopped'
    assert stopped['stopped']['reason'] == 'the vault did not accept that password'
    assert STAMP.fullmatch(stopped['stopped']['at'])
    assert before <= datetime.fromisoformat(stopped['stopped']['at']) <= datetime.now(UTC)
    assert result.is_error is True
    assert text(result) == (
        f"ben's sign-in to Vault stopped working on {stopped['stopped']['at'][:10]}: "
        'the vault did not accept that password. They can sign in again in the Marcel app. Nothing was done.'
    )
    assert (result.meta or {})['marcel/notConnected'] == {
        'connection': 'vault',
        'state': 'stopped',
        'stopped': stopped['stopped'],
    }
    assert json.loads(Fernet(KEY).decrypt(kept_file(tmp_path / 'data', 'ben').read_bytes())) == {
        'vault': {'values': BENS, 'stopped': stopped['stopped']},
        **BEN_MET,
    }


async def test_a_stopped_sign_in_calls_nothing_outside_until_the_member_signs_in_again(
    example: ModuleType, keep: Keep
) -> None:
    await sign_in(example.service, keep, 'ben-token', BENS)
    example.ACCEPTED['password'] = 'changed'
    await call(example.service, keep, BEN, 'vault_list')
    example.OUTSIDE.clear()

    again = await call(example.service, keep, BEN, 'vault_list')
    calls_while_stopped = list(example.OUTSIDE)
    await sign_in(example.service, keep, 'ben-token', {'username': 'ben', 'password': 'changed'})
    fixed = await call(example.service, keep, BEN, 'vault_list')

    assert (again.meta or {})['marcel/notConnected']['state'] == 'stopped'
    assert calls_while_stopped == []
    assert fixed.structured_content == {'username': 'ben', 'items': []}


async def test_a_stopped_sign_in_is_that_members_alone(example: ModuleType, keep: Keep) -> None:
    await sign_in(example.service, keep, 'ann-token', {'username': 'ann', 'password': 'open-sesame'})
    await sign_in(example.service, keep, 'ben-token', BENS)
    example.ACCEPTED['password'] = 'changed'
    await call(example.service, keep, BEN, 'vault_list')

    assert (await listing(example.service, keep, 'ann-token'))['vault']['state'] == 'on'


class Opened(TypedDict):
    ok: bool


async def test_a_tool_that_says_a_sign_in_was_refused_in_a_connector_without_one_gives_an_error(keep: Keep) -> None:
    films = Connector('films', 'Films', for_='everyone', png=PNG)

    @films.tool(read_only=True, summary='I open the film list')
    def films_open() -> Opened:
        """Open it."""
        raise SignInRefused('the password was refused')

    family = serve('example-family', films, kit=1)

    result = await call(family, keep, BEN, 'films_open')

    assert result.is_error is True
    assert text(result) == 'films_open said a sign-in was refused, but Films has no sign-in: the password was refused'


async def test_a_member_s_sign_ins_to_two_connections_are_both_kept(keep: Keep) -> None:
    family = serve(
        'example-family',
        *(
            Connector(
                connection,
                connection.capitalize(),
                for_='everyone',
                png=PNG,
                sign_in=Form(fields=[Field('code', 'Code', 'A')]),
            )
            for connection in ('mail', 'calendar')
        ),
        kit=1,
    )

    await sign_in(family, keep, 'ben-token', {'code': '1'}, connection='mail')
    await sign_in(family, keep, 'ben-token', {'code': '2'}, connection='calendar')

    assert keep.entry('ben', 'mail') == {'values': {'code': '1'}}
    assert keep.entry('ben', 'calendar') == {'values': {'code': '2'}}


@pytest.mark.parametrize(
    ('method', 'path'),
    [('POST', '/connections'), ('GET', '/connections/vault/sign-in'), ('GET', '/connections/vault/switch-off')],
)
async def test_each_request_of_the_web_interface_takes_only_its_own_method(
    service: Service, keep: Keep, method: str, path: str
) -> None:
    async with web(service, keep) as client:
        answer = await client.request(method, path, headers=bearer('ben-token'))

    assert answer.status_code == 405


async def test_a_bearer_token_is_read_whatever_the_case_of_the_word_bearer(service: Service, keep: Keep) -> None:
    async with web(service, keep) as client:
        answer = await client.get('/connections', headers={'Authorization': 'bearer ben-token'})

    assert answer.status_code == 200


# Switching off.


async def test_switching_off_removes_the_values_and_the_tools_say_not_connected(
    example: ModuleType, keep: Keep, tmp_path: Path
) -> None:
    await sign_in(example.service, keep, 'ben-token', BENS)

    answer = await post(example.service, keep, 'ben-token', '/connections/vault/switch-off', {})
    result = await call(example.service, keep, BEN, 'vault_list')

    assert (answer.status_code, answer.json()) == (200, {'connection': VAULT_OFF})
    assert json.loads(Fernet(KEY).decrypt(kept_file(tmp_path / 'data', 'ben').read_bytes())) == BEN_MET
    assert (result.meta or {})['marcel/notConnected']['state'] == 'off'
    assert example.SWITCHED_OFF == [('ben', False)]


async def test_switching_off_leaves_other_members_sign_ins_alone(example: ModuleType, keep: Keep) -> None:
    await sign_in(example.service, keep, 'ann-token', ANNS)
    await sign_in(example.service, keep, 'ben-token', BENS)

    await post(example.service, keep, 'ben-token', '/connections/vault/switch-off', {})

    assert (await listing(example.service, keep, 'ann-token'))['vault']['state'] == 'on'


async def test_switching_off_passes_on_whether_to_forget_and_may_be_done_twice(example: ModuleType, keep: Keep) -> None:
    await sign_in(example.service, keep, 'ben-token', BENS)

    first = await post(example.service, keep, 'ben-token', '/connections/vault/switch-off', {'forget': True})
    second = await post(example.service, keep, 'ben-token', '/connections/vault/switch-off', {'forget': True})

    assert (first.status_code, second.status_code) == (200, 200)
    assert example.SWITCHED_OFF == [('ben', True), ('ben', True)]


async def test_switching_off_with_forget_that_is_not_true_or_false_is_refused(example: ModuleType, keep: Keep) -> None:
    answer = await post(example.service, keep, 'ben-token', '/connections/vault/switch-off', {'forget': 'yes'})

    assert (answer.status_code, answer.json()) == (400, {'error': 'forget must be true or false'})
    assert example.SWITCHED_OFF == []


async def test_switching_off_a_connection_without_a_sign_in_changes_nothing(service: Service, keep: Keep) -> None:
    answer = await post(service, keep, 'ben-token', '/connections/media/switch-off', {})

    assert (answer.status_code, answer.json()['connection']['state']) == (200, 'on')


# Only the member's own note or token reaches the web interface.


@pytest.mark.parametrize(
    ('method', 'path'),
    [('GET', '/connections'), ('POST', '/connections/vault/sign-in'), ('POST', '/connections/vault/switch-off')],
)
@pytest.mark.parametrize(
    'headers',
    [
        pytest.param({}, id='no token'),
        pytest.param(bearer('someone-elses-token'), id='a wrong token'),
        pytest.param({'Authorization': 'Basic ben-token'}, id='a token that is not a bearer token'),
        pytest.param(bearer(note('ben', 'member')[:-3]), id='a broken note'),
    ],
)
async def test_the_web_interface_answers_only_a_signed_note_or_a_personal_token(
    example: ModuleType, keep: Keep, tmp_path: Path, method: str, path: str, headers: dict[str, str]
) -> None:
    async with web(example.service, keep) as client:
        answer = await client.request(method, path, json={'values': BENS}, headers=headers)

    assert (answer.status_code, answer.json()) == (
        401,
        {'error': 'who is calling? Send a signed note from marcel-agent or a personal token'},
    )
    assert example.OUTSIDE == []
    assert not (tmp_path / 'data').exists()


async def test_the_member_is_the_one_the_signed_note_names(service: Service, keep: Keep) -> None:
    await sign_in(service, keep, note('ben', 'member'), BENS)

    by_note = await listing(service, keep, note('ben', 'member'))
    by_token = await listing(service, keep, 'ben-token')
    for_ann = await listing(service, keep, note('ann', 'owner'))

    assert (by_note['vault']['state'], by_token['vault']['state'], for_ann['vault']['state']) == ('on', 'on', 'off')
    assert by_note['admin']['state'] == 'owner-only'


async def test_a_secret_never_comes_back_in_any_answer(example: ModuleType, keep: Keep) -> None:
    secret = 'open-sesame'
    answers = [
        (await sign_in(example.service, keep, 'ben-token', BENS)).text,
        (await sign_in(example.service, keep, 'ben-token', {'username': 'ben', 'password': 'wrong-secret'})).text,
        json.dumps(await listing(example.service, keep, 'ben-token')),
    ]
    example.ACCEPTED['password'] = 'changed'
    answers.append(repr(await call(example.service, keep, BEN, 'vault_list')))
    answers.append(json.dumps(await listing(example.service, keep, 'ben-token')))
    answers.append((await post(example.service, keep, 'ben-token', '/connections/vault/switch-off', {})).text)

    assert [answer for answer in answers if secret in answer or 'wrong-secret' in answer] == []


# Settings for the whole family, set by the owner.


class Where(TypedDict):
    server: str
    token: str


def films_service(check: Any = None, switched_off: Any = None) -> Service:
    films = Connector(
        'films',
        'Films on the family server',
        for_='everyone',
        png=PNG,
        sign_in=Form(
            fields=[
                Field('server', 'Server', 'Where the family films are', per='family'),
                Field('token', 'Token', 'Your own token', secret=True),
            ],
            check=check,
            switched_off=switched_off,
        ),
    )

    @films.tool(read_only=True, summary='I say which server and token I use')
    async def films_where(sign_in: SignIn) -> Where:
        """Which server and token."""
        if sign_in['token'] == 'expired':
            raise SignInRefused('the token ran out')
        return {'server': sign_in['server'], 'token': sign_in['token']}

    return serve('example-family', films, kit=1)


def field_names(shown: dict[str, Any]) -> list[str]:
    return [field['name'] for field in shown['signIn']['fields']]


async def test_a_family_setting_is_asked_of_the_owner_and_a_member_waits_for_it(keep: Keep) -> None:
    family = films_service()

    for_ann = (await listing(family, keep, 'ann-token'))['films']
    for_ben = (await listing(family, keep, 'ben-token'))['films']
    bens_tool = await call(family, keep, BEN, 'films_where')

    assert (for_ann['state'], field_names(for_ann)) == ('off', ['server', 'token'])
    assert (for_ben['state'], field_names(for_ben)) == ('waiting-for-owner', ['token'])
    assert (
        text(bens_tool) == 'Films is not set up for the family yet. The owner switches it on first. Nothing was done.'
    )


async def test_a_member_s_tool_is_handed_the_family_setting_and_their_own(keep: Keep, tmp_path: Path) -> None:
    family = films_service()
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'anns'}, connection='films')

    waiting = (await listing(family, keep, 'ben-token'))['films']['state']
    answer = await sign_in(family, keep, 'ben-token', {'token': 'bens'}, connection='films')
    bens = await call(family, keep, BEN, 'films_where')
    anns = await call(family, keep, ANN, 'films_where')

    assert (waiting, answer.status_code) == ('off', 200)
    assert bens.structured_content == {'server': 'nuc.home', 'token': 'bens'}
    assert anns.structured_content == {'server': 'nuc.home', 'token': 'anns'}
    family_file = tmp_path / 'data' / 'sign-ins' / 'family'
    assert 'family' in [kept.name for kept in family_file.parent.iterdir()]
    assert json.loads(Fernet(KEY).decrypt(family_file.read_bytes())) == {'films': {'values': {'server': 'nuc.home'}}}


async def test_a_member_may_not_set_a_family_setting(keep: Keep) -> None:
    family = films_service()
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'anns'}, connection='films')

    answer = await sign_in(family, keep, 'ben-token', {'server': 'evil.example', 'token': 'bens'}, connection='films')

    assert (answer.status_code, answer.json()) == (400, {'error': 'Films takes exactly these fields: token'})


async def test_when_the_owner_switches_off_the_family_settings_go_too(keep: Keep) -> None:
    family = films_service()
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'anns'}, connection='films')
    await sign_in(family, keep, 'ben-token', {'token': 'bens'}, connection='films')

    await post(family, keep, 'ann-token', '/connections/films/switch-off', {})

    assert (await listing(family, keep, 'ben-token'))['films']['state'] == 'waiting-for-owner'


async def test_a_check_may_be_async_and_sees_the_family_setting_with_the_member_s_own(keep: Keep) -> None:
    seen: list[dict[str, str]] = []

    async def check(sign_in: SignIn) -> None:
        seen.append({'server': sign_in['server'], 'token': sign_in['token']})
        if sign_in['token'] == 'wrong':
            raise SignInRefused('the server did not know that token')

    family = films_service(check)
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'anns'}, connection='films')

    refused = await sign_in(family, keep, 'ben-token', {'token': 'wrong'}, connection='films')

    assert (refused.status_code, refused.json()) == (422, {'refused': 'the server did not know that token'})
    assert seen == [{'server': 'nuc.home', 'token': 'anns'}, {'server': 'nuc.home', 'token': 'wrong'}]


async def test_another_members_call_is_answered_while_a_plain_check_is_still_waiting(keep: Keep) -> None:
    started, answered = threading.Event(), threading.Event()
    in_time: list[bool] = []
    refused: list[httpx2.Response] = []

    def check(sign_in: SignIn) -> None:
        """Ben's check waits on the outside: it goes on once Ann has an answer, or after five seconds."""
        if sign_in['token'] == 'bens':
            started.set()
            in_time.append(answered.wait(5))
            raise SignInRefused('the server did not know that token')

    family = films_service(check)
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'anns'}, connection='films')

    async def ben_signs_in() -> None:
        refused.append(await sign_in(family, keep, 'ben-token', {'token': 'bens'}, connection='films'))

    async with anyio.create_task_group() as group:
        group.start_soon(ben_signs_in)
        assert await anyio.to_thread.run_sync(started.wait, 5)
        anns = await call(family, keep, ANN, 'films_where')
        answered.set()

    assert anns.structured_content == {'server': 'nuc.home', 'token': 'anns'}
    assert in_time == [True], "the other member's call waited for the check"
    assert [(answer.status_code, answer.json()) for answer in refused] == [
        (422, {'refused': 'the server did not know that token'})
    ]


async def test_another_members_call_is_answered_while_a_plain_switched_off_is_still_waiting(keep: Keep) -> None:
    started, answered = threading.Event(), threading.Event()
    in_time: list[bool] = []
    answers: list[httpx2.Response] = []

    def switched_off(caller: Caller, forget: bool) -> None:
        """Telling the outside waits: it goes on once Ann has an answer, or after five seconds."""
        started.set()
        in_time.append(answered.wait(5))

    family = films_service(switched_off=switched_off)
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'anns'}, connection='films')
    await sign_in(family, keep, 'ben-token', {'token': 'bens'}, connection='films')

    async def ben_switches_off() -> None:
        answers.append(await post(family, keep, 'ben-token', '/connections/films/switch-off', {}))

    async with anyio.create_task_group() as group:
        group.start_soon(ben_switches_off)
        assert await anyio.to_thread.run_sync(started.wait, 5)
        anns = await call(family, keep, ANN, 'films_where')
        answered.set()

    assert anns.structured_content == {'server': 'nuc.home', 'token': 'anns'}
    assert in_time == [True], "the other member's call waited for switched_off"
    assert [(answer.status_code, answer.json()['connection']['state']) for answer in answers] == [(200, 'off')]


async def test_the_sign_ins_are_gone_before_a_plain_switched_off_is_called_and_stay_gone_when_it_fails(
    keep: Keep,
) -> None:
    left: list[dict[str, Any]] = []

    def switched_off(caller: Caller, forget: bool) -> None:
        left.extend([keep.entry(caller.member, 'films'), keep.entry(None, 'films')])
        raise RuntimeError('the outside did not answer')

    family = films_service(switched_off=switched_off)
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'anns'}, connection='films')

    async with web(family, keep) as client:
        with pytest.raises(RuntimeError, match='the outside did not answer'):
            await client.post('/connections/films/switch-off', json={}, headers=bearer('ann-token'))

    assert left == [{}, {}]
    assert (keep.entry('ann', 'films'), keep.entry(None, 'films')) == ({}, {})


async def test_an_async_tool_whose_sign_in_stopped_marks_it_stopped(keep: Keep) -> None:
    family = films_service()
    await sign_in(family, keep, 'ann-token', {'server': 'nuc.home', 'token': 'expired'}, connection='films')

    result = await call(family, keep, ANN, 'films_where')
    again = await call(family, keep, ANN, 'films_where')

    assert (result.meta or {})['marcel/notConnected']['stopped']['reason'] == 'the token ran out'
    assert (again.meta or {})['marcel/notConnected']['state'] == 'stopped'


async def test_an_async_tool_without_its_sign_in_says_not_connected(keep: Keep) -> None:
    result = await call(films_service(), keep, ANN, 'films_where')

    assert text(result) == 'ann has not connected Films yet. They can switch it on in the Marcel app. Nothing was done.'


# OAuth: declared only, for now.


async def test_an_oauth_connection_shows_as_off_and_its_tools_say_not_connected(keep: Keep) -> None:
    calendar = Connector(
        'calendar',
        'Calendar',
        for_='everyone',
        png=PNG,
        sign_in=OAuth('https://a.example/auth', 'https://a.example/token'),
    )

    @calendar.tool(read_only=True, summary='I read the calendar')
    def calendar_list() -> Opened:
        """Read it."""
        return {'ok': True}

    family = serve('example-family', calendar, kit=1)

    shown = (await listing(family, keep, 'ann-token'))['calendar']
    result = await call(family, keep, ANN, 'calendar_list')
    answer = await sign_in(family, keep, 'ann-token', {}, connection='calendar')

    assert (shown['state'], shown['signIn']) == ('off', {'kind': 'oauth'})
    assert (
        text(result) == 'ann has not connected Calendar yet. They can switch it on in the Marcel app. Nothing was done.'
    )
    assert (answer.status_code, answer.json()) == (
        400,
        {'error': 'Calendar signs in with OAuth, which is not built yet'},
    )


# The service's settings.


def test_a_service_with_a_form_sign_in_keeps_them_where_its_settings_say(
    service: Service, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from marcel_kit.kept import keep as from_environment

    monkeypatch.setenv('MARCEL_KIT_SECRET_KEY', KEY.decode())
    monkeypatch.setenv('MARCEL_KIT_DATA', str(tmp_path / 'data'))
    kept = from_environment()
    kept.put('ben', 'vault', {'password': 'open-sesame'})

    assert Keep(tmp_path / 'data', KEY).entry('ben', 'vault') == {'values': {'password': 'open-sesame'}}


@pytest.mark.parametrize(
    ('settings', 'message'),
    [
        pytest.param(
            {},
            'this service keeps sign-ins, lists or data, so it needs MARCEL_KIT_SECRET_KEY and MARCEL_KIT_DATA',
            id='none',
        ),
        pytest.param(
            {'MARCEL_KIT_DATA': '/data'},
            'this service keeps sign-ins, lists or data, so it needs MARCEL_KIT_SECRET_KEY and MARCEL_KIT_DATA',
            id='no key',
        ),
        pytest.param(
            {'MARCEL_KIT_SECRET_KEY': KEY.decode()},
            'this service keeps sign-ins, lists or data, so it needs MARCEL_KIT_SECRET_KEY and MARCEL_KIT_DATA',
            id='no data folder',
        ),
        pytest.param(
            {'MARCEL_KIT_SECRET_KEY': 'too-short', 'MARCEL_KIT_DATA': '/data'},
            'MARCEL_KIT_SECRET_KEY must be a key made with Fernet.generate_key()',
            id='not a key',
        ),
    ],
)
def test_a_service_with_a_form_sign_in_does_not_start_without_its_key_and_data_folder(
    service: Service, monkeypatch: pytest.MonkeyPatch, settings: dict[str, str], message: str
) -> None:
    monkeypatch.delenv('MARCEL_KIT_SECRET_KEY', raising=False)
    monkeypatch.delenv('MARCEL_KIT_DATA', raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)

    with pytest.raises(ValueError) as stopped:
        service.app(door=door())

    assert str(stopped.value) == message


async def test_a_service_without_a_form_sign_in_needs_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('MARCEL_KIT_SECRET_KEY', raising=False)
    monkeypatch.delenv('MARCEL_KIT_DATA', raising=False)
    family = serve(
        'example-family',
        Connector(
            'calendar', 'Calendar', for_='everyone', png=PNG, sign_in=OAuth('https://a.example', 'https://b.example')
        ),
        kit=1,
    )
    served = family.app(door=door())

    async with (
        served.router.lifespan_context(served),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=served), base_url='http://service.test') as client,
    ):
        answer = await client.get('/connections', headers=bearer('ann-token'))

    assert answer.json()['connections'][0]['state'] == 'off'
