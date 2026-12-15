"""EVAL-1: Marcel against the real Claude model, on demand. Every run costs money.

    cd src/agent && uv run python -m tests.evals.run --spend 2

Each task starts a fresh Marcel in a folder of its own, with the notes and files it names, sends
its messages through the app's own endpoint, and then checks what came of them: the replies, the
tools Marcel called, and the notes and files left behind. The checks are plain code, never another
model. What a run cost is read from Marcel's own usage lines (CTX-0); the run stops once it has
spent `--spend` dollars. Uses the models and key marcel-agent itself would use.
"""

import argparse
import contextlib
import json
import logging
import sys
import tempfile
from collections.abc import AsyncGenerator, Callable, Generator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic_ai import RunContext
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse, infer_model
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

from marcel_agent.config import Settings
from marcel_agent.costs import Answer, answers_in
from marcel_agent.family import hash_token
from marcel_agent.files import MEMBERS
from marcel_agent.main import assemble, refuse_to_start_without_a_key
from tests.support.app_driver import events_in, reply_text, turn_body

MEMBER = 'ann'
_TOKEN = 'eval-token'
_MEMORY = 'memory'


@dataclass(frozen=True)
class Outcome:
    """What came of a task's messages. `memory`: the member's notes by name. `files`: the member's
    own files by path in their folder."""

    replies: tuple[str, ...]
    tools: tuple[str, ...]
    memory: Mapping[str, str]
    files: Mapping[str, str]


@dataclass(frozen=True)
class Check:
    says: str
    holds: Callable[[Outcome], bool]


@dataclass(frozen=True)
class Task:
    """`turns`: the member's messages, one conversation. `notes` and `files`: there before the first."""

    name: str
    turns: tuple[str, ...]
    checks: tuple[Check, ...]
    notes: Mapping[str, str] = field(default_factory=dict)
    files: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    task: str
    failed: tuple[str, ...]
    outcome: Outcome
    answers: tuple[Answer, ...]
    dollars: Decimal | None
    """None when an answer came from a model without a price."""


@dataclass
class Spending:
    """What a run may spend and Marcel's own usage lines so far, as the server's log would show them."""

    budget: Decimal
    lines: list[str] = field(default_factory=list)

    @property
    def spent(self) -> Decimal:
        return sum((answer.dollars or Decimal(0) for answer in answers_in(self.lines)), Decimal(0))

    def check(self) -> None:
        if self.spent >= self.budget:
            raise CapReachedError(f'spent ${self.spent:.4f} of ${self.budget}')


class CapReachedError(Exception):
    """No more model calls: the run has spent what it may."""


class _Capped(WrapperModel):
    """The model, asked only while the run has money left: the cap is checked before every call."""

    def __init__(self, wrapped: Model, spending: Spending) -> None:
        super().__init__(wrapped)
        self._spending = spending

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        self._spending.check()
        return await super().request(messages, model_settings, model_request_parameters)

    @contextlib.asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncGenerator[StreamedResponse]:
        self._spending.check()
        async with super().request_stream(messages, model_settings, model_request_parameters, run_context) as stream:
            yield stream


def run_task(task: Task, folder: Path, *, spending: Spending | None = None, model: Model | None = None) -> Result:
    """`model`: a stand-in for the tests. Left out, Marcel answers with the model it is set up with."""
    spending = spending or Spending(budget=Decimal('Infinity'))
    data = folder / task.name
    member = data / MEMBERS / MEMBER
    _write(data / 'family.json', json.dumps([_owner()]))
    for name, text in task.notes.items():
        _write(member / _MEMORY / name, text)
    for path, text in task.files.items():
        _write(member / path, text)
    settings = Settings(data_dir=data, fallback_model='')
    backend = assemble(settings, toolsets=[])
    client = TestClient(backend.app)
    replies: list[str] = []
    tools: list[str] = []
    before = len(spending.lines)
    with (
        _usage_lines(spending.lines),
        backend.agent.override(model=_Capped(model or infer_model(settings.model), spending)),
    ):
        for text in task.turns:
            stream = client.post('/agent', json=turn_body(text), headers=_HEADERS).text
            replies.append(reply_text(stream))
            tools += [event['toolCallName'] for event in events_in(stream) if event['type'] == 'TOOL_CALL_START']
    outcome = Outcome(
        replies=tuple(replies),
        tools=tuple(tools),
        memory=_texts(member / _MEMORY),
        files={path: text for path, text in _texts(member).items() if not path.startswith(f'{_MEMORY}/')},
    )
    answers = tuple(answers_in(spending.lines[before:]))
    prices = [answer.dollars for answer in answers]
    return Result(
        task=task.name,
        failed=tuple(check.says for check in task.checks if not check.holds(outcome)),
        outcome=outcome,
        answers=answers,
        dollars=None if None in prices else sum((price for price in prices if price is not None), Decimal(0)),
    )


def run_all(tasks: Sequence[Task], *, budget: Decimal, model: Model | None = None) -> list[Result]:
    """Runs the tasks in order while there is money left. No model call starts once `budget` is spent."""
    results: list[Result] = []
    spending = Spending(budget=budget)
    with tempfile.TemporaryDirectory() as folder:
        for task in tasks:
            if spending.spent >= budget:
                break
            results.append(run_task(task, Path(folder), spending=spending, model=model))
    return results


def report(results: Sequence[Result], *, planned: int) -> str:
    width = max(len(result.task) for result in results)
    rows = [
        f'{result.task:<{width}}  {"FAILED" if result.failed else "passed"}  '
        f'{"$?" if result.dollars is None else f"${result.dollars:.4f}":<7}  {"; ".join(result.failed)}'.rstrip()
        for result in results
    ]
    passed = sum(not result.failed for result in results)
    spent = sum((result.dollars or Decimal(0) for result in results), Decimal(0))
    total = f'{passed} of {len(results)} passed, ${spent:.4f}'
    if any(result.dollars is None for result in results):
        total += ' (an answer from a model without a price is not counted)'
    total += '.'
    if len(results) < planned:
        total += f' Stopped at the spending cap: {planned - len(results)} of {planned} tasks not run.'
    return '\n'.join(rows) + '\n\n' + total


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog='python -m tests.evals.run', description=__doc__.split('\n')[0])
    parser.add_argument('--spend', type=_dollars, required=True, help='the most this run may cost, in dollars')
    parser.add_argument('--only', action='append', default=[], help='run only the task of this name; repeatable')
    arguments = parser.parse_args(argv)
    from tests.evals.tasks import TASKS

    tasks = [task for task in TASKS if not arguments.only or task.name in arguments.only]
    settings = Settings()
    if Answer(at='', member='', model=settings.model, new=0, cache_write=0, cache_read=0, output=0).dollars is None:
        parser.error(f'{settings.model} has no price, so a run could not keep to --spend')
    refuse_to_start_without_a_key(settings)
    results = run_all(tasks, budget=arguments.spend)
    sys.stdout.write(report(results, planned=len(tasks)) + '\n')
    return 0 if all(not result.failed for result in results) and len(results) == len(tasks) else 1


_HEADERS = {'Authorization': f'Bearer {_TOKEN}'}


def _owner() -> dict[str, str]:
    return {
        'id': MEMBER,
        'name': 'Ann',
        'role': 'owner',
        'token_sha256': hash_token(_TOKEN),
        'connections_token': 'eval-gateway',
    }


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _texts(folder: Path) -> dict[str, str]:
    """Every file below `folder` by its path there, except the bookkeeping files whose names start with a dot."""
    return {
        str(path.relative_to(folder)): path.read_text()
        for path in sorted(folder.rglob('*'))
        if path.is_file() and not any(part.startswith('.') for part in path.relative_to(folder).parts)
    }


def _dollars(text: str) -> Decimal:
    try:
        dollars = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f'{text!r} is not an amount of dollars') from None
    if not dollars > 0:
        raise argparse.ArgumentTypeError('give the most this run may cost, above 0')
    return dollars


@contextlib.contextmanager
def _usage_lines(lines: list[str]) -> Generator[None]:
    """Adds Marcel's own log lines to `lines` while it runs, as the server's log would show them."""

    class Keep(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(f'{datetime.now(UTC).isoformat()} {record.getMessage()}')

    marcels = logging.getLogger('marcel_agent')
    handler, level = Keep(), marcels.level
    marcels.addHandler(handler)
    marcels.setLevel(logging.INFO)
    try:
        yield
    finally:
        marcels.removeHandler(handler)
        marcels.setLevel(level)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
