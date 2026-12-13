"""What the app is told when a turn ends in an error: one plain sentence, and a code it can act on.

The error itself goes to the server's log. Its text is written for developers, and can hold
things the member should not see.
"""

import logging
from collections.abc import AsyncIterator

from ag_ui.core import BaseEvent
from pydantic_ai.ui import UIEventStream
from pydantic_ai.ui.ag_ui import AGUIAdapter
from pydantic_ai.ui.ag_ui._event_stream import AGUIEventStream
from pydantic_ai_harness.spend_limits import SpendLimitExceeded

_log = logging.getLogger(__name__)


class TookTooLongError(Exception):
    """A turn ran past its time limit. Its text is written for the member."""


def plainly(error: Exception) -> tuple[str, str]:
    """The code and the sentence the member is shown for this error."""
    if isinstance(error, TookTooLongError):
        return 'took_too_long', str(error)
    if isinstance(error, SpendLimitExceeded):
        return 'daily_limit', "You have reached today's spending limit. A parent can raise it."
    return 'failed', "Something went wrong on Marcel's side, so this message was not answered. Try again in a moment."


class _PlainEventStream(AGUIEventStream):
    async def on_error(self, error: Exception) -> AsyncIterator[BaseEvent]:
        code, sentence = plainly(error)
        if code == 'failed':
            _log.error('A turn ended with an error', exc_info=error)
        # The library writes the error event from the error's text, so it is handed the sentence.
        async for event in super().on_error(Exception(sentence)):
            yield event.model_copy(update={'code': code})


class PlainAdapter(AGUIAdapter):
    """The model library's AG-UI handling, except that errors reach the app in plain words."""

    def build_event_stream(self) -> UIEventStream:
        built = super().build_event_stream()
        # The library's own stream, exactly as it was set up, made to answer errors plainly. A
        # subclass that only adds a method, so swapping the class changes nothing else.
        built.__class__ = _PlainEventStream
        return built
