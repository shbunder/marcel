"""A request that is too large, or whose sender is not known, is refused before its body is read (MAR-203).

The address is on the internet. These tests hand the app a body in pieces and count the pieces it takes.
"""

import json
from collections.abc import Generator, MutableMapping
from dataclasses import dataclass
from typing import Any

import pytest

from marcel_agent.api import LARGEST_BODY
from marcel_agent.connections import KitService
from tests.support.app_driver import AppDriver, reply_text, start_marcel

PIECE = b'x' * 65536
PIECES = LARGEST_BODY // len(PIECE) * 3
"""Three times what is allowed: a body read whole is told from one refused on the way."""

ANN = 'Bearer ann-app-token'
TAKES_NO_BODY = {'/side-chats', '/assistant/introduction', '/agent/stop'}
"""Asked for with POST, but it reads nothing of what is sent along."""

NO_TOKEN_NEEDED = {'/pair'}


@pytest.fixture
def marcel() -> Generator[AppDriver]:
    # With a connection service, or its screens would be answered before anything is read. Nobody listens there.
    with start_marcel(kit=lambda proofs: KitService('http://127.0.0.1:9/mcp', service='ours', proofs=proofs)) as driver:
        yield driver


@dataclass
class Answer:
    status: int = 0
    body: bytes = b''
    # How many pieces of the body the app took.
    taken: int = 0


def send(marcel: AppDriver, method: str, path: str, *, token: str | None = ANN, length: int | None = None) -> Answer:
    """Send a body of `PIECES` pieces, as a web server hands it to the app. `length`: the size it declares; left
    out, it declares none and comes in chunks, as a sender who hides its size does."""
    answer = Answer()
    headers = [(b'content-type', b'application/json')]
    headers.append((b'transfer-encoding', b'chunked') if length is None else (b'content-length', b'%d' % length))
    if token is not None:
        headers.append((b'authorization', token.encode()))
    scope: dict[str, Any] = {
        'type': 'http',
        'asgi': {'version': '3.0'},
        'http_version': '1.1',
        'method': method,
        'scheme': 'http',
        'path': path,
        'raw_path': path.encode(),
        'query_string': b'',
        'root_path': '',
        'headers': headers,
        'client': ('127.0.0.1', 1),
        'server': ('127.0.0.1', 2),
    }

    async def receive() -> MutableMapping[str, Any]:
        answer.taken += 1
        return {'type': 'http.request', 'body': PIECE, 'more_body': answer.taken < PIECES}

    async def keep(message: MutableMapping[str, Any]) -> None:
        if message['type'] == 'http.response.start':
            answer.status = message['status']
        else:
            answer.body += message.get('body', b'')

    portal = marcel.client.portal
    assert portal is not None
    portal.call(marcel.server, scope, receive, keep)
    return answer


def addresses(marcel: AppDriver) -> list[tuple[str, str]]:
    """Every address that takes a body, from the app itself, so that a new one is tried too."""
    names = {
        'side_chat_id': marcel.start_side_chat('ann'),
        'connection': 'vault',
        'listed': 'keys',
        'entry': '1f0c9a2b7d3e',
    }
    found = [
        (str(method).upper(), str(path).format(**names))
        for path, methods in marcel.server.openapi()['paths'].items()
        for method in methods
        if method in {'post', 'put', 'patch'} and path not in TAKES_NO_BODY
    ]
    assert {'/pair', '/agent', '/assistant', '/push', '/connections/vault/sign-in'} <= {path for _, path in found}
    return found


def test_a_body_that_says_it_is_over_the_limit_is_refused_unread_on_every_address(marcel: AppDriver) -> None:
    for method, path in addresses(marcel):
        for token in (ANN, None):
            answer = send(marcel, method, path, token=token, length=LARGEST_BODY + 1)

            assert (path, answer.status, answer.taken) == (path, 413, 0)


def test_a_body_that_hides_its_size_is_refused_as_soon_as_it_is_over_the_limit(marcel: AppDriver) -> None:
    for method, path in addresses(marcel):
        answer = send(marcel, method, path)

        assert (path, answer.status, answer.taken) == (path, 413, LARGEST_BODY // len(PIECE) + 1)


def test_without_a_sign_in_nothing_of_a_body_is_read(marcel: AppDriver) -> None:
    for method, path in addresses(marcel):
        if path in NO_TOKEN_NEEDED:
            continue
        for token in (None, 'Bearer nobodys', 'Basic ann-app-token'):
            for length in (None, 1, LARGEST_BODY):
                answer = send(marcel, method, path, token=token, length=length)

                assert (path, answer.status, answer.taken) == (path, 401, 0)
                assert json.loads(answer.body) == {'detail': 'unknown or missing app token'}


def test_the_addresses_without_a_token_still_answer_a_request_with_a_body(marcel: AppDriver) -> None:
    for path in ('/health', '/pair', '/.well-known/jwks.json'):
        assert send(marcel, 'GET', path, token=None, length=1).status == 200


def test_a_request_that_says_its_body_is_empty_is_answered_as_one_without(marcel: AppDriver) -> None:
    # An address that is not there: only a request with a body is asked who sends it first.
    assert send(marcel, 'POST', '/nothing-here', token=None, length=0).status == 404
    assert marcel.client.get('/nothing-here').status_code == 404


def test_a_message_as_long_as_the_model_can_read_is_answered(marcel: AppDriver) -> None:
    # A million tokens, the largest window Marcel's model has, is about four million letters.
    text = 'word ' * 800_000

    response = marcel.post_turn(text, token='ann-app-token')

    assert response.status_code == 200
    assert reply_text(response.text).startswith('Heard 1.')
