"""Plant bugs only in the files a group of branches changed, when it lands.

The full run on every file (`make mutation`) is done at night, so a landing need not wait for it.

    python -m factory.plant marcel_agent/api.py marcel_agent/jobs.py

It stands alone, because the kit runs it with its own libraries. Run it from the package's folder.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Collection, Iterable, Sequence
from pathlib import Path, PurePosixPath

# Outcomes that are fine: the tests caught the planted bug, or the code is marked exempt.
_ACCEPTED = ('killed', 'skipped')
# What does the planting, for both packages.
_PLANTING = ('src/agent/factory/plant.py', 'src/agent/factory/mutation_gate.py', 'src/agent/factory/land.py')
# In a package's folder, what nearly every test goes through. The kit's conftest.py hands its tests the example service.
_SHARED = ('tests/support/', 'example/')
# Test files whose own name points to no product file, and the name they are read as.
_READ_AS = {
    'test_fallback': 'test_agent',
    'test_long_results': 'test_files',
    'test_check': 'test_testing',
    'test_connectors': 'test_declare_connections',
}
_PROJECT = 'pyproject.toml'
_SETTINGS = (_PROJECT, 'uv.lock', 'Makefile')
# The tool's own folder: the code with the bugs in it, and what came of them.
_KEPT = Path('mutants')
_PLAIN = re.compile(r'[A-Za-z0-9_/]+\.py')


def _is_for_every_file(package: str, path: str) -> bool:
    """The planting, its settings, and what nearly every test goes through."""
    return (
        path in _PLANTING
        or path in [f'{package}/{name}' for name in _SETTINGS]
        or path.startswith(tuple(f'{package}/{folder}' for folder in _SHARED))
        or (path.startswith(f'{package}/') and path.endswith('/conftest.py'))
    )


def _product_files(folder: Path) -> list[str]:
    """Every file the full run plants bugs in."""
    settings = tomllib.loads((folder / _PROJECT).read_text())
    sources = settings['tool']['mutmut']['source_paths']
    return sorted(file.relative_to(folder).as_posix() for source in sources for file in (folder / source).rglob('*.py'))


def _bare(name: str) -> str:
    """`sign_ins` and `signins` are one name, and so are `jobs` and `job`, `declare` and `declaring`."""
    name = name.replace('_', '')
    return name.removesuffix('s') if name.endswith('s') else name.removesuffix('e')


def _tests(test: str, file: str) -> bool:
    """Is the name of the product file, or of a folder it is in, part of this test file's name?"""
    name = PurePosixPath(test).stem
    words = _READ_AS.get(name, name).split('_')[1:]
    endings = [''.join(words[start:]) for start in range(len(words))]
    parts = [_bare(part) for part in PurePosixPath(file).with_suffix('').parts]
    return any(ending.startswith(part) for ending in endings for part in parts)


def _belonging_to(product: Iterable[str], changed: Collection[str]) -> tuple[str, ...]:
    """The product files that changed themselves, or whose tests did."""
    tests = [path for path in changed if re.match(r'tests/(.*/)?test_[^/]*$', path)]
    return tuple(file for file in product if file in changed or any(_tests(test, file) for test in tests))


def files_to_plant(tree: Path, package: str, changed: Collection[str] | None) -> tuple[str, ...] | None:
    """The files of this package to plant bugs in, named from its folder. None: every file.
    `changed` is named from the top of the repository; None when nobody knows what changed."""
    if changed is None or any(_is_for_every_file(package, path) for path in changed):
        return None
    mine = [path.removeprefix(f'{package}/') for path in changed if path.startswith(f'{package}/')]
    files = _belonging_to(_product_files(tree / package), mine)
    # The names go through make and a shell.
    return files if all(_PLAIN.fullmatch(file) for file in files) else None


def _pattern(file: str) -> str:
    """The tool's names for the bugs in this file: `marcel_agent.api.x_ask__mutmut_1`."""
    return file.removesuffix('.py').replace('/', '.').removesuffix('.__init__') + '.x*'


def _planted(file: str) -> list[str] | None:
    """The tool's own list of the bugs it planted in this file. None: it did not get there, or the list is cut off."""
    try:
        return list(json.loads((_KEPT / f'{file}.meta').read_text())['exit_code_by_key'])
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _outcomes() -> dict[str, str]:
    """What happened to each planted bug."""
    results = subprocess.run(['mutmut', 'results', '--all', 'true'], stdout=subprocess.PIPE, text=True).stdout
    return dict(re.findall(r'(\S+): (.+)', results))


_TRIED_AGAIN = ('suspicious', 'timeout')
"""Suspicious: the tool's helper process failed. Timeout: the run ran out of time on a busy machine.
Both are run once more, alone, after all the others. A missed bug is never tried again."""


def _timed_out(outcomes: dict[str, str]) -> list[str]:
    return [name for name, outcome in outcomes.items() if outcome == 'timeout']


def _try_again(outcomes: dict[str, str]) -> dict[str, str]:
    """Runs again, alone and after all the others, each bug that was suspicious or out of time."""
    again = [name for name, outcome in outcomes.items() if outcome in _TRIED_AGAIN]
    if not again:
        return outcomes
    subprocess.run(['mutmut', 'run', *again])
    return _outcomes()


def _plant(files: Sequence[str]) -> tuple[dict[str, str], list[str]]:
    """The exit codes are not used: a run is also a failure when a file has nothing to plant a bug in.
    What counts is that every planted bug has a good outcome. Also gives back the bugs that ran out of
    time on the first run, so the landing can name them."""
    subprocess.run(['mutmut', 'run', *[_pattern(file) for file in files]])
    outcomes = _outcomes()
    return _try_again(outcomes), _timed_out(outcomes)


def _every_file() -> list[str]:
    """Every file the full run planted bugs in, from the tool's own lists in mutants/."""
    return sorted(path.relative_to(_KEPT).as_posix().removesuffix('.meta') for path in _KEPT.rglob('*.py.meta'))


def _uncaught(bugs: Iterable[str], outcomes: dict[str, str]) -> list[str]:
    """One line for each planted bug without a good outcome."""
    found = [(bug, outcomes.get(bug, 'no result')) for bug in bugs]
    return [f'{bug}: {outcome}' for bug, outcome in found if outcome not in _ACCEPTED]


def _name_timed_out(timed_out: Sequence[str], planted: dict[str, list[str] | None], outcomes: dict[str, str]) -> None:
    """Print each planted bug that ran out of time, with its file, so a later check cannot lose the names."""
    where = {bug: file for file, found in planted.items() for bug in found or ()}
    for bug in timed_out:
        result = 'caught on the one more try' if outcomes.get(bug) in _ACCEPTED else outcomes.get(bug, 'no result')
        print(f'Ran out of time, {where.get(bug, "?")}: {bug}: {result}')  # noqa: T201


def _again() -> int:
    """After the full run: name the out-of-time bugs and try them again. The gate reads the results after."""
    files = _every_file()
    outcomes = _outcomes()
    timed_out = _timed_out(outcomes)
    outcomes = _try_again(outcomes)
    _name_timed_out(timed_out, {file: _planted(file) for file in files}, outcomes)
    return 0


def _landing(files: Sequence[str]) -> int:
    shutil.rmtree(_KEPT, ignore_errors=True)
    outcomes, timed_out = _plant(files)
    planted = {file: _planted(file) for file in files}
    bugs = [bug for found in planted.values() for bug in found or ()]
    problems = _uncaught(bugs, outcomes)
    _name_timed_out(timed_out, planted, outcomes)
    print(f'Mutation testing, only in {", ".join(files)}:')  # noqa: T201
    print(f'{len(bugs) - len(problems)} of {len(bugs)} planted bugs caught or exempt.')  # noqa: T201
    problems += [f'{file}: the planting did not get to this file' for file in files if planted[file] is None]
    for problem in problems:
        print(f'  {problem}')  # noqa: T201
    return 1 if problems else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('files', nargs='*')
    parser.add_argument('--again', action='store_true', help='after the full run: name and retry the out-of-time ones')
    args = parser.parse_args(argv)
    if args.again:
        return _again()
    if not args.files:
        parser.error('name the files to plant bugs in, or pass --again')
    return _landing(args.files)


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
