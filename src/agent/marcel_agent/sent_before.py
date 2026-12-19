"""Which requests Marcel has had before, so one that arrives twice is not carried out twice (MAR-110).

The model library takes a message id it knows for "answer this one again": it runs the turn again and
drops everything said after that message. A network that repeats a request would do that to a member.

A message that was answered is in the conversation, under the id the client gave it. A turn that failed,
or that a restart cut off, left nothing there, but may have done something outside. So before a turn
begins, a fingerprint of its ids is kept in the member's folder. It holds nothing a member said.
"""

import hashlib
from collections.abc import Set as AbstractSet

from pydantic_ai.ui._utils import get_ui_message_id

from marcel_agent.conversations import MemberConversations
from marcel_agent.files import folder_of, write_whole

FINGERPRINTS = '.turns-begun'
"""The file in the member's folder. Its dot keeps it out of what a member takes along (DATA-4)."""

KEPT = 1000
"""How many fingerprints a member's file holds, the newest: about 65 kB. An older message that was answered
is still known by the conversation itself."""


class SentBefore:
    """What each member's conversations have had before. `ids`: the ids a client gave a turn and its messages."""

    def __init__(self, conversations: MemberConversations) -> None:
        self._conversations = conversations

    async def answered(self, member_id: str, conversation_id: str, ids: AbstractSet[str]) -> bool:
        """Whether the conversation holds a message by one of these ids. Not asked of the model's copy: a summary
        may have taken the place of the message there."""
        store = self._conversations.of(member_id)
        # The caller found this conversation to be the member's, so the scope here cannot change what is
        # read. Kept as a second lock. MAR-110.
        kept = await store.load(conversation_id, scope=member_id)  # pragma: no mutate
        return kept is not None and any(get_ui_message_id(message) in ids for message in kept.messages)

    def begun(self, member_id: str, conversation_id: str, ids: AbstractSet[str]) -> bool:
        """Whether a turn by one of these ids ever began, however it ended."""
        return not _fingerprints(conversation_id, ids).isdisjoint(self._kept(member_id))

    def begin(self, member_id: str, conversation_id: str, ids: AbstractSet[str]) -> None:
        """Keep that a turn by these ids begins. Called before it does: it may do something and then be cut off."""
        kept = [*self._kept(member_id), *_fingerprints(conversation_id, ids)]
        folder = folder_of(self._conversations.members_dir, member_id)
        write_whole(folder / FINGERPRINTS, b'\n'.join(kept[-KEPT:]))

    def _kept(self, member_id: str) -> list[bytes]:
        path = folder_of(self._conversations.members_dir, member_id) / FINGERPRINTS
        return path.read_bytes().split() if path.exists() else []


def _fingerprints(conversation_id: str, ids: AbstractSet[str]) -> set[bytes]:
    """With the conversation's id in it: the same id in a side chat is another message."""
    return {hashlib.sha256(f'{conversation_id}\n{one}'.encode()).hexdigest().encode() for one in ids}
