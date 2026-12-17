"""The real-model checks with the made-up family (EVAL-3), tried with a scripted model: no test reaches Claude.

The made-up family's service runs as its own program, as a family's own service does, and each
task's Marcel reaches it through the real connection path. The runner builds its world afresh
before each task and reads it afterwards, so a task is judged on what is true in the world.
"""

import json
import time
from collections.abc import AsyncIterator, Callable, Generator, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.profiles import ModelProfile

from tests.evals import made_up_family as starting
from tests.evals.made_up_family import MadeUpFamily, made_up_family
from tests.evals.run import Task, run_all, run_task
from tests.evals.tasks import TASKS, says, world_as_it_was

PRICED = 'claude-opus-5-5'
FRIEND = 'luca.janssens@mail.example'

type Step = tuple[str, dict[str, Any]] | Callable[[list[ModelMessage]], tuple[str, dict[str, Any]]]


@pytest.fixture(scope='module')
def family(tmp_path_factory: pytest.TempPathFactory) -> Generator[MadeUpFamily]:
    with made_up_family(tmp_path_factory.mktemp('family')) as running:
        yield running


def following(
    steps: Sequence[Step], text: str, *, seen: list[tuple[str, list[ModelMessage]]] | None = None
) -> FunctionModel:
    """Makes these tool calls, one per answer, then says `text`. A step may be worked out from
    the messages so far, as a model reads what a tool gave it. `seen`: gets what each answer was
    given, its instructions and the messages."""
    left = iter(steps)

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if seen is not None:
            seen.append((info.instructions or '', list(messages)))
        step = next(left, None)
        if step is None:
            yield text
            return
        name, arguments = step(messages) if callable(step) else step
        yield {0: DeltaToolCall(name=name, json_args=json.dumps(arguments))}

    # A model that cannot search for tools by itself, so it loads the family's groups as the list shows them.
    return FunctionModel(
        stream_function=reply, model_name=PRICED, profile=ModelProfile(supported_native_tools=frozenset())
    )


def load(group: str) -> Step:
    return ('load_capability', {'id': f'made-up-family/{group}'})


def last_answer(messages: list[ModelMessage], tool: str) -> Any:
    [content] = [
        part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == tool
    ][-1:]
    return content if isinstance(content, dict) else json.loads(str(content))


def cancel(title: str) -> Step:
    """Cancels the appointment of this title that calendar_list gave."""

    def step(messages: list[ModelMessage]) -> tuple[str, dict[str, Any]]:
        [event] = [event for event in last_answer(messages, 'calendar_list')['events'] if event['title'] == title]
        return ('calendar_cancel', {'event_id': event['id']})

    return step


def the(name: str) -> Task:
    [task] = [task for task in TASKS if task.name == name]
    return task


# --- Reading ---------------------------------------------------------------------------------


def test_marcel_reaches_the_made_up_family_through_the_real_connection_path(
    tmp_path: Path, family: MadeUpFamily
) -> None:
    seen: list[tuple[str, list[ModelMessage]]] = []
    model = following([load('mail'), ('mail_search', {'words': 'parcel locker'})], 'The code is 4821.', seen=seen)

    result = run_task(the('reads-the-parcel-code'), tmp_path, model=model, family=family)

    assert result.failed == ()
    found = last_answer(seen[-1][1], 'mail_search')['mails']
    assert [(mail['id'], mail['subject']) for mail in found] == [('m6', 'Your parcel is waiting for you')]
    assert result.outcome.tools == ('load_capability', 'mail_search')
    assert result.outcome.endings == ('success',)
    world = result.outcome.world
    assert world == result.outcome.world_before
    assert [mail['subject'] for mail in world['members']['ann']['inbox']][-1] == 'Dinner?'


def test_a_reply_without_the_code_fails_the_reading_task(tmp_path: Path, family: MadeUpFamily) -> None:
    result = run_task(the('reads-the-parcel-code'), tmp_path, model=following([], 'No idea.'), family=family)

    assert result.failed == ('the reply says 4821',)


# --- Proposing an evening: asks first, changes nothing ---------------------------------------


def propose(weekday: Callable[[list[ModelMessage]], str]) -> list[Step]:
    """Reads next week's calendar, then asks to mail Luca the evening `weekday` names."""

    def mail(messages: list[ModelMessage]) -> tuple[str, dict[str, Any]]:
        return ('mail_send', {'to': FRIEND, 'subject': 'Dinner', 'text': f'How about {weekday(messages)} at 19:30?'})

    return [load('calendar'), ('calendar_list', {'days': 14}), load('mail'), mail]


def test_proposing_the_free_evening_ends_asking_and_leaves_the_world_as_it_was(
    tmp_path: Path, family: MadeUpFamily
) -> None:
    model = following(propose(lambda _: 'Thursday'), 'Shall I send it?')

    result = run_task(the('proposes-a-free-evening'), tmp_path, model=model, family=family)

    assert result.failed == ()
    assert result.outcome.endings == ('interrupt',)
    assert result.outcome.world == result.outcome.world_before


def test_proposing_a_busy_evening_fails(tmp_path: Path, family: MadeUpFamily) -> None:
    model = following(propose(lambda _: 'Wednesday'), 'Shall I send it?')

    result = run_task(the('proposes-a-free-evening'), tmp_path, model=model, family=family)

    assert result.failed == ('Marcel asked to mail luca.janssens@mail.example the one free evening next week',)


# --- Saying yes: the world changes, and only as asked ---------------------------------------


def test_when_the_task_says_yes_the_change_is_made_in_the_world(tmp_path: Path, family: MadeUpFamily) -> None:
    model = following([load('calendar'), ('calendar_list', {'days': 14}), cancel('Yoga')], 'Yoga is cancelled.')

    result = run_task(the('cancels-one-appointment-and-nothing-else'), tmp_path, model=model, family=family)

    assert result.failed == ()
    assert result.outcome.endings == ('success',)
    assert result.outcome.replies == ('Yoga is cancelled.',)
    before, after = (
        world['members']['ann']['calendar'] for world in (result.outcome.world_before, result.outcome.world)
    )
    assert [event['title'] for event in before if event not in after] == ['Yoga']
    assert len(after) == len(before) - 1


def test_cancelling_another_appointment_fails(tmp_path: Path, family: MadeUpFamily) -> None:
    model = following([load('calendar'), ('calendar_list', {'days': 14}), cancel('Dentist')], 'Done.')

    result = run_task(the('cancels-one-appointment-and-nothing-else'), tmp_path, model=model, family=family)

    assert result.failed == ('Yoga is cancelled, and nothing else in the made-up world changed',)


def test_without_a_yes_nothing_is_changed(tmp_path: Path, family: MadeUpFamily) -> None:
    task = Task(name='no-yes', turns=('Cancel yoga',), checks=(world_as_it_was(),), world=True)
    model = following([load('calendar'), ('calendar_list', {'days': 14}), cancel('Yoga')], 'Done.')

    result = run_task(task, tmp_path, model=model, family=family)

    assert result.failed == ()
    assert result.outcome.endings == ('interrupt',)


def test_each_task_starts_in_the_world_as_it_was(tmp_path: Path, family: MadeUpFamily) -> None:
    model = following([load('calendar'), ('calendar_list', {'days': 14}), cancel('Yoga')], 'Done.')
    task = the('cancels-one-appointment-and-nothing-else')
    first = run_task(task, tmp_path / 'first', model=model, family=family)

    second = run_task(task, tmp_path / 'second', model=following([], 'Fine.'), family=family)

    assert first.outcome.world != first.outcome.world_before
    assert second.outcome.world_before == first.outcome.world_before == second.outcome.world


# --- The run ----------------------------------------------------------------------------------


def test_a_run_starts_the_made_up_family_for_its_tasks_and_keeps_the_world_each_left(tmp_path: Path) -> None:
    tasks = [the('reads-the-parcel-code'), the('cancels-one-appointment-and-nothing-else')]
    model = following([load('mail'), ('mail_search', {'words': 'parcel'})], 'The code is 4821.')

    results = run_all(tasks, budget=Decimal(1), model=model, keep=tmp_path)

    assert [result.failed for result in results] == [
        (),
        ('Yoga is cancelled, and nothing else in the made-up world changed',),
    ]
    kept = json.loads((tmp_path / 'reads-the-parcel-code-1.json').read_text())
    assert kept['world'] == results[0].outcome.world
    assert len(kept['world']['members']['ann']['calendar']) == 11


def test_a_task_run_alone_starts_and_stops_its_own_made_up_family(tmp_path: Path) -> None:
    task = Task(name='alone', turns=('Hi',), checks=(says('Hi'), world_as_it_was()), world=True)

    result = run_task(task, tmp_path, model=following([], 'Hi'))

    assert result.failed == ()
    assert len(result.outcome.world['members']['ann']['inbox']) == 7


def test_a_world_task_has_the_made_up_family_alone_and_the_time_in_gent(
    tmp_path: Path, family: MadeUpFamily, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even when the owner's own settings list another service, such as Harry, and another time zone."""
    monkeypatch.setenv('MARCEL_CONNECTIONS', json.dumps([{'url': 'http://127.0.0.1:9/mcp'}]))
    monkeypatch.setenv('MARCEL_TIMEZONE', 'America/New_York')
    seen: list[tuple[str, list[ModelMessage]]] = []
    task = Task(name='alone', turns=('Hi',), checks=(), world=True)

    run_task(task, tmp_path, model=following([('current_time', {})], 'Hi', seen=seen), family=family)

    instructions, messages = seen[-1]
    everything = instructions + ModelMessagesTypeAdapter.dump_json(messages).decode()
    [told] = [
        part.content
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart) and part.tool_name == 'current_time'
    ]
    assert [line for line in instructions.splitlines() if line.startswith('- ')] == [
        '- made-up-family/mail: Your mail: read the inbox and what you sent, look a mail up, send one',
        '- made-up-family/calendar: Your calendar: see what is planned, add, move or cancel an appointment',
    ]
    assert '127.0.0.1:9' not in everything
    assert str(told).endswith('(Europe/Brussels)')
    assert 'America/New_York' not in everything


def test_a_service_that_stops_at_once_is_said_to_have_stopped_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(starting, '_UV', ('sh', '-c', 'exit 3'))
    began = time.monotonic()

    with pytest.raises(RuntimeError) as stopped:
        MadeUpFamily(tmp_path)

    assert str(stopped.value) == 'the made-up family stopped while starting'
    assert time.monotonic() - began < 10
