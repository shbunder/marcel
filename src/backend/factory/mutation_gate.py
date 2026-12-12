"""Fail unless every planted bug was caught.

Mutation testing changes the code in small ways (a planted bug) and reruns the tests. A planted
bug the tests do not notice means the tests are not really checking that code.

Run `mutmut run` and `mutmut export-cicd-stats` first, then:

    python -m factory.mutation_gate mutants/mutmut-cicd-stats.json
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

# Outcomes that are fine: the tests caught the planted bug, or the code is marked exempt.
_ACCEPTED = ('killed', 'skipped')


def uncaught(stats: dict[str, int]) -> dict[str, int]:
    """Every outcome that is not accepted, with its count. Empty means the gate passes."""
    ignored = (*_ACCEPTED, 'total')
    return {outcome: count for outcome, count in stats.items() if outcome not in ignored and count > 0}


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
    return 1 if problems else 0


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
