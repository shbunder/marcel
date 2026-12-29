"""The test Marcel on the home server: a second marcel-agent beside the live one, with the made-up family.

    make test-marcel-start      start it; the first time also makes its folders and its members
    make test-marcel-update     build the code of this folder, then start that
    make test-marcel-stop       stop it; its folders stay

What it is made of is in `marcel-test/compose.yml`. Every command names that file and the project
`marcel-test`, because a COMPOSE_PROJECT_NAME left in the shell wins over the name in the file,
and `stop` would then take away the containers of another project, such as the live Marcel.
"""

import argparse
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from marcel_agent.family import FamilyFile, Role

SETUP = Path(__file__).with_name('marcel-test')
PROJECT = 'marcel-test'
DATA = '.marcel-test'
BACKUPS = 'marcel-test-backups'
"""Its two folders, in the home folder of whoever starts it, as compose.yml names them."""
SETTINGS = Path('.config', 'marcel-test', 'env.local')
"""Its private settings, in the home folder too. Not in the data folder: the test Marcel can read that one."""

type Run = Callable[[Sequence[str]], int]
"""Runs a command and gives its exit code."""


@dataclass(frozen=True)
class MadeUp:
    id: str
    name: str
    role: Role


MEMBERS = (
    MadeUp('ann', 'Ann De Smet', 'owner'),
    MadeUp('pieter', 'Pieter Claes', 'parent'),
    MadeUp('noor', 'Noor Claes', 'member'),
)
"""The members, with the ids the made-up family's service knows them by (src/kit/made_up_family/world.py)."""
DAILY_LIMIT = '2'
"""US dollars a day for each of them. They are made up, but their model is paid for, and the internet can reach them."""


def run_command(command: Sequence[str]) -> int:
    return subprocess.run(command).returncode


def compose(*words: str, images: Path | None = None) -> tuple[str, ...]:
    """`images`: a second compose file, which names the images to run instead of building them here."""
    files = [SETUP / 'compose.yml', *([images] if images else [])]
    return ('docker', 'compose', '-p', PROJECT, *(word for file in files for word in ('-f', str(file))), *words)


def settings_file(home: Path) -> Path:
    """The test Marcel's private settings. In the home folder, as its data is: the same for every copy of the code."""
    return home / SETTINGS


def make_folders(home: Path) -> None:
    for folder in (DATA, BACKUPS):
        # Made here, not by Docker: a folder Docker makes belongs to root, and Marcel could not write to it.
        (home / folder).mkdir(mode=0o700, exist_ok=True)


def readying_members(home: Path, images: Path | None = None) -> Iterator[tuple[str, ...]]:
    """The commands that add the made-up members who are not there yet, and limit those who have no daily limit."""
    limits = {member.id: member.daily_budget_usd for member in FamilyFile(home / DATA / 'family.json').members()}
    for member in MEMBERS:
        if member.id not in limits:
            # No token is typed: no member has one of their own.
            yield _members('add', member.name, '--id', member.id, '--role', member.role, images=images)
        elif limits[member.id] is None:
            yield _members('change', member.id, images=images)


def _steps(action: str, home: Path) -> Iterator[tuple[str, ...]]:
    """The commands of an action, in order."""
    if action == 'stop':
        yield compose('down')
        return
    _refuse_without_settings(home)
    make_folders(home)
    if action == 'update':
        yield compose('build')
    yield from readying_members(home)
    # An update replaces both containers, also when only the family's code changed: marcel-agent keeps
    # a copy of that service's tools from when it started, and would go on offering the old ones.
    replacing = ('--force-recreate',) if action == 'update' else ()
    yield compose('up', '-d', '--wait', *replacing)


def _refuse_without_settings(home: Path) -> None:
    settings = settings_file(home)
    if not settings.exists():
        sys.exit(
            f"{settings} is missing. Make it, readable by you only, with the test Marcel's own ANTHROPIC_API_KEY in it."
        )


def _members(*words: str, images: Path | None) -> tuple[str, ...]:
    """The owner's own command for the family, with the daily limit."""
    command = ('/app/.venv/bin/python', '-m', 'marcel_agent.members', *words, '--daily-budget', DAILY_LIMIT)
    return compose('run', '--rm', '-T', '--no-deps', 'marcel-test', *command, images=images)


def main(argv: Sequence[str] | None = None, *, home: Path | None = None, run: Run = run_command) -> int:
    """Runs the commands of the action, up to the first that fails. Gives that one's exit code."""
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'update', 'stop'])
    action = parser.parse_args(argv).action
    for command in _steps(action, home or Path.home()):
        if code := run(command):
            return code
    return 0


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
