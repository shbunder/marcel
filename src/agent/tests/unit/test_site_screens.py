"""The app's screens of the sites a member keeps a password for (MAR-359), relayed by marcel-agent to the family's
connection service unread. The service is a stand-in here, as in test_connection_screens.py."""

import logging

import pytest
from pydantic_ai.messages import ModelMessagesTypeAdapter

from tests.support.app_driver import AppDriver
from tests.unit.test_connection_screens import ANN, BEN, SERVICE, StandIn, kit, marcel_with_a_kit

__all__ = ['kit', 'marcel_with_a_kit']

SET_UP = '0123456789abcdef0123456789abcdef'
SITE = 'a1b2c3d4e5f6'
PASSWORD = 'Tulp&Kaas 42!'
STEPS = [
    ('GET', '/sites'),
    ('POST', '/sites/look'),
    *(('POST', f'/sites/set-ups/{SET_UP}/{step}') for step in ('sign-in', 'name', 'code', 'done', 'cancel')),
    *(('POST', f'/sites/{SITE}/{step}') for step in ('password', 'code', 'forget')),
]


@pytest.mark.parametrize(('method', 'path'), STEPS)
def test_each_screen_is_sent_to_the_services_same_path_unchanged_with_a_proof_for_the_member(
    marcel_with_a_kit: AppDriver, kit: StandIn, method: str, path: str
) -> None:
    body = b'{"userName": "anna@example.test",  "password": "Tulp&Kaas 42!"}'
    kit.content = b'{"sites": []}'

    answer = marcel_with_a_kit.client.request(method, path, content=None if method == 'GET' else body, headers=BEN)

    assert (answer.status_code, answer.content) == (200, kit.content)
    [request] = kit.requests
    assert (request.method, str(request.url)) == (method, f'http://127.0.0.1:9{path}')
    assert request.content == (b'' if method == 'GET' else body)
    claims = kit.proof(marcel_with_a_kit.proofs)
    assert (claims['sub'], claims['role'], claims['aud']) == ('ben', 'member', SERVICE)
    assert 'ben-app-token' not in str(request.headers)


def test_a_screen_of_the_sites_is_given_two_minutes_as_adding_a_site_opens_its_pages(
    marcel_with_a_kit: AppDriver, kit: StandIn
) -> None:
    marcel_with_a_kit.client.post('/sites/look', json={'address': 'https://shop.test'}, headers=ANN)

    [request] = kit.requests
    assert request.extensions['timeout']['read'] == 120.0


@pytest.mark.parametrize('status', [200, 400, 403, 404, 422])
def test_the_services_answers_pass_through_with_their_status(
    marcel_with_a_kit: AppDriver, kit: StandIn, status: int
) -> None:
    kit.status = status
    kit.content = b'{"refused": "This password is too short or much used.", "why": "weak-password"}'

    answer = marcel_with_a_kit.client.post(f'/sites/set-ups/{SET_UP}/sign-in', json={}, headers=ANN)

    assert (answer.status_code, answer.content) == (status, kit.content)


@pytest.mark.parametrize(
    'path',
    [
        '/sites/set-ups/not-hex/sign-in',
        f'/sites/set-ups/{SET_UP}/keep-it-all',
        f'/sites/{SITE}/names',
        '/sites/SHOP/forget',
        f'/sites/{SITE}x/forget',
        '/sites/..%2Fconnections/forget',
    ],
)
def test_a_path_the_kit_would_never_give_is_not_sent_on(marcel_with_a_kit: AppDriver, kit: StandIn, path: str) -> None:
    answer = marcel_with_a_kit.client.post(path, json={}, headers=ANN)

    assert answer.status_code == 404
    assert kit.requests == []


def test_without_a_members_app_token_nothing_is_sent(marcel_with_a_kit: AppDriver, kit: StandIn) -> None:
    answer = marcel_with_a_kit.client.get('/sites')

    assert answer.status_code == 401
    assert kit.requests == []


def test_without_a_connection_service_there_are_no_sites_to_change(marcel: AppDriver) -> None:
    answer = marcel.client.post('/sites/look', json={}, headers=ANN)

    assert answer.status_code == 404


def test_a_password_typed_for_a_site_reaches_neither_the_model_the_conversation_nor_a_log(
    marcel_with_a_kit: AppDriver, kit: StandIn, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    kit.content = b'{"next": "signed-in?", "picture": ""}'
    typed = marcel_with_a_kit.client.post(
        f'/sites/set-ups/{SET_UP}/sign-in',
        json={'name': 'shop.test', 'userName': 'anna@example.test', 'password': PASSWORD},
        headers=ANN,
    )
    assert typed.status_code == 200

    assert marcel_with_a_kit.say('ann', 'Hello') == 'Heard 1. Last: Hello'

    [(_, messages)] = marcel_with_a_kit.model.sent
    seen = ModelMessagesTypeAdapter.dump_json(messages).decode()
    so_far = marcel_with_a_kit.client.get('/conversation', headers=ANN).text
    for trace in (PASSWORD, 'anna@example.test', 'shop.test'):
        assert trace not in seen + so_far + caplog.text
