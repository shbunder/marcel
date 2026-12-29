"""MAR-226: at its limit Marcel stops tidily, keeps what it did, and the member can let it go on."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
from httpx2 import Response
from pydantic_ai.capabilities import Toolset
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.spend_limits import SpendLimits

from marcel_agent.at_the_limit import (
    ASKED,
    GO_ON,
    NOT_FINISHED,
    SAID_NO,
    WENT_ON,
    StopAtTheLimit,
    WorkClock,
    stopped_at,
)
from marcel_agent.config import Settings
from marcel_agent.job_runs import JOB_UNSURE
from tests.support.app_driver import (
    AppDriver,
    events_in,
    move_the_loops_clock,
    reply_text,
    start_marcel,
    turn_body,
)
from tests.support.cached_steps import PRICED_MODEL

TINY = Decimal('0.000001')
"""A limit per message that one priced step goes over, so a message stops after every step."""

TEN_MINUTES = 600


class Work:
    """A long piece of work: the model asks for `look_up` with the next number until `steps` are done, then answers.
    Keeps every step that ran and every request made of the model."""

    def __init__(self, steps: int = 10, *, tools: dict[int, str | tuple[str, ...]] | None = None) -> None:
        self.steps = steps
        # The tool of a step by its number, when not `look_up`; more than one are asked for at once.
        self.tools = tools or {}
        self.ran: list[int] = []
        self.requests = 0

    def done(self, messages: list[ModelMessage]) -> int:
        return sum(
            1
            for message in messages
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, ToolReturnPart) and part.tool_name != GO_ON
        )

    def model(self) -> FunctionModel:
        async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
            self.requests += 1
            done = self.done(messages)
            if done < self.steps:
                tools = self.tools.get(done + 1, 'look_up')
                named = (tools,) if isinstance(tools, str) else tools
                yield {
                    index: DeltaToolCall(name=tool, json_args=json.dumps({'n': done + 1}))
                    for index, tool in enumerate(named)
                }
            else:
                yield 'Done'

        # Priced, so what a step spends counts against the limits.
        return FunctionModel(stream_function=stream, model_name=PRICED_MODEL)

    def toolset(self) -> FunctionToolset[Any]:
        def look_up(n: int) -> str:
            """Look something up."""
            self.ran.append(n)
            return f'found {n}'

        def look_again(n: int) -> str:
            """Look something up another way."""
            self.ran.append(n)
            return f'found again {n}'

        async def wait_on_it(n: int) -> str:
            """Never answers either."""
            self.ran.append(n)
            await asyncio.Event().wait()
            return 'never'

        async def hang(n: int) -> str:
            """Never answers."""
            self.ran.append(n)
            await asyncio.Event().wait()
            return 'never'

        async def think_long(n: int) -> str:
            """Takes most of the time a message has."""
            self.ran.append(n)
            move_the_loops_clock(400)
            return f'thought {n}'

        return FunctionToolset([look_up, look_again, hang, wait_on_it, think_long])


@contextmanager
def working(work: Work, settings: Settings) -> Generator[AppDriver]:
    with (
        start_marcel(settings, connections=[Toolset(work.toolset())]) as marcel,
        marcel.agent.override(model=work.model()),
    ):
        yield marcel


def headers(member: str) -> dict[str, str]:
    return {'Authorization': f'Bearer {member}-app-token'}


def answer(marcel: AppDriver, member: str, question: str, *, yes: bool) -> Response:
    body = turn_body('')
    body['messages'] = []
    body['resume'] = [{'interruptId': question, 'status': 'resolved', 'payload': {'approved': yes}}]
    response = marcel.client.post('/agent', json=body, headers=headers(member))
    assert response.status_code == 200, response.text
    marcel.saw(member, response.text)
    return response


def asked(response: Response) -> str:
    """The id of the question to go on that ends this reply."""
    outcome = events_in(response.text)[-1]['outcome']
    assert outcome['type'] == 'interrupt', outcome
    [question] = outcome['interrupts']
    assert question['metadata']['card']['says'] == [{'words': ASKED.en}]
    return question['id']


def finished(response: Response) -> None:
    last = events_in(response.text)[-1]
    assert last['type'] == 'RUN_FINISHED', last
    assert last.get('outcome', {}).get('type', 'success') == 'success', last


def say(marcel: AppDriver, member: str, text: str) -> Response:
    response = marcel.post_turn(text, token=f'{member}-app-token')
    assert response.status_code == 200, response.text
    marcel.saw(member, response.text)
    return response


def so_far(marcel: AppDriver, member: str = 'ann') -> dict[str, Any]:
    return marcel.client.get('/conversation', headers=headers(member)).json()


def kept_messages(marcel: AppDriver, member: str = 'ann') -> list[ModelMessage]:
    """The member's conversation, as it is kept for the model."""
    portal = marcel.client.portal
    assert portal is not None
    kept = portal.call(marcel.conversations.of(member).load, member)
    assert kept is not None
    return kept.messages


def results_kept(marcel: AppDriver, member: str = 'ann') -> list[str]:
    """What the steps found, as the conversation keeps it for the model."""
    return [
        str(part.content)
        for message in kept_messages(marcel, member)
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]


def test_a_message_that_reaches_its_limit_keeps_its_finished_steps_and_asks() -> None:
    work = Work()
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        response = say(marcel, 'ann', 'Find it all')
        question = asked(response)
        kept = results_kept(marcel)

    # The step under way was finished; no new one was started, and the model was not asked again.
    assert (work.ran, work.requests) == ([1], 1)
    assert kept == ['found 1']
    assert reply_text(response.text) == (
        'This is taking more than usual: I have done what I may do for one message at once. '
        'So far I have done 1 step for this (look up). What I found is kept here.'
    )
    assert question


def test_yes_goes_on_from_where_it_was_with_the_same_amount_again_and_no_step_runs_twice() -> None:
    work = Work(steps=3, tools={2: 'look_again'})
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        first = asked(say(marcel, 'ann', 'Find it all'))
        second = asked(answer(marcel, 'ann', first, yes=True))
        third = answer(marcel, 'ann', second, yes=True)
        asked(third)
        kept = results_kept(marcel)

    assert work.ran == [1, 2, 3]
    assert kept == ['found 1', WENT_ON, 'found again 2', WENT_ON, 'found 3']
    # Each tool named once, in the order it was first used.
    assert 'So far I have done 3 steps for this (look up, look again).' in reply_text(third.text)


def test_no_ends_it_without_asking_the_model_and_the_steps_stay_in_the_conversation() -> None:
    work = Work()
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        question = asked(say(marcel, 'ann', 'Find it all'))
        no = answer(marcel, 'ann', question, yes=False)
        shown = so_far(marcel)
        kept = results_kept(marcel)
        where = stopped_at(kept_messages(marcel))

    finished(no)
    assert reply_text(no.text) == SAID_NO
    # Its answer to the no is not stopping at a limit.
    assert where is None
    assert (work.ran, work.requests) == ([1], 1)
    assert kept[0] == 'found 1'
    [card] = shown['questions']
    assert card['answer'] == 'no'


def test_the_question_is_still_there_after_the_app_was_closed_and_opened() -> None:
    work = Work()
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        question = asked(say(marcel, 'ann', 'Find it all'))
        # The app opens again: it loads the conversation.
        shown = so_far(marcel)
        texts = [json.dumps(message) for message in shown['messages'] if message['role'] == 'assistant']

    [card] = shown['questions']
    assert (card['id'], card['answer'], card['says']) == (question, None, [{'words': ASKED.en}])
    # The app's own Yes and No.
    assert card['button'] is None
    assert any('So far I have done 1 step' in text for text in texts)


@pytest.mark.parametrize('role', ['member', 'parent'])
def test_a_member_with_a_daily_limit_can_say_yes_until_that_limit_and_not_past_it(role: str) -> None:
    """Ben is a member, as a child is, with a daily limit; a parent can have one too."""
    work = Work(steps=20)
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        marcel.family.change('ben', role=role)  # pyrefly: ignore[bad-argument-type]
        question = asked(say(marcel, 'ben', 'Find it all'))
        # More often than a member without a daily limit may.
        for _ in range(5):
            question = asked(answer(marcel, 'ben', question, yes=True))
        assert work.ran == [1, 2, 3, 4, 5, 6]

        # The day's limit is reached: a yes asks again, before the model is asked anything.
        marcel.family.change('ben', daily_budget_usd=TINY)
        requests = work.requests
        refused = answer(marcel, 'ben', question, yes=True)
        question = asked(refused)
        assert (work.ran, work.requests) == ([1, 2, 3, 4, 5, 6], requests)
        assert reply_text(refused.text).startswith("You have reached today's spending limit, so I stopped here.")
        assert reply_text(refused.text).endswith('A parent can raise the limit; then say yes, and I go on.')
        assert stopped_at(kept_messages(marcel, 'ben')) == 'daily'

        # A parent raises it, and the work goes on.
        marcel.family.change('ben', daily_budget_usd=Decimal('100'))
        asked(answer(marcel, 'ben', question, yes=True))

    assert work.ran == [1, 2, 3, 4, 5, 6, 7]


def test_a_member_without_a_daily_limit_can_say_yes_three_times_and_is_not_asked_a_fourth() -> None:
    work = Work(steps=20)
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        question = asked(say(marcel, 'ann', 'Find it all'))
        for _ in range(2):
            question = asked(answer(marcel, 'ann', question, yes=True))
        last = answer(marcel, 'ann', question, yes=True)
        shown = so_far(marcel)
        where = stopped_at(kept_messages(marcel))
        # A new message starts again from three.
        again = say(marcel, 'ann', 'Go on with it')

    finished(last)
    assert work.ran[:4] == [1, 2, 3, 4]
    assert reply_text(last.text).startswith(
        'I stopped here: I have gone on three times for this message, the most I may without a daily limit.'
    )
    assert [card['answer'] for card in shown['questions']] == ['yes', 'yes', 'yes']
    assert where == 'turn'
    asked(again)


def test_a_message_whose_next_step_would_end_after_its_time_stops_and_asks() -> None:
    # The first step takes 400 of the 600 seconds: a second as long would end after them.
    work = Work(tools={1: 'think_long'})
    with working(work, Settings(max_seconds_per_turn=TEN_MINUTES)) as marcel:
        # The request's own patience goes by the same clock: more than the step takes.
        marcel.patience.seconds = 2 * TEN_MINUTES
        response = say(marcel, 'ann', 'Think it over')

    assert work.ran == [1]
    assert asked(response)


def test_a_step_that_hangs_is_broken_off_and_named_as_not_finished() -> None:
    work = Work(tools={2: 'hang'})
    with working(work, Settings(max_seconds_per_turn=TEN_MINUTES)) as marcel:
        arrived = ''
        with marcel.client.stream('POST', '/agent', json=turn_body('Find it all'), headers=headers('ann')) as started:
            for piece in started.iter_text():
                arrived += piece
                if arrived.count('TOOL_CALL_END') == 2:
                    break
        marcel.settle()
        marcel.let_the_server_wait(TEN_MINUTES)
        stuck = marcel.get_turn(token='ann-app-token')
        kept = results_kept(marcel)
        messages = kept_messages(marcel)

    told = events_in(stuck.text)[-1]
    assert (told['type'], told['code']) == ('RUN_ERROR', 'took_too_long')
    assert told['message'] == (
        'Marcel took too long to answer and was stopped. What it did and wrote so far is kept. '
        'This step did not finish, so it is not known whether they were done: hang.'
    )
    assert work.ran == [1, 2]
    assert kept == ['found 1', NOT_FINISHED]
    # Its result answers the very call that hung, as failed, in the run that made it.
    [hung] = [call for message in messages if isinstance(message, ModelResponse) for call in message.tool_calls][-1:]
    [(broken, result)] = [
        (message, part)
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.content == NOT_FINISHED
    ]
    assert (result.tool_call_id, result.outcome) == (hung.tool_call_id, 'failed')
    assert broken.run_id is not None
    assert broken.run_id == messages[-1].run_id


def test_steps_that_hang_together_are_each_named_once() -> None:
    work = Work(tools={2: ('hang', 'wait_on_it', 'hang')})
    with working(work, Settings(max_seconds_per_turn=TEN_MINUTES)) as marcel:
        arrived = ''
        with marcel.client.stream('POST', '/agent', json=turn_body('Find it all'), headers=headers('ann')) as started:
            for piece in started.iter_text():
                arrived += piece
                if arrived.count('TOOL_CALL_END') == 4:
                    break
        marcel.settle()
        marcel.let_the_server_wait(TEN_MINUTES)
        stuck = marcel.get_turn(token='ann-app-token')
        kept = results_kept(marcel)

    told = events_in(stuck.text)[-1]
    assert told['message'] == (
        'Marcel took too long to answer and was stopped. What it did and wrote so far is kept. '
        'These steps did not finish, so it is not known whether they were done: hang, wait on it.'
    )
    assert kept == ['found 1', NOT_FINISHED, NOT_FINISHED, NOT_FINISHED]


def test_a_job_without_anybody_there_stops_at_its_limit_keeps_what_it_has_and_says_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    work = Work()
    with working(work, Settings(max_usd_per_job=TINY)) as marcel:
        marcel.jobs.add('ann', 'Look it all up.', datetime(2026, 12, 13, 9, 0), 'once')
        with caplog.at_level(logging.WARNING, logger='marcel_agent.job_runs'):
            marcel.run_due_jobs()
        notes = [message['content'] for message in so_far(marcel)['messages'] if message.get('activityType')]
        pushed = [body for _, _, body in marcel.pushed]
        shown = so_far(marcel)

    # Nobody was asked: the job stopped, and what it did is in its note.
    assert (work.ran, work.requests) == ([1], 1)
    assert notes == [
        {
            'instruction': 'Look it all up.',
            'text': (
                'I stopped before I was done: this job reached the most that one job may spend. '
                'So far I have done 1 step for this (look up). '
                'The job was: Look it all up.'
            ),
        }
    ]
    assert shown['questions'] == []
    assert pushed in ([], [JOB_UNSURE])
    assert [record.getMessage() for record in caplog.records] == ['A job was stopped at its limit']


# The clock a message, a job or a helper's task is worked on by (MAR-278).


async def _clock_told(clock: WorkClock) -> list[float]:
    """What the clock says after 10 seconds of work, 20 it stands still for, and 5 of work; and once it is over."""
    told = []
    with clock.running():
        move_the_loops_clock(10)
        with clock.standing_still():
            move_the_loops_clock(20)
            told.append(clock.elapsed())
        move_the_loops_clock(5)
        # Part of what is counted already, so counted once.
        with clock.running():
            move_the_loops_clock(1)
        told.append(clock.elapsed())
    move_the_loops_clock(100)
    told.append(clock.elapsed())
    with clock.running():
        move_the_loops_clock(4)
    return [*told, clock.elapsed()]


def test_a_clock_counts_only_the_time_that_was_worked() -> None:
    assert asyncio.run(_clock_told(WorkClock())) == pytest.approx([10, 16, 16, 20], abs=0.5)


def test_a_clock_ends_the_work_once_so_much_was_worked() -> None:
    ended: list[float] = []

    async def works() -> tuple[bool, bool]:
        clock = WorkClock(30, on_end=lambda: ended.append(clock.elapsed()))
        with clock.running():
            move_the_loops_clock(20)
            with clock.standing_still():
                move_the_loops_clock(1000)
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.01)
            before = clock.ran_out
            move_the_loops_clock(11)
            await asyncio.sleep(0.01)
        return before, clock.ran_out

    assert asyncio.run(works()) == (False, True)
    assert ended == pytest.approx([31], abs=0.5)


def test_work_that_is_done_is_not_ended_any_more() -> None:
    async def works() -> bool:
        clock = WorkClock(30)
        with clock.running():
            pass
        move_the_loops_clock(1000)
        await asyncio.sleep(0.01)
        return clock.ran_out

    assert asyncio.run(works()) is False


def test_a_member_who_types_something_else_instead_of_answering_is_answered() -> None:
    work = Work()
    with working(work, Settings(max_usd_per_turn=TINY)) as marcel:
        asked(say(marcel, 'ann', 'Find it all'))
        # Not the card's No: the model hears what was typed, and goes on from there.
        typed = say(marcel, 'ann', 'And look up the weather too')

    assert reply_text(typed.text) != SAID_NO
    assert work.requests == 2


def test_a_step_that_would_end_just_at_the_time_limit_may_still_start() -> None:
    stop = StopAtTheLimit(limits=SpendLimits[Any]([]), daily='daily', turn='turn', max_seconds=10)

    # Worked 0 seconds at the first step. A step of 5 seconds ended at 5: another as long ends at 10, just at the limit.
    assert stop._time_up(0.0) is False
    assert stop._time_up(5.0) is False


def test_the_longest_step_is_the_time_between_two_steps() -> None:
    stop = StopAtTheLimit(limits=SpendLimits[Any]([]), daily='daily', turn='turn', max_seconds=10)

    # A step from 2 to 6 took 4: another as long ends at 10.
    assert stop._time_up(2.0) is False
    assert stop._time_up(6.0) is False


def test_a_clock_without_any_time_ends_the_work_at_once() -> None:
    async def works() -> bool:
        clock = WorkClock(0)
        with clock.running():
            await asyncio.sleep(0.05)
            return clock.ran_out

    assert asyncio.run(works()) is True
