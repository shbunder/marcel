"""JOB-3: every job added or cancelled is shown in the app in the server's own words, never Marcel's.

A planted line in a mail could have Marcel add a job and say nothing about it. The member sees the
line whatever Marcel says, while the reply runs and in the conversation afterwards.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime
from itertools import pairwise
from typing import Any

import pytest
from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.config import Settings
from marcel_agent.history import for_the_app
from tests.support.app_driver import AppDriver, events_in, start_marcel
from tests.unit.test_files import streaming

ANN = {'Authorization': 'Bearer ann-app-token'}
BINS = 'Remind Ann to put the bins out.'
ADDED = f'Job added: every Monday at 08:00, first on Monday 21 December 2026. {BINS}'


Call = tuple[str, dict[str, object]]


def asked(
    marcel: AppDriver, *calls: Call, model: FunctionModel | None = None, token: str = 'ann-app-token'
) -> list[dict[str, Any]]:
    """One turn, Ann's unless told, in which Marcel makes these calls; the events the app is sent."""
    with marcel.agent.override(model=model or streaming(*calls)):
        response = marcel.post_turn('Please', token=token)
    assert response.status_code == 200, response.text
    return events_in(response.text)


def lines_in(events: list[dict[str, Any]]) -> list[str]:
    return [event['content']['text'] for event in events if event.get('activityType') == 'job_change']


def lines_kept(marcel: AppDriver) -> list[tuple[str, str]]:
    """The job lines in the conversation the app loads, with the role of what came just before each."""
    messages = marcel.client.get('/conversation', headers=ANN).json()['messages']
    return [
        (before['role'], message['content']['text'])
        for before, message in pairwise(messages)
        if message.get('activityType') == 'job_change'
    ]


def schedule(first_time: str = '2026-12-21 08:00') -> Call:
    return ('schedule_job', {'instruction': BINS, 'first_time': first_time, 'repeat': 'weekly'})


def test_a_job_marcel_adds_is_shown_in_the_servers_words_while_it_answers(marcel: AppDriver) -> None:
    events = asked(marcel, schedule())

    assert lines_in(events) == [ADDED]
    [line] = [event for event in events if event.get('activityType') == 'job_change']
    [job] = marcel.jobs.of('ann')
    assert (line['type'], line['messageId']) == ('ACTIVITY_SNAPSHOT', f'{job.id}-added')
    # Right after the job tool's own result.
    assert events[events.index(line) - 1]['type'] == 'TOOL_CALL_RESULT'


def test_the_line_stays_in_the_conversation_the_app_loads(marcel: AppDriver) -> None:
    asked(marcel, schedule())

    assert lines_kept(marcel) == [('tool', ADDED)]


def test_a_job_every_weekday_is_shown_as_every_weekday_in_the_conversation(marcel: AppDriver) -> None:
    weekdays: Call = ('schedule_job', {'instruction': BINS, 'first_time': '2026-12-21 07:00', 'repeat': 'weekdays'})

    events = asked(marcel, weekdays)

    added = f'Job added: every weekday at 07:00, first on Monday 21 December 2026. {BINS}'
    assert lines_in(events) == [added]
    assert lines_kept(marcel) == [('tool', added)]


def test_a_cancelled_job_is_shown_with_what_it_did(marcel: AppDriver) -> None:
    job = marcel.jobs.add('ann', BINS, datetime(2026, 12, 21, 8, 0), 'weekly')

    events = asked(marcel, ('cancel_job', {'job_id': job.id}))

    cancelled = f'Job cancelled: every Monday at 08:00. {BINS}'
    assert lines_in(events) == [cancelled]
    assert lines_kept(marcel) == [('tool', cancelled)]


def test_two_changes_in_one_turn_are_two_lines_in_order(marcel: AppDriver) -> None:
    parcel = marcel.jobs.add('ann', 'Check the parcel.', datetime(2026, 12, 16, 9, 30), 'once')

    events = asked(marcel, schedule(), ('cancel_job', {'job_id': parcel.id}))

    cancelled = 'Job cancelled: once, on Wednesday 16 December 2026 at 09:30. Check the parcel.'
    assert lines_in(events) == [ADDED, cancelled]
    assert lines_kept(marcel) == [('tool', ADDED), ('tool', cancelled)]


def test_nothing_is_shown_when_no_job_was_added_or_cancelled(marcel: AppDriver) -> None:
    events = asked(
        marcel,
        schedule(first_time='next Monday'),
        ('cancel_job', {'job_id': 'j-none'}),
        ('list_jobs', {}),
    )

    assert lines_in(events) == []
    assert lines_kept(marcel) == []
    assert marcel.jobs.of('ann') == []


def failing_after(*calls: Call, hangs: bool = False) -> FunctionModel:
    """A model that makes these calls, one per step, then fails: it goes away, or never answers."""
    made: list[Call] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if len(made) < len(calls):
            name, args = calls[len(made)]
            made.append(calls[len(made)])
            yield {0: DeltaToolCall(name=name, json_args=json.dumps(args))}
            return
        yield 'Almost done'
        if hangs:
            # Not a sleep: `let_the_server_wait` would end that too.
            await asyncio.Event().wait()
        raise RuntimeError('the model went away')

    return FunctionModel(stream_function=reply)


def test_a_turn_that_fails_after_adding_a_job_takes_the_job_back(marcel: AppDriver) -> None:
    """The member is told nothing from a failed turn was kept, and its line is gone with it (JOB-3)."""
    events = asked(marcel, model=failing_after(schedule()))

    assert events[-1]['type'] == 'RUN_ERROR'
    assert marcel.jobs.of('ann') == []
    assert lines_kept(marcel) == []


def test_a_turn_that_fails_after_cancelling_a_job_puts_it_back_as_it_was(marcel: AppDriver) -> None:
    bins = marcel.jobs.add('ann', BINS, datetime(2026, 12, 21, 8, 0), 'weekly')
    parcel = marcel.jobs.add('ann', 'Check the parcel.', datetime(2026, 12, 16, 9, 30), 'once')

    asked(marcel, model=failing_after(('cancel_job', {'job_id': bins.id}), ('cancel_job', {'job_id': parcel.id})))

    assert marcel.jobs.of('ann') == [bins, parcel]


@pytest.mark.parametrize('first', ['add', 'cancel'])
def test_a_turn_that_runs_out_of_time_takes_back_its_job_changes(first: str) -> None:
    # The test says when the ten minutes are over, and only once the job has been changed, so the computer's
    # speed decides nothing.
    ten_minutes = 600
    with start_marcel(Settings(max_seconds_per_turn=ten_minutes)) as marcel:
        # Not what is tested: it makes a turn that is never ended fail this test instead of hanging it.
        marcel.patience.seconds = 60
        kept = marcel.jobs.add('ann', 'Check the parcel.', datetime(2026, 12, 16, 9, 30), 'once')
        change = schedule() if first == 'add' else ('cancel_job', {'job_id': kept.id})

        with marcel.agent.override(model=failing_after(change, hangs=True)):
            first_words = marcel.say_and_lose_the_connection('ann', 'Please', marcel_finishes=False)
        assert first_words == 'Almost done'
        # There is something to take back.
        changed = ['Check the parcel.', BINS] if first == 'add' else []
        assert [job.instruction for job in marcel.jobs.of('ann')] == changed

        marcel.let_the_server_wait(ten_minutes)
        stuck = marcel.get_turn(token='ann-app-token')

        assert events_in(stuck.text)[-1]['code'] == 'took_too_long'
        assert marcel.jobs.of('ann') == [kept]
        assert lines_kept(marcel) == []


def test_another_tools_line_for_the_app_is_not_taken_for_a_job_line() -> None:
    other = {'type': 'ACTIVITY_SNAPSHOT', 'messageId': 'x', 'activityType': 'other', 'content': {'text': 'Job added'}}
    kept = ConversationEntry(
        id='entry-1',
        parent_id=None,
        message=ModelRequest(parts=[ToolReturnPart('a_tool', 'done', tool_call_id='t1', metadata=other)]),
    )

    given = for_the_app([kept])

    assert [message['role'] for message in given['messages']] == ['tool']
