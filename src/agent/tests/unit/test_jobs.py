"""JOB-1: jobs on a schedule. A member asks, Marcel keeps the job in their folder, and runs it on time.

The clock is fixed in every test. The family lives in Brussels.
"""

import json
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai_harness.memory import InMemoryMemoryStore

from marcel_agent import jobs as jobs_module
from marcel_agent.agent import Kept, MarcelAgent, MemberDeps, build_agent
from marcel_agent.config import Settings
from marcel_agent.jobs import LONGEST_INSTRUCTION, MOST_JOBS, Job, Jobs, Outcome, UnreadableJobsError
from tests.unit.test_files import ANN, BEN, _next, ordinary_permissions  # noqa: F401  (a fixture)

pytestmark = pytest.mark.anyio

BRUSSELS = 'Europe/Brussels'
# Tuesday 15 December 2026, 10:00 in Brussels.
NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def members(tmp_path: Path) -> Path:
    folder = tmp_path / 'data' / 'members'
    folder.mkdir(parents=True, mode=0o700)
    return folder


def jobs_in(members: Path, clock: Callable[[], datetime] | None = None) -> Jobs:
    return Jobs(members, BRUSSELS, now=clock or Clock())


def marcel(members: Path, jobs: Jobs) -> MarcelAgent:
    return build_agent(
        Settings(data_dir=members.parent, timezone=BRUSSELS),
        memory_store=InMemoryMemoryStore(),
        toolsets=[],
        kept=Kept(jobs=jobs),
    )


async def ask(agent: MarcelAgent, deps: MemberDeps, *calls: tuple[str, dict[str, object]]) -> str:
    """One turn in which the model makes these calls, then answers with what they said."""
    with agent.override(model=FunctionModel(lambda messages, info: _next(messages, calls))):
        result = await agent.run('Please', deps=deps)
    assert isinstance(result.output, str), result.output
    return result.output


def schedule(instruction: str, first_time: str, repeat: str = 'once') -> tuple[str, dict[str, object]]:
    return ('schedule_job', {'instruction': instruction, 'first_time': first_time, 'repeat': repeat})


BINS = 'Remind Ann to put the bins out.'


# Asking for a job.


async def test_marcel_keeps_a_job_the_member_asks_for_in_their_own_folder(members: Path) -> None:
    jobs = jobs_in(members)

    answer = await ask(marcel(members, jobs), ANN, schedule(BINS, '2026-12-21 08:00', 'weekly'))

    [job] = jobs.of('ann')
    assert answer == f'Done: every Monday at 08:00, first on Monday 21 December 2026. Its id is {job.id}.'
    assert (job.instruction, job.at, job.repeat) == (BINS, datetime(2026, 12, 21, 8, 0), 'weekly')
    kept = members / 'ann' / 'jobs.json'
    assert json.loads(kept.read_text()) == {
        'jobs': [{'id': job.id, 'instruction': BINS, 'at': '2026-12-21T08:00', 'repeat': 'weekly'}],
        'outcomes': [],
        'phone': {},
    }
    assert kept.stat().st_mode & 0o777 == 0o600
    assert (members / 'ann').stat().st_mode & 0o777 == 0o700
    assert jobs.of('ben') == []


async def test_each_kind_of_repeat_is_said_back_plainly(members: Path) -> None:
    jobs = jobs_in(members)

    answers = await ask(
        marcel(members, jobs),
        ANN,
        schedule('Check the parcel.', '2026-12-16T09:30'),
        schedule('Say good morning.', '2026-12-16 07:00', 'daily'),
    )

    once, daily = jobs.of('ann')
    assert answers == (
        f'Done: once, on Wednesday 16 December 2026 at 09:30. Its id is {once.id}.\n---\n'
        f'Done: every day at 07:00, first on Wednesday 16 December 2026. Its id is {daily.id}.'
    )


@pytest.mark.parametrize(
    ('first_time', 'repeat', 'refusal'),
    [
        ('2026-12-15 09:59', 'once', 'That time has passed: it is now Tuesday 15 December 2026, 10:00.'),
        ('next Monday', 'once', 'Give the time as 2026-12-21 08:00, where the family lives.'),
        ('2026-12-21 08:00', 'hourly', 'A job runs once, daily, weekly or on weekdays.'),
    ],
)
async def test_a_job_marcel_cannot_keep_is_refused_with_the_reason(
    members: Path, first_time: str, repeat: str, refusal: str
) -> None:
    jobs = jobs_in(members)

    answer = await ask(marcel(members, jobs), ANN, schedule(BINS, first_time, repeat))

    assert answer == refusal
    assert jobs.of('ann') == []
    assert not (members / 'ann' / 'jobs.json').exists()


async def test_an_instruction_too_long_to_be_a_job_is_refused(members: Path) -> None:
    jobs = jobs_in(members)

    answer = await ask(marcel(members, jobs), ANN, schedule('x' * 1001, '2026-12-21 08:00'))

    assert answer == 'Keep the instruction under 1000 characters.'
    assert jobs.of('ann') == []


async def test_a_member_has_at_most_twenty_jobs(members: Path) -> None:
    jobs = jobs_in(members)
    for number in range(MOST_JOBS):
        jobs.add('ann', f'Job {number}', datetime(2026, 12, 21, 8, 0), 'once')

    answer = await ask(marcel(members, jobs), ANN, schedule(BINS, '2026-12-21 08:00'))

    assert answer == 'You already have 20 jobs, the most there can be. Cancel one first.'
    assert len(jobs.of('ann')) == MOST_JOBS


async def test_a_member_lists_and_cancels_their_own_jobs_only(members: Path) -> None:
    jobs = jobs_in(members)
    bins = jobs.add('ann', BINS, datetime(2026, 12, 21, 8, 0), 'weekly')
    parcel = jobs.add('ann', 'Check the parcel.', datetime(2026, 12, 16, 9, 30), 'once')
    bens = jobs.add('ben', 'Water the plants.', datetime(2026, 12, 16, 18, 0), 'daily')

    listed = await ask(marcel(members, jobs), ANN, ('list_jobs', {}))
    cancelled = await ask(
        marcel(members, jobs), ANN, ('cancel_job', {'job_id': bins.id}), ('cancel_job', {'job_id': bens.id})
    )

    assert listed == (
        f'{bins.id}: every Monday at 08:00, next on Monday 21 December 2026. {BINS}\n'
        f'{parcel.id}: once, on Wednesday 16 December 2026 at 09:30. Check the parcel.'
    )
    assert cancelled == f'Cancelled {bins.id}.\n---\nThere is no job {bens.id}.'
    assert jobs.of('ann') == [parcel]
    assert jobs.of('ben') == [bens]


async def test_marcel_is_told_that_its_own_reminders_stand_in_no_calendar(members: Path) -> None:
    """Asked what is on a day, Marcel looked only in the phone's calendar and missed the reminder it had set itself
    (MAR-351). The phone's calendar says the same of itself (test_phone_calendar.py)."""
    offered: dict[str, str | None] = {}

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.update({tool.name: tool.description for tool in info.function_tools})
        return ModelResponse(parts=[TextPart('ok')])

    agent = marcel(members, jobs_in(members))
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Hello', deps=ANN)

    told = ' '.join((offered['list_jobs'] or '').split())
    assert told == (
        "The jobs the person has asked you to do later, reminders among them: each one's id, when it runs, and what "
        'it does. They stand only here, in no calendar and no other list of reminders: whenever you look up what '
        "the person has planned or has to do, look here as well. For the family's owner, the jobs of the whole "
        'family too.'
    )


async def test_with_no_jobs_the_list_says_so(members: Path) -> None:
    assert await ask(marcel(members, jobs_in(members)), BEN, ('list_jobs', {})) == 'There are no jobs.'


# When a job is due, and when it runs next.


def test_only_jobs_whose_time_has_come_are_due_for_every_member(members: Path) -> None:
    clock = Clock()
    jobs = jobs_in(members, clock)
    late = jobs.add('ann', 'Late.', datetime(2026, 12, 15, 10, 0), 'once')
    jobs.add('ann', 'Later.', datetime(2026, 12, 15, 10, 1), 'once')
    bens = jobs.add('ben', 'Now.', datetime(2026, 12, 15, 10, 0), 'daily')
    clock.now = datetime(2026, 12, 15, 9, 0, 30, tzinfo=UTC)

    assert (jobs.members(), jobs.due_of('ann'), jobs.due_of('ben')) == (['ann', 'ben'], [late], [bens])


def test_a_job_that_ran_once_is_gone_and_a_repeating_one_moves_on(members: Path) -> None:
    jobs = jobs_in(members)
    once = jobs.add('ann', 'Once.', datetime(2026, 12, 15, 10, 0), 'once')
    daily = jobs.add('ann', 'Daily.', datetime(2026, 12, 15, 10, 0), 'daily')

    assert jobs.start('ann', once) is not None
    assert jobs.start('ann', daily) is not None

    assert jobs.of('ann') == [Job(id=daily.id, instruction='Daily.', at=datetime(2026, 12, 16, 10, 0), repeat='daily')]


def test_a_job_missed_while_the_server_was_down_runs_once_and_then_keeps_its_time(members: Path) -> None:
    clock = Clock(datetime(2026, 12, 10, 6, 0, tzinfo=UTC))
    jobs = jobs_in(members, clock)
    job = jobs.add('ann', 'Good morning.', datetime(2026, 12, 10, 8, 0), 'daily')
    clock.now = datetime(2026, 12, 15, 11, 0, tzinfo=UTC)

    assert jobs.due_of('ann') == [job]
    jobs.start('ann', job)

    assert jobs.due_of('ann') == []
    [moved] = jobs.of('ann')
    assert moved.at == datetime(2026, 12, 16, 8, 0)


def test_a_weekly_job_keeps_its_hour_on_the_clock_when_summer_time_starts(members: Path) -> None:
    clock = Clock(datetime(2027, 3, 22, 6, 0, tzinfo=UTC))
    jobs = jobs_in(members, clock)
    job = jobs.add('ann', BINS, datetime(2027, 3, 22, 8, 0), 'weekly')
    # 08:00 in Brussels in winter is 07:00 in UTC.
    clock.now = datetime(2027, 3, 22, 7, 0, tzinfo=UTC)
    jobs.start('ann', jobs.due_of('ann')[0])
    [moved] = jobs.of('ann')

    # In summer, 08:00 in Brussels is 06:00 in UTC: due then, not an hour later.
    clock.now = datetime(2027, 3, 29, 5, 59, tzinfo=UTC)
    not_yet = jobs.due_of('ann')
    clock.now = datetime(2027, 3, 29, 6, 0, tzinfo=UTC)

    assert job.at == datetime(2027, 3, 22, 8, 0)
    assert moved.at == datetime(2027, 3, 29, 8, 0)
    assert not_yet == []
    assert jobs.due_of('ann') == [moved]


def test_a_job_cancelled_while_it_ran_stays_cancelled(members: Path) -> None:
    jobs = jobs_in(members)
    job = jobs.add('ann', 'Daily.', datetime(2026, 12, 15, 10, 0), 'daily')
    jobs.cancel('ann', job.id)

    assert jobs.start('ann', job) is None
    assert jobs.of('ann') == []


def test_a_skipped_job_moves_on_like_one_that_runs_and_says_at_once_why_it_did_not(members: Path) -> None:
    jobs = jobs_in(members)
    once = jobs.add('ann', 'Once.', datetime(2026, 12, 15, 10, 0), 'once')
    daily = jobs.add('ann', 'Daily.', datetime(2026, 12, 15, 10, 0), 'daily')

    jobs.skip('ann', once, 'Once was missed.', phone='It is not done.')
    jobs.skip('ann', daily, 'Daily was missed.', phone='Nor is this.')
    # Cancelled meanwhile: there is nothing to say of it any more.
    jobs.skip('ann', once, 'Once was missed again.', phone='It is not done.')

    assert jobs.of('ann') == [Job(id=daily.id, instruction='Daily.', at=datetime(2026, 12, 16, 10, 0), repeat='daily')]
    first, second = jobs.outcomes('ann')
    assert first == Outcome(first.id, 'Once.', 'Once was missed.')
    assert second == Outcome(second.id, 'Daily.', 'Daily was missed.')
    assert jobs.phone_waits('ann') == {first.id: 'It is not done.', second.id: 'Nor is this.'}


def test_a_folder_that_is_not_a_members_has_no_jobs(members: Path) -> None:
    jobs = jobs_in(members)
    (members / '.memory-operations.json').write_text('[]')
    (members / 'ann').mkdir()

    assert jobs.members() == []
    with pytest.raises(ValueError, match=r"^the member id '\.\./ann' cannot name a folder$"):
        jobs.of('../ann')


async def test_a_job_is_kept_to_the_minute_on_the_familys_clock_and_runs_once_unless_asked(members: Path) -> None:
    clock = Clock(datetime(2026, 12, 15, 9, 0, 30, tzinfo=UTC))
    jobs = jobs_in(members, clock)

    answer = await ask(
        marcel(members, jobs),
        ANN,
        ('schedule_job', {'instruction': 'Now.', 'first_time': '2026-12-15 10:00'}),
        ('schedule_job', {'instruction': 'Later.', 'first_time': '2026-12-21T08:00:45.5+01:00'}),
    )

    now, later = jobs.of('ann')
    assert answer.startswith('Done: once, on Tuesday 15 December 2026 at 10:00.')
    assert (now.at, now.repeat) == (datetime(2026, 12, 15, 10, 0), 'once')
    assert (later.at, later.repeat) == (datetime(2026, 12, 21, 8, 0), 'once')
    assert jobs.add('ann', 'Kept as given.', datetime(2026, 12, 21, 8, 0, 45, 5), 'once').at == datetime(
        2026, 12, 21, 8, 0
    )


def test_a_time_given_with_its_time_zone_is_kept_on_the_familys_clock(members: Path) -> None:
    in_brussels, far_east = jobs_in(members), Jobs(members, 'Pacific/Kiritimati', now=Clock())
    seven_in_london = datetime(2026, 12, 21, 7, 0, tzinfo=UTC)

    # 07:00 in UTC is 08:00 in Brussels in winter, and 21:00 on Kiritimati, whatever this computer's own zone.
    assert in_brussels.add('ann', 'Seven in London.', seven_in_london, 'once').at == datetime(2026, 12, 21, 8, 0)
    assert far_east.add('ben', 'Seven in London.', seven_in_london, 'once').at == datetime(2026, 12, 21, 21, 0)


def test_an_instruction_of_exactly_the_longest_length_is_kept_with_a_short_id(members: Path) -> None:
    job = jobs_in(members).add('ann', 'x' * LONGEST_INSTRUCTION, datetime(2026, 12, 21, 8, 0), 'once')

    assert len(job.instruction) == LONGEST_INSTRUCTION
    assert re.fullmatch(r'job-[0-9a-f]{6}', job.id)


def test_without_a_clock_of_its_own_the_job_list_tells_the_real_time(members: Path) -> None:
    before = datetime.now(UTC).replace(tzinfo=None, second=0, microsecond=0)

    now = Jobs(members, 'UTC').now()

    assert before <= now <= before + timedelta(minutes=1)


def test_the_time_is_told_to_the_minute(members: Path) -> None:
    jobs = Jobs(members, BRUSSELS, now=lambda: datetime(2026, 12, 21, 7, 30, 59, 999_999, tzinfo=UTC))

    assert jobs.now() == datetime(2026, 12, 21, 8, 30)


# What a job did, kept until it is in the member's conversation (JOB-2).


def test_a_started_job_is_kept_as_started_until_it_is_finished_and_told(members: Path) -> None:
    jobs = jobs_in(members)
    once = jobs.add('ann', 'Once.', datetime(2026, 12, 15, 10, 0), 'once')
    daily = jobs.add('ann', 'Daily.', datetime(2026, 12, 15, 10, 0), 'daily')

    first, second = jobs.start('ann', once), jobs.start('ann', daily)
    assert first is not None and second is not None
    started = jobs.outcomes('ann')
    jobs.finish('ann', second, 'Done daily.')
    # A restart in between: what was kept is read anew.
    again = jobs_in(members)
    finished = again.outcomes('ann')
    again.forget('ann', [second])

    assert started == [Outcome(first, 'Once.', None), Outcome(second, 'Daily.', None)]
    assert finished == [Outcome(first, 'Once.', None), Outcome(second, 'Daily.', 'Done daily.')]
    assert again.outcomes('ann') == [Outcome(first, 'Once.', None)]
    assert first != second
    # Long enough that no two runs ever share one: a note is known by it for as long as the conversation is
    # kept, and one taken for an earlier run's would be lost (MAR-39).
    assert re.fullmatch(r'run-[0-9a-f]{32}', first)
    assert [job.instruction for job in again.of('ann')] == ['Daily.']
    assert again.members() == ['ann']


def test_what_the_phone_is_to_be_told_is_kept_until_it_is_told_whatever_else_changes(members: Path) -> None:
    jobs = jobs_in(members)
    once = jobs.add('ann', 'Once.', datetime(2026, 12, 15, 10, 0), 'once')
    daily = jobs.add('ann', 'Daily.', datetime(2026, 12, 15, 10, 0), 'daily')
    first, second = jobs.start('ann', once), jobs.start('ann', daily)
    assert first is not None and second is not None

    before = jobs.phone_waits('ann')
    jobs.finish('ann', first, 'Done once.', phone='It is done.')
    jobs.finish('ann', second, 'Not done daily.', phone='It is not done.')
    # Every other change of the file, and a restart.
    jobs.forget('ann', [first, second])
    other = jobs.add('ann', 'Other.', datetime(2026, 12, 15, 11, 0), 'once')
    jobs.start('ann', other)
    cancelled = jobs.cancel('ann', daily.id)
    assert cancelled is not None
    jobs.put_back('ann', cancelled)
    again = jobs_in(members)
    waits = again.phone_waits('ann')
    again.phone_told('ann', [first])

    assert before == {}
    assert waits == {first: 'It is done.', second: 'It is not done.'}
    assert again.phone_waits('ann') == {second: 'It is not done.'}
    assert [told.instruction for told in again.outcomes('ann')] == ['Other.']
    assert {job.instruction for job in again.of('ann')} == {'Daily.'}


def test_a_job_list_kept_before_it_said_what_the_phone_is_to_be_told_is_still_read(members: Path) -> None:
    (members / 'ann').mkdir()
    old = {'jobs': [], 'outcomes': [{'id': 'run-1', 'instruction': 'Old.', 'text': 'Done.'}]}
    (members / 'ann' / 'jobs.json').write_text(json.dumps(old))

    jobs = jobs_in(members)

    assert jobs.outcomes('ann') == [Outcome('run-1', 'Old.', 'Done.')]
    assert jobs.phone_waits('ann') == {}


def test_a_member_with_only_something_to_tell_still_counts(members: Path) -> None:
    jobs = jobs_in(members)
    once = jobs.add('ann', 'Once.', datetime(2026, 12, 15, 10, 0), 'once')
    jobs.start('ann', once)

    assert jobs.of('ann') == []
    assert jobs.members() == ['ann']
    assert jobs.due_of('ann') == []


def test_a_job_list_kept_before_jobs_had_outcomes_is_still_read(members: Path) -> None:
    (members / 'ann').mkdir()
    old = [{'id': 'job-abc123', 'instruction': 'Old.', 'at': '2026-12-16T08:00', 'repeat': 'weekly'}]
    (members / 'ann' / 'jobs.json').write_text(json.dumps(old))

    jobs = jobs_in(members)

    assert jobs.of('ann') == [Job('job-abc123', 'Old.', datetime(2026, 12, 16, 8, 0), 'weekly')]
    assert jobs.outcomes('ann') == []


@pytest.mark.parametrize(
    'kept',
    [
        'not a job list',
        '{"jobs": [{"id": "job-1", "instruction": "X.", "at": "2026-12-16T08:00", "repeat": "hourly"}],'
        ' "outcomes": []}',
        '{"jobs": [{"id": "job-1", "instruction": "X.", "at": "tomorrow", "repeat": "once"}], "outcomes": []}',
        '{"jobs": [{"id": "job-1"}], "outcomes": []}',
        '{"jobs": [], "outcomes": [{"id": "run-1"}]}',
        '{"jobs": [], "outcomes": [], "phone": ["run-1"]}',
        '{"jobs": 3}',
        '[3]',
    ],
)
def test_a_job_file_that_cannot_be_read_says_whose_it_is(members: Path, kept: str) -> None:
    (members / 'ann').mkdir()
    (members / 'ann' / 'jobs.json').write_text(kept)

    with pytest.raises(UnreadableJobsError, match=r"^ann's jobs cannot be read$"):
        jobs_in(members).of('ann')


def test_jobs_added_from_two_threads_at_once_are_all_kept(members: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Marcel's job tools run on a worker thread while the job loop writes the same file.
    jobs = jobs_in(members)
    start = threading.Barrier(2)
    write = jobs_module.write_whole

    def slow_write(path: Path, data: bytes) -> None:
        # Wide enough that two changes made at once would overlap, unless one waits for the other.
        time.sleep(0.002)
        write(path, data)

    monkeypatch.setattr(jobs_module, 'write_whole', slow_write)

    def add_ten(name: str) -> None:
        start.wait()
        for number in range(10):
            jobs.add('ann', f'{name} {number}.', datetime(2026, 12, 21, 8, 0), 'once')

    threads = [threading.Thread(target=add_ten, args=(name,)) for name in ('Left', 'Right')]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(jobs.of('ann')) == 20


def test_a_job_file_that_cannot_be_opened_says_whose_it_is(members: Path) -> None:
    (members / 'ann').mkdir()
    (members / 'ann' / 'jobs.json').mkdir()

    with pytest.raises(UnreadableJobsError, match=r"^ann's jobs cannot be read$"):
        jobs_in(members).of('ann')


def test_each_thing_the_job_loop_keeps_is_one_write_with_no_other_change_in_between(
    members: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = jobs_in(members)
    run = jobs.start('ann', jobs.add('ann', 'Once.', datetime(2026, 12, 15, 10, 0), 'once'))
    assert run is not None
    late = jobs.add('ann', 'Late.', datetime(2026, 12, 15, 10, 0), 'once')
    write = jobs_module.write_whole
    others_wait: list[bool] = []

    def watched(path: Path, data: bytes) -> None:
        others_wait.append(jobs.changing.locked())
        write(path, data)

    monkeypatch.setattr(jobs_module, 'write_whole', watched)

    # In two writes, a stop in between would leave a job that is done and a phone never told (MAR-73).
    jobs.finish('ann', run, 'Done.', phone='It is done.')
    jobs.forget('ann', [run])
    jobs.phone_told('ann', [run])
    # Nor may a job that is not run ever be kept as started (MAR-74).
    jobs.skip('ann', late, 'Missed.', phone='It is not done.')

    assert others_wait == [True, True, True, True]


# Every weekday: Monday to Friday, not at the weekend (MAR-213).


def run_at(jobs: Jobs, clock: Clock, member: str, job: Job) -> Job:
    """The job's time comes on the family's clock; it runs, and what it is next is returned."""
    clock.now = job.at.replace(tzinfo=ZoneInfo(BRUSSELS)).astimezone(UTC)
    assert jobs.start(member, job) is not None
    [moved] = jobs.of(member)
    return moved


def test_a_job_every_weekday_runs_monday_to_friday_and_not_at_the_weekend(members: Path) -> None:
    clock = Clock(datetime(2026, 12, 17, 9, 0, tzinfo=UTC))
    jobs = jobs_in(members, clock)
    job = jobs.add('ann', 'Overview.', datetime(2026, 12, 18, 7, 0), 'weekdays')

    runs = []
    for _ in range(6):
        runs.append(job.at)
        job = run_at(jobs, clock, 'ann', job)

    assert runs == [
        datetime(2026, 12, 18, 7, 0),  # Friday
        datetime(2026, 12, 21, 7, 0),  # Monday, after the weekend
        datetime(2026, 12, 22, 7, 0),
        datetime(2026, 12, 23, 7, 0),
        datetime(2026, 12, 24, 7, 0),
        datetime(2026, 12, 25, 7, 0),
    ]
    assert job.at == datetime(2026, 12, 28, 7, 0)  # Monday again, next week


def test_a_weekday_job_keeps_its_hour_across_the_clock_change(members: Path) -> None:
    # Summer time starts on Sunday 28 March 2027, in Brussels.
    clock = Clock(datetime(2027, 3, 26, 5, 0, tzinfo=UTC))
    jobs = jobs_in(members, clock)
    job = jobs.add('ann', 'Overview.', datetime(2027, 3, 26, 7, 0), 'weekdays')

    friday = run_at(jobs, clock, 'ann', job)
    assert friday.at == datetime(2027, 3, 29, 7, 0)  # Monday, the first day after the change

    # 07:00 in summer time is 05:00 in UTC: due then, not an hour later and not an hour earlier.
    clock.now = datetime(2027, 3, 29, 4, 59, tzinfo=UTC)
    assert jobs.due_of('ann') == []
    clock.now = datetime(2027, 3, 29, 5, 0, tzinfo=UTC)
    assert [due.at for due in jobs.due_of('ann')] == [datetime(2027, 3, 29, 7, 0)]


def test_a_weekday_job_kept_on_a_weekend_first_runs_on_the_monday(members: Path) -> None:
    jobs = jobs_in(members)

    job = jobs.add('ann', BINS, datetime(2026, 12, 19, 7, 0), 'weekdays')

    assert job.at == datetime(2026, 12, 21, 7, 0)
    assert job.said() == 'every weekday at 07:00'


def test_a_weekday_job_is_said_back_as_every_weekday(members: Path) -> None:
    job = Job(id='job-abc123', instruction=BINS, at=datetime(2026, 12, 21, 7, 0), repeat='weekdays')

    assert job.added() == f'Job added: every weekday at 07:00, first on Monday 21 December 2026. {BINS}'
    assert job.listed() == f'job-abc123: every weekday at 07:00, next on Monday 21 December 2026. {BINS}'
