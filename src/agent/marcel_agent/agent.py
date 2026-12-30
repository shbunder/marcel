"""The one agent.

It knows nothing about any specific connection: everything outside arrives as tools handed in.
"""

import logging
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

from pydantic_ai import Agent, AgentRunResult, DeferredToolRequests, RunContext, ToolReturn
from pydantic_ai.capabilities import AbstractCapability, ModelFallback, WrapRunHandler, WrapToolExecuteHandler
from pydantic_ai.exceptions import (
    CallDeferred,
    ContentFilterError,
    ModelAPIError,
    ModelAuthenticationError,
    ModelEmptyResponseError,
    ModelNotFoundError,
    ModelQuotaExceededError,
    ModelRequestRejectedError,
    OutputTokenLimitExceeded,
    RunCancelled,
    ToolFailedError,
    ToolRetryError,
)
from pydantic_ai.messages import (
    INTERRUPTED_TOOL_RETURN_CONTENT,
    SYNTHESIZED_TOOL_RETURN_METADATA_KEY,
    CapabilityInstructionSource,
    CompactionPart,
    InstructionBaselinePart,
    InstructionDigest,
    InstructionId,
    InstructionPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models import ModelRequestContext, parse_model_id
from pydantic_ai.models.anthropic import AnthropicCompaction
from pydantic_ai.providers import Provider, infer_provider_class
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, ExternalToolset, FunctionToolset
from pydantic_ai.ui.ag_ui._interrupt import INTERRUPT_ID_PREFIX
from pydantic_ai_harness.announce_current_time import AnnounceCurrentTime
from pydantic_ai_harness.conversation_search import ConversationSearch
from pydantic_ai_harness.memory import Memory, MemoryStore
from pydantic_ai_harness.spend_limits import (
    BatchSpendStore,
    Budget,
    InMemorySpendStore,
    SpendLimitExceeded,
    SpendLimits,
)
from pydantic_ai_harness.step_persistence import RunRecord
from pydantic_ai_harness.tool_output_limits import GREP_TOOL_NAME, READ_TOOL_NAME, ToolOutputLimits

from marcel_agent.at_the_limit import GO_ON, GO_ON_WITH_TASK, StopAtTheLimit, WorkClock
from marcel_agent.cards import SHOW, ShowCards
from marcel_agent.config import Settings
from marcel_agent.conversations import MemberConversations
from marcel_agent.family import Assistant, Member, Role, Tone
from marcel_agent.files import MEMBERS, MemberFiles, MemberLongResults
from marcel_agent.jobs import FAMILY, JobRefusedError, Jobs, job_line
from marcel_agent.outside import OUTSIDE_CONTENT, read_outside_this_turn
from marcel_agent.replaced_notes import ShowWhatWasTakenOut
from marcel_agent.summaries import own_summaries, window_of, writes_its_own
from marcel_agent.web import WEB_TOOLS, UseTheWeb
from marcel_agent.words import ENGLISH, Language

# Keep this text fixed. When it must change, a stored conversation keeps the text it began with
# (INSTRUCTIONS_BEFORE, AUDIT-5). It is sent on every turn; changing it per member or per day would
# throw away the prompt cache and can make Claude reject the stored conversation. What is the
# member's own, their assistant's name and tone and their own name, is sent after it in a block of its own.
INSTRUCTIONS = """\
You are a personal assistant for one member of a family. Your name and your tone are given below.
You have one continuous conversation with this person. Earlier parts may be summarised.
Use your memory tools to keep what matters about them, and check memory before asking again.
Each memory note is about one subject and starts with a one-line description of it. \
MEMORY.md is a short index of the notes.
Write each fact with its date. Add its source when the source is not the person: a mail, a web page.
You reach the outside world only through the tools you are given.
When you need a tool you do not have, search for it, or load the group of the family service that has it.
If a tool says a connection is missing or signed out, tell the person and send them to \
Connections in the app. You cannot connect it yourself.
Say plainly what you did, what you could not do, and what you need from them.
"""

# The fixed text until AUDIT-5, word for word. A conversation that began with it is still sent it, so its start
# stays as it was (KeepTheStartItHad). It can go once every kept conversation was summarised after that change.
INSTRUCTIONS_BEFORE = """\
You are a personal assistant for one member of a family. Your name and your tone are given below.
You have one continuous conversation with this person. Earlier parts may be summarised.
Use your memory tools to keep what matters about them, and check memory before asking again.
You reach the outside world only through the tools you are given.
When you need a tool you do not have, search for it, or load the group of the family service that has it.
If a tool says a connection is missing or signed out, tell the person and offer to connect it.
Say plainly what you did, what you could not do, and what you need from them.
"""

REPLACES_THE_FIRST = 'These instructions replace the ones this conversation began with:'


@dataclass(frozen=True)
class MemberDeps:
    """What a single turn knows about the member it runs for."""

    member_id: str
    role: Role
    daily_budget_usd: Decimal | None
    assistant: Assistant
    # What the family calls them. Empty: the model is not told a name.
    name: str = ''
    # A job running on its own (JOB-1), with nobody watching: some tools are then hidden.
    unattended: bool = False
    # The language the member's phone asked for (MAR-250): the lines the server writes for them are in it.
    language: Language = ENGLISH
    # Whether a yes to the question about this tool call ever began, however its turn ended (MAR-200). None: no yes
    # can be given here, as in a job.
    yes_began: Callable[[str], bool] | None = None
    # Whether Marcel may search the web and read pages for this member (WEB-1).
    web: bool = True
    # How long this turn or job has worked, for its time limit.
    clock: WorkClock = field(default_factory=WorkClock, compare=False)

    @classmethod
    def of(cls, member: Member, *, unattended: bool = False, language: Language = ENGLISH) -> 'MemberDeps':
        return cls(
            member_id=member.id,
            role=member.role,
            daily_budget_usd=member.daily_budget_usd,
            assistant=member.assistant,
            name=member.name,
            unattended=unattended,
            language=language,
            web=member.web,
        )

    def block(self) -> str:
        """What is this member's own in the instructions: the same on every turn, until one of the names changes."""
        return '\n'.join(filter(None, (assistant_block(self.assistant), member_block(self.name))))


_TONES: dict[Tone, str] = {
    'plain': 'clear and to the point, friendly without fuss.',
    'warm': 'kind and encouraging, with a little extra warmth.',
    'playful': 'light and cheerful, with a touch of humour where it fits.',
}


def assistant_block(assistant: Assistant) -> str:
    """What the member's own assistant is told about itself, after the fixed text."""
    return f'Your name is {assistant.name}. Your tone is {assistant.tone}: {_TONES[assistant.tone]}'


_LONGEST_NAME_TOLD = 40
# The marks names are written with: a straight and a curly apostrophe, a hyphen and a full stop.
_MARKS_IN_NAMES = "'\u2019-."
# Unicode counts these two as letters, but they look like a closing quote.
_LETTERS_LIKE_A_QUOTE = {0x02BA: ' ', 0x02EE: ' '}


def member_block(name: str) -> str:
    """Who the model talks with (MAR-88). Empty when the name holds no letter or digit.

    The family file takes any name, so it is made safe here, where it enters the instructions, and no
    member is locked out over it. Only letters, digits, spaces and the marks names are written with stay,
    on one line, cut off at 40 characters, between quotes it cannot hold itself: it reads as a name.
    """
    plain = ''.join(
        character
        if unicodedata.category(character).startswith(('L', 'M', 'N')) or character in _MARKS_IN_NAMES
        else ' '
        for character in name.translate(_LETTERS_LIKE_A_QUOTE)
    )
    told = ' '.join(plain.split())[:_LONGEST_NAME_TOLD].rstrip()
    if not any(character.isalnum() for character in told):
        return ''
    return f'The family member you work for, and who speaks with you here, is called "{told}".'


@dataclass(kw_only=True)
class AnnounceAssistant(AbstractCapability[MemberDeps]):
    """Tells the model the name and tone the member gave their assistant, and the member's own name, in a
    block of its own.

    The block is the same bytes for that member on every turn, so their prompt cache holds. When
    one of them changes, such as the assistant's name, the model library adds the new block to the conversation as
    a line instead of changing what was already sent, the way the hour is announced.
    """

    # Keys the block in the stored conversation. Changing it would announce every name again.
    id: str | None = 'assistant'

    def get_instructions(self) -> Callable[[RunContext[MemberDeps]], InstructionPart]:
        return _announce_the_assistant


def _announce_the_assistant(ctx: RunContext[MemberDeps]) -> InstructionPart:
    return InstructionPart(ctx.deps.block(), on_change='append')


MAY_HAVE_BEEN_DONE = (
    'The tool call was interrupted before its result was known, so what it did may have been done. '
    'Do not run it again unless the member asks.'
)
"""What the model is told of a tool call that was said yes to and then cut off: the library's own words only say it
was interrupted, which invites sending the action again (MAR-200)."""

NOT_DONE = 'The member did not say yes to this tool call, so it was not done.'
"""What the model is told of a tool call that waited for an answer and got none: the member wrote something else."""


class SaysWhenAnActionMayBeDone(AbstractCapability[MemberDeps]):
    """A tool call that waited for the member's answer and has no result is closed by the model library only after
    the hooks run, with a placeholder that says only that it was interrupted, which invites sending the action again.
    Said yes to, what it did is not known, so the model is sent a closing return that says it may have been done.
    Never said yes to, it was not done, and the closing return says so. A turn that fails keeps nothing, so a call
    that ran without a question is never open here. Changes what the model is sent for this request only; the stored
    conversation is not touched."""

    async def before_model_request(
        self, ctx: RunContext[MemberDeps], request_context: ModelRequestContext
    ) -> ModelRequestContext:
        request_context.messages = _said_may_have_been_done(request_context.messages, partial(_told, ctx.deps))
        return request_context


def _closed_as_interrupted(part: object) -> bool:
    return (
        isinstance(part, ToolReturnPart)
        and bool(part.metadata and part.metadata.get(SYNTHESIZED_TOOL_RETURN_METADATA_KEY))
        and part.content == INTERRUPTED_TOOL_RETURN_CONTENT
    )


def _told(deps: MemberDeps, tool_call_id: str) -> str:
    """What the model is told of an open call: whether a yes to it began. The question's id is the call's, prefixed."""
    yes_began = deps.yes_began is not None and deps.yes_began(f'{INTERRUPT_ID_PREFIX}{tool_call_id}')
    return MAY_HAVE_BEEN_DONE if yes_began else NOT_DONE


def _said_may_have_been_done(messages: list[ModelMessage], told: Callable[[str], str]) -> list[ModelMessage]:
    """Every call a response made and no request answered, once the next request follows it, is closed with a
    return that says what became of it. The last response is left alone: its calls may still be answered."""
    answered = {
        part.tool_call_id
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }
    sent: list[ModelMessage] = []
    # Only ever asked whether it is a response, so a planted empty text is the same as None (MAR-323).
    previous: ModelMessage | None = None  # pragma: no mutate
    for message in messages:
        if isinstance(message, ModelRequest):
            message = _request_told(message, previous, answered, told)
        sent.append(message)
        previous = message
    return sent


def _request_told(
    request: ModelRequest, previous: ModelMessage | None, answered: set[str], told: Callable[[str], str]
) -> ModelRequest:
    """The request with its cut-off returns reworded, and closing returns first for the calls of the response before."""
    parts = [
        _reworded(part, told) if isinstance(part, ToolReturnPart) and _closed_as_interrupted(part) else part
        for part in request.parts
    ]
    if isinstance(previous, ModelResponse):
        closing = [
            _closing_return(call, previous, told(call.tool_call_id))
            for call in previous.tool_calls
            if call.tool_call_id not in answered
        ]
        parts = [*closing, *parts]
    # Only a request that changes is built again: building one runs its checks once more.
    return request if parts == request.parts else replace(request, parts=parts)


def _closing_return(call: ToolCallPart, response: ModelResponse, content: str) -> ToolReturnPart:
    return ToolReturnPart(
        tool_name=call.tool_name,
        content=content,
        tool_call_id=call.tool_call_id,
        tool_kind=call.tool_kind,
        metadata={SYNTHESIZED_TOOL_RETURN_METADATA_KEY: True},
        timestamp=response.timestamp,
        outcome='interrupted',
    )


def _reworded(part: ToolReturnPart, told: Callable[[str], str]) -> ToolReturnPart:
    return replace(part, content=told(part.tool_call_id))


# Fixed text too, for the same reasons as INSTRUCTIONS. It stands in a block of its own because a conversation
# stored before it existed then gets it as an added line, instead of with a changed start (INTEL-1).
NEWER_WORD = """\
Things change, and a source can go on giving an old answer.
Before you act on what one source says, or pass it on, check whether another source you can reach has newer word \
on it, even when the first one looks complete.
If sources differ, find out which is newer, use that one, and tell the person you work for, \
in your answer to them, what changed."""


@dataclass(kw_only=True)
class LookForNewerWord(AbstractCapability[MemberDeps]):
    """Tells the model to check for a newer answer before it acts on what one source says."""

    # Keys the block in the stored conversation. Changing it would announce the text again.
    id: str | None = 'newer_word'

    def get_instructions(self) -> Callable[[RunContext[MemberDeps]], InstructionPart]:
        return _look_for_newer_word


def _look_for_newer_word(ctx: RunContext[MemberDeps]) -> InstructionPart:
    return InstructionPart(NEWER_WORD, on_change='append')


@dataclass(kw_only=True)
class KeepTheStartItHad(AbstractCapability[MemberDeps]):
    """A conversation that began with the fixed text of before AUDIT-5 goes on with that text at its start, and is
    told today's once, as a line after what was said. With a changed start the whole conversation would be read
    again at full price, and the member's name would move into it. After a summary the start is new anyway: then
    it is today's text, and nothing is added."""

    # Keys the added text in the stored conversation. Changing it would add the text again.
    id: str | None = 'fixed_text'

    async def before_model_request(
        self, ctx: RunContext[MemberDeps], request_context: ModelRequestContext
    ) -> ModelRequestContext:
        parameters = request_context.model_request_parameters
        as_before = [
            replace(part, content=INSTRUCTIONS_BEFORE.strip()) if str(part.id) == 'agent' else part
            for part in parameters.instruction_parts or []
        ]
        if _began_with(request_context.messages, as_before):
            told = InstructionPart(
                f'{REPLACES_THE_FIRST}\n{INSTRUCTIONS.strip()}',
                id=InstructionId(CapabilityInstructionSource('fixed_text')),
                on_change='append',
            )
            request_context.model_request_parameters = replace(parameters, instruction_parts=[*as_before, told])
        return request_context


def _began_with(messages: Sequence[ModelMessage], parts: Sequence[InstructionPart]) -> bool:
    """Whether the messages since the last summary began with these instructions. The model library keeps a checksum
    of each fixed block there; if one of them changed, the start is new whatever is sent."""
    fixed = [block for block in _beginning(messages) if isinstance(block, InstructionDigest)]
    return bool(fixed) and all(any(block.matches(part) for part in parts) for block in fixed)


def _beginning(messages: Sequence[ModelMessage]) -> Sequence[InstructionPart | InstructionDigest]:
    """The instructions the messages since the last summary began with, as the model library keeps them."""
    began: Sequence[InstructionPart | InstructionDigest] = []
    for part in (part for message in messages for part in message.parts):
        if isinstance(part, InstructionBaselinePart):
            began = part.instructions
        elif isinstance(part, CompactionPart):
            began = []
    return began


@dataclass(kw_only=True)
class TellTheTime(AbstractCapability[MemberDeps]):
    """A tool that gives the time to the minute where the family lives.

    The instructions carry only the hour, so that they change once an hour and the prompt cache
    holds. "What time is it?" and "how long until four?" need the minute, so the model asks for it.
    """

    timezone: str
    # A fixed id: the tool is sent with it, and one that changed per turn would break the prompt cache.
    id: str | None = 'time'

    def get_toolset(self) -> FunctionToolset[MemberDeps]:
        zone = ZoneInfo(self.timezone)

        def current_time() -> str:
            """The date and the time to the minute where the family lives."""
            now = datetime.now(zone)
            return f'{now:%A} {now.day} {now:%B %Y, %H:%M} ({self.timezone})'

        return FunctionToolset([current_time])


PHONE_LOCATION = ToolDefinition(
    name='phone_location',
    description=(
        "Where the member's phone is now: its town, its position to about a kilometre, and its time zone. "
        'The phone answers this itself. The first time, it asks the member for permission; it may answer '
        'that it is not allowed, or that it does not know.'
    ),
    parameters_json_schema={'type': 'object', 'properties': {}, 'additionalProperties': False},
)

PHONE_CALENDAR = ToolDefinition(
    name='phone_calendar',
    description=(
        "The member's own calendar and reminders, from every account on their phone. "
        'Gives the events of one or more days, each with its title, start, end, calendar and place, and the '
        'reminders not yet done that are due by the last of those days, or have no date. What the member asked you '
        'to remind them of or to do later is not in it, so each time you look here, call list_jobs as well. The phone '
        'answers this itself. The first time, it asks the member for permission; it may answer that it is not allowed.'
    ),
    parameters_json_schema={
        'type': 'object',
        'properties': {
            'first_day': {
                'type': 'string',
                'format': 'date',
                'description': 'The first day, as 2026-12-15. Today when left out.',
            },
            'days': {
                'type': 'integer',
                'minimum': 1,
                'maximum': 31,
                'description': 'How many days from the first one. 1 when left out.',
            },
            'words': {
                'type': 'string',
                'description': 'Only events and reminders whose title, place or notes contain these words.',
            },
        },
        'additionalProperties': False,
    },
)


PHONE_CONTACTS = ToolDefinition(
    name='phone_contacts',
    description=(
        "People in the member's own contacts, from every account on their phone, found by name. "
        'Gives only the people whose name contains the words asked, each with their phone numbers, mail addresses, '
        'birthday and addresses; never the whole address book. The phone answers this itself. The first time, it asks '
        'the member for permission; it may answer that it is not allowed.'
    ),
    parameters_json_schema={
        'type': 'object',
        'properties': {
            'name': {
                'type': 'string',
                'minLength': 1,
                'description': 'A name or part of one, as Anna or Anna Peeters.',
            },
        },
        'required': ['name'],
        'additionalProperties': False,
    },
)

PHONE_HAND_OFF = ToolDefinition(
    name='phone_hand_off',
    description=(
        "Opens, on the member's phone, a message, a mail or a call filled in by you, or a route in Maps, for the "
        'member to send or start themselves. Nothing is sent and no call is made by you: the member sees it and '
        'decides. The phone answers that it opened it, never whether the member sent it.'
    ),
    parameters_json_schema={
        'type': 'object',
        'properties': {
            'kind': {
                'type': 'string',
                'enum': ['message', 'mail', 'call', 'route'],
                'description': 'A text message, a mail, a phone call, or a route in Maps.',
            },
            'to': {
                'type': 'string',
                'minLength': 1,
                'description': 'The phone number for a message or a call, the mail address for a mail, the place or '
                'address for a route.',
            },
            'text': {'type': 'string', 'description': 'The words of the message or the mail.'},
            'subject': {'type': 'string', 'description': "The mail's subject."},
            'travel': {
                'type': 'string',
                'enum': ['driving', 'walking', 'transit'],
                'description': 'How the route goes. Driving when left out.',
            },
        },
        'required': ['kind', 'to'],
        'additionalProperties': False,
    },
)

PHONE_TOOLS = (PHONE_LOCATION, PHONE_CALENDAR, PHONE_CONTACTS, PHONE_HAND_OFF)
"""Every tool the member's phone answers, in the order they are offered."""


@dataclass(kw_only=True)
class AskThePhone(AbstractCapability[MemberDeps]):
    """Tools the member's phone answers (LOC-1): declared here, so their wording is fixed and the
    prompt cache holds; when the model calls one, the turn ends with the call and the app sends
    the answer as the next turn's message.
    """

    # A fixed id: the tools are sent with it, and one that changed per turn would break the prompt cache.
    id: str | None = 'phone'

    def get_toolset(self) -> ExternalToolset[MemberDeps]:
        return ExternalToolset(list(PHONE_TOOLS))


@dataclass(kw_only=True)
class KeepJobs(AbstractCapability[MemberDeps]):
    """JOB-1: tools to have something done later, on a schedule, and to list and cancel what was asked.

    A turn that fails is not kept, and the member is told so: its job changes are then taken back too, as
    the line the app showed for each goes with the turn (JOB-3). A turn that was cut short, by the member, by its
    time or by a stop of the server, keeps them: it is kept, or said to have perhaps done what it did (MAR-226).

    A job can be the whole family's (JOB-6): only an owner sees, adds or cancels those. The role is the
    server's, never what the model says."""

    jobs: Jobs
    # A fixed id: the tools are sent with it, and one that changed per turn would break the prompt cache.
    id: str | None = 'jobs'
    # How to take back each job change of this turn, in the order they were made.
    _undo: list[Callable[[], object]] = field(default_factory=list, init=False)

    async def for_run(self, ctx: RunContext[MemberDeps]) -> 'KeepJobs':
        """A record of its own for each turn: turns of different members run at once."""
        return replace(self)

    async def wrap_run(self, ctx: RunContext[MemberDeps], *, handler: WrapRunHandler) -> AgentRunResult[object]:
        try:
            return await handler()
        except RunCancelled:
            raise
        except Exception:
            # Not when the turn was cut short, by the member or by its time: it is kept, its job changes too (MAR-226).
            for undo in reversed(self._undo):
                undo()
            raise

    def get_toolset(self) -> FunctionToolset[MemberDeps]:
        jobs, undo = self.jobs, self._undo

        def lists(ctx: RunContext[MemberDeps]) -> list[str]:
            """Whose jobs this member may see and cancel."""
            return [ctx.deps.member_id, FAMILY] if ctx.deps.role == 'owner' else [ctx.deps.member_id]

        def schedule_job(
            ctx: RunContext[MemberDeps],
            instruction: str,
            first_time: str,
            repeat: str = 'once',
            for_the_family: bool = False,
        ) -> str | ToolReturn:
            """Have something done for the person later, on your own: once, or again every day, every week,
            or every weekday (Monday to Friday, not at the weekend).

            At that time you run `instruction` in a short run of your own, apart from this conversation
            and with nobody watching. What you answer then is added to this conversation, and their phone is
            told. For reminders ("remind me every Monday at 8 to put the bins out") and checks later
            ("tomorrow morning, see whether my parcel shipped").

            A job has your other tools, but it cannot read the phone's calendar or the phone's place, change
            your notes about the person, make or cancel jobs, or ask the person anything. Never promise
            those. When what the person asks for would need one of them, still keep the job for the rest, and
            say in your answer what it leaves out.

            Args:
                instruction: What to do then, in full: it must make sense without this conversation.
                first_time: When it runs first, on the clock where the family lives, as 2026-12-21 08:00.
                repeat: once, daily, weekly or weekdays.
                for_the_family: True only when the person asks for a job of the whole family instead of one of
                    their own. Only the family's owner can; the answer still comes to the owner alone.
            """
            if for_the_family and ctx.deps.role != 'owner':
                return "Only the family's owner can add a job for the family."
            try:
                at = datetime.fromisoformat(first_time)
            except ValueError:
                return 'Give the time as 2026-12-21 08:00, where the family lives.'
            try:
                job = jobs.add(ctx.deps.member_id, instruction, at, repeat, family=for_the_family)
            except JobRefusedError as refused:
                return str(refused)
            undo.append(partial(jobs.cancel, FAMILY if for_the_family else ctx.deps.member_id, job.id))
            return ToolReturn(job.promised(), metadata=job_line(f'{job.id}-added', job.added(ctx.deps.language)))

        def list_jobs(ctx: RunContext[MemberDeps]) -> str:
            """The jobs the person has asked you to do later, reminders among them: each one's id, when it runs,
            and what it does. They stand only here, in no calendar and no other list of reminders: whenever you
            look up what the person has planned or has to do, look here as well.
            For the family's owner, the jobs of the whole family too."""
            return '\n'.join(job.listed() for whose in lists(ctx) for job in jobs.of(whose)) or 'There are no jobs.'

        def cancel_job(ctx: RunContext[MemberDeps], job_id: str) -> str | ToolReturn:
            """Cancel a job the person asked for, so it does not run again.

            Args:
                job_id: The job's id, as list_jobs gives it.
            """
            for whose in lists(ctx):
                if (cancelled := jobs.cancel(whose, job_id)) is not None:
                    undo.append(partial(jobs.put_back, whose, cancelled))
                    job = cancelled.job
                    line = job_line(f'{job.id}-cancelled', job.cancelled(ctx.deps.language))
                    return ToolReturn(f'Cancelled {job_id}.', metadata=line)
            return f'There is no job {job_id}.'

        return FunctionToolset([schedule_job, list_jobs, cancel_job])


OFFER_CONNECTION = 'offer_connection'
"""The tool with which Marcel puts a card in the conversation to switch on one of the member's connections (MAR-8).
It comes with the family's connection service (connections.py), not with Marcel itself."""

HIDDEN_WHEN_UNATTENDED = frozenset(
    {'write_memory', 'delete_memory', 'schedule_job', 'cancel_job', GO_ON, SHOW, *(tool.name for tool in PHONE_TOOLS)}
)
"""Tools a job running on its own does not have (JOB-1). Nobody watches it, so it cannot be asked first (SAFE-1):
it keeps no notes, so text it reads cannot plant one; it starts or stops no jobs; it does not ask to go on at its
limit (MAR-226); it cannot wait for the phone, which nobody is holding; and it shows no card, which nobody would see
(MAR-227). Nor is it offered OFFER_CONNECTION
and GO_ON_WITH_TASK, which hide themselves (connections.py, helper_tasks.py)."""


@dataclass(kw_only=True)
class WhenNobodyWatches(AbstractCapability[MemberDeps]):
    """Hides HIDDEN_WHEN_UNATTENDED from a job running on its own. Changes nothing in a member's own turn."""

    async def prepare_tools(self, ctx: RunContext[MemberDeps], tool_defs: list[ToolDefinition]) -> list[ToolDefinition]:
        if not ctx.deps.unattended:
            return tool_defs
        return [tool for tool in tool_defs if tool.name not in HIDDEN_WHEN_UNATTENDED]


PHONE_ASKS_AFTER_OUTSIDE = frozenset(tool.name for tool in PHONE_TOOLS) - {PHONE_HAND_OFF.name}
"""Every tool that reads the phone's data, so one added later too. The hand-off reads none, and the member sends it."""
ASKS_AFTER_OUTSIDE = frozenset({'write_memory', 'delete_memory', 'schedule_job'}) | PHONE_ASKS_AFTER_OUTSIDE
"""Tools that ask the member first once the turn has read outside content, besides the open_world tools (SAFE-1,
MAR-322). A job is an instruction that runs later on its own."""


ASKS_BY_ITSELF = 'marcel/asksByItself'
"""Metadata of a tool that asks the member first at every call, whatever the turn has read, in its own words if it has
them. Set only by what does the asking (connections.py): a tool without it is asked about by AskAfterOutside."""


OWN_SOURCE = 'marcel/readsOwnSource'
"""Metadata of an open_world tool that reads only the member's own source, such as their mail: it is not asked about,
and what it gives is outside content all the same (MAR-322). Set only by connections.py, from what the connection
declares."""


def _is_outside(tool_def: ToolDefinition) -> bool:
    return tool_def.annotations is not None and tool_def.annotations.open_world is True


def _to_be_asked_about(tool_def: ToolDefinition) -> bool:
    """Whether the rule must ask about this tool. Not one that asks by itself: asked about here, it would never get to
    put its own question and button to the member."""
    metadata = tool_def.metadata or {}
    if metadata.get(ASKS_BY_ITSELF) is True or metadata.get(OWN_SOURCE) is True:
        return False
    return _is_outside(tool_def) or tool_def.name in ASKS_AFTER_OUTSIDE


@dataclass(kw_only=True)
class AskAfterOutside(AbstractCapability[MemberDeps]):
    """SAFE-1 and MAR-322: once a turn has read outside content, writing memory, reading the phone's data, a new job
    and any further search or fetch ask the member first, for the rest of that turn. Changes nothing in a turn that
    read no outside content. Text from outside (a mail, a page) can then not make Marcel keep a note, look at the
    phone, leave a job behind, or put private text into a web address without the member seeing it first. Reading
    the member's own sources goes on freely: that sends nothing out."""

    async def after_tool_execute(
        self, ctx: RunContext[MemberDeps], *, call: ToolCallPart, tool_def: ToolDefinition, args: Any, result: Any
    ) -> Any:
        """Marks the result, so the next step knows this turn read outside content. The model gets the same result."""
        if not _is_outside(tool_def):
            return result
        if isinstance(result, ToolReturn):
            return replace(result, metadata={**(result.metadata or {}), OUTSIDE_CONTENT: True})
        return ToolReturn(result, metadata={OUTSIDE_CONTENT: True})

    async def wrap_tool_execute(
        self,
        ctx: RunContext[MemberDeps],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: Any,
        handler: WrapToolExecuteHandler,
    ) -> Any:
        """Marks what the model is told of an outside tool that failed: the error can carry the page's own words."""
        try:
            return await handler(args)
        except ToolFailedError as failed:
            if not _is_outside(tool_def):
                raise
            raise ToolFailedError(replace(failed.tool_failed, metadata={OUTSIDE_CONTENT: True})) from failed
        except ToolRetryError as refused:
            told = refused.tool_retry
            if not _is_outside(tool_def) or not isinstance(told, ToolReturnPart):
                raise
            raise ToolRetryError(replace(told, metadata={OUTSIDE_CONTENT: True})) from refused

    async def before_tool_execute(
        self, ctx: RunContext[MemberDeps], *, call: ToolCallPart, tool_def: ToolDefinition, args: Any
    ) -> Any:
        """A phone tool the member said yes to is answered by the phone, as without the rule: never run here."""
        if tool_def.name in PHONE_ASKS_AFTER_OUTSIDE and ctx.tool_call_approved:
            raise CallDeferred()
        return args

    async def prepare_tools(self, ctx: RunContext[MemberDeps], tool_defs: list[ToolDefinition]) -> list[ToolDefinition]:
        if not read_outside_this_turn(ctx.messages):
            return tool_defs
        return [
            replace(tool_def, kind='unapproved') if _to_be_asked_about(tool_def) else tool_def for tool_def in tool_defs
        ]


_log = logging.getLogger(__name__)


@dataclass(kw_only=True)
class LogUsage(AbstractCapability[MemberDeps]):
    """Logs each model answer's tokens by how they are billed, and why it stopped. Counts only, never
    content: so the turn cap, the cache's life and compaction can be measured on the home server.
    """

    # Whether these answers look something up on the web (WEB-1), apart from the conversation: then the searches
    # are logged too, which cost money of their own.
    web: bool = False
    # The tool whose helper gave these answers (MAR-278), so its tasks are told apart too.
    helper: str = ''

    async def after_model_request(
        self, ctx: RunContext[MemberDeps], *, request_context: ModelRequestContext, response: ModelResponse
    ) -> ModelResponse:
        usage = response.usage
        # So the cost report tells what jobs cost apart (JOB-4).
        run = 'job' if ctx.deps.unattended else 'message'
        if self.helper:
            run = self.helper
        if self.web:
            run = f'web searches={getattr(usage, "web_searches", 0)}'
        _log.info(
            'model answered: model=%s provider=%s finish=%s member=%s input=%d cache_write=%d cache_read=%d output=%d '
            'run=%s',
            response.model_name,
            response.provider_name,
            response.finish_reason,
            ctx.deps.member_id,
            usage.input_tokens,
            usage.cache_write_tokens,
            usage.cache_read_tokens,
            usage.output_tokens,
            run,
        )
        return response


MARCELS_OWN_TOOLS = frozenset(
    {
        # Memory.
        'read_memory',
        'write_memory',
        'delete_memory',
        'search_memory',
        # The member's files.
        'read_file',
        'write_file',
        'edit_file',
        'list_directory',
        'search_files',
        'find_files',
        'create_directory',
        'file_info',
        # The member's own conversation, searched (CTX-2).
        'search_conversation_history',
        # Jobs on a schedule (JOB-1).
        'schedule_job',
        'list_jobs',
        'cancel_job',
        # The web (WEB-1).
        *WEB_TOOLS,
        # The time, and what the member's phone answers.
        'current_time',
        *(tool.name for tool in PHONE_TOOLS),
        # The model library's, for loading a group of a connection service.
        'load_capability',
        # Whether to go on at a message's limit (MAR-226).
        GO_ON,
        # A card in the conversation (MAR-227).
        SHOW,
    }
)
"""The names of the tools Marcel has of its own. A connection service's tool by one of these names is
left out: two tools of one name would stop every message (KIT-8b). A test keeps this list exact."""

TAKEN_TOOL_NAMES = MARCELS_OWN_TOOLS | {READ_TOOL_NAME, GREP_TOOL_NAME, OFFER_CONNECTION, GO_ON_WITH_TASK}
"""Marcel's own tool names, the model library's two for long results: those stay hidden behind
read_file, yet still take their names (WS-1c), the offer of a connection (MAR-8), and the question of a helper's task
(MAR-278). A connection's tool by any of these is left out."""


TURN_BUDGET = 'turn'
"""The name of the budget of one run: a message's, or a job's. The library names a budget only in its error's text."""


DAILY_BUDGET = 'daily'
"""The name of the member's budget of a day."""


def spent_its_own_limit(error: Exception) -> bool:
    """Whether a message or a job was stopped at the most one of them may spend, and not at the member's daily limit."""
    return isinstance(error, SpendLimitExceeded) and str(error).startswith(f'Budget {TURN_BUDGET!r} ')


type MarcelAgent = Agent[MemberDeps, str | DeferredToolRequests]

# Marcel is told the hour, not only the day: "this evening" and "is it still open?" need it.
announce_the_hour = partial(AnnounceCurrentTime[MemberDeps], precision='hour')


MEMORY = 'memory'
"""Where a member's memory is kept, inside their namespace: for a file store, members/<id>/memory/."""


class MainConversations:
    """CTX-2: each member's main conversation, as the library's conversation search reads history. One
    run per member, named by the member's id, which is also their conversation's id.

    The search reaches only the run whose conversation is the asking run's, and the server names a member's
    main conversation after the signed-in member: one member never finds another's words. Only that
    member's own database is opened (DATA-2). A side chat has its own id, which names no run, so it finds
    nothing.
    """

    def __init__(self, conversations: MemberConversations) -> None:
        self._conversations = conversations

    async def list_runs(self) -> list[RunRecord]:
        return [RunRecord(run_id=member, conversation_id=member) for member in self._conversations.members()]

    async def run_history(self, *, run_id: str) -> list[ModelMessage]:
        # The member's own database holds no one else's conversation, so the scope here cannot change
        # what is read. Kept as a second lock. DATA-2.
        kept = await self._conversations.of(run_id).load(run_id, scope=run_id)  # pragma: no mutate
        return [] if kept is None else kept.messages


@dataclass(frozen=True)
class Kept:
    """Where Marcel keeps what outlasts a turn, besides memory. Each left out has its own meaning.

    `jobs`: the members' jobs (JOB-1). Left out, Marcel has no job tools.
    `conversations`: the conversations, for Marcel to search (CTX-2). Left out, it cannot.
    `spending`: what each member spent (BE-4). Left out, it is counted in memory and a restart forgets it.
    """

    jobs: Jobs | None = None
    conversations: MemberConversations | None = None
    spending: BatchSpendStore | None = None


def _summaries(settings: Settings) -> list[AbstractCapability[Any]]:
    """Claude's conversations are summarised by Anthropic until the real-model checks (MODEL-1e); every
    other provider's by Marcel itself (MODEL-1b)."""
    if not writes_its_own(settings.model):
        return [AnthropicCompaction(token_threshold=settings.compaction_token_threshold)]
    return own_summaries(window_of(settings.model), settings.timezone)


def _fallback(settings: Settings) -> ModelFallback[MemberDeps]:
    """The fallback model, tried only where it can help (AUDIT-4): when the model asked cannot answer now, or
    no longer exists. A request refused as wrong or too long would be refused again. A refused key or an empty
    account is the provider's, so only a fallback at another provider gets past it.

    Stored thinking needs nothing here: the library writes another provider's as plain text, and Anthropic
    leaves out what the Claude model it is sent to cannot read."""

    def can_help(error: Exception) -> bool:
        if isinstance(error, ModelAuthenticationError | ModelQuotaExceededError):
            # The error names the model that was asked, not its provider: the main one, a side chat's (ADR-017)
            # or a job's (JOB-4).
            models = (settings.model, settings.side_chat_model, settings.job_model)
            asked = [model for model in models if _name(model) == error.model_name]
            return any(_provider(model) is not _provider(settings.fallback_model) for model in asked)
        if isinstance(error, ModelRequestRejectedError):
            return isinstance(error, ModelNotFoundError)
        return isinstance(error, ModelAPIError)

    # The three named errors also stand for a reply, not streamed, that ended that way: the library's defaults.
    # Whether the fallback may answer after a safety refusal (ContentFilterError) is ARCH-2's to decide.
    return ModelFallback(
        settings.fallback_model,
        fallback_on=[can_help, ModelEmptyResponseError, ContentFilterError, OutputTokenLimitExceeded],
    )


def _name(model: str) -> str:
    return parse_model_id(model)[1]


def _provider(model: str) -> type[Provider[Any]]:
    """One provider can go by several names, such as `openai` and `openai-chat`, with one key."""
    return infer_provider_class(model.partition(':')[0])


def family_clock(timezone: str) -> Callable[[], datetime]:
    """The time now where the family lives, with its zone."""
    zone = ZoneInfo(timezone)
    return lambda: datetime.now(zone)


def build_agent(
    settings: Settings,
    *,
    memory_store: MemoryStore,
    toolsets: Sequence[AbstractToolset[MemberDeps]],
    connections: Sequence[AbstractCapability[MemberDeps]] = (),
    kept: Kept = Kept(),
) -> MarcelAgent:
    """`toolsets` and `connections`: what reaches the outside, handed in as tools and as capabilities.
    `kept`: where jobs, conversations and spending are kept."""

    def run_budget(ctx: RunContext[MemberDeps]) -> Decimal:
        return settings.max_usd_per_job if ctx.deps.unattended else settings.max_usd_per_turn

    # One for the conversation and for what is looked up on the web for it (WEB-1), so both count in one limit.
    limits = SpendLimits(
        [
            daily_limit(),
            # Dollars of one message, or of one job (JOB-4), at the model's prices, so tokens read from the
            # cache count at their price and not in full, as a long conversation's steps do (AUDIT-2).
            Budget(name=TURN_BUDGET, usd=run_budget, window='run'),
        ],
        # Asked for by name: an empty store in memory counts as nothing.
        store=InMemorySpendStore() if kept.spending is None else kept.spending,
        # The day of the daily budget is the family's own: it starts over at their midnight, not at UTC's (MAR-205).
        clock=family_clock(settings.timezone),
    )
    # At a limit, the step under way is finished and kept, and the member is asked whether to go on (MAR-226).
    at_the_limit = StopAtTheLimit(
        limits=limits, daily=DAILY_BUDGET, turn=TURN_BUDGET, max_seconds=settings.max_seconds_per_turn
    )
    the_hour = announce_the_hour(timezone=settings.timezone)
    capabilities: list[AbstractCapability[MemberDeps]] = [
        # Kept as <namespace>/memory/: with a file store, the `memory` folder in each member's own folder.
        Memory(memory_store, namespace=member_id, agent_name=MEMORY),
        # A fact written over with another is shown to Marcel, who can write it back (MAR-350).
        ShowWhatWasTakenOut(),
        limits,
        at_the_limit,
        *_summaries(settings),
        # The member's name and tone for their assistant, and their own name, right after the fixed text.
        AnnounceAssistant(),
        # Before acting on what one source says: is there newer word on it?
        LookForNewerWord(),
        # After the summaries above: a summary written for this very request gives the conversation a new start.
        KeepTheStartItHad(),
        # The fixed text above cannot say what day it is. This adds the day and the hour beside
        # it, and when the hour moves on it adds a line to the conversation instead of changing
        # what was already sent, so the prompt cache and the stored conversation stay valid.
        the_hour,
        # The minute, when the model needs it, without changing the instructions every minute.
        TellTheTime(timezone=settings.timezone),
        # Where the member's phone is, answered by the phone itself, with the member's permission.
        AskThePhone(),
        # File tools on the member's own folder, which is picked by who the turn runs for.
        MemberFiles[MemberDeps](members_dir=settings.data_dir / MEMBERS, member=member_id),
        # A tool result of 10,000 characters or more is kept as a file in that folder, and the model
        # gets a short note with its path instead, so it is not re-sent whole with every message (WS-1c).
        ToolOutputLimits(store=MemberLongResults()),
        # Searching the web and reading pages, each in a short call of its own, held to the same limits (WEB-1).
        UseTheWeb(counted_by=[limits, LogUsage(web=True), the_hour]),
        # Tokens per answer by how they are billed, in the server's log.
        LogUsage(),
        # A tool call that was cut off may already have done what it was for (MAR-200).
        SaysWhenAnActionMayBeDone(),
        # A card under Marcel's words, in A2UI (MAR-227).
        ShowCards(),
    ]
    if kept.jobs is not None:
        capabilities.append(KeepJobs(jobs=kept.jobs))
    if kept.conversations is not None:
        # Exact words the summary of older messages lost, from the member's own conversation only.
        capabilities.append(ConversationSearch(MainConversations(kept.conversations), scope='conversation'))
    capabilities.append(AskAfterOutside())
    capabilities.append(WhenNobodyWatches())
    if settings.fallback_model:
        capabilities.append(_fallback(settings))
    capabilities.extend(connections)
    return Agent(
        settings.model,
        deps_type=MemberDeps,
        output_type=[str, DeferredToolRequests],
        instructions=INSTRUCTIONS,
        toolsets=toolsets,
        capabilities=capabilities,
        model_settings={'cache': True},
        defer_model_check=True,
    )


def member_id(ctx: RunContext[MemberDeps]) -> str:
    """Keeps memory and spending apart per member. The model cannot choose this value."""
    return ctx.deps.member_id


def daily_limit() -> Budget[MemberDeps]:
    """What the member may spend a day, on everything together. Counted per day, the library's default window."""
    return Budget(name=DAILY_BUDGET, usd=daily_budget, scope=member_id)


def daily_budget(ctx: RunContext[MemberDeps]) -> Decimal | None:
    return ctx.deps.daily_budget_usd
