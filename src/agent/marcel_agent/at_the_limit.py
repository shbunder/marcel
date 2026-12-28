"""MAR-226: at its limit Marcel stops tidily, keeps what it did, and the member can let it go on.

A message may spend so much (the turn budget) and take so long. At either, Marcel finishes the step it is in, starts
no new one, and the turn ends as a finished one: everything it did and found is kept in the conversation. It says how
far it is and asks with a card (MAR-10) whether to go on. A yes is a new run, so it gets the same amount again, and it
goes on from the conversation, so no finished step runs again. A no ends it, with what is there.

The daily limit stays firm: at it Marcel stops the same way and asks, and a yes stops again at once, before any model
call, until a parent raises the limit. A member without a daily limit may say yes three times per message (the
owner's answer to question 58, 2026-12-28). A job, with nobody there, never asks: it stops and says so.

The model library's own `WrapUpAtLimits` reads only its `UsageLimits` and the run's timeout, not the spend budgets, and
ends a run with an answer of the model, which needs money kept back for it. Here the model is not asked: the request
that would cross the limit is skipped (`SkipModelRequest`) and Marcel's own words take its place, with the question as
a call of the tool `go_on`, which asks the member first.
"""

import asyncio
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Literal, Protocol

from pydantic_ai import AgentRunResult, RunContext, Tool
from pydantic_ai.capabilities import AbstractCapability, WrapRunHandler
from pydantic_ai.exceptions import SkipModelRequest
from pydantic_ai.messages import (
    SYNTHESIZED_TOOL_RETURN_METADATA_KEY,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models import ModelRequestContext
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.spend_limits import SpendLimits

from marcel_agent.outside import this_turn

GO_ON = 'go_on'
"""The tool with which Marcel asks whether to go on with a message that reached its limit."""

GO_ON_WITH_TASK = 'go_on_with_task'
"""The tool with which Marcel asks what a helper's task waits for (helper_tasks.py): whether to go on at the task's
limit, or a step that asks first."""

ASKED = 'This is taking more than usual. Shall I go on?'
"""The question on the card."""

MOST_YESES = 3
"""How often a member without a daily limit may say yes to going on, per message."""

STOPPED = 'marcel/stoppedAt'
"""Metadata of a reply Marcel wrote itself at a limit, instead of the model: which limit."""

WENT_ON = 'The person said yes: go on from where you were. What is done above is done; do not do it again.'
"""What the model is told of a yes to going on."""

NOT_FINISHED = (
    'This step took too long and was broken off before it finished, so it is not known whether what was asked was '
    'done. Do not do it again on your own: tell the person, who can decide whether to try again.'
)
"""What the model is told of a step that hung when the time limit ended the turn. Says what a card reads as not known
(connections.py)."""

Limit = Literal['turn', 'time', 'daily']

_ASKS: dict[Limit, str] = {
    'turn': 'This is taking more than usual: I have done what I may do for one {what} at once.',
    'time': 'This is taking more than usual: I have taken the time I may take for one {what} at once.',
    'daily': "You have reached today's spending limit, so I stopped here.",
}
_JOB: dict[Limit, str] = {
    'turn': 'I stopped before I was done: this job reached the most that one job may spend.',
    'time': 'I stopped before I was done: this job reached the most time that one job may take.',
    'daily': "I stopped before I was done: today's spending limit is reached.",
}
_KEPT = 'What I found is kept here.'
_RAISE = 'A parent can raise the limit; then say yes, and I go on.'
_NO_MORE = (
    'I stopped here: I have gone on three times for this {what}, the most I may without a daily limit. '
    'Send a new message to go on with it.'
)
SAID_NO = 'Then I stop here. What I did so far stays in our conversation.'
"""Marcel's answer to a no."""


class _Deps(Protocol):
    @property
    def unattended(self) -> bool: ...

    @property
    def daily_budget_usd(self) -> Decimal | None: ...

    @property
    def clock(self) -> 'WorkClock': ...


def go_on() -> str:
    """Only Marcel's server calls this, to ask the person whether to go on with a message that reached its limit.
    Never call it yourself."""
    return WENT_ON


def _now() -> float:
    """The event loop's time, by which the turn's time limit is kept too."""
    return asyncio.get_running_loop().time()


def _nothing() -> None:
    """What a clock without an end does at its end."""


class WorkClock:
    """How long has been worked on a message, a job or a helper's task (MAR-278). A message's stands still while a task
    with a limit of its own runs, or the message would end the task; a task's while the member is asked something.

    `max_seconds`: after so much work `on_end` is called, once, to break off what hangs. Left out, never."""

    def __init__(self, max_seconds: float | None = None, on_end: Callable[[], object] = _nothing) -> None:
        self.on_end = on_end
        self.ran_out = False
        self._max_seconds = max_seconds
        self._worked = 0.0
        self._since: float | None = None
        self._end: asyncio.TimerHandle | None = None

    def elapsed(self) -> float:
        return self._worked if self._since is None else self._worked + _now() - self._since

    @contextmanager
    def running(self) -> Generator[None]:
        """Counts this. Inside a stretch that is counted already, as a helper's in a job, nothing changes."""
        if self._since is not None:
            yield
            return
        self._go()
        try:
            yield
        finally:
            self._stand()

    @contextmanager
    def standing_still(self) -> Generator[None]:
        """Does not count this, in a stretch that is counted."""
        self._stand()
        try:
            yield
        finally:
            self._go()

    def _go(self) -> None:
        self._since = _now()
        if self._max_seconds is not None:
            left = max(0.0, self._max_seconds - self._worked)
            self._end = asyncio.get_running_loop().call_later(left, self._ended)

    def _stand(self) -> None:
        self._worked, self._since = self.elapsed(), None
        if self._end is not None:
            self._end.cancel()

    def _ended(self) -> None:
        self.ran_out = True
        self.on_end()


@dataclass(kw_only=True)
class StopAtTheLimit(AbstractCapability[Any]):
    """Before each model request of a message that has done a step: when the daily limit or the message's own is
    spent, or the next step would end after the message's time, Marcel's own words take the place of the request."""

    limits: SpendLimits[Any]
    """Where the budgets below are counted."""
    daily: str
    turn: str
    """The names of the daily budget and of a run's own."""
    max_seconds: float
    """How long one run may take, by its clock."""
    what: Literal['message', 'task'] = 'message'
    """What the limit is of, in the words to the member."""
    # A fixed id: the tool is sent with it, and one that changed per turn would break the prompt cache.
    id: str | None = 'at_the_limit'
    _last: float | None = field(default=None, init=False)
    _longest_step: float = field(default=0.0, init=False)

    async def for_run(self, ctx: RunContext[Any]) -> 'StopAtTheLimit':
        """Its own longest step for each run: turns of different members run at once."""
        return replace(self)

    async def wrap_run(self, ctx: RunContext[Any], *, handler: WrapRunHandler) -> AgentRunResult[Any]:
        with ctx.deps.clock.running():
            return await handler()

    def get_toolset(self) -> FunctionToolset[Any]:
        return FunctionToolset([Tool(go_on, requires_approval=True)])

    async def before_model_request(
        self, ctx: RunContext[Any], request_context: ModelRequestContext
    ) -> ModelRequestContext:
        turn = this_turn(request_context.messages)
        time_up = self._time_up(ctx.deps.clock.elapsed())
        if _said_no(turn[-1]):
            raise SkipModelRequest(_written(SAID_NO, None))
        if not any(isinstance(message, ModelResponse) for message in turn):
            # Nothing done for this message yet: the library refuses it at a spent limit, with nothing to keep.
            return request_context
        limit = await self._reached(ctx, time_up=time_up)
        if limit is None:
            return request_context
        raise SkipModelRequest(_stop(ctx.deps, limit, turn, self.what))

    def _time_up(self, now: float) -> bool:
        """Whether a step as long as the longest so far would end after the run's time."""
        if self._last is not None:
            self._longest_step = max(self._longest_step, now - self._last)
        self._last = now
        return now + self._longest_step > self.max_seconds

    async def _reached(self, ctx: RunContext[Any], *, time_up: bool) -> Limit | None:
        spent = {status.budget.name for status in await self.limits.status(ctx) if status.exhausted}
        if self.daily in spent:
            return 'daily'
        if self.turn in spent:
            return 'turn'
        return 'time' if time_up else None


def _stop(deps: _Deps, limit: Limit, turn: Sequence[ModelMessage], what: str) -> ModelResponse:
    if deps.unattended:
        # Only its answer is kept, so that says how far it came.
        return _written(f'{_JOB[limit]} {how_far(turn)}', limit)
    far = f'{how_far(turn)} {_KEPT}'
    if limit == 'daily':
        return _written(f'{_ASKS[limit]} {far} {_RAISE}', limit, ask=True)
    if deps.daily_budget_usd is None and _yeses(turn) >= MOST_YESES:
        return _written(f'{_NO_MORE.format(what=what)} {far}', limit)
    return _written(f'{_ASKS[limit].format(what=what)} {far}', limit, ask=True)


def _written(text: str, limit: Limit | None, *, ask: bool = False) -> ModelResponse:
    parts: list[TextPart | ToolCallPart] = [TextPart(text)]
    if ask:
        # A call with None is read as one without arguments too (MAR-278).
        parts.append(ToolCallPart(GO_ON, {}))  # pragma: no mutate
    # Any word that is not a limit's says the same as 'no' (MAR-278).
    return ModelResponse(parts=parts, metadata={STOPPED: limit or 'no'})  # pragma: no mutate


_GOING_ON = (GO_ON, GO_ON_WITH_TASK)


def how_far(turn: Sequence[ModelMessage]) -> str:
    """How far this message is, in the steps it finished, by the names of their tools."""
    done = _answered(turn)
    steps = [call.tool_name for call in _calls(turn) if call.tool_call_id in done and call.tool_name not in _GOING_ON]
    names = ', '.join(dict.fromkeys(name.replace('_', ' ') for name in steps))
    counted = '1 step' if len(steps) == 1 else f'{len(steps)} steps'
    return f'So far I have done {counted} for this ({names}).'


def _answered(messages: Sequence[ModelMessage]) -> set[str]:
    """The ids of the calls these messages hold a result of."""
    return {
        part.tool_call_id
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }


def _calls(messages: Sequence[ModelMessage]) -> list[ToolCallPart]:
    return [call for message in messages if isinstance(message, ModelResponse) for call in message.tool_calls]


def _yeses(turn: Sequence[ModelMessage]) -> int:
    return sum(
        1
        for message in turn
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == GO_ON and part.outcome == 'success'
    )


def _said_no(message: ModelMessage) -> bool:
    """Whether this request answers the question to go on with a no from the member. A no the library made up, as when
    the member typed something else, comes with what they typed, and that is answered."""
    return any(
        isinstance(part, ToolReturnPart)
        and part.tool_name == GO_ON
        and part.outcome == 'denied'
        and not (part.metadata or {}).get(SYNTHESIZED_TOOL_RETURN_METADATA_KEY)
        for part in message.parts
    )


def stopped_at(messages: Sequence[ModelMessage]) -> Limit | None:
    """The limit at which Marcel stopped a run, given its messages; None when it was not stopped at one."""
    for message in reversed(messages):
        if isinstance(message, ModelResponse):
            stopped = (message.metadata or {}).get(STOPPED)
            return stopped if stopped in _ASKS else None
    return None


def unfinished(messages: Sequence[ModelMessage]) -> list[ToolCallPart]:
    """The calls these messages made that have no result."""
    done = _answered(messages)
    return [call for call in _calls(messages) if call.tool_call_id not in done]


def broken_off(calls: Sequence[ToolCallPart], run_id: str | None) -> ModelRequest:
    """The results of steps that hung, each named as not finished."""
    return ModelRequest(
        parts=[
            ToolReturnPart(call.tool_name, NOT_FINISHED, tool_call_id=call.tool_call_id, outcome='failed')
            for call in calls
        ],
        run_id=run_id,
    )
