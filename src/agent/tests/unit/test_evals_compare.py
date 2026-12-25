"""Comparing a real-model run with the last full run (MAR-285), on made-up runs: no test reaches Claude."""

import json
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from tests.evals import run
from tests.evals.compare import main
from tests.evals.run import Outcome, Result, Task
from tests.evals.tasks import TASKS

P, F, S = 'passed', 'FAILED', 'stopped'


def kept(runs: Path, name: str, tasks: Mapping[str, Sequence[str]], *, times: int = 1, full: bool = True) -> Path:
    """A run as the runner keeps it: each task with the status of each of its runs."""
    folder = runs / name
    folder.mkdir(parents=True)
    for task, statuses in tasks.items():
        for time, status in enumerate(statuses, 1):
            failed = [f'{task} went wrong'] if status == F else []
            said = {'task': task, 'status': status, 'failed': failed, 'dollars': '0.0100'}
            (folder / f'{task}-{time}.json').write_text(json.dumps(said))
    (folder / 'run.json').write_text(json.dumps({'full': full, 'times': times, 'tasks': list(tasks)}))
    return folder


def test_the_tasks_that_passed_last_time_and_fail_now_are_listed_and_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kept(
        tmp_path, '2026-12-17', {'mails': [P, P, P], 'reads': [P, P, P], 'adds': [F, P, P], 'finds': [F, F, F]}, times=3
    )
    now = kept(
        tmp_path,
        '2026-12-24',
        {'mails': [P, F, F], 'reads': [P, P, P], 'adds': [P, P, P], 'finds': [F, F, P], 'plans': [F, F, F]},
        times=3,
    )

    status = main(['--runs', str(tmp_path)])

    summary = (now / 'summary.md').read_text()
    assert status == 1, 'a task got worse'
    assert capsys.readouterr().out == summary + f'\nKept in {now / "summary.md"}\n'
    assert summary == (
        '# Run 2026-12-24 compared with 2026-12-17\n'
        '\n'
        'A task passes when every one of its runs passed.\n'
        '\n'
        '- Passed: 2 of 5 (3 runs each); last time 2 of 4 (3 runs each)\n'
        '- Cost: $0.1500\n'
        '\n'
        '## Passed last time, fails now: 1\n'
        '\n'
        '- mails: failed 2 of 3 (mails went wrong)\n'
        '\n'
        '## Failed last time, passes now: 1\n'
        '\n'
        '- adds\n'
        '\n'
        '## Passed or failed last time, not finished now: 0\n'
        '\n'
        '## Not in the last run: 1\n'
        '\n'
        '- plans: FAILED\n'
    )


def test_it_compares_with_the_last_full_run_and_not_with_a_smaller_or_unfinished_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kept(tmp_path, '1', {'mails': [F]})
    kept(tmp_path, '2', {'mails': [P]})
    kept(tmp_path, '3', {'mails': [F]}, full=False)
    (tmp_path / '4').mkdir()
    kept(tmp_path, '5', {'mails': [F]})
    kept(tmp_path, '6', {'mails': [P]})

    assert main(['5', '--runs', str(tmp_path)]) == 1

    assert '# Run 5 compared with 2\n' in capsys.readouterr().out


def test_a_task_the_cap_cut_short_did_not_get_worse_unless_a_run_of_it_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kept(tmp_path, '1', {'mails': [P, P], 'reads': [P, P], 'adds': [P, P]}, times=2)
    kept(tmp_path, '2', {'mails': [P, S], 'reads': [P]}, times=2, full=False)

    assert main(['--runs', str(tmp_path)]) == 0

    said = capsys.readouterr().out
    assert 'fails now: 0\n' in said
    assert 'not finished now: 3\n\n- adds\n- mails\n- reads\n' in said

    kept(tmp_path, '3', {'mails': [F, S]}, times=2, full=False)
    assert main(['--runs', str(tmp_path)]) == 1


def test_the_last_run_can_be_one_kept_in_another_copy_of_the_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    last = kept(tmp_path / 'elsewhere', '1', {'mails': [P]})
    kept(tmp_path / 'here', '2', {'mails': [F]})

    assert main(['--runs', str(tmp_path / 'here'), '--last', str(last)]) == 1
    assert '# Run 2 compared with 1\n' in capsys.readouterr().out


def test_an_answer_without_a_price_is_said_and_not_counted(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kept(tmp_path, '1', {'mails': [P]})
    now = kept(tmp_path, '2', {'mails': [P, P]}, times=2)
    unpriced = json.loads((now / 'mails-2.json').read_text()) | {'dollars': None}
    (now / 'mails-2.json').write_text(json.dumps(unpriced))

    main(['--runs', str(tmp_path)])

    assert '- Cost: $0.0100 (1 without a known price is not counted)\n' in capsys.readouterr().out


@pytest.mark.parametrize('names', [[], ['1']])
def test_with_nothing_to_compare_it_says_so(
    tmp_path: Path, names: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    for name in names:
        kept(tmp_path, name, {'mails': [P]})

    with pytest.raises(SystemExit) as stopped:
        main(['--runs', str(tmp_path)])

    assert stopped.value.code == 2
    assert 'no ' in capsys.readouterr().err


@pytest.mark.parametrize('argv', [['9'], ['--last', 'nowhere']])
def test_a_run_that_is_not_there_is_refused(
    tmp_path: Path, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    kept(tmp_path, '1', {'mails': [P]})

    with pytest.raises(SystemExit) as stopped:
        main([*argv, '--runs', str(tmp_path)])

    assert stopped.value.code == 2
    assert 'is no finished run' in capsys.readouterr().err


@pytest.mark.parametrize(
    ('only', 'stopped', 'full'),
    [([], False, True), ([], True, False), (['--only', TASKS[0].name], False, False)],
)
def test_the_runner_keeps_whether_a_run_was_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only: list[str], stopped: bool, full: bool
) -> None:
    def every_task_passes(tasks: Sequence[Task], **_: object) -> list[Result]:
        nothing = Outcome(replies=(), endings=(), tools=(), memory={}, files={})
        return [
            Result(task=task.name, failed=(), outcome=nothing, answers=(), dollars=Decimal(0), capped=stopped)
            for task in tasks
        ]

    monkeypatch.chdir(tmp_path)
    # Its own model, whatever the environment says: the tests also run as another provider.
    monkeypatch.setenv('MARCEL_MODEL', 'anthropic:claude-opus-5-5')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'not-a-key')
    monkeypatch.setattr(run, 'run_all', every_task_passes)

    run.main(['--spend', '1', *only])

    [record] = (tmp_path / '.quality' / 'evals').glob('*/run.json')
    assert json.loads(record.read_text()) == {
        'full': full,
        'times': 1,
        'tasks': [TASKS[0].name] if only else [task.name for task in TASKS],
    }
