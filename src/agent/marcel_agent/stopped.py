"""MAR-259: a turn the member stopped keeps what Marcel wrote so far.

The model library saves a conversation only when a turn finishes, and keeps nothing of one that was stopped. It does
hand over what the stopped turn had: the member's message, what was done, and the reply so far, marked by the library
itself as `interrupted`. That is added to the conversation here, so the member sees it again, and the model goes on
from it, after the next message.
"""

from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.exceptions import RunCancelled


async def keep_what_was_written(store: ConversationStore, member_id: str, stopped: RunCancelled) -> None:
    """Adds what the stopped turn wrote to the end of the member's conversation."""
    # What the turn brought: everything before it is the conversation as it was, which may have been trimmed for the
    # model, so it is not saved from here.
    written = [message for message in stopped.all_messages() if message.run_id == stopped.run_id]
    conversation = await store.load(member_id, scope=member_id) or Conversation(conversation_id=member_id)
    conversation.messages += written
    await store.save(conversation, scope=member_id)
