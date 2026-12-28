"""Which requests Marcel has had before, so one that arrives twice is not carried out twice (MAR-110).

The model library takes a message id it knows for "answer this one again": it runs the turn again and
drops everything said after that message. A network that repeats a request would do that to a member.

A message that was answered is in the conversation, under the id the client gave it. A turn that failed,
or that a restart cut off, left nothing there, but may have done something outside. So before a turn
begins, a fingerprint of its ids is kept in the member's folder. It holds nothing a member said.
"""

import hashlib
import logging
import re
from collections.abc import Generator
from collections.abc import Set as AbstractSet
from contextlib import contextmanager
from pathlib import Path

from pydantic_ai.ui._utils import get_ui_message_id

from marcel_agent.conversations import MemberConversations
from marcel_agent.files import folder_of, write_whole

_log = logging.getLogger(__name__)

FINGERPRINTS = '.turns-begun'
"""The file in the member's folder. Its dot keeps it out of what a member takes along (DATA-4)."""

KEPT = 1000
"""How many fingerprints a member's file holds, the newest: about 65 kB. An older message that was answered
is still known by the conversation itself."""


_ONE = re.compile(rb'[0-9a-f]{64}')


class CannotKeepError(Exception):
    """A member's fingerprints cannot be read or written. The cause is in the log."""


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

    async def waiting_for(self, member_id: str, conversation_id: str) -> set[str]:
        """The calls the conversation waits for the phone to answer. Not those that wait for a yes or no."""
        record = await self._conversations.of(member_id).read_record(conversation_id)
        if record is None or record.deferred_tool_requests is None:
            return set()
        return {call.tool_call_id for call in record.deferred_tool_requests.calls}

    def begun(self, member_id: str, conversation_id: str, ids: AbstractSet[str]) -> bool:
        """Whether a turn by one of these ids ever began, however it ended. Raises CannotKeepError."""
        with _in_the_log(self._file(member_id)) as file:
            return not _fingerprints(conversation_id, ids).isdisjoint(_kept(file))

    def begin(self, member_id: str, conversation_id: str, ids: AbstractSet[str]) -> None:
        """Keep that a turn by these ids begins. Called before it does: it may do something and then be cut off.
        Raises CannotKeepError: the turn may not begin then."""
        with _in_the_log(self._file(member_id)) as file:
            kept = [*_kept(file), *_fingerprints(conversation_id, ids)]
            write_whole(file, b'\n'.join(kept[-KEPT:]))

    def _file(self, member_id: str) -> Path:
        return folder_of(self._conversations.members_dir, member_id) / FINGERPRINTS


@contextmanager
def _in_the_log(file: Path) -> Generator[Path]:
    """Tells the owner which file is in the way. The file holds no words of a member, nor does the error."""
    try:
        yield file
    except OSError as error:
        _log.error('%s cannot be used, so no message of this member is answered', file, exc_info=error)
        raise CannotKeepError from error


def _kept(file: Path) -> list[bytes]:
    """The whole fingerprints in the file. Anything else in it is passed over, and gone at the next write: it
    may not hold a member up, nor take the place of a real one."""
    try:
        return [line for line in file.read_bytes().split() if _ONE.fullmatch(line)]
    except FileNotFoundError:
        return []


def _fingerprints(conversation_id: str, ids: AbstractSet[str]) -> set[bytes]:
    """With the conversation's id in it: the same id in a side chat is another message."""
    return {hashlib.sha256(f'{conversation_id}\n{one}'.encode()).hexdigest().encode() for one in ids}
