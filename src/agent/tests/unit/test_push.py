"""PUSH-1 and PUSH-2: a notification on the member's phone when Marcel's reply ends while nobody is watching."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.members import pairing_link
from marcel_agent.push import ApplePush, PushAddress, PushAddresses
from tests.support.app_driver import ADDRESS, AppDriver, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}
ANNS_PHONE = 'a1' * 32
SANDBOX = PushAddress(ANNS_PHONE, sandbox=True)


def _give_address(marcel: AppDriver, member: str, address: str = ANNS_PHONE, *, sandbox: bool = True) -> int:
    response = marcel.client.put(
        '/push', json={'address': address, 'sandbox': sandbox}, headers={'Authorization': f'Bearer {member}-app-token'}
    )
    return response.status_code


# MARK: Through the app's endpoint


def test_a_reply_that_ends_after_the_app_hung_up_is_announced_on_the_phone(marcel: AppDriver) -> None:
    assert _give_address(marcel, 'ann') == 204

    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')
    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]

    # The app is opened again before Marcel is done: it watches the end itself, so nothing is announced.
    marcel.say_and_lose_the_connection('ann', 'And next week?', marcel_finishes=False)
    with marcel.client.stream('GET', '/agent', headers={'Authorization': 'Bearer ann-app-token'}) as again:
        marcel.let_marcel_finish()
        again.read()
    marcel.wait_for_the_reply('ann')
    assert len(marcel.pushed) == 1

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]


def test_a_reply_the_app_watched_to_its_end_is_not_announced(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')

    marcel.say('ann', 'Hello')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == []


def test_a_member_whose_phone_gave_no_address_gets_nothing(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == []


def test_the_announcement_carries_the_members_own_name_for_their_assistant(marcel: AppDriver) -> None:
    marcel.family.change('ann', assistant_name='Pip')
    _give_address(marcel, 'ann')

    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')

    assert [title for _, title, _ in marcel.pushed] == ['Pip']


def test_a_phone_cut_off_since_it_gave_its_address_is_not_told(marcel: AppDriver) -> None:
    """A lost phone is relinked: the address it gave must not hear of the member's replies any more."""
    _give_address(marcel, 'ann')
    new_phone = marcel.pair(pairing_link(ADDRESS, marcel.family.relink('ann')))

    marcel.say_and_lose_the_connection('ann', 'Plan my week', token=new_phone)
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == []


def test_an_address_apple_no_longer_knows_is_forgotten(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    marcel.apple_forgets(ANNS_PHONE)

    for text in ('One', 'Two'):
        marcel.say_and_lose_the_connection('ann', text)
        marcel.wait_for_the_reply('ann')

    # Asked once; then Apple said the address was gone, so the second reply asks nothing.
    assert len(marcel.pushed) == 1


@pytest.mark.parametrize(
    'body',
    [
        {'address': 'not hex at all', 'sandbox': True},
        {'address': 'ab' * 8, 'sandbox': True},
        {'address': 'ab' * 201, 'sandbox': True},
        {'address': ANNS_PHONE},
    ],
)
def test_an_address_that_is_not_a_push_address_is_refused(marcel: AppDriver, body: dict[str, object]) -> None:
    response = marcel.client.put('/push', json=body, headers={'Authorization': 'Bearer ann-app-token'})

    assert response.status_code == 422


def test_only_a_paired_phone_may_give_an_address(marcel: AppDriver) -> None:
    response = marcel.client.put('/push', json={'address': ANNS_PHONE, 'sandbox': True})

    assert response.status_code == 401


# MARK: A turn that waits for the member (PUSH-2)


def _hang_up_while_marcel_turns_to(marcel: AppDriver, tool: str) -> None:
    """Ann asks, closes the app at Marcel's first words, and Marcel's reply then ends calling `tool`."""
    portal = marcel.client.portal
    assert portal is not None
    may_go_on = portal.call(asyncio.Event)
    calls = 0

    async def turns_to_the_tool(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        nonlocal calls
        calls += 1
        if calls > 1:
            yield 'Sent.'
            return
        yield 'Let me see. '
        await may_go_on.wait()
        yield {0: DeltaToolCall(name=tool, json_args='{"to": "the plumber"}' if tool == 'send_mail' else '{}')}

    with marcel.agent.override(model=FunctionModel(stream_function=turns_to_the_tool)):
        with marcel.client.stream('POST', '/agent', json=turn_body('Where am I?'), headers=ANN) as response:
            for piece in response.iter_text():
                if 'TEXT_MESSAGE_CONTENT' in piece:
                    break
        portal.call(may_go_on.set)
        marcel.wait_for_the_reply('ann')


def test_a_reply_that_needs_the_phone_while_the_app_is_closed_says_to_open_it(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')

    _hang_up_while_marcel_turns_to(marcel, 'phone_location')

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Open Marcel to go on.')]


def test_a_reply_that_needs_the_members_yes_while_the_app_is_closed_says_to_open_it(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')

    _hang_up_while_marcel_turns_to(marcel, 'send_mail')

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Open Marcel to go on.')]


# MARK: The addresses, kept in the data folder


def test_an_address_is_kept_across_a_restart_with_the_phone_it_came_from(tmp_path: Path) -> None:
    PushAddresses(tmp_path / 'push.json').keep('ann', SANDBOX, token_sha256='t1')

    assert PushAddresses(tmp_path / 'push.json').of('ann', token_sha256='t1') == SANDBOX
    assert PushAddresses(tmp_path / 'push.json').of('ann', token_sha256='t2') is None
    assert PushAddresses(tmp_path / 'push.json').of('bob', token_sha256='t1') is None


def test_the_addresses_are_closed_to_everyone_but_marcel(tmp_path: Path) -> None:
    # They say which phone belongs to which member, so other accounts on the server may not read them.
    path = tmp_path / 'push.json'
    path.write_text('{}')
    path.chmod(0o644)
    addresses = PushAddresses(path)

    addresses.keep('ann', SANDBOX, token_sha256='t1')
    assert path.stat().st_mode & 0o777 == 0o600
    path.chmod(0o644)
    addresses.forget('ann', SANDBOX)
    assert path.stat().st_mode & 0o777 == 0o600
    assert addresses.of('ann', token_sha256='t1') is None


def test_forgetting_an_address_leaves_a_newer_one_alone(tmp_path: Path) -> None:
    addresses = PushAddresses(tmp_path / 'push.json')
    newer = PushAddress('b2' * 32, sandbox=False)
    addresses.keep('ann', newer, token_sha256='t1')

    addresses.forget('ann', SANDBOX)
    assert addresses.of('ann', token_sha256='t1') == newer

    addresses.forget('ann', newer)
    assert addresses.of('ann', token_sha256='t1') is None


# MARK: Apple's push service


@pytest.fixture
def key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _apple(key: ec.EllipticCurvePrivateKey, answer: httpx2.Response, seen: list[httpx2.Request], now: list[float]):
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return answer

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    return ApplePush(
        key_pem=pem,
        key_id='KEY1234567',
        team_id='TEAM123456',
        topic='org.example.marcel',
        client=client,
        clock=lambda: now[0],
    )


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


@pytest.mark.anyio
async def test_a_notification_is_sent_to_the_phones_address_signed_with_the_familys_key(
    key: ec.EllipticCurvePrivateKey,
) -> None:
    seen: list[httpx2.Request] = []
    apple = _apple(key, httpx2.Response(200), seen, [1_790_000_000.0])

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is True

    [request] = seen
    assert str(request.url) == f'https://api.sandbox.push.apple.com/3/device/{ANNS_PHONE}'
    assert request.headers['apns-topic'] == 'org.example.marcel'
    # HTTP/2, which Apple's service speaks, carries header names in small letters only.
    assert {name for name, _ in request.headers.raw} >= {b'authorization', b'apns-topic', b'apns-push-type'}
    assert request.headers['apns-push-type'] == 'alert'
    assert json.loads(request.content) == {
        'aps': {'alert': {'title': 'Marcel', 'body': 'Answered your message.'}, 'sound': 'default'}
    }
    scheme, token = request.headers['authorization'].split(' ')
    assert scheme == 'bearer'
    assert jwt.get_unverified_header(token) == {'alg': 'ES256', 'kid': 'KEY1234567', 'typ': 'JWT'}
    assert jwt.decode(token, key.public_key(), algorithms=['ES256']) == {'iss': 'TEAM123456', 'iat': 1_790_000_000}


@pytest.mark.anyio
async def test_a_notification_apple_takes_is_logged_without_the_address(
    key: ec.EllipticCurvePrivateKey, caplog: pytest.LogCaptureFixture
) -> None:
    # Without this line the server log cannot tell a notification sent from one never tried.
    caplog.set_level(logging.INFO, logger='marcel_agent.push')
    apple = _apple(key, httpx2.Response(200), [], [1_790_000_000.0])

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is True
    assert await apple.send(PushAddress('c3' * 32, sandbox=False), title='Marcel', body='Answered your message.')
    assert [(r.levelname, r.getMessage()) for r in caplog.records if r.name == 'marcel_agent.push'] == [
        ('INFO', "Apple took a notification for Apple's test service"),
        ('INFO', 'Apple took a notification'),
    ]


@pytest.mark.anyio
async def test_a_phone_built_for_the_app_store_is_reached_at_apples_main_address(
    key: ec.EllipticCurvePrivateKey,
) -> None:
    seen: list[httpx2.Request] = []
    apple = _apple(key, httpx2.Response(200), seen, [1_790_000_000.0])

    await apple.send(PushAddress(ANNS_PHONE, sandbox=False), title='Marcel', body='Answered your message.')

    assert seen[0].url.host == 'api.push.apple.com'


@pytest.mark.anyio
async def test_the_signature_is_used_again_for_forty_minutes_then_made_anew(key: ec.EllipticCurvePrivateKey) -> None:
    """Apple refuses a key that signs anew more often than every 20 minutes, and a signature older than an hour."""
    seen: list[httpx2.Request] = []
    now = [1_790_000_000.0]
    apple = _apple(key, httpx2.Response(200), seen, now)

    for later in (0, 40 * 60 - 1, 40 * 60):
        now[0] = 1_790_000_000.0 + later
        await apple.send(SANDBOX, title='Marcel', body='Answered your message.')

    tokens = [request.headers['authorization'] for request in seen]
    assert tokens[0] == tokens[1] != tokens[2]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('answer', 'still_known'),
    [
        (httpx2.Response(410, json={'reason': 'Unregistered'}), False),
        (httpx2.Response(400, json={'reason': 'BadDeviceToken'}), False),
        (httpx2.Response(400, json={'reason': 'BadTopic'}), True),
        (httpx2.Response(403, json={'reason': 'InvalidProviderToken'}), True),
        (httpx2.Response(500), True),
        (httpx2.Response(410, text='Gone, but not in words Apple uses'), True),
        (httpx2.Response(410, json={}), True),
    ],
)
async def test_only_an_address_apple_says_is_gone_counts_as_gone(
    key: ec.EllipticCurvePrivateKey, answer: httpx2.Response, still_known: bool, caplog: pytest.LogCaptureFixture
) -> None:
    apple = _apple(key, answer, [], [1_790_000_000.0])

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is still_known
    # Something wrong on the family's side (key, topic) or Apple's is logged, with Apple's reason.
    logged = [record.getMessage() for record in caplog.records if record.name == 'marcel_agent.push']
    assert logged == ([] if not still_known else [f'Apple refused a notification: {answer.status_code} {answer.text}'])


@pytest.mark.anyio
async def test_apple_out_of_reach_is_logged_and_the_address_kept(
    key: ec.EllipticCurvePrivateKey, caplog: pytest.LogCaptureFixture
) -> None:
    def unreachable(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError('no route')

    apple = _apple(key, httpx2.Response(200), [], [1_790_000_000.0])
    apple.client = httpx2.AsyncClient(transport=httpx2.MockTransport(unreachable))

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is True
    assert [r.getMessage() for r in caplog.records if r.name == 'marcel_agent.push'] == [
        "Apple's push service could not be reached: no route"
    ]
