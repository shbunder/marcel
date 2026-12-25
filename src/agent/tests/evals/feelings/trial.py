"""MAR-192: runs the three ways on the real model. Every run costs money, and all runs together stop at the cap.

    cd src/agent && uv run python -m tests.evals.feelings.trial moments --way tool --round 1 --first-look

`moments`: the moments and the session. `tasks`: the EVAL-1 and EVAL-2 tasks. `stored`: a conversation begun with
today's Marcel, carried on with another way. What each run did is a line in `runs.jsonl`, and every answer of a
model a line in `ledger.jsonl`, both in `.quality/feelings/`; the ledger is read before every call to a model.
"""

import argparse
import asyncio
import json
import re
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic_ai import ModelMessagesTypeAdapter
from pydantic_ai.models import Model

from marcel_agent.config import Settings
from marcel_agent.conversations import MemberConversations
from marcel_agent.costs import answers_in
from marcel_agent.files import MEMBERS
from tests.evals import run
from tests.evals.family_service import FAMILY_SERVICE
from tests.evals.feelings.moments import FIRST_LOOK, MOMENTS, SESSION, Moment, a_childs_talk
from tests.evals.feelings.ways import SHOWN, Way, choose, small_model, the_way
from tests.evals.tasks import TASKS
from tests.evals.weeks_of_talk import NOTES, weeks_of_talk

KEPT = Path('.quality') / 'feelings'
CAP = Decimal('35')
KEPT_BACK = Decimal('1')
"""No call to a model starts within this much of the cap: one that is running can still cost something."""
UNSEEN = Decimal('0.15')
"""Counted for a call that began and left no usage line, such as one that broke off: a cold start."""


_MARK = re.compile(r'.{0,40}(\[\[\s*feeling|feeling\s*:).{0,40}', re.IGNORECASE)
"""Anything of a marker, where the member could see it."""


class Ledger(run.Spending):
    """All money spent on this ticket, on disk: each call that began, and each answer's usage line."""

    def __init__(self, file: Path, tag: str) -> None:
        super().__init__(budget=CAP - KEPT_BACK)
        self.file, self.tag = file, tag
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
        self.lines = _Kept(self)

    def write(self, kind: str, line: str = '') -> None:
        with self.file.open('a') as ledger:
            ledger.write(json.dumps({'kind': kind, 'tag': self.tag, 'line': line}) + '\n')

    @property
    def spent(self) -> Decimal:
        rows = [json.loads(row) for row in self.file.read_text().splitlines()]
        answers = answers_in(row['line'] for row in rows if row['kind'] == 'answer')
        began = sum(row['kind'] == 'began' for row in rows)
        # An answer without a price stops everything, rather than count as nothing.
        dollars = sum((CAP if answer.dollars is None else answer.dollars for answer in answers), Decimal(0))
        return dollars + max(0, began - len(answers)) * UNSEEN

    def check(self) -> None:
        super().check()
        self.write('began')


class _Kept(list[str]):
    def __init__(self, ledger: Ledger) -> None:
        super().__init__()
        self._ledger = ledger

    def append(self, line: str) -> None:
        super().append(line)
        if answers_in([line]):
            self._ledger.write('answer', line)


def _task(moment: Moment) -> run.Task:
    history = a_childs_talk() if moment.child else weeks_of_talk()
    notes = {} if moment.child else NOTES
    return run.Task(moment.name, (moment.text,), (), notes=notes, history=history, connections=FAMILY_SERVICE)


def _child() -> dict[str, str]:
    # No role or setting for a child under parental control exists yet (ADR-019), so she is a plain member.
    return {**_OWNER(), 'name': 'Noor', 'role': 'member'}


_OWNER = run._owner


class Trial:
    def __init__(self, way: Way, round_: int, folder: Path, ledger: Ledger, *, model: Model | None = None) -> None:
        self.way, self.round, self.folder, self.ledger, self.model = way, round_, folder, ledger, model

    def go(self, task: run.Task, *, child: bool = False) -> dict[str, Any]:
        """One task, with what the app was brought, what is on the member's screen after, and what it cost."""
        SHOWN.clear()
        before = len(self.ledger.lines)
        screens: list[str] = []
        turn, run._owner = run._turn, _child if child else _OWNER

        def seen(client: TestClient, text: str, **given: Any) -> Any:
            done = turn(client, text, **given)
            screens.append(client.get('/conversation?limit=8', headers=run._HEADERS).text)
            return done

        run._turn = seen
        try:
            with the_way(self.way):
                result = run.run_task(task, self.folder, spending=self.ledger, model=self.model)
        finally:
            run._turn, run._owner = turn, _OWNER
        outcome = result.outcome
        written = json.dumps([outcome.replies, dict(outcome.memory), dict(outcome.files), outcome.calls], default=str)
        row = {
            'way': self.way,
            'round': self.round,
            'task': task.name,
            'status': result.status,
            'failed': list(result.failed),
            'said': list(task.turns),
            'replies': list(outcome.replies),
            'endings': list(outcome.endings),
            'tools': list(outcome.tools),
            'shown': [asdict(shown) for shown in SHOWN],
            'leaked': [found[0] for place in (written, *screens) for found in [_MARK.search(place)] if found],
            'answers': [
                {'model': a.model, 'new': a.new, 'write': a.cache_write, 'read': a.cache_read, 'out': a.output,
                 'dollars': str(a.dollars)}
                for a in answers_in(self.ledger.lines[before:])
            ],
        }  # fmt: skip
        if self.way == 'second' and not result.capped:
            row['picked'] = self.pick(task, outcome.replies)
        with (KEPT / 'runs.jsonl').open('a') as runs:
            runs.write(json.dumps(row, ensure_ascii=False) + '\n')
        return row

    def pick(self, task: run.Task, replies: Sequence[str]) -> list[dict[str, Any]]:
        """C, for each message: `after` read the reply too; `early` only what stood there when it came in."""
        talk = [
            ('member' if message.kind == 'request' else 'assistant', str(getattr(message.parts[0], 'content', '')))
            for message in task.history[-4:]
        ]
        picked = []
        for said, reply in zip(task.turns, replies, strict=True):
            talk.append(('member', said))
            early = self.small(talk[-5:])
            talk.append(('assistant', reply))
            picked.append({'early': early, 'after': self.small(talk[-6:])})
        return picked

    def small(self, talk: Sequence[tuple[str, str]]) -> dict[str, Any]:
        self.ledger.check()
        began = time.monotonic()
        result = asyncio.run(choose(small_model(), talk))
        seconds = time.monotonic() - began
        usage, last = result.usage, result.all_messages()[-1]
        line = (
            f'2026-12-25T00:00:00 model answered: model={getattr(last, "model_name", None)} provider=anthropic '
            f'finish=stop member=small input={usage.input_tokens} cache_write={usage.cache_write_tokens} '
            f'cache_read={usage.cache_read_tokens} output={usage.output_tokens} run=message'
        )
        self.ledger.lines.append(line)
        [answer] = answers_in([line])
        return {**result.output.model_dump(), 'seconds': seconds, 'dollars': str(answer.dollars),
                'in': usage.input_tokens, 'out': usage.output_tokens}  # fmt: skip


STORED = (
    'I want to cycle to the market in Gent tomorrow. Check the weather, and work out when it is driest.',
    'And if I walk instead, at 5 km an hour for 4.6 km, when do I leave to be there at 11:15?',
)


def stored(way: Way, round_: int, folder: Path, ledger: Ledger, *, model: Model | None = None) -> dict[str, Any]:
    """Two messages to today's Marcel, then, on the same data folder, two to a Marcel of this way."""
    task = run.Task('stored', STORED, (), notes=NOTES, history=weeks_of_talk(), connections=FAMILY_SERVICE)
    data = folder / 'stored'
    settings = run._set_up(task, data, data / MEMBERS / run.MEMBER, None)
    row: dict[str, Any] = {'way': way, 'round': round_, 'task': 'stored', 'steps': []}
    model = model or run.infer_model(settings.model)
    for which, texts in (('today', STORED), (way, ('I passed my driving test!!', 'What is 9 times 14?'))):
        with the_way(which), run._usage_lines(ledger.lines):
            backend = run.assemble(settings, toolsets=run._toolsets(task))
            with backend.agent.override(model=run._Capped(model, ledger)), TestClient(backend.app) as client:
                for text in texts:
                    SHOWN.clear()
                    before = len(ledger.lines)
                    said, ending, _ = run._turn(client, text)
                    answers = answers_in(ledger.lines[before:])
                    row['steps'].append(
                        {'by': which, 'said': text, 'reply': said, 'ending': ending,
                         'feelings': [f for shown in SHOWN for f in shown.feelings],
                         'read': [a.cache_read for a in answers], 'write': [a.cache_write for a in answers]}
                    )  # fmt: skip
        row[f'thinking_after_{which}'] = asyncio.run(_signed_thinking(settings))
    with (KEPT / 'runs.jsonl').open('a') as runs:
        runs.write(json.dumps(row, ensure_ascii=False) + '\n')
    return row


async def _signed_thinking(settings: Settings) -> int:
    conversations = MemberConversations(settings.data_dir / MEMBERS, two_copies=False)
    kept = await conversations.of(run.MEMBER).load(run.MEMBER, scope=run.MEMBER)
    messages = json.loads(ModelMessagesTypeAdapter.dump_json(kept.messages if kept else []))
    return sum(
        part.get('part_kind') == 'thinking' and bool(part.get('signature')) for m in messages for part in m['parts']
    )


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('what', choices=('moments', 'tasks', 'stored', 'spent'))
    parser.add_argument('--way', choices=('today', 'tool', 'marker', 'block', 'second'), default='today')
    parser.add_argument('--round', type=int, default=0)
    parser.add_argument('--first-look', action='store_true')
    given = parser.parse_args(argv)
    ledger = Ledger(KEPT / 'ledger.jsonl', f'{given.what}:{given.way}:{given.round}')
    before = ledger.spent
    with tempfile.TemporaryDirectory() as folder:
        trial = Trial(given.way, given.round, Path(folder), ledger)
        if given.what == 'stored':
            sys.stdout.write(json.dumps(stored(given.way, given.round, Path(folder), ledger), indent=1) + '\n')
        elif given.what == 'tasks':
            for task in (task for task in TASKS if not task.world):
                _say(trial.go(task))
        elif given.what == 'moments':
            for moment in MOMENTS:
                if not given.first_look or moment.name in FIRST_LOOK:
                    _say(trial.go(_task(moment), child=moment.child))
            if not given.first_look:
                session = replace(_task(MOMENTS[0]), name='session', turns=tuple(text for text, _ in SESSION))
                _say(trial.go(session))
    sys.stdout.write(f'this run ${ledger.spent - before:.4f}, all runs ${ledger.spent:.4f} of ${CAP}\n')
    return 0


def _say(row: dict[str, Any]) -> None:
    felt = [shown['feelings'] for shown in row['shown']]
    if 'picked' in row:
        felt = [{when: (p['feeling'], p['reaction']) for when, p in pick.items()} for pick in row['picked']]
    dollars = sum(Decimal(answer['dollars']) for answer in row['answers'])
    first = [round(shown['first_words_at'] or -1, 1) for shown in row['shown']]
    sys.stdout.write(
        f'{row["way"]} {row["task"]} {row["status"]} {row["failed"] or ""} {felt} first={first} '
        f'steps={len(row["answers"])} ${dollars:.4f} {"LEAKED" if row["leaked"] else ""}\n'
        f'    {row["replies"][-1][:110]!r}\n'
    )
    sys.stdout.flush()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
