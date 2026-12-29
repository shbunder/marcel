"""A connector's own tasks, run in the background while the service is up, on the kit's clock.

Once a minute the kit looks at every task. A task for the family (on a connector with no sign-in
and no list) runs once; a member's task runs once for each member whose connection is on, among
the members the service has met. A task is due when it never ran, or when its clock says so
after its last run. So a run missed while the service was down runs once at the start, however
many were missed, and a member who just connected gets their first run within a minute.

One run at a time per task and member: a run still going when the next is due is not started.
That is noted, in /health and in the server's log, and the next one is due on the clock as usual.

What happened is kept in the data folder (`tasks.json`) and shown in /health, a row per task and
member: the last run, the last success, the last error in words, how many runs in a row failed
and the last run skipped. /health answers anyone, so an error shows its words only when the
connector chose them: `TaskFailed('the bank did not answer')`, or `SignInRefused`. Even then, every
value the member gave in a sign-in or a list is taken out, and it is one line of at most 300
characters. Any other error shows only its kind, such as "ConnectionError": its message may hold
anything, a link with a token in it included. The server's log has it whole.

A run cut off because the service stops counts as not run: it runs again at the start. So does one
cut off by a hard stop (the service killed, out of memory, the power gone), but only once: the task
itself may be what brings the service down. If the made-up run is cut off by a hard stop too, it
counts as failed and waits for its next time.

A member's task that raises `SignInRefused` marks the member's sign-in as stopped, as a tool does:
it does not run for them again until they sign in again. A sign-in given since the run began is
left on. A member whose kept sign-ins cannot be read is left out of the run, and the others still run.
"""

import functools
import inspect
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import anyio
from anyio.abc import TaskGroup

from marcel_kit.caller import Caller
from marcel_kit.clock import Clock
from marcel_kit.connections import Look, folder, key_changed, look, stop
from marcel_kit.declare import Connector, Service, Task
from marcel_kit.kept import Keep, KeyChangedError, write_whole
from marcel_kit.signins import Form, SignIn, SignInRefused, TaskFailed

_log = logging.getLogger('marcel_kit')

TICK = 60
"""How often, in seconds on the kit's clock, the kit looks for tasks that are due."""
HIDDEN = '•••'
"""What a value the member gave is replaced by in an error."""
MAX_ERROR = 300
TASKS_FILE = 'tasks.json'
OLDER = {'going': False, 'cutOff': False}
"""What a row lacks in a file an older kit wrote: it did not know of hard stops."""
CUT_OFF_TWICE = 'the service was cut off during this run, twice in a row'
IN_THE_LOG = "(the details are in the service's log)"
CONNECTED = ('on', 'stopped')
"""A member's row stays in /health while their connection is on, or stopped by the outside."""


@dataclass
class Row:
    """What happened to one task for one member (or the family)."""

    handled: datetime | None = None
    """When it was last due and run, or skipped: the clock counts from here."""
    last_run: datetime | None = None
    last_success: datetime | None = None
    last_error: dict[str, str] | None = None
    failed_in_a_row: int = 0
    last_skipped: datetime | None = None
    before: tuple[datetime | None, datetime | None] = (None, None)
    """`handled` and `last_run` before the run going now: put back if it is cut off, so it runs again at the start."""
    cut_off: bool = False
    """The last run was cut off by a hard stop, and the run that makes up for it is not over yet."""

    def shown(self) -> dict[str, Any]:
        return {
            'lastRun': _when(self.last_run),
            'lastSuccess': _when(self.last_success),
            'lastError': self.last_error,
            'failedInARow': self.failed_in_a_row,
            'lastSkipped': _when(self.last_skipped),
        }


@dataclass
class Background:
    """The service's tasks, and what happened to each. Runs on `clock` until the service stops."""

    service: Service
    keep: Keep
    clock: Clock
    rows: dict[tuple[str, str, str | None], Row] = field(default_factory=dict)
    running: set[tuple[str, str, str | None]] = field(default_factory=set)
    written: bytes = b''
    """What tasks.json holds, as last written by this service."""

    def __post_init__(self) -> None:
        self.rows = self._load()

    @property
    def tasks(self) -> list[tuple[Connector, Task]]:
        return [(connector, task) for connector in self.service.connectors for task in connector.tasks]

    async def run(self) -> None:
        async with anyio.create_task_group() as group:
            while True:
                self.tick(group)
                await self.clock.sleep(TICK)

    def tick(self, group: TaskGroup) -> None:
        """Start every run that is due now, and note the ones still going."""
        now = self.clock.now()
        members = self.keep.met()
        for connector, task in self.tasks:
            targets = self._targets(connector, task, members)
            for caller, seen in targets:
                self._consider(group, connector, task, caller, seen, now)
        self._save()

    def health(self) -> list[dict[str, Any]]:
        """A row per task and member, in the order the tasks are declared, the members by id."""
        return [
            {
                'connector': connector.id,
                'task': task.name,
                'every': task.every.text,
                'member': member,
                **row.shown(),
            }
            for connector, task in self.tasks
            # A task's rows are the family's one, or the members' (by id): never both, so they sort.
            for (_, _, member), row in sorted(
                item for item in self.rows.items() if item[0][:2] == (connector.id, task.name)
            )
        ]

    def _targets(
        self, connector: Connector, task: Task, members: list[Caller]
    ) -> list[tuple[Caller | None, Look | None]]:
        """Whom the task runs for: the family, or each member whose connection is on. Rows of the others go.

        A member whose kept sign-ins cannot be read is left out, and named in the log: the others still run.
        """
        if not connector.per_member:
            return [(None, None)]
        looked: list[tuple[Caller, Look]] = []
        for member in members:
            try:
                looked.append((member, look(connector, member, self.keep)))
            except KeyChangedError as error:
                key_changed(error)
        self._forget_all_but(connector, task, {member.member: seen.state in CONNECTED for member, seen in looked})
        return [(member, seen) for member, seen in looked if seen.state == 'on']

    def _forget_all_but(self, connector: Connector, task: Task, connected: dict[str, bool]) -> None:
        """Take out the rows of members who switched their connection off: looked at, and neither on nor stopped."""
        for key in [
            key
            for key in self.rows
            if key[:2] == (connector.id, task.name) and key[2] in connected and not connected[key[2]]
        ]:
            del self.rows[key]

    def _consider(
        self,
        group: TaskGroup,
        connector: Connector,
        task: Task,
        caller: Caller | None,
        seen: Look | None,
        now: datetime,
    ) -> None:
        key = (connector.id, task.name, None if caller is None else caller.member)
        row = self.rows.setdefault(key, Row())
        if row.handled is not None and _utc(task.every.next_after(row.handled, self.clock.zone)) > _utc(now):
            return
        row.handled, handled_before = now, row.handled
        if key in self.running:
            row.last_skipped = now
            _log.warning('%s was still running at %s, so that run was skipped', _who(task, caller), now.isoformat())
            return
        row.before, row.last_run = (handled_before, row.last_run), now
        self.running.add(key)
        group.start_soon(self._run, connector, task, caller, seen, key)

    async def _run(
        self,
        connector: Connector,
        task: Task,
        caller: Caller | None,
        seen: Look | None,
        key: tuple[str, str, str | None],
    ) -> None:
        sign_in = seen.sign_in if seen is not None else SignIn({})
        row = self.rows[key]
        try:
            await _call(task, await self._hand(connector, task, caller, sign_in))
        except anyio.get_cancelled_exc_class():
            # The service is stopping: the run did not happen, so it is due again at the start.
            row.handled, row.last_run = row.before
            raise
        except SignInRefused as refused:
            if caller is not None and isinstance(connector.sign_in, Form):
                stop(connector, caller, self.keep, str(refused), given=sign_in.values)
            self._failed(row, _words(str(refused), sign_in))
        except TaskFailed as failed:
            self._failed(row, _words(str(failed), sign_in))
        except Exception as error:
            # Its message may hold anything, a link with a token in it included: the log has it, /health its kind.
            _log.exception('%s failed', _who(task, caller))
            self._failed(row, f'{type(error).__name__} {IN_THE_LOG}')
        else:
            row.last_success, row.failed_in_a_row, row.cut_off = self.clock.now(), 0, False
        finally:
            self.running.discard(key)
            self._save()

    async def _hand(self, connector: Connector, task: Task, caller: Caller | None, sign_in: SignIn) -> dict[str, Any]:
        """What the task is handed, by parameter: as for a tool, the client built for this run alone."""
        hidden = task.hidden
        handed: dict[str | None, Any] = {hidden['caller']: caller, hidden['sign_in']: sign_in}
        if hidden['folder'] is not None:
            handed[hidden['folder']] = folder(connector, caller, self.keep)
        if hidden['client'] is not None:
            handed[hidden['client']] = await connector.open(sign_in)
        return {name: value for name, value in handed.items() if name is not None}

    def _failed(self, row: Row, words: str) -> None:
        row.last_error = {'at': self.clock.now().isoformat(), 'error': words}
        row.failed_in_a_row, row.cut_off = row.failed_in_a_row + 1, False

    def _load(self) -> dict[tuple[str, str, str | None], Row]:
        """What happened before the service last stopped, for the tasks it still has."""
        path = self.keep.data / TASKS_FILE
        declared = {(connector.id, task.name) for connector, task in self.tasks}
        written = json.loads(path.read_bytes()) if path.exists() else []
        return {
            (kept['connector'], kept['task'], kept['member']): self._row(OLDER | kept)
            for kept in written
            if (kept['connector'], kept['task']) in declared
        }

    def _row(self, kept: dict[str, Any]) -> Row:
        """A row as written down. A run still going in it was cut off by a hard stop: made up for once, then failed."""
        row = Row(
            handled=self._moment(kept['handled']),
            last_run=self._moment(kept['lastRun']),
            last_success=self._moment(kept['lastSuccess']),
            last_error=kept['lastError'],
            failed_in_a_row=kept['failedInARow'],
            last_skipped=self._moment(kept['lastSkipped']),
            cut_off=kept['cutOff'],
        )
        if not kept['going']:
            return row
        if row.cut_off:
            _log.warning('%s was cut off twice in a row, so it waits for its next time', kept['task'])
            self._failed(row, CUT_OFF_TWICE)
        else:
            row.handled, row.cut_off = None, True
        return row

    def _save(self) -> None:
        """Write down what happened, when anything did: most minutes, nothing is due."""
        written = json.dumps(
            [
                {
                    'connector': key[0],
                    'task': key[1],
                    'member': key[2],
                    'handled': _when(row.handled),
                    'going': key in self.running,
                    'cutOff': row.cut_off,
                    **row.shown(),
                }
                for key, row in self.rows.items()
            ]
        ).encode()
        if written == self.written:
            return
        try:
            write_whole(self.keep.data / TASKS_FILE, written)
        except OSError:
            # The tasks go on: what /health shows is in memory. Only a restart would forget it.
            _log.exception('could not write down how the tasks went, in %s', self.keep.data)
            return
        self.written = written

    def _moment(self, written: str | None) -> datetime | None:
        return None if written is None else datetime.fromisoformat(written).astimezone(self.clock.zone)


async def _call(task: Task, handed: dict[str, Any]) -> None:
    """A plain (not async) task runs in a worker thread, so it holds up neither the tools nor the other tasks.

    When the service stops, the kit does not wait for a plain task still going, but Python waits
    for its thread before the program ends: Docker stops it after 10 seconds. Its files are written
    whole or not at all, so nothing is left half-written.
    """
    if inspect.iscoroutinefunction(task.function):
        await task.function(**handed)
    else:
        await anyio.to_thread.run_sync(functools.partial(task.function, **handed), abandon_on_cancel=True)


def _words(said: str, sign_in: SignIn) -> str:
    """An error on one line, short, with every value the member gave taken out: the longest first."""
    given = [*sign_in.values.values(), *(entry.value for entries in sign_in.lists.values() for entry in entries)]
    for value in sorted({value for value in given if value}, key=len, reverse=True):
        said = said.replace(value, HIDDEN)
    return ' '.join(said.split())[:MAX_ERROR]


def _utc(moment: datetime) -> datetime:
    """Compared in UTC: two times in the family's zone compare by the wall clock, which goes back once a year."""
    # Any fixed offset compares by real time: UTC or the server's own (None) give the same answer. KIT-13.
    return moment.astimezone(UTC)  # pragma: no mutate


def _who(task: Task, caller: Caller | None) -> str:
    return task.name if caller is None else f'{task.name} for {caller.member}'


def _when(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()
