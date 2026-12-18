"""A temporary folder that goes when the program that made it ends, however it ends (MAR-66).

A program that is killed cannot tidy up itself, and planted-bug runs (mutation testing) end every
test run that way or without the usual goodbye. So a small shell waits beside it. The program
holds the other end of the shell's input and never writes to it: when the program is gone, the
system closes that end, the shell wakes up and removes the folder.

As a pytest plugin, which `tests/conftest.py` loads, this gives each test run one such folder for
everything: `tmp_path`, `tempfile`, and the programs the tests start. To keep what a failed test
wrote, run it with `--basetemp=<a folder>`.
"""

import contextlib
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

# Tried a few times: a program the killed one had started may still be writing in the folder.
_REMOVE_IT_WHEN_ALONE = 'cat; for _ in 1 2 3 4 5; do rm -rf "$0" && exit; sleep 1; done'


@contextmanager
def own_folder(prefix: str) -> Generator[Path]:
    """A new temporary folder, gone when this ends or when the program does."""
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    remover = subprocess.Popen(
        ['/bin/sh', '-c', _REMOVE_IT_WHEN_ALONE, str(folder)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # Ctrl-C reaches every program of the terminal's group: this one has to outlive it.
        start_new_session=True,
    )
    try:
        yield folder
    finally:
        remover.communicate()


@contextmanager
def _everything_temporary_in(folder: Path) -> Generator[None]:
    """`tempfile` reads TMPDIR once and then remembers it, so both are set, and put back."""
    with pytest.MonkeyPatch.context() as patched:
        patched.setenv('TMPDIR', str(folder))
        patched.setattr(tempfile, 'tempdir', str(folder))
        yield


@pytest.hookimpl(tryfirst=True)  # before pytest settles where `tmp_path` goes
def pytest_configure(config: pytest.Config) -> None:
    if hasattr(config, 'workerinput'):
        return  # One of several processes of a run (pytest-xdist): it was started with the run's TMPDIR.
    running = contextlib.ExitStack()
    config.add_cleanup(running.close)
    folder = running.enter_context(own_folder('marcel-tests-'))
    running.enter_context(_everything_temporary_in(folder))
    if config.option.basetemp is None:
        config.option.basetemp = folder / 'pytest'
