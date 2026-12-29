"""A turn belongs to the server, not to the connection it was asked over."""

import asyncio
import logging
import time as computer
from collections.abc import AsyncIterator
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from marcel_agent.config import Settings
from marcel_agent.errors import as_the_app_reads_it, new_day
from marcel_agent.turns import Turn, Turns, Unheard
from tests.support.app_driver import (
    PATIENCE,
    AppDriver,
    events_in,
    move_the_loops_clock,
    nothing_else_moves,
    reply_text,
    start_marcel,
    turn_body,
)

ANN = {'Authorization': 'Bearer ann-app-token'}


def test_marcel_keeps_answering_after_the_connection_is_gone(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)
    marcel.let_marcel_finish()

    assert marcel.catch_up('ann') == 'Heard 1. Last: Hello'
    assert not marcel.model.stopped_mid_reply


def test_catching_up_replays_the_turn_exactly_as_it_was_first_sent(marcel: AppDriver) -> None:
    first = marcel.post_turn('Hello', token='ann-app-token')

    again = marcel.get_turn(token='ann-app-token')

    assert again.status_code == 200
    assert events_in(again.text) == events_in(first.text)
    assert again.headers['content-type'] == first.headers['content-type']


def test_every_event_of_a_reply_is_passed_on_in_order_the_first_time_and_again(marcel: AppDriver) -> None:
    first = marcel.post_turn('Hello', token='ann-app-token')
    again = marcel.get_turn(token='ann-app-token')

    for reply in (first, again):
        assert [event['type'] for event in events_in(reply.text)] == [
            'RUN_STARTED',
            'TEXT_MESSAGE_START',
            'TEXT_MESSAGE_CONTENT',
            'TEXT_MESSAGE_CONTENT',
            'TEXT_MESSAGE_END',
            'CUSTOM',  # the library's note that the conversation was saved
            'RUN_FINISHED',
        ]


def test_an_app_that_follows_a_running_turn_hears_first_what_the_member_asked(marcel: AppDriver) -> None:
    """The conversation has the question only once its turn is over. A second phone, or an app opened again,
    shows it from here meanwhile (MAR-103)."""
    body = turn_body('Count slowly')
    marcel.model.hold()
    with (
        marcel.client.stream('POST', '/agent', json=body, headers=ANN),
        marcel.client.stream('GET', '/agent', headers=ANN) as following,
    ):
        so_far = marcel.client.get('/conversation', headers=ANN).json()
        marcel.let_marcel_finish()
        first, *_ = events_in(following.read().decode())

    assert (so_far['messages'], so_far['running']) == ([], True)
    assert (first['type'], first['runId']) == ('RUN_STARTED', body['runId'])
    [sent] = turn_messages(body)
    [asked] = first['input']['messages']
    assert (asked['id'], asked['role'], asked['content']) == (sent['id'], 'user', 'Count slowly')


def turn_messages(body: dict[str, object]) -> list[dict[str, object]]:
    messages = body['messages']
    assert isinstance(messages, list)
    return messages


def test_the_connection_that_asked_and_one_that_reconnected_both_hear_the_whole_reply(marcel: AppDriver) -> None:
    """A phone that drops out of range is often not noticed for a while, so the app's new
    connection arrives while the old one is still attached."""
    marcel.model.hold()
    asked = marcel.client.stream('POST', '/agent', json=turn_body('Hello'), headers=ANN)
    reconnected = marcel.client.stream('GET', '/agent', headers=ANN)

    with asked as first, reconnected as second:
        marcel.let_marcel_finish()
        heard = [reply_text(first.read().decode()), reply_text(second.read().decode())]

    assert heard == ['Heard 1. Last: Hello', 'Heard 1. Last: Hello']


def test_a_reply_that_fails_halfway_ends_with_an_error_and_does_not_block_the_member(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    marcel.model.break_next_reply()

    failed = marcel.post_turn('This one fails', token='ann-app-token')

    told = events_in(failed.text)[-1]
    assert told['type'] == 'RUN_ERROR'
    assert events_in(failed.text)[0]['threadId'] == 'from-the-app', 'the reply no longer says which request it answers'
    # What went wrong inside stays in the server's log; the member is told it plainly.
    assert told['code'] == 'failed'
    assert (
        told['message']
        == "Something went wrong on Marcel's side, so this message was not answered. Try again in a moment."
    )
    assert 'the model went away' not in failed.text
    assert reply_text(failed.text) == 'Heard 2. '
    assert events_in(marcel.get_turn(token='ann-app-token').text)[-1]['type'] == 'RUN_ERROR'
    # A turn that failed is not kept in the conversation, so the next message is the second one heard.
    assert marcel.say('ann', 'Again') == 'Heard 2. Last: Again'


def test_catching_up_while_marcel_is_still_answering_waits_for_the_rest(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)

    with marcel.client.stream('GET', '/agent', headers=ANN) as response:
        pieces = response.iter_text()
        so_far = ''
        while 'TEXT_MESSAGE_CONTENT' not in so_far:
            so_far += next(pieces)
        marcel.let_marcel_finish()
        rest = ''.join(pieces)

    assert reply_text(so_far) == 'Heard 1. '
    assert reply_text(so_far + rest) == 'Heard 1. Last: Hello'
    assert '"type":"RUN_FINISHED"' in rest


def test_catching_up_shows_the_latest_turn_only(marcel: AppDriver) -> None:
    marcel.say('ann', 'One')
    marcel.say('ann', 'Two')

    assert marcel.catch_up('ann') == 'Heard 2. Last: Two'


def test_each_member_catches_up_on_their_own_turn(marcel: AppDriver) -> None:
    marcel.say('ann', 'For Ann')
    marcel.say('ben', 'For Ben')

    assert marcel.catch_up('ann') == 'Heard 1. Last: For Ann'
    assert marcel.catch_up('ben') == 'Heard 1. Last: For Ben'


def test_there_is_nothing_to_catch_up_on_before_the_first_message(marcel: AppDriver) -> None:
    marcel.say('ben', 'Only Ben has spoken')

    response = marcel.get_turn(token='ann-app-token')

    assert response.status_code == 204
    assert response.text == ''


def test_catching_up_needs_a_valid_token(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')

    assert marcel.get_turn(token=None).status_code == 401
    assert marcel.get_turn(token='not-a-family-token').status_code == 401


def test_a_second_message_is_refused_while_marcel_is_still_answering(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'First', marcel_finishes=False)

    refused = marcel.post_turn('Second', token='ann-app-token')

    assert refused.status_code == 409
    assert refused.json() == {'detail': 'Marcel is still answering your last message'}

    marcel.let_marcel_finish()
    assert marcel.catch_up('ann') == 'Heard 1. Last: First'
    assert marcel.say('ann', 'Second') == 'Heard 2. Last: Second'


def test_one_member_still_being_answered_does_not_hold_up_another(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'First', marcel_finishes=False)

    assert marcel.say('ben', 'Hello') == 'Heard 1. Last: Hello'


def test_a_message_the_backend_cannot_read_neither_blocks_the_member_nor_hides_the_last_reply(
    marcel: AppDriver,
) -> None:
    marcel.say('ann', 'Hello')

    unreadable = marcel.client.post('/agent', json={'nonsense': True}, headers=ANN)

    assert unreadable.status_code == 422
    assert marcel.catch_up('ann') == 'Heard 1. Last: Hello'
    assert marcel.say('ann', 'Again') == 'Heard 2. Last: Again'


def test_a_turn_that_takes_too_long_is_ended_and_the_member_can_carry_on() -> None:
    """Without a limit, a model or a tool that never answers would keep the member from ever
    sending another message: a second message is refused while a turn is still running."""
    # No turn here takes ten minutes by itself, however busy the machine: the test says when they are over, and
    # only once Marcel's first words are out. Less than the standard limit, so a turn that kept to that one fails.
    ten_minutes = 600
    with start_marcel(Settings(max_seconds_per_turn=ten_minutes)) as marcel:
        marcel.say('ann', 'Hello')
        first_words = marcel.say_and_lose_the_connection('ann', 'This one never finishes', marcel_finishes=False)
        assert first_words == 'Heard 2. '
        assert not marcel.model.stopped_mid_reply

        marcel.let_the_server_wait(ten_minutes)
        stuck = marcel.get_turn(token='ann-app-token')

        assert reply_text(stuck.text) == 'Heard 2. '
        # The app is told plainly. Without this the reply would end as if it had finished.
        told = events_in(stuck.text)[-1]
        assert told['type'] == 'RUN_ERROR'
        assert told['message'] == (
            'Marcel took too long to answer and was stopped. What it did and wrote so far is kept.'
        )
        assert told['code'] == 'took_too_long'
        assert marcel.model.stopped_mid_reply
        # The turn that ran out of time is kept, as a stopped one is (MAR-226).
        assert marcel.say('ann', 'Again') == 'Heard 3. Last: Again'


def test_a_turn_well_within_its_time_is_left_alone() -> None:
    with start_marcel(Settings(max_seconds_per_turn=30)) as marcel:
        assert marcel.say('ann', 'Hello') == 'Heard 1. Last: Hello'


def test_stopping_the_backend_stops_a_turn_that_is_still_running(caplog: pytest.LogCaptureFixture) -> None:
    """A turn that is stuck must not keep the server from stopping. It is ended, not waited for.

    Nothing in Marcel's own code does the ending: the server's event loop ends whatever is still
    running when it closes. This test is here so that a later change which shields a turn from
    that, or reports it as a fault, is noticed.
    """
    with caplog.at_level(logging.ERROR), start_marcel() as marcel:
        marcel.say_and_lose_the_connection('ann', 'Hello', marcel_finishes=False)
        assert not marcel.model.stopped_mid_reply

    assert marcel.model.stopped_mid_reply
    # Being stopped is not a fault of the turn, so nothing is reported.
    assert caplog.records == []


async def next_piece(listener: AsyncIterator[object]) -> object:
    """The listener's next piece. A listener that never gets one fails the test instead of hanging it."""
    async with asyncio.timeout(PATIENCE):
        return await anext(listener)


@pytest.mark.anyio
async def test_a_listener_is_let_go_when_the_reply_ends_some_time_after_its_last_piece() -> None:
    """Between Marcel's last event and the end of the turn the conversation is saved, which takes
    a moment. A listener that has every piece must still hear that there is no more to come."""
    ending = asyncio.Event()

    async def reply() -> AsyncIterator[str]:
        yield 'the only piece'
        await ending.wait()

    turn = Turn(reply(), media_type=None, run_id='run-1')
    listener = turn.follow()
    assert await next_piece(listener) == 'the only piece'
    the_rest = asyncio.ensure_future(anext(listener, 'no more to come'))
    await nothing_else_moves()
    assert not the_rest.done(), 'the listener stopped before the turn had ended'

    ending.set()

    async with asyncio.timeout(PATIENCE):
        assert await the_rest == 'no more to come'
    assert not turn.running


@pytest.mark.anyio
async def test_a_listener_busy_with_the_last_piece_still_hears_that_the_turn_ended() -> None:
    """The end can come while a listener is still handing on the last piece. It must not then
    wait for news that has already been given."""
    ending = asyncio.Event()

    async def reply() -> AsyncIterator[str]:
        yield 'the only piece'
        await ending.wait()

    turn = Turn(reply(), media_type=None, run_id='run-1')
    listener = turn.follow()
    assert await next_piece(listener) == 'the only piece'

    ending.set()
    while turn.running:
        await asyncio.sleep(0)
    # One step more, so that the news of the end has been given before the listener carries on.
    await asyncio.sleep(0)

    async with asyncio.timeout(PATIENCE):
        assert [piece async for piece in listener] == []


@pytest.mark.anyio
async def test_a_turn_that_breaks_is_reported_at_once_and_lets_its_listeners_go(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def reply() -> AsyncIterator[str]:
        yield 'as far as it got'
        raise RuntimeError('the reply broke')

    with caplog.at_level(logging.ERROR, logger='marcel_agent.turns'):
        turn = Turn(reply(), media_type=None, run_id='run-1')
        async with asyncio.timeout(PATIENCE):
            heard = [piece async for piece in turn.follow()]
        # The report is made as soon as the server gets round to it, which is its very next step.
        await asyncio.sleep(0)

    assert heard == ['as far as it got']
    (report,) = caplog.records
    assert report.getMessage() == 'A turn ended with an error; its reply is cut short'
    assert isinstance(report.exc_info, tuple)
    assert str(report.exc_info[1]) == 'the reply broke'


@pytest.mark.anyio
async def test_a_turn_that_ends_well_reports_nothing(caplog: pytest.LogCaptureFixture) -> None:
    async def reply() -> AsyncIterator[str]:
        yield 'all of it'

    with caplog.at_level(logging.DEBUG):
        turn = Turn(reply(), media_type=None, run_id='run-1')
        assert [piece async for piece in turn.follow()] == ['all of it']

    assert caplog.records == []


def test_a_member_at_their_daily_limit_is_told_so_plainly(marcel: AppDriver) -> None:
    marcel.family.change('ben', daily_budget_usd=Decimal('0'))

    stopped = marcel.post_turn('Hello', token='ben-app-token')

    told = events_in(stopped.text)[-1]
    assert told['type'] == 'RUN_ERROR'
    assert told['code'] == 'daily_limit'
    assert told['message'] == "You have reached today's spending limit. A parent can raise it."
    # Others are not affected.
    assert marcel.say('ann', 'Hello') == 'Heard 1. Last: Hello'


def test_at_the_daily_limit_the_app_is_told_when_the_familys_new_day_begins() -> None:
    """MAR-205: the app offers "Try again" from the family's next midnight, when the limit starts over."""
    with start_marcel(Settings(timezone='Pacific/Kiritimati')) as marcel:
        marcel.family.change('ben', daily_budget_usd=Decimal('0'))
        before = datetime.now(UTC)
        told = events_in(marcel.post_turn('Hello', token='ben-app-token').text)[-1]
        after = datetime.now(UTC)

    at = datetime.strptime(told['tryAgainAt'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=UTC)
    zone = ZoneInfo('Pacific/Kiritimati')
    assert at.astimezone(zone).time() == time()
    assert before < at <= after + timedelta(days=1)
    assert at.astimezone(zone).date() in {
        (moment.astimezone(zone) + timedelta(days=1)).date() for moment in (before, after)
    }


def test_the_familys_new_day_is_their_next_midnight_also_across_a_change_of_the_clocks() -> None:
    brussels = ZoneInfo('Europe/Brussels')
    # 29 March 2026, 23:30 in Brussels, after the clocks went forward that morning.
    late = datetime(2026, 3, 29, 21, 30, tzinfo=UTC)

    assert new_day(brussels, late) == datetime(2026, 3, 30, tzinfo=brussels)
    assert as_the_app_reads_it(new_day(brussels, late)) == '2026-03-29T22:00:00Z'
    assert as_the_app_reads_it(new_day(UTC, late)) == '2026-03-30T00:00:00Z'
    # Far from this computer's own zone: already the 30th there.
    kiritimati = ZoneInfo('Pacific/Kiritimati')
    assert new_day(kiritimati, late) == datetime(2026, 3, 31, tzinfo=kiritimati)


def test_the_app_reads_the_same_moment_whatever_zone_this_computer_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """On a computer set to UTC, its own zone and UTC are the same, and nothing would tell them apart."""
    monkeypatch.setenv('TZ', 'Asia/Tokyo')
    computer.tzset()
    try:
        assert as_the_app_reads_it(datetime(2026, 3, 29, 22, tzinfo=UTC)) == '2026-03-29T22:00:00Z'
    finally:
        monkeypatch.undo()
        computer.tzset()


def test_any_other_error_says_no_time_to_try_again(marcel: AppDriver) -> None:
    marcel.model.break_next_reply()

    told = events_in(marcel.post_turn('This one fails', token='ann-app-token').text)[-1]

    assert told['code'] == 'failed'
    assert 'tryAgainAt' not in told


def test_what_really_went_wrong_is_kept_in_the_servers_log(marcel: AppDriver, caplog: pytest.LogCaptureFixture) -> None:
    marcel.model.break_next_reply()

    with caplog.at_level(logging.ERROR, logger='marcel_agent.errors'):
        marcel.post_turn('This one fails', token='ann-app-token')

    (report,) = caplog.records
    assert report.getMessage() == 'A turn ended with an error'
    assert isinstance(report.exc_info, tuple)
    assert str(report.exc_info[1]) == 'the model went away'


def test_a_member_at_their_limit_or_out_of_time_is_not_reported_as_a_fault(
    marcel: AppDriver, caplog: pytest.LogCaptureFixture
) -> None:
    marcel.family.change('ben', daily_budget_usd=Decimal('0'))

    with caplog.at_level(logging.ERROR, logger='marcel_agent.errors'):
        marcel.post_turn('Hello', token='ben-app-token')

    assert caplog.records == []


@pytest.mark.anyio
async def test_a_listener_hears_a_sign_of_life_while_marcel_is_quiet_for_long() -> None:
    """A tool can take minutes and say nothing meanwhile. Without a sign of life the phone, or
    something in between, takes the silence for a dead connection and hangs up."""
    going_on = asyncio.Event()

    async def reply() -> AsyncIterator[str]:
        yield 'data: first\n\n'
        await going_on.wait()
        yield 'data: last\n\n'

    turn = Turn(reply(), media_type=None, run_id='run-1', sign_of_life_after=0.05)
    listener = turn.follow()
    assert await next_piece(listener) == 'data: first\n\n'

    # A comment line: every reader of server-sent events skips it.
    assert await next_piece(listener) == ': still working\n\n'
    assert await next_piece(listener) == ': still working\n\n'
    going_on.set()
    assert await next_piece(listener) == 'data: last\n\n'
    assert [piece async for piece in listener] == []


@pytest.mark.anyio
async def test_a_turn_replayed_later_holds_no_signs_of_life() -> None:
    going_on = asyncio.Event()

    async def reply() -> AsyncIterator[str]:
        yield 'data: first\n\n'
        await going_on.wait()
        yield 'data: last\n\n'

    turn = Turn(reply(), media_type=None, run_id='run-1', sign_of_life_after=0.01)
    await asyncio.sleep(0.05)
    going_on.set()
    while turn.running:
        await asyncio.sleep(0)

    assert [piece async for piece in turn.follow()] == ['data: first\n\n', 'data: last\n\n']


@pytest.mark.parametrize('said', [True, False])
def test_a_turn_the_app_says_it_showed_is_not_announced_even_when_said_before_the_turn_has_ended(said: bool) -> None:
    """PUSH-3: the app says so as soon as it shows the end, which can be before the server is done with the turn."""
    unheard: list[str] = []

    async def scenario() -> None:
        go_on = asyncio.Event()

        async def reply() -> AsyncIterator[str]:
            yield 'first'
            await go_on.wait()
            yield 'last'

        async def told(shown_on: frozenset[str]) -> None:
            unheard.append('told')

        turn = Turn(reply(), media_type=None, run_id='run-1', seen_within=60, when_unheard=Unheard(told))
        assert await anext(turn.follow()) == 'first'
        if said:
            turn.seen()
        go_on.set()
        await _past_the_wait_for_the_apps_word(turn, 60)
        await asyncio.wait_for(turn.ended(), PATIENCE)

    asyncio.run(scenario())
    assert unheard == ([] if said else ['told'])


@pytest.mark.anyio
async def test_a_turn_with_nobody_to_tell_simply_ends() -> None:
    """A side chat's turn is never announced."""

    async def reply() -> AsyncIterator[str]:
        yield 'only'

    turn = Turn(reply(), media_type=None, run_id='run-1')

    await asyncio.wait_for(turn.ended(), PATIENCE)

    async def everything() -> list[str]:
        return [str(piece) async for piece in turn.follow()]

    # A turn that has ended has nothing more to wait for: its whole reply is there before anything else moves.
    listening = asyncio.ensure_future(everything())
    await nothing_else_moves()
    assert listening.done()
    assert listening.result() == ['only']


async def _past_the_wait_for_the_apps_word(turn: Turn, seen_within: float) -> None:
    """Once the turn's reply has ended and nothing else moves, its loop's clock is moved past the wait for the app's
    word that it was shown: whatever that wait would set off is then due, however slow the machine (MAR-301)."""
    async for _ in turn.follow():
        pass
    await nothing_else_moves()
    move_the_loops_clock(seen_within)
    await nothing_else_moves()


def test_the_wait_for_the_apps_word_lasts_as_long_as_the_server_was_told() -> None:
    unheard: list[frozenset[str]] = []

    async def scenario() -> None:
        async def reply() -> AsyncIterator[str]:
            yield 'only'

        async def told(shown_on: frozenset[str]) -> None:
            unheard.append(shown_on)

        turn = Turns(seen_within=3600).start(
            'ann', reply(), media_type=None, run_id='run-1', when_unheard=Unheard(told)
        )
        await _past_the_wait_for_the_apps_word(turn, 1800)
        assert unheard == []
        await _past_the_wait_for_the_apps_word(turn, 1801)
        await asyncio.wait_for(turn.ended(), PATIENCE)

    asyncio.run(scenario())
    assert unheard == [frozenset()]


def test_once_every_phone_of_the_member_has_shown_a_turn_nobody_is_told() -> None:
    """MAR-306: with one phone still to show it, the others are told; with none left, nobody is."""
    unheard: list[frozenset[str]] = []

    async def scenario(*shown_on: str) -> None:
        async def reply() -> AsyncIterator[str]:
            yield 'only'

        async def told(phones: frozenset[str]) -> None:
            unheard.append(phones)

        unless = Unheard(told, phones=lambda: {'phone', 'ipad'})
        turn = Turn(reply(), media_type=None, run_id='run-1', seen_within=60, when_unheard=unless)
        for phone in shown_on:
            turn.seen(phone)
        await _past_the_wait_for_the_apps_word(turn, 60)
        await asyncio.wait_for(turn.ended(), PATIENCE)

    asyncio.run(scenario('ipad'))
    assert unheard == [frozenset({'ipad'})]
    asyncio.run(scenario('ipad', 'phone'))
    assert unheard == [frozenset({'ipad'})]


@pytest.mark.anyio
async def test_a_stop_of_a_turn_that_cannot_be_stopped_waits_for_its_end() -> None:
    go_on = asyncio.Event()

    async def reply() -> AsyncIterator[str]:
        yield 'first'
        await go_on.wait()
        yield 'last'

    turn = Turn(reply(), media_type=None, run_id='run-1')
    stopping = asyncio.ensure_future(turn.stop())
    await nothing_else_moves()
    assert not stopping.done()

    go_on.set()
    await asyncio.wait_for(stopping, PATIENCE)
    assert [piece async for piece in turn.follow()] == ['first', 'last']


def test_a_turn_stopped_with_the_server_is_not_announced() -> None:
    unheard: list[str] = []

    async def scenario() -> None:
        async def reply() -> AsyncIterator[str]:
            yield 'first'
            # What the server's shutdown does to a turn that is still running.
            raise asyncio.CancelledError

        async def told(shown_on: frozenset[str]) -> None:
            unheard.append('told')

        turn = Turn(reply(), media_type=None, run_id='run-1', seen_within=60, when_unheard=Unheard(told))
        await _past_the_wait_for_the_apps_word(turn, 60)
        await asyncio.wait_for(turn.ended(), PATIENCE)

    asyncio.run(scenario())
    assert unheard == []


def test_waiting_for_the_running_turns_ends_when_each_is_kept_and_not_before() -> None:
    """What the server's stop waits for before it closes the phones' connections (MAR-333)."""

    async def run() -> None:
        go_on = asyncio.Event()

        async def slow() -> AsyncIterator[str]:
            yield 'a'
            await go_on.wait()
            yield 'b'

        async def quick() -> AsyncIterator[str]:
            yield 'c'

        turns = Turns()
        turns.start('ann', quick(), media_type=None, run_id='1')
        await asyncio.sleep(0)
        held = turns.start('ben', slow(), media_type=None, run_id='2')
        waiting = asyncio.create_task(turns.all_recorded())
        await nothing_else_moves()
        assert not waiting.done()

        go_on.set()
        await asyncio.wait_for(waiting, PATIENCE)
        assert not held.running

    asyncio.run(run())


def test_with_no_turn_running_there_is_nothing_to_wait_for() -> None:
    asyncio.run(asyncio.wait_for(Turns().all_recorded(), PATIENCE))
