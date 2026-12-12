"""CRAP score per function: complexity squared, times (1 - coverage) cubed, plus complexity.

A function scores high when it is both complicated and poorly tested. With full coverage the
score equals the complexity; with no coverage a function of complexity 5 already scores 30.

Reads the JSON report from coverage.py and measures complexity with radon.

    python -m factory.crap .quality/coverage.json --max 10
"""

import argparse
import json
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from radon.visitors import Class, ComplexityVisitor, Function


@dataclass(frozen=True)
class FunctionScore:
    file: str
    name: str
    line: int
    complexity: int
    coverage: float
    crap: float


def crap(complexity: int, coverage: float) -> float:
    return complexity**2 * (1 - coverage) ** 3 + complexity


def score_source(file: str, source: str, report: dict[str, Any]) -> list[FunctionScore]:
    """Score every function in one file, given that file's entry from the coverage report."""
    executed, missing = _points(report, 'executed'), _points(report, 'missing')
    scores: list[FunctionScore] = []
    for function in _all_functions(ComplexityVisitor.from_code(source)):
        lines = range(function.lineno, function.endline + 1)
        hit = sum(1 for line in executed if line in lines)
        missed = sum(1 for line in missing if line in lines)
        coverage = hit / (hit + missed) if hit + missed else 1.0
        scores.append(
            FunctionScore(
                file=file,
                name=function.fullname,
                line=function.lineno,
                complexity=function.complexity,
                coverage=coverage,
                crap=crap(function.complexity, coverage),
            )
        )
    return scores


def score_report(report: dict[str, Any], root: Path) -> list[FunctionScore]:
    """Score every function in every file of a coverage report. Paths in it are relative to root."""
    return [
        score
        for file, file_report in sorted(report['files'].items())
        for score in score_source(file, (root / file).read_text(), file_report)
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('coverage_json', type=Path)
    parser.add_argument('--max', type=float, default=10.0, dest='limit')
    parser.add_argument('--root', type=Path, default=Path('.'))
    args = parser.parse_args(argv)

    scores = score_report(json.loads(args.coverage_json.read_text()), args.root)
    worst = sorted(scores, key=lambda score: score.crap, reverse=True)
    over = [score for score in worst if score.crap > args.limit]
    for score in over:
        print(  # noqa: T201
            f'{score.file}:{score.line} {score.name}: CRAP {score.crap:.1f} '
            f'(complexity {score.complexity}, coverage {score.coverage:.0%}). '
            'Add tests for the untested paths or split the function.'
        )
    highest = f'{worst[0].crap:.1f}' if worst else 'n/a'
    print(f'CRAP: {len(scores)} functions, highest {highest}, limit {args.limit:g}, over the limit: {len(over)}')  # noqa: T201
    return 1 if over else 0


def _points(report: dict[str, Any], kind: str) -> list[int]:
    """One entry per measured line and per measured branch, each as the line it sits on.

    coverage.py writes a branch that leaves a function with negative line numbers.
    """
    branch_lines = [abs(source) for source, _ in report.get(f'{kind}_branches', [])]
    return [*report.get(f'{kind}_lines', []), *branch_lines]


def _all_functions(visitor: ComplexityVisitor) -> Iterator[Function]:
    """Every function and method in a file, including nested ones."""
    yield from _with_closures(visitor.functions)
    for cls in _with_inner_classes(visitor.classes):
        yield from _with_closures(cls.methods)


def _with_closures(functions: Iterable[Function]) -> Iterator[Function]:
    for function in functions:
        yield function
        yield from _with_closures(function.closures)


def _with_inner_classes(classes: Iterable[Class]) -> Iterator[Class]:
    for cls in classes:
        yield cls
        yield from _with_inner_classes(cls.inner_classes)


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
