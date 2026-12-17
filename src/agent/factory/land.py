"""Put finished branches on main, after every check, without touching anybody's folder.

    make land BRANCHES="story/kit-13 story/app-9"

The branches are merged onto the newest main in a folder kept for this, `.claude/worktrees/landing`,
and checked once, together. Passed: exactly what was checked goes to main on GitHub. Failed:
each is checked again alone, so the good ones land and the bad one is named.

What the branches change decides what is checked: marcel-agent, the kit, the app, or nothing for
words only. When somebody changes main during the checks, words are taken in; code means checking
again.
"""

import argparse
import fcntl
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

KIT = 'make -C src/kit check-all'
AGENT = 'make -C src/agent check-all'
APP = 'make -C src/ios check'
_INSTALL = ('make -C src/agent install', 'make -C src/kit install')
_TRIES = 3

type Checker = Callable[[Path, tuple[str, ...]], bool]
"""Runs these checks in this folder: did all of them pass?"""


def checks_for(files: Iterable[str]) -> tuple[str, ...]:
    """The checks a change to these files needs. marcel-agent's tests start real kit services, and
    the kit is measured by the scripts in this folder, so each of those two needs both."""
    paths = tuple(files)
    kit = any(path.startswith(('src/kit/', 'src/agent/factory/')) for path in paths)
    agent = kit or any(path.startswith('src/agent/') for path in paths)
    app = any(path.startswith('src/ios/') for path in paths)
    return tuple(check for check, needed in ((KIT, kit), (AGENT, agent), (APP, app)) if needed)


def _clean_environment() -> dict[str, str]:
    """Inside a git hook, git names its own folder and index to everything it starts. Not to us."""
    return {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}


def run_checks(tree: Path, checks: tuple[str, ...]) -> bool:
    """Installs the libraries, then runs each check, up to the first that fails. The tests get a
    place of their own for temporary files: pytest clears old ones, also those of another session."""
    with tempfile.TemporaryDirectory() as temporary:
        environment = {**_clean_environment(), 'PYTEST_DEBUG_TEMPROOT': temporary}
        return all(
            subprocess.run(command.split(), cwd=tree, env=environment).returncode == 0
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

    def __add__(self, other: 'Report') -> 'Report':
        return Report(
            self.landed + other.landed,
            self.failed + other.failed,
            self.clashed + other.clashed,
            self.unsettled + other.unsettled,
        )

    def lines(self) -> list[str]:
        kinds = (
            ('landed', self.landed),
            ('FAILED the checks', self.failed),
            ('CLASHES with main or a branch before it', self.clashed),
            ('NOT landed, main kept changing, try again', self.unsettled),
        )
        return [f'{says}: {name}' for says, names in kinds for name in names]


@contextmanager
def _one_at_a_time(home: Path) -> Generator[None]:
    """The lock goes by itself when the landing ends, however it ends."""
    with (home / 'marcel-landing.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Another landing is running. Try again when it is done.') from None
        yield


def _landing_folder(home: Path) -> Path:
    tree = home.parent / '.claude' / 'worktrees' / 'landing'
    if not tree.exists():
        _git(home.parent, 'worktree', 'add', '--detach', str(tree))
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

    def _changed(self, old: str, new: str) -> list[str]:
        return _git(self.tree, 'diff', '--name-only', old, new).splitlines()

    def _push(self, base: str) -> bool:
        """What was checked goes to main. Words that came to main meanwhile are taken in first."""
        newest = self._newest_main()
        if newest != base and (
            checks_for(self._changed(base, newest))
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
            checks = checks_for(self._changed(base, 'HEAD'))
            if checks and not self.check(self.tree, checks):
                return Report(failed=tuple(fits), clashed=clashed)
            if self._push(base):
                return Report(landed=tuple(fits), clashed=clashed)
        return Report(unsettled=tuple(branches))

    def land(self, branches: Sequence[str]) -> Report:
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
