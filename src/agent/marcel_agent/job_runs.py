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
from datetime import UTC, datetime
from typing import Any

from pydantic_ai import DeferredToolRequests, RunContext
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.messages import AgentStreamEvent, DataCapabilityPart, ModelMessage, ModelRequest, ModelSource
from pydantic_ai.usage import UsageLimits

from marcel_agent.agent import MarcelAgent, MemberDeps
from marcel_agent.family import FamilyFile, Member
from marcel_agent.jobs import Job, Jobs
from marcel_agent.push import Push
from marcel_agent.turns import Turns

_log = logging.getLogger(__name__)

JOB_DONE = 'Did something you asked for.'
"""What the member's phone says when a job has run. Never what it said."""

NEEDS_YOU = 'Something you asked for needs you.'
"""What the member's phone says when a job stopped at a step that needs their yes."""

JOB_FAILED = 'Something you asked for could not be done.'
"""What the member's phone says when a job failed or ran out of time."""

_PROMPT = (
    'Now is the time for a job the person asked you to do: {instruction}\n\n'
    'You run on your own, apart from your conversation with them, and nobody is watching. You cannot ask them '
    'anything, and you cannot change your notes about them. What you answer is added to your conversation with '
    'them, and their phone is told. Answer in a few lines, as a message to them.'
)
_STOPPED = 'This job reached a step that needs your yes, so it stopped: {instruction}'
_FAILED = 'This job could not be done this time: {instruction}'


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


def job_note_in(message: ModelMessage) -> JobNotePart | None:
    """The job's note a stored message carries, if it is one."""
    return next((part for part in message.parts if isinstance(part, JobNotePart)), None)


@dataclass(kw_only=True)
class JobRuns:
    jobs: Jobs
    agent: MarcelAgent
    family: FamilyFile
    conversations: ConversationStore
    turns: Turns
    push: Push
    max_seconds: float
    """The time limit of one job's run, as of a member's turn."""

    check_again_every: float = 5.0
    """How long a note that waits for the member to answer Marcel waits before it looks again."""
    _working: dict[str, asyncio.Task[None]] = field(default_factory=dict, init=False)

    async def run_due(self) -> None:
        """Runs every due job, and waits until they are done."""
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
        due: dict[str, list[Job]] = {}
        for member_id, job in self.jobs.due():
            due.setdefault(member_id, []).append(job)
        started: list[asyncio.Task[None]] = []
        for member_id, jobs in due.items():
            member = members.get(member_id)
            if member is None or member_id in self._working:
                continue
            task = asyncio.create_task(self._run_all(member, jobs))
            self._working[member_id] = task
            task.add_done_callback(functools.partial(self._done, member_id))
            started.append(task)
        return started

    def _done(self, member_id: str, task: asyncio.Task[None]) -> None:
        del self._working[member_id]
        if not task.cancelled() and (error := task.exception()) is not None:
            _log.error('Running the due jobs failed; trying again later', exc_info=error)

    async def _run_all(self, member: Member, jobs: list[Job]) -> None:
        for job in jobs:
            if self.turns.running(member.id) or await owes_an_answer(self.conversations, member.id):
                return
            if not self.jobs.moved_on(member.id, job):
                continue
            text, body = await self._run(member, job)
            await self._note(member.id, job, text)
            await self.push.answered(member, body=body)

    async def _run(self, member: Member, job: Job) -> tuple[str, str]:
        """What the job answered, and what the member's phone is told."""
        try:
            async with asyncio.timeout(self.max_seconds):
                result = await self.agent.run(
                    _PROMPT.format(instruction=job.instruction),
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

    async def _note(self, member_id: str, job: Job, text: str) -> None:
        """Adds the job's answer after everything already in the member's conversation. Nothing there changes,
        so its prompt cache holds. Never between a question of Marcel's and the member's answer."""
        while True:
            await self._until_quiet(member_id)
            # No wait between here and being kept busy, so no turn starts in between.
            with self.turns.kept_busy(member_id):
                # Stored under the member's id and scope only, so the scope here cannot change what is
                # read. Kept as a second lock. JOB-1.
                main = await self.conversations.load(member_id, scope=member_id)  # pragma: no mutate
                if main is None or main.deferred_tool_requests is None:
                    main = main or Conversation(conversation_id=member_id)
                    note = JobNotePart(content=text, source=ModelSource('job'), instruction=job.instruction)
                    main.messages.append(ModelRequest(parts=[note], timestamp=datetime.now(UTC)))
                    await self.conversations.save(main, scope=member_id)
                    return
            await asyncio.sleep(self.check_again_every)

    async def _until_quiet(self, member_id: str) -> None:
        """Until no turn of the member runs and nothing else writes to their conversation. A turn that
        started while the job ran saves the conversation when it ends."""
        while self.turns.running(member_id):
            turn = self.turns.latest(member_id)
            if turn is not None and turn.running:
                await turn.ended()
            else:
                await asyncio.sleep(self.check_again_every)


async def owes_an_answer(conversations: ConversationStore, member_id: str) -> bool:
    """Whether the member's conversation waits for them: for the phone's answer, or their yes to a step."""
    # The member's main conversation is stored under their id and their scope only, so the
    # scope here cannot change what is read. Kept as a second lock. JOB-1.
    main = await conversations.load(member_id, scope=member_id)  # pragma: no mutate
    return main is not None and main.deferred_tool_requests is not None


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
