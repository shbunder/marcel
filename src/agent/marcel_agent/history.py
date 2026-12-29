"""The conversation so far, in the form the app is handed it."""

from collections.abc import Sequence
from typing import TypedDict

from ag_ui.core import ActivityMessage, AssistantMessage, Message, UserMessage
from pydantic_ai.conversation_store import ConversationEntry
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolReturnPart
from pydantic_ai.ui.ag_ui import AGUIAdapter

from marcel_agent.attachments import shown_by_address
from marcel_agent.cards import CARD
from marcel_agent.connections import CONNECTION_OFFER
from marcel_agent.cut_off import Begun, cut_off_in
from marcel_agent.introduction import introduction_in
from marcel_agent.job_runs import JobNotePart, job_note_in
from marcel_agent.jobs import JOB_LINE, Outcome
from marcel_agent.side_chats import SideChatNotePart, note_in
from marcel_agent.task_watch import TaskNotePart, task_note_in
from marcel_agent.words import DUTCH, ENGLISH, Language


class SoFar(TypedDict):
    # AG-UI messages, oldest first.
    messages: list[dict[str, object]]
    # When each message was said, by message id.
    times: dict[str, str]
    # Whether Marcel is still answering. The app then follows the reply with GET /agent.
    running: bool


def for_the_app(entries: Sequence[ConversationEntry], *, running: bool = False, language: Language = ENGLISH) -> SoFar:
    """Stored messages as AG-UI messages, plus the time each was said, by message id.

    The model library decides what a client may see: what the member typed, Marcel's replies
    and its tool steps. Marcel's instructions, the notes it keeps and its summaries are left out. A note sent from
    a side chat is shown as its own kind of entry: an AG-UI activity of type `side_chat_note`. The assistant's
    introduction (MAR-6) is shown as its message. Marcel's words in a reply the member stopped say `stopped`
    (MAR-259). A photo or file the member sent is shown by its address in their inbox, not by its bytes (MAR-242).
    A job's note in Marcel's own words is shown in `language`, the one the app asked for (MAR-355).
    """
    messages: list[dict[str, object]] = []
    times: dict[str, str] = {}
    for entry in entries:
        said_at = entry.message.timestamp
        if (note := note_in(entry.message)) is not None:
            shown = [_the_note(f'{entry.id}.0', note)]
        elif (introduction := introduction_in(entry.message)) is not None:
            shown = [AssistantMessage(id=f'{entry.id}.0', content=introduction.content)]
        elif (job := job_note_in(entry.message)) is not None:
            shown = [_the_job(f'{entry.id}.0', job, language)]
        elif (task := task_note_in(entry.message)) is not None:
            shown = [_the_task(f'{entry.id}.0', task)]
        elif (cut_off := cut_off_in(entry.message)) is not None:
            shown = [_the_cut_off(f'{entry.id}.0', cut_off.content)]
        else:
            shown = [*_without_summaries(AGUIAdapter.dump_messages([entry.message])), *_job_lines(entry.message)]
        for position, message in enumerate(shown):
            # What the member typed keeps the id their app gave it. For everything else the
            # library makes up a new id on every load, so it gets one from where it is stored.
            if message.role != 'user':
                message = message.model_copy(update={'id': f'{entry.id}.{position}'})
            messages.append(_as_shown(message, entry.message))
            # A message itself carries no time, and the app draws day separators. The library
            # allows a stored message without one; such a message is given without a time.
            if said_at is not None:
                times[message.id] = said_at.isoformat()
    return {'messages': messages, 'times': times, 'running': running}


def _as_shown(message: Message, stored: ModelMessage) -> dict[str, object]:
    """The message as the app is given it. Marcel's words in a reply the member stopped say so: the model library marks
    that reply as `interrupted` (MAR-259). A photo or file the member sent comes by its address (MAR-242)."""
    shown = message.model_dump(by_alias=True)
    if message.role == 'user' and isinstance(shown['content'], list):
        shown['content'] = shown_by_address(shown['content'])
    if message.role == 'assistant' and isinstance(stored, ModelResponse) and stored.state == 'interrupted':
        shown['stopped'] = True
    return shown


def with_waiting_jobs(
    so_far: SoFar,
    waiting: Sequence[Outcome],
    entries: Sequence[ConversationEntry],
    language: Language = ENGLISH,
) -> SoFar:
    """What jobs did that is not in the conversation yet, because a turn ran or a question is open (JOB-2),
    shown at its end so the member sees it at once. The app is shown it; the model is not sent it until it
    is in the conversation. One that `entries`, the stored messages, already hold is left out: it is stored
    just before it is taken off the job list (JOB-2b)."""
    stored = {note.run for entry in entries if (note := job_note_in(entry.message)) is not None}
    shown = [
        ActivityMessage(
            id=told.id,
            activity_type='job_note',
            content={'instruction': told.instruction, 'text': _in(language, told.text, told.dutch)},
        ).model_dump(by_alias=True)
        for told in waiting
        if told.text is not None and told.id not in stored
    ]
    return {**so_far, 'messages': [*so_far['messages'], *shown]}


def with_waiting_cut_offs(so_far: SoFar, waiting: Sequence[tuple[Begun, str]]) -> SoFar:
    """The lines about turns that were cut off that cannot be in the conversation yet, because a question is open
    (BE-7), shown at its end, as `with_waiting_jobs` does, each after what the member typed when that was kept
    (MAR-313). One that was added meanwhile is left out."""
    there = [message.get('content') for message in so_far['messages']]
    shown: list[Message] = []
    times = dict(so_far['times'])
    for turn, line in waiting:
        if {'text': line} in there:
            continue
        shown += [UserMessage(id=said.id, content=said.text) for said in turn.said]
        times |= {said.id: turn.at.isoformat() for said in turn.said}
        shown.append(_the_cut_off(turn.run, line))
    messages = [*so_far['messages'], *(message.model_dump(by_alias=True) for message in shown)]
    return {**so_far, 'messages': messages, 'times': times}


def _without_summaries(messages: Sequence[Message]) -> list[Message]:
    """A summary of older messages is Marcel's own notes for the model (MODEL-1b), not something said."""
    return [
        message
        for message in messages
        if not (isinstance(message, ActivityMessage) and message.activity_type == _SUMMARY_ACTIVITY)
    ]


# How the model library hands a client a summary of older messages, Anthropic's or Marcel's own.
_SUMMARY_ACTIVITY = 'pydantic_ai_compaction'


_KEPT_WITH_RESULTS = (JOB_LINE, CONNECTION_OFFER, CARD)
"""What a tool of the server's keeps with its result for the app: a job's line (JOB-3), the card of a connection
offered (MAR-8), a card Marcel showed (MAR-227)."""


def _job_lines(message: ModelMessage) -> list[ActivityMessage]:
    """The lines a job tool kept with its result (JOB-3), the cards of connections offered (MAR-8) and the cards
    Marcel showed (MAR-227), for the app."""
    return [
        # The id is a stand-in: for_the_app gives every message its id from where it is stored (JOB-3).
        ActivityMessage(
            id='',  # pragma: no mutate
            activity_type=part.metadata['activityType'],
            content=part.metadata['content'],
        )
        for part in message.parts
        if isinstance(part, ToolReturnPart)
        and isinstance(part.metadata, dict)
        and part.metadata.get('activityType') in _KEPT_WITH_RESULTS
    ]


def _in(language: Language, english: str, dutch: str | None) -> str:
    """A job's note in the member's language: in English when it has no Dutch, as one kept before MAR-355."""
    return dutch if language == DUTCH and dutch is not None else english


def _the_job(message_id: str, note: JobNotePart, language: Language) -> ActivityMessage:
    content = {'instruction': note.instruction, 'text': _in(language, note.content, note.dutch)}
    return ActivityMessage(id=message_id, activity_type='job_note', content=content)


def _the_cut_off(message_id: str, line: str) -> ActivityMessage:
    # The kind the app draws as a line of Marcel's own, from its text alone; it leaves out kinds it does not know,
    # so a new one would not be shown before every phone has a new app. No `instruction`: it is of no job (BE-7).
    return ActivityMessage(id=message_id, activity_type='job_note', content={'text': line})


def _the_note(message_id: str, note: SideChatNotePart) -> ActivityMessage:
    content = {'side_chat_id': note.side_chat_id, 'title': note.title, 'text': note.content}
    return ActivityMessage(id=message_id, activity_type='side_chat_note', content=content)


def _the_task(message_id: str, note: TaskNotePart) -> ActivityMessage:
    content = {
        'service': note.service,
        'task': note.task,
        'member': note.member,
        'working': note.working,
        'text': note.content,
    }
    return ActivityMessage(id=message_id, activity_type='task_note', content=content)
