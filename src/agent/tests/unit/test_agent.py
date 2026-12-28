from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from pydantic_ai import DeferredToolRequests, RunContext
from pydantic_ai.capabilities import Capability, ModelFallback
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.anthropic import AnthropicCompaction
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai.usage import RequestUsage
from pydantic_ai_harness.memory import InMemoryMemoryStore
from pydantic_ai_harness.spend_limits import SpendLimitExceeded, SpendLimits

from marcel_agent.agent import (
    INSTRUCTIONS,
    MARCELS_OWN_TOOLS,
    NEWER_WORD,
    Kept,
    MarcelAgent,
    MemberDeps,
    assistant_block,
    build_agent,
    daily_budget,
    family_clock,
    member_id,
    spent_its_own_limit,
)
from marcel_agent.at_the_limit import GO_ON, stopped_at
from marcel_agent.config import Settings
from marcel_agent.conversations import MemberConversations
from marcel_agent.family import Assistant, Member
from marcel_agent.jobs import Jobs
from marcel_agent.web import WEB_TOOLS
from tests.support.cached_steps import cached_steps

pytestmark = pytest.mark.anyio

ANN = MemberDeps(
    member_id='ann',
    role='owner',
    daily_budget_usd=Decimal('5'),
    assistant=Assistant(),
)
BEN = MemberDeps(
    member_id='ben',
    role='member',
    daily_budget_usd=None,
    assistant=Assistant('Juno', 'playful'),
)


@pytest.fixture
def anyio_backend() -> str:
    return 'asyncio'


def _ctx(deps: MemberDeps) -> RunContext[MemberDeps]:
    return cast(RunContext[MemberDeps], type('Ctx', (), {'deps': deps})())


def test_memory_and_spending_are_kept_per_member() -> None:
    assert member_id(_ctx(ANN)) == 'ann'
    assert member_id(_ctx(BEN)) == 'ben'


def test_the_daily_budget_comes_from_the_member() -> None:
    assert daily_budget(_ctx(ANN)) == Decimal('5')
    assert daily_budget(_ctx(BEN)) is None


async def test_the_agent_answers_in_text() -> None:
    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])

    with agent.override(model=TestModel(custom_output_text='Hello Ann', call_tools=[])):
        result = await agent.run('Hi', deps=ANN)

    assert result.output == 'Hello Ann'


async def test_what_one_member_stores_in_memory_stays_out_of_anothers() -> None:
    store = InMemoryMemoryStore()
    agent = build_agent(Settings(), memory_store=store, toolsets=[])

    with agent.override(model=TestModel(call_tools=['write_memory'])):
        await agent.run('Remember this', deps=ANN)

    written = sorted(store.files)
    assert written
    assert all(path.startswith('ann/') for path in written)


async def test_a_message_of_20_steps_on_a_cached_conversation_ends_normally() -> None:
    # 20 steps, each reading 140,000 tokens from the cache: about a dollar, which the per-message limit allows.
    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])

    with agent.override(model=cached_steps(20)):
        result = await agent.run('Hi', deps=ANN)

    assert result.output == 'Done'


async def test_a_message_that_runs_away_is_stopped_at_the_per_message_limit() -> None:
    settings = Settings(max_usd_per_turn=Decimal('0.10'))
    agent = build_agent(settings, memory_store=InMemoryMemoryStore(), toolsets=[])

    # The cap is checked before each model request, so the message is stopped partway through its steps, and Marcel
    # asks whether to go on (MAR-226).
    with agent.override(model=cached_steps(20)):
        stopped = await agent.run('Hi', deps=ANN)

    assert isinstance(stopped.output, DeferredToolRequests)
    assert [call.tool_name for call in stopped.output.approvals] == [GO_ON]
    assert stopped_at(stopped.all_messages()) == 'turn'
    steps = [
        call for message in stopped.all_messages() if isinstance(message, ModelResponse) for call in message.tool_calls
    ]
    assert 1 < len(steps) < 20


async def test_a_member_with_no_budget_left_is_stopped_before_the_model_is_called() -> None:
    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    broke = replace(ANN, member_id='cas', daily_budget_usd=Decimal('0'))

    with agent.override(model=TestModel(call_tools=[])):
        with pytest.raises(SpendLimitExceeded, match="Budget 'daily' exhausted for this day"):
            await agent.run('Hi', deps=broke)
        # A member without a limit is not affected.
        assert (await agent.run('Hi', deps=BEN)).output


async def test_a_job_is_stopped_at_its_own_smaller_limit_and_a_message_is_not() -> None:
    settings = Settings(max_usd_per_turn=Decimal('5'), max_usd_per_job=Decimal('0.10'))
    agent = build_agent(settings, memory_store=InMemoryMemoryStore(), toolsets=[])

    with agent.override(model=cached_steps(20)):
        assert (await agent.run('Hi', deps=ANN)).output == 'Done'
    with agent.override(model=cached_steps(20, tool='current_time')):
        stopped = await agent.run('Hi', deps=replace(ANN, unattended=True))

    # Nobody is there to ask (MAR-226).
    assert stopped_at(stopped.all_messages()) == 'turn'
    assert isinstance(stopped.output, str)
    assert stopped.output.startswith('I stopped before I was done: this job reached the most that one job may spend.')


async def test_a_job_spends_the_daily_limit_of_its_own_member_and_of_nobody_else() -> None:
    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    cas, dan = (replace(ANN, member_id=member, daily_budget_usd=Decimal('0.01')) for member in ('cas', 'dan'))

    # One reply reads 140,000 tokens from the cache: more than a cent.
    with agent.override(model=cached_steps(0)):
        await agent.run('A job', deps=replace(cas, unattended=True))
        with pytest.raises(SpendLimitExceeded, match="Budget 'daily' ") as stopped:
            await agent.run('Hi', deps=cas)
        assert (await agent.run('Hi', deps=dan)).output == 'Done'

    assert not spent_its_own_limit(stopped.value)


def test_the_daily_budget_is_counted_per_member_and_the_turn_budget_per_turn() -> None:
    settings = Settings(max_usd_per_turn=Decimal('1.25'))
    agent = build_agent(settings, memory_store=InMemoryMemoryStore(), toolsets=[])

    daily, turn = _capability(agent, SpendLimits).budgets

    assert (daily.name, daily.window, daily.usd, daily.scope) == ('daily', 'day', daily_budget, member_id)
    # How many dollars, a message's or a job's, is tested above by what stops.
    assert (turn.name, turn.window, turn.tokens, turn.scope) == ('turn', 'run', None, None)


def test_the_daily_budget_starts_over_at_the_familys_midnight() -> None:
    """MAR-205: the day a budget counts is the family's, so the limit and the app's "Try again" agree."""
    agent = build_agent(Settings(timezone='Pacific/Kiritimati'), memory_store=InMemoryMemoryStore(), toolsets=[])

    now = _capability(agent, SpendLimits).clock()

    assert now.utcoffset() == ZoneInfo('Pacific/Kiritimati').utcoffset(now.replace(tzinfo=None))
    assert family_clock('UTC')().utcoffset() == timedelta(0)


def test_old_history_is_summarised_at_the_configured_size() -> None:
    agent = build_agent(
        Settings(model='anthropic:claude-opus-5-5', compaction_token_threshold=77_000),
        memory_store=InMemoryMemoryStore(),
        toolsets=[],
    )

    assert _capability(agent, AnthropicCompaction).token_threshold == 77_000


def test_the_configured_model_is_used_with_prompt_caching_on() -> None:
    agent = build_agent(Settings(model='anthropic:claude-sonnet-5-5'), memory_store=InMemoryMemoryStore(), toolsets=[])

    assert agent.model == 'anthropic:claude-sonnet-5-5'
    assert agent.model_settings == {'cache': True}
    assert agent.deps_type is MemberDeps


def test_the_fallback_model_is_the_configured_one_and_can_be_switched_off() -> None:
    with_fallback = build_agent(
        Settings(fallback_model='anthropic:claude-opus-5'), memory_store=InMemoryMemoryStore(), toolsets=[]
    )
    without = build_agent(Settings(fallback_model='none'), memory_store=InMemoryMemoryStore(), toolsets=[])

    assert _capability(with_fallback, ModelFallback).models == ['anthropic:claude-opus-5']
    assert _capability_names(without).count('ModelFallback') == 0


async def test_the_model_is_given_the_fixed_instructions() -> None:
    seen: list[str | None] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions)
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Hi', deps=ANN)

    assert seen[0] is not None
    assert INSTRUCTIONS.strip() in seen[0]


async def test_the_agent_can_use_the_tools_it_is_handed() -> None:
    calls: list[str] = []
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain
    def ping() -> str:
        """Answer a ping."""
        calls.append('ping')
        return 'pong'

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[tools])
    with agent.override(model=TestModel(call_tools=['ping'])):
        await agent.run('Ping', deps=ANN)

    assert calls == ['ping']


async def test_a_tool_that_needs_approval_pauses_the_turn_instead_of_running() -> None:
    sent: list[str] = []
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain(requires_approval=True)
    def send_mail(to: str) -> str:
        """Send a mail."""
        sent.append(to)
        return 'sent'

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[tools])
    with agent.override(model=TestModel(call_tools=['send_mail'])):
        result = await agent.run('Mail the plumber', deps=ANN)

    assert isinstance(result.output, DeferredToolRequests)
    assert [call.tool_name for call in result.output.approvals] == ['send_mail']
    assert sent == []


async def test_marcel_is_told_the_day_and_the_hour_where_the_family_lives() -> None:
    """A model cannot work out today's date by itself, and "tomorrow" or "this evening" need it."""
    seen: list[str] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions or '')
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(timezone='Europe/Brussels'), memory_store=InMemoryMemoryStore(), toolsets=[])
    before = datetime.now(ZoneInfo('Europe/Brussels'))
    with agent.override(model=FunctionModel(reply)):
        await agent.run('What day is it?', deps=ANN)
    after = datetime.now(ZoneInfo('Europe/Brussels'))

    [told] = [line for line in seen[0].splitlines() if 'Europe/Brussels' in line]
    hours = {moment.strftime('%Y-%m-%dT%H:00') for moment in (before, after)}
    assert any(hour in told for hour in hours), told
    assert before.strftime('%A') in told or after.strftime('%A') in told, told
    # The fixed text is still there, word for word, ahead of it.
    assert INSTRUCTIONS.strip() in seen[0]


async def test_marcel_can_look_up_the_exact_time_where_the_family_lives() -> None:
    """The hour above is all the instructions carry; "what time is it?" needs the minute, from a tool."""
    answers: list[str] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        returns = [part for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
        if not returns:
            return ModelResponse(parts=[ToolCallPart('current_time', {})])
        answers.append(str(returns[0].content))
        return ModelResponse(parts=[TextPart('ok')])

    # A zone far from both this machine's and a build server's own clock, so a forgotten zone shows.
    agent = build_agent(Settings(timezone='Pacific/Kiritimati'), memory_store=InMemoryMemoryStore(), toolsets=[])
    before = datetime.now(ZoneInfo('Pacific/Kiritimati'))
    with agent.override(model=FunctionModel(reply)):
        await agent.run('What time is it?', deps=ANN)
    after = datetime.now(ZoneInfo('Pacific/Kiritimati'))

    [told] = answers
    possible = {moment.strftime('%A %-d %B %Y, %H:%M (Pacific/Kiritimati)') for moment in (before, after)}
    assert told in possible, told


def test_a_time_zone_that_does_not_exist_stops_the_start() -> None:
    with pytest.raises(ZoneInfoNotFoundError):
        build_agent(Settings(timezone='Europe/Atlantis'), memory_store=InMemoryMemoryStore(), toolsets=[])


def test_the_instructions_are_fixed_text_and_name_no_connection() -> None:
    # A fixed text keeps the prompt cache warm. Naming no service keeps the agent connection-agnostic.
    assert '{' not in INSTRUCTIONS
    for service in ('gmail', 'google', 'outlook', 'slack', 'icloud', 'harry'):
        assert service not in INSTRUCTIONS.lower()


def test_the_fixed_instructions_name_no_assistant_and_point_to_the_block_below() -> None:
    # Each member names their own assistant (ADR-018): the name comes in a block of its own.
    assert 'marcel' not in INSTRUCTIONS.lower()
    assert 'Your name and your tone are given below.' in INSTRUCTIONS


def test_the_fixed_instructions_send_a_member_to_connections_in_the_app_and_offer_no_connect() -> None:
    # Marcel has no tool that connects: a connection is made on the app's Connections screen (AUDIT-5).
    assert 'offer to connect' not in INSTRUCTIONS
    assert 'send them to Connections in the app. You cannot connect it yourself.' in INSTRUCTIONS


def test_the_fixed_instructions_say_how_a_memory_note_is_written() -> None:
    # MEM-3: one subject per note with a one-line description, MEMORY.md a short index, dated facts with a source.
    assert 'Each memory note is about one subject and starts with a one-line description of it.' in INSTRUCTIONS
    assert 'MEMORY.md is a short index' in INSTRUCTIONS
    assert 'Write each fact with its date.' in INSTRUCTIONS
    assert 'Add its source when the source is not the person' in INSTRUCTIONS


def test_the_fixed_instructions_cover_loading_a_group_of_a_family_service_as_well_as_searching() -> None:
    # A kit service is offered one group at a time (KIT-3): the AI loads a group rather than searching.
    assert 'search for it, or load the group of the family service that has it' in INSTRUCTIONS
    assert 'Search for a tool when you need one.' not in INSTRUCTIONS


@pytest.mark.parametrize(
    ('tone', 'block'),
    [
        ('plain', 'Your name is Juno. Your tone is plain: clear and to the point, friendly without fuss.'),
        ('warm', 'Your name is Juno. Your tone is warm: kind and encouraging, with a little extra warmth.'),
        (
            'playful',
            'Your name is Juno. Your tone is playful: light and cheerful, with a touch of humour where it fits.',
        ),
    ],
)
def test_the_block_for_a_member_says_their_assistants_name_and_tone(tone: str, block: str) -> None:
    assert assistant_block(Assistant('Juno', tone)) == block  # type: ignore[arg-type]  # the tones, given as text


async def test_the_model_is_told_its_name_and_tone_after_the_fixed_text_and_before_the_hour() -> None:
    seen: list[str] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions or '')
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(timezone='Europe/Brussels'), memory_store=InMemoryMemoryStore(), toolsets=[])
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Who are you?', deps=BEN)

    [told] = seen
    block = assistant_block(Assistant('Juno', 'playful'))
    assert told.index(INSTRUCTIONS.strip()) < told.index(block) < told.index('Europe/Brussels')


async def test_the_model_is_told_to_look_for_newer_word_before_it_acts_after_the_fixed_text() -> None:
    """INTEL-1: a school site can still show a trip on its old day, when a newer mail gives the new one."""
    seen: list[str] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions or '')
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    with agent.override(model=FunctionModel(reply)):
        first = await agent.run('Hi', deps=ANN)
        await agent.run('Hi again', deps=ANN, message_history=first.all_messages())
        await agent.run('Hi', deps=BEN)

    assert all(told.index(INSTRUCTIONS.strip()) < told.index(NEWER_WORD) for told in seen)
    # The same bytes for everyone, once: otherwise the prompt cache is lost.
    assert [told.count(NEWER_WORD) for told in seen] == [1, 1, 1]
    assert NEWER_WORD not in INSTRUCTIONS


async def test_each_member_is_told_the_name_of_their_own_assistant() -> None:
    seen: list[str] = []

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions or '')
        return ModelResponse(parts=[TextPart('ok')])

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Hi', deps=ANN)
        await agent.run('Hi', deps=BEN)

    assert assistant_block(Assistant()) in seen[0]
    assert 'Juno' not in seen[0]
    assert assistant_block(Assistant('Juno', 'playful')) in seen[1]
    assert 'Marcel' not in seen[1]


def _capability_names(agent: MarcelAgent) -> list[str]:
    return [type(capability).__name__ for capability in agent.root_capability.capabilities]


def _capability[T](agent: MarcelAgent, kind: type[T]) -> T:
    [capability] = [capability for capability in agent.root_capability.capabilities if isinstance(capability, kind)]
    return capability


async def test_each_model_answer_is_logged_with_its_tokens_by_how_they_are_billed_and_no_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """So the turn cap, the cache's life and compaction can be measured on the home server (harness audit, F4)."""

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return ModelResponse(
            parts=[TextPart('A secret answer')],
            finish_reason='stop',
            usage=RequestUsage(input_tokens=1200, cache_write_tokens=200, cache_read_tokens=900, output_tokens=40),
            provider_name='openai',
        )

    agent = build_agent(Settings(), memory_store=InMemoryMemoryStore(), toolsets=[])
    with caplog.at_level('INFO', logger='marcel_agent.agent'), agent.override(model=FunctionModel(reply)):
        await agent.run('A secret question', deps=ANN)

    assert [record.getMessage() for record in caplog.records if record.name == 'marcel_agent.agent'] == [
        # The stand-in model names itself after the function it runs.
        # MODEL-1: and the provider that answered, so the cost report prices it from the right list.
        'model answered: model=function:reply: provider=openai finish=stop member=ann '
        'input=1200 cache_write=200 cache_read=900 output=40 run=message'
    ]

    caplog.clear()
    with caplog.at_level('INFO', logger='marcel_agent.agent'), agent.override(model=FunctionModel(reply)):
        await agent.run('A secret job', deps=replace(ANN, unattended=True))

    [logged] = [record.getMessage() for record in caplog.records if record.name == 'marcel_agent.agent']
    assert logged.endswith(' member=ann input=1200 cache_write=200 cache_read=900 output=40 run=job')


async def test_the_names_kept_for_marcels_own_tools_are_exactly_the_tools_it_is_given(tmp_path: Path) -> None:
    """A connection service's tool by one of these names is left out (KIT-8b), so the list must not fall behind."""
    offered: set[str] = set()

    def reply(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        offered.update(tool.name for tool in info.function_tools)
        return ModelResponse(parts=[TextPart('ok')])

    def a_tool() -> str:
        """A connection's tool, in a group that loads on request: it brings the library's loading tool."""
        return 'x'

    group = Capability[MemberDeps](id='service/group', description='A group', toolsets=[FunctionToolset([a_tool])])
    agent = build_agent(
        Settings(),
        memory_store=InMemoryMemoryStore(),
        toolsets=[],
        connections=[replace(group, defer_loading=True)],
        kept=Kept(
            jobs=Jobs(tmp_path, 'Europe/Brussels'),
            conversations=MemberConversations(tmp_path),
        ),
    )
    with agent.override(model=FunctionModel(reply)):
        await agent.run('Hi', deps=ANN)

    # The web tools are only offered with Claude itself, which the stand-in model is not (test_web.py).
    assert offered | set(WEB_TOOLS) == MARCELS_OWN_TOOLS
    assert not offered & set(WEB_TOOLS)


def test_a_members_turn_knows_who_they_are_and_whether_anyone_watches() -> None:
    robin = Assistant(name='Robin', tone='warm')
    ben = Member('ben', 'Ben', 'member', (), Decimal('2.50'), assistant=robin)

    assert MemberDeps.of(ben) == MemberDeps(
        member_id='ben',
        role='member',
        daily_budget_usd=Decimal('2.50'),
        assistant=Assistant(name='Robin', tone='warm'),
        name='Ben',
        unattended=False,
    )
    assert MemberDeps.of(ben, unattended=True).unattended is True
    assert MemberDeps.of(replace(ben, web=False)).web is False
