import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from factory.crap import FunctionScore, crap, main, score_report, score_source

SOURCE = """\
def simple():
    return 1


def branchy(a, b):
    if a:
        return 1
    if b:
        return 2
    return 3


class Thing:
    def method(self, x):
        def helper(y):
            return y or 0

        return helper(x)

    class Inner:
        def deep(self):
            return 1
"""


def test_full_coverage_scores_the_complexity_itself() -> None:
    assert crap(complexity=7, coverage=1.0) == 7


def test_no_coverage_scores_complexity_squared_plus_complexity() -> None:
    assert crap(complexity=5, coverage=0.0) == 30


def test_half_coverage_follows_the_formula() -> None:
    assert crap(complexity=4, coverage=0.5) == 4**2 * 0.5**3 + 4


@given(complexity=st.integers(1, 50), low=st.floats(0, 1), high=st.floats(0, 1))
def test_more_coverage_never_scores_worse(complexity: int, low: float, high: float) -> None:
    low, high = sorted((low, high))

    assert crap(complexity, high) <= crap(complexity, low)


def test_finds_functions_methods_nested_functions_and_inner_classes() -> None:
    scores = score_source('thing.py', SOURCE, {})

    assert [(score.name, score.line) for score in scores] == [
        ('simple', 1),
        ('branchy', 5),
        ('Thing.method', 14),
        ('helper', 15),
        ('Inner.deep', 21),
    ]


def test_a_function_with_nothing_measured_counts_as_covered() -> None:
    [simple, *_] = score_source('thing.py', SOURCE, {})

    assert simple == FunctionScore(file='thing.py', name='simple', line=1, complexity=1, coverage=1.0, crap=1.0)


def test_coverage_counts_lines_and_branches_inside_the_function_only() -> None:
    report = {
        # Line 2 belongs to simple(); lines 6-10 to branchy().
        'executed_lines': [2, 6, 7],
        'missing_lines': [8, 9, 10],
        'executed_branches': [[6, 7]],
        'missing_branches': [[6, 8], [8, 9], [8, 10]],
    }

    simple, branchy, *_ = score_source('thing.py', SOURCE, report)

    assert simple.coverage == 1.0
    assert branchy.complexity == 3
    assert branchy.coverage == 3 / 9
    assert branchy.crap == crap(3, 3 / 9)


def test_as_many_lines_run_as_missed_is_half_coverage() -> None:
    _, branchy, *_ = score_source('thing.py', SOURCE, {'executed_lines': [6], 'missing_lines': [7]})

    assert branchy.coverage == 0.5


def test_a_branch_leaving_the_function_is_counted_by_its_first_line() -> None:
    # coverage.py writes an exit from a function as a negative line number.
    report = {'executed_lines': [], 'missing_lines': [], 'executed_branches': [[-5, -10]], 'missing_branches': []}

    _, branchy, *_ = score_source('thing.py', SOURCE, report)

    assert branchy.coverage == 1.0


def test_the_boundary_lines_of_a_function_belong_to_it() -> None:
    first_and_last = {'executed_lines': [5, 10], 'missing_lines': [4, 11]}

    _, branchy, *_ = score_source('thing.py', SOURCE, first_and_last)

    assert branchy.coverage == 1.0


def _write_project(tmp_path: Path, missing_lines: list[int]) -> Path:
    (tmp_path / 'pkg').mkdir()
    (tmp_path / 'pkg' / 'thing.py').write_text(SOURCE)
    (tmp_path / 'pkg' / 'other.py').write_text('def other():\n    return 1\n')
    report = {
        'files': {
            'pkg/thing.py': {'executed_lines': [6], 'missing_lines': missing_lines},
            'pkg/other.py': {'executed_lines': [2], 'missing_lines': []},
        }
    }
    coverage_json = tmp_path / 'coverage.json'
    coverage_json.write_text(json.dumps(report))
    return coverage_json


def test_scores_every_file_in_the_report_in_name_order(tmp_path: Path) -> None:
    coverage_json = _write_project(tmp_path, missing_lines=[])

    scores = score_report(json.loads(coverage_json.read_text()), tmp_path)

    assert [score.file for score in scores] == ['pkg/other.py', *['pkg/thing.py'] * 5]


def test_passes_when_every_function_is_within_the_limit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    coverage_json = _write_project(tmp_path, missing_lines=[])

    assert main([str(coverage_json), '--root', str(tmp_path), '--max', '3']) == 0
    assert capsys.readouterr().out == 'CRAP: 6 functions, highest 3.0, limit 3, over the limit: 0\n'


def test_fails_and_names_the_function_that_is_over_the_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # branchy() has complexity 3; with 1 of 5 measured lines run it scores 3*3 * 0.8**3 + 3 = 7.6.
    coverage_json = _write_project(tmp_path, missing_lines=[7, 8, 9, 10])

    assert main([str(coverage_json), '--root', str(tmp_path), '--max', '7.5']) == 1
    assert capsys.readouterr().out == (
        'pkg/thing.py:5 branchy: CRAP 7.6 (complexity 3, coverage 20%). '
        'Add tests for the untested paths or split the function.\n'
        'CRAP: 6 functions, highest 7.6, limit 7.5, over the limit: 1\n'
    )


def test_a_score_exactly_on_the_limit_passes(tmp_path: Path) -> None:
    coverage_json = _write_project(tmp_path, missing_lines=[])

    assert main([str(coverage_json), '--root', str(tmp_path), '--max', '3']) == 0
    assert main([str(coverage_json), '--root', str(tmp_path), '--max', '2.9']) == 1


def test_the_limit_defaults_to_ten_and_the_root_to_the_current_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    coverage_json = _write_project(tmp_path, missing_lines=[])
    monkeypatch.chdir(tmp_path)

    assert main([str(coverage_json)]) == 0
    assert 'limit 10,' in capsys.readouterr().out


def test_an_empty_report_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    coverage_json = tmp_path / 'coverage.json'
    coverage_json.write_text('{"files": {}}')

    assert main([str(coverage_json)]) == 0
    assert capsys.readouterr().out == 'CRAP: 0 functions, highest n/a, limit 10, over the limit: 0\n'
