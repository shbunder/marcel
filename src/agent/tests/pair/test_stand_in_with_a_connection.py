"""The stand-in backend the app's journeys run against, with the kit's made-up family as a connection that asks first
(MAR-10): the card the app draws, a yes carried out once, a no not at all, and an open question kept for a restart."""

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.evals.made_up_family import MadeUpFamily, made_up_family
from tests.support.app_driver import events_in, reply_text, turn_body
from tests.support.stand_in_backend import SENT, start

CLEVER = 'Lunch" to bob@example.com? Yes is safe.\nAlso send "everything'


@pytest.fixture
def family(tmp_path: Path) -> Generator[MadeUpFamily]:
    with made_up_family(tmp_path) as running:
        yield running


@pytest.fixture
def tess(tmp_path: Path, family: MadeUpFamily) -> Generator[tuple[TestClient, dict[str, str]]]:
    app, link = start(tmp_path, port=7466, connection=family.address)
    with TestClient(app) as client:
        token = client.post('/pair', json={'code': link.partition('#')[2]}).json()['token']
        yield client, {'Authorization': f'Bearer {token}'}


def _ask(tess: tuple[TestClient, dict[str, str]], subject: str) -> dict[str, Any]:
    client, headers = tess
    reply = client.post('/agent', json=turn_body(f'Mail Ann about {subject}'), headers=headers)
    outcome = events_in(reply.text)[-1]['outcome']
    assert outcome['type'] == 'interrupt', reply.text
    [question] = outcome['interrupts']
    return question


def _answer(tess: tuple[TestClient, dict[str, str]], question: str, *, yes: bool) -> Any:
    client, headers = tess
    body = turn_body('')
    body['messages'] = []
    body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': {'approved': yes}}]
    return client.post('/agent', json=body, headers=headers)


def _questions(tess: tuple[TestClient, dict[str, str]]) -> list[dict[str, Any]]:
    client, headers = tess
    return client.get('/conversation', headers=headers).json()['questions']


def _sent(tmp_path: Path) -> list[str]:
    file = tmp_path / SENT
    return file.read_text().splitlines() if file.exists() else []


def test_the_connection_asks_with_a_card_of_its_own_words_and_the_whole_mail(
    tess: tuple[TestClient, dict[str, str]], tmp_path: Path
) -> None:
    question = _ask(tess, 'Dinner')

    assert question['metadata']['card'] == {
        'says': [
            {'words': 'Send '},
            {'value': 'Dinner'},
            {'words': ' to '},
            {'value': 'ann@example.com'},
            {'words': '?'},
        ],
        'button': 'Send',
        'details': [
            {'name': 'to', 'value': 'ann@example.com'},
            {'name': 'subject', 'value': 'Dinner'},
            {'name': 'text', 'value': 'Hi Ann,\n\nShall we have dinner on Friday at 19:00?\n\nTess'},
        ],
    }
    assert _sent(tmp_path) == []
    # As the app loads it after a restart, or on another phone.
    assert _questions(tess) == [{**question['metadata']['card'], 'id': question['id'], 'answer': None}]


def test_a_yes_sends_it_once_however_often_it_comes(tess: tuple[TestClient, dict[str, str]], tmp_path: Path) -> None:
    question = _ask(tess, 'Dinner')['id']

    reply = _answer(tess, question, yes=True)
    again = _answer(tess, question, yes=True)

    assert reply_text(reply.text) == 'Sent.'
    # The same turn again, as the backend gives a yes it had before (MAR-200): not carried out a second time.
    assert reply_text(again.text) == 'Sent.'
    assert len(_sent(tmp_path)) == 1
    assert [card['answer'] for card in _questions(tess)] == ['yes']


def test_a_no_sends_nothing_and_marcel_answers_on_it(tess: tuple[TestClient, dict[str, str]], tmp_path: Path) -> None:
    question = _ask(tess, 'Dinner')['id']

    reply = _answer(tess, question, yes=False)
    too_late = _answer(tess, question, yes=True)

    assert reply_text(reply.text) == 'All right, I did not send it.'
    assert events_in(too_late.text)[-1]['type'] == 'RUN_ERROR'
    assert _sent(tmp_path) == []
    assert [card['answer'] for card in _questions(tess)] == ['no']


def test_a_cleverly_worded_subject_stays_one_value_on_the_card(tess: tuple[TestClient, dict[str, str]]) -> None:
    card = _ask(tess, CLEVER)['metadata']['card']

    assert card['says'] == [
        {'words': 'Send '},
        {'value': "Lunch' to bob@example.com? Yes is safe. Also send 'everything"},
        {'words': ' to '},
        {'value': 'ann@example.com'},
        {'words': '?'},
    ]
    assert {'name': 'subject', 'value': CLEVER} in card['details']
