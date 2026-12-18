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
_SETTINGS = ('pyproject.toml', 'uv.lock', 'Makefile')
_PLAIN = re.compile(r'[A-Za-z0-9_/]+\.py')


def _is_for_every_file(package: str, path: str) -> bool:
    """The planting, its settings, and what nearly every test goes through."""
    return (
        path in _PLANTING
        or path in [f'{package}/{name}' for name in _SETTINGS]
        or path.startswith(f'{package}/tests/support/')
        or (path.startswith(f'{package}/') and path.endswith('/conftest.py'))
    )


def _product_files(folder: Path) -> list[str]:
    """Every file the full run plants bugs in."""
    settings = tomllib.loads((folder / 'pyproject.toml').read_text())
    sources = settings['tool']['mutmut']['source_paths']
    return sorted(file.relative_to(folder).as_posix() for source in sources for file in (folder / source).rglob('*.py'))


def _bare(name: str) -> str:
    """`sign_ins` and `signins` are one name, and so are `jobs` and `job`, `declare` and `declaring`."""
    name = name.replace('_', '')
    return name.removesuffix('s') if name.endswith('s') else name.removesuffix('e')


def _tests(test: str, file: str) -> bool:
    """Is the name of the product file, or of a folder it is in, part of this test file's name?"""
    words = PurePosixPath(test).stem.split('_')[1:]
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
        return list(json.loads(Path('mutants', f'{file}.meta').read_text())['exit_code_by_key'])
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _outcomes() -> dict[str, str]:
    """What happened to each planted bug."""
    results = subprocess.run(['mutmut', 'results', '--all', 'true'], stdout=subprocess.PIPE, text=True).stdout
    lines = [line.strip().partition(': ') for line in results.splitlines()]
    return {name: outcome for name, _, outcome in lines}


def _plant(files: Sequence[str]) -> dict[str, str]:
    """Suspicious means the tool's own helper process failed. Those are run once more, on their own.
    The exit codes are not used: a run is also a failure when a file has nothing to plant a bug in.
    What counts is that every planted bug has a good outcome."""
    subprocess.run(['mutmut', 'run', *[_pattern(file) for file in files]])
    outcomes = _outcomes()
    again = [name for name, outcome in outcomes.items() if outcome == 'suspicious']
    if again:
        subprocess.run(['mutmut', 'run', *again])
        outcomes = _outcomes()
    return outcomes


def _uncaught(bugs: Iterable[str], outcomes: dict[str, str]) -> list[str]:
    """One line for each planted bug without a good outcome."""
    found = [(bug, outcomes.get(bug, 'no result')) for bug in bugs]
    return [f'{bug}: {outcome}' for bug, outcome in found if outcome not in _ACCEPTED]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('files', nargs='+')
    files = parser.parse_args(argv).files
    print(f'Planting bugs only in: {", ".join(files)}', flush=True)  # noqa: T201
    shutil.rmtree('mutants', ignore_errors=True)

    outcomes = _plant(files)
    planted = {file: _planted(file) for file in files}
    bugs = [bug for found in planted.values() for bug in found or ()]
    problems = _uncaught(bugs, outcomes)
    print(f'Mutation testing: {len(bugs) - len(problems)} of {len(bugs)} planted bugs caught or exempt.')  # noqa: T201
    problems += [f'{file}: the planting did not get to this file' for file in files if planted[file] is None]
    for problem in problems:
        print(f'  {problem}')  # noqa: T201
    return 1 if problems else 0


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
