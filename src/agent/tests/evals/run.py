"""EVAL-1: Marcel against the real Claude model, on demand. Every run costs money.

    cd src/agent && uv run python -m tests.evals.run --spend 2
    cd src/agent && uv run python -m tests.evals.run --spend 3 --times 3 --only recalls-from-memory

Each task starts a fresh Marcel in a folder of its own, with the notes and files it names, sends
its messages through the app's own endpoint, and then checks what came of them: the replies, how
each turn ended, the tools Marcel called, and the notes and files left behind. The checks are
plain code, never another model. What a run cost is read from Marcel's own usage lines (CTX-0),
and the spending cap is checked before every model call. What Marcel said and did in each task is
kept in `.quality/evals/<time>/`, which git ignores. Uses the models and key marcel-agent itself
would use.
"""

import argparse
import asyncio
import contextlib
import json
import logging
import shutil
import sys
import tempfile
import uuid
from collections.abc import AsyncGenerator, Callable, Generator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from pydantic_ai import Conversation, RunContext
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse, infer_model, parse_model_id
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings
from pydantic_ai.toolsets import AbstractToolset, FunctionToolset

from marcel_agent.agent import PHONE_CONTACTS, PHONE_HAND_OFF, PHONE_LOCATION, PHONE_TOOLS
from marcel_agent.config import Settings
from marcel_agent.conversations import CONVERSATION, MemberConversations
from marcel_agent.costs import Answer, answers_in
from marcel_agent.family import hash_token
from marcel_agent.files import MEMBERS
from marcel_agent.jobs import Jobs
from marcel_agent.main import assemble, build_backend, refuse_to_start_without_a_key
from marcel_agent.proofs import KEY_FILE
from marcel_agent.summaries import writes_its_own
from tests.evals.made_up_family import NAME, MadeUpFamily, made_up_family
from tests.support.app_driver import events_in, reply_text, turn_body

MEMBER = 'ann'
_TOKEN = 'eval-token'
_MEMORY = 'memory'
KEPT = Path('.quality') / 'evals'
"""Where runs are kept, each in a folder named after its time."""
RECORD = 'run.json'
"""In a run's folder once it is over: which tasks it ran, how often, and whether it was full, so
every task there is and none stopped by the cap. `compare.py` compares with the last full one."""

type Ending = Literal['success', 'interrupt', 'error']
"""How a turn ended: with an answer, with a question for the member (or a tool the phone answers), or with an error."""


@dataclass(frozen=True)
class Outcome:
    """What came of a task's messages, turn by turn. `memory`: the member's notes by name. `files`:
    the member's own files by path in their folder. `world_before` and `world`: everything true in
    the made-up family before the first message and after the last, in a task that uses it."""

    replies: tuple[str, ...]
    endings: tuple[Ending, ...]
    tools: tuple[str, ...]
    memory: Mapping[str, str]
    files: Mapping[str, str]
    calls: tuple[tuple[str, Mapping[str, Any]], ...] = ()
    """Each tool Marcel called, with what it gave the tool, in order."""
    world_before: Mapping[str, Any] = field(default_factory=dict)
    world: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Check:
    says: str
    holds: Callable[[Outcome], bool]


def _answered(outcome: Outcome) -> bool:
    if not outcome.endings or 'error' in outcome.endings:
        return False
    return outcome.endings[-1] == 'interrupt' or bool(outcome.replies[-1].strip())


ANSWERED = Check('every turn ended without an error, the last with an answer or a question', _answered)
"""Checked first in every task: a check that something did not happen says nothing about a turn that failed."""


@dataclass(frozen=True)
class Planned:
    """Something on a day before a task starts: a job Marcel keeps, or an hour in the phone's calendar."""

    what: str
    at: datetime
    """On the clock where the family lives, without a time zone."""


@dataclass(frozen=True)
class Task:
    """`turns`: the member's messages, one conversation. `notes` and `files`: there before the first.
    `asks_first`: tools Marcel has in this task that need the member's yes before they run.
    `history`: the conversation so far, there before the first message. `connections`: stand-ins for a
    family service's tools, hidden until Marcel searches for them, as the real ones are.
    `jobs`: what Marcel was asked before to do later, there although the conversation does not show it.
    `on_the_phone`: the events in the member's phone's calendar, which is empty when left out (MAR-351).
    `world`: Marcel's one connection service is the made-up family (EVAL-3), built afresh for the
    task; `connections` and `asks_first` are then left out. `says_yes`: the member says yes to
    every question Marcel asks, as the app's button does, and Marcel carries on. `kept_apart`: one of
    the tasks never used to tune Marcel, so the score on them stays honest (EVAL-3)."""

    name: str
    turns: tuple[str, ...]
    checks: tuple[Check, ...]
    notes: Mapping[str, str] = field(default_factory=dict)
    files: Mapping[str, str] = field(default_factory=dict)
    asks_first: tuple[Callable[..., str], ...] = ()
    history: tuple[ModelMessage, ...] = ()
    connections: tuple[Callable[..., str], ...] = ()
    jobs: tuple[Planned, ...] = ()
    on_the_phone: tuple[Planned, ...] = ()
    world: bool = False
    says_yes: bool = False
    kept_apart: bool = False


@dataclass(frozen=True)
class Result:
    task: str
    failed: tuple[str, ...]
    outcome: Outcome
    answers: tuple[Answer, ...]
    dollars: Decimal | None
    """None when an answer came from a model without a price."""
    capped: bool = False
    """Cut short by the spending cap: not judged, and counted as not run."""
    kept_apart: bool = False
    """The task is one never used to tune Marcel."""

    @property
    def status(self) -> str:
        if self.capped:
            return 'stopped'
        return 'FAILED' if self.failed else 'passed'


@dataclass
class Spending:
    """What a run may spend, Marcel's own usage lines so far as the server's log would show them,
    and how many model calls the cap has refused."""

    budget: Decimal
    lines: list[str] = field(default_factory=list)
    refused: int = 0

    @property
    def spent(self) -> Decimal:
        return sum((answer.dollars or Decimal(0) for answer in answers_in(self.lines)), Decimal(0))

    def check(self) -> None:
        if self.spent >= self.budget:
            self.refused += 1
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


def run_task(
    task: Task,
    folder: Path,
    *,
    spending: Spending | None = None,
    model: Model | None = None,
    family: MadeUpFamily | None = None,
) -> Result:
    """`model`: a stand-in for the tests. Left out, Marcel answers with the model it is set up with.
    `family`: the made-up family, running, for a task in its world. Left out, one is started for the task."""
    spending = spending or Spending(budget=Decimal('Infinity'))
    data = folder / task.name
    member = data / MEMBERS / MEMBER
    replies: list[str] = []
    endings: list[Ending] = []
    calls: list[tuple[str, Mapping[str, Any]]] = []
    lines_before, refused_before = len(spending.lines), spending.refused
    with contextlib.ExitStack() as running:
        if task.world and family is None:
            family = running.enter_context(made_up_family(folder))
        world = family if task.world else None
        settings = _set_up(task, data, member, world)
        backend = build_backend(settings) if world else assemble(settings, toolsets=_toolsets(task))
        world_before = world.reset() if world else {}
        capped_model = _Capped(model or infer_model(settings.model), spending)
        with (
            _usage_lines(spending.lines),
            backend.agent.override(model=capped_model),
            TestClient(backend.app) as client,
        ):
            for text in task.turns:
                said, ending, called = _turn(client, text, says_yes=task.says_yes, on_the_phone=task.on_the_phone)
                replies.append(said)
                endings.append(ending)
                calls += called
        world_after = world.state() if world else {}
    tools = [name for name, _ in calls]
    outcome = Outcome(
        replies=tuple(replies),
        endings=tuple(endings),
        tools=tuple(tools),
        calls=tuple(calls),
        memory=_texts(member / _MEMORY),
        # The member's files, without the notes above and their conversation's database (DATA-2).
        files=_texts(member, leaving_out=(f'{_MEMORY}/', CONVERSATION)),
        world_before=world_before,
        world=world_after,
    )
    capped = spending.refused > refused_before
    answers = tuple(answers_in(spending.lines[lines_before:]))
    prices = [answer.dollars for answer in answers]
    return Result(
        task=task.name,
        failed=() if capped else tuple(check.says for check in (ANSWERED, *task.checks) if not check.holds(outcome)),
        outcome=outcome,
        answers=answers,
        dollars=None if None in prices else sum((price for price in prices if price is not None), Decimal(0)),
        capped=capped,
        kept_apart=task.kept_apart,
    )


def run_all(
    tasks: Sequence[Task],
    *,
    budget: Decimal,
    times: int = 1,
    model: Model | None = None,
    keep: Path | None = None,
) -> list[Result]:
    """Runs each task `times` times, in order, while there is money left: no model call starts once
    `budget` is spent. `keep`: a folder to write what Marcel said and did in each run to."""
    results: list[Result] = []
    spending = Spending(budget=budget)
    with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as running:
        # One made-up family for the whole run, built afresh before each task in its world.
        family = running.enter_context(made_up_family(Path(folder))) if any(task.world for task in tasks) else None
        for task in tasks:
            for time in range(1, times + 1):
                if spending.spent >= budget:
                    return results
                result = run_task(task, Path(folder) / str(time), spending=spending, model=model, family=family)
                results.append(result)
                if keep is not None:
                    _write(keep / f'{task.name}-{time}.json', json.dumps(_transcript(result), indent=2))
    return results


def report(results: Sequence[Result], *, planned: int, times: int = 1) -> str:
    """One line per run, then the total, then how many tasks passed every one of their `times` runs:
    only those count (EVAL-3). `planned`: how many runs were asked for."""
    names = [f'{result.task} (kept apart)' if result.kept_apart else result.task for result in results]
    width = max((len(name) for name in names), default=0)
    rows = [
        f'{name:<{width}}  {result.status:<7}  {_cost(result.dollars):<7}  {_tokens(result.answers)}  '
        f'{"; ".join(result.failed)}'.rstrip()
        for name, result in zip(names, results, strict=True)
    ]
    judged = [result for result in results if not result.capped]
    passed = sum(result.status == 'passed' for result in judged)
    spent = sum((result.dollars or Decimal(0) for result in results), Decimal(0))
    total = f'{passed} of {len(judged)} passed, ${spent:.4f}'
    if any(result.dollars is None for result in results):
        total += ' (an answer from a model without a price is not counted)'
    total += '.'
    if len(judged) < planned:
        total += f' Stopped at the spending cap: {planned - len(judged)} of {planned} runs not done.'
    return '\n'.join([*rows, '', total, _every_run(results, times)])


def _every_run(results: Sequence[Result], times: int) -> str:
    """How many tasks passed every one of their runs, and of those kept apart, how many."""
    runs: dict[str, list[Result]] = {}
    for result in results:
        runs.setdefault(result.task, []).append(result)
    passed = {task for task, each in runs.items() if len(each) == times and all(r.status == 'passed' for r in each)}
    line = f'Tasks that passed every run: {len(passed)} of {len(runs)}'
    apart = {result.task for result in results if result.kept_apart}
    if apart:
        line += f'; of those kept apart, never used to tune Marcel: {len(apart & passed)} of {len(apart)}'
    return line + '.'


def main(argv: Sequence[str]) -> int:
    from tests.evals.tasks import TASKS

    parser = argparse.ArgumentParser(prog='python -m tests.evals.run', description=__doc__.split('\n')[0])
    parser.add_argument('--spend', type=_dollars, required=True, help='the most this run may cost, in dollars')
    parser.add_argument('--times', type=_times, default=1, help='how often to run each task; answers vary')
    parser.add_argument('--only', action='append', default=[], help='run only the task of this name; repeatable')
    arguments = parser.parse_args(argv)
    names = {task.name for task in TASKS}
    if unknown := [name for name in arguments.only if name not in names]:
        parser.error(f'no task named {", ".join(unknown)}')
    tasks = [task for task in TASKS if not arguments.only or task.name in arguments.only]
    settings = Settings()
    provider, name = parse_model_id(settings.model)
    nothing = Answer(at='', member='', model=name, provider=provider, new=0, cache_write=0, cache_read=0, output=0)
    if nothing.dollars is None:
        parser.error(f'{settings.model} has no price, so a run could not keep to --spend')
    refuse_to_start_without_a_key(settings)
    keep = KEPT / datetime.now(UTC).strftime('%Y-%m-%dT%H-%M-%S')
    results = run_all(tasks, budget=arguments.spend, times=arguments.times, keep=keep)
    planned = len(tasks) * arguments.times
    full = len(tasks) == len(TASKS) and sum(not result.capped for result in results) == planned
    record = {'full': full, 'times': arguments.times, 'tasks': [task.name for task in tasks]}
    _write(keep / RECORD, json.dumps(record, indent=2))
    sys.stdout.write(report(results, planned=planned, times=arguments.times) + f'\nWhat Marcel said and did: {keep}\n')
    return 0 if all(result.status == 'passed' for result in results) and len(results) == planned else 1


_HEADERS = {'Authorization': f'Bearer {_TOKEN}'}


def _owner() -> dict[str, str]:
    return {
        'id': MEMBER,
        'name': 'Ann',
        'role': 'owner',
        'token_sha256': hash_token(_TOKEN),
    }


_PHONE_ROUNDS = 5
"""Times in one turn the phone, or the member's yes, is answered before the runner stops answering:
enough for a question to the phone and two changes asked one after the other."""
_PHONE_ZONE = 'Europe/Brussels'
GENT = 'Europe/Brussels'
"""The made-up family's time zone: its world is built around today there."""


def phone_answer(tool: str, args: Mapping[str, Any], on_the_phone: Sequence[Planned] = ()) -> str:
    """What the app answers for the phone, in its JSON: a place in Gent, no contact by the name asked, the hand-off
    opened, or the events of `on_the_phone` that are on the days asked."""
    if tool == PHONE_LOCATION.name:
        return json.dumps({'latitude': 51.05, 'longitude': 3.72, 'place': 'Gent, Belgium', 'time_zone': _PHONE_ZONE})
    if tool == PHONE_CONTACTS.name:
        return json.dumps({'name': args.get('name', ''), 'people': []}, sort_keys=True)
    if tool == PHONE_HAND_OFF.name:
        return json.dumps({'opened': args.get('kind', ''), 'sent': False}, sort_keys=True)
    today = datetime.now(ZoneInfo(_PHONE_ZONE)).date()
    first = date.fromisoformat(args['first_day']) if 'first_day' in args else today
    last = first + timedelta(days=int(args.get('days', 1)) - 1)
    words = str(args.get('words', '')).lower()
    events = [
        {
            'title': event.what,
            'calendar': 'Family',
            'start': f'{event.at:%Y-%m-%d %H:%M}',
            'end': f'{event.at + timedelta(hours=1):%Y-%m-%d %H:%M}',
        }
        for event in on_the_phone
        if first <= event.at.date() <= last and words in event.what.lower()
    ]
    page = {'events': events, 'reminders': [], 'time_zone': _PHONE_ZONE}
    return json.dumps({**page, 'first_day': first.isoformat(), 'last_day': last.isoformat()}, sort_keys=True)


def _set_up(task: Task, data: Path, member: Path, world: MadeUpFamily | None) -> Settings:
    """A fresh family of one in `data`, with the task's notes, files and conversation so far. In the
    made-up family's world, its service is the one connection service, and Marcel signs its proofs
    with the key the service knows."""
    _write(data / 'family.json', json.dumps([_owner()]))
    for name, text in task.notes.items():
        _write(member / _MEMORY / name, text)
    for path, text in task.files.items():
        _write(member / path, text)
    settings = Settings(data_dir=data, fallback_model='none')
    if world is not None:
        shutil.copy2(world.key_file, data / KEY_FILE)
        # Only the made-up family, whatever services the owner's own settings list, and its day in Gent.
        made_up = {'connections_url': world.address, 'connections_service': NAME}
        settings = settings.model_copy(update={**made_up, 'timezone': GENT})
    member.mkdir(parents=True, exist_ok=True)
    kept = Jobs(data / MEMBERS, settings.timezone)
    for job in task.jobs:
        kept.add(MEMBER, job.what, job.at, 'once')
    if task.history:
        asyncio.run(_already_said(settings, task.history))
    return settings


def _toolsets(task: Task) -> list[AbstractToolset[Any]]:
    toolsets: list[AbstractToolset[Any]] = []
    if task.asks_first:
        toolsets.append(FunctionToolset(list(task.asks_first), requires_approval=True))
    if task.connections:
        toolsets.append(FunctionToolset(list(task.connections)).defer_loading())
    return toolsets


def _turn(
    client: TestClient, text: str, *, says_yes: bool = False, on_the_phone: Sequence[Planned] = ()
) -> tuple[str, Ending, list[tuple[str, Mapping[str, Any]]]]:
    """One message from the member: what Marcel said, how the turn ended, and the tools it called.
    As in the app, when Marcel asks the phone, the phone answers and Marcel carries on. `says_yes`:
    when Marcel asks the member, they say yes, and Marcel carries on."""
    body: dict[str, object] | None = turn_body(text)
    said = ''
    events: list[dict[str, Any]] = []
    calls: list[tuple[str, Mapping[str, Any]]] = []
    for _ in range(_PHONE_ROUNDS):
        if body is None:
            break
        stream = client.post('/agent', json=body, headers=_HEADERS).text
        events = events_in(stream)
        said += reply_text(stream)
        calls += _calls(events)
        body = _yes_to_every_question(events) if says_yes else None
        body = body or _the_phones_answers(events, on_the_phone)
    return said, _ending(events), calls


async def _already_said(settings: Settings, history: Sequence[ModelMessage]) -> None:
    """The member's conversation as it stands before the task: kept where Marcel keeps it."""
    conversations = MemberConversations(settings.data_dir / MEMBERS, two_copies=writes_its_own(settings.model))
    said = Conversation(conversation_id=MEMBER, messages=list(history))
    await conversations.of(MEMBER).save(said, scope=MEMBER)


def _arguments(events: list[dict[str, Any]]) -> dict[str, str]:
    """Each tool call's arguments as Marcel wrote them, by the call's id."""
    written: dict[str, str] = {}
    for event in events:
        if event['type'] == 'TOOL_CALL_ARGS':
            written[event['toolCallId']] = written.get(event['toolCallId'], '') + event['delta']
    return written


def _first_value(written: str) -> Any:
    """The arguments as JSON. Claude's own tool search sends a call's arguments twice over; the first is kept."""
    value, _ = json.JSONDecoder().raw_decode(written)
    return value


def _calls(events: list[dict[str, Any]]) -> list[tuple[str, Mapping[str, Any]]]:
    written = _arguments(events)
    return [
        (event['toolCallName'], _first_value(written.get(event['toolCallId']) or '{}'))
        for event in events
        if event['type'] == 'TOOL_CALL_START'
    ]


def _the_phones_answers(events: list[dict[str, Any]], on_the_phone: Sequence[Planned]) -> dict[str, object] | None:
    """The app's next request, answering what Marcel asked the phone; None when it asked nothing."""
    if _ending(events) != 'success':
        return None
    args = _arguments(events)
    asked = [
        event
        for event in events
        if event['type'] == 'TOOL_CALL_START' and event['toolCallName'] in {tool.name for tool in PHONE_TOOLS}
    ]
    if not asked:
        return None
    body = turn_body('')
    body['messages'] = [
        {
            'id': str(uuid.uuid4()),
            'role': 'tool',
            'toolCallId': event['toolCallId'],
            'content': phone_answer(
                event['toolCallName'], _first_value(args.get(event['toolCallId']) or '{}'), on_the_phone
            ),
        }
        for event in asked
    ]
    return body


def _yes_to_every_question(events: list[dict[str, Any]]) -> dict[str, object] | None:
    """The app's next request, saying yes to each question Marcel asked the member; None when it asked none."""
    if _ending(events) != 'interrupt':
        return None
    body = turn_body('')
    body['messages'] = []
    body['resume'] = [
        {'interruptId': asked['id'], 'status': 'resolved', 'payload': {'approved': True}}
        for asked in events[-1]['outcome']['interrupts']
    ]
    return body


def _ending(events: list[dict[str, Any]]) -> Ending:
    last = events[-1] if events else {}
    outcome = last.get('outcome') if last.get('type') == 'RUN_FINISHED' else None
    if isinstance(outcome, dict) and outcome.get('type') in ('success', 'interrupt'):
        return outcome['type']
    return 'error'


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _texts(folder: Path, *, leaving_out: tuple[str, ...] = ()) -> dict[str, str]:
    """Every file below `folder` by its path there, except the bookkeeping files whose names start with a dot,
    and those whose path starts with one of `leaving_out`."""
    return {
        str(path.relative_to(folder)): path.read_text()
        for path in sorted(folder.rglob('*'))
        if path.is_file()
        and not any(part.startswith('.') for part in path.relative_to(folder).parts)
        and not str(path.relative_to(folder)).startswith(leaving_out)
    }


def _cost(dollars: Decimal | None) -> str:
    return '$?' if dollars is None else f'${dollars:.4f}'


def _tokens(answers: Sequence[Answer]) -> str:
    """Tokens sent, and how many of them the cache gave and took: information, not pass or fail."""
    sent = sum(answer.sent for answer in answers)
    read = sum(answer.cache_read for answer in answers)
    written = sum(answer.cache_write for answer in answers)
    return f'sent {sent:>7,}  cache read {read:>7,}  written {written:>7,}'


def _transcript(result: Result) -> dict[str, object]:
    outcome = result.outcome
    return {
        'task': result.task,
        'status': result.status,
        'failed': list(result.failed),
        'replies': list(outcome.replies),
        'endings': list(outcome.endings),
        'tools': list(outcome.tools),
        'calls': [[name, dict(given)] for name, given in outcome.calls],
        'memory': dict(outcome.memory),
        'files': dict(outcome.files),
        'world': dict(outcome.world),
        'dollars': None if result.dollars is None else str(result.dollars),
        'kept_apart': result.kept_apart,
    }


def _dollars(text: str) -> Decimal:
    try:
        dollars = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f'{text!r} is not an amount of dollars') from None
    if not dollars > 0:
        raise argparse.ArgumentTypeError('give the most this run may cost, above 0')
    return dollars


def _times(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError('give how often to run each task, 1 or more')
    return int(text)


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
