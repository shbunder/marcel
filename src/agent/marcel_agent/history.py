"""The conversation so far, in the form the app is handed it."""

from collections.abc import Sequence
from typing import TypedDict

from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.ui.ag_ui import AGUIAdapter


class SoFar(TypedDict):
    # AG-UI messages, oldest first.
    messages: list[dict[str, object]]
    # When each message was said, by message id.
    times: dict[str, str]
    # Whether Marcel is still answering. The app then follows the reply with GET /agent.
    running: bool


def for_the_app(entries: Sequence[ConversationEntry], *, running: bool = False) -> SoFar:
    """Stored messages as AG-UI messages, plus the time each was said, by message id.

    The model library decides what a client may see: what the member typed, Marcel's replies
    and its tool steps. Marcel's instructions and the notes it keeps are left out.
    """
    messages: list[dict[str, object]] = []
    times: dict[str, str] = {}
    for entry in entries:
        said_at = entry.message.timestamp
        for position, message in enumerate(AGUIAdapter.dump_messages([entry.message])):
            # What the member typed keeps the id their app gave it. For everything else the
            # library makes up a new id on every load, so it gets one from where it is stored.
            if message.role != 'user':
                message = message.model_copy(update={'id': f'{entry.id}.{position}'})
            messages.append(message.model_dump(by_alias=True))
            # A message itself carries no time, and the app draws day separators. The library
            # allows a stored message without one; such a message is given without a time.
            if said_at is not None:
                times[message.id] = said_at.isoformat()
    return {'messages': messages, 'times': times, 'running': running}
