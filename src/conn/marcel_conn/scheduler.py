"""Harry's clock, and the watchdog for the clock Harry does not own.

Two halves, and the second is the one that matters.

**Harry owns the clock for its own heuristic work.** Refresh a cache at 05:00, retry a
failed push, check whether a credential still works. Each is a rule that can be written down
in advance, so Harry can run it.

**Harry can also own the clock for a brief.** A job naming a `runner:` has no Python: at its
time the scheduler hands its body, verbatim, to the connector that offered to run briefs,
and a Claude session does the choosing. Harry fires it and never reads it.

**Harry does not own the clock for a `trigger: claude` job.** Something outside fires it, and
that has one cost: **an external trigger cannot report its own absence.** A task that never
fires produces silence, and silence looks exactly like a morning you did not check. A runner
job has the same hole from the other side — a session can end cleanly without doing the work.

The watchdog is the only thing that tells those apart. It **polls** — every five
minutes, and once at start-up — rather than running at each deadline, because a check
scheduled for exactly 07:00 does not run if Harry was switched off at 07:00, and that is
precisely the morning worth hearing about. Late is the right failure here; never is not.

APScheduler rather than cron: the container has no cron daemon, and a job needs the app's
own configuration and the objects the loader built.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable, Iterable
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MAX_INSTANCES, JobEvent
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from marcel_conn import config
from marcel_conn.alerts import Alerts
from marcel_conn.registry import LOADED, Capability, Catalogue
from marcel_conn.store import Store

LOG = logging.getLogger('marcel_conn.scheduler')

WATCHDOG_ID = 'harry:deadlines'
EVERY = dt.timedelta(minutes=5)
"""How often the watchdog asks. A deadline is written to the minute, so the answer is at
most five minutes late — against never, which is what a check at the deadline gives you on
a machine that was switched off at the deadline."""

JOB_PREFIX = 'job:'

LAST_WORDS = 300
"""How much of a session's final answer a Slack line quotes. Enough for the reason — "digest_build
failed: Permission denied" — and short enough to read on a phone."""


class Jobs:
    """Everything Harry runs on a clock, and everything it watches somebody else's clock for."""

    def __init__(
        self,
        catalogue: Catalogue,
        alerts: Alerts,
        store: Store,
        *,
        now: Callable[[], dt.datetime] | None = None,
    ) -> None:
        self._catalogue = catalogue
        self._alerts = alerts
        self._store = store
        self._now = now or (lambda: dt.datetime.now(dt.UTC))
        self._scheduler = BackgroundScheduler(timezone=config.get_settings().timezone)
        self._scheduler.add_listener(self._job_failed, EVENT_JOB_ERROR)
        self._scheduler.add_listener(self._job_was_still_running, EVENT_JOB_MAX_INSTANCES)

    @property
    def scheduler(self) -> BackgroundScheduler:
        """The clock itself, for anything that needs to ask it what is scheduled and when."""
        return self._scheduler

    # -- starting and stopping ----------------------------------------------

    @property
    def running(self) -> bool:
        """Whether this instance is actually keeping time.

        False on a stack whose scheduler is switched off, and false before `start()`. It is
        the honest answer to "is anything watching?", which is a question `/health` gets
        asked at 07:10 by somebody who did not get a page.
        """
        return self._scheduler.running

    def start(self) -> None:
        """Schedule everything, then check the deadlines once.

        The check at start-up is what reports a deadline that passed while Harry was off.

        **A stack with the scheduler off returns here having done nothing**, which is the
        whole of the dev/prod asymmetry. Nothing is scheduled, the watchdog is not
        registered and the clock is never started, so a second Harry on the same machine
        cannot report a deadline it was never watching. Returning early rather than
        starting an empty scheduler matters: an empty scheduler still runs, and the next
        person to add a job here would have got one on both stacks.
        """
        if not config.get_settings().scheduler_enabled:
            LOG.info('the scheduler is off for this instance: nothing scheduled, no deadline watched')
            return

        for capability in self._scheduled():
            self._safely(capability, self._schedule, 'be scheduled')

        self._scheduler.add_job(
            self.check_deadlines,
            IntervalTrigger(seconds=int(EVERY.total_seconds())),
            id=WATCHDOG_ID,
            max_instances=1,
            coalesce=True,
        )
        self._scheduler.start()
        LOG.info('%d job(s) on a schedule, %d deadline(s) watched', len(self._scheduled()), len(self._watched()))
        self.check_deadlines()

    def stop(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    # -- the half Harry owns -------------------------------------------------

    def _scheduled(self) -> list[Capability]:
        return [c for c in self._jobs() if _declaration(c).get('trigger') == 'schedule']

    def _schedule(self, capability: Capability) -> None:
        declaration = _declaration(capability)
        what = self._what_runs(capability)
        if what is None:
            # A `trigger: schedule` job with no Python is a job that would silently never
            # do anything, which is the failure this whole feature exists to break.
            self._alerts.send(
                f'{capability.name} is scheduled but has no job.py and no runner, so nothing will run',
                key=f'job:{capability.name}:nothing-to-run',
            )
            return

        self._scheduler.add_job(
            what,
            CronTrigger.from_crontab(str(declaration['schedule']), timezone=_zone(declaration)),
            id=f'{JOB_PREFIX}{capability.name}',
            name=capability.name,
            # One at a time. A cache refresh that has stopped answering does not want a
            # hundred copies of itself; it wants one, and somebody told.
            max_instances=1,
            # A machine asleep through three fire times runs the job once on waking, not
            # three times.
            coalesce=True,
        )
        LOG.info('%s scheduled: %s (%s)', capability.name, declaration['schedule'], _zone(declaration))

    def _what_runs(self, capability: Capability) -> Callable[[], None] | None:
        """What firing this job calls: its brief through its runner, its own Python, or nothing."""
        if _declaration(capability).get('runner'):
            return lambda: self._run_brief(capability)
        return capability.target

    def _run_brief(self, capability: Capability) -> None:
        """Hand the brief to the runner the job named, and let the session do the rest.

        The body goes over verbatim. Harry does not read it, template it or branch on it —
        the choosing happens in the session, through Harry's own tools.

        The loader refused this job if its runner was missing, so a missing one here means
        the catalogue changed underneath, and it fails the way any job does: raised, and
        reported by `_job_failed`.
        """
        declaration = _declaration(capability)
        named = str(declaration['runner'])
        found = self._catalogue.get('connector', named)
        if found is None or found.runner is None or capability.context is None:
            raise RuntimeError(f'{named} is not there to run the brief')

        settings = config.get_settings()
        token = settings.api_token.get_secret_value()
        if not token:
            # Harry with no token authorises nobody, so the session would start, find none of
            # Harry's tools, and could end cleanly having done nothing.
            raise RuntimeError("HARRY_API_TOKEN is not set, so a Claude session could not reach any of Harry's tools")

        model = declaration.get('model')
        LOG.info('%s: running its brief through %s', capability.name, named)
        started = self._now()
        said = found.runner(
            job=capability.name,
            prompt=capability.context.body,
            model=str(model) if model else None,
            mcp_url=settings.mcp_url,
            mcp_token=token,
        )
        LOG.info('%s: the %s session ended', capability.name, named)
        self._check_it_was_marked_done(capability.name, started, said)

    def _check_it_was_marked_done(self, name: str, started: dt.datetime, said: object) -> None:
        """A session that ended cleanly without `harry_mark_done` gave up, and says why now.

        The watchdog would report the miss at the deadline, but only as "has not run today".
        The reason — a tool that failed inside the session — is in the session's last words,
        and they are only here, at the moment it ends. A timestamp comparison, not a reading
        of what the session said: the words are quoted, never judged.
        """
        self._store.reload()
        finished = self._store.last_finished(name)
        if finished is not None and finished >= started:
            return
        words = ' '.join(str(said or '').split())
        quoted = words if len(words) <= LAST_WORDS else f'{words[: LAST_WORDS - 1]}…'
        day = self._now().astimezone(ZoneInfo(config.get_settings().timezone)).date()
        self._alerts.send(
            f'{name}: the session ended without marking the job done. It said: {quoted or "nothing"}',
            key=f'job:{name}:unfinished:{day}',
        )

    def run_now(self, name: str) -> None:
        """Run one job the way its schedule would, here and now, and raise what it raises.

        For a person at a terminal who does not want to wait for 06:30. Same call as the
        clock makes, so a run that works here is evidence about the scheduled one.
        """
        capability = self._catalogue.get('job', name)
        if capability is None or capability.status != LOADED:
            known = ', '.join(sorted(c.name for c in self._jobs())) or 'none are loaded'
            raise LookupError(f'{name!r} is not a job Harry has loaded. Jobs it has: {known}.')
        what = self._what_runs(capability)
        if what is None:
            raise LookupError(f'{name} has nothing Harry runs — no job.py and no runner')
        what()

    def _job_failed(self, event: JobEvent) -> None:
        name = _name_of(event.job_id)
        error = getattr(event, 'exception', None)
        LOG.warning('job %s raised: %s: %s', name, type(error).__name__, error)
        # The day is in the key. The alert layer keeps a repeated key quiet for 24 hours, and a
        # job that runs daily fails again a few seconds inside that window — so without it the
        # second morning's failure, with its renewal step, would reach nobody. A job failing
        # every five minutes is still said once a day.
        day = self._now().astimezone(ZoneInfo(config.get_settings().timezone)).date()
        self._alerts.send(f'{name} failed: {type(error).__name__}: {error}', key=f'job:{name}:failed:{day}')

    def _job_was_still_running(self, event: JobEvent) -> None:
        """Harry's own line, not APScheduler's.

        APScheduler logs its own warning when `max_instances` bites, so a test asserting
        that something logged would pass whether or not Harry noticed at all.
        """
        LOG.warning('skipped %s: the previous run has not finished', _name_of(event.job_id))

    # -- the half Harry only watches -----------------------------------------

    def _watched(self) -> list[Capability]:
        """Jobs whose work is done by a Claude session, that said when they should be done by.

        Two kinds: a `trigger: claude` job somebody else fires, and a runner job Harry fires.
        Either way only the session's own `harry_mark_done` says the work happened — a runner
        that exits cleanly has only said the session ended.

        No deadline means nothing to notice. `.claude/rules/capability-shape.md` requires
        one on both kinds for exactly this reason, and the gate enforces it — so a job
        without one got here from a root that never passed anybody's gate.
        """
        return [c for c in self._jobs() if _is_briefed(c) and _declaration(c).get('deadline')]

    def check_deadlines(self) -> None:
        """Anything due by now and not done, said once."""
        for capability in self._watched():
            self._safely(capability, self._check, 'be checked')

    def _safely(self, capability: Capability, what: Callable[[Capability], None], doing: str) -> None:
        """One job's declaration cannot take the others down, or Harry with them.

        The loader skips a capability it cannot load. This is the same promise one step
        later: a timezone that is not a timezone, a cron line that is not a cron line, a
        `trigger: schedule` with no schedule. Without it a single bad folder means no jobs
        are scheduled, the watchdog is never registered, and `/health` — the endpoint that
        would have named the broken capability — never answers either.

        `make lint` does not save you: it validates `.harry/`, never a folder that arrived
        through `$HARRY_CAPABILITIES_DIR` or was dropped on the NUC by hand.
        """
        try:
            what(capability)
        except Exception as error:  # noqa: BLE001 — one folder, one failure
            reason = f'{type(error).__name__}: {error}'
            LOG.warning('%s could not %s: %s', capability.name, doing, reason)
            self._alerts.send(f'{capability.name} could not {doing}: {reason}', key=f'job:{capability.name}:broken')

    def _check(self, capability: Capability) -> None:
        declaration = _declaration(capability)
        zone = _zone(declaration)
        here = self._now().astimezone(zone)
        due = dt.time.fromisoformat(str(declaration['deadline']))
        if here.timetz().replace(tzinfo=None) < due:
            return

        today = here.date()
        if self._store.reported(capability.name) == today:
            return

        finished = self._store.last_finished(capability.name)
        if finished is not None and finished.astimezone(zone).date() == today:
            return

        said = self._alerts.send(
            f'{capability.name} has not run today. It was due by {declaration["deadline"]}.',
            key=f'deadline:{capability.name}:{today}',
        )
        if said:
            # Only when somebody was actually told. Marking it reported after a failed
            # delivery would mean the one morning it mattered went unheard.
            self._store.mark_reported(capability.name, today)

    # -- what the loader found ------------------------------------------------

    def _jobs(self) -> Iterable[Capability]:
        return [c for c in self._catalogue.loaded if c.kind == 'job']

    def as_health(self) -> dict[str, Any]:
        """What the clock is doing, for `/health`.

        "The watchdog has been quiet — is it even watching?" is a real question at 07:10,
        and the honest answer is the list of what is watched and when each was last
        finished. Job names and times only; no setting values, secret or otherwise.
        """
        if not self.running:
            # Listing what *would* be watched on a stack that is watching nothing is the
            # kind of honest-looking answer that costs a morning. Say it is off instead.
            return {'enabled': False, 'scheduled': [], 'watched': []}

        remembered = self._store.as_dict()
        return {
            'enabled': True,
            'scheduled': [
                {'name': c.name, 'next_run': self._next_run(c.name)} for c in sorted(self._scheduled(), key=_by_name)
            ],
            'watched': [
                {
                    'name': c.name,
                    'deadline': str(_declaration(c).get('deadline')),
                    'last_finished': remembered.get(c.name, {}).get('finished'),
                }
                for c in sorted(self._watched(), key=_by_name)
            ],
        }

    def _next_run(self, name: str) -> str | None:
        scheduled = self._scheduler.get_job(f'{JOB_PREFIX}{name}')
        when = getattr(scheduled, 'next_run_time', None)
        return when.isoformat() if when else None


def _by_name(capability: Capability) -> str:
    return capability.name


def _declaration(capability: Capability) -> dict[str, Any]:
    return dict(capability.context.declaration) if capability.context is not None else {}


def _is_briefed(capability: Capability) -> bool:
    """Whether a Claude session does this job's work, from its brief."""
    declaration = _declaration(capability)
    return declaration.get('trigger') == 'claude' or bool(declaration.get('runner'))


def _zone(declaration: dict[str, Any]) -> ZoneInfo:
    """The job's own timezone, or Harry's. 06:30 is a local time, not a UTC one."""
    return ZoneInfo(str(declaration.get('timezone') or config.get_settings().timezone))


def _name_of(job_id: str) -> str:
    return job_id.removeprefix(JOB_PREFIX)
