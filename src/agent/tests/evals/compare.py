"""MAR-285: a kept real-model run beside the last full run. Free: it only reads what the runner kept.

    cd src/agent && uv run python -m tests.evals.compare
    cd src/agent && uv run python -m tests.evals.compare 2026-12-24T07-00-00 --last ../elsewhere/2026-12-17T07-00-00

Lists the tasks that passed last time and fail now, and writes a summary in the newer run's folder.
A full run is one of every task, none of it stopped by the spending cap (`run.json`, written by the
runner when it is over). Ends with 1 when a task got worse, 0 when none did, 2 with nothing to compare.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from tests.evals.run import KEPT, RECORD


@dataclass(frozen=True)
class Kept:
    """One run as the runner kept it. `runs`: what is kept of each run of each task."""

    name: str
    times: int
    runs: dict[str, list[dict[str, Any]]]

    def status(self, task: str) -> str:
        """`passed` when every one of its runs passed, `FAILED` when one failed, else `not finished`."""
        each = [run['status'] for run in self.runs.get(task, [])]
        if 'FAILED' in each:
            return 'FAILED'
        return 'passed' if each.count('passed') >= self.times else 'not finished'

    def having(self, status: str) -> set[str]:
        return {task for task in self.runs if self.status(task) == status}

    @property
    def score(self) -> str:
        return f'{len(self.having("passed"))} of {len(self.runs)} ({self.times} run{"s" * (self.times > 1)} each)'

    @property
    def cost(self) -> str:
        prices = [run['dollars'] for each in self.runs.values() for run in each]
        known = [Decimal(price) for price in prices if price is not None]
        unknown = len(prices) - len(known)
        return f'${sum(known, Decimal(0)):.4f}' + (
            f' ({unknown} without a known price is not counted)' if unknown else ''
        )


def read(folder: Path) -> Kept:
    runs: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(folder.glob('*.json')):
        if path.name != RECORD:
            run = json.loads(path.read_text())
            runs.setdefault(run['task'], []).append(run)
    return Kept(name=folder.name, times=json.loads((folder / RECORD).read_text())['times'], runs=runs)


def worse(now: Kept, last: Kept) -> list[str]:
    """The tasks that passed last time and fail now."""
    return sorted(last.having('passed') & now.having('FAILED'))


def summary(now: Kept, last: Kept) -> str:
    unfinished = {task for task in last.runs if now.status(task) == 'not finished'}
    parts = [
        ('Passed last time, fails now', [f'{task}: {_failures(now, task)}' for task in worse(now, last)]),
        ('Failed last time, passes now', sorted(last.having('FAILED') & now.having('passed'))),
        ('Passed or failed last time, not finished now', sorted(unfinished)),
        ('Not in the last run', [f'{task}: {now.status(task)}' for task in sorted(now.runs.keys() - last.runs.keys())]),
    ]
    head = (
        f'# Run {now.name} compared with {last.name}\n\n'
        'A task passes when every one of its runs passed.\n\n'
        f'- Passed: {now.score}; last time {last.score}\n'
        f'- Cost: {now.cost}\n'
    )
    return head + ''.join(
        f'\n## {title}: {len(lines)}\n' + ('\n' + ''.join(f'- {line}\n' for line in lines) if lines else '')
        for title, lines in parts
    )


def _failures(kept: Kept, task: str) -> str:
    failed = [run for run in kept.runs[task] if run['status'] == 'FAILED']
    checks = dict.fromkeys(check for run in failed for check in run['failed'])
    return f'failed {len(failed)} of {len(kept.runs[task])} ({"; ".join(checks)})'


def _is_full(folder: Path) -> bool:
    return json.loads((folder / RECORD).read_text())['full']


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog='python -m tests.evals.compare', description=__doc__.split('\n')[0])
    parser.add_argument('now', nargs='?', help='the name of the run to look at; left out, the newest')
    parser.add_argument('--last', type=Path, help='the folder of the run to compare with; left out, the last full one')
    parser.add_argument('--runs', type=Path, default=KEPT, help='where the runs are kept')
    arguments = parser.parse_args(argv)
    # A run's name is its time, so in order of name is in order of time.
    finished = sorted(record.parent for record in arguments.runs.glob(f'*/{RECORD}'))
    if arguments.now is None and not finished:
        parser.error(f'no finished run in {arguments.runs}')
    now: Path = finished[-1] if arguments.now is None else arguments.runs / arguments.now
    for folder in (now, arguments.last):
        if folder is not None and not (folder / RECORD).is_file():
            parser.error(f'{folder} is no finished run: it has no {RECORD}')
    earlier = [folder for folder in finished if folder.name < now.name and _is_full(folder)]
    if arguments.last is None and not earlier:
        parser.error(f'no full run before {now.name} in {arguments.runs}; name one with --last')
    this, last = read(now), read(arguments.last or earlier[-1])
    said = summary(this, last)
    (now / 'summary.md').write_text(said)
    sys.stdout.write(f'{said}\nKept in {now / "summary.md"}\n')
    return 1 if worse(this, last) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
