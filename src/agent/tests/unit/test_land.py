"""Landing finished branches: real git in throwaway folders, with a stand-in for the slow checks."""

import fcntl
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from factory import land
from factory.land import AGENT, APP, KIT, Report, land_branches, main, plan, run_checks

AT_NIGHT = 'The full run on all files is at night.'
NONE_PLANTED = f'planted bugs in: no file, none that gets them was changed. {AT_NIGHT}'
AGENT_ALL, KIT_ALL = 'make -C src/agent mutation', 'make -C src/kit mutation'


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
        for package, source in (('agent', 'marcel_agent'), ('kit', 'marcel_kit')):
            settings = f'[tool.mutmut]\nsource_paths = ["{source}"]\n'
            commit(self.folder, f'src/{package}/pyproject.toml', settings)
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
        assert str(tree) == str(self.folder / '.git/marcel-landing')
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
    monkeypatch.setattr(land.shutil, 'which', lambda name: f'/usr/bin/{name}')
    for name in [name for name in os.environ if name.startswith('GIT_')]:
        monkeypatch.delenv(name)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """The two packages, as far as the planting looks at them."""
    for package, sources, files in (
        ('agent', '"marcel_agent", "factory"', ('marcel_agent/api.py', 'marcel_agent/jobs.py', 'factory/crap.py')),
        ('kit', '"marcel_kit"', ('marcel_kit/serve.py',)),
    ):
        for file in files:
            (tmp_path / 'src' / package / file).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / 'src' / package / file).write_text('')
        settings = f'[tool.mutmut]\nsource_paths = [{sources}]\n'
        (tmp_path / 'src' / package / 'pyproject.toml').write_text(settings)
    return tmp_path


@pytest.mark.parametrize(
    ('files', 'checks'),
    [
        (['docs/board.md', 'docs/x.md', 'CLAUDE.md'], ()),
        (
            ['src/agent/marcel_agent/jobs.py', 'src/agent/marcel_agent/api.py'],
            (AGENT, 'make -C src/agent mutation-changed PLANT_IN="marcel_agent/api.py marcel_agent/jobs.py"'),
        ),
        (['src/agent/Dockerfile'], (AGENT,)),
        (['src/ios/Marcel/App.swift', 'README.md'], (APP,)),
        # The agent's tests start real kit services; the kit runs the agent's factory scripts.
        (
            ['src/kit/marcel_kit/serve.py'],
            (KIT, AGENT, 'make -C src/kit mutation-changed PLANT_IN="marcel_kit/serve.py"'),
        ),
        (
            ['src/agent/factory/crap.py'],
            (KIT, AGENT, 'make -C src/agent mutation-changed PLANT_IN="factory/crap.py"'),
        ),
        (['src/ios/x', 'src/kit/x'], (KIT, AGENT, APP)),
        (['src/agent/tests/conftest.py'], (AGENT, AGENT_ALL)),
        (['src/agent/factory/plant.py'], (KIT, AGENT, KIT_ALL, AGENT_ALL)),
        (None, (KIT, AGENT, APP, KIT_ALL, AGENT_ALL)),
    ],
)
def test_what_changed_decides_what_is_checked(tree: Path, files: list[str] | None, checks: tuple[str, ...]) -> None:
    assert plan(tree, files).checks == checks


def test_every_check_but_the_planting_is_run_in_full() -> None:
    assert (KIT, AGENT, APP) == (
        'make -C src/kit check',
        'make -C src/agent check other-provider',
        'make -C src/ios check',
    )


@pytest.mark.parametrize(
    ('files', 'planted'),
    [
        (['src/agent/marcel_agent/api.py'], ('src/agent/marcel_agent/api.py',)),
        (
            ['src/kit/uv.lock', 'src/agent/marcel_agent/api.py'],
            ('all files of src/kit', 'src/agent/marcel_agent/api.py'),
        ),
        (['src/agent/Dockerfile'], ()),
    ],
)
def test_it_knows_where_bugs_were_planted(tree: Path, files: list[str], planted: tuple[str, ...]) -> None:
    assert plan(tree, files).planted == planted


def test_finished_branches_are_checked_once_together_and_land(repo: Repo) -> None:
    one, two = repo.branch('one', 'src/agent/one.py'), repo.branch('two', 'src/agent/two.py')

    report = land_branches(repo.folder, [one, two], repo.check)

    assert repo.seen == [((AGENT,), frozenset({'shared.py', 'one.py', 'two.py'}))]
    assert {'src/agent/one.py', 'src/agent/two.py'} <= repo.on_main()
    assert report.landed == ('one', 'two')
    assert report.lines() == ['landed: one', 'landed: two', NONE_PLANTED]
    assert git(repo.origin, 'log', '--merges', '--format=%s', 'main').splitlines() == ['Land two', 'Land one']


def test_the_newest_main_is_read_from_what_git_fetched(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    """MAR-172 (as MAR-134 in image.py): on a Mac 'fetch_head' finds the same file as 'FETCH_HEAD', and git reads
    it without complaint, so only the words sent to git tell them apart. Checked here, not by the landing's result."""
    real_git = land._git
    asked: list[tuple[str, ...]] = []

    def watch(folder: Path, *words: str) -> str:
        asked.append(words)
        return real_git(folder, *words)

    monkeypatch.setattr(land, '_git', watch)
    one = repo.branch('one', 'src/agent/one.py')

    land_branches(repo.folder, [one], repo.check)

    assert ('rev-parse', 'FETCH_HEAD') in asked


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
    both = Report(('a',), ('b',), ('c',), ('d',), ('x', 'y')) + Report(('e',), ('f',), ('g',), ('h',), ('y', 'z'))

    assert both == Report(('a', 'e'), ('b', 'f'), ('c', 'g'), ('d', 'h'), ('x', 'y', 'z'))


def test_the_landing_says_where_bugs_were_planted(repo: Repo) -> None:
    repo.branch('one', 'src/agent/marcel_agent/one.py')
    repo.branch('two', 'src/agent/marcel_agent/two.py')

    report = land_branches(repo.folder, ['one', 'two'], repo.check)

    files = 'src/agent/marcel_agent/one.py, src/agent/marcel_agent/two.py'
    assert report.lines() == ['landed: one', 'landed: two', f'planted bugs in: {files}. {AT_NIGHT}']


def test_the_files_of_others_on_main_are_not_done_for_an_old_branch(repo: Repo) -> None:
    repo.branch('one', 'src/agent/marcel_agent/one.py')
    repo.push_to_main('src/agent/marcel_agent/theirs.py')

    assert land_branches(repo.folder, ['one'], repo.check).planted == ('src/agent/marcel_agent/one.py',)


def test_a_bug_nobody_noticed_in_a_changed_file_stops_the_landing(repo: Repo) -> None:
    repo.branch('one', 'src/agent/marcel_agent/one.py')

    report = land_branches(repo.folder, ['one'], lambda _tree, checks: 'mutation' not in checks[-1])

    assert (report.lines(), 'src/agent/marcel_agent/one.py' in repo.on_main()) == (['FAILED the checks: one'], False)


def test_moving_the_shared_test_set_up_away_does_every_file(repo: Repo) -> None:
    commit(repo.folder, 'src/agent/tests/conftest.py', 'shared\n')
    git(repo.folder, 'push', 'origin', 'main')
    git(repo.folder, 'checkout', '-b', 'one')
    git(repo.folder, 'mv', 'src/agent/tests/conftest.py', 'src/agent/tests/other.py')
    git(repo.folder, 'commit', '-m', 'move')
    git(repo.folder, 'checkout', 'main')

    assert land_branches(repo.folder, ['one'], repo.check).planted == ('all files of src/agent',)


def test_a_file_name_git_would_quote_is_still_checked(repo: Repo) -> None:
    repo.branch('one', 'src/agent/marcel_agent/café.py')

    assert land_branches(repo.folder, ['one'], repo.check).planted == ('all files of src/agent',)


def test_everything_is_checked_when_git_cannot_tell_what_changed(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    real = land._try_git

    def no_diff(folder: Path, *words: str) -> subprocess.CompletedProcess[str]:
        return real(folder, 'no-such-command') if words[0] == 'diff' else real(folder, *words)

    monkeypatch.setattr(land, '_try_git', no_diff)
    repo.before_verdict = lambda: repo.push_to_main('docs/theirs.md')
    branch = repo.branch('words', 'docs/board.md')
    land_branches(repo.folder, [branch], repo.check)

    # Once for the branch, and once more for what came to main meanwhile.
    assert [checks for checks, _ in repo.seen] == [(KIT, AGENT, APP, KIT_ALL, AGENT_ALL)] * 2

    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)
    assert land_branches(repo.folder, [branch], repo.check) == Report(needs_mac=True)


NEEDS_A_MAC = (
    'NOTHING landed: this group changes the app (src/ios/), and this machine has no xcodebuild. Land it on a Mac.'
)


@pytest.mark.parametrize('also', ['src/agent/one.py', 'src/ios/App.swift'])
def test_without_xcodebuild_a_group_with_an_app_change_lands_nothing(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, also: str
) -> None:
    """Also when the branch with the app change clashes, and so is not in what would be checked."""
    repo.branch('one', also)
    repo.branch('app', 'src/ios/App.swift', 'another\n')
    before = git(repo.origin, 'rev-parse', 'main')
    asked: list[str] = []
    monkeypatch.setattr(land.shutil, 'which', asked.append)

    report = land_branches(repo.folder, ['one', 'app'], repo.check)

    assert (report.lines(), repo.seen, set(asked)) == ([NEEDS_A_MAC], [], {'xcodebuild'})
    assert report.landed == ()
    assert git(repo.origin, 'rev-parse', 'main') == before


def test_without_xcodebuild_other_work_still_lands(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also when somebody else put an app change on main after the branch was made."""
    repo.branch('one', 'src/agent/one.py')
    repo.push_to_main('src/ios/App.swift')
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)

    assert land_branches(repo.folder, ['one'], repo.check).landed == ('one',)


def _two_common_points(repo: Repo, monkeypatch: pytest.MonkeyPatch, own: str | None) -> str:
    """Criss-cross: main and the branch 'one' each merge in the other's side, so they have two common
    points, 'left' and 'right', neither older than the other. Main's app change sits on 'right', so it
    is in both. `git diff main...one` picks the older of the two points ('left' here, pinned by date)
    and then lists main's app change as the branch's own. `own`: a file the branch changes, or None."""
    root = git(repo.folder, 'rev-parse', 'HEAD')
    monkeypatch.setenv('GIT_COMMITTER_DATE', '2001-01-01T00:00:00Z')
    git(repo.folder, 'checkout', '-b', 'right', root)
    commit(repo.folder, 'src/ios/App.swift', 'app\n')
    right = git(repo.folder, 'rev-parse', 'HEAD')
    monkeypatch.setenv('GIT_COMMITTER_DATE', '2002-01-01T00:00:00Z')
    git(repo.folder, 'checkout', '-b', 'left', root)
    commit(repo.folder, 'src/agent/left.py', 'left\n')
    left = git(repo.folder, 'rev-parse', 'HEAD')
    monkeypatch.delenv('GIT_COMMITTER_DATE')
    git(repo.folder, 'checkout', '-b', 'one', right)
    git(repo.folder, 'merge', '--no-ff', '-m', 'one gets left', left)
    if own is not None:
        commit(repo.folder, own, 'own\n')
    git(repo.folder, 'checkout', 'left')
    git(repo.folder, 'merge', '--no-ff', '-m', 'left gets right', right)
    git(repo.folder, 'branch', '-f', 'main', 'HEAD')
    git(repo.folder, 'push', 'origin', 'main')
    assert len(git(repo.folder, 'merge-base', '--all', 'main', 'one').split()) == 2
    assert 'src/ios/App.swift' in git(repo.folder, 'diff', '--name-only', 'main...one').split()
    return 'one'


def test_a_branch_with_two_common_points_and_no_app_change_lands_without_a_mac(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    branch = _two_common_points(repo, monkeypatch, 'src/agent/one.py')
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)

    assert land_branches(repo.folder, [branch], repo.check).landed == ('one',)


def test_a_branch_with_two_common_points_that_changes_the_app_is_refused_without_a_mac(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    branch = _two_common_points(repo, monkeypatch, 'src/ios/Own.swift')
    before = git(repo.origin, 'rev-parse', 'main')
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)

    report = land_branches(repo.folder, [branch], repo.check)

    assert (report.lines(), repo.seen) == ([NEEDS_A_MAC], [])
    assert git(repo.origin, 'rev-parse', 'main') == before


def test_without_xcodebuild_a_backend_change_that_clashes_with_main_is_named_as_a_clash(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.branch('one', 'src/agent/shared.py', 'mine\n')
    repo.push_to_main('src/agent/shared.py')
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)

    assert land_branches(repo.folder, ['one'], repo.check) == Report(clashed=('one',))


UNMERGEABLE = (
    'NOTHING landed: {names} cannot be merged with main, so it cannot be told whether it changes the app (src/ios/), '
    'and this machine has no xcodebuild. Fix the conflicts with main, or land it on a Mac.'
)


def _no_merge_and_no_xcodebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    """Git refuses every merge-tree, and this machine has no xcodebuild."""
    real = land._try_git

    def no_merge(folder: Path, *words: str) -> subprocess.CompletedProcess[str]:
        return real(folder, 'no-such-command') if words[0] == 'merge-tree' else real(folder, *words)

    monkeypatch.setattr(land, '_try_git', no_merge)
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)


def test_without_xcodebuild_a_branch_git_cannot_merge_is_refused(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_merge_and_no_xcodebuild(monkeypatch)

    report = land_branches(repo.folder, [repo.branch('one', 'src/agent/one.py')], repo.check)

    assert (report.lines(), repo.seen) == ([UNMERGEABLE.format(names='one')], [])


def test_without_xcodebuild_every_branch_git_cannot_merge_is_named(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_merge_and_no_xcodebuild(monkeypatch)
    branches = [repo.branch('one', 'src/agent/one.py'), repo.branch('two', 'src/agent/two.py')]

    report = land_branches(repo.folder, branches, repo.check)

    assert (report.lines(), repo.seen) == ([UNMERGEABLE.format(names='one, two')], [])


def _app_file_on_main(repo: Repo) -> None:
    commit(repo.folder, 'src/ios/App.swift', 'app\n')
    git(repo.folder, 'push', 'origin', 'main')


def _branch_by(repo: Repo, name: str, *words: str) -> str:
    """A branch off origin/main, with one commit made by running `git <words>` in the folder."""
    git(repo.folder, 'checkout', '-b', name, 'origin/main')
    git(repo.folder, *words)
    git(repo.folder, 'commit', '-m', name)
    git(repo.folder, 'checkout', 'main')
    return name


def test_without_xcodebuild_a_backend_branch_that_deletes_an_app_file_is_refused(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app_file_on_main(repo)
    branch = _branch_by(repo, 'drop', 'rm', 'src/ios/App.swift')
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)

    assert land_branches(repo.folder, [branch], repo.check) == Report(needs_mac=True)


def test_without_xcodebuild_a_backend_branch_that_moves_an_app_file_to_the_backend_is_refused(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Git would call this a rename, and list only the new name. The old name is what the Mac must see."""
    _app_file_on_main(repo)
    branch = _branch_by(repo, 'move', 'mv', 'src/ios/App.swift', 'src/agent/app.py')
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)

    assert land_branches(repo.folder, [branch], repo.check) == Report(needs_mac=True)


def test_without_xcodebuild_an_app_change_that_clashes_with_main_is_refused(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.branch('app', 'src/ios/App.swift', 'mine\n')
    repo.push_to_main('src/ios/App.swift')
    monkeypatch.setattr(land.shutil, 'which', lambda _name: None)

    assert land_branches(repo.folder, ['app'], repo.check) == Report(needs_mac=True)


def test_with_xcodebuild_an_app_change_is_checked_and_lands(repo: Repo) -> None:
    repo.branch('app', 'src/ios/App.swift')

    assert land_branches(repo.folder, ['app'], repo.check).landed == ('app',)
    assert [checks for checks, _ in repo.seen] == [(APP,)]


def test_a_change_to_the_board_lands_without_checks(repo: Repo) -> None:
    report = land_branches(repo.folder, [repo.branch('words', 'docs/board.md')], repo.check)

    assert (repo.seen, report.landed) == ([], ('words',))


def test_words_added_to_main_meanwhile_do_not_undo_a_passed_check(repo: Repo) -> None:
    repo.branch('one', 'src/agent/one.py')
    repo.before_verdict = lambda: repo.push_to_main('docs/board.md')

    report = land_branches(repo.folder, ['one'], repo.check)

    assert (len(repo.seen), report.landed) == (1, ('one',))
    assert {'docs/board.md', 'src/agent/one.py'} <= repo.on_main()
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
    tree = repo.folder / '.git/marcel-landing'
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

    assert (repo.folder / '.git/marcel-landing/src/agent/one.py').exists()


def test_the_main_clones_claude_folder_holds_nothing_during_or_after_a_landing(repo: Repo) -> None:
    """MAR-222: Kairos starts no session where `.claude` differs from main, so a landing leaves nothing there."""
    seen: list[tuple[bool, bool]] = []

    def check(tree: Path, checks: tuple[str, ...]) -> bool:
        claude = repo.folder / '.claude'
        seen.append((claude.exists(), tree.is_relative_to(claude)))
        return True

    report = land_branches(repo.folder, [repo.branch('one', 'src/agent/one.py')], check)

    assert (report.landed, seen, (repo.folder / '.claude').exists()) == (('one',), [(False, False)], False)


def test_a_landing_on_a_machine_with_the_old_folder_works_and_takes_it_away(repo: Repo) -> None:
    """MAR-222: before this change a landing kept its folder in `.claude/worktrees/landing`."""
    git(repo.folder, 'worktree', 'add', '--detach', '.claude/worktrees/landing')
    (repo.folder / '.claude/worktrees/landing/src/agent/leftover.py').write_text('')

    report = land_branches(repo.folder, [repo.branch('one', 'src/agent/one.py')], repo.check)

    assert report.landed == ('one',)
    assert 'leftover.py' not in repo.seen[-1][1]
    assert not (repo.folder / '.claude').exists()
    assert '.claude' not in git(repo.folder, 'worktree', 'list')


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


@pytest.mark.parametrize(('agent', 'passes', 'ran'), [('true', True, 'ab(a.py b.py)'), ('false', False, 'a')])
def test_the_checks_install_then_run_and_stop_at_the_first_failure(
    tmp_path: Path, agent: str, passes: bool, ran: str
) -> None:
    tree = tmp_path / 'landing'
    (tree / 'src/agent').mkdir(parents=True)
    (tree / 'src/kit').mkdir()
    (tree / 'src/agent/Makefile').write_text(
        f'install:\n\ttouch ../kit/agent-ready\nother-provider:\ncheck:\n\ttest -f ../kit/kit-ready\n'
        f'\ttest -z "$$GIT_DIR"\n\ttest -d "$$PYTEST_DEBUG_TEMPROOT"\n\tprintf a >> ../../ran\n\t{agent}\n'
    )
    (tree / 'src/kit/Makefile').write_text(
        'install:\n\ttouch kit-ready\ncheck:\n\ttest -f agent-ready\n\tprintf b >> ../../ran\n'
        'mutation-changed:\n\tprintf "($(PLANT_IN))" >> ../../ran\n'
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('GIT_DIR', 'somewhere')
        # As inside a landing, which has a folder of its own already: the checks must get theirs.
        patch.setenv('PYTEST_DEBUG_TEMPROOT', str(tmp_path / 'not-there'))
        assert run_checks(tree, (AGENT, KIT, 'make -C src/kit mutation-changed PLANT_IN="a.py b.py"')) is passes
    assert (tree / 'ran').read_text() == ran


def test_the_command_lands_the_branches_it_is_given(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.branch('one', 'src/agent/one.py')
    repo.branch('bad', 'src/agent/bad.py')
    monkeypatch.chdir(repo.folder)
    monkeypatch.setattr(land, 'run_checks', repo.check)

    assert main(['one']) == 0
    assert capsys.readouterr().out == f'landed: one\n{NONE_PLANTED}\n'
    assert main(['bad']) == 1
    assert capsys.readouterr().out == 'FAILED the checks: bad\n'
    repo.branch('two', 'src/agent/two.py')
    assert main(['two', 'bad']) == 1
    with pytest.raises(SystemExit):
        main([])
