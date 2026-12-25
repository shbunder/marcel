"""Fail unless every planted bug was caught.

Mutation testing changes the code in small ways (a planted bug) and reruns the tests. A planted
bug the tests do not notice means the tests are not really checking that code.

Run `mutmut run` and `mutmut export-cicd-stats` first, then:

    python -m factory.mutation_gate mutants/mutmut-cicd-stats.json
"""

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

# Outcomes that are fine: the tests caught the planted bug, or the code is marked exempt.
_ACCEPTED = ('killed', 'skipped')


def uncaught(stats: dict[str, int]) -> dict[str, int]:
    """Every outcome that is not accepted, with its count. Empty means the gate passes."""
    outcomes = {outcome: count for outcome, count in stats.items() if outcome != 'total'}
    # The tool leaves the bugs it never tried out of its report: they only show against the total.
    outcomes['not tried'] = stats['total'] - sum(outcomes.values())
    return {outcome: count for outcome, count in outcomes.items() if outcome not in _ACCEPTED and count > 0}


def _results() -> str:
    """What the tool says happened to each planted bug. Only asked for when something got through."""
    return subprocess.run(['mutmut', 'results', '--all', 'true'], stdout=subprocess.PIPE, text=True).stdout


def _planted_by_file(mutants: Path) -> dict[str, list[str]]:
    """The bugs the tool planted in each file, from its own lists in the mutants folder."""
    found: dict[str, list[str]] = {}
    for meta in sorted(mutants.rglob('*.py.meta')):
        found[meta.relative_to(mutants).as_posix().removesuffix('.meta')] = list(
            json.loads(meta.read_text())['exit_code_by_key']
        )
    return found


def named(mutants: Path) -> list[str]:
    """One line for each planted bug that got through, with its file, so a landing's log holds the names."""
    outcomes = dict(re.findall(r'(\S+): (.+)', _results()))
    lines = []
    for file, bugs in _planted_by_file(mutants).items():
        for bug in bugs:
            outcome = outcomes.get(bug, 'no result')
            if outcome not in _ACCEPTED:
                lines.append(f'  {file}: {bug}: {outcome}')
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('stats_json', type=Path)
    args = parser.parse_args(argv)

    stats: dict[str, int] = json.loads(args.stats_json.read_text())
    problems = uncaught(stats)
    caught = sum(stats.get(outcome, 0) for outcome in _ACCEPTED)
    print(f'Mutation testing: {caught} of {stats["total"]} planted bugs caught or exempt.')  # noqa: T201
    for outcome, count in problems.items():
        print(f'  {count} {outcome}. List them with: uv run mutmut results')  # noqa: T201
    if problems:
        for line in named(args.stats_json.parent):
            print(line)  # noqa: T201
    return 1 if problems else 0


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
