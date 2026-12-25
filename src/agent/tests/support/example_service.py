"""The kit's own example service (`src/kit/example/service.py`), running as its own program beside a marcel-agent.

For the tests that prove the two together (`tests/pair`), and for trying connections in the app (the stand-in
backend's `--connections`).
"""

import base64
import json
import os
import signal
import socket
import subprocess
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

from marcel_agent.proofs import Proofs
from tests.support.held_port import address_of, hold_a_port

# Looked for upwards, because mutation testing runs these tests from a copy one folder deeper.
KIT = next(folder / 'src' / 'kit' for folder in Path(__file__).parents if (folder / 'src' / 'kit').is_dir())
SERVICE = 'example-family'
"""The name the service was made with, which marcel-agent's proofs name as their audience."""
PASSWORD = 'open-sesame'
"""The one password the example's pretend vault accepts, for any username."""

# Waits until the program that started it is gone, however it ended (as in own_folder.py), then ends the service.
_END_IT_WHEN_ALONE = 'cat; kill -TERM "-$0"'


def the_example(fd: int) -> list[str]:
    return ['uvicorn', '--factory', 'example.service:service.app', '--fd', str(fd)]


class Running:
    """The kit's example service, running as its own program, knowing marcel-agent's public key."""

    def __init__(
        self, key: Path, held: socket.socket | None = None, *, program: Callable[[int], list[str]] | None = None
    ) -> None:
        """`held`: the port to run on; left out, a free one. `program`: what to run, given the
        file descriptor of the socket it listens on; left out, the kit's example service."""
        self._held = held or hold_a_port()
        self.port: int = self._held.getsockname()[1]
        self._base = address_of(self._held)
        self.address = f'{self._base}/mcp'
        # A folder of its own: each start has a new family key, which could not read another's files.
        self.data = Path(tempfile.mkdtemp(prefix='kit-data-', dir=key.parent))
        self._started = subprocess.Popen(
            ['uv', 'run', '--quiet', '--project', str(KIT), *(program or the_example)(self._held.fileno())],
            pass_fds=[self._held.fileno()],
            cwd=KIT,
            # Its own group: the service runs under `uv`, so a signal to the group reaches the service itself.
            start_new_session=True,
            env={
                **os.environ,
                'MARCEL_KIT_AGENT_KEYS': json.dumps(Proofs(key).public_keys()),
                # The example keeps sign-ins, so it starts only with a family key and a folder.
                'MARCEL_KIT_SECRET_KEY': base64.urlsafe_b64encode(os.urandom(32)).decode(),
                'MARCEL_KIT_DATA': str(self.data),
            },
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self._ender = subprocess.Popen(
            ['/bin/sh', '-c', _END_IT_WHEN_ALONE, str(self._started.pid)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            self._wait_until_up()
        except BaseException:
            self.stop()
            raise

    def _wait_until_up(self) -> None:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self._started.poll() is not None:
                raise RuntimeError('the kit service stopped while starting')
            try:
                with urllib.request.urlopen(f'{self._base}/health', timeout=1) as answer:
                    if json.load(answer)['status'] == 'ok':
                        return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError('the kit service did not come up within a minute')

    def freeze(self) -> None:
        """Stops the program where it is, as a service that takes requests and never answers them (MAR-170)."""
        os.killpg(self._started.pid, signal.SIGSTOP)

    def stop(self) -> None:
        if self._started.poll() is None:
            # Continued first, in case a test froze it, so that it can be asked to end.
            os.killpg(self._started.pid, signal.SIGCONT)
            self._started.terminate()
            self._started.wait(timeout=10)
        # Killed before its input closes, so it signals nobody: the service's number may be another program's by now.
        self._ender.kill()
        self._ender.communicate()
        self._held.close()
