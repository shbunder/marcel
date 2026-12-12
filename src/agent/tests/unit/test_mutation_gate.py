import json
from pathlib import Path

import pytest

from factory.mutation_gate import main, uncaught

CLEAN = {'killed': 325, 'survived': 0, 'total': 326, 'no_tests': 0, 'skipped': 1, 'suspicious': 0, 'timeout': 0}


def _stats_file(tmp_path: Path, stats: dict[str, int]) -> str:
    path = tmp_path / 'stats.json'
    path.write_text(json.dumps(stats))
    return str(path)


def test_killed_and_exempt_bugs_are_fine() -> None:
    assert uncaught(CLEAN) == {}


@pytest.mark.parametrize('outcome', ['survived', 'no_tests', 'suspicious', 'timeout', 'segfault'])
def test_any_other_outcome_is_a_problem(outcome: str) -> None:
    assert uncaught({**CLEAN, outcome: 1}) == {outcome: 1}


def test_passes_when_everything_was_caught(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([_stats_file(tmp_path, CLEAN)]) == 0
    assert capsys.readouterr().out == 'Mutation testing: 326 of 326 planted bugs caught or exempt.\n'


def test_a_report_without_exempt_bugs_still_adds_up(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([_stats_file(tmp_path, {'killed': 3, 'total': 3})]) == 0
    assert capsys.readouterr().out == 'Mutation testing: 3 of 3 planted bugs caught or exempt.\n'


def test_fails_and_says_what_got_through(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stats = {'killed': 320, 'survived': 4, 'total': 326, 'skipped': 0, 'timeout': 2}

    assert main([_stats_file(tmp_path, stats)]) == 1
    assert capsys.readouterr().out == (
        'Mutation testing: 320 of 326 planted bugs caught or exempt.\n'
        '  4 survived. List them with: uv run mutmut results\n'
        '  2 timeout. List them with: uv run mutmut results\n'
    )
