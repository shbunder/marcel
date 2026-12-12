"""The door to the outside world.

Every connection (mail, calendar, ...) lives behind one gateway, Harry. This module is the only
place that knows a gateway exists. The agent just receives a set of tools.
"""

from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset

from marcel_agent.agent import MemberDeps


def connections_toolset(url: str) -> AbstractToolset[MemberDeps]:
    """Tools from the gateway, opened per turn with the member's own token.

    Tools are found by search instead of being listed up front, so the list sent to the model
    stays the same whatever a member has connected.
    """
    gateway = MCPToolset[MemberDeps](
        url,
        id='connections',
        # Proving the token really arrives needs a stand-in gateway. Until that test exists
        # (board: CONN-1) this argument is exempt from mutation testing.
        auth=member_token,  # pragma: no mutate
        tool_error_behavior='failed',
    )
    return gateway.approval_required(needs_approval).defer_loading()


def member_token(ctx: RunContext[MemberDeps]) -> str:
    return ctx.deps.connections_token


def needs_approval(ctx: RunContext[MemberDeps], tool: ToolDefinition, args: dict[str, Any]) -> bool:
    """Ask the member first, unless the gateway marks the tool as read-only."""
    return not (tool.annotations is not None and tool.annotations.read_only is True)
