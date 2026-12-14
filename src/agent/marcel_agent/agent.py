"""The one agent.

It knows nothing about any specific connection: everything outside arrives as tools handed in.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import partial

from pydantic_ai import Agent, DeferredToolRequests, RunContext
from pydantic_ai.capabilities import AbstractCapability, ModelFallback
from pydantic_ai.models.anthropic import AnthropicCompaction
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai_harness.announce_current_time import AnnounceCurrentTime
from pydantic_ai_harness.memory import Memory, MemoryStore
from pydantic_ai_harness.spend_limits import Budget, SpendLimits

from marcel_agent.config import Settings
from marcel_agent.family import Role
from marcel_agent.files import MEMBERS, MemberFiles

# Keep this text fixed. It is sent on every turn; changing it per member or per day would
# throw away the prompt cache and can make Claude reject the stored conversation.
INSTRUCTIONS = """\
You are Marcel, a personal assistant for one member of a family.
You have one continuous conversation with this person. Earlier parts may be summarised.
Use your memory tools to keep what matters about them, and check memory before asking again.
You reach the outside world only through the tools you are given. Search for a tool when you need one.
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
        # The fixed text above cannot say what day it is. This adds the day and the hour beside
        # it, and when the hour moves on it adds a line to the conversation instead of changing
        # what was already sent, so the prompt cache and the stored conversation stay valid.
        _announce_the_hour(timezone=settings.timezone),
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
