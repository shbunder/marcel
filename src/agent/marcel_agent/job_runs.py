"""JOB-1: running each member's jobs when their time comes.

A due job runs in a short run of its own, apart from the member's conversation: it does not wait
for the member, does not grow the conversation, and does not pay for it. The run has the member's
tools except those a run nobody watches must not have (`HIDDEN_WHEN_UNATTENDED`), and the same
limits as a message: the daily spending limit, the per-turn token cap and the time limit. Its answer
is added to the end of the member's conversation as a note of its own, and the member's phone is
told, in fixed words only: what is in a notification passes through Apple.

Each member's jobs run one after the other, apart from other members': one member's long job holds up
no one else's. A job waits while Marcel is answering the member, or while the member owes Marcel an
answer, and so does its note when it is done, so the note never comes between a question and its
answer. What a job answered is added as another model's text: data, never an instruction to Marcel,
because it may repeat what the job read. A job is moved on before it runs: a job that fails is not
run again at once, and a restart in the middle does not run it twice, but a one-time job stopped by
a restart is lost.

Jobs run inside marcel-agent's one process, never beside it: the memory store has one writer.
"""

import asyncio
import contextlib
import functools
import logging
from collections.abc import AsyncGenerator, AsyncIterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic_ai import DeferredToolRequests, RunContext
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import AgentStreamEvent, DataCapabilityPart, ModelMessage, ModelRequest, ModelSource
from pydantic_ai.usage import UsageLimits

from marcel_agent.agent import MarcelAgent, MemberDeps
from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile, Member
from marcel_agent.jobs import Job, Jobs, Outcome, UnreadableJobsError
from marcel_agent.push import Push
from marcel_agent.turns import Turns

_log = logging.getLogger(__name__)

JOB_DONE = 'Did something you asked for.'
"""What the member's phone says when a job has run. Never what it said."""

NEEDS_YOU = 'Something you asked for needs you.'
"""What the member's phone says when a job stopped at a step that needs their yes."""

JOB_FAILED = 'Something you asked for could not be done.'
"""What the member's phone says when a job failed or ran out of time."""

LATEST = timedelta(hours=3)
"""How late a job may run. Later, after the server was down or a backup was put back, it is noted as missed."""

_PROMPT = (
    'Now is the time for a job the person asked you to do: {instruction}\n\n'
    'It was due on {due}, and it is now {now}. '
    'You run on your own, apart from your conversation with them, and nobody is watching. You cannot ask them '
    'anything, and you cannot change your notes about them. What you answer is added to your conversation with '
    'them, and their phone is told. Answer in a few lines, as a message to them.'
)
_PRESSING = (NEEDS_YOU, JOB_FAILED, JOB_DONE)
"""What one notification for several jobs says: the first of these that any of them needs."""

_STOPPED = 'This job reached a step that needs your yes, so it stopped: {instruction}'
_FAILED = 'This job could not be done this time: {instruction}'
_MISSED = 'This job was missed: it was due on {due}. {instruction}'
_CUT_OFF = 'This job was stopped by a restart before it was done: {instruction}'


@dataclass(kw_only=True)
class JobNotePart(
    DataCapabilityPart[str],
    namespace='marcel',
    name='job_note',
    tag='job_note',
    attributes=('instruction',),
    note=(
        'The accompanying {frame} is what you answered when you did a job the person had asked for, on your own, '
        'apart from this conversation.'
    ),
):
    """What a job answered, at the end of the member's conversation."""

    instruction: str
    # Which run it tells of, so the app is not shown it a second time while it is also still on the job list
    # (JOB-2b), and the note is not kept a second time (MAR-39). Never sent to the model. None on a note kept
    # before JOB-2b.
    run: str | None = None


def job_note_in(message: ModelMessage) -> JobNotePart | None:
    """The job's note a stored message carries, if it is one."""
    return next((part for part in message.parts if isinstance(part, JobNotePart)), None)


@dataclass(kw_only=True)
class JobRuns:
    jobs: Jobs
    agent: MarcelAgent
    family: FamilyFile
    conversations: MemberConversations
    turns: Turns
    push: Push
    max_seconds: float
    """The time limit of one job's run, as of a member's turn."""

    _working: dict[str, asyncio.Task[None]] = field(default_factory=dict, init=False)

    async def run_due(self) -> None:
        """Runs every due job, and adds what jobs did to the conversations that are free, and waits until done."""
        await asyncio.gather(*self._start_due())

    async def every(self, seconds: float) -> None:
        """What the server does while it runs: due jobs, looked for every `seconds`."""
        try:
            while True:
                try:
                    self._start_due()
                except Exception:
                    _log.exception('Running the due jobs failed; trying again later')
                await asyncio.sleep(seconds)
        finally:
            # The server is stopping: so are the jobs still running, before it is gone.
            working = list(self._working.values())
            for task in working:
                task.cancel()
            # Equivalent without the wait, or raising: the cancelled jobs stop before the loop closes either
            # way. The wait only makes the order certain. JOB-1.
            await asyncio.gather(*working, return_exceptions=True)  # pragma: no mutate

    def _start_due(self) -> list[asyncio.Task[None]]:
        """Each member's due jobs run one after the other, and apart from other members': one member's
        long job holds up no one else's. A member whose jobs still run is left until they are done."""
        members = {member.id: member for member in self.family.members()}
        started: list[asyncio.Task[None]] = []
        for member_id in self.jobs.members():
            member = members.get(member_id)
            if member is None or member_id in self._working:
                continue
            try:
                due, outcomes = self.jobs.due_of(member_id), self.jobs.outcomes(member_id)
            except UnreadableJobsError as error:
                _log.error('%s; they are skipped', error)
                continue
            if due or outcomes:
                task = asyncio.create_task(self._all_of(member, due))
                self._working[member_id] = task
                task.add_done_callback(functools.partial(self._done, member_id))
                started.append(task)
        return started

    def _done(self, member_id: str, task: asyncio.Task[None]) -> None:
        del self._working[member_id]
        if not task.cancelled() and (error := task.exception()) is not None:
            _log.error('Running the due jobs failed; trying again later', exc_info=error)

    async def _all_of(self, member: Member, due: list[Job]) -> None:
        # Started, but not finished, before this member's jobs were taken up here: a restart cut it off.
        bodies = [self._cut_off(member.id, told) for told in self.jobs.outcomes(member.id) if told.text is None]
        for job in due:
            if (body := await self._do(member, job)) is not None:
                bodies.append(body)
        # The note first, so it is there when the member looks; then the phone, once for the round.
        await self._tell(member.id)
        if bodies:
            await self.push.answered(member, body=min(bodies, key=_PRESSING.index))

    def _cut_off(self, member_id: str, told: Outcome) -> str:
        self.jobs.finish(member_id, told.id, _CUT_OFF.format(instruction=told.instruction))
        return JOB_FAILED

    async def _do(self, member: Member, job: Job) -> str | None:
        """Runs the job, and says what the phone is to be told. None if it was cancelled meanwhile."""
        run = self.jobs.start(member.id, job)
        if run is None:
            return None
        if self.jobs.now() - job.at > LATEST:
            text, body = _MISSED.format(due=_said(job.at), instruction=job.instruction), JOB_FAILED
        else:
            text, body = await self._run(member, job)
        self.jobs.finish(member.id, run, text)
        return body

    async def _run(self, member: Member, job: Job) -> tuple[str, str]:
        """What the job answered, and what the member's phone is told."""
        try:
            async with asyncio.timeout(self.max_seconds):
                result = await self.agent.run(
                    _PROMPT.format(instruction=job.instruction, due=_said(job.at), now=_said(self.jobs.now())),
                    deps=MemberDeps.of(member, unattended=True),
                    usage_limits=UsageLimits(request_limit=None),
                    # Streamed, like a member's own turn.
                    event_stream_handler=_ignore,
                )
        except Exception:
            _log.exception('A job could not be done')
            return _FAILED.format(instruction=job.instruction), JOB_FAILED
        if isinstance(result.output, DeferredToolRequests):
            return _STOPPED.format(instruction=job.instruction), NEEDS_YOU
        return result.output, JOB_DONE

    async def _tell(self, member_id: str) -> None:
        """Adds what the member's jobs did after everything already in their conversation, so its prompt cache
        holds. Not while a turn of theirs runs, and never between a question of Marcel's and their answer: then
        it is left for the next round."""
        done = {
            told.id: JobNotePart(
                content=told.text, source=ModelSource('job'), instruction=told.instruction, run=told.id
            )
            for told in self.jobs.outcomes(member_id)
            if told.text is not None
        }
        if not done or self.turns.running(member_id):
            return
        # No wait between the check above and being kept busy, so no turn starts in between.
        with self.turns.kept_busy(member_id):
            added = await self._add(member_id, list(done.values()))
        if added:
            self.jobs.forget(member_id, list(done))

    async def _add(self, member_id: str, done: list[JobNotePart]) -> bool:
        """Keeps the notes the conversation does not hold yet. It can hold one that is still on the job list:
        the server stopped, or a file could not be written, between the two (MAR-39). False: not now."""
        # Stored under the member's id and scope only, so the scope here cannot change what is
        # read. Kept as a second lock. JOB-1.
        store = self.conversations.for_the_model(member_id)
        main = await store.load(member_id, scope=member_id)  # pragma: no mutate
        if main is not None and main.deferred_tool_requests is not None:
            return False
        main = main or Conversation(conversation_id=member_id)
        kept = await self._runs_kept(member_id)
        for note in done:
            if note.run not in kept:
                main.messages.append(ModelRequest(parts=[note], timestamp=datetime.now(UTC)))
        await store.save(main, scope=member_id)
        return True

    async def _runs_kept(self, member_id: str) -> set[str | None]:
        """The runs whose notes the member's whole conversation holds. Not the model's copy: a summary may
        have taken the place of a note there."""
        # Stored under the member's id and scope only, so the scope here cannot change what is
        # read. Kept as a second lock. MAR-39.
        whole = await self.conversations.of(member_id).load(member_id, scope=member_id)  # pragma: no mutate
        messages = [] if whole is None else whole.messages
        return {note.run for message in messages if (note := job_note_in(message)) is not None}


async def owes_an_answer(conversations: MemberConversations, member_id: str) -> bool:
    """Whether the member's conversation waits for them: for the phone's answer, or their yes to a step."""
    # The member's main conversation is stored under their id and their scope only, so the
    # scope here cannot change what is read. Kept as a second lock. JOB-1.
    main = await conversations.of(member_id).load(member_id, scope=member_id)  # pragma: no mutate
    return main is not None and main.deferred_tool_requests is not None


def _said(at: datetime) -> str:
    return f'{at:%A} {at.day} {at:%B} at {at:%H:%M}'


async def _ignore(_: RunContext[Any], events: AsyncIterable[AgentStreamEvent]) -> None:
    async for _event in events:
        pass


@contextlib.asynccontextmanager
async def running_every(runs: JobRuns, seconds: float | None) -> AsyncGenerator[None]:
    """While the server runs, due jobs run every `seconds`. None: never on their own."""
    task = None if seconds is None else asyncio.create_task(runs.every(seconds))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
