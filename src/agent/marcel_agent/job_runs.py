"""JOB-1: running each member's jobs when their time comes.

A due job runs in a short run of its own, apart from the member's conversation: it does not wait
for the member, does not grow the conversation, and does not pay for it. The run has the member's
tools except those a run nobody watches must not have (`HIDDEN_WHEN_UNATTENDED`), a model of its own and
a smaller dollar cap than a message (JOB-4), and a message's other limits: what it spends counts in the
member's daily limit, and it has the same time limit. Its answer is added to the end of the member's
conversation as a note of its own, and the member's phone is told, in fixed words only: what is in a
notification passes through Apple.

Each member's jobs run one after the other, apart from other members': one member's long job holds up
no one else's. A job waits while Marcel is answering the member, or while the member owes Marcel an
answer, and so does its note when it is done, so the note never comes between a question and its
answer. What a job answered is added as another model's text: data, never an instruction to Marcel,
because it may repeat what the job read. A job is moved on before it runs: a job that fails is not
run again at once, and a restart in the middle does not run it twice, but a one-time job stopped by
a restart is lost. An answer that cannot be written down is kept in memory, and written in a later round.

What the phone is to be told is kept in the job file with what the job did, until it was told: a file
that cannot be written, or a restart, puts it off and does not lose it. Only a stop between telling the
phone and writing that down tells it twice: twice is better than never (MAR-73).

A job of the whole family (JOB-6) runs as the owner who added it, in one line with that owner's own jobs: their
daily limit pays, and what it did goes to their conversation and their phone. When that member is no owner any
more, the family's first owner takes their place.

A repeating job can ask to hear only of news ("tell me when my parcel ships"). A run of it that finds none ends by
calling `NOTHING_NEW` instead of answering: no note, no notification, and the job keeps when that was (MAR-373). Code
decides when it may: never in a job that runs once, nor when a step was refused for want of a yes. A run that failed
or was stopped at its limit did not call it, so it is told.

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

from pydantic_ai import DeferredToolRequests, DeferredToolResults, ModelRetry, RunContext, ToolOutput
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import (
    AgentStreamEvent,
    DataCapabilityPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelSource,
)
from pydantic_ai.models import Model
from pydantic_ai.usage import UsageLimits
from pydantic_ai_harness.deny_unanswered import DenyUnanswered

from marcel_agent.agent import MarcelAgent, MemberDeps
from marcel_agent.at_the_limit import stopped_at
from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile, Member
from marcel_agent.jobs import FAMILY, Job, Jobs, UnreadableJobsError
from marcel_agent.push import Push
from marcel_agent.turns import Turns
from marcel_agent.words import DUTCH, Said, day_and_month

_log = logging.getLogger(__name__)

JOB_DONE = 'Did something you asked for.'
"""What the member's phone says when a job has run. Never what it said."""

NEEDS_YOU = 'Something you asked for needs you.'
"""What the member's phone says when a job stopped at a step that needs their yes."""

JOB_FAILED = 'Something you asked for could not be done.'
"""What the member's phone says when a job failed or ran out of time."""

JOB_UNSURE = 'Something you asked for may not have been done.'
"""What the member's phone says when a job was started, and the server stopped before its answer was kept, or the
job was stopped at its limit."""

LATEST = timedelta(hours=3)
"""How late a job may run. Later, after the server was down or a backup was put back, it is noted as missed."""

_PROMPT = (
    'Now is the time for a job the person asked you to do: {instruction}\n\n'
    'It was due on {due}, and it is now {now}. '
    'You run on your own, apart from your conversation with them, and nobody is watching. You cannot ask them '
    'anything, and you cannot change your notes about them. What you answer is added to your conversation with '
    'them, and their phone is told. Answer in a few lines, as a message to them.'
)
NOTHING_NEW = 'nothing_new'
"""The tool with which a run of a repeating job ends without telling the member anything (MAR-373)."""

_MAY_BE_QUIET = (
    f'\n\nThis job comes back by itself. When it only asks to hear of news, of a change or of something that has '
    f'happened, and you looked and there is none, call {NOTHING_NEW} instead of answering: then they are not '
    'disturbed. When it is a reminder, when it asks for something each time, or when you could not look, always answer.'
)
_QUIET_DESCRIPTION = (
    'End this run without telling the person anything, because what the job watches for has not happened. '
    'Call it on its own, as your last step.'
)
_QUIET_ALONE = f'Call {NOTHING_NEW} on its own, once your other steps are done.'
_QUIET_REFUSED = 'A step was refused for want of their yes. Tell them which, and what you found.'

_PRESSING = (NEEDS_YOU, JOB_FAILED, JOB_UNSURE, JOB_DONE)
"""What one notification for several jobs says: the first of these that any of them needs."""

_ON_THE_PHONE = {
    JOB_DONE: Said(JOB_DONE, 'Heeft iets gedaan wat je vroeg.'),
    NEEDS_YOU: Said(NEEDS_YOU, 'Iets wat je vroeg, heeft jou nodig.'),
    JOB_FAILED: Said(JOB_FAILED, 'Iets wat je vroeg, kon niet gebeuren.'),
    JOB_UNSURE: Said(JOB_UNSURE, 'Iets wat je vroeg, is misschien niet gebeurd.'),
}
"""Each of those in both languages (MAR-250). The jobs file keeps the English; the phone gets its own language."""

_REFUSED = 'Nobody was there to give the yes this step needs, so it did not run.'
_UNANSWERED = 'Nobody was there to answer this question, so it was not answered.'
_FAILED = Said(
    'This job could not be done this time: {instruction}', 'Deze taak kon deze keer niet gedaan worden: {instruction}'
)
_UNFINISHED = Said('The job was: {instruction}', 'De taak was: {instruction}')
_MISSED = Said(
    'This job was missed: it was due on {due}. {instruction}', 'Deze taak is gemist: hij stond op {due}. {instruction}'
)
# Nothing tells whether the server stopped before the job was done or just after, so it says neither.
_NOT_KEPT = Said(
    'This job was started, but its answer could not be kept, so it may or may not have been done: {instruction}',
    'Deze taak is begonnen, maar het antwoord kon niet bewaard worden, dus het is niet zeker of hij gedaan is: '
    '{instruction}',
)
"""The notes Marcel writes itself about a job, in both languages (MAR-355). The model reads the English; the app is
shown the language of the request that loads the conversation."""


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
    # The note as a member who reads Dutch is shown it, when Marcel wrote it in its own words (MAR-355). None for a
    # job's own answer, which is in the language it was written in, and for a note kept before. Never sent to the
    # model: it reads the English, whatever the member's language.
    dutch: str | None = None


@dataclass(kw_only=True)
class _Refusal(DenyUnanswered[MemberDeps]):
    """Refuses, in a job run on its own, each step that asks the member first, so the step does not run and the
    run goes on to say what it found. Records whether it refused any, so the member's phone is told (JOB-1)."""

    refused: bool = False

    async def handle_deferred_tool_calls(
        self, ctx: RunContext[MemberDeps], *, requests: DeferredToolRequests
    ) -> DeferredToolResults | None:
        result = await super().handle_deferred_tool_calls(
            # Equivalent without it: the library's refusal reads only the requests. MAR-312.
            ctx,  # pragma: no mutate
            requests=requests,
        )
        self.refused = self.refused or result is not None
        return result


@dataclass(frozen=True)
class _Quiet:
    """What a run did that had nothing new to tell: of which job, and when (MAR-373)."""

    job: Job
    at: datetime


type _Did = tuple[Said, str] | _Quiet
"""What a run did: its answer and what the phone is to be told, or nothing new."""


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
    model: Model | str | None
    """The model jobs run on (JOB-4). None: the agent's own."""

    _working: dict[str, asyncio.Task[None]] = field(default_factory=dict, init=False)
    _phone_told: set[str] = field(default_factory=set, init=False)
    """Runs the phone was told of, until the job file says so too: while it cannot be written, they are not
    told again every round (MAR-73)."""
    _unwritten: dict[tuple[str, str], _Did] = field(default_factory=dict, init=False)
    """By member and run: what the run did, until the job file says so.
    While it cannot be written, each round tries again, and the job is not run again (MAR-74)."""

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
        familys = self._familys_due(list(members.values()))
        started: list[asyncio.Task[None]] = []
        for member_id in sorted({*self.jobs.members(), *familys}):
            member = members.get(member_id)
            if member is None or member_id in self._working:
                continue
            try:
                due = self.jobs.due_of(member_id) + familys.get(member_id, [])
                to_tell = self.jobs.outcomes(member_id) or self.jobs.phone_waits(member_id)
            except UnreadableJobsError as error:
                _log.error('%s; they are skipped', error)
                continue
            if due or to_tell:
                task = asyncio.create_task(self._all_of(member, due))
                self._working[member_id] = task
                task.add_done_callback(functools.partial(self._done, member_id))
                started.append(task)
        return started

    def _familys_due(self, members: list[Member]) -> dict[str, list[Job]]:
        """The family's due jobs, by the owner each runs as."""
        try:
            due = self.jobs.due_of(FAMILY)
        except UnreadableJobsError as error:
            _log.error('%s; they are skipped', error)
            return {}
        owners = [member.id for member in members if member.role == 'owner']
        if not owners:
            # Only in a family file made by hand. They wait, and hold up nobody's own jobs.
            return {}
        runs_as: dict[str, list[Job]] = {}
        for job in due:
            runs_as.setdefault(job.by if job.by in owners else owners[0], []).append(job)
        return runs_as

    def _done(self, member_id: str, task: asyncio.Task[None]) -> None:
        del self._working[member_id]
        if not task.cancelled() and (error := task.exception()) is not None:
            _log.error('Running the due jobs failed; trying again later', exc_info=error)

    async def _all_of(self, member: Member, due: list[Job]) -> None:
        # Started, but not finished, before this member's jobs were taken up here: its answer could not be
        # written down, or the server stopped before it was.
        for told in self.jobs.outcomes(member.id):
            if told.text is None:
                not_kept = _NOT_KEPT.format(instruction=told.instruction), JOB_UNSURE
                self._finish(member.id, told.id, self._unwritten.pop((member.id, told.id), not_kept))
        for job in due:
            await self._do(member, job)
        # The note first, so it is there when the member looks; then the phone, once for the round.
        await self._tell(member.id)
        await self._tell_the_phone(member)

    async def _do(self, member: Member, job: Job) -> None:
        """Runs the job, unless it was cancelled meanwhile, and keeps what it did and what the phone is to be told."""
        if self.jobs.now() - job.at > LATEST:
            # Each language with its own day: the instruction goes in once, so braces in it are left as they are.
            en = _MISSED.en.format(due=_said(job.at), instruction=job.instruction)
            nl = _MISSED.nl.format(due=_said_in_dutch(job.at), instruction=job.instruction)
            self.jobs.skip(member.id, job, en, phone=JOB_FAILED, dutch=nl)
            return
        run = self.jobs.start(member.id, job)
        if run is not None:
            self._finish(member.id, run, await self._run(member, job))

    def _finish(self, member_id: str, run: str, did: _Did) -> None:
        try:
            if isinstance(did, _Quiet):
                self.jobs.finish_quietly(member_id, run, did.job, did.at)
                return
            text, body = did
            self.jobs.finish(member_id, run, text.en, phone=body, dutch=text.nl if text.nl != text.en else None)
        except Exception:
            self._unwritten[member_id, run] = did
            raise

    async def _tell_the_phone(self, member: Member) -> None:
        """One notification for every run it was not told of yet, also those of a round that was broken off."""
        waits = self.jobs.phone_waits(member.id)
        if not waits:
            return
        says = {body for run, body in waits.items() if run not in self._phone_told}
        if says:
            # The fixed words only, never what the file says: an earlier Marcel may have had other words.
            # Not told unless Apple took it: then they are tried again at the next round.
            body = next((body for body in _PRESSING if body in says), JOB_DONE)
            if not await self.push.answered(member, body=_ON_THE_PHONE[body]):
                return
            self._phone_told.update(waits)
        self.jobs.phone_told(member.id, list(waits))
        self._phone_told.difference_update(waits)

    async def _run(self, member: Member, job: Job) -> _Did:
        """What the job answered, in both languages where Marcel adds words of its own, and what the member's phone
        is told. Or that it had nothing new to tell, which only a repeating job can say."""
        refusal = _Refusal(message=_REFUSED, question_message=_UNANSWERED)

        def nothing_new(ctx: RunContext[MemberDeps]) -> _Quiet:
            if refusal.refused:
                raise ModelRetry(_QUIET_REFUSED)
            if _steps_in_the_last(ctx.messages) > 1:
                raise ModelRetry(_QUIET_ALONE)
            return _Quiet(job, self.jobs.now())

        prompt = _PROMPT.format(instruction=job.instruction, due=_said(job.at), now=_said(self.jobs.now()))
        repeats = job.repeat != 'once'
        try:
            async with asyncio.timeout(self.max_seconds):
                result = await self.agent.run(
                    f'{prompt}{_MAY_BE_QUIET}' if repeats else prompt,
                    model=self.model,
                    deps=MemberDeps.of(member, unattended=True),
                    # Always an answer: a run nobody watches never ends waiting for the member.
                    output_type=[str, ToolOutput(nothing_new, name=NOTHING_NEW, description=_QUIET_DESCRIPTION)]
                    if repeats
                    else str,
                    usage_limits=UsageLimits(request_limit=None),
                    # Nobody is there to approve a step that asks first: it is refused, not left waiting (JOB-1).
                    capabilities=[refusal],
                    # Streamed, like a member's own turn.
                    event_stream_handler=_ignore,
                )
        except Exception:
            _log.exception('A job could not be done')
            return _FAILED.format(instruction=job.instruction), JOB_FAILED
        if isinstance(result.output, _Quiet):
            return result.output
        if stopped_at(result.new_messages()) is not None:
            # It says how far it came (MAR-226). The steps it did were done, so the phone is not told that nothing was.
            _log.warning('A job was stopped at its limit')
            unfinished = _UNFINISHED.format(instruction=job.instruction)
            return Said(f'{result.output} {unfinished.en}', f'{result.output} {unfinished.nl}'), JOB_UNSURE
        # What it found, and what it could not do without a yes, is its answer; the phone is told it needs the member.
        return Said(result.output, result.output), NEEDS_YOU if refusal.refused else JOB_DONE

    async def _tell(self, member_id: str) -> None:
        """Adds what the member's jobs did after everything already in their conversation, so its prompt cache
        holds. Not while a turn of theirs runs, and never between a question of Marcel's and their answer: then
        it is left for the next round."""
        done = {
            told.id: JobNotePart(
                content=told.text,
                source=ModelSource('job'),
                instruction=told.instruction,
                run=told.id,
                dutch=told.dutch,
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
        store = self.conversations.for_the_model(member_id)
        # Stored under the member's id and scope only, so the scope here cannot change what is
        # read. Kept as a second lock. JOB-1.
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


def _steps_in_the_last(messages: list[ModelMessage]) -> int:
    """How many tools the model called in its last answer."""
    last = next(message for message in reversed(messages) if isinstance(message, ModelResponse))
    return len(last.tool_calls)


async def owes_an_answer(conversations: MemberConversations, member_id: str) -> bool:
    """Whether the member's conversation waits for them: for the phone's answer, or their yes to a step."""
    # The member's main conversation is stored under their id and their scope only, so the
    # scope here cannot change what is read. Kept as a second lock. JOB-1.
    main = await conversations.of(member_id).load(member_id, scope=member_id)  # pragma: no mutate
    return main is not None and main.deferred_tool_requests is not None


def _said(at: datetime) -> str:
    return f'{at:%A} {at.day} {at:%B} at {at:%H:%M}'


def _said_in_dutch(at: datetime) -> str:
    return f'{day_and_month(at, DUTCH)} om {at:%H:%M}'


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
