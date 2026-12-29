"""PUSH-1, PUSH-2 and PUSH-3: a notification on the member's phone when Marcel's reply ends while nobody is watching.

The app says when it has shown a reply's end (PUSH-3). A reply it does not confirm within a few seconds is announced:
the connection alone cannot tell, as a phone that vanishes without closing still seems to read to the end."""

import asyncio
import json
import logging
import socket
import threading
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path

import httpx2
import jwt
import pytest
import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.family import Member, Phone, hash_token
from marcel_agent.members import pairing_link
from marcel_agent.push import ApplePush, Outcome, Push, PushAddress, PushAddresses
from tests.support.app_driver import ADDRESS, PATIENCE, AppDriver, start_marcel, turn_body
from tests.support.held_port import hold_a_port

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

    # The app is opened again before Marcel is done: it shows the end itself and says so, so nothing is announced.
    marcel.say_and_lose_the_connection('ann', 'And next week?', marcel_finishes=False)
    with marcel.client.stream('GET', '/agent', headers={'Authorization': 'Bearer ann-app-token'}) as again:
        marcel.let_marcel_finish()
        marcel.saw('ann', again.read().decode())
    marcel.wait_for_the_reply('ann')
    assert len(marcel.pushed) == 1

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]


def test_a_reply_the_app_watched_to_its_end_is_not_announced(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')

    marcel.say('ann', 'Hello')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == []


def test_a_reply_read_to_its_end_but_never_shown_is_announced(marcel: AppDriver) -> None:
    """A phone that loses coverage or is killed mid-reply does not close the connection: the server seems to be
    heard to the end. Only the app's own word counts."""
    _give_address(marcel, 'ann')

    marcel.post_turn('Plan my week', token='ann-app-token')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]


def test_a_new_message_from_the_app_counts_as_having_seen_the_reply_before_it(marcel: AppDriver) -> None:
    """Also how the turn that asked the phone a question is seen: the app's answer is the next turn."""
    _give_address(marcel, 'ann')
    marcel.post_turn('Where am I?', token='ann-app-token')
    asked = marcel.server.state.turns.latest('ann')

    marcel.say('ann', 'And the weather?')
    marcel.wait_for(asked)
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == []


def test_a_run_id_written_the_other_way_the_standard_allows_is_read_too(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    body = turn_body('Hello')
    body['run_id'] = body.pop('runId')

    response = marcel.client.post('/agent', json=body, headers=ANN)
    seen = marcel.client.post('/agent/seen', json={'runId': body['run_id']}, headers=ANN)
    marcel.wait_for_the_reply('ann')

    assert (response.status_code, seen.status_code) == (200, 204)
    assert marcel.pushed == []


def test_a_reply_the_app_hung_up_on_before_the_first_word_is_announced(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    marcel.model.hold()

    with marcel.client.stream('POST', '/agent', json=turn_body('Plan my week'), headers=ANN) as response:
        assert response.status_code == 200
    marcel.let_marcel_finish()
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]


def test_on_the_real_web_server_a_phone_that_hangs_up_before_the_first_byte_is_told() -> None:
    """The stand-in client cannot hang up between sending and the first byte back; a real socket can. The web server
    runs its own event loop, out of the test's reach, so there the app has no time at all to say it showed the reply."""
    with start_marcel(seen_within=0) as marcel:
        _hang_up_before_the_first_byte(marcel)


def _hang_up_before_the_first_byte(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    held = hold_a_port()
    port = held.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(marcel.server, log_level='warning', lifespan='off'))
    # The web server closes the socket when it stops.
    running = threading.Thread(target=server.run, kwargs={'sockets': [held]}, daemon=True)
    running.start()
    try:
        # Only a guard against a hang: a busy machine may take long to start a web server (MAR-301).
        deadline = time.monotonic() + PATIENCE
        while not server.started:
            assert time.monotonic() < deadline, 'the web server did not start'
            time.sleep(0.02)
        body = json.dumps(turn_body('Plan my week')).encode()
        with socket.create_connection(('127.0.0.1', port)) as phone:
            phone.sendall(
                b'POST /agent HTTP/1.1\r\nHost: marcel.test\r\nAuthorization: Bearer ann-app-token\r\n'
                b'Content-Type: application/json\r\nContent-Length: %d\r\n\r\n%s' % (len(body), body)
            )
        while not marcel.pushed:
            assert time.monotonic() < deadline, 'the reply was not announced'
            time.sleep(0.02)
    finally:
        server.should_exit = True
        running.join(timeout=10)

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]
    assert marcel.catch_up('ann') == 'Heard 1. Last: Plan my week'


def test_only_the_word_for_this_turn_from_this_member_counts(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    first = marcel.post_turn('Hello', token='ann-app-token').text
    marcel.saw('ann', first)
    marcel.wait_for_the_reply('ann')

    second = marcel.post_turn('Plan my week', token='ann-app-token').text
    marcel.saw('ann', first)
    marcel.saw('ben', second)
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]


def test_only_a_paired_phone_may_say_it_showed_a_reply(marcel: AppDriver) -> None:
    response = marcel.client.post('/agent/seen', json={'runId': 'any'})

    assert response.status_code == 401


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


# MARK: A member with more than one phone (MAR-306)

ANNS_IPAD = 'b2' * 32


def _pair_her_ipad(marcel: AppDriver) -> str:
    """Ann pairs her iPad beside her phone, and it gives its own address. Returns the iPad's app token."""
    ipad = marcel.pair(pairing_link(ADDRESS, marcel.family.another_phone('ann')))
    given = marcel.client.put(
        '/push', json={'address': ANNS_IPAD, 'sandbox': True}, headers={'Authorization': f'Bearer {ipad}'}
    )
    assert given.status_code == 204
    return ipad


def test_a_reply_shown_on_one_phone_is_announced_on_the_members_other_phone(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    _pair_her_ipad(marcel)

    marcel.say('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == [(PushAddress(ANNS_IPAD, sandbox=True), 'Marcel', 'Answered your message.')]


def test_a_reply_shown_on_every_phone_of_the_member_is_announced_on_none(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    ipad = _pair_her_ipad(marcel)

    shown = marcel.post_turn('Plan my week', token='ann-app-token').text
    marcel.saw('ann', shown)
    marcel.saw_with(ipad, shown)
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == []


def test_a_reply_shown_on_no_phone_is_announced_on_each(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    _pair_her_ipad(marcel)

    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')

    assert sorted(to.address for to, _, _ in marcel.pushed) == sorted([ANNS_PHONE, ANNS_IPAD])


def test_a_new_message_from_one_phone_counts_as_seen_on_that_phone_only(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    _pair_her_ipad(marcel)
    marcel.post_turn('Where am I?', token='ann-app-token')
    asked = marcel.server.state.turns.latest('ann')

    marcel.say('ann', 'And the weather?')
    marcel.wait_for(asked)
    marcel.wait_for_the_reply('ann')

    assert [to.address for to, _, _ in marcel.pushed] == [ANNS_IPAD, ANNS_IPAD]


def test_a_phone_the_owner_cut_off_by_name_is_told_nothing_and_her_other_phone_still_is(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    _pair_her_ipad(marcel)

    marcel.family.relink('ann', phone='2')
    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]


# MARK: A phone that disconnects itself (MAR-261)


def _disconnect(marcel: AppDriver, token: str) -> int:
    return marcel.client.delete('/phone', headers={'Authorization': f'Bearer {token}'}).status_code


def test_a_phone_that_disconnects_is_let_in_no_longer_and_told_nothing(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    _give_address(marcel, 'ben', ANNS_IPAD)

    assert _disconnect(marcel, 'ann-app-token') == 204

    assert marcel.client.get('/agent', headers=ANN).status_code == 401
    assert _disconnect(marcel, 'ann-app-token') == 401
    assert marcel.family.phones_of('ann') == frozenset()
    assert _address_of(marcel.server.state.cut_off.push.addresses, 'ann', hash_token('ann-app-token')) is None
    # Ben, another member, is untouched: still let in, and still told.
    marcel.say_and_lose_the_connection('ben', 'Plan my week')
    marcel.wait_for_the_reply('ben')
    assert marcel.pushed == [(PushAddress(ANNS_IPAD, sandbox=True), 'Marcel', 'Answered your message.')]


def test_a_phone_that_disconnects_leaves_the_members_other_phone_paired_and_told(marcel: AppDriver) -> None:
    _give_address(marcel, 'ann')
    ipad = _pair_her_ipad(marcel)

    assert _disconnect(marcel, ipad) == 204
    marcel.say_and_lose_the_connection('ann', 'Plan my week')
    marcel.wait_for_the_reply('ann')

    assert marcel.pushed == [(SANDBOX, 'Marcel', 'Answered your message.')]
    assert marcel.family.phones_of('ann') == frozenset({hash_token('ann-app-token')})


def test_only_a_paired_phone_may_disconnect(marcel: AppDriver) -> None:
    assert marcel.client.delete('/phone').status_code == 401
    assert _disconnect(marcel, 'nobodys-token') == 401
    assert marcel.family.phones_of('ann') == frozenset({hash_token('ann-app-token')})


def test_forgetting_a_phone_forgets_its_address_whatever_it_was_and_no_other(tmp_path: Path) -> None:
    addresses = PushAddresses(tmp_path / 'push.json')
    addresses.keep('ann', SANDBOX, token_sha256='t1')
    addresses.keep('ann', PushAddress(ANNS_IPAD, sandbox=False), token_sha256='t2')

    addresses.forget_phone('t1')
    addresses.forget_phone('t3')

    assert _address_of(addresses, 'ann', 't1') is None
    assert _address_of(addresses, 'ann', 't2') == PushAddress(ANNS_IPAD, sandbox=False)


def test_a_push_address_kept_before_phones_were_kept_one_by_one_still_reaches_the_phone(tmp_path: Path) -> None:
    path = tmp_path / 'push.json'
    path.write_text(json.dumps({'ann': {'address': ANNS_PHONE, 'sandbox': True, 'token_sha256': 't1'}}))

    assert PushAddresses(path).of(_member('ann', token_sha256='t1')) == {'t1': SANDBOX}
    assert PushAddresses(path).of(_member('bob', token_sha256='t1')) == {}


def test_a_push_apple_took_for_one_phone_of_two_counts_as_told(tmp_path: Path) -> None:
    sent: list[str] = []

    class HalfAway:
        async def send(self, to: PushAddress, *, title: str, body: str) -> Outcome:
            sent.append(to.address)
            return Outcome.SENT if to.address == ANNS_IPAD else Outcome.FAILED

    addresses = PushAddresses(tmp_path / 'push.json')
    addresses.keep('ann', SANDBOX, token_sha256='t1')
    addresses.keep('ann', PushAddress(ANNS_IPAD, sandbox=True), token_sha256='t2')
    ann = Member(id='ann', name='Ann', role='owner', phones=(Phone('1', 't1'), Phone('2', 't2')))

    assert asyncio.run(Push(addresses, HalfAway()).answered(ann)) is True
    assert sent == [ANNS_PHONE, ANNS_IPAD]
    assert asyncio.run(Push(addresses, HalfAway()).answered(ann, not_to={'t2'})) is False
    # A member whose phones left no address was not told either.
    assert asyncio.run(Push(addresses, HalfAway()).answered(replace(ann, phones=()))) is False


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

    assert _address_of(PushAddresses(tmp_path / 'push.json'), 'ann', 't1') == SANDBOX
    assert _address_of(PushAddresses(tmp_path / 'push.json'), 'ann', 't2') is None
    assert _address_of(PushAddresses(tmp_path / 'push.json'), 'bob', 't1') is None


def test_the_addresses_are_closed_to_everyone_but_marcel(tmp_path: Path) -> None:
    # They say which phone belongs to which member, so other accounts on the server may not read them.
    path = tmp_path / 'push.json'
    path.write_text('{}')
    path.chmod(0o644)
    addresses = PushAddresses(path)

    addresses.keep('ann', SANDBOX, token_sha256='t1')
    assert path.stat().st_mode & 0o777 == 0o600
    path.chmod(0o644)
    addresses.forget('t1', SANDBOX)
    assert path.stat().st_mode & 0o777 == 0o600
    assert _address_of(addresses, 'ann', 't1') is None


def test_forgetting_an_address_leaves_a_newer_one_alone(tmp_path: Path) -> None:
    addresses = PushAddresses(tmp_path / 'push.json')
    newer = PushAddress('b2' * 32, sandbox=False)
    addresses.keep('ann', newer, token_sha256='t1')

    addresses.forget('t1', SANDBOX)
    assert _address_of(addresses, 'ann', 't1') == newer

    addresses.forget('t1', newer)
    assert _address_of(addresses, 'ann', 't1') is None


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

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is Outcome.SENT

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

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is Outcome.SENT
    assert await apple.send(PushAddress('c3' * 32, sandbox=False), title='Marcel', body='Answered your message.') is (
        Outcome.SENT
    )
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
    ('answer', 'outcome'),
    [
        (httpx2.Response(410, json={'reason': 'Unregistered'}), Outcome.GONE),
        (httpx2.Response(400, json={'reason': 'BadDeviceToken'}), Outcome.GONE),
        (httpx2.Response(400, json={'reason': 'BadTopic'}), Outcome.FAILED),
        (httpx2.Response(403, json={'reason': 'InvalidProviderToken'}), Outcome.FAILED),
        (httpx2.Response(500), Outcome.FAILED),
        (httpx2.Response(410, text='Gone, but not in words Apple uses'), Outcome.FAILED),
        (httpx2.Response(410, json={}), Outcome.FAILED),
    ],
)
async def test_only_an_address_apple_says_is_gone_counts_as_gone(
    key: ec.EllipticCurvePrivateKey, answer: httpx2.Response, outcome: Outcome, caplog: pytest.LogCaptureFixture
) -> None:
    apple = _apple(key, answer, [], [1_790_000_000.0])

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is outcome
    # Something wrong on the family's side (key, topic) or Apple's is logged, with Apple's reason.
    logged = [record.getMessage() for record in caplog.records if record.name == 'marcel_agent.push']
    assert logged == (
        [] if outcome is Outcome.GONE else [f'Apple refused a notification: {answer.status_code} {answer.text}']
    )


@pytest.mark.anyio
async def test_apple_out_of_reach_is_logged_and_the_address_kept(
    key: ec.EllipticCurvePrivateKey, caplog: pytest.LogCaptureFixture
) -> None:
    def unreachable(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError('no route')

    apple = _apple(key, httpx2.Response(200), [], [1_790_000_000.0])
    apple.client = httpx2.AsyncClient(transport=httpx2.MockTransport(unreachable))

    assert await apple.send(SANDBOX, title='Marcel', body='Answered your message.') is Outcome.FAILED
    assert [r.getMessage() for r in caplog.records if r.name == 'marcel_agent.push'] == [
        "Apple's push service could not be reached: no route"
    ]


# MARK: What the family's push is told of what Apple did.


def _member(member_id: str, *, token_sha256: str) -> Member:
    return Member(id=member_id, name=member_id.title(), role='owner', phones=(Phone('1', token_sha256),))


def _address_of(addresses: PushAddresses, member_id: str, token_sha256: str) -> PushAddress | None:
    """The address kept for this one phone of the member, if they had only it."""
    return addresses.of(_member(member_id, token_sha256=token_sha256)).get(token_sha256)


@pytest.mark.anyio
async def test_a_push_apple_took_is_told_and_a_push_apple_could_not_reach_is_not(
    tmp_path: Path, key: ec.EllipticCurvePrivateKey
) -> None:
    addresses = PushAddresses(tmp_path / 'push.json')
    addresses.keep('ann', SANDBOX, token_sha256='t1')
    apple = _apple(key, httpx2.Response(200), [], [1_790_000_000.0])
    push = Push(addresses, apple)

    def unreachable(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError('no route')

    member = _member('ann', token_sha256='t1')
    apple.client = httpx2.AsyncClient(transport=httpx2.MockTransport(unreachable))
    assert await push.answered(member) is False
    assert _address_of(addresses, 'ann', 't1') == SANDBOX

    apple.client = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda r: httpx2.Response(200)))
    assert await push.answered(member) is True


@pytest.mark.anyio
async def test_an_address_apple_says_is_gone_is_forgotten_and_not_told(
    tmp_path: Path, key: ec.EllipticCurvePrivateKey
) -> None:
    addresses = PushAddresses(tmp_path / 'push.json')
    addresses.keep('ann', SANDBOX, token_sha256='t1')
    apple = _apple(key, httpx2.Response(410, json={'reason': 'Unregistered'}), [], [1_790_000_000.0])

    assert await Push(addresses, apple).answered(_member('ann', token_sha256='t1')) is False
    assert _address_of(addresses, 'ann', 't1') is None
