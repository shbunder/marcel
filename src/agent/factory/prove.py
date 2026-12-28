"""Prove what is on `next` before it can reach main: plant bugs in the product files that differ between main and next.

    make prove        (from the repo root; or cd src/agent && uv run python -m factory.prove)

Landings put finished branches on `next` (factory/land.py), with every check but this one. Then this plants
bugs, as a landing did before, only in the product files that differ between main and next: the choice of
files is plant.py's. Each bug no test noticed is named, with its file and the tickets that changed that file.
When none is left, the commit of `next` is written down in git's folder, and `make promote`
(factory/promote.py) moves main to exactly that commit and to no other.

It is also written down for the whole computer, outside every copy of the repository (`proofs_file()`), under the
repository's own name: the live Marcel is started from another copy than the one Kairos proves in, and
`make deploy-prod` there reads it (MAR-337). Each run also names its copy there, so a proof that copy wrote in
its own git folder before counts too, without copying it.

Nothing new on `next` (it is main, or it was proven already): it says so and does nothing.
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from factory.land import (
    _INSTALL,
    MAIN,
    NEXT,
    _clean_environment,
    _git,
    _landing_folder,
    _one_at_a_time,
    _planting,
    changed_files,
    home_of,
    newest,
)

PROVEN = 'marcel-proven.json'
"""In git's folder: the commit of `next` that the last proof passed, when, and the commits that passed earlier."""
PROOFS = 'MARCEL_PROOFS'
"""Where the computer's record of proofs is, when not in the usual place (`proofs_file()`)."""
PACKAGES = ('src/agent', 'src/kit')
_PROBLEM = re.compile(r'^  (?:(?P<file>[^\s:]+\.py): )?(?P<bug>[^\s:]+): (?P<outcome>.+)$', re.MULTILINE)
"""One line of a report for a bug nobody noticed: two spaces, the bug's name, its outcome. The report of a run
over a whole package (mutation_gate.py) says the file first, named from the package's folder; plant.py's does not."""
_MUTANT = re.compile(r'\.x(?:_|ǁ)')
"""Where a mutmut bug's module name ends: `.x_name` for a function, `.xǁClassǁmethod` for a method."""
_TICKET = re.compile(r'([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d+[a-z]?)\b')
"""A ticket key at the start of a commit message, such as MAR-224 or APP-TEST-1."""

type Planter = Callable[[Path, str, tuple[str, ...]], tuple[bool, str]]
"""Plants bugs with these commands in one package's folder: did they all pass, and what did they print?"""


def plant_in_package(tree: Path, package: str, commands: tuple[str, ...]) -> tuple[bool, str]:
    """Installs the libraries, then plants. What was printed is kept: the names of the bugs come from it."""
    printed = []
    with tempfile.TemporaryDirectory() as temporary:
        environment = {**_clean_environment(), 'PYTEST_DEBUG_TEMPROOT': temporary}
        for command in (*_INSTALL, *commands):
            done = subprocess.run(shlex.split(command), cwd=tree, env=environment, capture_output=True, text=True)
            printed.append(done.stdout + done.stderr)
            if done.returncode != 0:
                return False, ''.join(printed)
    return True, ''.join(printed)


def file_of(package: str, bug: str) -> str:
    """The file a planted bug is in, from its name: `marcel_agent.api.x_ask__mutmut_1` and a method's
    `marcel_agent.api.xǁFooǁbar__mutmut_1` are both `marcel_agent/api.py`.
    A file the planting did not get to stands there itself, named from the package's folder."""
    if not _MUTANT.search(bug):
        return f'{package}/{bug}'
    module = _MUTANT.split(bug, maxsplit=1)[0]
    return f'{package}/{module.replace(".", "/")}.py'


def tickets_of(tree: Path, since: str, until: str, file: str) -> list[str]:
    """The tickets whose commits changed this file between two commits, from their messages. Merges are
    left out: their own message names a branch, and the commits on it name the ticket."""
    subjects = _git(tree, 'log', '--no-merges', '--format=%s', f'{since}..{until}', '--', file).splitlines()
    found: list[str] = []
    for subject in subjects:
        match = _TICKET.match(subject)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found


def read_proven(home: Path) -> dict[str, object] | None:
    """What the last proof passed, or None when nothing was proven yet."""
    try:
        return json.loads((home / PROVEN).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _in_this_copy(home: Path) -> list[str]:
    """Every commit a proof passed, as this copy of the repository wrote it in its own git folder."""
    record = read_proven(home) or {}
    earlier = record.get('earlier')
    commits = [record.get('commit'), *(earlier if isinstance(earlier, list) else ())]
    return [str(commit) for commit in commits if commit]


class UnreadableProofsError(Exception):
    """The computer's record of proofs is there, but is not one: nothing in it counts, and nothing is added."""


def proofs_file() -> Path:
    """The record of proofs of this computer, the same for each copy of the repository on it: in the home folder of
    the user who runs Kairos and the live Marcel, outside every copy, so none of them keeps its own."""
    if named := os.environ.get(PROOFS):
        return Path(named)
    state = os.environ.get('XDG_STATE_HOME') or str(Path.home() / '.local' / 'state')
    return Path(state) / 'marcel' / 'proofs.json'


def repository_of(home: Path) -> str:
    """The repository a copy is of: the address of its origin, without how it is reached
    (`git@github.com:a/b.git` and `https://token@github.com/a/b` are both `github.com/a/b`).
    A copy without an origin is a repository of its own."""
    found = subprocess.run(
        ['git', 'config', '--get', 'remote.origin.url'], cwd=home, capture_output=True, text=True, check=False
    )
    address = found.stdout.strip()
    if not address:
        return str(home.resolve())
    address = re.sub(r'^[a-z][a-z0-9+.-]*://', '', address)
    host, slash, path = address.partition('/')
    address = host.rsplit('@', 1)[-1].replace(':', '/', 1) + slash + path
    return address.removesuffix('/').removesuffix('.git').lower()


def _read_proofs() -> dict[str, dict[str, list[str]]]:
    file = proofs_file()
    try:
        record = json.loads(file.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UnreadableProofsError(f'The record of proofs, {file}, cannot be read: {error}') from error
    repositories = record.get('repositories') if isinstance(record, dict) else None
    if not isinstance(repositories, dict):
        raise UnreadableProofsError(f'The record of proofs, {file}, is not one: it names no repositories.')
    return repositories


def _proofs_of(home: Path) -> dict[str, list[str]]:
    one = _read_proofs().get(repository_of(home))
    if not isinstance(one, dict):
        return {'commits': [], 'copies': []}
    return {key: [item for item in one.get(key) or [] if isinstance(item, str)] for key in ('commits', 'copies')}


def all_proven(home: Path) -> list[str]:
    """Every commit a proof on this computer passed for the repository this copy is of, the last one first:
    in the computer's record, and in the git folder of each copy that ever proved or promoted, this one too.
    `make deploy-prod` puts no other live. Raises UnreadableProofsError when the computer's record cannot be read."""
    proofs = _proofs_of(home)
    commits = list(proofs['commits'])
    for copy in [str(home), *proofs['copies']]:
        commits.extend(commit for commit in _in_this_copy(Path(copy)) if commit not in commits)
    return commits


def remember(home: Path, commit: str | None = None) -> None:
    """Writes in the computer's record that this copy proves this repository, the commit it proved first,
    and what it wrote in its own git folder before. A record that cannot be read is not written over."""
    file = proofs_file()
    repositories = _read_proofs()
    name = repository_of(home)
    proofs = _proofs_of(home)
    commits = [commit] if commit else []
    for known in [*proofs['commits'], *_in_this_copy(home)]:
        if known not in commits:
            commits.append(known)
    copies = proofs['copies'] if str(home) in proofs['copies'] else [*proofs['copies'], str(home)]
    repositories[name] = {'commits': commits, 'copies': copies}
    file.parent.mkdir(parents=True, exist_ok=True)
    written = file.with_name(f'{file.name}.{os.getpid()}')
    written.write_text(json.dumps({'repositories': repositories}, indent=2) + '\n')
    written.replace(file)


def _write_proven(home: Path, commit: str, planted_in: list[str]) -> None:
    proved = datetime.now(UTC).isoformat(timespec='seconds')
    record = {'commit': commit, 'proved': proved, 'planted_in': planted_in, 'earlier': _in_this_copy(home)}
    (home / PROVEN).write_text(json.dumps(record, indent=2) + '\n')
    remember(home, commit)


def _not_caught(tree: Path, package: str, printed: str, span: tuple[str, str]) -> list[str]:
    """One line for each planted bug that no test noticed, with its file and the tickets that changed it."""
    lines = []
    for found in _PROBLEM.finditer(printed):
        said = found.group('file')
        file = f'{package}/{said}' if said else file_of(package, found.group('bug'))
        tickets = ', '.join(tickets_of(tree, *span, file)) or 'no ticket named in its commits'
        lines.append(f'Not caught: {found.group("bug")} ({found.group("outcome")}) in {file}. Changed by: {tickets}')
    return lines


def _plant_all(
    tree: Path, plant: Planter, changed: list[str] | None, span: tuple[str, str]
) -> tuple[list[str], list[str]]:
    """Plants in each package that has product files changed. Gives the files planted in, and what was not caught."""
    planted_in: list[str] = []
    not_caught: list[str] = []
    for package in PACKAGES:
        planning = _planting(tree, package, changed)
        if not planning.checks:
            continue
        planted_in.extend(planning.planted)
        passed, printed = plant(tree, package, planning.checks)
        problems = _not_caught(tree, package, printed, span)
        if not passed and not problems:
            problems = [f'The planting of {package} failed. What it printed:', printed]
        not_caught.extend(problems)
    return planted_in, not_caught


def prove(start: Path, plant: Planter = plant_in_package) -> int:
    home = home_of(start)
    with _one_at_a_time(home):
        try:
            remember(home)
        except UnreadableProofsError as error:
            print(f'{error} Nothing is proven until it is repaired or moved away.')  # noqa: T201
            return 1
        tree = _landing_folder(home)
        main = newest(tree, MAIN)
        next_ = newest(tree, NEXT)
        if next_ == main:
            print(f'Nothing new on {NEXT}: it is {MAIN}. Nothing to prove.')  # noqa: T201
            return 0
        if (read_proven(home) or {}).get('commit') == next_:
            print(f'Nothing new on {NEXT} since it was proven: {next_[:8]}. Nothing to prove.')  # noqa: T201
            return 0
        _git(tree, 'checkout', '--force', '--detach', next_)
        _git(tree, 'clean', '-fd')
        planted_in, not_caught = _plant_all(tree, plant, changed_files(tree, main, next_), (main, next_))
        for line in not_caught:
            print(line)  # noqa: T201
        if not_caught:
            print(f'NOT proven: {next_[:8]} stays unproven, and make promote will not move {MAIN} to it.')  # noqa: T201
            return 1
        _write_proven(home, next_, planted_in)
        where = ', '.join(planted_in) or 'no product file differs from main'
        print(f'Proven: {NEXT} is {next_[:8]}, with bugs planted in: {where}. make promote moves {MAIN} to it.')  # noqa: T201
        return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args(argv)
    # Not mutated: without a folder, git runs in this same one. MAR-224.
    here = Path.cwd()  # pragma: no mutate
    # Not mutated: without a folder, git runs in this same one. MAR-224.
    return prove(here)  # pragma: no mutate


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
