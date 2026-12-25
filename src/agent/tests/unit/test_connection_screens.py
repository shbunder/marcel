"""The app's connection screens, relayed by marcel-agent to the family's connection service.

The service is a stand-in here (it is the outside world): it notes every request it gets and
answers as the test tells it. The real example service is in tests/pair/test_with_a_kit_service.py.
"""

import asyncio
import json
import logging
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx2
import jwt
import pytest
from pydantic_ai.messages import ModelMessagesTypeAdapter

from marcel_agent.connections import KitService, Relayed
from marcel_agent.proofs import Proofs
from tests.support.app_driver import AppDriver, start_marcel

# Nobody listens here: marcel-agent's reading of the service's tools at the start finds it closed.
# The connection screens reach the stand-in, whatever the address.
ADDRESS = 'http://127.0.0.1:9/mcp'
SERVICE = 'our-family'
ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}
LISTED = {'connections': [{'id': 'vault', 'name': 'Vault', 'state': 'off'}]}

NOT_ANSWERING = 'The connection service is not answering right now. Nothing was changed. Try again in a moment.'
CANNOT_USE = (
    'The connection service gave an answer Marcel could not use. Nothing is known to have changed. '
    'If it keeps happening, tell whoever looks after the family server.'
)
NO_SERVICE = 'This family has no connection service set up, so there is nothing to sign in to or switch off.'
NO_SUCH = 'There is no connection with that name.'
NO_SUCH_ENTRY = 'There is no list or entry with that name.'
ENTRY = '1f0c9a2b7d3e'
LIST_CHANGES = ['lists/keys/entries', f'lists/keys/entries/{ENTRY}/rename', f'lists/keys/entries/{ENTRY}/remove']
"""A connection's lists (KIT-12): add an entry, rename one, remove one."""
CHANGES = ['sign-in', 'switch-off', *LIST_CHANGES]


class StandIn:
    """The family's connection service: notes every request, answers as told, or fails as told."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.status = 200
        self.content = json.dumps(LISTED).encode()
        self.fails: Exception | None = None

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.fails is not None:
            raise self.fails
        return httpx2.Response(self.status, content=self.content, headers={'Content-Type': 'application/json'})

    def proof(self, proofs: Proofs) -> dict[str, Any]:
        """The claims of the one proof sent, checked with marcel-agent's public key as the service checks them."""
        [request] = self.requests
        [key] = proofs.public_keys()['keys']
        scheme, _, token = request.headers['Authorization'].partition(' ')
        assert scheme == 'Bearer'
        return jwt.decode(token, jwt.PyJWK(key).key, algorithms=['EdDSA'], audience=SERVICE, issuer='marcel-agent')


@pytest.fixture
def kit() -> StandIn:
    return StandIn()


@pytest.fixture
def marcel_with_a_kit(kit: StandIn) -> Generator[AppDriver]:
    def service(proofs: Proofs) -> KitService:
        return KitService(ADDRESS, service=SERVICE, proofs=proofs, transport=httpx2.MockTransport(kit))

    with start_marcel(kit=service) as driver:
        yield driver


# Relayed as they are.


def test_the_list_is_asked_of_the_service_at_its_own_origin_and_passed_on_unchanged(
    marcel_with_a_kit: AppDriver, kit: StandIn
) -> None:
    kit.content = b'{"connections":  [ {"id": "vault", "state": "off"} ]}'

    response = marcel_with_a_kit.client.get('/connections', headers=ANN)

    assert response.status_code == 200
    assert response.content == kit.content
    assert response.headers['content-type'] == 'application/json'
    [request] = kit.requests
    assert (request.method, str(request.url)) == ('GET', 'http://127.0.0.1:9/connections')


@pytest.mark.parametrize('action', CHANGES)
def test_a_change_is_sent_to_the_services_same_path_with_the_body_unchanged(
    marcel_with_a_kit: AppDriver, kit: StandIn, action: str
) -> None:
    body = b'{"values": {"username": "ann", "password": "open-sesame"},  "extra": [1, 2]}'
    kit.content = b'{"connection": {"id": "vault", "state": "on"}}'

    response = marcel_with_a_kit.client.post(f'/connections/vault/{action}', content=body, headers=ANN)

    assert (response.status_code, response.content) == (200, kit.content)
    [request] = kit.requests
    assert (request.method, str(request.url)) == ('POST', f'http://127.0.0.1:9/connections/vault/{action}')
    assert request.content == body
    assert request.headers['Content-Type'] == 'application/json'


@pytest.mark.parametrize('status', [200, 400, 403, 404, 422])
@pytest.mark.parametrize('path', [f'/connections/vault/{action}' for action in CHANGES])
def test_the_services_answers_to_a_change_pass_through_with_their_status(
    marcel_with_a_kit: AppDriver, kit: StandIn, status: int, path: str
) -> None:
    kit.status = status
    kit.content = b'{"refused": "the vault did not accept that password"}'

    response = marcel_with_a_kit.client.post(path, json={'values': {}}, headers=BEN)

    assert (response.status_code, response.content) == (status, kit.content)


@pytest.mark.parametrize(
    ('method', 'path'), [('GET', '/connections'), *(('POST', f'/connections/vault/{action}') for action in CHANGES)]
)
@pytest.mark.parametrize(('member', 'headers', 'role'), [('ann', ANN, 'owner'), ('ben', BEN, 'member')])
def test_each_request_carries_a_fresh_proof_for_the_member_and_never_their_app_token(  # noqa: PLR0913 -- fixtures and parameters
    marcel_with_a_kit: AppDriver, kit: StandIn, member: str, headers: dict[str, str], role: str, method: str, path: str
) -> None:
    marcel_with_a_kit.client.request(method, path, json={}, headers=headers)

    claims = kit.proof(marcel_with_a_kit.proofs)
    assert {key: claims[key] for key in ('sub', 'role', 'aud', 'iss')} == {
        'sub': member,
        'role': role,
        'aud': SERVICE,
        'iss': 'marcel-agent',
    }
    assert claims['exp'] - claims['iat'] == 60
    [request] = kit.requests
    assert f'{member}-app-token' not in str(request.headers)
    assert f'{member}-app-token' not in str(request.headers)


def test_the_service_is_given_twenty_seconds_to_answer(marcel_with_a_kit: AppDriver, kit: StandIn) -> None:
    marcel_with_a_kit.client.get('/connections', headers=ANN)

    [request] = kit.requests
    assert request.extensions['timeout'] == {'connect': 20.0, 'read': 20.0, 'write': 20.0, 'pool': 20.0}


@pytest.mark.parametrize(
    ('address', 'asked'),
    [
        ('http://kit.test:7430/mcp', 'http://kit.test:7430/connections'),
        ('https://kit.home.example/mcp/', 'https://kit.home.example/connections'),
        ('http://127.0.0.1:9000/family/mcp', 'http://127.0.0.1:9000/connections'),
    ],
)
def test_the_services_origin_is_the_scheme_host_and_port_of_its_mcp_address(
    kit: StandIn, tmp_path: Path, address: str, asked: str
) -> None:
    service = KitService(
        address, service=SERVICE, proofs=Proofs(tmp_path / 'key.pem'), transport=httpx2.MockTransport(kit)
    )

    relayed = asyncio.run(service.screens('/connections', member='ann', role='owner'))

    assert relayed == Relayed(200, kit.content)
    assert [str(request.url) for request in kit.requests] == [asked]


# Refused before anything is sent.


@pytest.mark.parametrize(
    ('method', 'path'),
    [('GET', '/connections'), *(('POST', f'/connections/vault/{action}') for action in CHANGES)],
)
@pytest.mark.parametrize('headers', [{}, {'Authorization': 'Bearer nobody'}, {'Authorization': 'ann-app-token'}])
def test_a_caller_without_a_members_app_token_is_refused_and_nothing_is_sent(
    marcel_with_a_kit: AppDriver, kit: StandIn, method: str, path: str, headers: dict[str, str]
) -> None:
    response = marcel_with_a_kit.client.request(method, path, json={'values': {}}, headers=headers)

    assert (response.status_code, response.json()) == (401, {'detail': 'unknown or missing app token'})
    assert kit.requests == []


@pytest.mark.parametrize(
    'connection',
    ['Vault', '1vault', '_vault', 'va.ult', 'vault-2', 'v' * 33, 'vault%00', 'vault%20', '%2E%2E', 'é'],
)
@pytest.mark.parametrize('action', CHANGES)
def test_a_name_the_kit_would_never_give_a_connection_is_not_sent_on(
    marcel_with_a_kit: AppDriver, kit: StandIn, connection: str, action: str
) -> None:
    response = marcel_with_a_kit.client.post(f'/connections/{connection}/{action}', json={}, headers=ANN)

    assert (response.status_code, response.json()) == (404, {'error': NO_SUCH})
    assert kit.requests == []


@pytest.mark.parametrize('path', ['/connections/../mcp/sign-in', '/connections/vault%2F..%2F..%2Fmcp/sign-in'])
def test_a_path_that_walks_out_of_the_connections_is_not_sent_on(
    marcel_with_a_kit: AppDriver, kit: StandIn, path: str
) -> None:
    response = marcel_with_a_kit.client.post(path, json={}, headers=ANN)

    assert response.status_code == 404
    assert kit.requests == []


@pytest.mark.parametrize('connection', ['v', 'v' * 32, 'icloud_2', 'a1_b2'])
def test_every_name_the_kit_allows_is_sent_on(marcel_with_a_kit: AppDriver, kit: StandIn, connection: str) -> None:
    response = marcel_with_a_kit.client.post(f'/connections/{connection}/sign-in', json={}, headers=ANN)

    assert response.status_code == 200
    assert [request.url.path for request in kit.requests] == [f'/connections/{connection}/sign-in']


BAD_LISTS = ['Keys', '1keys', 'ke.ys', 'ke-ys', 'k' * 33, 'keys%20', '%2E%2E', 'é']
BAD_ENTRIES = ['A1', 'a_1', 'a-1', 'a.1', 'a' * 65, 'a%00', '%2E%2E', '%2E', 'é']


@pytest.mark.parametrize(
    'path',
    [
        *(f'lists/{list_id}/entries' for list_id in BAD_LISTS),
        *(f'lists/keys/entries/{entry}/{action}' for action in ['rename', 'remove'] for entry in BAD_ENTRIES),
    ],
)
def test_a_list_or_entry_name_the_kit_would_never_give_is_not_sent_on(
    marcel_with_a_kit: AppDriver, kit: StandIn, path: str
) -> None:
    response = marcel_with_a_kit.client.post(f'/connections/vault/{path}', json={}, headers=ANN)

    assert (response.status_code, response.json()) == (404, {'error': NO_SUCH_ENTRY})
    assert kit.requests == []


@pytest.mark.parametrize(
    'path',
    [
        'lists/k/entries',
        f'lists/{"k" * 32}/entries',
        'lists/spare_keys_2/entries',
        'lists/keys/entries/0/rename',
        f'lists/keys/entries/{"z9" * 32}/remove',
    ],
)
def test_every_list_and_entry_name_the_kit_could_give_is_sent_on(
    marcel_with_a_kit: AppDriver, kit: StandIn, path: str
) -> None:
    response = marcel_with_a_kit.client.post(f'/connections/vault/{path}', json={}, headers=ANN)

    assert response.status_code == 200
    assert [request.url.path for request in kit.requests] == [f'/connections/vault/{path}']


def test_a_list_request_without_a_member_is_refused_before_its_names_are_read(
    marcel_with_a_kit: AppDriver, kit: StandIn
) -> None:
    response = marcel_with_a_kit.client.post('/connections/vault/lists/Keys/entries', json={})

    assert response.status_code == 401
    assert kit.requests == []


# Without a service, or with one that does not answer.


def test_without_a_connection_service_the_list_is_empty(marcel: AppDriver) -> None:
    response = marcel.client.get('/connections', headers=BEN)

    assert (response.status_code, response.json()) == (200, {'connections': []})


@pytest.mark.parametrize('action', CHANGES)
def test_without_a_connection_service_there_is_nothing_to_change(marcel: AppDriver, action: str) -> None:
    response = marcel.client.post(f'/connections/vault/{action}', json={'forget': True}, headers=BEN)

    assert (response.status_code, response.json()) == (404, {'error': NO_SERVICE})


@pytest.mark.parametrize(
    'failure',
    [
        httpx2.ConnectError('connection refused'),
        httpx2.ReadTimeout('timed out'),
        httpx2.ConnectTimeout('timed out'),
        httpx2.RemoteProtocolError('the server hung up'),
    ],
)
@pytest.mark.parametrize(('method', 'path'), [('GET', '/connections'), ('POST', '/connections/vault/sign-in')])
def test_a_service_that_does_not_answer_in_time_is_said_plainly_and_logged(
    marcel_with_a_kit: AppDriver,
    kit: StandIn,
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
    method: str,
    path: str,
) -> None:
    kit.fails = failure

    with caplog.at_level(logging.WARNING, logger='marcel_agent.connections'):
        response = marcel_with_a_kit.client.request(method, path, json={'values': {'password': 'p4ss'}}, headers=ANN)

    assert (response.status_code, response.json()) == (503, {'error': NOT_ANSWERING})
    [logged] = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    assert logged.levelno == logging.WARNING
    assert logged.getMessage() == f'{SERVICE} did not answer {method} {path} at http://127.0.0.1:9'
    assert logged.exc_info is not None
    assert 'p4ss' not in caplog.text


@pytest.mark.parametrize('status', [401, 302, 405, 409, 501, 502, 503])
def test_an_answer_the_app_was_not_promised_becomes_a_plain_sentence_and_is_logged(
    marcel_with_a_kit: AppDriver, kit: StandIn, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    kit.status = status
    kit.content = b'{"error": "who is calling?"}'

    with caplog.at_level(logging.WARNING, logger='marcel_agent.connections'):
        response = marcel_with_a_kit.client.get('/connections', headers=ANN)

    assert (response.status_code, response.json()) == (503, {'error': CANNOT_USE})
    [logged] = [record for record in caplog.records if record.name == 'marcel_agent.connections']
    assert logged.getMessage() == f'{SERVICE} answered GET /connections with {status}'


KEY_CHANGED = (
    "The service cannot read its kept sign-ins: the service's key changed. "
    'The owner needs to set it back, or everyone signs in again.'
)


@pytest.mark.parametrize(
    ('method', 'path'), [('GET', '/connections'), *(('POST', f'/connections/vault/{action}') for action in CHANGES)]
)
def test_the_services_word_that_its_key_changed_reaches_the_app_as_it_is(
    marcel_with_a_kit: AppDriver, kit: StandIn, method: str, path: str
) -> None:
    kit.status = 500
    kit.content = json.dumps({'error': KEY_CHANGED}).encode()

    response = marcel_with_a_kit.client.request(method, path, json={'values': {}}, headers=BEN)

    assert (response.status_code, response.json()) == (500, {'error': KEY_CHANGED})


@pytest.mark.parametrize(
    'content', [b'Internal Server Error', b'', b'\xff', b'["error"]', b'{"detail": "x"}', b'{"error": 7}']
)
def test_a_service_that_crashes_without_a_sentence_for_the_app_gave_an_answer_marcel_cannot_use(
    marcel_with_a_kit: AppDriver, kit: StandIn, content: bytes
) -> None:
    kit.status = 500
    kit.content = content

    response = marcel_with_a_kit.client.get('/connections', headers=ANN)

    assert (response.status_code, response.json()) == (503, {'error': CANNOT_USE})


# Out of the model's sight.


def test_a_sign_in_never_reaches_the_model_or_the_conversation(marcel_with_a_kit: AppDriver, kit: StandIn) -> None:
    kit.content = b'{"connection": {"id": "vault", "state": "on"}}'
    signed_in = marcel_with_a_kit.client.post(
        '/connections/vault/sign-in',
        json={'values': {'username': 'ann-at-the-vault', 'password': 'open-sesame'}},
        headers=ANN,
    )
    assert signed_in.status_code == 200

    assert marcel_with_a_kit.say('ann', 'Hello') == 'Heard 1. Last: Hello'

    [(_, messages)] = marcel_with_a_kit.model.sent
    seen = ModelMessagesTypeAdapter.dump_json(messages).decode()
    assert '"Hello"' in seen, 'the model was not shown the message at all'
    for trace in ('open-sesame', 'ann-at-the-vault', 'vault', 'sign-in', 'connections'):
        assert trace not in seen
    so_far = marcel_with_a_kit.client.get('/conversation', headers=ANN).text
    assert 'Hello' in so_far
    for trace in ('open-sesame', 'ann-at-the-vault', 'vault', 'sign-in'):
        assert trace not in so_far


SECOND = 'harry'
SECOND_ADDRESS = 'http://127.0.0.1:19/mcp'
VAULT = {'id': 'vault', 'name': 'Vault', 'state': 'off'}
DIARY = {'id': 'diary', 'name': 'Diary', 'state': 'off', 'signIn': {'kind': 'form', 'fields': []}}
