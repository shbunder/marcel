"""MAR-373: a repeating job that finds nothing new leaves no note and does not tell the phone.

Through the app's endpoint, with a scripted model and the test's clock (Sunday 13 December 2026, 09:00).
"""

import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent import jobs as jobs_module
from marcel_agent.job_runs import JOB_DONE, JOB_FAILED, NEEDS_YOU, NOTHING_NEW
from marcel_agent.jobs import FAMILY, Job
from tests.support.app_driver import AppDriver, start_marcel
from tests.unit.test_job_runs import ANNS_PHONE, NOW, job_notes, phone, stored_notes

PARCEL = 'Tell Ann when her parcel ships.'
QUIET = {0: DeltaToolCall(name=NOTHING_NEW, json_args='{}')}
TOMORROW = datetime(2026, 12, 14, 9, 0)

type Step = str | DeltaToolCalls


class Script:
    """A model that takes these steps, one for each request, and keeps what it was sent and offered."""

    def __init__(self, *steps: Step) -> None:
        self.steps = list(steps)
        self.sent: list[list[ModelMessage]] = []
        self.can_be_quiet: list[bool] = []

    async def reply(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[Step]:
        self.sent.append(list(messages))
        self.can_be_quiet.append([tool.name for tool in info.output_tools] == [NOTHING_NEW])
        yield self.steps.pop(0)

    def told(self) -> list[object]:
        """What the model was told of its calls, at its last request."""
        return [part.content for message in self.sent[-1] for part in message.parts if isinstance(part, ToolReturnPart)]


def run(marcel: AppDriver, *steps: Step) -> Script:
    script = Script(*steps)
    with marcel.agent.override(model=FunctionModel(stream_function=script.reply)):
        marcel.run_due_jobs()
    assert script.steps == []
    return script


def bodies(marcel: AppDriver) -> list[str]:
    return [body for _, _, body in marcel.pushed]


def test_a_repeating_job_with_nothing_new_adds_no_note_tells_no_phone_and_keeps_its_time(marcel: AppDriver) -> None:
    phone(marcel)
    job = marcel.jobs.add('ann', PARCEL, NOW, 'daily')

    script = run(marcel, QUIET)

    assert job_notes(marcel) == stored_notes(marcel) == []
    assert marcel.pushed == []
    assert marcel.jobs.outcomes('ann') == []
    assert marcel.jobs.phone_waits('ann') == {}
    assert marcel.jobs.of('ann') == [Job(job.id, PARCEL, TOMORROW, 'daily', quiet=NOW)]
    assert f'call {NOTHING_NEW}' in str(script.sent[0])


def test_the_same_job_tells_its_news_the_next_time(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.jobs.add('ann', PARCEL, NOW, 'daily')
    run(marcel, QUIET)
    marcel.clock.now += timedelta(days=1)

    run(marcel, 'Your parcel is on its way.')

    assert job_notes(marcel) == [{'instruction': PARCEL, 'text': 'Your parcel is on its way.'}]
    assert [(to.address, body) for to, _, body in marcel.pushed] == [(ANNS_PHONE, JOB_DONE)]
    [job] = marcel.jobs.of('ann')
    assert job.quiet == NOW


@pytest.mark.parametrize('repeat', ['daily', 'weekly', 'weekdays'])
def test_every_repeating_job_can_be_quiet(marcel: AppDriver, repeat: str) -> None:
    marcel.jobs.add('ann', PARCEL, TOMORROW, repeat)
    marcel.clock.now += timedelta(days=1)

    assert run(marcel, QUIET).can_be_quiet == [True]


def test_a_job_that_runs_once_always_answers(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.jobs.add('ann', PARCEL, NOW, 'once')

    script = run(marcel, QUIET, 'It has not shipped yet.')

    assert script.can_be_quiet == [False, False]
    assert NOTHING_NEW not in str(script.sent[0])
    assert stored_notes(marcel) == ['It has not shipped yet.']
    assert bodies(marcel) == [JOB_DONE]


MAIL = DeltaToolCall(name='send_mail', json_args='{"to": "luca@example.com"}', tool_call_id='mail')


def test_a_run_with_a_refused_step_cannot_be_quiet(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.jobs.add('ann', PARCEL, NOW, 'daily')

    script = run(marcel, {0: MAIL}, QUIET, 'I could not mail Luca without your yes.')

    assert 'A step was refused for want of their yes. Tell them which, and what you found.' in script.told()
    assert stored_notes(marcel) == ['I could not mail Luca without your yes.']
    assert bodies(marcel) == [NEEDS_YOU]
    assert marcel.jobs.of('ann')[0].quiet is None


def test_a_run_cannot_be_quiet_beside_another_step(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.jobs.add('ann', PARCEL, NOW, 'daily')
    both = {0: MAIL, 1: DeltaToolCall(name=NOTHING_NEW, json_args='{}', tool_call_id='quiet')}

    script = run(marcel, both, 'I could not mail Luca without your yes.')

    assert f'Call {NOTHING_NEW} on its own, once your other steps are done.' in script.told()
    assert stored_notes(marcel) == ['I could not mail Luca without your yes.']
    assert bodies(marcel) == [NEEDS_YOU]


def test_a_repeating_job_that_fails_is_told(marcel: AppDriver) -> None:
    async def breaks(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        raise RuntimeError('the model went away')
        yield ''

    phone(marcel)
    marcel.jobs.add('ann', PARCEL, NOW, 'daily')

    with marcel.agent.override(model=FunctionModel(stream_function=breaks)):
        marcel.run_due_jobs()

    assert stored_notes(marcel) == [f'This job could not be done this time: {PARCEL}']
    assert bodies(marcel) == [JOB_FAILED]


def test_the_list_says_when_a_job_last_had_nothing_new_also_after_a_restart(marcel: AppDriver) -> None:
    job = marcel.jobs.add('ann', PARCEL, NOW, 'daily')
    run(marcel, QUIET)

    read_again = jobs_module.Jobs(marcel.jobs.members_dir, 'UTC')

    [kept] = read_again.of('ann')
    assert kept.listed() == (
        f'{job.id}: every day at 09:00, next on Monday 14 December 2026. '
        f'Last had nothing new on Sunday 13 December 2026 at 09:00. {PARCEL}'
    )


def test_a_job_that_was_never_quiet_is_kept_and_listed_as_before(marcel: AppDriver) -> None:
    job = marcel.jobs.add('ann', PARCEL, NOW, 'daily')

    [kept] = json.loads((marcel.jobs.members_dir / 'ann' / 'jobs.json').read_text())['jobs']

    assert kept == {'id': job.id, 'instruction': PARCEL, 'at': '2026-12-13T09:00', 'repeat': 'daily'}
    assert marcel.jobs.of('ann') == [job]
    assert 'nothing new' not in job.listed()


def test_a_quiet_job_of_the_family_says_so_in_the_familys_list(marcel: AppDriver) -> None:
    phone(marcel)
    other = marcel.jobs.add('ann', 'Make the menu.', TOMORROW, 'weekly', family=True)
    own = marcel.jobs.add('ann', 'Water the plants.', TOMORROW, 'weekly')
    job = marcel.jobs.add('ann', PARCEL, NOW, 'daily', family=True)

    run(marcel, QUIET)

    assert marcel.jobs.of(FAMILY) == [other, Job(job.id, PARCEL, TOMORROW, 'daily', by='ann', quiet=NOW)]
    assert marcel.jobs.of('ann') == [own]
    assert marcel.jobs.outcomes('ann') == []
    assert marcel.pushed == []


def test_a_job_cancelled_while_it_ran_stays_cancelled_and_the_others_stay_as_they_are(marcel: AppDriver) -> None:
    job = marcel.jobs.add('ann', PARCEL, NOW, 'daily')
    other = marcel.jobs.add('ann', 'Water the plants.', TOMORROW, 'weekly')
    started = marcel.jobs.start('ann', job)
    assert started is not None
    marcel.jobs.cancel('ann', job.id)

    marcel.jobs.finish_quietly('ann', started, job, NOW)

    assert marcel.jobs.of('ann') == [other]
    assert marcel.jobs.outcomes('ann') == []


def test_a_quiet_end_leaves_what_other_runs_did(marcel: AppDriver) -> None:
    first = marcel.jobs.add('ann', 'Water the plants.', NOW, 'daily')
    second = marcel.jobs.add('ann', PARCEL, NOW, 'daily')
    told, quiet = marcel.jobs.start('ann', first), marcel.jobs.start('ann', second)
    assert told is not None
    assert quiet is not None
    marcel.jobs.finish('ann', told, 'Watered.', phone=JOB_DONE)

    marcel.jobs.finish_quietly('ann', quiet, second, NOW)

    assert [(each.id, each.text) for each in marcel.jobs.outcomes('ann')] == [(told, 'Watered.')]
    assert marcel.jobs.phone_waits('ann') == {told: JOB_DONE}


@pytest.mark.parametrize('family', [False, True])
def test_a_quiet_end_that_could_not_be_written_is_written_in_the_next_round(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch, family: bool
) -> None:
    phone(marcel)
    marcel.jobs.add('ann', PARCEL, NOW, 'daily', family=family)
    write = jobs_module.write_whole
    writes = 0
    starts = 2 if family else 1

    def full_after_the_start(path: Path, content: bytes, **more: Any) -> None:
        nonlocal writes
        writes += 1
        if writes == starts + 1:
            raise OSError('no space left')
        write(path, content, **more)

    monkeypatch.setattr(jobs_module, 'write_whole', full_after_the_start)
    with pytest.raises(OSError, match='no space left'):
        run(marcel, QUIET)
    marcel.clock.now += timedelta(minutes=5)

    marcel.run_due_jobs()

    [job] = marcel.jobs.of(FAMILY if family else 'ann')
    assert (job.at, job.quiet) == (TOMORROW, NOW)
    assert marcel.jobs.outcomes('ann') == []
    assert stored_notes(marcel) == []
    assert marcel.pushed == []


def test_marcel_is_told_that_a_job_can_stay_silent() -> None:
    with start_marcel() as marcel:
        described: list[str] = []

        async def looks(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
            described.extend(tool.description or '' for tool in info.function_tools if tool.name == 'schedule_job')
            # A member's own message is always answered.
            assert info.output_tools == []
            yield 'Hello.'

        with marcel.agent.override(model=FunctionModel(stream_function=looks)):
            marcel.say('ann', 'Hello')

    [schedule_job] = described
    assert 'stays silent' in schedule_job
