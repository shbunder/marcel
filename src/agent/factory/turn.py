"""One run of the agent's tests at a time on this computer: the others wait their turn (MAR-319).

    python -m factory.turn pytest -n 4

Several sessions share one computer. Side by side, their tests make each other too slow and run out of time.

The turn is a lock on a file in the home folder, which every copy of the repository sees. This program takes
the lock and then becomes the run itself, so the system lets go of it when the run ends, however it ends. There
is nothing to tidy up after a run that was killed.

A landing asks for a turn for each of its test runs, like anybody else, and holds none in between. A planted-bug
run asks for none: it can take hours, and would make everybody wait that long. A run inside a run has its turn
already.
"""

import fcntl
import json
import os
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

HELD = 'MARCEL_TESTS_TURN'
"""Told to everything a run starts: the process that has the turn."""


def _holder(file: int) -> dict[str, object]:
    """What the run that has the turn wrote down. Empty when it is only just writing it."""
    try:
        noted = json.loads(os.pread(file, 10_000, 0))
    except ValueError:
        return {}
    return noted if isinstance(noted, dict) else {}


def _waiting_for(holder: dict[str, object]) -> str:
    who = "another run of the agent's tests has the turn"
    if holder:
        who = f"{holder['folder']} runs the agent's tests since {holder['since']} (process {holder['process']})"
    return f'Waiting: {who}. One run at a time on this computer; mine starts by itself.'


def take_turn(home: Path) -> None:
    """Comes back when this process has the turn. It keeps it until it ends."""
    folder = home / '.local' / 'state' / 'marcel'
    folder.mkdir(parents=True, exist_ok=True)
    # Never closed here: the lock lasts as long as this file is open.
    file = os.open(folder / 'agent-tests.turn', os.O_RDWR | os.O_CREAT, 0o600)
    if os.environ.get(HELD) == str(_holder(file).get('process')):
        os.close(file)
        return
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(_waiting_for(_holder(file)), flush=True)  # noqa: T201
        fcntl.flock(file, fcntl.LOCK_EX)
    now = datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')
    os.ftruncate(file, 0)
    os.pwrite(file, json.dumps({'folder': str(Path.cwd()), 'since': now, 'process': os.getpid()}).encode(), 0)
    # The run this process becomes keeps the file open. What that run starts does not get it.
    os.set_inheritable(file, True)
    os.environ[HELD] = str(os.getpid())


def main(command: Sequence[str]) -> None:
    take_turn(Path.home())
    os.execvp(command[0], list(command))


if __name__ == '__main__':  # pragma: no cover
    main(sys.argv[1:])
