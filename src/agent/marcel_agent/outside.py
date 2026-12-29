"""SAFE-1: the record that a turn has read content from outside the family, such as a mail or a page.

The agent sets it on results and asks by it; a summary written during the turn takes it over (summaries.py)."""

from collections.abc import Sequence

from pydantic_ai.messages import (
    SYNTHESIZED_TOOL_RETURN_METADATA_KEY,
    CompactionPart,
    ModelMessage,
    ModelRequest,
    ToolReturnPart,
    UserPromptPart,
)

OUTSIDE_CONTENT = 'marcel/outside'
"""Metadata of a tool result that came from outside the family, as the tool is marked open_world, and of a summary
that took the place of one."""


def is_outside(part: object) -> bool:
    """Whether this part of a message holds content from outside the family."""
    return isinstance(part, ToolReturnPart | CompactionPart) and (part.metadata or {}).get(OUTSIDE_CONTENT) is True


def read_outside_this_turn(messages: Sequence[ModelMessage]) -> bool:
    """Whether this turn read content from outside the family. The turn starts at the member's last message, which a
    resumed turn carries too, so a question answered by the member does not end the rule."""
    return any(is_outside(part) for message in this_turn(messages) for part in message.parts)


def this_turn(messages: Sequence[ModelMessage]) -> list[ModelMessage]:
    """The messages of the turn under way, in order, from the member's last message on."""
    latest_first = []
    for message in reversed(messages):
        latest_first.append(message)
        if starts_a_turn(message):
            break
    return latest_first[::-1]


def starts_a_turn(message: ModelMessage) -> bool:
    """Whether the member said something here. What a tool sends along with its result is kept the same way, in the
    request with that result; a result the library made up, to close a call left open, was sent by no tool."""
    return (
        isinstance(message, ModelRequest)
        and any(isinstance(part, UserPromptPart) for part in message.parts)
        and not any(
            isinstance(part, ToolReturnPart) and not (part.metadata or {}).get(SYNTHESIZED_TOOL_RETURN_METADATA_KEY)
            for part in message.parts
        )
    )
