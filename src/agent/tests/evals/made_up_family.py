"""The made-up family (EVAL-3), started for the real-model checks the way a family starts its own service.

Its service (`src/kit/made_up_family/`) runs as its own program, built with the connection kit,
on a free port held for it, knowing marcel-agent's public key. Each task's Marcel is pointed at it
by its address and name, and reaches it the way it reaches a real family's service: one group at a
time, with a signed proof naming the member on every call. Before a task the runner builds its world
afresh; after it, reads what is true. Both go to `/world`, with a key only this run knows.
"""

import base64
import contextlib
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Generator
from datetime import date
from pathlib import Path
from typing import Any

from marcel_agent.proofs import KEY_FILE, Proofs
from tests.support.held_port import address_of, hold_a_port

NAME = 'made-up-family'
"""The name the service was made with, which marcel-agent's proofs name as their audience."""
# Looked for upwards, because mutation testing runs these tests from a copy one folder deeper.
KIT = next(folder / 'src' / 'kit' for folder in Path(__file__).parents if (folder / 'src' / 'kit').is_dir())
_UV = ('uv', 'run', '--quiet', '--project', str(KIT))
_UP_WITHIN = 60.0
"""Seconds the service may take to start: the first start may install the kit's libraries."""


class MadeUpFamily:
    """The made-up family's service, running. `key_file`: marcel-agent's signing key, which the
    service knows; each task's Marcel signs with a copy of it."""

    def __init__(self, folder: Path, day: date | None = None) -> None:
        Proofs.in_folder(folder).public_keys()
        self.key_file = folder / KEY_FILE
        self.day = day  # the day the world is built around on each reset; left out, today in Gent
        self._held = hold_a_port()
        self._base = address_of(self._held)
        self.address = f'{self._base}/mcp'
        self._key = base64.urlsafe_b64encode(os.urandom(32)).decode()
        self._started = self._start()
        try:
            self._wait_until_up()
            # Built around its day before anything reads it: until a reset, the service holds the real day's
            # world, and a task that reads the world first (next_monday) would read the wrong week.
            self.reset()
        except BaseException:
            self.stop()
            raise

    def _start(self) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            [*_UV, 'uvicorn', '--factory', 'made_up_family.service:app', '--fd', str(self._held.fileno())],
            pass_fds=[self._held.fileno()],
            cwd=KIT,
            env={
                **os.environ,
                'MARCEL_KIT_AGENT_KEYS': json.dumps(Proofs(self.key_file).public_keys()),
                'MADE_UP_FAMILY_KEY': self._key,
            },
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def reset(self) -> dict[str, Any]:
        """Builds the world afresh, around the day it was started for, or today in Gent. Gives it."""
        sent = {} if self.day is None else {'today': self.day.isoformat()}
        return self._world('/world/reset', json.dumps(sent).encode())

    def state(self) -> dict[str, Any]:
        """Everything true in the world now."""
        return self._world('/world')

    def stop(self) -> None:
        self._started.terminate()
        self._started.wait(timeout=10)
        self._held.close()

    def _world(self, path: str, sent: bytes | None = None) -> dict[str, Any]:
        asked = urllib.request.Request(
            self._base + path,
            data=sent,
            headers={'Authorization': f'Bearer {self._key}', 'Content-Type': 'application/json'},
        )
        with urllib.request.urlopen(asked, timeout=10) as answer:
            return json.load(answer)

    def _wait_until_up(self) -> None:
        deadline = time.monotonic() + _UP_WITHIN
        while time.monotonic() < deadline:
            if self._started.poll() is not None:
                raise RuntimeError('the made-up family stopped while starting')
            try:
                with urllib.request.urlopen(f'{self._base}/health', timeout=1):
                    return
            except (urllib.error.URLError, OSError):
                time.sleep(0.2)
        raise RuntimeError(f'the made-up family did not come up within {_UP_WITHIN:.0f} seconds')


@contextlib.contextmanager
def made_up_family(folder: Path, day: date | None = None) -> Generator[MadeUpFamily]:
    """The made-up family's service, from start to stop. `folder`: where marcel-agent's key is made.
    `day`: the day its world is built around; left out, today in Gent."""
    family = MadeUpFamily(folder, day)
    try:
        yield family
    finally:
        family.stop()
