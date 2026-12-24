"""JOB-1: jobs on a schedule.

A member asks ("remind me every Monday at 8 to put the bins out"), and Marcel keeps the job in the
member's own folder, members/<id>/jobs.json, so it survives a restart. A job runs once, every day
or every week, at a time on the clock where the family lives, so it keeps its hour when summer time
starts or ends. A job missed while the server was down is due once when it is back, then keeps its
time. The same file keeps what each started job did until it is in the member's conversation
(JOB-2), and what the member's phone is still to be told of it (MAR-73). Running a job, and deciding
when it is too late to run, is `job_runs.py`'s work; this module keeps the list.
"""

import functools
import json
import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Concatenate, Literal
from zoneinfo import ZoneInfo

from marcel_agent.files import folder_of, write_whole
from marcel_agent.words import ENGLISH, Language, Said, day, weekday

MOST_JOBS = 20
"""Jobs a member may have at once."""

LONGEST_INSTRUCTION = 1000
"""Characters a job's instruction may have."""

type Repeat = Literal['once', 'daily', 'weekly']

_REPEATS: dict[str, Repeat] = {'once': 'once', 'daily': 'daily', 'weekly': 'weekly'}
_STEP: dict[Repeat, timedelta] = {'daily': timedelta(days=1), 'weekly': timedelta(days=7)}
_FILE = 'jobs.json'

JOB_LINE = 'job_change'
"""The kind of line the app shows when a job is added or cancelled (JOB-3)."""


def job_line(line_id: str, text: str) -> dict[str, object]:
    """A job tool's line for the app, as an AG-UI activity: the model library sends it to the app
    with the tool's result, and keeps it with that result in the conversation. Never sent to the model,
    and written by the server, so a planted line in a mail cannot add a job the member does not see."""
    return {'type': 'ACTIVITY_SNAPSHOT', 'messageId': line_id, 'activityType': JOB_LINE, 'content': {'text': text}}


_MINUTE = '%Y-%m-%dT%H:%M'


@dataclass(frozen=True)
class Job:
    id: str
    instruction: str
    at: datetime
    """When it runs next, on the clock where the family lives (no time zone of its own)."""
    repeat: Repeat

    def said(self, language: Language = ENGLISH) -> str:
        """When it runs, in plain words."""
        when = {'day': day(self.at, language), 'time': f'{self.at:%H:%M}', 'weekday': weekday(self.at, language)}
        return _WHEN[self.repeat].format(**when).in_(language)

    def listed(self) -> str:
        """The job as list_jobs gives it."""
        return f'{self.id}: {self.said()}{self._next("next on")}. {self.instruction}'

    def promised(self) -> str:
        """What the member is told when the job is kept."""
        return f'Done: {self.said()}{self._next("first on")}. Its id is {self.id}.'

    def added(self, language: Language = ENGLISH) -> str:
        """The line the app shows when the job is kept, in the server's words (JOB-3), in the member's language."""
        first = self._next(_FIRST_ON.in_(language), language)
        return _ADDED.in_(language).format(when=f'{self.said(language)}{first}', instruction=self.instruction)

    def cancelled(self, language: Language = ENGLISH) -> str:
        """The line the app shows when the job is cancelled, in the server's words (JOB-3), in the member's language."""
        return _CANCELLED.in_(language).format(when=self.said(language), instruction=self.instruction)

    def _next(self, lead: str, language: Language = ENGLISH) -> str:
        return '' if self.repeat == 'once' else f', {lead} {day(self.at, language)}'


# When a job runs, and the lines the app shows for it (JOB-3), in both languages (MAR-250).
_WHEN: dict[Repeat, Said] = {
    'once': Said('once, on {day} at {time}', 'één keer, op {day} om {time}'),
    'daily': Said('every day at {time}', 'elke dag om {time}'),
    'weekly': Said('every {weekday} at {time}', 'elke {weekday} om {time}'),
}
_FIRST_ON = Said('first on', 'voor het eerst op')
_ADDED = Said('Job added: {when}. {instruction}', 'Taak toegevoegd: {when}. {instruction}')
_CANCELLED = Said('Job cancelled: {when}. {instruction}', 'Taak geschrapt: {when}. {instruction}')


@dataclass(frozen=True)
class Cancelled:
    """A job that was cancelled, and where it was in the member's list."""

    job: Job
    place: int


@dataclass(frozen=True)
class Outcome:
    """One run of a job, kept from its start until its answer is in the member's conversation (JOB-2).
    `text` is None while it runs, or if a restart cut it off."""

    id: str
    instruction: str
    text: str | None


class JobRefusedError(Exception):
    """A job that cannot be kept. The message says why, in words the member can be told."""


class UnreadableJobsError(Exception):
    """A member's job file that does not read as one."""


def _one_at_a_time[**P, R](change: Callable[Concatenate['Jobs', P], R]) -> Callable[Concatenate['Jobs', P], R]:
    """A change reads the file, changes it and writes it back, with no other change in between: Marcel's job
    tools run on a worker thread while the job loop changes the same file."""

    @functools.wraps(change)
    def one_at_a_time(jobs: 'Jobs', *args: P.args, **kwargs: P.kwargs) -> R:
        with jobs.changing:
            return change(jobs, *args, **kwargs)

    return one_at_a_time


class Jobs:
    """Every member's jobs. `now`: the clock, for the tests."""

    def __init__(self, members_dir: Path, timezone: str, *, now: Callable[[], datetime] | None = None) -> None:
        self.members_dir = members_dir
        self.zone = ZoneInfo(timezone)
        self._now = now or _utc_now
        self.changing = threading.Lock()

    def now(self) -> datetime:
        """The time on the clock where the family lives, to the minute, without a time zone."""
        return self._now().astimezone(self.zone).replace(tzinfo=None, second=0, microsecond=0)

    def of(self, member_id: str) -> list[Job]:
        return self._read(member_id)[0]

    def outcomes(self, member_id: str) -> list[Outcome]:
        """What jobs that started have done, until it is told."""
        return self._read(member_id)[1]

    def phone_waits(self, member_id: str) -> dict[str, str]:
        """What the member's phone is still to be told, by run. Apart from the outcomes: a note can be in the
        conversation before the phone is told, and the phone can be told while the note waits (MAR-73)."""
        return self._read(member_id)[2]

    def _read(self, member_id: str) -> tuple[list[Job], list[Outcome], dict[str, str]]:
        kept = folder_of(self.members_dir, member_id) / _FILE
        if not kept.exists():
            return [], [], {}
        try:
            read = json.loads(kept.read_text())
            # Kept as a bare list of jobs before JOB-2.
            if isinstance(read, list):
                read = {'jobs': read, 'outcomes': []}
            jobs = [
                Job(
                    id=job['id'],
                    instruction=job['instruction'],
                    at=datetime.strptime(job['at'], _MINUTE),
                    repeat=_REPEATS[job['repeat']],
                )
                for job in read['jobs']
            ]
            outcomes = [Outcome(told['id'], told['instruction'], told['text']) for told in read['outcomes']]
            # Not kept before MAR-73.
            phone = dict(read.get('phone', {}))
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise UnreadableJobsError(f"{member_id}'s jobs cannot be read") from error
        return jobs, outcomes, phone

    @_one_at_a_time
    def add(self, member_id: str, instruction: str, at: datetime, repeat: str) -> Job:
        """`at`: on the clock where the family lives, unless it carries a time zone of its own. To the minute."""
        if at.tzinfo is not None:
            at = at.astimezone(self.zone)
        at = at.replace(tzinfo=None, second=0, microsecond=0)
        kind = _REPEATS.get(repeat)
        if kind is None:
            raise JobRefusedError('A job runs once, daily or weekly.')
        if len(instruction) > LONGEST_INSTRUCTION:
            raise JobRefusedError(f'Keep the instruction under {LONGEST_INSTRUCTION} characters.')
        now = self.now()
        if at < now:
            raise JobRefusedError(f'That time has passed: it is now {now:%A} {now.day} {now:%B %Y, %H:%M}.')
        jobs, outcomes, phone = self._read(member_id)
        if len(jobs) >= MOST_JOBS:
            raise JobRefusedError(f'You already have {MOST_JOBS} jobs, the most there can be. Cancel one first.')
        job = Job(id=f'job-{uuid.uuid4().hex[:6]}', instruction=instruction, at=at, repeat=kind)
        self._keep(member_id, [*jobs, job], outcomes, phone)
        return job

    @_one_at_a_time
    def cancel(self, member_id: str, job_id: str) -> Cancelled | None:
        """Cancels the member's job by this id; what was cancelled, or None if they have none by it."""
        jobs, outcomes, phone = self._read(member_id)
        left = [job for job in jobs if job.id != job_id]
        self._keep(member_id, left, outcomes, phone)
        return next((Cancelled(job, place) for place, job in enumerate(jobs) if job.id == job_id), None)

    @_one_at_a_time
    def put_back(self, member_id: str, cancelled: Cancelled) -> None:
        """A cancelled job back where it was, as it was: the turn that cancelled it failed (JOB-3)."""
        jobs, outcomes, phone = self._read(member_id)
        jobs.insert(cancelled.place, cancelled.job)
        self._keep(member_id, jobs, outcomes, phone)

    def members(self) -> list[str]:
        """The members who have jobs, or something a job did to tell them."""
        return sorted(path.name for path in self.members_dir.iterdir() if (path / _FILE).is_file())

    def due_of(self, member_id: str) -> list[Job]:
        """The member's jobs whose time has come."""
        now = self.now()
        return [job for job in self.of(member_id) if job.at <= now]

    @_one_at_a_time
    def start(self, member_id: str, job: Job) -> str | None:
        """Before a job runs: gone if it runs once, else at its next time after now, and kept as started,
        in one write. None if it was cancelled meanwhile: it stays cancelled, and does not run."""
        return self._move_on(member_id, job, None, None)

    @_one_at_a_time
    def skip(self, member_id: str, job: Job, text: str, *, phone: str) -> None:
        """Instead of running a job: moved on as `start` does, and in the same write why it did not run and what
        the phone is to be told, so it is never taken for one that was started (MAR-74)."""
        self._move_on(member_id, job, text, phone)

    def _move_on(self, member_id: str, job: Job, text: str | None, says: str | None) -> str | None:
        """What `start` and `skip` share: the job moved on, and what is known of it already, in one write."""
        now = self.now()
        jobs, outcomes, phone = self._read(member_id)
        if all(kept.id != job.id for kept in jobs):
            return None
        moved: list[Job] = []
        for kept in jobs:
            if kept.id != job.id:
                moved.append(kept)
            elif kept.repeat != 'once':
                # Its first time after now, in one step: however long the server was down.
                step = _STEP[kept.repeat]
                moved.append(replace(kept, at=kept.at + ((now - kept.at) // step + 1) * step))
        # Whole, not cut short like a job's id: a note is known by it for as long as the conversation is kept,
        # and one taken for an earlier run's would be lost (MAR-39).
        run = f'run-{uuid.uuid4().hex}'
        if says is not None:
            phone[run] = says
        self._keep(member_id, moved, [*outcomes, Outcome(run, job.instruction, text)], phone)
        return run

    @_one_at_a_time
    def finish(self, member_id: str, run: str, text: str, *, phone: str | None = None) -> None:
        """What the run did, to be told, and in the same write what the member's phone is to be told of it."""
        jobs, outcomes, waits = self._read(member_id)
        if phone is not None:
            waits[run] = phone
        outcomes = [replace(told, text=text) if told.id == run else told for told in outcomes]
        self._keep(member_id, jobs, outcomes, waits)

    @_one_at_a_time
    def forget(self, member_id: str, runs: list[str]) -> None:
        """Once in the conversation. What the phone is to be told of them stays until `phone_told`."""
        jobs, outcomes, phone = self._read(member_id)
        self._keep(member_id, jobs, [told for told in outcomes if told.id not in runs], phone)

    @_one_at_a_time
    def phone_told(self, member_id: str, runs: list[str]) -> None:
        """Once the phone was told of these runs."""
        jobs, outcomes, phone = self._read(member_id)
        self._keep(member_id, jobs, outcomes, {run: says for run, says in phone.items() if run not in runs})

    def _keep(self, member_id: str, jobs: list[Job], outcomes: list[Outcome], phone: dict[str, str]) -> None:
        folder = folder_of(self.members_dir, member_id)
        folder.mkdir(mode=0o700, exist_ok=True)
        kept = {
            'jobs': [{**asdict(job), 'at': f'{job.at:{_MINUTE}}'} for job in jobs],
            'outcomes': [asdict(told) for told in outcomes],
            'phone': phone,
        }
        write_whole(folder / _FILE, json.dumps(kept).encode())


def _utc_now() -> datetime:
    # Without its zone, datetime.now() is the same moment to astimezone in Jobs.now, so no test can tell (JOB-1).
    return datetime.now(UTC)  # pragma: no mutate
