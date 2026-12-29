"""Proving what is on next, and promoting the proven commit to main: real git in throwaway folders, with a stand-in
for the planting, which takes minutes and runs mutmut."""

import itertools
import json
import os
from pathlib import Path

import pytest

from factory import mutation_gate, promote, prove
from factory.land import land_branches
from factory.promote import promote as run_promote
from factory.prove import PROVEN, file_of, plant_in_package, read_proven, tickets_of
from factory.prove import prove as run_prove
from tests.unit.test_land import (
    Repo,
    # Used by pytest, not by name: the tests stand in a throwaway folder, without the git settings of a commit hook.
    _away_from_the_real_repository,  # noqa: F401
    git,
)

ONE = 'src/agent/marcel_agent/one.py'


@pytest.fixture(autouse=True)
def _without_the_callers_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """A commit hook in a linked worktree runs these tests with GIT_INDEX_FILE set to that worktree's index, and the
    git in the throwaway repositories would use it (MAR-250). As test_land.py does, none of git's own is kept."""
    for name in [name for name in os.environ if name.startswith('GIT_')]:
        monkeypatch.delenv(name)


class Planter:
    """Stands in for mutmut: says whether the planting passed, and what it printed."""

    def __init__(self, passed: bool = True, printed: str = '') -> None:
        self.passed, self.printed = passed, printed
        self.asked: list[tuple[str, tuple[str, ...]]] = []

    def __call__(self, tree: Path, package: str, commands: tuple[str, ...]) -> tuple[bool, str]:
        self.asked.append((package, commands))
        return self.passed, self.printed


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


_NAMES = itertools.count()


def branch_with(repo: Repo, name: str, path: str, subject: str, base: str = 'origin/main') -> str:
    """A branch off `base` with one commit, whose message is `subject`."""
    git(repo.folder, 'checkout', '-b', name, base)
    file = repo.folder / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f'{name}\n')
    git(repo.folder, 'add', path)
    git(repo.folder, 'commit', '-m', subject)
    git(repo.folder, 'checkout', 'main')
    return name


def landed_on_next(repo: Repo, path: str = ONE, subject: str = 'MAR-7: the one') -> str:
    """Puts a change on next, as a landing does, and gives the commit next is at."""
    land_branches(repo.folder, [branch_with(repo, f'b{next(_NAMES)}', path, subject)], repo.check)
    return git(repo.origin, 'rev-parse', 'next')


def home(repo: Repo) -> Path:
    return repo.folder / '.git'


def test_nothing_new_on_next_is_said_and_nothing_is_planted(repo: Repo) -> None:
    planter = Planter()

    assert run_prove(repo.folder, planter) == 0
    assert planter.asked == []
    assert read_proven(home(repo)) is None


def test_a_proof_that_passes_is_written_down_for_the_commit_of_next(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    proven = landed_on_next(repo)
    planter = Planter()

    assert run_prove(repo.folder, planter) == 0

    assert planter.asked == [('src/agent', ('make -C src/agent mutation-changed PLANT_IN="marcel_agent/one.py"',))]
    record = read_proven(home(repo))
    assert record is not None
    assert (record['commit'], record['planted_in']) == (proven, ['src/agent/marcel_agent/one.py'])
    assert f'Proven: next is {proven[:8]}' in capsys.readouterr().out


def test_a_bug_no_test_noticed_is_named_with_its_file_and_its_tickets_and_nothing_is_written(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    landed_on_next(repo)
    planter = Planter(
        passed=False, printed='Mutation testing, only in x:\n  marcel_agent.one.x_ask__mutmut_3: survived\n'
    )

    assert run_prove(repo.folder, planter) == 1

    out = capsys.readouterr().out
    assert (
        'Not caught: marcel_agent.one.x_ask__mutmut_3 (survived) in src/agent/marcel_agent/one.py. Changed by: MAR-7'
    ) in out
    assert 'NOT proven' in out
    assert read_proven(home(repo)) is None


def _whole_package_report(mutants: Path, bugs: dict[str, str], capsys: pytest.CaptureFixture[str]) -> str:
    """What `make mutation` prints at its end when these bugs (name: file) survived, from the gate itself."""
    for bug, file in bugs.items():
        meta = mutants / f'{file}.meta'
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text(json.dumps({'exit_code_by_key': {bug: 0}}))
    stats = mutants / 'mutmut-cicd-stats.json'
    stats.write_text(json.dumps({'killed': 5, 'survived': len(bugs), 'total': 5 + len(bugs)}))
    capsys.readouterr()
    assert mutation_gate.main([str(stats)]) == 1
    return capsys.readouterr().out


def test_a_bug_missed_by_a_run_over_a_whole_package_is_named_with_its_file_and_its_tickets(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """MAR-326: that run ends in the report of mutation_gate.py, which puts the file before the bug. The file it
    says is the one used: the name of a bug in an `__init__.py` does not tell it."""
    bugs = {
        'marcel_agent.one.x_ask__mutmut_3': 'marcel_agent/one.py',
        'marcel_agent.x_start__mutmut_1': 'marcel_agent/__init__.py',
    }
    monkeypatch.setattr(mutation_gate, '_results', lambda: ''.join(f'    {bug}: survived\n' for bug in bugs))
    landed_on_next(repo)
    landed_on_next(repo, 'src/agent/marcel_agent/__init__.py', 'MAR-8: the start')
    landed_on_next(repo, 'src/agent/tests/conftest.py', 'MAR-9: every file is planted in')
    planter = Planter(passed=False, printed=_whole_package_report(tmp_path / 'mutants', bugs, capsys))

    assert run_prove(repo.folder, planter) == 1

    assert planter.asked == [('src/agent', ('make -C src/agent mutation',))]
    named = [line for line in capsys.readouterr().out.splitlines() if line.startswith('Not caught')]
    assert sorted(named) == [
        'Not caught: marcel_agent.one.x_ask__mutmut_3 (survived) in src/agent/marcel_agent/one.py. Changed by: MAR-7',
        'Not caught: marcel_agent.x_start__mutmut_1 (survived) in src/agent/marcel_agent/__init__.py. '
        'Changed by: MAR-8',
    ]


def test_a_planting_that_fails_without_naming_a_bug_is_said_so(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    landed_on_next(repo)

    assert run_prove(repo.folder, Planter(passed=False, printed='make: *** broke\n')) == 1

    out = capsys.readouterr().out
    assert 'The planting of src/agent failed. What it printed:' in out
    assert read_proven(home(repo)) is None


def test_a_change_with_no_ticket_in_its_commits_says_so(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    landed_on_next(repo, subject='no ticket here')

    run_prove(repo.folder, Planter(passed=False, printed='  marcel_agent.one.x_f__mutmut_1: survived\n'))

    assert 'Changed by: no ticket named in its commits' in capsys.readouterr().out


def test_a_planted_bug_in_a_file_that_was_not_reached_is_named_as_that_file(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    """MAR-327: plant.py names the file from the package's folder, and git knows it from the top of the repository."""
    landed_on_next(repo)

    code = run_prove(
        repo.folder,
        Planter(passed=False, printed='  marcel_agent/one.py: the planting did not get to this file\n'),
    )

    assert code == 1
    assert (
        'Not caught: marcel_agent/one.py (the planting did not get to this file) '
        'in src/agent/marcel_agent/one.py. Changed by: MAR-7\n' in capsys.readouterr().out
    )


def test_the_same_next_is_not_proven_twice(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    landed_on_next(repo)
    run_prove(repo.folder, Planter())
    planter = Planter()

    assert run_prove(repo.folder, planter) == 0

    assert planter.asked == []
    assert 'since it was proven' in capsys.readouterr().out


def test_a_change_to_words_only_is_proven_with_nothing_planted(repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    landed_on_next(repo, path='docs/board.md', subject='MAR-8: words')
    planter = Planter()

    assert run_prove(repo.folder, planter) == 0

    assert planter.asked == []
    assert 'no product file differs from main' in capsys.readouterr().out


def test_main_runs_the_proof_from_the_folder_it_is_started_in(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(repo.folder)

    assert prove.main([]) == 0
    assert 'Nothing new on next' in capsys.readouterr().out


def test_file_of_reads_a_bugs_module_name_and_puts_the_package_before_a_file() -> None:
    assert file_of('src/agent', 'marcel_agent.api.x_ask__mutmut_1') == 'src/agent/marcel_agent/api.py'
    assert file_of('src/agent', 'marcel_agent.api.xǁFooǁbar__mutmut_1') == 'src/agent/marcel_agent/api.py'
    assert file_of('src/kit', 'marcel_kit.serve.xǁServeǁrun__mutmut_12') == 'src/kit/marcel_kit/serve.py'
    assert file_of('src/kit', 'marcel_kit/serve.py') == 'src/kit/marcel_kit/serve.py'


def test_tickets_are_read_from_commit_messages_not_from_merges(repo: Repo) -> None:
    before = git(repo.folder, 'rev-parse', 'origin/main')
    landed_on_next(repo, subject='MAR-7: the one')
    git(repo.folder, 'fetch', 'origin')
    land_branches(repo.folder, [branch_with(repo, 'again', ONE, 'APP-TEST-1: again', 'origin/next')], repo.check)

    found = tickets_of(repo.folder, before, git(repo.origin, 'rev-parse', 'next'), ONE)

    assert found == ['APP-TEST-1', 'MAR-7']  # newest first, as git log gives them


def test_a_corrupt_record_is_no_proof(repo: Repo) -> None:
    (home(repo) / PROVEN).write_text('{not json')

    assert read_proven(home(repo)) is None


def test_the_planting_installs_then_plants_and_says_what_it_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(prove, '_INSTALL', ('true',))

    assert plant_in_package(tmp_path, 'src/agent', ('echo planted',)) == (True, 'planted\n')


def test_the_planting_that_cannot_install_fails_and_plants_nothing(tmp_path: Path) -> None:
    passed, printed = plant_in_package(tmp_path, 'src/agent', ('echo planted',))

    assert passed is False
    assert 'planted' not in printed


# ---- promote ----


def proven_next(repo: Repo) -> str:
    """Puts a change on next and proves it. Gives the commit that was proven."""
    landed_on_next(repo)
    assert run_prove(repo.folder, Planter()) == 0
    record = read_proven(home(repo))
    assert record is not None
    return str(record['commit'])


@pytest.fixture
def images(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Image building is docker's: this stands in for it and says what it was asked."""
    asked: list[list[str]] = []
    monkeypatch.setattr(promote.image, 'main', lambda argv: asked.append(argv) or 0)
    return asked


def test_promote_refuses_when_nothing_is_proven(
    repo: Repo, images: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_promote(repo.folder) == 1
    assert 'Nothing is proven yet' in capsys.readouterr().out
    assert images == []


def test_promote_moves_main_to_the_proven_commit_and_not_to_a_newer_one(repo: Repo, images: list[list[str]]) -> None:
    proven = proven_next(repo)
    landed_on_next(repo, path='src/agent/marcel_agent/two.py', subject='MAR-9: two')

    assert run_promote(repo.folder) == 0

    assert git(repo.origin, 'rev-parse', 'main') == proven
    assert git(repo.origin, 'rev-parse', 'next') != proven
    assert images == [['--after-landing']]


def test_promote_takes_the_commit_named_when_it_is_the_proven_one(repo: Repo, images: list[list[str]]) -> None:
    proven = proven_next(repo)

    assert run_promote(repo.folder, proven[:8]) == 0
    assert git(repo.origin, 'rev-parse', 'main') == proven


def test_promote_refuses_any_other_commit(
    repo: Repo, images: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    proven_next(repo)
    before = git(repo.origin, 'rev-parse', 'main')
    landed_on_next(repo, path='src/agent/marcel_agent/two.py', subject='MAR-9: two')
    newer = git(repo.origin, 'rev-parse', 'next')

    assert run_promote(repo.folder, newer[:8]) == 1
    assert run_promote(repo.folder, 'nope') == 1
    assert 'Refused' in capsys.readouterr().out
    assert git(repo.origin, 'rev-parse', 'main') == before


def test_promote_does_nothing_when_main_is_the_proven_commit(
    repo: Repo, images: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    proven = proven_next(repo)
    assert run_promote(repo.folder) == 0

    assert run_promote(repo.folder) == 0
    assert 'Nothing to promote' in capsys.readouterr().out
    assert git(repo.origin, 'rev-parse', 'main') == proven


def test_promote_refuses_to_move_main_backwards_or_sideways(
    repo: Repo, images: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    proven_next(repo)
    git(repo.folder, 'checkout', '-b', 'theirs', 'origin/main')
    (repo.folder / 'src/agent/theirs.py').write_text('theirs\n')
    git(repo.folder, 'add', 'src/agent/theirs.py')
    git(repo.folder, 'commit', '-m', 'theirs')
    git(repo.folder, 'push', 'origin', 'theirs:main')
    before = git(repo.origin, 'rev-parse', 'main')

    assert run_promote(repo.folder) == 1

    assert 'Promotion only moves main forward' in capsys.readouterr().out
    assert git(repo.origin, 'rev-parse', 'main') == before
    assert images == []


def test_promote_says_what_github_refused(
    repo: Repo, images: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    proven_next(repo)
    refuse = repo.origin / 'hooks' / 'pre-receive'
    refuse.write_text('#!/bin/sh\necho "main is protected" >&2\nexit 1\n')
    refuse.chmod(0o755)

    assert run_promote(repo.folder) == 1
    assert 'Refused by GitHub' in capsys.readouterr().out
    assert images == []


def test_promote_main_is_started_from_the_folder_it_is_in(
    repo: Repo, images: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo.folder)

    assert promote.main([]) == 1
