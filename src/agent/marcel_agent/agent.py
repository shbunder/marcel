"""The one agent.

It knows nothing about any specific connection: everything outside arrives as tools handed in.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import partial
from zoneinfo import ZoneInfo

from pydantic_ai import Agent, DeferredToolRequests, RunContext
from pydantic_ai.capabilities import AbstractCapability, ModelFallback
from pydantic_ai.messages import InstructionPart
from pydantic_ai.models.anthropic import AnthropicCompaction
from pydantic_ai.toolsets import AbstractToolset, FunctionToolset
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


type MarcelAgent = Agent[MemberDeps, str | DeferredToolRequests]

# Marcel is told the hour, not only the day: "this evening" and "is it still open?" need it.
_announce_the_hour = partial(AnnounceCurrentTime[MemberDeps], precision='hour')


def build_agent(
    settings: Settings,
    *,
    memory_store: MemoryStore,
    toolsets: Sequence[AbstractToolset[MemberDeps]],
    connections: Sequence[AbstractCapability[MemberDeps]] = (),
) -> MarcelAgent:
    """`toolsets` and `connections`: what reaches the outside, handed in as tools and as capabilities."""
    capabilities: list[AbstractCapability[MemberDeps]] = [
        Memory(memory_store, namespace=member_id),
        SpendLimits(
            [
                # Counted per day, which is the library's default window.
                Budget(name='daily', usd=daily_budget, scope=member_id),
                Budget(name='turn', tokens=settings.max_tokens_per_turn, window='run'),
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
        # File tools on the member's own folder, which is picked by who the turn runs for.
        MemberFiles[MemberDeps](members_dir=settings.data_dir / MEMBERS, member=member_id),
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
