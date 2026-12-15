"""The one agent.

It knows nothing about any specific connection: everything outside arrives as tools handed in.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import partial
from zoneinfo import ZoneInfo

from pydantic_ai import Agent, DeferredToolRequests, RunContext
from pydantic_ai.capabilities import AbstractCapability, ModelFallback
from pydantic_ai.messages import InstructionPart, ModelResponse
from pydantic_ai.models import ModelRequestContext
from pydantic_ai.models.anthropic import AnthropicCompaction
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, ExternalToolset, FunctionToolset
from pydantic_ai_harness.announce_current_time import AnnounceCurrentTime
from pydantic_ai_harness.memory import Memory, MemoryStore
from pydantic_ai_harness.spend_limits import Budget, SpendLimits

from marcel_agent.config import Settings
from marcel_agent.family import Assistant, Role, Tone
from marcel_agent.files import MEMBERS, MemberFiles

# Keep this text fixed. It is sent on every turn; changing it per member or per day would
# throw away the prompt cache and can make Claude reject the stored conversation. What is the
# member's own, their assistant's name and tone, is sent after it in a block of its own.
INSTRUCTIONS = """\
You are a personal assistant for one member of a family. Your name and your tone are given below.
You have one continuous conversation with this person. Earlier parts may be summarised.
Use your memory tools to keep what matters about them, and check memory before asking again.
You reach the outside world only through the tools you are given.
When you need a tool you do not have, search for it, or load the group of the family service that has it.
If a tool says a connection is missing or signed out, tell the person and offer to connect it.
Say plainly what you did, what you could not do, and what you need from them.
"""


@dataclass(frozen=True)
class MemberDeps:
    """What a single turn knows about the member it runs for."""

    member_id: str
    role: Role
    connections_token: str
    daily_budget_usd: Decimal | None
    assistant: Assistant


_TONES: dict[Tone, str] = {
    'plain': 'clear and to the point, friendly without fuss.',
    'warm': 'kind and encouraging, with a little extra warmth.',
    'playful': 'light and cheerful, with a touch of humour where it fits.',
}


def assistant_block(assistant: Assistant) -> str:
    """What the member's own assistant is told about itself, after the fixed text."""
    return f'Your name is {assistant.name}. Your tone is {assistant.tone}: {_TONES[assistant.tone]}'


@dataclass(kw_only=True)
class AnnounceAssistant(AbstractCapability[MemberDeps]):
    """Tells the model the name and tone the member gave their assistant, in a block of its own.

    The block is the same bytes for that member on every turn, so their prompt cache holds. When
    the member renames their assistant, the model library adds the new block to the conversation as
    a line instead of changing what was already sent, the way the hour is announced.
    """

    # Keys the block in the stored conversation. Changing it would announce every name again.
    id: str | None = 'assistant'

    def get_instructions(self) -> Callable[[RunContext[MemberDeps]], InstructionPart]:
        return _announce_the_assistant


def _announce_the_assistant(ctx: RunContext[MemberDeps]) -> InstructionPart:
    return InstructionPart(assistant_block(ctx.deps.assistant), on_change='append')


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
        'reminders not yet done that are due by the last of those days, or have no date. The phone answers '
        'this itself. The first time, it asks the member for permission; it may answer that it is not allowed.'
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


@dataclass(kw_only=True)
class AskThePhone(AbstractCapability[MemberDeps]):
    """Tools the member's phone answers (LOC-1): declared here, so their wording is fixed and the
    prompt cache holds; when the model calls one, the turn ends with the call and the app sends
    the answer as the next turn's message.
    """

    # A fixed id: the tools are sent with it, and one that changed per turn would break the prompt cache.
    id: str | None = 'phone'

    def get_toolset(self) -> ExternalToolset[MemberDeps]:
        return ExternalToolset([PHONE_LOCATION, PHONE_CALENDAR])


_log = logging.getLogger(__name__)


@dataclass(kw_only=True)
class LogUsage(AbstractCapability[MemberDeps]):
    """Logs each model answer's tokens by how they are billed, and why it stopped. Counts only, never
    content: so the turn cap, the cache's life and compaction can be measured on the home server.
    """

    async def after_model_request(
        self, ctx: RunContext[MemberDeps], *, request_context: ModelRequestContext, response: ModelResponse
    ) -> ModelResponse:
        usage = response.usage
        _log.info(
            'model answered: model=%s finish=%s member=%s input=%d cache_write=%d cache_read=%d output=%d',
            response.model_name,
            response.finish_reason,
            ctx.deps.member_id,
            usage.input_tokens,
            usage.cache_write_tokens,
            usage.cache_read_tokens,
            usage.output_tokens,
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
        # The time, and where the phone is.
        'current_time',
        PHONE_LOCATION.name,
        PHONE_CALENDAR.name,
        # The model library's, for loading a group of a connection service.
        'load_capability',
    }
)
"""The names of the tools Marcel has of its own. A connection service's tool by one of these names is
left out: two tools of one name would stop every message (KIT-8b). A test keeps this list exact."""


TURN_BUDGET = 'turn'
"""The per-turn token budget's name. The library names a budget only in its error's text."""


type MarcelAgent = Agent[MemberDeps, str | DeferredToolRequests]

# Marcel is told the hour, not only the day: "this evening" and "is it still open?" need it.
_announce_the_hour = partial(AnnounceCurrentTime[MemberDeps], precision='hour')


MEMORY = 'memory'
"""Where a member's memory is kept, inside their namespace: for a file store, members/<id>/memory/."""


def build_agent(
    settings: Settings,
    *,
    memory_store: MemoryStore,
    toolsets: Sequence[AbstractToolset[MemberDeps]],
    connections: Sequence[AbstractCapability[MemberDeps]] = (),
) -> MarcelAgent:
    """`toolsets` and `connections`: what reaches the outside, handed in as tools and as capabilities."""
    capabilities: list[AbstractCapability[MemberDeps]] = [
        # Kept as <namespace>/memory/: with a file store, the `memory` folder in each member's own folder.
        Memory(memory_store, namespace=member_id, agent_name=MEMORY),
        SpendLimits(
            [
                # Counted per day, which is the library's default window.
                Budget(name='daily', usd=daily_budget, scope=member_id),
                Budget(name=TURN_BUDGET, tokens=settings.max_tokens_per_turn, window='run'),
            ]
        ),
        AnthropicCompaction(token_threshold=settings.compaction_token_threshold),
        # The member's name and tone for their assistant, right after the fixed text.
        AnnounceAssistant(),
        # The fixed text above cannot say what day it is. This adds the day and the hour beside
        # it, and when the hour moves on it adds a line to the conversation instead of changing
        # what was already sent, so the prompt cache and the stored conversation stay valid.
        _announce_the_hour(timezone=settings.timezone),
        # The minute, when the model needs it, without changing the instructions every minute.
        TellTheTime(timezone=settings.timezone),
        # Where the member's phone is, answered by the phone itself, with the member's permission.
        AskThePhone(),
        # File tools on the member's own folder, which is picked by who the turn runs for.
        MemberFiles[MemberDeps](members_dir=settings.data_dir / MEMBERS, member=member_id),
        # Tokens per answer by how they are billed, in the server's log.
        LogUsage(),
    ]
    if settings.fallback_model:
        capabilities.append(ModelFallback(settings.fallback_model))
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


def daily_budget(ctx: RunContext[MemberDeps]) -> Decimal | None:
    return ctx.deps.daily_budget_usd
