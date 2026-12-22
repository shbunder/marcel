"""Put finished branches on main, after every check, without touching anybody's folder.

    make land BRANCHES="story/kit-13 story/app-9"

The branches are merged onto the newest main in a folder kept for this, `.git/marcel-landing`: inside
git's own folder, so `git status` shows nothing of it, and not under `.claude`, where Kairos starts no
session. It is checked once, together. Passed: exactly what was checked goes to main on GitHub. Failed:
each is checked again alone, so the good ones land and the bad one is named.

What the branches change decides what is checked: marcel-agent, the kit, the app, or nothing for
words only. Bugs are planted only in the files they changed (factory/plant.py says which); the full
run on all files is at night. A group that changes the app lands only on a machine with Xcode.

When somebody changes main during the checks, words are taken in; code means checking again.
"""

import argparse
import fcntl
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import chain, compress
from pathlib import Path

from factory.plant import files_to_plant

KIT = 'make -C src/kit check'
AGENT = 'make -C src/agent check other-provider'
APP = 'make -C src/ios check'
_INSTALL = ('make -C src/agent install', 'make -C src/kit install')
_TRIES = 3
_NEEDS_A_MAC = (
    'NOTHING landed: this group changes the app (src/ios/), and this machine has no xcodebuild. Land it on a Mac.'
)
_UNMERGEABLE = (
    'NOTHING landed: {names} cannot be merged with main, so it cannot be told whether it changes the app (src/ios/), '
    'and this machine has no xcodebuild. Fix the conflicts with main, or land it on a Mac.'
)

type Checker = Callable[[Path, tuple[str, ...]], bool]
"""Runs these checks in this folder: did all of them pass?"""


@dataclass(frozen=True)
class Plan:
    """What a change needs before it may land."""

    checks: tuple[str, ...]
    planted: tuple[str, ...]
    """Where bugs are planted, in words."""


def _planting(tree: Path, package: str, changed: list[str] | None) -> Plan:
    files = files_to_plant(tree, package, changed)
    if files is None:
        return Plan((f'make -C {package} mutation',), (f'all files of {package}',))
    if not files:
        return Plan((), ())
    return Plan(
        (f'make -C {package} mutation-changed PLANT_IN="{" ".join(files)}"',),
        tuple(f'{package}/{file}' for file in files),
    )


def _touches(changed: list[str] | None, *folders: str) -> bool:
    """When nobody knows what changed, everything did."""
    return changed is None or any(path.startswith(folders) for path in changed)


def plan(tree: Path, changed: list[str] | None) -> Plan:
    """The checks a change to these files needs, the slow planting last. marcel-agent's tests start
    real kit services, and the kit is measured by the scripts in this folder, so each of those two
    needs both."""
    kit = _touches(changed, 'src/kit/', 'src/agent/factory/')
    agent = kit or _touches(changed, 'src/agent/')
    app = _touches(changed, 'src/ios/')
    checks = tuple(compress((KIT, AGENT, APP), (kit, agent, app)))
    packages = compress(('src/kit', 'src/agent'), (kit, agent))
    planting = [_planting(tree, package, changed) for package in packages]
    return Plan(
        checks + tuple(chain.from_iterable(part.checks for part in planting)),
        tuple(chain.from_iterable(part.planted for part in planting)),
    )


def _clean_environment() -> dict[str, str]:
    """Inside a git hook, git names its own folder and index to everything it starts. Not to us."""
    return {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}


def run_checks(tree: Path, checks: tuple[str, ...]) -> bool:
    """Installs the libraries, then runs each check, up to the first that fails. The tests get a
    place of their own for temporary files: pytest clears old ones, also those of another session."""
    with tempfile.TemporaryDirectory() as temporary:
        environment = {**_clean_environment(), 'PYTEST_DEBUG_TEMPROOT': temporary}
        return all(
            subprocess.run(shlex.split(command), cwd=tree, env=environment).returncode == 0
            for command in (*_INSTALL, *checks)
        )


def _try_git(folder: Path, *words: str) -> subprocess.CompletedProcess[str]:
    # Not mutated: a Mac's disk ignores letter case, so GIT is git there.
    command = ['git', *words]  # pragma: no mutate
    return subprocess.run(command, cwd=folder, env=_clean_environment(), capture_output=True, text=True)


def _git(folder: Path, *words: str) -> str:
    done = _try_git(folder, *words)
    if done.returncode != 0:
        raise SystemExit(f'git {" ".join(words)} failed: {done.stderr.strip()}')
    return done.stdout.strip()


@dataclass(frozen=True)
class Report:
    landed: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    clashed: tuple[str, ...] = ()
    unsettled: tuple[str, ...] = ()
    """Passed, but main kept changing while they were checked."""
    planted: tuple[str, ...] = ()
    """Where bugs were planted, for what landed."""
    needs_mac: bool = False
    """The group changes the app, and this machine cannot check that. Nothing of it was tried."""
    unmergeable: tuple[str, ...] = ()
    """Branches git cannot merge with main, on a machine that cannot check the app. Nothing was tried."""

    def __add__(self, other: 'Report') -> 'Report':
        return Report(
            self.landed + other.landed,
            self.failed + other.failed,
            self.clashed + other.clashed,
            self.unsettled + other.unsettled,
            tuple(dict.fromkeys(self.planted + other.planted)),
        )

    def lines(self) -> list[str]:
        if self.needs_mac:
            return [_NEEDS_A_MAC]
        if self.unmergeable:
            return [_UNMERGEABLE.format(names=', '.join(self.unmergeable))]
        kinds = (
            ('landed', self.landed),
            ('FAILED the checks', self.failed),
            ('CLASHES with main or a branch before it', self.clashed),
            ('NOT landed, main kept changing, try again', self.unsettled),
        )
        lines = [f'{says}: {name}' for says, names in kinds for name in names]
        if self.landed:
            places = ', '.join(self.planted) or 'no file, none that gets them was changed'
            lines.append(f'planted bugs in: {places}. The full run on all files is at night.')
        return lines


@contextmanager
def _one_at_a_time(home: Path) -> Generator[None]:
    """The lock goes by itself when the landing ends, however it ends."""
    with (home / 'marcel-landing.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Another landing is running. Try again when it is done.') from None
        yield


_OLD_LANDING = Path('.claude', 'worktrees', 'landing')
"""Where landings kept their folder until MAR-222. Kairos starts no session where `.claude` differs from main."""


def _landing_folder(home: Path) -> Path:
    """Called with the lock held, so no landing is using the old folder. `home` is git's own folder."""
    main = home.parent
    old = main / _OLD_LANDING
    if old.exists():
        _git(main, 'worktree', 'remove', '--force', str(old))
    for folder in (old.parent, old.parent.parent):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    _git(main, 'worktree', 'prune')
    tree = home / 'marcel-landing'
    if not tree.exists():
        _git(main, 'worktree', 'add', '--detach', str(tree))
    return tree


@dataclass(frozen=True)
class _Landing:
    tree: Path
    check: Checker

    def _newest_main(self) -> str:
        _git(self.tree, 'fetch', 'origin', 'main')
        return _git(self.tree, 'rev-parse', 'FETCH_HEAD')

    def _merge(self, base: str, branches: Sequence[str]) -> list[str]:
        """The folder at `base` with each branch merged in. Gives back the ones that fit."""
        _git(self.tree, 'checkout', '--force', base)
        _git(self.tree, 'clean', '-fd')
        fits = []
        for branch in branches:
            if _try_git(self.tree, 'merge', '--no-ff', '-m', f'Land {branch}', branch).returncode == 0:
                fits.append(branch)
            else:
                _git(self.tree, 'merge', '--abort')
        return fits

    def _changed(self, *between: str) -> list[str] | None:
        """The files, a moved one under both its names. None when git cannot tell."""
        done = _try_git(self.tree, 'diff', '--name-only', '--no-renames', '-z', *between)
        return done.stdout.split('\0')[:-1] if done.returncode == 0 else None

    def _merged_tree(self, main: str, branch: str) -> str | None:
        """The tree of the branch merged onto main. A clash still gives a tree, with the clashing files in
        it, so the app files that clash are seen too. None when git cannot merge at all."""
        # Two commits, no flag: git's usage line makes --write-tree the default for them, and git 2.43
        # gives the same tree with and without it (MAR-155). The two-commit mode came in git 2.38.
        written = _try_git(self.tree, 'merge-tree', main, branch).stdout.split()
        return written[0] if written else None

    def _no_mac_here(self, branches: Sequence[str]) -> Report | None:
        """Why the group cannot be checked on this machine, if it cannot. Each branch is looked at on its
        own: a clash is not in the merged folder. What the branch brings to main decides, not
        `main...branch`, which picks one of several common points and so counts main's own changes since
        then as the branch's."""
        if shutil.which('xcodebuild'):
            return None
        main = self._newest_main()
        unmergeable = []
        for branch in branches:
            tree = self._merged_tree(main, branch)
            if tree is None:
                unmergeable.append(branch)
            elif _touches(self._changed(main, tree), 'src/ios/'):
                return Report(needs_mac=True)
        return Report(unmergeable=tuple(unmergeable)) if unmergeable else None

    def _push(self, base: str) -> bool:
        """What was checked goes to main. Words that came to main meanwhile are taken in first."""
        newest = self._newest_main()
        if newest != base and (
            plan(self.tree, self._changed(base, newest)).checks
            or _try_git(self.tree, 'merge', '-m', 'Land on the newest main', newest).returncode != 0
        ):
            return False
        return _try_git(self.tree, 'push', 'origin', 'HEAD:main').returncode == 0

    def together(self, branches: Sequence[str]) -> Report:
        """One check for all of them. If it fails, each one that fits is reported as failed."""
        for _ in range(_TRIES):
            base = self._newest_main()
            fits = self._merge(base, branches)
            clashed = tuple(branch for branch in branches if branch not in fits)
            needed = plan(self.tree, self._changed(f'{base}..HEAD'))
            if needed.checks and not self.check(self.tree, needed.checks):
                return Report(failed=tuple(fits), clashed=clashed)
            if self._push(base):
                return Report(landed=tuple(fits), clashed=clashed, planted=needed.planted)
        return Report(unsettled=tuple(branches))

    def land(self, branches: Sequence[str]) -> Report:
        if refused := self._no_mac_here(branches):
            return refused
        report = self.together(branches)
        if len(report.failed) > 1:
            alone = [self.together([branch]) for branch in report.failed]
            return sum(alone, Report(clashed=report.clashed))
        return report


def land_branches(start: Path, branches: Sequence[str], check: Checker) -> Report:
    """`start`: any folder in any copy of the repository."""
    home = Path(_git(start, 'rev-parse', '--path-format=absolute', '--git-common-dir'))
    for branch in branches:
        if _try_git(home, 'rev-parse', f'refs/heads/{branch}').returncode != 0:
            raise SystemExit(f'There is no branch called {branch}.')
    with _one_at_a_time(home):
        return _Landing(_landing_folder(home), check).land(branches)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('branches', nargs='+')
    branches = parser.parse_args(argv).branches
    # Not mutated: without a folder, git runs in this same one.
    here = Path.cwd()  # pragma: no mutate
    report = land_branches(here, branches, run_checks)  # pragma: no mutate
    for line in report.lines():
        print(line)  # noqa: T201
    return 0 if len(report.landed) == len(branches) else 1


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
