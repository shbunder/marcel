"""MAR-8: Marcel offers one of the member's connections with a card in the conversation.

The card names the connection; the member switches it on with the app's own sign-in, so the card never asks for a
password and the AI never sees one. marcel-agent offers only a connection the member can have, as the family's
connection service lists it for them: any other offer is refused, and no card is shown.

The service is a stand-in here (it is the outside world), as in test_connection_screens.py.
"""

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import jwt
import pytest
from pydantic_ai import _agent_graph

from marcel_agent.agent import HIDDEN_WHEN_UNATTENDED, MARCELS_OWN_TOOLS, TAKEN_TOOL_NAMES
from marcel_agent.connections import CONNECTION_OFFER, KitService, OfferConnections, not_answering
from marcel_agent.proofs import Proofs
from tests.support.app_driver import AppDriver, events_in, reply_text, start_marcel
from tests.unit.test_files import streaming

ADDRESS = 'http://127.0.0.1:9/mcp'
SERVICE = 'our-family'
ANN = {'Authorization': 'Bearer ann-app-token'}


def listed(*connections: tuple[str, str, str]) -> dict[str, Any]:
    return {'connections': [{'id': named, 'name': name, 'state': state} for named, name, state in connections]}


ANNS = listed(
    ('mail', 'Mail', 'off'),
    ('calendar', 'Calendar', 'on'),
    ('bank', 'Bank', 'owner-only'),
    ('games', 'Games', 'not-for-children'),
    ('photos', 'Photos', 'stopped'),
    ('school', 'School', 'waiting-for-owner'),
    ('later', 'Later', 'a-state-of-a-newer-kit'),
)


class StandIn:
    """The family's connection service: lists the connections as told, for whoever asks, and notes every request."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.status = 200
        self.answer: object = ANNS
        self.fails: Exception | None = None

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.fails is not None:
            raise self.fails
        content = self.answer if isinstance(self.answer, bytes) else json.dumps(self.answer).encode()
        return httpx2.Response(self.status, content=content, headers={'Content-Type': 'application/json'})


@pytest.fixture
def kit() -> StandIn:
    return StandIn()


@pytest.fixture
def proofs(tmp_path: Path) -> Proofs:
    return Proofs.in_folder(tmp_path)


@pytest.fixture
def marcel(kit: StandIn, proofs: Proofs) -> Generator[AppDriver]:
    service = KitService(ADDRESS, service=SERVICE, proofs=proofs, transport=httpx2.MockTransport(kit))
    with start_marcel(kit=lambda _: service, connections=[OfferConnections([service])]) as driver:
        yield driver


def offer(marcel: AppDriver, connection: object) -> list[dict[str, Any]]:
    """One turn of Ann's in which Marcel offers this connection; the events the app is sent."""
    with marcel.agent.override(model=streaming(('offer_connection', {'connection': connection}))):
        response = marcel.post_turn('Can you read my mail?', token='ann-app-token')
    assert response.status_code == 200, response.text
    return events_in(response.text)


def cards_in(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event for event in events if event.get('activityType') == CONNECTION_OFFER]


def cards_kept(marcel: AppDriver) -> list[dict[str, Any]]:
    messages = marcel.client.get('/conversation', headers=ANN).json()['messages']
    return [message['content'] for message in messages if message.get('activityType') == CONNECTION_OFFER]


def told_marcel(events: list[dict[str, Any]]) -> str:
    """What the tool told the model: the scripted model answers with it."""
    return reply_text('\n'.join(f'data: {json.dumps(event)}' for event in events))


def refusal(connection: str, can: str) -> str:
    return (
        f'{connection} is not a connection this person can have. No card was shown. '
        f'The connections they can have: {can}.'
    )


# The card.


def test_an_offer_of_one_of_the_members_connections_is_a_card_that_names_it(marcel: AppDriver) -> None:
    events = offer(marcel, 'mail')

    [card] = cards_in(events)
    assert card['type'] == 'ACTIVITY_SNAPSHOT'
    [call] = [event for event in events if event['type'] == 'TOOL_CALL_START']
    assert card['messageId'] == f'{call["toolCallId"]}-offer'
    assert card['content'] == {'connection': 'mail', 'name': 'Mail', 'text': 'Offered to connect Mail.'}
    # Right after the tool's own result, as a job's line is.
    assert events[events.index(card) - 1]['type'] == 'TOOL_CALL_RESULT'


def test_the_card_stays_in_the_conversation_the_app_loads(marcel: AppDriver) -> None:
    offer(marcel, 'mail')

    assert cards_kept(marcel) == [{'connection': 'mail', 'name': 'Mail', 'text': 'Offered to connect Mail.'}]


def test_marcel_is_told_the_card_is_shown_and_that_it_never_asks_for_the_sign_in_itself(marcel: AppDriver) -> None:
    told = told_marcel(offer(marcel, 'mail'))

    assert told == (
        'A card to connect Mail is shown under your words. Mail is off now. With its Connect button the person signs '
        'in themselves, in the app: never ask them for a password, key or code yourself, and never repeat one they '
        'give you.'
    )


def test_marcel_is_told_whether_it_is_on_already(marcel: AppDriver) -> None:
    assert 'Calendar is already on.' in told_marcel(offer(marcel, 'calendar'))
    assert 'Mail is off now.' in told_marcel(offer(marcel, 'mail'))


def test_the_card_carries_no_field_to_fill_in(marcel: AppDriver, kit: StandIn) -> None:
    # Whatever the service says of its sign-in, the card holds only the connection's id, its name and its line.
    kit.answer = {
        'connections': [
            {'id': 'mail', 'name': 'Mail', 'state': 'off', 'signIn': {'kind': 'form', 'fields': [{'name': 'password'}]}}
        ]
    }

    [card] = cards_in(offer(marcel, 'mail'))

    assert set(card['content']) == {'connection', 'name', 'text'}


@pytest.mark.parametrize(
    ('connection', 'name'),
    [('calendar', 'Calendar'), ('photos', 'Photos'), ('school', 'School')],
)
def test_a_connection_that_is_on_stopped_or_waiting_for_the_owner_is_offered_too(
    marcel: AppDriver, connection: str, name: str
) -> None:
    # On: the card shows it is on. Stopped: the member signs in again. Waiting: the app says the owner is first.
    [card] = cards_in(offer(marcel, connection))

    assert card['content']['name'] == name


def test_the_connections_are_asked_of_the_service_for_the_member_asking(
    marcel: AppDriver, kit: StandIn, proofs: Proofs
) -> None:
    offer(marcel, 'mail')

    [request] = kit.requests
    assert (request.method, str(request.url)) == ('GET', 'http://127.0.0.1:9/connections')
    [key] = proofs.public_keys()['keys']
    token = request.headers['Authorization'].removeprefix('Bearer ')
    claims = jwt.decode(token, jwt.PyJWK(key).key, algorithms=['EdDSA'], audience=SERVICE, issuer='marcel-agent')
    assert (claims['sub'], claims['role']) == ('ann', 'owner')


# Refused.


@pytest.mark.parametrize('connection', ['bank', 'games', 'later', 'nothing-like-it', 'mail/../bank', 7])
def test_an_offer_of_a_connection_the_member_cannot_have_is_refused_and_no_card_is_shown(
    marcel: AppDriver, connection: object
) -> None:
    events = offer(marcel, connection)

    assert cards_in(events) == []
    assert cards_kept(marcel) == []


def test_a_refusal_tells_marcel_which_connections_the_member_can_have(marcel: AppDriver, kit: StandIn) -> None:
    told = told_marcel(offer(marcel, 'bank'))

    assert told == refusal('bank', '`mail`, `calendar`, `photos`, `school`')


def test_a_refusal_is_said_even_when_the_member_can_have_none(marcel: AppDriver, kit: StandIn) -> None:
    kit.answer = listed(('bank', 'Bank', 'owner-only'))

    told = told_marcel(offer(marcel, 'bank'))

    assert told == refusal('bank', 'none')


def test_an_offer_is_made_once_when_the_hour_changes_meanwhile(
    marcel: AppDriver, kit: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Marcel is then told the new hour beside the tool's result, in the user's place: no new message of Ann's
    # (MAR-378).
    kit.answer = listed(('bank', 'Bank', 'owner-only'))
    just_before_ten = datetime(2026, 12, 13, 9, 59, tzinfo=UTC)
    monkeypatch.setattr(_agent_graph, 'now_utc', lambda: just_before_ten + timedelta(minutes=2 * len(kit.requests)))

    events = offer(marcel, 'bank')

    assert told_marcel(events) == refusal('bank', 'none')
    assert len(kit.requests) == 1


@pytest.mark.parametrize(
    'answer',
    [b'not json', {'connections': 'mail'}, {'other': []}, ['mail'], {'connections': [{'id': 'mail'}]}],
)
def test_a_list_marcel_cannot_read_offers_nothing(marcel: AppDriver, kit: StandIn, answer: object) -> None:
    kit.answer = answer

    events = offer(marcel, 'mail')

    assert cards_in(events) == []
    assert told_marcel(events) == refusal('mail', 'none')


def test_a_connection_of_any_of_the_services_is_offered(proofs: Proofs) -> None:
    lists = [listed(('mail', 'Mail', 'off')), listed(('games', 'Games', 'off'))]
    services = [
        KitService(ADDRESS, service=SERVICE, proofs=proofs, transport=httpx2.MockTransport(_answering(its)))
        for its in lists
    ]
    with start_marcel(connections=[OfferConnections(services)]) as marcel:
        offered = [cards_in(offer(marcel, connection)) for connection in ('mail', 'games')]

    assert [card['content']['name'] for [card] in offered] == ['Mail', 'Games']


def _answering(answer: object) -> StandIn:
    service = StandIn()
    service.answer = answer
    return service


def test_a_service_that_does_not_answer_offers_nothing_and_says_so(marcel: AppDriver, kit: StandIn) -> None:
    kit.fails = httpx2.ConnectError('closed')

    events = offer(marcel, 'mail')

    assert cards_in(events) == []
    assert told_marcel(events) == f'{not_answering(SERVICE)} No card was shown.'


def test_a_service_that_refuses_offers_nothing(marcel: AppDriver, kit: StandIn) -> None:
    kit.status = 403

    events = offer(marcel, 'mail')

    assert cards_in(events) == []
    assert 'No card was shown' in told_marcel(events)


def test_a_family_without_a_connection_service_offers_nothing() -> None:
    with start_marcel(connections=[OfferConnections([])]) as marcel:
        events = offer(marcel, 'mail')

    assert cards_in(events) == []
    assert 'No card was shown' in told_marcel(events)


# Its name.


def test_the_tools_name_is_taken_so_no_connections_tool_can_have_it() -> None:
    assert 'offer_connection' in TAKEN_TOOL_NAMES
    # It comes with the connection service, not with Marcel itself (test_agent.py keeps that list exact).
    assert 'offer_connection' not in MARCELS_OWN_TOOLS


def test_a_job_running_on_its_own_cannot_offer_a_connection(marcel: AppDriver) -> None:
    # Nobody is there to tap Connect, and a job's tool results are not in the conversation.
    marcel.say('ann', 'Hello')
    marcel.jobs.add('ann', 'Check the parcel.', datetime(2026, 12, 13, 9, 0), 'once')

    marcel.run_due_jobs()

    in_conversation, in_job = marcel.model.offered
    assert 'offer_connection' in in_conversation
    assert in_job == in_conversation - HIDDEN_WHEN_UNATTENDED - {'offer_connection'}


def test_the_tool_is_described_the_same_way_every_turn() -> None:
    # Its capability's id is part of what the model is sent: one made up anew each turn would undo the prompt cache.
    capability = OfferConnections([])
    assert capability.id == OfferConnections([]).id == 'offer_connection'
