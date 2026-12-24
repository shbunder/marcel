import json
import os
from pathlib import Path

import pytest

from factory import mutation_gate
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


def test_fails_and_says_how_many_were_never_tried(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """MAR-297: the tool leaves bugs it never tried out of its report, so they only show against the total."""
    stats = {'killed': 3600, 'skipped': 11, 'survived': 2, 'timeout': 1, 'total': 5543}

    assert main([_stats_file(tmp_path, stats)]) == 1
    assert capsys.readouterr().out == (
        'Mutation testing: 3611 of 5543 planted bugs caught or exempt.\n'
        '  2 survived. List them with: uv run mutmut results\n'
        '  1 timeout. List them with: uv run mutmut results\n'
        '  1929 not tried. List them with: uv run mutmut results\n'
    )


def test_one_bug_never_tried_is_enough_to_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([_stats_file(tmp_path, {'killed': 2, 'total': 3})]) == 1
    assert '  1 not tried.' in capsys.readouterr().out


ONE, TWO = 'app.a.x_one__mutmut_1', 'app.a.x_two__mutmut_1'


def _landing_with_names(tmp_path: Path, stats: dict[str, int]) -> str:
    """The stats file the full run writes, beside the tool's list of planted bugs for each file (mutants/)."""
    mutants = tmp_path / 'mutants'
    (mutants / 'app').mkdir(parents=True)
    (mutants / 'app/a.py.meta').write_text(json.dumps({'exit_code_by_key': {ONE: None, TWO: None}}))
    path = mutants / 'mutmut-cicd-stats.json'
    path.write_text(json.dumps(stats))
    return str(path)


def test_names_each_bug_that_got_through_with_its_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """MAR-133: a landing's log must hold the names. Each bug that survived is listed with its file."""
    monkeypatch.setattr(mutation_gate, '_results', lambda: f'{ONE}: survived\n{TWO}: killed\n')
    stats = {'killed': 1, 'survived': 1, 'total': 2}

    assert main([_landing_with_names(tmp_path, stats)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        'Mutation testing: 1 of 2 planted bugs caught or exempt.',
        '  1 survived. List them with: uv run mutmut results',
        f'  app/a.py: {ONE}: survived',
    ]


def test_a_bug_with_no_result_is_named_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mutation_gate, '_results', lambda: f'{TWO}: killed\n')
    stats = {'killed': 1, 'no_tests': 1, 'total': 2}

    assert main([_landing_with_names(tmp_path, stats)]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f'  app/a.py: {ONE}: no result'


def test_a_clean_run_asks_for_no_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def never() -> str:
        raise AssertionError('the names are only asked for when something got through')

    monkeypatch.setattr(mutation_gate, '_results', never)
    stats = {'killed': 2, 'total': 2}

    assert main([_landing_with_names(tmp_path, stats)]) == 0
    assert capsys.readouterr().out == 'Mutation testing: 2 of 2 planted bugs caught or exempt.\n'


def test_the_names_come_from_the_tools_results_listing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The stand-in tool echoes the name it was called by and its arguments, so the exact command is pinned:
    `mutmut results --all true`, called by that name. A planted bug that calls `MUTMUT` finds the same file on a
    Mac (its disk ignores letter case), so a second stand-in named MUTMUT sits beside the first here: on such a disk
    the two are one file, and only the name sent tells them apart (MAR-172).

    Other stand-ins in factory/ tests, looked at for the same gap (MAR-172): plant.py's mutmut stand-in echoes its
    name (test_plant.py) and is fine; image.py's tar is checked by the name sent (test_image.py) and its FETCH_HEAD
    by the words sent (test_image.py); image.py's docker stand-in echoed only its arguments and now echoes its name
    (test_image.py); land.py's FETCH_HEAD had no such check and now has one (test_land.py)."""
    bin_folder = tmp_path / 'bin'
    bin_folder.mkdir()
    for name in ('mutmut', 'MUTMUT'):
        (bin_folder / name).write_text('#!/bin/sh\necho "$(basename "$0") $*"\n')
        (bin_folder / name).chmod(0o755)
    monkeypatch.setenv('PATH', f'{bin_folder}{os.pathsep}{os.environ["PATH"]}')

    assert mutation_gate._results() == 'mutmut results --all true\n'
