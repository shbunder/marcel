"""The first win (MAR-6): when a member finishes "Create your Marcel", their own assistant introduces itself in two
lines and offers one useful thing. Fixed words, written by the server, with no model call, and only once."""

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import httpx2
import jwt
import pytest
from pydantic_ai.messages import ModelMessagesTypeAdapter

from marcel_agent.connections import KitService
from marcel_agent.family import Assistant
from marcel_agent.proofs import Proofs
from tests.support.app_driver import AppDriver, start_marcel

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}

NOTHING_CONNECTED = (
    "Hi, I'm Marcel, your own assistant. I remember what you tell me, and I ask before I change anything for you.\n"
    'One thing to start with: tap my picture at the top and open Connections, and I can help with whatever you '
    'connect there.'
)


def _introduce(marcel: AppDriver, headers: dict[str, str] = ANN) -> httpx2.Response:
    return marcel.client.post('/assistant/introduction', headers=headers)  # type: ignore[return-value]


def _messages(marcel: AppDriver, headers: dict[str, str] = ANN) -> list[dict[str, object]]:
    response = marcel.client.get('/conversation', headers=headers)
    assert response.status_code == 200, response.text
    return response.json()['messages']


def test_finishing_create_your_marcel_starts_the_conversation_with_two_lines_from_the_assistant(
    marcel: AppDriver,
) -> None:
    response = _introduce(marcel)

    assert response.status_code == 201, response.text
    [shown] = _messages(marcel)
    assert response.json() == shown
    assert shown['role'] == 'assistant'
    assert shown['content'] == NOTHING_CONNECTED
    assert len(str(shown['content']).splitlines()) == 2


def test_the_app_is_given_the_moment_it_was_said_with_its_time_zone(marcel: AppDriver) -> None:
    before = datetime.now(UTC)
    _introduce(marcel)

    loaded = marcel.client.get('/conversation', headers=ANN).json()

    [said_at] = [datetime.fromisoformat(moment) for moment in loaded['times'].values()]
    assert said_at.utcoffset() == timedelta(0)
    assert before <= said_at <= datetime.now(UTC)


def test_it_is_in_the_name_the_member_gave_their_assistant(marcel: AppDriver) -> None:
    marcel.client.patch('/assistant', json={'name': 'Juno', 'tone': 'playful'}, headers=ANN)

    _introduce(marcel)

    [shown] = _messages(marcel)
    assert str(shown['content']).startswith("Hi, I'm Juno, your own assistant.")


def test_no_model_is_asked(marcel: AppDriver) -> None:
    _introduce(marcel)

    assert marcel.model.sent == []


def test_it_is_written_only_once(marcel: AppDriver) -> None:
    _introduce(marcel)

    again = _introduce(marcel)

    assert again.status_code == 204
    assert len(_messages(marcel)) == 1


def test_a_conversation_that_has_begun_gets_no_introduction(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    assert _introduce(marcel).status_code == 204
    assert all(
        message['role'] != 'assistant' or 'Hi, I' not in str(message['content']) for message in _messages(marcel)
    )


def test_while_the_first_message_is_being_answered_there_is_no_introduction(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)

    assert _introduce(marcel).status_code == 204
    marcel.let_marcel_finish()
    marcel.wait_for_the_reply('ann')
    assert [message['role'] for message in _messages(marcel)] == ['user', 'assistant']


def test_it_is_only_in_the_members_own_conversation(marcel: AppDriver) -> None:
    _introduce(marcel)

    assert _messages(marcel, BEN) == []


def test_a_phone_the_server_does_not_know_is_refused(marcel: AppDriver) -> None:
    assert marcel.client.post('/assistant/introduction').status_code == 401
    assert _introduce(marcel, {'Authorization': 'Bearer made-up'}).status_code == 401


def test_the_model_reads_it_as_its_own_introduction_and_the_member_still_comes_first(marcel: AppDriver) -> None:
    _introduce(marcel)

    assert marcel.say('ann', 'Hello') == 'Heard 1. Last: Hello'
    [(_, sent)] = marcel.model.sent
    seen = ModelMessagesTypeAdapter.dump_json(sent).decode()
    assert 'introduced yourself' in seen
    assert "Hi, I'm Marcel" in seen
    # The library names who wrote it: not the member, whose words Marcel follows.
    assert 'was written by the introduction, not by the user or the application' in seen


def test_the_introduction_stays_the_first_message_on_every_load(marcel: AppDriver) -> None:
    _introduce(marcel)
    marcel.say('ann', 'Hello')

    first, *_ = _messages(marcel)

    assert first['content'] == NOTHING_CONNECTED


# With a connection service


class Listing:
    """The family's connection service, answering the member's list of connections as told."""

    def __init__(self) -> None:
        self.content = b'{"connections": []}'
        self.status = 200
        self.fails: Exception | None = None
        self.asked: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        if self.fails is not None:
            raise self.fails
        return httpx2.Response(self.status, content=self.content, headers={'Content-Type': 'application/json'})


@pytest.fixture
def listing() -> Listing:
    return Listing()


@pytest.fixture
def marcel_with_a_kit(listing: Listing) -> Generator[AppDriver]:
    def service(proofs: Proofs) -> KitService:
        return KitService(
            'http://127.0.0.1:9/mcp', service='our-family', proofs=proofs, transport=httpx2.MockTransport(listing)
        )

    with start_marcel(kit=service) as driver:
        yield driver


def test_with_a_connection_on_it_offers_that_one(marcel_with_a_kit: AppDriver, listing: Listing) -> None:
    listing.content = json.dumps(
        {
            'connections': [
                {'id': 'vault', 'name': 'Vault', 'state': 'off'},
                {'id': 'calendar', 'name': 'Family calendar', 'state': 'on'},
            ]
        }
    ).encode()

    _introduce(marcel_with_a_kit)

    [shown] = _messages(marcel_with_a_kit)
    first, second = str(shown['content']).splitlines()
    assert first == (
        "Hi, I'm Marcel, your own assistant. I remember what you tell me, and I ask before I change anything for you."
    )
    assert second == 'Family calendar is connected already, so you can ask me about it right away.'


def test_the_service_is_asked_for_the_connections_of_this_member_in_their_role(
    marcel_with_a_kit: AppDriver, listing: Listing
) -> None:
    _introduce(marcel_with_a_kit, BEN)

    [request] = listing.asked
    assert (request.method, str(request.url)) == ('GET', 'http://127.0.0.1:9/connections')
    key = jwt.PyJWKSet.from_dict(marcel_with_a_kit.proofs.public_keys()).keys[0]
    proof = request.headers['Authorization'].removeprefix('Bearer ')
    claims = jwt.decode(proof, key, algorithms=['EdDSA'], audience='our-family')
    assert (claims['sub'], claims['role']) == ('ben', 'member')


def test_the_service_is_asked_in_the_members_language(marcel_with_a_kit: AppDriver, listing: Listing) -> None:
    # The introduction names a connection as the service does, in the sentence's own language (MAR-294).
    marcel_with_a_kit.client.post('/assistant/introduction', headers=BEN | {'Accept-Language': 'nl-BE'})

    assert [request.headers['Accept-Language'] for request in listing.asked] == ['nl']


def test_a_connection_named_in_a_refusal_is_not_offered(marcel_with_a_kit: AppDriver, listing: Listing) -> None:
    listing.status = 403
    listing.content = b'{"connections": [{"id": "vault", "name": "Vault", "state": "on"}]}'

    _introduce(marcel_with_a_kit)

    [shown] = _messages(marcel_with_a_kit)
    assert shown['content'] == NOTHING_CONNECTED


@pytest.mark.parametrize(
    'content',
    [
        b'{"connections": [{"id": "vault", "name": "Vault", "state": "off"}]}',
        b'{"connections": []}',
        b'not json',
        b'{"connections": "none"}',
        b'{"connections": null}',
        b'{"connections": [{"id": "vault", "state": "on"}, 7]}',
    ],
)
def test_with_nothing_on_or_an_answer_it_cannot_read_it_points_to_connections(
    marcel_with_a_kit: AppDriver, listing: Listing, content: bytes
) -> None:
    listing.content = content

    _introduce(marcel_with_a_kit)

    [shown] = _messages(marcel_with_a_kit)
    assert shown['content'] == NOTHING_CONNECTED


def test_a_service_that_does_not_answer_still_gets_the_member_their_introduction(
    marcel_with_a_kit: AppDriver, listing: Listing
) -> None:
    listing.fails = httpx2.ConnectError('closed')

    assert _introduce(marcel_with_a_kit).status_code == 201
    [shown] = _messages(marcel_with_a_kit)
    assert shown['content'] == NOTHING_CONNECTED


def test_a_member_with_another_name_for_their_assistant_is_introduced_by_it(marcel: AppDriver) -> None:
    code = marcel.family.add(name='Cas', assistant=Assistant('Pip', 'warm', None))
    token = marcel.pair(f'https://marcel.test/pair#{code}')
    headers = {'Authorization': f'Bearer {token}'}

    _introduce(marcel, headers)

    [shown] = _messages(marcel, headers)
    assert str(shown['content']).startswith("Hi, I'm Pip, your own assistant.")
