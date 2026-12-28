"""Side chats (ADR-017): a member's short conversations on the side, kept until they delete them.

Each side chat is stored like the main conversation, in the same store and under the member's own
scope, with a random id and a mark in its record saying it is a side chat. The main conversation's
id is the member's id; it carries no such mark, so it is never taken for a side chat.

A side chat is told where the main conversation stood once, when it starts: the latest summary and
the last two messages, as a part of its own at the start of its history. What it was sent never
changes after that, so its prompt cache holds whatever happens in the main conversation.

"Send this to the conversation" adds a note to the end of the main conversation, as a part of its
own kind. Nothing already there is changed, so the main conversation's prompt cache holds too.
"""

import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationEntry, ConversationRecord
from pydantic_ai.messages import (
    CompactionPart,
    DataCapabilityPart,
    ModelMessage,
    ModelRequest,
    OperatorSource,
    TextPart,
    UserPromptPart,
    UserSource,
)

from marcel_agent.conversations import MemberConversations

# What marks a stored conversation as a side chat, in its record's metadata.
_MARK = {'kind': 'side_chat'}

_TITLE_WORDS = 5
_TITLE_LENGTH = 40

LONGEST_NOTE = 4000
"""Characters a note sent to the conversation may have."""


@dataclass(kw_only=True)
class MainConversationPart(
    DataCapabilityPart[str],
    namespace='marcel',
    name='main_conversation',
    tag='main_conversation',
    note=(
        'This is a side chat, apart from your one continuous conversation with this person. The accompanying '
        '{frame} shows where that conversation stood when this side chat began. Nothing said here reaches it '
        'unless the person sends it there.'
    ),
):
    """Where the main conversation stood when a side chat began. Given once, at its start."""


@dataclass(kw_only=True)
class SideChatNotePart(
    DataCapabilityPart[str],
    namespace='marcel',
    name='side_chat_note',
    tag='side_chat_note',
    attributes=('title',),
    note='The person sent the accompanying {frame} into this conversation from one of their side chats with you.',
):
    """A note a member sent from a side chat into their main conversation."""

    # Which side chat, so the app can open it. Never sent to the model.
    side_chat_id: str
    # The side chat's title when the note was sent; the model sees it on the frame.
    title: str | None = None


def title_from(text: str) -> str | None:
    """The first words of a message, plain: at most five words and forty characters, with … when cut."""
    words = text.split()
    if not words:
        return None
    taken: list[str] = []
    for word in words[:_TITLE_WORDS]:
        if len(' '.join([*taken, word])) > _TITLE_LENGTH:
            break
        taken.append(word)
    title = ' '.join(taken) or words[0][:_TITLE_LENGTH]
    return title if len(taken) == len(words) else f'{title}…'


def _said(messages: Sequence[ModelMessage]) -> Iterator[str]:
    """What the member typed and what their assistant answered, in order, one line each."""
    for message in messages:
        if isinstance(message, ModelRequest):
            for part in message.parts:
                # Exactly what the member typed: the library's own parts in user voice are other types.
                if type(part) is UserPromptPart and isinstance(part.content, str):
                    yield f'The person: {part.content}'
        else:
            answer = ''.join(part.content for part in message.parts if isinstance(part, TextPart))
            if answer:
                yield f'You: {answer}'


def _latest_summary(messages: Sequence[ModelMessage]) -> str | None:
    summaries = [
        _own_text(part.content, part.metadata)
        for message in messages
        for part in message.parts
        if isinstance(part, CompactionPart) and part.kind == 'summary' and part.content
    ]
    return summaries[-1] if summaries else None


# Where the model library notes, in a summary's own data, that old tool results were left out after it (MODEL-1f).
_CLEARED_NOTE = 'pydantic-ai-harness.compaction.cleared-results.v1'


def _own_text(summary: str, metadata: dict[str, Any] | None) -> str:
    """The summary's own text. A note that old tool results were left out, which the library adds as the last
    paragraph, tells the main conversation's model to call a tool again: not something for a side chat."""
    if _CLEARED_NOTE in (metadata or {}):
        return summary.rpartition('\n\n')[0]
    return summary


def where_it_stood(messages: Sequence[ModelMessage]) -> MainConversationPart | None:
    """What a side chat is told about the main conversation: its latest summary and its last two messages."""
    sections: list[str] = []
    if (summary := _latest_summary(messages)) is not None:
        sections.append(f'The latest summary of the main conversation:\n{summary}')
    if last := list(_said(messages))[-2:]:
        sections.append('The last two messages of the main conversation:\n' + '\n'.join(last))
    if not sections:
        return None
    return MainConversationPart(content='\n\n'.join(sections), source=OperatorSource())


def note_in(message: ModelMessage) -> SideChatNotePart | None:
    """The note a stored message carries, if it is one."""
    return next((part for part in message.parts if isinstance(part, SideChatNotePart)), None)


def is_side_chat(record: ConversationRecord) -> bool:
    """Whether a kept conversation is one of the member's side chats, as the app lists them."""
    return record.metadata == _MARK


class WaitingForAnAnswerError(Exception):
    """The main conversation is waiting for the member's answer to a question."""


class SideChats:
    """A member's side chats, in the member's own store, beside their conversation (DATA-2). Every call
    names the member, and a side chat of anyone else is treated as one that does not exist."""

    def __init__(self, conversations: MemberConversations) -> None:
        self._conversations = conversations

    async def of(self, member_id: str) -> list[ConversationRecord]:
        """The member's side chats, the one changed last first."""
        # The member's own database holds no one else's side chats, so the scope here cannot change
        # what is listed. Kept as a second lock. DATA-2.
        records = await self._conversations.of(member_id).list_conversations(scope=member_id)  # pragma: no mutate
        return [record for record in records if is_side_chat(record)]

    async def find(self, member_id: str, side_chat_id: str) -> ConversationRecord | None:
        record = await self._conversations.of(member_id).read_record(side_chat_id)
        if record is None or record.scope != member_id or not is_side_chat(record):
            return None
        return record

    async def start(self, member_id: str) -> ConversationRecord:
        """A new side chat, told where the member's main conversation stands now."""
        side_chat_id = str(uuid.uuid4())
        # The member's main conversation is stored under their id and their scope only, so the
        # scope here cannot change what is read. Kept as a second lock. SIDE-1.
        main = await self._conversations.of(member_id).load(member_id, scope=member_id)  # pragma: no mutate
        start = where_it_stood(main.messages if main else [])
        messages: list[ModelMessage] = [] if start is None else [ModelRequest(parts=[start])]
        await self._conversations.of(member_id).save(
            Conversation(conversation_id=side_chat_id, messages=messages), scope=member_id
        )
        return await self._conversations.of(member_id).update(
            side_chat_id,
            metadata=dict(_MARK),
            scope=member_id,
            # Saved under this member's scope just before, so the scope here cannot change what
            # is written. Kept as a second lock. SIDE-1.
        )  # pragma: no mutate

    async def name_after(self, member_id: str, record: ConversationRecord, first_message: str) -> None:
        """Title a side chat after the first message sent in it. The caller checks it has no title yet."""
        if (title := title_from(first_message)) is not None:
            await self._conversations.of(member_id).update(
                record.conversation_id,
                title=title,
                scope=member_id,
                # Only ever called for a side chat just found under this member's scope, so the scope here
                # cannot change what is written. Kept as a second lock. SIDE-1.
            )  # pragma: no mutate

    async def delete(self, member_id: str, side_chat_id: str) -> None:
        # Only ever called for a side chat just found under this member's scope, so the scope here
        # cannot change what is written. Kept as a second lock. SIDE-1.
        await self._conversations.for_the_model(member_id).delete(side_chat_id, scope=member_id)  # pragma: no mutate

    async def send_to_the_conversation(
        self, member_id: str, record: ConversationRecord, text: str
    ) -> ConversationEntry:
        """Add a note from this side chat to the end of the member's main conversation.

        A new message after everything already there: nothing already stored, or already sent to the
        model, is changed. Refused while the conversation waits for an answer to a question: the
        answer has to come right after the question.
        """
        store = self._conversations.for_the_model(member_id)
        # The member's main conversation is stored under their id and their scope only, so the
        # scope here cannot change what is read. Kept as a second lock. SIDE-1.
        main = await store.load(member_id, scope=member_id)  # pragma: no mutate
        main = main or Conversation(conversation_id=member_id)
        if main.deferred_tool_requests is not None:
            raise WaitingForAnAnswerError
        note = SideChatNotePart(
            content=text, source=UserSource(), side_chat_id=record.conversation_id, title=record.title
        )
        main.messages.append(ModelRequest(parts=[note], timestamp=datetime.now(UTC)))
        [entry] = await store.save(main, scope=member_id)
        return entry
