"""Nothing the tests or the stand-in backend make stays in the computer's temporary folder (MAR-66)."""

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

AGENT = Path(__file__).parents[2]


def test_every_test_works_in_the_folder_of_its_run(tmp_path: Path) -> None:
    """The tests that run right now have the plugin: what they make goes with the run's folder."""
    runs_own = Path(tempfile.gettempdir())
    assert runs_own.name.startswith('marcel-tests-')
    assert os.environ['TMPDIR'] == str(runs_own)


@pytest.mark.parametrize('spread', [[], ['-n', '1']], ids=['in one process', 'spread over processes'])
def test_a_run_leaves_nothing_behind(tmp_path: Path, spread: list[str]) -> None:
    temporary, done = _run(tmp_path, 'pass', *spread)
    assert done.returncode == 0, done.stdout
    assert list(temporary.iterdir()) == []


@pytest.mark.parametrize(
    ('main_process', 'spread'),
    [('os.getpid()', []), ('os.getppid()', ['-n', '1'])],
    ids=['in one process', 'spread over processes'],
)
def test_a_run_that_is_killed_halfway_leaves_nothing_behind(
    tmp_path: Path, main_process: str, spread: list[str]
) -> None:
    temporary, done = _run(tmp_path, f'os.kill({main_process}, signal.SIGKILL)', *spread)
    assert done.returncode == -signal.SIGKILL, done.stdout
    _wait_until_empty(temporary)


def test_a_folder_asked_for_with_basetemp_is_kept(tmp_path: Path) -> None:
    """To look at what a failed test wrote."""
    kept = tmp_path / 'kept'
    _, done = _run(tmp_path, 'pass', f'--basetemp={kept}')
    assert done.returncode == 0, done.stdout
    assert [path.name for path in kept.rglob('written')] == ['written']


@pytest.mark.parametrize('how', [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])
def test_the_stand_in_backend_takes_its_folder_with_it_however_it_is_stopped(
    tmp_path: Path, how: signal.Signals
) -> None:
    backend = subprocess.Popen(
        [sys.executable, '-m', 'tests.support.stand_in_backend', '--port', '0'],
        cwd=AGENT,
        env={**os.environ, 'TMPDIR': str(tmp_path)},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        assert backend.stdout is not None
        said = ''
        while 'Uvicorn running' not in said:  # from here on it listens to signals
            line = backend.stdout.readline()
            assert line, said
            said += line
        folder = Path(said.split('Its data is in ')[1].split('\n')[0])
        assert folder.parent == tmp_path
        assert (folder / 'family.json').exists()
        # As Ctrl-C does: to the backend and to every program of its group.
        os.killpg(backend.pid, how)
        backend.communicate(timeout=20)
    finally:
        backend.kill()
        backend.communicate()
    _wait_until_empty(tmp_path)


def _run(tmp_path: Path, ending: str, *options: str) -> tuple[Path, subprocess.CompletedProcess[str]]:
    """A test run of its own, with one test that makes folders both ways and then does `ending`.
    Gives the temporary folder it was given, and how it went."""
    temporary = tmp_path / 'temporary'
    temporary.mkdir()
    test = tmp_path / 'test_one.py'
    test.write_text(
        'import os, signal, tempfile\n'
        'def test_one(tmp_path):\n'
        '    tempfile.mkdtemp()\n'
        "    (tmp_path / 'written').touch()\n"
        f'    {ending}\n'
    )
    # Settings of its own: without them pytest looks through every folder above the test.
    settings = tmp_path / 'pytest.ini'
    settings.write_text('[pytest]\n')
    command = [sys.executable, '-m', 'pytest', '-q', '-p', 'tests.support.own_folder', '--noconftest', *options]
    done = subprocess.run(
        [*command, '-c', str(settings), str(test)],
        cwd=AGENT,
        env={**os.environ, 'TMPDIR': str(temporary)},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=60,
    )
    return temporary, done


def _wait_until_empty(folder: Path) -> None:
    """What was killed cannot tidy up itself: its folder goes a moment later."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and list(folder.iterdir()):
        time.sleep(0.05)
    assert list(folder.iterdir()) == []
