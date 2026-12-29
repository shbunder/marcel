"""Put finished branches on `next`, after every fast check, without touching anybody's folder or main.

    make land BRANCHES="story/kit-13 story/app-9"

The branches are merged onto the newest `next` in a folder kept for this, `.git/marcel-landing`: inside
git's own folder, so `git status` shows nothing of it, and not under `.claude`, where Kairos starts no
session. They are checked once, together. Passed: exactly what was checked goes to `next` on GitHub.
Failed: each is checked again alone, so the good ones land and the bad one is named.

Nothing lands on main here. `make prove` plants bugs in what is on `next` and not on main, and `make
promote` moves main to the commit that passed it (factory/prove.py, factory/promote.py). A branch that is
already on `next` is not put there again: it is named as skipped, so a landing started twice is harmless.

What the branches change decides what is checked: marcel-agent, the kit, the app, or nothing for words
only. A group that changes the app lands only on a machine with Xcode.

When somebody changes `next` during the checks, words are taken in; code means checking again.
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
from itertools import compress
from pathlib import Path

from factory.plant import files_to_plant

MAIN = 'main'
NEXT = 'next'
"""Where landings go, and what the family's Marcel runs on, once proven."""
KIT = 'make -C src/kit check'
AGENT = 'make -C src/agent check other-provider'
APP = 'make -C src/ios check'
_INSTALL = ('make -C src/agent install', 'make -C src/kit install')
_TRIES = 3
_NEEDS_A_MAC = (
    'NOTHING landed: this group changes the app (src/ios/), and this machine has no xcodebuild. Land it on a Mac.'
)
_UNMERGEABLE = (
    'NOTHING landed: {names} cannot be merged with {target}, so it cannot be told whether it changes the app '
    '(src/ios/), '
    'and this machine has no xcodebuild. Fix the conflicts with {target}, or land it on a Mac.'
)

type Checker = Callable[[Path, tuple[str, ...]], bool]
"""Runs these checks in this folder: did all of them pass?"""


@dataclass(frozen=True)
class Plan:
    """What a change needs before it may be proven: the planting is `make prove`'s, not the landing's."""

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


def plan(changed: list[str] | None) -> tuple[str, ...]:
    """The checks a landing of these files needs. marcel-agent's tests start real kit services, and the kit
    is measured by the scripts in this folder, so each of those two needs both. No bug is planted here."""
    kit = _touches(changed, 'src/kit/', 'src/agent/factory/')
    agent = kit or _touches(changed, 'src/agent/')
    app = _touches(changed, 'src/ios/')
    return tuple(compress((KIT, AGENT, APP), (kit, agent, app)))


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
    # Not mutated: a Mac's disk ignores letter case, so GIT is git there. FACTORY-1.
    command = ['git', *words]  # pragma: no mutate
    return subprocess.run(command, cwd=folder, env=_clean_environment(), capture_output=True, text=True)


def _git(folder: Path, *words: str) -> str:
    done = _try_git(folder, *words)
    if done.returncode != 0:
        raise SystemExit(f'git {" ".join(words)} failed: {done.stderr.strip()}')
    return done.stdout.strip()


def newest(folder: Path, branch: str) -> str:
    """The commit `branch` is at on GitHub, as git fetched it just now."""
    _git(folder, 'fetch', 'origin', branch)
    return _git(folder, 'rev-parse', 'FETCH_HEAD')


def changed_files(folder: Path, *between: str) -> list[str] | None:
    """The files, a moved one under both its names. None when git cannot tell."""
    done = _try_git(folder, 'diff', '--name-only', '--no-renames', '-z', *between)
    return done.stdout.split('\0')[:-1] if done.returncode == 0 else None


@dataclass(frozen=True)
class Report:
    landed: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    clashed: tuple[str, ...] = ()
    unsettled: tuple[str, ...] = ()
    """Passed, but `next` kept changing while they were checked."""
    already: tuple[str, ...] = ()
    """Already on `next` from an earlier landing: not checked again, not put there again."""
    needs_mac: bool = False
    """The group changes the app, and this machine cannot check that. Nothing of it was tried."""
    unmergeable: tuple[str, ...] = ()
    """Branches git cannot merge with `next`, on a machine that cannot check the app. Nothing was tried."""

    def __add__(self, other: 'Report') -> 'Report':
        return Report(
            self.landed + other.landed,
            self.failed + other.failed,
            self.clashed + other.clashed,
            self.unsettled + other.unsettled,
            tuple(dict.fromkeys(self.already + other.already)),
        )

    def lines(self) -> list[str]:
        if self.needs_mac:
            return [_NEEDS_A_MAC]
        if self.unmergeable:
            return [_UNMERGEABLE.format(names=', '.join(self.unmergeable), target=NEXT)]
        kinds = (
            ('landed on next', self.landed),
            ('FAILED the checks', self.failed),
            ('CLASHES with next or a branch before it', self.clashed),
            ('NOT landed, next kept changing, try again', self.unsettled),
            ('skipped, already on next', self.already),
        )
        lines = [f'{says}: {name}' for says, names in kinds for name in names]
        if self.landed:
            lines.append('Not on main yet. make prove, then make promote, puts it there.')
        return lines


@contextmanager
def _one_at_a_time(home: Path) -> Generator[None]:
    """The lock goes by itself when the landing ends, however it ends. Prove and promote take it too: they
    use the same folder."""
    with (home / 'marcel-landing.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Another landing, proof or promotion is running. Try again when it is done.') from None
        yield


_OLD_LANDING = Path('.claude', 'worktrees', 'landing')
"""Where landings kept their folder until MAR-222. Kairos starts no session where `.claude` differs from main."""


def _landing_folder(home: Path) -> Path:
    """Called with the lock held, so no landing is using the old folder. `home` is git's own folder. It need not
    stand in a copy of the repository: Kairos keeps it apart from the copy a landing starts in. So git runs in
    `home` itself, never in the folder around it."""
    old = home.parent / _OLD_LANDING
    if old.exists():
        _git(home, 'worktree', 'remove', '--force', str(old))
    for folder in (old.parent, old.parent.parent):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    _git(home, 'worktree', 'prune')
    tree = home / 'marcel-landing'
    if not tree.exists():
        _git(home, 'worktree', 'add', '--detach', str(tree))
    return tree


@dataclass(frozen=True)
class _Landing:
    tree: Path
    check: Checker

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

    def _merged_tree(self, target: str, branch: str) -> str | None:
        """The tree of the branch merged onto `target`. A clash still gives a tree, with the clashing files in
        it, so the app files that clash are seen too. None when git cannot merge at all."""
        # Two commits, no flag: git's usage line makes --write-tree the default for them, and git 2.43
        # gives the same tree with and without it (MAR-155). The two-commit mode came in git 2.38.
        written = _try_git(self.tree, 'merge-tree', target, branch).stdout.split()
        return written[0] if written else None

    def _no_mac_here(self, branches: Sequence[str]) -> Report | None:
        """Why the group cannot be checked on this machine, if it cannot. Each branch is looked at on its
        own: a clash is not in the merged folder. What the branch brings to `next` decides, not
        `next...branch`, which picks one of several common points and so counts next's own changes since
        then as the branch's."""
        if shutil.which('xcodebuild'):
            return None
        target = newest(self.tree, NEXT)
        unmergeable = []
        for branch in branches:
            tree = self._merged_tree(target, branch)
            if tree is None:
                unmergeable.append(branch)
            elif _touches(changed_files(self.tree, target, tree), 'src/ios/'):
                return Report(needs_mac=True)
        return Report(unmergeable=tuple(unmergeable)) if unmergeable else None

    def _push(self, base: str) -> bool:
        """What was checked goes to `next`. Words that came to next meanwhile are taken in first."""
        newer = newest(self.tree, NEXT)
        if newer != base and (
            plan(changed_files(self.tree, base, newer))
            or _try_git(self.tree, 'merge', '-m', f'Land on the newest {NEXT}', newer).returncode != 0
        ):
            return False
        return _try_git(self.tree, 'push', 'origin', f'HEAD:refs/heads/{NEXT}').returncode == 0

    def together(self, branches: Sequence[str]) -> Report:
        """One check for all of them. If it fails, each one that fits is reported as failed. A branch that is
        already on next is skipped and named: a landing started again after it broke off does no harm."""
        todo, already = list(branches), ()
        for _ in range(_TRIES):
            base = newest(self.tree, NEXT)
            todo, already = self._not_on(base, branches)
            if not todo:
                return Report(already=already)
            fits = self._merge(base, todo)
            clashed = tuple(branch for branch in todo if branch not in fits)
            needed = plan(changed_files(self.tree, f'{base}..HEAD'))
            if needed and not self.check(self.tree, needed):
                return Report(failed=tuple(fits), clashed=clashed, already=already)
            if self._push(base):
                return Report(landed=tuple(fits), clashed=clashed, already=already)
        return Report(unsettled=tuple(todo), already=already)

    def _not_on(self, base: str, branches: Sequence[str]) -> tuple[list[str], tuple[str, ...]]:
        """The branches still to land, and the ones already on `base`."""
        already = tuple(
            b for b in branches if _try_git(self.tree, 'merge-base', '--is-ancestor', b, base).returncode == 0
        )
        return [b for b in branches if b not in already], already

    def land(self, branches: Sequence[str]) -> Report:
        if refused := self._no_mac_here(branches):
            return refused
        report = self.together(branches)
        if len(report.failed) > 1:
            alone = [self.together([branch]) for branch in report.failed]
            return sum(alone, Report(clashed=report.clashed, already=report.already))
        return report


def home_of(start: Path) -> Path:
    """git's own folder of the copy of the repository `start` is in: the same for every copy."""
    return Path(_git(start, 'rev-parse', '--path-format=absolute', '--git-common-dir'))


def land_branches(start: Path, branches: Sequence[str], check: Checker) -> Report:
    """`start`: any folder in any copy of the repository."""
    home = home_of(start)
    for branch in branches:
        if _try_git(home, 'rev-parse', f'refs/heads/{branch}').returncode != 0:
            raise SystemExit(f'There is no branch called {branch}.')
    with _one_at_a_time(home):
        return _Landing(_landing_folder(home), check).land(branches)


def fetch_from_github(folder: Path, branches: Sequence[str]) -> None:
    """Each branch as GitHub has it now, into this copy, so a branch built on another machine can land here."""
    for branch in branches:
        _git(folder, 'fetch', '--no-tags', 'origin', f'+refs/heads/{branch}:refs/heads/{branch}')


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('branches', nargs='*')
    asked = parser.parse_args(argv).branches
    # Kairos starts the landing with KAIROS_BRANCHES, a space-separated list. Then the branches are fetched here first.
    branches = asked or os.environ.get('KAIROS_BRANCHES', '').split()
    if not branches:
        parser.error('name the branches to land, or set KAIROS_BRANCHES')
    # Not mutated: without a folder, git runs in this same one. FACTORY-1.
    here = Path.cwd()  # pragma: no mutate
    if not asked:
        # Not mutated: without a folder, git runs in this same one. MAR-224.
        fetch_from_github(here, branches)  # pragma: no mutate
    # Not mutated: without a folder, git runs in this same one. FACTORY-1.
    report = land_branches(here, branches, run_checks)  # pragma: no mutate
    for line in report.lines():
        print(line)  # noqa: T201
    return 0 if len(report.landed) + len(report.already) == len(branches) else 1


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
