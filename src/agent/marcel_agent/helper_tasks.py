"""MAR-278: a goal for a helper, such as something to find or do in a browser.

The family's connection service can mark a group of its tools as small steps "for a helper, with a goal". Marcel then
sees one tool in their place, such as `browse(goal)`. A task of it is a second, short conversation: a helper with only
those steps, the goal, and nothing else: no memory, no files, no phone, no other connection. Marcel's own
conversation holds the goal and the answer, not the pages. This module knows no browser: it does this for any group
marked so.

What a task costs is counted by marcel-agent itself, before and after every step, in the member's daily limit. It has
a limit of its own beside that, in dollars and in time; the message that asked for it stands still meanwhile.

A task that needs the member, at its limit or for a step that asks first, waits, and the member is asked with a card.
A tool call that waits for an answer could be asked about only once, so each question is a call of its own, of the tool
`go_on_with_task`, which Marcel's code makes and never the AI. A yes goes on from where the task was; anything else
ends it. It waits in memory only: after a restart, or half an hour, a yes finds it closed and says so.

A job, with nobody there, never asks: its helper stops at the job's own limits, and says what it found.
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

from pydantic_ai import (
    Agent,
    ApprovalRequired,
    CancellationToken,
    DeferredToolRequests,
    DeferredToolResults,
    RunContext,
    Tool,
    ToolApproved,
    ToolDenied,
    ToolFailed,
    UsageLimits,
    capture_run_messages,
)
from pydantic_ai.capabilities import AbstractCapability, CapabilityOrdering
from pydantic_ai.exceptions import AgentRunError, RunCancelled, SkipModelRequest
from pydantic_ai.messages import (
    AgentStreamEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models import Model, ModelRequestContext
from pydantic_ai.tools import ToolAnnotations
from pydantic_ai.toolsets import AbstractToolset, FunctionToolset
from pydantic_ai_harness.deny_unanswered import DenyUnanswered
from pydantic_ai_harness.spend_limits import BatchSpendStore, Budget, SpendLimits

from marcel_agent.agent import (
    ASKS_BY_ITSELF,
    DAILY_BUDGET,
    TURN_BUDGET,
    LogUsage,
    MemberDeps,
    announce_the_hour,
    daily_limit,
    family_clock,
)
from marcel_agent.at_the_limit import GO_ON, GO_ON_WITH_TASK, STOPPED, StopAtTheLimit, WorkClock, stopped_at
from marcel_agent.config import Settings
from marcel_agent.connections import HelpersGroup, KitService, tasks_question

WAITS_FOR = 30 * 60.0
"""Seconds a task waits for the member's answer."""

GRACE = 120.0
"""Seconds a task may go past its time to finish the step it is in, before it is broken off. A step the member said yes
to is never cut off halfway: the connection answers it within a minute."""

_TASK_BUDGET = 'task'

_INSTRUCTIONS = """\
You do one task for an assistant, who gives you its goal. You have only the steps you are given, and you see nothing \
of the assistant's conversation. Take steps until the goal is reached or cannot be, and then answer.
"""
_ONE_AT_A_TIME = 'Another task of this person is under way, or waits for their answer. One task at a time: not started.'
_CLOSED = (
    'The task had been closed meanwhile: it waits for an answer for half an hour. Nothing more was done. Tell the '
    'person, and start it again if they still want it.'
)
_NEVER_YOURSELF = 'No task waits for an answer. Only the server calls this.'
_ANOTHER_ASKED = 'One question at a time: ask for this step again after the other.'
_WAITS = 'The task is not finished: it waits for the person, who is asked now.'
_WENT_WRONG = 'The task was broken off by an error, and is closed.'
_TOO_LONG = 'The task took too long at one step and was broken off. It is not known whether that step was done.'
_DAILY = "The task stopped here: today's spending limit is reached."
_MAY_I = 'To go on with this I need your yes first.'
_NOBODY = 'Nobody is there to say yes to this step, so it was not done. Do what you can without it.'

_log = logging.getLogger(__name__)


@dataclass(kw_only=True, eq=False)
class _Task:
    """A member's task, while it runs or waits for them."""

    group: HelpersGroup
    conversation: str | None
    clock: WorkClock
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    amount: str = field(default_factory=lambda: uuid.uuid4().hex)
    """What it spends is counted under this name. A new one is the same amount again."""
    said: list[ModelMessage] = field(default_factory=list[ModelMessage])
    waiting: list[ToolCallPart] = field(default_factory=list[ToolCallPart])
    """The steps that wait for the member's yes; one is asked about, the first."""
    words: str = ''
    """What Marcel says above the card."""
    waits_since: float = 0.0
    asked: bool = False

    @property
    def question(self) -> dict[str, Any]:
        """What the card is made from, in the call that asks."""
        first = self.waiting[0]
        if first.tool_name == GO_ON:
            return {'task': self.id}
        return {'task': self.id, 'step': first.tool_name, 'arguments': first.args_as_dict()}

    @property
    def expired(self) -> bool:
        return bool(self.waiting) and _now() - self.waits_since > WAITS_FOR


def _now() -> float:
    return asyncio.get_running_loop().time()


async def _streamed(_: RunContext[MemberDeps], events: AsyncIterable[AgentStreamEvent]) -> None:
    """Asks for the model's answers in pieces, as a message's are: a long one would otherwise run out of time."""
    async for _event in events:
        pass


class HelpWithTasks(AbstractCapability[MemberDeps]):
    """One tool for every group of the family's service that is for a helper, and the question a task waits with."""

    def __init__(self, services: Sequence[KitService], settings: Settings, spending: BatchSpendStore) -> None:
        """`spending`: the store the conversation's spending is counted in too, so both count in one daily limit."""
        super().__init__()
        # A fixed id, so its tools are described the same way every turn and the prompt cache holds.
        self.id = 'helper_tasks'
        self._services = tuple(services)
        self._settings = settings
        self._spending = spending
        self._tasks: dict[str, _Task] = {}
        self._closing: set[asyncio.Task[None]] = set()

    def get_ordering(self) -> CapabilityOrdering:
        """Before the message's own limit is looked at: what a task waits for is asked first."""
        return CapabilityOrdering(wraps=[StopAtTheLimit])

    def get_toolset(self) -> Any:
        return self._offered

    def _offered(self, ctx: RunContext[MemberDeps]) -> AbstractToolset[MemberDeps]:
        groups = [group for service in self._services for group in service.helpers()]
        offered = [group for group in groups if group.offered_to(ctx.deps)]
        tools = [self._tool(group) for group in offered]
        if not ctx.deps.unattended and (offered or _asked_before(ctx.messages)):
            tools.append(
                # Named GO_ON_WITH_TASK by the method's own name.
                Tool(
                    self.go_on_with_task,
                    metadata={ASKS_BY_ITSELF: True},
                    annotations=ToolAnnotations(open_world=True),
                )
            )
        return FunctionToolset(tools)

    def _tool(self, group: HelpersGroup) -> Tool[MemberDeps]:
        async def work_on(ctx: RunContext[MemberDeps], goal: str) -> str:
            return await self._start(ctx, group, goal)

        async def work_at(ctx: RunContext[MemberDeps], goal: str, site: str | None = None) -> str:
            return await self._start(ctx, group, goal, site=site or None)

        return Tool(
            work_at if group.helper.starts else work_on,
            name=group.helper.tool,
            description=group.helper.description,
            sequential=True,
            annotations=ToolAnnotations(open_world=True),
        )

    async def _start(
        self, ctx: RunContext[MemberDeps], group: HelpersGroup, goal: str, *, site: str | None = None
    ) -> str:
        """`site`: a site the member keeps a sign-in for, which the service signs in at, by code, before the helper
        starts. The helper itself cannot ask for one later, so no page can talk it into one (MAR-359)."""
        member = ctx.deps.member_id
        if (earlier := self._tasks.get(member)) is not None and not earlier.expired:
            raise ToolFailed(_ONE_AT_A_TIME)
        clock = ctx.deps.clock if ctx.deps.unattended else WorkClock(self._settings.max_seconds_per_task + GRACE)
        task = self._tasks[member] = _Task(group=group, conversation=ctx.conversation_id, clock=clock)
        try:
            if (silent := await group.not_answering(ctx)) is not None:
                raise ToolFailed(silent)
            if self._closing:
                # An earlier task that is still being ended would take the new one's page with it.
                await asyncio.wait(self._closing)
            # A restart, of Marcel only, can have left the last task's open: nothing of it is for this one.
            await group.end(ctx.deps)
            if site is not None and (refused := await group.start(ctx.deps, site)) is not None:
                raise ToolFailed(refused)
            return await self._work(ctx, task, prompt=goal)
        finally:
            await self._close_unless_waiting(ctx.deps, task)

    async def go_on_with_task(
        self, ctx: RunContext[MemberDeps], task: str, step: str | None = None, arguments: dict[str, Any] | None = None
    ) -> str:
        """Only Marcel's server calls this, to ask the person what a task waits for. Never call it yourself."""
        # `step` and `arguments` are what the card is drawn from when the app loads the conversation again. What is
        # asked and done here is what the task itself holds, whatever the call says.
        waits = self._tasks.get(ctx.deps.member_id)
        if not ctx.tool_call_approved:
            if waits is None or waits.id != task or not waits.asked:
                raise ToolFailed(_NEVER_YOURSELF)
            raise ApprovalRequired(metadata=tasks_question(self._services, waits.question))
        if waits is None or waits.id != task or waits.expired:
            return _CLOSED
        first, *others = waits.waiting
        waits.waiting, waits.asked = [], False
        if first.tool_name == GO_ON:
            waits.amount = uuid.uuid4().hex
            waits.clock = WorkClock(self._settings.max_seconds_per_task + GRACE)
        answers = DeferredToolResults(approvals={other.tool_call_id: ToolDenied(_ANOTHER_ASKED) for other in others})
        answers.approvals[first.tool_call_id] = ToolApproved()
        try:
            return await self._work(ctx, waits, answers=answers)
        finally:
            await self._close_unless_waiting(ctx.deps, waits)

    async def before_model_request(
        self, ctx: RunContext[MemberDeps], request_context: ModelRequestContext
    ) -> ModelRequestContext:
        waits = self._tasks.get(ctx.deps.member_id)
        if waits is None or not waits.waiting or waits.conversation != ctx.conversation_id:
            return request_context
        if waits.asked:
            # A yes was carried out before this request, so this is a no, or the member said something else.
            self._drop(ctx.deps.member_id)
            self._in_the_background(waits, ctx.deps)
            return request_context
        waits.asked = True
        raise SkipModelRequest(
            ModelResponse(parts=[TextPart(waits.words), ToolCallPart(GO_ON_WITH_TASK, waits.question)])
        )

    async def _work(
        self,
        ctx: RunContext[MemberDeps],
        task: _Task,
        *,
        prompt: str | None = None,
        answers: DeferredToolResults | None = None,
    ) -> str:
        """Let the helper work until it is done, or waits for the member. What to tell the AI."""
        stopping = CancellationToken()
        alone = ctx.deps.unattended
        if not alone:
            task.clock.on_end = stopping.cancel
        before = len(task.said)
        # A job's helper works by the job's own clock, which counts on within its run.
        with ctx.deps.clock.standing_still(), capture_run_messages() as said:
            try:
                result = await self._helper(ctx, task).run(
                    prompt,
                    deps=replace(ctx.deps, clock=task.clock),
                    message_history=task.said or None,
                    deferred_tool_results=answers,
                    # In a job, the job's own: what the task costs counts in the limit of the job.
                    run_id=ctx.run_id if alone else None,
                    usage_limits=UsageLimits(request_limit=None),
                    cancellation_token=stopping,
                    event_stream_handler=_streamed,
                )
            except RunCancelled as late:
                raise ToolFailed(_told(_TOO_LONG, said[before:])) from late
            except AgentRunError as error:
                _log.warning('A task of a helper went wrong', exc_info=error)
                raise ToolFailed(_told(_WENT_WRONG, said[before:])) from error
        new = result.new_messages()
        limit = stopped_at(new)
        if isinstance(result.output, str):
            return _told(result.output, new, on_the_way=limit is not None)
        if limit == 'daily':
            # The message itself stops there too, and asks.
            return _told(_DAILY, new)
        task.said, task.waiting = result.all_messages(), list(result.output.approvals)
        task.waits_since = _now()
        task.words = _last_words(new) if limit else _MAY_I
        return _told(_WAITS, new)

    def _helper(self, ctx: RunContext[MemberDeps], task: _Task) -> Agent[MemberDeps, str | DeferredToolRequests]:
        settings, alone, helper = self._settings, ctx.deps.unattended, task.group.helper
        amount = task.amount
        # A run's model is always one that can be asked; the library types it wider.
        assert isinstance(ctx.model, Model)
        limits = SpendLimits[MemberDeps](
            [
                daily_limit(),
                # A job's helper is held to the job's own limit.
                Budget(name=TURN_BUDGET, usd=settings.max_usd_per_job, window='run')
                if alone
                else Budget(
                    name=_TASK_BUDGET,
                    usd=settings.max_usd_per_task,
                    window='total',
                    scope=lambda _: amount,
                    retain=timedelta(days=2),
                ),
            ],
            store=self._spending,
            # The conversation's own day, or a task would count in another one than the message (MAR-205).
            clock=family_clock(settings.timezone),
        )
        at_the_limit = StopAtTheLimit(
            limits=limits,
            daily=DAILY_BUDGET,
            turn=TURN_BUDGET if alone else _TASK_BUDGET,
            max_seconds=settings.max_seconds_per_turn if alone else settings.max_seconds_per_task,
            what='task',
        )
        nobody = [DenyUnanswered[MemberDeps](message=_NOBODY)] if alone else []
        return Agent(
            settings.helper_model or ctx.model,
            # Only for the type checker (MAR-278).
            deps_type=MemberDeps,  # pragma: no mutate
            output_type=[str, DeferredToolRequests],
            instructions=f'{_INSTRUCTIONS}{helper.how}',
            toolsets=[task.group.steps(ctx.deps)],
            capabilities=[
                limits,
                at_the_limit,
                announce_the_hour(timezone=settings.timezone),
                LogUsage(helper=helper.tool),
                *nobody,
            ],
            # One step at a time: each is taken on the page the one before it left.
            model_settings={'cache': True, 'parallel_tool_calls': False},
        )

    def _drop(self, member: str) -> None:
        # The task is always there, so what is given when it is not changes nothing (MAR-278).
        self._tasks.pop(member, None)  # pragma: no mutate

    async def _close_unless_waiting(self, member: MemberDeps, task: _Task) -> None:
        if task.waiting:
            return
        self._drop(member.member_id)
        # Shielded, so it is also ended when the member stopped the message.
        await asyncio.shield(self._in_the_background(task, member))

    def _in_the_background(self, task: _Task, member: MemberDeps) -> asyncio.Task[None]:
        closing = asyncio.create_task(task.group.end(member))
        # Kept, because asyncio itself does not hold on to a running task.
        self._closing.add(closing)
        closing.add_done_callback(self._closing.discard)
        return closing


def _asked_before(messages: Sequence[ModelMessage]) -> bool:
    """Whether the conversation holds a task's question, which may still be answered."""
    return any(
        isinstance(part, ToolCallPart) and part.tool_name == GO_ON_WITH_TASK
        for message in messages
        for part in message.parts
    )


def _told(outcome: str, new: Sequence[ModelMessage], *, on_the_way: bool = True) -> str:
    """What the AI is told of a task: how it ended, what the helper said on the way if that is asked, and the
    addresses its steps were at, read from their results by code."""
    said = [line for line in _lines(new) if line != outcome] if on_the_way else []
    seen = _addresses(new)
    found = ['What was found so far:', *said] if said else []
    where = ['', 'Addresses:', *(f'- {address}' for address in seen)] if seen else []
    return '\n'.join([outcome, *found, *where])


def _addresses(messages: Sequence[ModelMessage]) -> list[str]:
    """The addresses the steps were at, each once, in order."""
    results = (
        part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    )
    seen = [str(result['address']) for result in results if isinstance(result, dict) and 'address' in result]
    return list(dict.fromkeys(seen))


def _lines(messages: Sequence[ModelMessage]) -> list[str]:
    """What the helper itself wrote. Marcel's own words at a limit are not its."""
    return [
        part.content
        for message in messages
        if isinstance(message, ModelResponse) and STOPPED not in (message.metadata or {})
        for part in message.parts
        if isinstance(part, TextPart) and part.content
    ]


def _last_words(messages: Sequence[ModelMessage]) -> str:
    """What Marcel wrote at the limit, for the member."""
    words = next(message.text for message in reversed(messages) if isinstance(message, ModelResponse))
    # There are always words at a limit; the '' is for the type (MAR-278).
    return words or ''  # pragma: no mutate
