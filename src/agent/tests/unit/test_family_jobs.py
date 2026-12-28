"""JOB-6: jobs of the whole family, kept as data at the top of the data folder.

Only the owner adds or cancels one; the owner is told what it did, and their daily limit pays. Through the
app's endpoint, with the scripted model and the test's clock (Sunday 13 December 2026, 09:00).
"""

import json
import logging
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from marcel_agent import jobs as jobs_module
from marcel_agent.job_runs import JOB_DONE, JOB_FAILED
from marcel_agent.jobs import FAMILY, MOST_JOBS, Outcome, UnreadableJobsError
from tests.support.app_driver import AppDriver, start_marcel
from tests.unit.test_job_lines import Call, asked, failing_after, lines_in
from tests.unit.test_job_runs import ANNS_PHONE, BENS_PHONE, NOW, job_notes, stored_notes

MENU = 'Make the menu for the week.'
MONDAY = datetime(2026, 12, 14, 8, 0)


@pytest.fixture
def two_owners() -> Iterator[AppDriver]:
    with start_marcel() as marcel:
        marcel.family.change('ben', role='owner')
        yield marcel


def family_file(marcel: AppDriver) -> Path:
    return marcel.jobs.members_dir.parent / 'family-jobs.json'


def schedule(**more: object) -> Call:
    first = {'instruction': MENU, 'first_time': '2026-12-14 08:00', 'repeat': 'weekly'}
    return ('schedule_job', {**first, 'for_the_family': True, **more})


def told(events: list[dict[str, Any]]) -> list[str]:
    """What the job tools answered Marcel."""
    return [event['content'] for event in events if event['type'] == 'TOOL_CALL_RESULT']


def asked_by_ben(marcel: AppDriver, *calls: Call) -> list[dict[str, Any]]:
    return asked(marcel, *calls, token='ben-app-token')


def phones(marcel: AppDriver) -> None:
    for name, address in (('ann', ANNS_PHONE), ('ben', BENS_PHONE)):
        headers = {'Authorization': f'Bearer {name}-app-token'}
        response = marcel.client.put('/push', json={'address': address, 'sandbox': True}, headers=headers)
        assert response.status_code == 204, response.text


# Who may add, see and cancel one.


def test_the_owner_adds_a_job_for_the_family_and_it_is_kept_apart_from_their_own(marcel: AppDriver) -> None:
    events = asked(marcel, schedule())

    [job] = marcel.jobs.of(FAMILY)
    when = 'every Monday at 08:00, first on Monday 14 December 2026'
    assert told(events) == [f'Done, for the family: {when}. Its id is {job.id}.']
    assert lines_in(events) == [f'Family job added: {when}. {MENU}']
    kept = {'id': job.id, 'instruction': MENU, 'at': '2026-12-14T08:00', 'repeat': 'weekly', 'by': 'ann'}
    assert json.loads(family_file(marcel).read_text()) == {'jobs': [kept], 'outcomes': [], 'phone': {}}
    assert family_file(marcel).stat().st_mode & 0o777 == 0o600
    assert marcel.jobs.of('ann') == []


@pytest.mark.parametrize('role', ['member', 'parent'])
def test_nobody_but_the_owner_can_add_see_or_cancel_a_job_of_the_family(marcel: AppDriver, role: Any) -> None:
    marcel.family.change('ben', role=role)
    kept = marcel.jobs.add('ann', MENU, MONDAY, 'weekly', family=True)

    events = asked_by_ben(marcel, schedule(), ('list_jobs', {}), ('cancel_job', {'job_id': kept.id}))

    assert told(events) == [
        "Only the family's owner can add a job for the family.",
        'There are no jobs.',
        f'There is no job {kept.id}.',
    ]
    assert lines_in(events) == []
    assert marcel.jobs.of(FAMILY) == [kept]
    assert marcel.jobs.of('ben') == []


def test_the_owner_sees_the_familys_jobs_after_their_own(marcel: AppDriver) -> None:
    familys = marcel.jobs.add('ann', MENU, MONDAY, 'weekly', family=True)
    own = marcel.jobs.add('ann', 'Say hello.', MONDAY, 'once')

    [listed] = told(asked(marcel, ('list_jobs', {})))

    assert listed == (
        f'{own.id}: once, on Monday 14 December 2026 at 08:00. Say hello.\n'
        f'{familys.id}, for the family: every Monday at 08:00, next on Monday 14 December 2026. {MENU}'
    )


def test_the_owner_cancels_a_job_of_the_family(two_owners: AppDriver) -> None:
    """Also one another owner added: it is the family's."""
    job = two_owners.jobs.add('ann', MENU, MONDAY, 'weekly', family=True)

    events = asked_by_ben(two_owners, ('cancel_job', {'job_id': job.id}))

    assert told(events) == [f'Cancelled {job.id}.']
    assert lines_in(events) == [f'Family job cancelled: every Monday at 08:00. {MENU}']
    assert two_owners.jobs.of(FAMILY) == []


def test_a_job_that_is_nobodys_cannot_be_cancelled_by_the_owner(marcel: AppDriver) -> None:
    assert told(asked(marcel, ('cancel_job', {'job_id': 'job-none'}))) == ['There is no job job-none.']


def test_a_turn_that_fails_takes_back_what_it_changed_in_the_familys_jobs(marcel: AppDriver) -> None:
    kept = marcel.jobs.add('ann', 'Order the milk.', MONDAY, 'daily', family=True)

    asked(marcel, model=failing_after(schedule(), ('cancel_job', {'job_id': kept.id})))

    assert marcel.jobs.of(FAMILY) == [kept]
    assert marcel.jobs.of('ann') == []


def test_the_family_has_at_most_twenty_jobs_whatever_the_owner_has(marcel: AppDriver) -> None:
    for _ in range(MOST_JOBS):
        marcel.jobs.add('ann', MENU, MONDAY, 'once')
    for _ in range(MOST_JOBS):
        marcel.jobs.add('ann', MENU, MONDAY, 'once', family=True)

    refused = 'The family already has 20 jobs, the most there can be. Cancel one first.'
    assert told(asked(marcel, schedule())) == [refused]
    assert len(marcel.jobs.of(FAMILY)) == MOST_JOBS


# Running one.


def test_a_job_of_the_family_runs_as_the_owner_and_only_the_owner_is_told(marcel: AppDriver) -> None:
    phones(marcel)
    job = marcel.jobs.add('ann', MENU, NOW, 'weekly', family=True)

    marcel.run_due_jobs()
    marcel.run_due_jobs()

    [note] = job_notes(marcel)
    assert note['instruction'] == MENU
    assert stored_notes(marcel, 'ben') == []
    assert [(to.address, body) for to, _, body in marcel.pushed] == [(ANNS_PHONE, JOB_DONE)]
    [moved] = marcel.jobs.of(FAMILY)
    assert (moved.id, moved.at, moved.by) == (job.id, datetime(2026, 12, 20, 9, 0), 'ann')
    assert (marcel.jobs.outcomes('ann'), marcel.jobs.phone_waits('ann')) == ([], {})


def test_a_job_of_the_family_that_runs_once_is_gone_after_it(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', MENU, NOW, 'once', family=True)

    marcel.run_due_jobs()

    assert len(job_notes(marcel)) == 1
    assert marcel.jobs.of(FAMILY) == []


def test_a_job_of_the_family_waits_for_its_time(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', MENU, MONDAY, 'once', family=True)

    marcel.run_due_jobs()
    before = marcel.model.sent[:]
    marcel.clock.passes(hours=23)
    marcel.run_due_jobs()

    assert before == []
    assert len(marcel.model.sent) == 1


@pytest.mark.parametrize(('spent_out', 'ran'), [('ann', 0), ('ben', 1)])
def test_the_owners_daily_limit_pays(marcel: AppDriver, spent_out: str, ran: int) -> None:
    phones(marcel)
    marcel.family.change(spent_out, daily_budget_usd=Decimal('0'))
    marcel.jobs.add('ann', MENU, NOW, 'once', family=True)

    marcel.run_due_jobs()

    assert len(marcel.model.sent) == ran
    assert [body for _, _, body in marcel.pushed] == [JOB_DONE if ran else JOB_FAILED]


def test_the_owners_own_jobs_and_the_familys_run_in_one_round_and_are_told_once(marcel: AppDriver) -> None:
    phones(marcel)
    marcel.jobs.add('ann', 'Say hello.', NOW, 'once')
    marcel.jobs.add('ann', MENU, NOW, 'once', family=True)

    marcel.run_due_jobs()

    assert [note['instruction'] for note in job_notes(marcel)] == ['Say hello.', MENU]
    assert len(marcel.pushed) == 1


def test_a_job_of_the_family_that_runs_leaves_the_owners_own_jobs_as_they_are(marcel: AppDriver) -> None:
    own = marcel.jobs.add('ann', 'Say hello.', MONDAY, 'once')
    marcel.jobs.add('ann', MENU, NOW, 'weekly', family=True)

    marcel.run_due_jobs()

    assert marcel.jobs.of('ann') == [own]


def test_with_two_owners_it_runs_for_the_one_who_added_it(two_owners: AppDriver) -> None:
    two_owners.jobs.add('ben', MENU, NOW, 'once', family=True)

    two_owners.run_due_jobs()

    assert len(stored_notes(two_owners, 'ben')) == 1
    assert stored_notes(two_owners, 'ann') == []


def test_it_goes_on_for_another_owner_when_the_one_who_added_it_no_longer_is_one(two_owners: AppDriver) -> None:
    two_owners.jobs.add('ben', MENU, NOW, 'weekly', family=True)
    two_owners.family.change('ben', role='member')

    two_owners.run_due_jobs()

    assert len(stored_notes(two_owners, 'ann')) == 1
    assert stored_notes(two_owners, 'ben') == []
    assert len(two_owners.jobs.of(FAMILY)) == 1


def test_in_a_family_without_an_owner_it_waits_and_holds_up_nobodys_own_jobs(marcel: AppDriver) -> None:
    job = marcel.jobs.add('ann', MENU, NOW, 'once', family=True)
    marcel.jobs.add('ben', 'Say hello.', NOW, 'once')
    # Marcel itself never leaves a family without one; a file made by hand can.
    kept = marcel.family._path
    kept.write_text(kept.read_text().replace('"owner"', '"parent"'))

    marcel.run_due_jobs()

    assert len(stored_notes(marcel, 'ben')) == 1
    assert marcel.jobs.of(FAMILY) == [job]


def test_a_job_of_the_family_that_was_missed_is_noted_and_not_run(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', MENU, NOW, 'weekly', family=True)
    marcel.clock.passes(hours=4)

    marcel.run_due_jobs()

    assert marcel.model.sent == []
    [note] = job_notes(marcel)
    assert note['text'] == f'This job was missed: it was due on Sunday 13 December at 09:00. {MENU}'
    [moved] = marcel.jobs.of(FAMILY)
    assert moved.at == datetime(2026, 12, 20, 9, 0)


def test_a_job_of_the_family_cancelled_just_before_it_starts_does_not_run(marcel: AppDriver) -> None:
    job = marcel.jobs.add('ann', MENU, NOW, 'once', family=True)
    marcel.jobs.cancel(FAMILY, job.id)

    assert marcel.jobs.start('ann', job) is None
    assert marcel.jobs.outcomes('ann') == []


def test_a_started_job_is_kept_with_the_owner_before_the_familys_list_moves_on(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stop between the two writes may tell of a run twice, and never loses one."""
    job = marcel.jobs.add('ann', MENU, NOW, 'once', family=True)
    write = jobs_module.write_whole

    def full(path: Path, content: bytes) -> None:
        if path == family_file(marcel):
            raise OSError('No space left on device')
        write(path, content)

    monkeypatch.setattr(jobs_module, 'write_whole', full)
    with pytest.raises(OSError, match='No space left'):
        marcel.jobs.start('ann', job)

    [started] = marcel.jobs.outcomes('ann')
    assert started == Outcome(started.id, MENU, None)
    assert marcel.jobs.of(FAMILY) == [job]


def test_a_file_of_the_familys_jobs_that_cannot_be_read_holds_up_nobodys_own_jobs(
    marcel: AppDriver, caplog: pytest.LogCaptureFixture
) -> None:
    family_file(marcel).write_text('not JSON')
    marcel.jobs.add('ann', 'Say hello.', NOW, 'once')

    with caplog.at_level(logging.ERROR, logger='marcel_agent.job_runs'):
        marcel.run_due_jobs()

    assert [note['instruction'] for note in job_notes(marcel)] == ['Say hello.']
    assert [record.getMessage() for record in caplog.records] == ["the family's jobs cannot be read; they are skipped"]
    with pytest.raises(UnreadableJobsError):
        marcel.jobs.of(FAMILY)
