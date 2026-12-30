"""What the app is told in words the member reads: when a turn ends in an error, and when Marcel asks.

An error becomes one plain sentence, in the member's language (MAR-250), and a code the app can act on.
The error itself goes to the server's log: its text is written for developers, and can hold things the
member should not see.

A question for the member is the model library's AG-UI interrupt. Its `message` is the one
standard place for the words the member is shown, so a tool's own question (see
connections.py) goes there. The button has no standard place; it travels in the interrupt's
`metadata`, beside a copy of the question, so the app can tell a declared question from an
"Approve tool(arguments)?" of the library or of connections.py. Every question also carries the card the app
draws (`metadata.card`, questions.py): the connection's words with each value the AI chose kept apart.
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta, tzinfo
from functools import cached_property
from typing import Any, ClassVar

from ag_ui.core import BaseEvent, RunAgentInput, RunFinishedCancelledOutcome
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import NativeToolReturnPart, ToolCallPart
from pydantic_ai.tools import DeferredToolApprovalResult, DeferredToolResults, ToolApproved, ToolDenied
from pydantic_ai.ui import UIEventStream
from pydantic_ai.ui.ag_ui import AGUIAdapter
from pydantic_ai.ui.ag_ui._event_stream import AGUIEventStream
from pydantic_ai.ui.ag_ui._interrupt import (
    Interrupt,
    RunFinishedInterruptOutcome,
    RunFinishedSuccessOutcome,
    resume_entry_to_approval,
)
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

from marcel_agent.agent import spent_its_own_limit
from marcel_agent.questions import own_card
from marcel_agent.words import ENGLISH, Language, Said

_log = logging.getLogger(__name__)


class TookTooLongError(Exception):
    """A turn ran past its time limit. `said` is written for the member, in both languages; the error's own text is
    the English."""

    def __init__(self, said: Said) -> None:
        super().__init__(said.en)
        self.said = said


TOO_MUCH_FOR_ONE_MESSAGE = Said(
    'This needed more work than Marcel may do for one message, so it was stopped. Try again, or ask for less at once.',
    'Dit vroeg meer werk dan Marcel voor één bericht mag doen, dus het is gestopt. '
    'Probeer opnieuw, of vraag minder tegelijk.',
)
DAILY_LIMIT = Said(
    "You have reached today's spending limit. A parent can raise it.",
    'Je hebt de uitgavenlimiet van vandaag bereikt. Een ouder kan ze verhogen.',
)
FAILED = Said(
    "Something went wrong on Marcel's side, so this message was not answered. Try again in a moment.",
    'Er ging iets mis bij Marcel, dus dit bericht kreeg geen antwoord. Probeer het zo meteen opnieuw.',
)
NOT_FINISHED = Said(
    "Something went wrong on Marcel's side, so this was not finished.",
    'Er ging iets mis bij Marcel, dus dit is niet afgemaakt.',
)
MAY_HAVE_BEEN_DONE = Said(
    'What you said yes to may have been done, and it will not be done again.',
    'Waar je ja op zei, kan gedaan zijn, en het wordt niet nog eens gedaan.',
)


MEMBER_SAID_NO = 'The member said no to this, so it was not done: nothing was sent or changed.'
"""What the model is told after the member's no (MAR-366), in place of the library's "The tool call was denied.",
which the model read as the service refusing, and then invented a setting to blame."""


def _told_the_model(approval: DeferredToolApprovalResult | bool) -> DeferredToolApprovalResult | bool:
    """The member's no in words that say it was theirs; a yes as it is."""
    return replace(approval, message=MEMBER_SAID_NO) if isinstance(approval, ToolDenied) else approval


def _answers(run: object) -> list[tuple[str, DeferredToolApprovalResult]]:
    """Each question this request answers, by its id, as the model library reads the answer. With one malformed
    answer among them nothing is answered: the library then ends the run with an error before any is carried out.
    Not a run, nothing is answered."""
    if not isinstance(run, RunAgentInput):
        return []
    try:
        return [(entry.interrupt_id, resume_entry_to_approval(entry)) for entry in run.resume or []]
    except UserError:
        return []


def questions_answered(run: object) -> list[str]:
    """The ids of the questions this request answers, yes or no."""
    return [question for question, _ in _answers(run)]


def questions_said_yes(run: object) -> list[str]:
    """The ids of the questions this request says yes to."""
    return [question for question, approval in _answers(run) if isinstance(approval, ToolApproved)]


def new_day(zone: tzinfo, now: datetime) -> datetime:
    """The next midnight where the family lives, after `now`: when the daily spending limit starts over (MAR-205)."""
    tomorrow = now.astimezone(zone).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time(), tzinfo=zone)


def as_the_app_reads_it(moment: datetime) -> str:
    """A moment in ISO 8601, in UTC, to the second: `2026-12-28T23:00:00Z`."""
    return moment.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')


def plainly(error: Exception, language: Language = ENGLISH) -> tuple[str, str]:
    """The code and the sentence the member is shown for this error, in their language."""
    code, said = _plainly(error)
    return code, said.in_(language)


def _plainly(error: Exception) -> tuple[str, Said]:
    """The code and the sentence the member is shown for this error, in both languages."""
    if isinstance(error, TookTooLongError):
        return 'took_too_long', error.said
    # The per-turn cap raises the same error as the daily budget. A turn that needed too much is not today's
    # limit, and the member can try again.
    if spent_its_own_limit(error):
        return 'failed', TOO_MUCH_FOR_ONE_MESSAGE
    if isinstance(error, SpendLimitExceeded):
        return 'daily_limit', DAILY_LIMIT
    return 'failed', FAILED


def after_a_yes(sentence: Said) -> Said:
    """What stopped a turn that carried out a yes to a question (MAR-200): whatever stopped it, and then that the yes
    may have been done; but not to try it again."""
    first = NOT_FINISHED if sentence == FAILED else sentence
    return Said(f'{first.en} {MAY_HAVE_BEEN_DONE.en}', f'{first.nl} {MAY_HAVE_BEEN_DONE.nl}')


class _PlainEventStream(AGUIEventStream):
    # Where the family lives, for when the daily limit starts over, and the language the member reads (MAR-250).
    # Set by the adapter that builds the stream.
    zone: tzinfo = UTC
    language: Language = ENGLISH

    async def before_stream(self) -> AsyncIterator[BaseEvent]:
        # The turn says what it answers, in the protocol's own place for it: a question is in the conversation
        # only once its turn is over, and another phone can open the app meanwhile (MAR-103).
        # The library gives one event here, RUN_STARTED.
        async for event in super().before_stream():
            yield event.model_copy(update={'input': self.run_input})

    async def on_error(self, error: Exception) -> AsyncIterator[BaseEvent]:
        code, said = _plainly(error)
        # A yes to a question may have been carried out before the turn failed (MAR-200).
        if questions_said_yes(self.run_input):
            said = after_a_yes(said)
        sentence = said.in_(self.language)
        if code == 'failed':
            _log.error('A turn ended with an error', exc_info=error)
        # The library writes the error event from the error's text, so it is handed the sentence.
        # At the daily limit the app says "Try again" from the family's next midnight on (MAR-205).
        update: dict[str, str] = {'code': code}
        if code == 'daily_limit':
            update['tryAgainAt'] = as_the_app_reads_it(new_day(self.zone, datetime.now().astimezone()))
        async for event in super().on_error(Exception(sentence)):
            yield event.model_copy(update=update)

    async def handle_builtin_tool_return(self, part: NativeToolReturnPart) -> AsyncIterator[BaseEvent]:
        # LIB-1: Claude may send the result of its own tool search only in its next reply, after the
        # phone's answer or the member's yes. The library's stream never saw that search start there and
        # fails on its result. The app saw the search start in the earlier reply; its late result is left out.
        # The conversation still keeps it: it is saved from the run, not from what the app is sent.
        if part.tool_call_id not in self._builtin_tool_call_ids:
            return
        async for event in super().handle_builtin_tool_return(part):
            yield event

    def _build_outcome(self) -> RunFinishedInterruptOutcome | RunFinishedSuccessOutcome | None:
        """How the turn ended, with each question in the words its tool declared, if it did, and the card the app
        draws for it (MAR-10)."""
        outcome = super()._build_outcome()
        if not isinstance(outcome, RunFinishedInterruptOutcome):
            return outcome
        # The library makes that outcome only from a result with calls that ask, so there is one.
        result: Any = self._result
        calls: dict[str | None, ToolCallPart] = {call.tool_call_id: call for call in result.output.approvals}
        interrupts = [
            _asked(interrupt, calls.get(interrupt.tool_call_id), self.language) for interrupt in outcome.interrupts
        ]
        return outcome.model_copy(update={'interrupts': interrupts})

    async def after_stream(self) -> AsyncIterator[BaseEvent]:
        async for event in super().after_stream():
            yield _as_stopped(event) if self.cancelled is not None else event


def _as_stopped(event: BaseEvent) -> BaseEvent:
    """The last event of a turn the member stopped (MAR-259), with AG-UI's own outcome for it. The library gives that
    only to an app that says it speaks AG-UI 1.0; without it, a stopped turn would read as one that finished."""
    return event.model_copy(update={'outcome': RunFinishedCancelledOutcome()})


UNDECLARED = 'undeclared'
"""Where connections.py puts the question of a call that has none in its tool's own words. The app gets it as the
message, with no button, as it gets the library's own question."""


def _asked(interrupt: Interrupt, call: ToolCallPart | None, language: Language) -> Interrupt:
    """The question in the words its tool declared, if it did, with the card the app draws. One asked without a card,
    as the library asks about Marcel's own tools after a mail or a page (SAFE-1), gets one in Marcel's own words, in the
    member's language (MAR-355)."""
    asked = dict(interrupt.metadata or {})
    message = asked.pop(UNDECLARED, None) or asked.get('question') or interrupt.message
    if 'card' not in asked and call is not None:
        asked['card'] = own_card(call.tool_name, call.args_as_dict(), language)
    return interrupt.model_copy(update={'message': message, 'metadata': asked or None})


class PlainAdapter(AGUIAdapter):
    """The model library's AG-UI handling, except that errors reach the app in plain words, a
    question in its tool's own words, a turn says first what it answers (MAR-103), a search
    result whose search the stream did not see is left out (LIB-1), and a stopped turn says so (MAR-259).
    `where` gives one for the family's time zone, which says when the daily limit starts over (MAR-205), and for the
    language the member reads its errors in (MAR-250)."""

    zone: ClassVar[tzinfo] = UTC
    language: ClassVar[Language] = ENGLISH

    @classmethod
    def where(cls, zone: tzinfo, language: Language = ENGLISH) -> type['PlainAdapter']:
        """The adapter for a family that lives in this time zone, for a member who reads this language."""
        return type(cls.__name__, (cls,), {'zone': zone, 'language': language})

    @cached_property
    def deferred_tool_results(self) -> DeferredToolResults | None:
        """The member's answers, each no told to the model as the member's own (MAR-366)."""
        results = super().deferred_tool_results
        if results is None:
            return None
        approvals = {call: _told_the_model(approval) for call, approval in results.approvals.items()}
        return replace(results, approvals=approvals)

    def build_event_stream(self) -> UIEventStream:
        built = super().build_event_stream()
        # The library's own stream, exactly as it was set up, made to answer errors plainly. A
        # subclass that only adds a method, so swapping the class changes nothing else.
        built.__class__ = _PlainEventStream
        assert isinstance(built, _PlainEventStream)
        built.zone = self.zone
        built.language = self.language
        return built
