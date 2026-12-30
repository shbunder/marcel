"""MAR-372: Marcel in the Dynamic Island and on the lock screen, as Apple's Live Activity, kept true while the app is
closed.

The app starts the Live Activity while it is open and gives the server the two tokens Apple gives it: one that changes
the activity running now, one that starts a new one. The server then says by push what Marcel does: working, once a turn
runs longer than a moment; "?" or "!" when the turn ends waiting for the member; free otherwise. What it says is never
what a question is about: the lock screen can be read by anyone near the phone."""

import asyncio
import json
import os
from pathlib import Path

import httpx2
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.models.test import TestModel

from marcel_agent.at_the_limit import GO_ON
from marcel_agent.family import Member, Phone
from marcel_agent.island import (
    ACTIVITY_LASTS,
    Island,
    IslandTokens,
    Shown,
    Tokens,
    doing_after,
)
from marcel_agent.members import pairing_link
from marcel_agent.push import ApplePush, Outcome
from tests.support.app_driver import ADDRESS, AppDriver

ANN = {'Authorization': 'Bearer ann-app-token'}
UPDATE = 'b2' * 32
START = 'c3' * 32


def _give(marcel: AppDriver, member: str = 'ann', *, app_token: str | None = None, **tokens: object) -> int:
    body = {'sandbox': True, **tokens}
    token = app_token or f'{member}-app-token'
    response = marcel.client.put('/island', json=body, headers={'Authorization': f'Bearer {token}'})
    return response.status_code


def _doing(marcel: AppDriver) -> list[tuple[str, str, str]]:
    """What the island was told, in order: the token, the event, and what Marcel does."""
    return [(token, aps['event'], aps['content-state']['doing']) for token, aps in marcel.apple.island]


# MARK: What the island shows, through the app's endpoint


def test_a_turn_that_runs_longer_than_a_moment_shows_working_then_free(marcel: AppDriver) -> None:
    assert _give(marcel, update=UPDATE, start=START) == 204

    marcel.say_and_lose_the_connection('ann', 'Plan my week', marcel_finishes=False)
    marcel.let_the_server_wait(marcel.island.moment + 1)
    marcel.settle()
    assert _doing(marcel) == [(UPDATE, 'update', 'working')]

    marcel.let_marcel_finish()
    marcel.wait_for_the_reply('ann')
    marcel.settle()

    assert _doing(marcel) == [(UPDATE, 'update', 'working'), (UPDATE, 'update', 'free')]
    # Neither needs the member at once: Apple delivers them when it suits the phone, outside its budget.
    assert marcel.apple.urgent == [False, False]


def test_a_short_turn_is_never_shown_as_working(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE)

    marcel.say('ann', 'Hello')
    marcel.settle()

    assert _doing(marcel) == [(UPDATE, 'update', 'free')]


def test_the_island_carries_the_members_own_name_and_avatar_and_nothing_of_the_conversation(
    marcel: AppDriver,
) -> None:
    assert marcel.client.patch('/assistant', json={'name': 'Juno', 'avatar': 'frog'}, headers=ANN).status_code == 200
    _give(marcel, update=UPDATE)

    marcel.say('ann', 'Mail the plumber about the leak')
    marcel.settle()

    [(_, aps)] = marcel.apple.island
    assert aps['content-state'] == {'name': 'Juno', 'avatar': 'frog', 'doing': 'free'}
    assert 'plumber' not in json.dumps(aps)


def test_a_turn_that_waits_for_the_members_yes_shows_the_sign_until_it_is_answered_on_any_phone(
    marcel: AppDriver,
) -> None:
    _give(marcel, update=UPDATE)

    question = marcel.ask_marcel_to_send_a_mail('ann')
    marcel.settle()
    assert _doing(marcel)[-1] == (UPDATE, 'update', 'needs')
    assert marcel.apple.urgent[-1] is True, 'what needs the member goes at once'

    # Answered on any phone, this one's island is told: the server, not the phone, says it is over.
    marcel.answer('ann', question, approve=True)
    marcel.settle()
    assert _doing(marcel)[-1] == (UPDATE, 'update', 'free')


def test_a_question_whether_to_go_on_shows_the_question_mark() -> None:
    asks = ToolCallPart(GO_ON)
    yes = ToolCallPart('send_mail', {'to': 'the plumber'})
    phone = ToolCallPart('phone_location')

    assert doing_after(None) == 'free'
    assert doing_after([asks]) == 'asks'
    assert doing_after([yes]) == 'needs'
    assert doing_after([phone]) == 'needs'
    # One sign at a time: the question goes first, as on the avatar.
    assert doing_after([yes, asks]) == 'asks'


def test_a_turn_that_needs_the_phone_shows_that_marcel_needs_the_member(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE)

    with marcel.agent.override(model=TestModel(call_tools=['phone_location'])):
        response = marcel.post_turn('Where am I?', token='ann-app-token')
    assert response.status_code == 200
    marcel.settle()

    assert _doing(marcel)[-1] == (UPDATE, 'update', 'needs')


def test_a_side_chat_leaves_the_island_alone(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE)

    marcel.say_on_the_side('ann', marcel.start_side_chat('ann'), 'Quick question')
    marcel.settle()

    assert marcel.apple.island == []


def test_a_phone_that_gave_no_tokens_is_told_nothing(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    marcel.settle()

    assert marcel.apple.island == []


def test_each_phone_of_the_member_is_told_and_another_members_is_not(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE)
    ipad = marcel.pair(pairing_link(ADDRESS, marcel.family.another_phone('ann')))
    _give(marcel, app_token=ipad, update='d4' * 32)
    _give(marcel, 'ben', update='e5' * 32)

    marcel.say('ann', 'Hello')
    marcel.settle()

    assert sorted(token for token, _, _ in _doing(marcel)) == sorted([UPDATE, 'd4' * 32])


# MARK: After Apple's eight hours, and the tokens


def test_after_eight_hours_marcel_starts_a_new_activity_when_it_needs_the_member(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE, start=START)
    marcel.island_clock.passes(ACTIVITY_LASTS + 1)

    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.settle()

    [(token, aps)] = marcel.apple.island
    assert token == START
    assert aps['event'] == 'start'
    assert aps['attributes-type'] == 'MarcelIsland'
    assert aps['attributes'] == {}
    assert aps['content-state']['doing'] == 'needs'
    # Apple wants an alert with a start. It says Marcel needs you, never what for.
    assert aps['alert'] == {'title': 'Marcel', 'body': 'Needs you.'}


def test_an_activity_is_changed_until_apples_eight_hours_are_over_and_not_after(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE, start=START)
    portal = marcel.client.portal
    assert portal is not None

    marcel.island_clock.passes(ACTIVITY_LASTS - 1)
    portal.call(marcel.island.show, _ann(marcel), 'needs')
    marcel.island_clock.passes(1)
    portal.call(marcel.island.show, _ann(marcel), 'needs')

    assert _doing(marcel) == [(UPDATE, 'update', 'needs'), (START, 'start', 'needs')]


def test_the_moment_before_the_island_shows_working_is_three_seconds() -> None:
    assert Island(IslandTokens(Path('unused.json')), None).moment == 3.0


def test_after_eight_hours_being_free_starts_nothing(marcel: AppDriver) -> None:
    """Apple shows a start on the screen; the app starts the activity itself when it opens."""
    _give(marcel, update=UPDATE, start=START)
    marcel.island_clock.passes(ACTIVITY_LASTS + 1)

    marcel.say('ann', 'Hello')
    marcel.settle()

    assert marcel.apple.island == []


def test_a_start_is_said_in_the_phones_language(marcel: AppDriver) -> None:
    response = marcel.client.put(
        '/island', json={'sandbox': True, 'start': START}, headers={**ANN, 'Accept-Language': 'nl-BE'}
    )
    assert response.status_code == 204

    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.settle()

    [(_, aps)] = marcel.apple.island
    assert aps['alert']['body'] == 'Heeft je nodig.'


def test_a_new_update_token_counts_the_eight_hours_again(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE, start=START)
    marcel.island_clock.passes(ACTIVITY_LASTS + 1)
    _give(marcel, update='f6' * 32)

    marcel.say('ann', 'Hello')
    marcel.settle()

    assert _doing(marcel) == [('f6' * 32, 'update', 'free')]


def test_tokens_given_apart_are_kept_together(marcel: AppDriver) -> None:
    _give(marcel, start=START)
    _give(marcel, update=UPDATE)

    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.settle()

    assert _doing(marcel) == [(UPDATE, 'update', 'needs')]


def test_the_switch_on_the_phone_takes_its_tokens_away(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE, start=START)

    assert marcel.client.delete('/island', headers=ANN).status_code == 204
    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.settle()

    assert marcel.apple.island == []


def test_a_phone_that_disconnects_has_its_tokens_forgotten(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE)

    assert marcel.client.delete('/phone', headers=ANN).status_code == 204

    assert IslandTokens(marcel.island.tokens.path).of(_ann(marcel)) == {}


def test_a_token_apple_says_is_gone_is_forgotten(marcel: AppDriver) -> None:
    _give(marcel, update=UPDATE, start=START)
    marcel.apple.gone.add(UPDATE)
    portal = marcel.client.portal
    assert portal is not None

    portal.call(marcel.island.show, _ann(marcel), 'free')
    portal.call(marcel.island.show, _ann(marcel), 'needs')

    # The update token went; the start token is used once something needs the member.
    assert _doing(marcel) == [(UPDATE, 'update', 'free'), (START, 'start', 'needs')]


def test_only_a_paired_phone_may_give_tokens(marcel: AppDriver) -> None:
    assert marcel.client.put('/island', json={'sandbox': True, 'update': UPDATE}).status_code == 401
    assert marcel.client.delete('/island').status_code == 401


@pytest.mark.parametrize(
    'body',
    [
        {'sandbox': True, 'update': 'not hex'},
        {'sandbox': True, 'start': 'AB' * 32},
        {'sandbox': True, 'update': 'ab'},
        {'update': UPDATE},
    ],
)
def test_a_token_that_is_not_apples_is_refused(marcel: AppDriver, body: dict[str, object]) -> None:
    assert marcel.client.put('/island', json=body, headers=ANN).status_code == 422


def _ann(marcel: AppDriver) -> Member:
    return next(member for member in marcel.family.members() if member.id == 'ann')


# MARK: The tokens, kept in the data folder


def test_the_tokens_are_kept_across_a_restart_and_closed_to_everyone_but_marcel(tmp_path: Path) -> None:
    ann = Member(id='ann', name='Ann', role='owner', phones=(Phone('1', 't1'),))
    IslandTokens(tmp_path / 'island.json').keep('ann', 't1', Tokens(UPDATE, START, sandbox=True, since=100.0))

    [kept] = IslandTokens(tmp_path / 'island.json').of(ann).values()
    assert (kept.update, kept.start, kept.sandbox, kept.since) == (UPDATE, START, True, 100.0)
    assert os.stat(tmp_path / 'island.json').st_mode & 0o777 == 0o600


def test_a_phone_paired_again_by_someone_else_keeps_nothing_of_the_one_before(tmp_path: Path) -> None:
    tokens = IslandTokens(tmp_path / 'island.json')
    tokens.keep('ann', 't1', Tokens(UPDATE, START, sandbox=True, since=0.0))
    tokens.keep('ben', 't1', Tokens(None, None, sandbox=False, since=5.0))

    [kept] = tokens.of(Member(id='ben', name='Ben', role='member', phones=(Phone('1', 't1'),))).values()
    assert (kept.update, kept.start, kept.sandbox) == (None, None, False)


def test_a_start_token_apple_says_is_gone_is_forgotten_and_the_update_token_kept(tmp_path: Path) -> None:
    tokens = IslandTokens(tmp_path / 'island.json')
    tokens.keep('ann', 't1', Tokens(UPDATE, START, sandbox=True, since=0.0))

    tokens.drop('t1', START)
    tokens.drop('t2', START)

    [kept] = tokens.of(Member(id='ann', name='Ann', role='owner', phones=(Phone('1', 't1'),))).values()
    assert (kept.update, kept.start) == (UPDATE, None)


def test_a_phone_cut_off_since_it_gave_its_tokens_is_told_nothing(tmp_path: Path) -> None:
    tokens = IslandTokens(tmp_path / 'island.json')
    tokens.keep('ann', 't1', Tokens(UPDATE, None, sandbox=True, since=0.0))

    assert tokens.of(Member(id='ann', name='Ann', role='owner', phones=())) == {}
    assert tokens.of(Member(id='bob', name='Bob', role='member', phones=(Phone('1', 't1'),))) == {}


def test_without_apples_key_the_island_is_told_nothing_and_the_tokens_are_kept(tmp_path: Path) -> None:
    tokens = IslandTokens(tmp_path / 'island.json')
    tokens.keep('ann', 't1', Tokens(UPDATE, None, sandbox=True, since=0.0))
    ann = Member(id='ann', name='Ann', role='owner', phones=(Phone('1', 't1'),))

    asyncio.run(Island(tokens, None, clock=lambda: 1.0).show(ann, 'needs'))

    assert tokens.of(ann)


# MARK: Apple's push service, for a Live Activity


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


def _apple(answer: httpx2.Response, seen: list[httpx2.Request]) -> ApplePush:
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return answer

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    return ApplePush(key_pem=pem, key_id='KEY1234567', team_id='TEAM123456', topic='org.example.marcel', client=client)


@pytest.mark.anyio
async def test_an_update_goes_to_the_activitys_token_as_a_live_activity_push() -> None:
    seen: list[httpx2.Request] = []
    apple = _apple(httpx2.Response(200), seen)
    aps: dict[str, object] = {
        'timestamp': 1,
        'event': 'update',
        'content-state': {'name': 'Marcel', 'avatar': None, 'doing': 'free'},
    }

    assert await apple.send_island(UPDATE, sandbox=True, aps=aps, urgent=False) is Outcome.SENT

    [request] = seen
    assert str(request.url) == f'https://api.sandbox.push.apple.com/3/device/{UPDATE}'
    assert request.headers['apns-push-type'] == 'liveactivity'
    assert request.headers['apns-topic'] == 'org.example.marcel.push-type.liveactivity'
    # Low: it counts against no budget of Apple's, and nothing about it needs the member at once.
    assert request.headers['apns-priority'] == '5'
    assert json.loads(request.content) == {'aps': aps}
    assert request.headers['authorization'].startswith('bearer ')


@pytest.mark.anyio
async def test_what_needs_the_member_goes_at_once_and_to_apples_main_address_for_an_app_store_build() -> None:
    seen: list[httpx2.Request] = []
    apple = _apple(httpx2.Response(200), seen)

    await apple.send_island(UPDATE, sandbox=False, aps={'event': 'update'}, urgent=True)

    [request] = seen
    assert request.url.host == 'api.push.apple.com'
    assert request.headers['apns-priority'] == '10'


@pytest.mark.anyio
async def test_an_island_token_apple_no_longer_knows_is_gone_and_a_refusal_failed() -> None:
    gone = _apple(httpx2.Response(410, json={'reason': 'Unregistered'}), [])
    refused = _apple(httpx2.Response(400, json={'reason': 'BadTopic'}), [])

    assert await gone.send_island(UPDATE, sandbox=True, aps={}, urgent=False) is Outcome.GONE
    assert await refused.send_island(UPDATE, sandbox=True, aps={}, urgent=False) is Outcome.FAILED


def test_what_the_island_is_told_is_dated_so_an_older_push_never_wins() -> None:
    shown = Shown(name='Juno', avatar=None, doing='working')

    assert shown.content_state() == {'name': 'Juno', 'avatar': None, 'doing': 'working'}


def _ann_tokens(tmp_path: Path) -> tuple[IslandTokens, Member]:
    tokens = IslandTokens(tmp_path / 'island.json')
    tokens.keep('ann', 't1', Tokens(UPDATE, None, sandbox=True, since=0.0))
    return tokens, Member(id='ann', name='Ann', role='owner', phones=(Phone('1', 't1'),))


def test_each_push_carries_the_time_it_was_sent(tmp_path: Path) -> None:
    tokens, ann = _ann_tokens(tmp_path)
    sent: list[dict[str, object]] = []

    class Apple:
        async def send_island(self, token: str, *, sandbox: bool, aps: dict[str, object], urgent: bool) -> Outcome:
            sent.append(aps)
            return Outcome.SENT

    asyncio.run(Island(tokens, Apple(), clock=lambda: 1234.5).show(ann, 'working'))

    assert sent[0]['timestamp'] == 1234
