from decimal import Decimal
from typing import cast

import pytest
from pydantic_ai import RunContext
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.tools import ToolAnnotations, ToolDefinition
from pydantic_ai.toolsets import ApprovalRequiredToolset, DeferredLoadingToolset

from marcel_agent.agent import MemberDeps
from marcel_agent.connections import connections_toolset, member_token, needs_approval


def _ctx(token: str = 'ann-gateway') -> RunContext[MemberDeps]:
    deps = MemberDeps(member_id='ann', connections_token=token, daily_budget_usd=Decimal('1'))
    # Only .deps is read by the code under test.
    return cast(RunContext[MemberDeps], type('Ctx', (), {'deps': deps})())


def _tool(annotations: ToolAnnotations | None) -> ToolDefinition:
    return ToolDefinition(name='mail_send', annotations=annotations)


def test_the_gateway_is_called_with_the_members_own_token() -> None:
    assert member_token(_ctx('ben-gateway')) == 'ben-gateway'


def test_a_tool_marked_read_only_runs_without_asking() -> None:
    assert needs_approval(_ctx(), _tool(ToolAnnotations(read_only=True)), {}) is False


@pytest.mark.parametrize(
    'annotations',
    [
        None,
        ToolAnnotations(),
        ToolAnnotations(read_only=False),
        ToolAnnotations(destructive=True),
        ToolAnnotations(read_only=False, destructive=False),
    ],
)
def test_anything_not_marked_read_only_asks_the_member_first(annotations: ToolAnnotations | None) -> None:
    assert needs_approval(_ctx(), _tool(annotations), {}) is True


def test_gateway_tools_are_found_by_search_and_guarded_by_approval() -> None:
    toolset = connections_toolset('http://gateway.test/mcp')

    assert isinstance(toolset, DeferredLoadingToolset)
    guarded = toolset.wrapped
    assert isinstance(guarded, ApprovalRequiredToolset)
    assert guarded.approval_required_func is needs_approval
    gateway = guarded.wrapped
    assert isinstance(gateway, MCPToolset)
    assert gateway.id == 'connections'
    # A failing tool is reported to the model as a failed result, so it can tell the member.
    assert gateway.tool_error_behavior == 'failed'
