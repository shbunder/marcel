"""What the app is told in words the member reads: when a turn ends in an error, and when Marcel asks.

An error becomes one plain sentence, in the member's language (MAR-250), and a code the app can act on.
The error itself goes to the server's log: its text is written for developers, and can hold things the
member should not see.

A question for the member is the model library's AG-UI interrupt. Its `message` is the one
standard place for the words the member is shown, so a tool's own question (see
connections.py) goes there. The button has no standard place; it travels in the interrupt's
`metadata`, beside a copy of the question, so the app can tell a declared question from the
library's own "Approve tool(arguments)?".
"""

import logging
from collections.abc import AsyncIterator
from typing import ClassVar

from ag_ui.core import BaseEvent, RunFinishedEvent
from pydantic_ai.messages import NativeToolReturnPart
from pydantic_ai.ui import UIEventStream
from pydantic_ai.ui.ag_ui import AGUIAdapter
from pydantic_ai.ui.ag_ui._event_stream import AGUIEventStream
from pydantic_ai.ui.ag_ui._interrupt import Interrupt, RunFinishedInterruptOutcome
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

from marcel_agent.agent import TURN_BUDGET
from marcel_agent.words import ENGLISH, Language, Said

_log = logging.getLogger(__name__)


TOOK_TOO_LONG = Said(
    'Marcel took too long to answer and was stopped. Nothing from this turn was kept.',
    'Marcel deed er te lang over en is gestopt. Van dit antwoord is niets bewaard.',
)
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


class TookTooLongError(Exception):
    """A turn ran past its time limit."""

    def __init__(self) -> None:
        super().__init__(TOOK_TOO_LONG.en)


def plainly(error: Exception, language: Language = ENGLISH) -> tuple[str, str]:
    """The code and the sentence the member is shown for this error, in their language."""
    if isinstance(error, TookTooLongError):
        return 'took_too_long', TOOK_TOO_LONG.in_(language)
    # The per-turn cap (agent.py, Budget(name='turn')) raises the same error as the daily budget, and
    # the library names the budget only in its text. A turn that needed too much is not today's limit,
    # and the member can try again.
    if isinstance(error, SpendLimitExceeded) and str(error).startswith(f'Budget {TURN_BUDGET!r} '):
        return 'failed', TOO_MUCH_FOR_ONE_MESSAGE.in_(language)
    if isinstance(error, SpendLimitExceeded):
        return 'daily_limit', DAILY_LIMIT.in_(language)
    return 'failed', FAILED.in_(language)


class _PlainEventStream(AGUIEventStream):
    language: ClassVar[Language] = ENGLISH

    async def before_stream(self) -> AsyncIterator[BaseEvent]:
        # The turn says what it answers, in the protocol's own place for it: a question is in the conversation
        # only once its turn is over, and another phone can open the app meanwhile (MAR-103).
        # The library gives one event here, RUN_STARTED.
        async for event in super().before_stream():
            yield event.model_copy(update={'input': self.run_input})

    async def on_error(self, error: Exception) -> AsyncIterator[BaseEvent]:
        code, sentence = plainly(error, self.language)
        if code == 'failed':
            _log.error('A turn ended with an error', exc_info=error)
        # The library writes the error event from the error's text, so it is handed the sentence.
        async for event in super().on_error(Exception(sentence)):
            yield event.model_copy(update={'code': code})

    async def handle_builtin_tool_return(self, part: NativeToolReturnPart) -> AsyncIterator[BaseEvent]:
        # LIB-1: Claude may send the result of its own tool search only in its next reply, after the
        # phone's answer or the member's yes. The library's stream never saw that search start there and
        # fails on its result. The app saw the search start in the earlier reply; its late result is left out.
        # The conversation still keeps it: it is saved from the run, not from what the app is sent.
        if part.tool_call_id not in self._builtin_tool_call_ids:
            return
        async for event in super().handle_builtin_tool_return(part):
            yield event

    async def after_stream(self) -> AsyncIterator[BaseEvent]:
        async for event in super().after_stream():
            yield _in_declared_words(event)


def _in_declared_words(event: BaseEvent) -> BaseEvent:
    """The last event of a turn, with each question in the words its tool declared, if it did."""
    if not isinstance(event, RunFinishedEvent) or not isinstance(event.outcome, RunFinishedInterruptOutcome):
        return event
    interrupts = [_asked(interrupt) for interrupt in event.outcome.interrupts]
    return event.model_copy(update={'outcome': event.outcome.model_copy(update={'interrupts': interrupts})})


def _asked(interrupt: Interrupt) -> Interrupt:
    question = (interrupt.metadata or {}).get('question')
    return interrupt if question is None else interrupt.model_copy(update={'message': question})


class _DutchEventStream(_PlainEventStream):
    language: ClassVar[Language] = 'nl'


class PlainAdapter(AGUIAdapter):
    """The model library's AG-UI handling, except that errors reach the app in plain words (in English; see
    `speaking`), a question in its tool's own words, a turn says first what it answers (MAR-103), and a search
    result whose search the stream did not see is left out (LIB-1)."""

    stream: ClassVar[type[_PlainEventStream]] = _PlainEventStream

    def build_event_stream(self) -> UIEventStream:
        built = super().build_event_stream()
        # The library's own stream, exactly as it was set up, made to answer errors plainly. A
        # subclass that only adds methods, so swapping the class changes nothing else.
        built.__class__ = self.stream
        return built

    @staticmethod
    def speaking(language: Language) -> type['PlainAdapter']:
        """The adapter whose errors are in this language."""
        return DutchAdapter if language == 'nl' else PlainAdapter


class DutchAdapter(PlainAdapter):
    """The same, with its errors in Dutch."""

    stream: ClassVar[type[_PlainEventStream]] = _DutchEventStream
