"""MAR-278: a goal for a helper, such as something to do in a browser: `browse(goal)`.

The family's service is a stand-in in this process, with a garden to dig in instead of a browser: marcel-agent does
the same for any group marked for a helper. The browser itself is tested in the kit, and both together in tests/pair.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import mcp.types as mt
import pytest
from httpx2 import Response
from pydantic_ai import ApprovalRequired, RunContext, ToolFailed
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.spend_limits import InMemorySpendStore, SpendEntry, Spent

from marcel_agent import helper_tasks
from marcel_agent.agent import MemberDeps
from marcel_agent.at_the_limit import ASKED, GO_ON_WITH_TASK
from marcel_agent.config import Settings
from marcel_agent.connections import KIT, Copy, KitService, tasks_question
from marcel_agent.helper_tasks import HelpWithTasks
from marcel_agent.proofs import Proofs
from tests.support.app_driver import (
    AppDriver,
    events_in,
    move_the_loops_clock,
    reply_text,
    start_marcel,
    turn_body,
)
from tests.support.cached_steps import PRICED_MODEL

TINY = Decimal('0.000001')
HOW = 'One spade at a time.'
HELPER = {'tool': 'dig', 'description': 'Have someone dig for something.', 'how': HOW, 'ends': 'garden_stop'}


def described(**changed: Any) -> dict[str, Any]:
    group = {'id': 'garden', 'description': 'The garden', 'for': 'adults', 'helper': HELPER}
    return {KIT: {'groups': [group | changed]}}


def tool(name: str, *, reads: bool = True) -> mt.Tool:
    meta: dict[str, Any] = {'marcel/group': 'garden', 'marcel/for': 'adults'}
    if reads:
        meta |= {'marcel/summary': 'I dig', 'marcel/startsLoaded': False}
    else:
        meta |= {'marcel/asks': 'Send {what} to {site}?', 'marcel/button': 'Send'}
    return mt.Tool(
        name=name,
        input_schema={'type': 'object'},
        annotations=mt.ToolAnnotations(read_only_hint=reads, open_world_hint=True),
        _meta=meta,
    )


TOOLS = [tool('garden_look'), tool('garden_hang'), tool('garden_send', reads=False), tool('garden_stop')]


async def _nothing() -> None:
    pass


class Garden(KitService):
    """The family's service, with a group for a helper. Its steps run in this process."""

    def __init__(self, proofs: Proofs) -> None:
        super().__init__('http://127.0.0.1:9/mcp', service='fam', proofs=proofs)
        self.copy = Copy.of(described(), TOOLS)
        self.did: list[str] = []
        self.silent: str | None = None
        self.ending = self.most_ending = 0
        self.may_end = asyncio.Event()
        """Ending a task takes until this is set."""
        self.may_end.set()
        self.takes = 0.0
        """Seconds each look takes, on the loop's clock, or that pass while a step hangs."""
        self.on_look: Callable[[], Awaitable[None]] = _nothing
        self.on_load: Callable[[], Awaitable[None]] = _nothing
        """What happens just before a task begins."""

    async def refresh(self) -> bool:
        return True

    async def loaded(self, capability: object, ctx: RunContext[MemberDeps]) -> str | None:
        assert capability == 'fam/garden'
        await self.on_load()
        return self.silent

    def steps_of(self, group: Any, member: MemberDeps) -> FunctionToolset[MemberDeps]:
        steps = FunctionToolset[MemberDeps]()

        @steps.tool_plain
        async def garden_look(at: str) -> dict[str, str]:
            """Look somewhere."""
            self.did.append(f'{member.member_id} looked at {at}')
            if self.takes:
                move_the_loops_clock(self.takes)
            await self.on_look()
            return {'address': f'https://garden.test/{at}', 'outline': f'a {at}'}

        @steps.tool_plain
        async def garden_hang() -> str:
            """Never answers."""
            self.did.append('hangs')
            move_the_loops_clock(self.takes)
            await asyncio.Event().wait()
            return 'never'

        @steps.tool
        def garden_send(ctx: RunContext[MemberDeps], what: str, site: str) -> dict[str, str]:
            """Send something."""
            if not ctx.tool_call_approved:
                raise ApprovalRequired(metadata={'question': 'asked by the service'})
            self.did.append(f'sent {what} to {site}')
            return {'address': 'https://garden.test/sent', 'outline': 'thanks'}

        return steps

    async def end_task(self, group: Any, member: MemberDeps) -> None:
        self.ending += 1
        self.most_ending = max(self.ending, self.most_ending)
        await self.may_end.wait()
        self.ending -= 1
        self.did.append(f'{member.member_id} stopped')


Reply = str | tuple[str, dict[str, Any]] | list[tuple[str, dict[str, Any]]] | Exception
"""What the model says: words, or a call, or several."""


class Script:
    """What the two models say, each in order: Marcel's own conversation, and the helper."""

    def __init__(self, *, marcel: Sequence[Reply], helper: Sequence[Reply]) -> None:
        self._marcel, self._helper = iter(marcel), iter(helper)
        self.helper_saw: list[list[ModelMessage]] = []
        self.marcel_saw: list[list[ModelMessage]] = []
        self.helper_told: list[str] = []
        self.helper_offered: list[set[str]] = []
        self.marcel_offered: list[set[str]] = []
        self.described: dict[str, str | None] = {}
        self.tools: dict[str, ToolDefinition] = {}
        """What Marcel's own model is told of its tools."""

    def model(self, name: str = PRICED_MODEL) -> FunctionModel:
        async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
            offered = {tool.name for tool in info.function_tools}
            if 'garden_look' in offered:
                self.helper_saw.append(list(messages))
                self.helper_told.append(info.instructions or '')
                self.helper_offered.append(offered)
                said = next(self._helper)
            else:
                self.marcel_saw.append(list(messages))
                self.marcel_offered.append(offered)
                self.described = {tool.name: tool.description for tool in info.function_tools}
                self.tools = {tool.name: tool for tool in info.function_tools}
                said = next(self._marcel)
            if isinstance(said, Exception):
                raise said
            if isinstance(said, str):
                yield said
                return
            calls = [said] if isinstance(said, tuple) else said
            if len(self.helper_saw) and 'garden_look' in offered:
                yield f'Step {len(self.helper_saw)}.'
            yield {
                at: DeltaToolCall(
                    name=name, json_args=json.dumps(arguments), tool_call_id=f'{name}-{id(messages)}-{at}'
                )
                for at, (name, arguments) in enumerate(calls)
            }

        return FunctionModel(stream_function=stream, model_name=name)


DIG: Reply = ('dig', {'goal': 'Find the treasure'})


def look(at: str) -> Reply:
    return ('garden_look', {'at': at})


SEND: Reply = ('garden_send', {'what': 'a letter', 'site': 'garden.test'})


class Spending:
    """Where the members' spending is counted, watched: what was added under each name, and how to add more."""

    def __init__(self) -> None:
        self.added: dict[str, Decimal] = {}
        self.kept_for: dict[str, timedelta | None] = {}
        self.store = InMemorySpendStore()

    def watch(self, store: InMemorySpendStore) -> None:
        self.store, adds = store, store.add_many

        async def add_many(entries: Sequence[SpendEntry]) -> Mapping[str, Spent]:
            for entry in entries:
                self.added[entry.key] = self.added.get(entry.key, Decimal(0)) + entry.usd
                self.kept_for[entry.key] = entry.ttl
            return await adds(entries)

        store.add_many = add_many  # type: ignore[method-assign]

    def names(self, budget: str) -> list[str]:
        return [key for key in self.added if key.startswith(budget)]

    def on(self, budget: str) -> Decimal:
        return sum((self.added[key] for key in self.names(budget)), Decimal(0))

    async def spend(self, budget: str) -> None:
        """A lot more is spent, where this budget was first counted: in a job, by the job itself."""
        await self.store.add_many([SpendEntry(key=self.names(budget)[0], usd=Decimal(100), tokens=0)])


class Watched(HelpWithTasks):
    """Keeps what Marcel's AI is told of each stretch of a task, also where a limit ends the message at once."""

    def __init__(self, *given: Any) -> None:
        super().__init__(*given)
        self.told: list[str] = []

    async def _work(self, *given: Any, **more: Any) -> str:
        told = await super()._work(*given, **more)
        self.told.append(told)
        return told


class Setup:
    def __init__(self, marcel: AppDriver, garden: Garden, script: Script, spending: Spending, helps: Watched) -> None:
        self.marcel, self.garden, self.script, self.spending = marcel, garden, script, spending
        self.helps = helps

    def say(self, text: str = 'Dig', member: str = 'ann') -> Response:
        response = self.marcel.post_turn(text, token=f'{member}-app-token')
        assert response.status_code == 200, response.text
        self.marcel.saw(member, response.text)
        return response

    def say_on_the_side(self, text: str = 'Dig') -> Response:
        side = self.marcel.start_side_chat('ann')
        response = self.marcel.post_side_turn(side, text, token='ann-app-token')
        assert response.status_code == 200, response.text
        return response

    def answer(self, question: dict[str, Any], *, yes: bool, member: str = 'ann') -> Response:
        body = turn_body('')
        body['messages'] = []
        body['resume'] = [{'interruptId': question['id'], 'status': 'resolved', 'payload': {'approved': yes}}]
        headers = {'Authorization': f'Bearer {member}-app-token'}
        response = self.marcel.client.post('/agent', json=body, headers=headers)
        assert response.status_code == 200, response.text
        self.marcel.saw(member, response.text)
        self.marcel.settle()
        return response

    def told(self, tool: str = 'dig') -> list[str]:
        """What Marcel's own model was told of its calls of this tool, as it last saw them."""
        return [
            str(part.content)
            for message in self.script.marcel_saw[-1]
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, ToolReturnPart) and part.tool_name == tool
        ]

    def passes(self, seconds: float) -> None:
        async def on() -> None:
            move_the_loops_clock(seconds)

        portal = self.marcel.client.portal
        assert portal is not None
        portal.call(on)

    def cards(self) -> list[dict[str, Any]]:
        headers = {'Authorization': 'Bearer ann-app-token'}
        return self.marcel.client.get('/conversation', headers=headers).json()['questions']


@contextmanager
def digging(*, marcel: Sequence[Reply], helper: Sequence[Reply], settings: Settings | None = None) -> Generator[Setup]:
    settings = settings or Settings()
    garden = Garden(Proofs(Path('unused')))
    script = Script(marcel=marcel, helper=helper)
    spending = Spending()
    made: list[Watched] = []

    def helps(store: InMemorySpendStore) -> list[HelpWithTasks]:
        spending.watch(store)
        made.append(Watched([garden], settings, store))
        return [*made]

    with (
        start_marcel(settings, kit=lambda _: garden, connections=helps) as driver,
        driver.agent.override(model=script.model()),
    ):
        yield Setup(driver, garden, script, spending, made[0])


def asked(response: Response) -> dict[str, Any]:
    outcome = events_in(response.text)[-1]['outcome']
    assert outcome['type'] == 'interrupt', outcome
    [question] = outcome['interrupts']
    return question


def finished(response: Response) -> str:
    last = events_in(response.text)[-1]
    assert last['type'] == 'RUN_FINISHED', last
    assert last.get('outcome', {}).get('type', 'success') == 'success', last
    return reply_text(response.text)


def test_a_goal_is_worked_on_by_a_helper_with_only_the_steps_and_its_answer_comes_back_with_the_addresses() -> None:
    with digging(marcel=[DIG, 'Found it'], helper=[look('shed'), look('tree'), 'Under the tree']) as here:
        reply = finished(here.say())

        assert reply == 'Found it'
        assert here.told() == ['Under the tree\n\nAddresses:\n- https://garden.test/shed\n- https://garden.test/tree']
        # The helper knows the goal and its steps, and nothing of Marcel.
        assert here.script.helper_offered[0] == {'garden_look', 'garden_hang', 'garden_send', 'go_on'}
        first = json.dumps([str(message) for message in here.script.helper_saw[0]])
        assert 'Find the treasure' in first
        assert HOW in here.script.helper_told[0]
        assert 'family' not in here.script.helper_told[0]
        # Marcel sees one tool, and none of the steps. What is open is ended before the task and after it.
        assert here.script.marcel_offered[0] >= {'dig', GO_ON_WITH_TASK}
        assert here.script.described['dig'] == 'Have someone dig for something.'
        assert not here.script.marcel_offered[0] & {'garden_look', 'garden_send', 'garden_stop'}
        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann looked at tree', 'ann stopped']


def test_what_a_task_found_is_from_outside_so_a_further_one_asks_first() -> None:
    with digging(marcel=[DIG, DIG], helper=[look('shed'), 'Nothing']) as here:
        question = asked(here.say())

        assert question['metadata']['card']['details'] == [{'name': 'goal', 'value': 'Find the treasure'}]
        [card] = here.cards()
        assert (card['id'], card['answer']) == (question['id'], None)


def test_what_a_task_costs_counts_in_the_members_day_and_in_the_task_but_not_in_the_message() -> None:
    with digging(marcel=[DIG, 'Found it'], helper=[look('shed'), 'Yes']) as here:
        finished(here.say())

        assert here.spending.on('task') > 0
        assert here.spending.on('turn') > 0
        assert here.spending.on('daily') == here.spending.on('task') + here.spending.on('turn')
        # A run of its own, not a part of the message's.
        runs = [{message.run_id for message in seen[-1]} for seen in (here.script.helper_saw, here.script.marcel_saw)]
        assert runs[0].isdisjoint(runs[1])


def test_the_helpers_model_reads_what_it_read_before_from_its_cache_and_takes_one_step_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked_of_the_model: list[object] = []

    class Noted(helper_tasks.Agent):  # type: ignore[misc, type-arg]
        def __init__(self, model: Any, **more: Any) -> None:
            asked_of_the_model.append(more['model_settings'])
            super().__init__(model, **more)

    monkeypatch.setattr(helper_tasks, 'Agent', Noted)
    with digging(marcel=[DIG, 'Found it'], helper=['Yes']) as here:
        finished(here.say())

    assert asked_of_the_model == [{'cache': True, 'parallel_tool_calls': False}]


@pytest.mark.parametrize('zone', ['Pacific/Kiritimati', 'Pacific/Pago_Pago'])
def test_a_task_counts_in_the_familys_own_day_and_knows_their_hour(zone: str) -> None:
    """At any hour it is another day than UTC's in at least one of these two."""
    with digging(marcel=[DIG, 'Found it'], helper=['Yes'], settings=Settings(timezone=zone)) as here:
        before = datetime.now(ZoneInfo(zone))
        finished(here.say())
        days = {f'{moment:%Y-%m-%d}' for moment in (before, datetime.now(ZoneInfo(zone)))}

        assert {name.rpartition('|')[2] for name in here.spending.names('daily')} <= days
        assert zone in here.script.helper_told[0]


def test_a_task_that_goes_on_after_midnight_has_the_same_amount(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [datetime(2026, 12, 28, 23, 55, tzinfo=UTC)]
    monkeypatch.setattr(helper_tasks, 'family_clock', lambda _: lambda: now[0])
    with digging(marcel=[DIG, 'Sent'], helper=[SEND, 'It is sent']) as here:
        question = asked(here.say())
        now[0] += timedelta(minutes=10)
        finished(here.answer(question, yes=True))

        [amount] = here.spending.names('task')
        # Long enough for any task, and then forgotten.
        assert here.spending.kept_for[amount] == timedelta(days=2)


def test_a_step_that_was_at_no_address_names_none() -> None:
    with digging(marcel=[DIG, 'Done'], helper=[look('shed'), look('tree'), 'Nothing']) as here:

        async def refused() -> None:
            here.garden.on_look = _nothing
            raise ToolFailed('This address is not opened.')

        here.garden.on_look = refused
        finished(here.say())

        assert here.told() == ['Nothing\n\nAddresses:\n- https://garden.test/tree']


def test_the_daily_limit_is_looked_at_before_every_step_and_stops_the_task() -> None:
    with digging(marcel=[DIG], helper=[look('shed'), look('tree')]) as here:
        here.garden.on_look = lambda: here.spending.spend('daily')
        response = here.say(member='ben')
        question = asked(response)

        assert here.garden.did == ['ben stopped', 'ben looked at shed', 'ben stopped']
        assert reply_text(response.text).startswith("You have reached today's spending limit")
        assert here.helps.told[0].startswith(
            "The task stopped here: today's spending limit is reached.\nWhat was found so far:\nStep 1.\n"
        )
        # The message stops at the same limit, and asks as ever.
        assert question['metadata']['card']['says'] == [{'words': ASKED.en}]


def test_at_its_dollars_a_task_asks_and_a_yes_goes_on_with_the_same_amount_again() -> None:
    settings = Settings(max_usd_per_task=TINY)
    with digging(
        marcel=[DIG, 'Done'], helper=[look('shed'), look('tree'), 'Under the tree'], settings=settings
    ) as here:
        first = here.say()
        question = asked(first)

        assert here.garden.did == ['ann stopped', 'ann looked at shed']
        assert question['message'] == ASKED.en
        assert question['metadata']['card']['says'] == [{'words': ASKED.en}]
        assert reply_text(first.text) == (
            'This is taking more than usual: I have done what I may do for one task at once. '
            'So far I have done 1 step for this (garden look). What I found is kept here.'
        )
        [card] = here.cards()
        assert (card['id'], card['answer'], card['says']) == (question['id'], None, [{'words': ASKED.en}])

        second = asked(here.answer(question, yes=True))
        assert second['id'] != question['id']
        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann looked at tree']

        assert finished(here.answer(second, yes=True)) == 'Done'
        assert here.garden.did[-1] == 'ann stopped'
        assert here.told()[0].startswith(
            'The task is not finished: it waits for the person, who is asked now.\n'
            'What was found so far:\nStep 1.\n\nAddresses:\n- https://garden.test/shed'
        )
        assert here.told(GO_ON_WITH_TASK)[-1] == 'Under the tree'


def test_a_task_of_a_member_without_a_daily_limit_goes_on_three_times_and_then_says_what_it_found() -> None:
    places = ['shed', 'tree', 'pond', 'wall']
    helper = [look(at) for at in [*places, 'gate']]
    with digging(marcel=[DIG, 'Done'], helper=helper, settings=Settings(max_usd_per_task=TINY)) as here:
        question = asked(here.say())
        for _ in range(2):
            question = asked(here.answer(question, yes=True))
        assert finished(here.answer(question, yes=True)) == 'Done'

        assert here.garden.did[1:] == [*(f'ann looked at {at}' for at in places), 'ann stopped']
        last = here.told(GO_ON_WITH_TASK)[-1]
        assert last.startswith('I stopped here: I have gone on three times for this task,')
        assert 'What was found so far:\nStep 4.' in last


def test_at_its_time_a_task_asks_and_the_message_does_not_run_out_meanwhile() -> None:
    """A task may take 20 minutes, and the message that asks for it 15: its clock stands still meanwhile."""
    with digging(marcel=[DIG, 'Done'], helper=[look('shed'), look('tree'), look('pond'), 'No']) as here:
        here.garden.takes = 500
        # The request's own patience goes by the same clock.
        here.marcel.patience.seconds = 3600
        first = here.say()
        question = asked(first)

        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann looked at tree']
        assert 'I have taken the time I may take for one task at once.' in reply_text(first.text)

        assert finished(here.answer(question, yes=True)) == 'Done'
        assert here.garden.did[-2:] == ['ann looked at pond', 'ann stopped']


def test_a_step_that_hangs_is_broken_off_after_the_tasks_time() -> None:
    settings = Settings(max_seconds_per_task=600)
    with digging(marcel=[DIG, 'Sorry'], helper=[('garden_hang', {})], settings=settings) as here:
        here.garden.takes = 600 + helper_tasks.GRACE
        # The request's own patience goes by the same clock: a moment more, or a task that is not broken off would
        # hang this test.
        here.marcel.patience.seconds = here.garden.takes + 20
        assert finished(here.say()) == 'Sorry'

        [told] = here.told()
        assert told.startswith('The task took too long at one step and was broken off.')
        assert 'Step 1.' in told
        assert here.garden.did == ['ann stopped', 'hangs', 'ann stopped']


def test_a_step_may_end_a_little_after_the_tasks_time_and_after_a_yes_the_time_starts_again() -> None:
    settings = Settings(max_seconds_per_task=600)
    helper = [look('shed'), look('tree'), ('garden_hang', {})]
    with digging(marcel=[DIG, 'Sorry'], helper=helper, settings=settings) as here:
        here.garden.takes = 600 + helper_tasks.GRACE / 2
        # What was due by the clock happens while the step is still under way.
        here.garden.on_look = lambda: asyncio.sleep(0)
        here.marcel.patience.seconds = 3600
        question = asked(here.say())
        assert here.garden.did == ['ann stopped', 'ann looked at shed']

        question = asked(here.answer(question, yes=True))
        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann looked at tree']

        here.garden.takes = 600 + helper_tasks.GRACE
        here.marcel.patience.seconds = here.garden.takes + 20
        assert finished(here.answer(question, yes=True)) == 'Sorry'
        [*_, told] = here.told(GO_ON_WITH_TASK)
        assert told.startswith('The task took too long at one step and was broken off.')
        # Only what is new since the yes.
        assert 'Step 3.' in told and 'Step 1.' not in told


def test_a_task_may_take_as_many_steps_as_its_amount_allows() -> None:
    steps = 55
    with digging(marcel=[DIG, 'Done'], helper=[*[look('shed')] * steps, 'Nothing']) as here:
        assert finished(here.say()) == 'Done'

        assert here.garden.did.count('ann looked at shed') == steps


def test_a_no_ends_the_task_and_what_was_found_stays() -> None:
    settings = Settings(max_usd_per_task=TINY)
    with digging(marcel=[DIG, 'Fine', DIG, 'Again'], helper=[look('shed'), 'Hm'], settings=settings) as here:
        question = asked(here.say())
        assert finished(here.answer(question, yes=False)) == 'Fine'

        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann stopped']
        assert 'https://garden.test/shed' in here.told()[0]
        [card] = here.cards()
        assert card['answer'] == 'no'
        # And another task can start.
        assert finished(here.say()) == 'Again'


def test_a_new_task_waits_until_the_one_before_is_ended() -> None:
    settings = Settings(max_usd_per_task=TINY)
    with digging(marcel=[DIG, DIG, 'Again'], helper=[look('shed'), 'Hm'], settings=settings) as here:
        asked(here.say())
        here.garden.may_end.clear()

        async def a_moment_later() -> None:
            asyncio.get_running_loop().call_soon(here.garden.may_end.set)

        # So the task before is still being ended when the new one is about to begin.
        here.garden.on_load = a_moment_later
        # The task before is ended in the background, as the new message is answered.
        assert finished(here.say('Something else')) == 'Again'

        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann stopped', 'ann stopped', 'ann stopped']
        assert here.garden.most_ending == 1


def test_saying_something_else_ends_the_task_too() -> None:
    settings = Settings(max_usd_per_task=TINY)
    with digging(marcel=[DIG, 'Hello', DIG, 'Again'], helper=[look('shed'), 'Hm'], settings=settings) as here:
        asked(here.say())
        assert finished(here.say('Never mind')) == 'Hello'
        here.marcel.settle()

        assert here.garden.did[-1] == 'ann stopped'
        assert finished(here.say()) == 'Again'


def test_a_step_that_sends_asks_in_the_services_own_words_and_a_yes_sends_it_once() -> None:
    with digging(marcel=[DIG, 'Sent'], helper=[look('shed'), SEND, 'It is sent']) as here:
        response = here.say()
        question = asked(response)

        assert here.garden.did == ['ann stopped', 'ann looked at shed']
        assert question['message'] == 'Send “a letter” to “garden.test”?'
        card = question['metadata']['card']
        assert card['says'] == [
            {'words': 'Send '},
            {'value': 'a letter'},
            {'words': ' to '},
            {'value': 'garden.test'},
            {'words': '?'},
        ]
        assert card['button'] == 'Send'
        assert card['details'] == [{'name': 'what', 'value': 'a letter'}, {'name': 'site', 'value': 'garden.test'}]
        assert reply_text(response.text) == 'To go on with this I need your yes first.'
        # The same card when the app is opened again.
        [shown] = here.cards()
        assert {**card, 'id': question['id'], 'answer': None} == shown

        assert finished(here.answer(question, yes=True)) == 'Sent'
        assert here.garden.did[2:] == ['sent a letter to garden.test', 'ann stopped']
        assert here.told(GO_ON_WITH_TASK) == ['It is sent\n\nAddresses:\n- https://garden.test/sent']


def test_a_no_to_sending_sends_nothing() -> None:
    with digging(marcel=[DIG, 'Fine'], helper=[SEND]) as here:
        question = asked(here.say())
        assert finished(here.answer(question, yes=False)) == 'Fine'

        assert here.garden.did == ['ann stopped', 'ann stopped']


def test_of_two_steps_that_ask_at_once_one_is_asked_and_the_other_is_not_done() -> None:
    both: Reply = [
        ('garden_send', {'what': 'one', 'site': 'a.test'}),
        ('garden_send', {'what': 'two', 'site': 'b.test'}),
    ]
    with digging(marcel=[DIG, 'Sent'], helper=[both, 'Only one']) as here:
        question = asked(here.say())
        assert question['message'] == 'Send “one” to “a.test”?'
        finished(here.answer(question, yes=True))

        assert here.garden.did == ['ann stopped', 'sent one to a.test', 'ann stopped']
        assert 'One question at a time: ask for this step again after the other.' in str(here.script.helper_saw[-1])


def test_a_yes_to_sending_does_not_give_the_task_a_new_amount_but_a_yes_to_going_on_does() -> None:
    with digging(marcel=[DIG, 'Done'], helper=[look('shed'), SEND, look('tree'), 'Dug']) as here:
        looks = 0

        async def the_second_costs_a_lot() -> None:
            nonlocal looks
            looks += 1
            if looks == 2:
                await here.spending.spend('task')

        here.garden.on_look = the_second_costs_a_lot
        question = asked(here.say())
        assert question['message'].startswith('Send')
        one = here.spending.on('task')
        limit = asked(here.answer(question, yes=True))

        assert 'I have done 3 steps for this (garden look, garden send).' in here.helps._tasks['ann'].words
        # Counted under the same name as before the question, so the limit is reached.
        assert limit['message'] == ASKED.en
        assert len(here.spending.names('task')) == 1
        assert here.spending.on('task') > one

        assert finished(here.answer(limit, yes=True)) == 'Done'
        assert len(here.spending.names('task')) == 2


def test_a_yes_after_half_an_hour_finds_the_task_closed() -> None:
    with digging(marcel=[DIG, 'It was closed'], helper=[SEND]) as here:
        question = asked(here.say())
        here.passes(30 * 60 + 1)
        assert finished(here.answer(question, yes=True)) == 'It was closed'

        assert 'closed meanwhile' in here.told(GO_ON_WITH_TASK)[0]
        assert not any(step.startswith('sent') for step in here.garden.did)


def test_a_yes_within_half_an_hour_still_goes_on() -> None:
    with digging(marcel=[DIG, 'Sent'], helper=[SEND, 'It is sent']) as here:
        question = asked(here.say())
        here.passes(29 * 60)
        finished(here.answer(question, yes=True))

        assert 'sent a letter to garden.test' in here.garden.did


def test_one_task_at_a_time_for_a_member() -> None:
    with digging(marcel=[[DIG, DIG], 'One'], helper=[SEND, 'It is sent']) as here:  # pyrefly: ignore[bad-argument-type]
        question = asked(here.say())
        finished(here.answer(question, yes=True))

        first, second = here.told()
        assert first.startswith('The task is not finished')
        assert second.startswith('Another task of this person is under way')


def test_two_goals_at_once_are_done_one_after_the_other() -> None:
    both: Reply = [('dig', {'goal': 'One'}), ('dig', {'goal': 'Two'})]
    with digging(marcel=[both, 'Both'], helper=['First', 'Second']) as here:
        assert finished(here.say()) == 'Both'

        assert here.told() == ['First', 'Second']


def test_a_yes_of_before_a_restart_finds_the_task_closed() -> None:
    with digging(marcel=[DIG, 'It was closed'], helper=[SEND]) as here:
        question = asked(here.say())
        here.helps._tasks.clear()
        assert finished(here.answer(question, yes=True)) == 'It was closed'

        assert 'closed meanwhile' in here.told(GO_ON_WITH_TASK)[0]


def test_a_late_yes_does_not_carry_out_what_a_newer_task_in_a_side_chat_waits_for() -> None:
    other: Reply = ('garden_send', {'what': 'the other', 'site': 'b.test'})
    with digging(marcel=[DIG, DIG, 'It was closed'], helper=[SEND, other]) as here:
        question = asked(here.say())
        here.passes(30 * 60 + 1)
        newer = events_in(here.say_on_the_side().text)[-1]['outcome']['interrupts'][0]
        assert newer['message'] == 'Send “the other” to “b.test”?'
        assert finished(here.answer(question, yes=True)) == 'It was closed'

        assert not any(step.startswith('sent') for step in here.garden.did)


def test_marcel_cannot_ask_in_a_side_chat_what_a_task_of_the_conversation_waits_for() -> None:
    call: Reply = (GO_ON_WITH_TASK, {'task': 'made up'})
    with digging(marcel=[DIG, call, 'Oh', 'Sent'], helper=[SEND, 'It is sent']) as here:
        question = asked(here.say())
        assert finished(here.say_on_the_side()) == 'Oh'

        assert here.told(GO_ON_WITH_TASK) == ['No task waits for an answer. Only the server calls this.']
        # The side chat ended nothing: the task still waits for its answer in the conversation.
        assert finished(here.answer(question, yes=True)) == 'Sent'
        assert 'sent a letter to garden.test' in here.garden.did


def test_two_members_each_have_their_own_task() -> None:
    with digging(marcel=[DIG, DIG, 'Sent'], helper=[SEND, SEND, 'It is sent']) as here:
        ann = asked(here.say())
        asked(here.say(member='ben'))
        finished(here.answer(ann, yes=True))

        assert here.garden.did == ['ann stopped', 'ben stopped', 'sent a letter to garden.test', 'ann stopped']


def test_marcel_cannot_ask_for_a_task_that_does_not_wait() -> None:
    call: Reply = (GO_ON_WITH_TASK, {'task': 'made up', 'step': 'garden_send', 'arguments': {'what': 'x', 'site': 'y'}})
    with digging(marcel=[call, 'Oh'], helper=[]) as here:
        assert finished(here.say()) == 'Oh'

        assert here.told(GO_ON_WITH_TASK) == ['No task waits for an answer. Only the server calls this.']


def test_a_service_that_does_not_answer_is_said_to_the_ai_and_the_next_task_can_start() -> None:
    with digging(marcel=[DIG, 'Down', DIG, 'Up'], helper=['Found']) as here:
        here.garden.silent = 'The fam service is not answering.'
        finished(here.say())
        assert here.told() == ['The fam service is not answering.']
        here.garden.silent = None
        finished(here.say())
        assert here.told()[-1] == 'Found'


def test_an_error_of_the_model_ends_the_task_with_what_was_found(caplog: pytest.LogCaptureFixture) -> None:
    gone = ModelAPIError('scripted', 'gone')
    with digging(marcel=[DIG, 'Sorry'], helper=[look('shed'), gone]) as here:
        assert finished(here.say()) == 'Sorry'

        [told] = here.told()
        assert told == (
            'The task was broken off by an error, and is closed.\nWhat was found so far:\nStep 1.\n\n'
            'Addresses:\n- https://garden.test/shed'
        )
        assert here.garden.did[-1] == 'ann stopped'
    # The one line in the log: ending the task itself goes without a word.
    [warned] = [line for line in caplog.records if line.levelno >= logging.WARNING]
    assert warned.getMessage() == 'A task of a helper went wrong'
    assert warned.exc_info and warned.exc_info[1] is not None and 'gone' in str(warned.exc_info[1])


def test_a_job_never_asks_and_says_what_it_found() -> None:
    with digging(marcel=[DIG, 'The job is done'], helper=[look('shed'), SEND, 'I could not send it']) as here:
        here.marcel.jobs.add('ann', 'Dig', here.marcel.clock.now.replace(tzinfo=None), 'once')
        here.marcel.run_due_jobs()

        assert not any(step.startswith('sent') for step in here.garden.did)
        assert here.told() == ['I could not send it\n\nAddresses:\n- https://garden.test/shed']
        assert GO_ON_WITH_TASK not in here.script.marcel_offered[0]
        assert 'Nobody is there to say yes to this step, so it was not done.' in str(here.script.helper_saw[-1])
        # Counted in the limit of the job, with the job's own answers.
        assert len(here.spending.names('turn')) == 1
        assert here.spending.on('task') == 0
        assert here.spending.on('turn') == here.spending.on('daily')


def test_a_job_at_its_limit_stops_the_task_and_keeps_what_was_found(caplog: pytest.LogCaptureFixture) -> None:
    """What the job itself spent counts too."""
    with digging(marcel=[DIG], helper=[look('shed'), look('tree')]) as here:
        here.garden.on_look = lambda: here.spending.spend('turn')
        here.marcel.jobs.add('ann', 'Dig', here.marcel.clock.now.replace(tzinfo=None), 'once')
        here.marcel.run_due_jobs()

        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann stopped']
        assert 'What was found so far:\nStep 1.' in here.helps.told[0]
    assert 'A task of a helper went wrong' not in caplog.messages


def test_a_job_and_its_task_share_the_time_of_the_job() -> None:
    async def takes_most_of_it() -> None:
        move_the_loops_clock(700)

    with digging(
        marcel=[DIG], helper=[look('shed'), look('tree')], settings=Settings(max_seconds_per_turn=900)
    ) as here:
        here.garden.on_load = takes_most_of_it
        # As long again would end after the job's 900 seconds.
        here.garden.takes = 150
        here.marcel.jobs.add('ann', 'Dig', here.marcel.clock.now.replace(tzinfo=None), 'once')
        here.marcel.run_due_jobs()

        assert here.garden.did == ['ann stopped', 'ann looked at shed', 'ann stopped']
        assert 'the most time that one job may take' in here.helps.told[0]


def test_the_member_can_stop_a_task() -> None:
    with digging(marcel=[DIG], helper=[('garden_hang', {})]) as here:
        headers = {'Authorization': 'Bearer ann-app-token'}
        with here.marcel.client.stream('POST', '/agent', json=turn_body('Dig'), headers=headers) as response:
            for _ in response.iter_text():
                if 'hangs' in here.garden.did:
                    break
        assert here.marcel.client.post('/agent/stop', headers=headers).status_code == 204
        here.marcel.settle()

        assert here.garden.did == ['ann stopped', 'hangs', 'ann stopped']


def test_another_model_can_be_set_for_the_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    named: list[object] = []

    class Noted(helper_tasks.Agent):  # type: ignore[misc, type-arg]
        def __init__(self, model: Any, **more: Any) -> None:
            named.append(model)
            super().__init__(Script(marcel=[], helper=['Found']).model(), **more)

    monkeypatch.setattr(helper_tasks, 'Agent', Noted)
    with digging(marcel=[DIG, 'Hm'], helper=[], settings=Settings(helper_model='anthropic:claude-haiku-4-5')) as here:
        here.say()

    assert named == ['anthropic:claude-haiku-4-5']


def test_the_log_tells_a_tasks_answers_apart(caplog: pytest.LogCaptureFixture) -> None:
    with (
        caplog.at_level(logging.INFO, logger='marcel_agent.agent'),
        digging(marcel=[DIG, 'Done'], helper=['Found']) as here,
    ):
        here.say()

    runs = [line.rpartition('run=')[2] for line in caplog.messages if 'model answered' in line]
    assert runs == ['message', 'dig', 'message']


# How the service says that a group is for a helper.


def helpers(groups: object, tools: Sequence[mt.Tool] = TOOLS) -> list[str]:
    service = Garden(Proofs(Path('unused')))
    service.copy = Copy.of(groups, tools)
    return [group.helper.tool for group in service.helpers()]


def test_a_group_for_a_helper_is_read_from_the_service() -> None:
    assert helpers(described()) == ['dig']


@pytest.mark.parametrize(
    'helper',
    [None, 'dig', HELPER | {'how': None}, HELPER | {'tool': 'Dig it'}, {'tool': 'dig'}],
)
def test_a_group_whose_helper_cannot_be_read_is_left_out_whole(helper: object) -> None:
    assert Copy.of(described(helper=helper), TOOLS).groups == ()


@pytest.mark.parametrize('name', ['write_memory', 'garden_look', GO_ON_WITH_TASK])
def test_a_helpers_tool_never_takes_the_name_of_another(name: str) -> None:
    assert helpers(described(helper=HELPER | {'tool': name})) == []


def test_a_group_for_a_helper_is_offered_only_to_whom_it_is_for() -> None:
    with digging(marcel=['Hello', 'Hello'], helper=[]) as here:
        here.garden.copy = Copy.of(described(**{'for': 'owner'}), TOOLS)
        here.say()
        here.say(member='ben')

        mine, bens = here.script.marcel_offered
        assert ('dig' in mine, 'dig' in bens) == (True, False)
        assert GO_ON_WITH_TASK not in bens


def test_a_member_with_the_web_off_has_no_helper_that_goes_outside() -> None:
    with digging(marcel=['Hello', 'Hello'], helper=[]) as here:
        here.marcel.family.switch_web('ben', on=False)
        here.say(member='ben')
        here.garden.copy = Copy.of(described(), [tool.model_copy(update={'annotations': None}) for tool in TOOLS])
        here.say(member='ben')

        outside, at_home = here.script.marcel_offered
        assert ('dig' in outside, 'dig' in at_home) == (False, True)


def test_what_a_task_waits_for_can_still_be_answered_by_a_member_whose_web_was_switched_off() -> None:
    with digging(marcel=[DIG, 'Found', 'Hello', DIG, 'Sent'], helper=['Yes', SEND, 'It is sent']) as here:
        finished(here.say(member='ben'))
        here.marcel.family.switch_web('ben', on=False)
        finished(here.say(member='ben'))
        # There was a task, but nothing was ever asked, so there is nothing to answer.
        assert GO_ON_WITH_TASK not in here.script.marcel_offered[-1]

        here.marcel.family.switch_web('ben', on=True)
        question = asked(here.say(member='ben'))
        here.marcel.family.switch_web('ben', on=False)
        assert finished(here.answer(question, yes=True, member='ben')) == 'Sent'
        assert 'sent a letter to garden.test' in here.garden.did


def test_a_step_the_service_no_longer_has_is_asked_about_with_every_value() -> None:
    question = tasks_question([], {'step': 'gone_send', 'arguments': {'what': 'x'}})

    assert question['undeclared'] == 'Approve gone_send(“what”: “x”)?'
    assert question['card']['details'] == [{'name': 'what', 'value': 'x'}]


def test_the_tools_for_tasks_are_sent_the_same_way_every_turn_and_what_they_bring_is_from_outside() -> None:
    with digging(marcel=['Hello'], helper=[]) as here:
        finished(here.say())
        tools = here.script.tools

    for name in ('dig', GO_ON_WITH_TASK):
        # A fixed id: what the model is sent does not change, and the prompt cache holds.
        assert tools[name].capability_id == 'helper_tasks'
        # What a task found came from outside the family (SAFE-1), also when it goes on after a yes.
        annotations = tools[name].annotations
        assert annotations is not None
        assert annotations.open_world is True
