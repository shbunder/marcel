"""Landing finished branches: real git in throwaway folders, with a stand-in for the slow checks."""

import fcntl
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from factory import land
from factory.land import AGENT, APP, KIT, Report, checks_for, land_branches, main, run_checks


def git(folder: Path, *words: str) -> str:
    done = subprocess.run(['git', *words], cwd=folder, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def commit(folder: Path, path: str, text: str) -> None:
    file = folder / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    git(folder, 'add', path)
    git(folder, 'commit', '-m', f'change {path}')


class Repo:
    """A main folder with an origin, and what the stand-in checks saw."""

    def __init__(self, folder: Path) -> None:
        self.origin = folder / 'origin.git'
        self.folder = folder / 'marcel'
        git(folder, 'init', '--bare', '-b', 'main', str(self.origin))
        git(folder, 'clone', str(self.origin), str(self.folder))
        self.make_mine(self.folder)
        git(self.folder, 'checkout', '-B', 'main')
        commit(self.folder, '.gitignore', '.claude/\n')
        commit(self.folder, 'src/agent/shared.py', 'start\n')
        git(self.folder, 'push', 'origin', 'main')
        self.seen: list[tuple[tuple[str, ...], frozenset[str]]] = []
        self.before_verdict: Callable[[], None] = lambda: None

    @staticmethod
    def make_mine(folder: Path) -> None:
        git(folder, 'config', 'user.name', 'Test')
        git(folder, 'config', 'user.email', 'test@example.com')

    def branch(self, name: str, path: str, text: str = 'new\n') -> str:
        git(self.folder, 'checkout', '-b', name, 'origin/main')
        commit(self.folder, path, text)
        git(self.folder, 'checkout', 'main')
        return name

    def push_to_main(self, path: str) -> None:
        """Somebody else puts a change on main, from a folder of their own."""
        other = self.origin.parent / f'other-{path.replace("/", "-")}'
        git(self.origin.parent, 'clone', str(self.origin), str(other))
        self.make_mine(other)
        commit(other, path, 'theirs\n')
        git(other, 'push', 'origin', 'main')

    def check(self, tree: Path, checks: tuple[str, ...]) -> bool:
        """The stand-in: a tree with a file called bad-something fails."""
        assert str(tree) == str(self.folder / '.claude/worktrees/landing')
        files = frozenset(path.name for path in tree.rglob('*.py'))
        self.seen.append((checks, files))
        self.before_verdict()
        self.before_verdict = lambda: None
        return not any(name.startswith('bad') for name in files)

    def on_main(self) -> set[str]:
        return set(git(self.origin, 'ls-tree', '-r', '--name-only', 'main').splitlines())


@pytest.fixture(autouse=True)
def _away_from_the_real_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A planted bug can make the script run git in the folder the tests are started from. On
    2026-12-17 that undid a builder's unfinished work, so the tests stand in a throwaway folder."""
    monkeypatch.chdir(tmp_path)
    for name in [name for name in os.environ if name.startswith('GIT_')]:
        monkeypatch.delenv(name)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


@pytest.mark.parametrize(
    ('files', 'checks'),
    [
        (['project/board.md', 'docs/x.md', 'CLAUDE.md'], ()),
        (['src/agent/marcel_agent/api.py'], (AGENT,)),
        (['src/ios/Marcel/App.swift', 'README.md'], (APP,)),
        # The agent's tests start real kit services; the kit runs the agent's factory scripts.
        (['src/kit/marcel_kit/serve.py'], (KIT, AGENT)),
        (['src/agent/factory/crap.py'], (KIT, AGENT)),
        (['src/ios/x', 'src/kit/x'], (KIT, AGENT, APP)),
    ],
)
def test_what_changed_decides_what_is_checked(files: list[str], checks: tuple[str, ...]) -> None:
    assert checks_for(files) == checks


def test_finished_branches_are_checked_once_together_and_land(repo: Repo) -> None:
    one, two = repo.branch('one', 'src/agent/one.py'), repo.branch('two', 'src/agent/two.py')

    report = land_branches(repo.folder, [one, two], repo.check)

    assert repo.seen == [((AGENT,), frozenset({'shared.py', 'one.py', 'two.py'}))]
    assert {'src/agent/one.py', 'src/agent/two.py'} <= repo.on_main()
    assert report.landed == ('one', 'two')
    assert report.lines() == ['landed: one', 'landed: two']
    assert git(repo.origin, 'log', '--merges', '--format=%s', 'main').splitlines() == ['Land two', 'Land one']


def test_a_branch_that_fails_is_found_and_the_others_land(repo: Repo) -> None:
    names = [repo.branch(name, f'src/agent/{name}.py') for name in ('one', 'bad', 'two')]

    report = land_branches(repo.folder, names, repo.check)

    assert (sorted(report.landed), report.failed, report.clashed) == (['one', 'two'], ('bad',), ())
    assert 'FAILED the checks: bad' in report.lines()
    assert 'src/agent/bad.py' not in repo.on_main()
    assert {'src/agent/one.py', 'src/agent/two.py'} <= repo.on_main()


def test_a_branch_that_clashes_is_named_and_the_others_land(repo: Repo) -> None:
    repo.branch('one', 'src/agent/shared.py', 'one\n')
    repo.branch('two', 'src/agent/shared.py', 'two\n')
    repo.branch('three', 'src/agent/three.py')

    report = land_branches(repo.folder, ['one', 'two', 'three'], repo.check)

    assert (report.landed, report.failed, report.clashed) == (('one', 'three'), (), ('two',))
    assert 'CLASHES with main or a branch before it: two' in report.lines()
    assert git(repo.origin, 'show', 'main:src/agent/shared.py') == 'one'


def test_a_branch_that_clashes_alone_is_named(repo: Repo) -> None:
    repo.branch('one', 'src/agent/shared.py', 'one\n')
    repo.push_to_main('src/agent/shared.py')

    assert land_branches(repo.folder, ['one'], repo.check) == Report(clashed=('one',))
    assert repo.seen == []


def test_every_kind_of_trouble_in_one_landing_is_told(repo: Repo) -> None:
    repo.branch('one', 'src/agent/shared.py', 'one\n')
    repo.branch('clash', 'src/agent/shared.py', 'two\n')
    repo.branch('bad', 'src/agent/bad.py')
    repo.branch('worse', 'src/agent/bad-too.py')

    report = land_branches(repo.folder, ['one', 'clash', 'bad', 'worse'], repo.check)

    assert report == Report(landed=('one',), failed=('bad', 'worse'), clashed=('clash',))


def test_with_two_branches_the_good_one_still_lands(repo: Repo) -> None:
    names = [repo.branch('bad', 'src/agent/bad.py'), repo.branch('one', 'src/agent/one.py')]

    assert land_branches(repo.folder, names, repo.check) == Report(landed=('one',), failed=('bad',))


def test_a_branch_that_fails_alone_is_not_checked_twice(repo: Repo) -> None:
    land_branches(repo.folder, [repo.branch('bad', 'src/agent/bad.py')], repo.check)

    assert len(repo.seen) == 1


def test_other_branches_on_github_are_not_taken_for_main(repo: Repo) -> None:
    repo.branch('a-draft', 'src/agent/draft.py')
    git(repo.folder, 'push', 'origin', 'a-draft')

    land_branches(repo.folder, [repo.branch('one', 'src/agent/one.py')], repo.check)

    assert 'draft.py' not in repo.seen[0][1]


def test_reports_add_up() -> None:
    both = Report(('a',), ('b',), ('c',), ('d',)) + Report(('e',), ('f',), ('g',), ('h',))

    assert both == Report(('a', 'e'), ('b', 'f'), ('c', 'g'), ('d', 'h'))


def test_a_change_to_the_board_lands_without_checks(repo: Repo) -> None:
    report = land_branches(repo.folder, [repo.branch('words', 'project/board.md')], repo.check)

    assert (repo.seen, report.landed) == ([], ('words',))


def test_words_added_to_main_meanwhile_do_not_undo_a_passed_check(repo: Repo) -> None:
    repo.branch('one', 'src/agent/one.py')
    repo.before_verdict = lambda: repo.push_to_main('project/board.md')

    report = land_branches(repo.folder, ['one'], repo.check)

    assert (len(repo.seen), report.landed) == (1, ('one',))
    assert {'project/board.md', 'src/agent/one.py'} <= repo.on_main()
    assert git(repo.origin, 'log', '-1', '--format=%s', 'main') == 'Land on the newest main'


def test_code_added_to_main_meanwhile_is_checked_together_with_the_branch(repo: Repo) -> None:
    repo.branch('one', 'src/agent/one.py')
    repo.before_verdict = lambda: repo.push_to_main('src/agent/theirs.py')

    report = land_branches(repo.folder, ['one'], repo.check)

    assert [files >= {'one.py', 'theirs.py'} for _, files in repo.seen] == [False, True]
    assert report.landed == ('one',)


def test_it_gives_up_when_main_never_stands_still(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.branch('one', 'src/agent/one.py')
    numbers = iter(range(9))

    def check(tree: Path, checks: tuple[str, ...]) -> bool:
        repo.push_to_main(f'src/agent/theirs{next(numbers)}.py')
        return True

    report = land_branches(repo.folder, ['one'], check)

    assert (next(numbers), report.landed, report.unsettled) == (3, (), ('one',))
    assert report.lines() == ['NOT landed, main kept changing, try again: one']


def test_what_an_earlier_landing_left_behind_is_not_tested(repo: Repo) -> None:
    land_branches(repo.folder, [repo.branch('one', 'src/agent/one.py')], repo.check)
    tree = repo.folder / '.claude/worktrees/landing'
    (tree / 'src/agent/leftover.py').write_text('')
    (tree / 'src/agent/shared.py').write_text('half a change')

    report = land_branches(repo.folder, [repo.branch('two', 'src/agent/two.py')], repo.check)

    assert report.landed == ('two',)
    assert 'leftover.py' not in repo.seen[-1][1]
    assert (tree / 'src/agent/shared.py').read_text() == 'start\n'


def test_the_folders_people_work_in_are_left_alone(repo: Repo) -> None:
    repo.branch('one', 'src/agent/one.py')
    (repo.folder / 'src/agent/shared.py').write_text('unfinished')

    land_branches(repo.folder, ['one'], repo.check)

    assert (repo.folder / 'src/agent/shared.py').read_text() == 'unfinished'
    assert git(repo.folder, 'branch', '--show-current') == 'main'
    assert git(repo.folder, 'branch', '--format=%(refname:short)').split() == ['main', 'one']


def test_it_can_be_started_from_a_builders_copy(repo: Repo) -> None:
    repo.branch('one', 'src/agent/one.py')
    git(repo.folder, 'worktree', 'add', '.claude/worktrees/a', 'one')

    land_branches(repo.folder / '.claude/worktrees/a/src', ['one'], repo.check)

    assert (repo.folder / '.claude/worktrees/landing/src/agent/one.py').exists()


def test_run_from_a_git_hook_it_still_uses_its_own_folder(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.branch('one', 'src/agent/one.py')
    monkeypatch.setenv('GIT_DIR', str(repo.folder / 'nowhere'))
    monkeypatch.setenv('GIT_INDEX_FILE', str(repo.folder / 'nowhere'))

    assert land_branches(repo.folder, ['one'], repo.check).landed == ('one',)


def test_two_landings_do_not_run_at_once(repo: Repo) -> None:
    repo.branch('one', 'src/agent/one.py')
    with (repo.folder / '.git/marcel-landing.lock').open('w') as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(SystemExit, match=r'^Another landing is running\. Try again when it is done\.$'):
            land_branches(repo.folder, ['one'], repo.check)
    assert repo.seen == []


def test_a_branch_that_does_not_exist_stops_it_before_any_check(repo: Repo) -> None:
    repo.branch('one', 'src/agent/one.py')
    with pytest.raises(SystemExit, match=r'^There is no branch called nope\.$'):
        land_branches(repo.folder, ['one', 'nope'], repo.check)
    assert repo.seen == []


def test_a_git_failure_says_what_git_said(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match=r'(?s)^git rev-parse .* failed: fatal: not a git repository'):
        land_branches(tmp_path, ['one'], lambda _tree, _checks: True)


@pytest.mark.parametrize(('agent', 'passes', 'ran'), [('true', True, 'ab'), ('false', False, 'a')])
def test_the_checks_install_then_run_and_stop_at_the_first_failure(
    tmp_path: Path, agent: str, passes: bool, ran: str
) -> None:
    tree = tmp_path / 'landing'
    (tree / 'src/agent').mkdir(parents=True)
    (tree / 'src/kit').mkdir()
    (tree / 'src/agent/Makefile').write_text(
        f'install:\n\ttouch ../kit/agent-ready\ncheck-all:\n\ttest -f ../kit/kit-ready\n'
        f'\ttest -z "$$GIT_DIR"\n\ttest -d "$$PYTEST_DEBUG_TEMPROOT"\n\tprintf a >> ../../ran\n\t{agent}\n'
    )
    (tree / 'src/kit/Makefile').write_text(
        'install:\n\ttouch kit-ready\ncheck-all:\n\ttest -f agent-ready\n\tprintf b >> ../../ran\n'
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('GIT_DIR', 'somewhere')
        # As inside a landing, which has a folder of its own already: the checks must get theirs.
        patch.setenv('PYTEST_DEBUG_TEMPROOT', str(tmp_path / 'not-there'))
        assert run_checks(tree, (AGENT, KIT)) is passes
    assert (tree / 'ran').read_text() == ran


def test_the_command_lands_the_branches_it_is_given(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.branch('one', 'src/agent/one.py')
    repo.branch('bad', 'src/agent/bad.py')
    monkeypatch.chdir(repo.folder)
    monkeypatch.setattr(land, 'run_checks', repo.check)

    assert main(['one']) == 0
    assert capsys.readouterr().out == 'landed: one\n'
    assert main(['bad']) == 1
    assert capsys.readouterr().out == 'FAILED the checks: bad\n'
    with pytest.raises(SystemExit):
        main([])
