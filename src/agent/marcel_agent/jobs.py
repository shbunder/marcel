"""JOB-1: jobs on a schedule.

A member asks ("remind me every Monday at 8 to put the bins out"), and Marcel keeps the job in the
member's own folder, members/<id>/jobs.json, so it survives a restart. A job runs once, every day
or every week, at a time on the clock where the family lives, so it keeps its hour when summer time
starts or ends. A job missed while the server was down runs once when it is back, then keeps its
time. Running a job is the endpoint's work (`job_runs.py`); this module keeps the list.
"""

import json
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from marcel_agent.files import folder_of, write_whole

MOST_JOBS = 20
"""Jobs a member may have at once."""

LONGEST_INSTRUCTION = 1000
"""Characters a job's instruction may have."""

type Repeat = Literal['once', 'daily', 'weekly']

_REPEATS: dict[str, Repeat] = {'once': 'once', 'daily': 'daily', 'weekly': 'weekly'}
_STEP: dict[Repeat, timedelta] = {'daily': timedelta(days=1), 'weekly': timedelta(days=7)}
_FILE = 'jobs.json'
_MINUTE = '%Y-%m-%dT%H:%M'


@dataclass(frozen=True)
class Job:
    id: str
    instruction: str
    at: datetime
    """When it runs next, on the clock where the family lives (no time zone of its own)."""
    repeat: Repeat

    def said(self) -> str:
        """When it runs, in plain words."""
        day = f'{self.at:%A} {self.at.day} {self.at:%B %Y}'
        if self.repeat == 'once':
            return f'once, on {day} at {self.at:%H:%M}'
        every = 'day' if self.repeat == 'daily' else f'{self.at:%A}'
        return f'every {every} at {self.at:%H:%M}'

    def listed(self) -> str:
        """The job as list_jobs gives it."""
        return f'{self.id}: {self.said()}{self._next("next on")}. {self.instruction}'

    def promised(self) -> str:
        """What the member is told when the job is kept."""
        return f'Done: {self.said()}{self._next("first on")}. Its id is {self.id}.'

    def _next(self, lead: str) -> str:
        return '' if self.repeat == 'once' else f', {lead} {self.at:%A} {self.at.day} {self.at:%B %Y}'


class JobRefusedError(Exception):
    """A job that cannot be kept. The message says why, in words the member can be told."""


class Jobs:
    """Every member's jobs. `now`: the clock, for the tests."""

    def __init__(self, members_dir: Path, timezone: str, *, now: Callable[[], datetime] | None = None) -> None:
        self.members_dir = members_dir
        self.zone = ZoneInfo(timezone)
        self._now = now or _utc_now

    def now(self) -> datetime:
        """The time on the clock where the family lives, to the minute, without a time zone."""
        return self._now().astimezone(self.zone).replace(tzinfo=None, second=0, microsecond=0)

    def of(self, member_id: str) -> list[Job]:
        kept = folder_of(self.members_dir, member_id) / _FILE
        if not kept.exists():
            return []
        return [
            Job(
                id=job['id'],
                instruction=job['instruction'],
                at=datetime.strptime(job['at'], _MINUTE),
                repeat=job['repeat'],
            )
            for job in json.loads(kept.read_text())
        ]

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
        jobs = self.of(member_id)
        if len(jobs) >= MOST_JOBS:
            raise JobRefusedError(f'You already have {MOST_JOBS} jobs, the most there can be. Cancel one first.')
        job = Job(id=f'job-{uuid.uuid4().hex[:6]}', instruction=instruction, at=at, repeat=kind)
        self._keep(member_id, [*jobs, job])
        return job

    def cancel(self, member_id: str, job_id: str) -> bool:
        jobs = self.of(member_id)
        left = [job for job in jobs if job.id != job_id]
        self._keep(member_id, left)
        return len(left) < len(jobs)

    def due(self) -> list[tuple[str, Job]]:
        """Every member's jobs whose time has come, by member."""
        now = self.now()
        members = sorted(path.name for path in self.members_dir.iterdir() if (path / _FILE).is_file())
        return [(member, job) for member in members for job in self.of(member) if job.at <= now]

    def moved_on(self, member_id: str, ran: Job) -> bool:
        """Before a job runs: gone if it runs once, else at its next time after now. False if it
        was cancelled meanwhile: it stays cancelled, and does not run."""
        now = self.now()
        jobs = self.of(member_id)
        moved: list[Job] = []
        for job in jobs:
            if job.id != ran.id:
                moved.append(job)
            elif job.repeat != 'once':
                at = job.at
                while at <= now:
                    at += _STEP[job.repeat]
                moved.append(replace(job, at=at))
        self._keep(member_id, moved)
        return any(job.id == ran.id for job in jobs)

    def _keep(self, member_id: str, jobs: list[Job]) -> None:
        folder = folder_of(self.members_dir, member_id)
        folder.mkdir(mode=0o700, exist_ok=True)
        kept = [{**asdict(job), 'at': f'{job.at:{_MINUTE}}'} for job in jobs]
        write_whole(folder / _FILE, json.dumps(kept).encode())


def _utc_now() -> datetime:
    # Without its zone, datetime.now() is the same moment to astimezone in Jobs.now, so no test can tell (JOB-1).
    return datetime.now(UTC)  # pragma: no mutate
