"""What `make deploy-dev` (deploy_dev.py) and `make deploy-prod` (deploy_prod.py) share: running a command, one
deploy at a time on a computer, whether a Marcel answers for a commit, and how a failure is told.

A failure whose cause lies outside the change (Docker does not answer, the network fails, another deploy runs)
writes `retry` to the file KAIROS_RESULT names, so that Kairos tries again and sends no ticket back for it.
"""

import fcntl
import json
import os
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

PYTHON = '/app/.venv/bin/python'
START_LIMIT = 180
"""Seconds a Marcel gets to start and be healthy. Its own check runs every 30 seconds."""
LOCK_WAIT = 900.0
_OUTSIDE = (
    'Cannot connect to the Docker daemon',
    'Is the docker daemon running',
    'port is already allocated',
    'dial tcp',
    'i/o timeout',
    'TLS handshake timeout',
    'context deadline exceeded',
    'no such host',
    'Could not resolve host',
    'connection reset by peer',
    'dns error',
    'unable to access',
    'no space left on device',
)
"""What Docker, git, uv and the network say when the cause is not the change."""


class DeployError(Exception):
    """Ends the command with this sentence. `retry`: the cause lies outside the change."""

    def __init__(self, sentence: str, *, retry: bool = False) -> None:
        super().__init__(sentence)
        self.retry = retry


type Docker = Callable[[Sequence[str]], str]
"""Runs docker with these words and gives what it printed. Raises DeployError when docker refuses."""


def say(line: str) -> None:
    # At once: what docker prints goes to the same screen, and Kairos keeps the order.
    print(line, flush=True)  # noqa: T201


def run(command: Sequence[str], *, folder: Path | None = None, both: bool = False) -> str:
    """What the command printed; `both`: with its errors, in the order they came. A COMPOSE_... or GIT_... left in
    the shell is not passed on: it could name another project than the one meant."""
    environment = {name: value for name, value in os.environ.items() if not name.startswith(('COMPOSE_', 'GIT_'))}
    errors = subprocess.STDOUT if both else subprocess.PIPE
    done = subprocess.run(command, cwd=folder, env=environment, stdout=subprocess.PIPE, stderr=errors, text=True)
    if done.returncode != 0:
        said = f'{done.stderr or ""}\n{done.stdout}'.strip()
        last = '\n'.join(said.splitlines()[-25:])
        words = ' '.join(command[:4])
        raise DeployError(f'`{words} ...` failed:\n{last}', retry=any(cause in said for cause in _OUTSIDE))
    return done.stdout


def run_docker(words: Sequence[str]) -> str:
    # A container's log comes over both ways, and its first line can be on either.
    return run(['docker', *words], both=words[0] == 'logs')


def git(folder: Path, *words: str) -> str:
    return run(['git', *words], folder=folder).strip()


def git_agrees(folder: Path, *words: str) -> bool:
    """For the questions git answers with its exit code, such as `diff --quiet`. No answer counts as no."""
    try:
        git(folder, *words)
    except DeployError:
        return False
    return True


def newest_on(folder: Path, branch: str) -> str:
    try:
        git(folder, 'fetch', 'origin', branch)
    except DeployError as failed:
        raise DeployError(f'GitHub could not be asked for the newest {branch}. {failed}', retry=True) from None
    return git(folder, 'rev-parse', 'FETCH_HEAD')


def same_code(folder: Path, old: str, new: str) -> bool:
    """Whether marcel-agent and the kit are the same in both. A commit git does not know counts as different."""
    return git_agrees(folder, 'diff', '--quiet', old, new, '--', ':/src/agent', ':/src/kit')


def docker_answers(docker: Docker) -> None:
    try:
        docker(['version'])
    except DeployError as failed:
        raise DeployError(f'Docker does not answer, so nothing was changed. {failed}', retry=True) from None


def inspect(docker: Docker, kind: str, name: str) -> dict[str, Any] | None:
    """What docker knows of this container or image. None when there is none."""
    try:
        (found,) = json.loads(docker([kind, 'inspect', name]))
    except DeployError as failed:
        if failed.retry:
            raise
        return None
    return found


def commit_in(image: dict[str, Any] | None) -> str:
    """The commit an image says it was built from, as its log will. Empty when it does not say."""
    lines = (image or {}).get('Config', {}).get('Env') or []
    return next((line.partition('=')[2] for line in lines if line.startswith('MARCEL_COMMIT=')), '')


def health(address: str) -> bool:
    """Whether a Marcel at this address (127.0.0.1:7421) says it is well."""
    for pause in (0.5, 1, 2, 0):
        try:
            with urllib.request.urlopen(f'http://{address}/health', timeout=5) as answer:
                return json.load(answer) == {'status': 'ok'}
        except (OSError, ValueError):
            time.sleep(pause)
    return False


def refuse_unless_it_answers(docker: Docker, container: str, address: str, commit: str) -> None:
    """`commit`: what the first line of its log must name. Empty for an image that does not say its commit."""
    if not health(address):
        raise DeployError(f'{container} does not answer at http://{address}/health.')
    first = next(iter(docker(['logs', container]).splitlines()), '')
    if commit and f'commit {commit}' not in first:
        raise DeployError(
            f'The first line of the log of {container} does not name commit {commit[:8]}. It says: {first}'
        )


def log_end(docker: Docker, container: str) -> str:
    """Why a container did not start is in its log."""
    try:
        return f'Its log ends with:\n{docker(["logs", "--tail", "15", container]).strip()}'
    except DeployError as failed:
        return f'Its log cannot be read: {failed}'


@contextmanager
def one_at_a_time(home: Path, wait: float = LOCK_WAIT) -> Generator[None]:
    """One deploy on this computer. In the home folder: each copy of the repository would have a lock of its own."""
    folder = home / '.local' / 'state' / 'marcel'
    folder.mkdir(parents=True, exist_ok=True)
    until = time.monotonic() + wait
    with (folder / 'deploy.lock').open('w') as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise DeployError(
                        'Another deploy is running here. Try again when it is done.', retry=True
                    ) from None
                time.sleep(min(1, wait))
        yield


def ending(work: Callable[[], None]) -> int:
    """Runs the work and gives the exit code. A failure is told as it is."""
    try:
        work()
    except DeployError as stop:
        print(stop, file=sys.stderr, flush=True)  # noqa: T201
        if stop.retry and (result := os.environ.get('KAIROS_RESULT')):
            Path(result).write_text('retry')
        return 1
    return 0
