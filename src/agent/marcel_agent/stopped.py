"""MAR-259: a turn the member stopped keeps what Marcel wrote so far.

The model library saves a conversation only when a turn finishes, and keeps nothing of one that was stopped. It does
hand over what the stopped turn had: the member's message, what was done, and the reply so far, marked by the library
itself as `interrupted`. That is added to the conversation here, so the member sees it again, and the model goes on
from it, after the next message.

A turn that ran out of time is kept the same way (MAR-226): a step that hung is kept as broken off, so neither the model
nor the member takes it for done, nor for not done.
"""

from dataclasses import replace

from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.exceptions import RunCancelled
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolCallPart

from marcel_agent.at_the_limit import broken_off, unfinished


async def keep_what_was_written(
    store: ConversationStore, member_id: str, stopped: RunCancelled, *, hung: bool = False
) -> list[ToolCallPart]:
    """Adds what the stopped turn wrote to the end of the member's conversation. `hung`: the turn ran out of time, and
    each step still under way is kept as broken off, not finished (MAR-226). Returns those steps."""
    # What the turn brought: everything before it is the conversation as it was, which may have been trimmed for the
    # model, so it is not saved from here.
    written = [message for message in stopped.all_messages() if message.run_id == stopped.run_id]
    steps = unfinished(written) if hung else []
    if steps:
        written.append(broken_off(steps, stopped.run_id))
    conversation = await store.load(member_id, scope=member_id) or Conversation(conversation_id=member_id)
    conversation.messages += _without_what_is_kept(written, conversation.messages)
    await store.save(conversation, scope=member_id)
    return steps


def _without_what_is_kept(written: list[ModelMessage], kept: list[ModelMessage]) -> list[ModelMessage]:
    """What the turn wrote, without what the library merged into its first request from the stored request the
    conversation ends with. Only the introduction is stored that way (MAR-6): the member's first message is then sent
    to the model in one request with it. Kept as it was, the introduction showed twice and the member's message not at
    all (MAR-362). A finished turn is saved apart from it the same way, by the library itself."""
    last = kept[-1] if kept else None
    first = next(iter(written), None)
    if not isinstance(last, ModelRequest) or not isinstance(first, ModelRequest):
        return written
    own = [part for part in first.parts if part not in last.parts]
    return [replace(first, parts=own), *written[1:]]
