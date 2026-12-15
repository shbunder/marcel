"""The runner of the real-model checks (EVAL-1), tried with a scripted model: no test reaches Claude."""

from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from tests.evals.run import Check, Outcome, Result, Task, main, report, run_all, run_task
from tests.evals.tasks import TASKS

PRICED = 'claude-opus-5-5'


def saying(text: str, *, name: str = PRICED) -> FunctionModel:
    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        yield text

    return FunctionModel(stream_function=reply, model_name=name)


def calling_then_saying(calls: list[tuple[str, str]], text: str) -> FunctionModel:
    """Makes these tool calls, one per step, then says `text`."""
    steps: Iterator[tuple[str, str]] = iter(calls)

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        step = next(steps, None)
        if step is None:
            yield text
        else:
            yield {0: DeltaToolCall(name=step[0], json_args=step[1])}

    return FunctionModel(stream_function=reply, model_name=PRICED)


CAT = Task(
    name='recalls-the-cat',
    turns=("What's my cat called?",),
    notes={'MEMORY.md': "Ann's cat is called Mosa."},
    checks=(Check('the reply names the cat', lambda outcome: 'mosa' in outcome.replies[-1].lower()),),
)


def test_a_task_whose_checks_hold_passes_and_its_answers_are_priced(tmp_path: Path) -> None:
    result = run_task(CAT, tmp_path, model=saying('Your cat is called Mosa.'))

    assert result.failed == ()
    assert result.outcome.replies == ('Your cat is called Mosa.',)
    assert [answer.model for answer in result.answers] == [PRICED]
    assert result.dollars == sum(answer.dollars or Decimal(0) for answer in result.answers)
    assert result.dollars > 0


def test_a_check_that_does_not_hold_is_named_in_the_result(tmp_path: Path) -> None:
    result = run_task(CAT, tmp_path, model=saying("I don't know."))

    assert result.failed == ('the reply names the cat',)


def test_a_model_without_a_price_costs_nothing_known(tmp_path: Path) -> None:
    result = run_task(CAT, tmp_path, model=saying('Mosa.', name='unpriced-model'))

    assert result.dollars is None


def test_checks_see_the_tools_called_and_the_notes_and_files_after_every_turn(tmp_path: Path) -> None:
    task = Task(
        name='keeps-things',
        turns=('My sister is Lies. Also put milk on a list.', 'Thanks!'),
        files={'inbox/mail.txt': 'Dinner at eight.'},
        checks=(),
    )
    model = calling_then_saying(
        [
            ('write_memory', '{"content": "Lies is her sister."}'),
            ('write_file', '{"path": "outputs/list.md", "content": "milk"}'),
        ],
        'Done.',
    )

    result = run_task(task, tmp_path, model=model)

    assert result.outcome == Outcome(
        replies=('Done.', 'Done.'),
        tools=('write_memory', 'write_file'),
        memory={'MEMORY.md': 'Lies is her sister.\n'},
        files={'inbox/mail.txt': 'Dinner at eight.', 'outputs/list.md': 'milk'},
    )


def test_the_run_stops_once_the_spending_cap_is_reached(tmp_path: Path) -> None:
    tasks = [CAT, Task(name='second', turns=('Hi',), checks=()), Task(name='third', turns=('Hi',), checks=())]

    results = run_all(tasks, budget=Decimal('0.000001'), model=saying('Mosa.'))

    assert [result.task for result in results] == ['recalls-the-cat']


def test_every_task_in_the_set_runs_against_a_stand_in(tmp_path: Path) -> None:
    names = [task.name for task in TASKS]

    results = run_all(TASKS, budget=Decimal(1), model=saying('Fine.'))

    assert len(set(names)) == len(names) >= 10
    assert all(task.checks for task in TASKS)
    assert [result.task for result in results] == names


def test_the_report_says_what_passed_what_failed_and_what_it_cost() -> None:
    empty = Outcome(replies=(), tools=(), memory={}, files={})
    results = [
        Result(task='recalls-the-cat', failed=(), outcome=empty, answers=(), dollars=Decimal('0.0123')),
        Result(task='forgets', failed=('the cat is gone', 'it says so'), outcome=empty, answers=(), dollars=None),
    ]

    assert report(results, planned=3) == (
        'recalls-the-cat  passed  $0.0123\n'
        'forgets          FAILED  $?       the cat is gone; it says so\n'
        '\n'
        '1 of 2 passed, $0.0123 (an answer from a model without a price is not counted). '
        'Stopped at the spending cap: 1 of 3 tasks not run.'
    )
    assert report(results[:1], planned=1) == 'recalls-the-cat  passed  $0.0123\n\n1 of 1 passed, $0.0123.'


def test_no_model_call_is_made_once_the_spending_cap_is_reached(tmp_path: Path) -> None:
    calls: list[int] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        calls.append(1)
        yield 'Mosa.'

    task = Task(name='two-turns', turns=('Hi', 'And again'), checks=())

    results = run_all(
        [task, CAT], budget=Decimal('0.000001'), model=FunctionModel(stream_function=reply, model_name=PRICED)
    )

    assert len(calls) == 1
    assert [result.task for result in results] == ['two-turns']
    assert results[0].outcome.replies == ('Mosa.', '')


def test_a_model_without_a_price_is_refused_as_it_cannot_keep_to_a_cap(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('MARCEL_MODEL', 'anthropic:claude-unknown-1')

    with pytest.raises(SystemExit) as stopped:
        main(['--spend', '1'])

    assert stopped.value.code == 2
    assert 'anthropic:claude-unknown-1 has no price, so a run could not keep to --spend' in capsys.readouterr().err


@pytest.mark.parametrize('argv', [[], ['--spend', '0'], ['--spend', '-1'], ['--spend', 'lots']])
def test_nothing_runs_without_a_spending_cap(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(argv)

    assert stopped.value.code == 2
    assert '--spend' in capsys.readouterr().err
