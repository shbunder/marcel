"""One run of the agent's tests at a time on a computer (MAR-319). Real programs take real turns here, in a home
folder of the test's own, so they never wait for the run these tests are part of."""

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Generator
from pathlib import Path

import pytest

from factory import turn
from factory.land import AGENT
from factory.turn import HELD, main

# Searched for, not counted: mutation testing runs the tests from a copy one folder deeper.
REPO = next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())
FACTORY_HOME = Path(turn.__file__).parents[1]
HANG = 120
"""Only so that a broken turn fails instead of hanging. No test waits for it to pass."""

type Start = Callable[..., subprocess.Popen[str]]


@pytest.fixture(autouse=True)
def _a_computer_of_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('HOME', str(tmp_path / 'home'))
    # These tests run inside a turn themselves. Set, not removed: so what a test puts here is taken away again.
    monkeypatch.setenv(HELD, '')


@pytest.fixture
def start(tmp_path: Path) -> Generator[Start]:
    """Starts a run in a folder of that name: a shell script that takes its turn first."""
    started: list[subprocess.Popen[str]] = []

    def begin(name: str, script: str) -> subprocess.Popen[str]:
        folder = tmp_path / name
        folder.mkdir(exist_ok=True)
        run = subprocess.Popen(
            [sys.executable, '-m', 'factory.turn', 'sh', '-c', script],
            cwd=folder,
            env={**os.environ, 'PYTHONPATH': str(FACTORY_HOME)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        started.append(run)
        return run

    yield begin
    for run in started:
        run.kill()
        run.communicate()


def says(run: subprocess.Popen[str]) -> str:
    """The next line it prints."""
    assert run.stdout
    return run.stdout.readline().rstrip('\n')


# Says it has its turn, goes on when it is told to, and writes down that it is done.
HOLDS = 'echo mine; read go; echo first >> ../order'


def test_the_second_run_says_for_whom_it_waits_and_starts_when_the_first_is_done(start: Start, tmp_path: Path) -> None:
    first = start('one', HOLDS)
    assert says(first) == 'mine'
    second = start('two', 'echo second >> ../order')

    line = says(second)
    first.communicate('go\n', timeout=HANG)
    rest, _ = second.communicate(timeout=HANG)

    one = re.escape(str(tmp_path / 'one'))
    assert re.fullmatch(
        rf"Waiting: {one} runs the agent's tests since \d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d \(process {first.pid}\)\. "
        r'One run at a time on this computer; mine starts by itself\.',
        line,
    )
    assert rest == ''
    assert (tmp_path / 'order').read_text() == 'first\nsecond\n'
    assert second.returncode == 0


def test_a_killed_run_leaves_its_turn_to_the_one_that_waits_and_to_the_next(start: Start) -> None:
    killed = start('one', HOLDS)
    assert says(killed) == 'mine'
    waiting = start('two', 'echo mine')
    assert says(waiting).startswith('Waiting: ')

    killed.kill()

    assert waiting.communicate(timeout=HANG)[0] == 'mine\n'
    # What the killed run wrote down stays in the file, but holds nobody up.
    assert start('three', 'echo mine').communicate(timeout=HANG)[0] == 'mine\n'


def test_a_run_inside_a_run_does_not_wait_for_itself(start: Start) -> None:
    inner = f'"{sys.executable}" -m factory.turn sh -c "echo inside"'

    outer = start('one', f'{inner}; {inner}; echo outside')

    assert outer.communicate(timeout=HANG)[0] == 'inside\ninside\noutside\n'


def test_a_run_that_only_thinks_it_is_inside_another_waits(start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    """The mark of a turn that is over, left in somebody's shell, gives no way past the one that runs now."""
    first = start('one', HOLDS)
    assert says(first) == 'mine'
    monkeypatch.setenv(HELD, '1')

    assert says(start('two', 'true')).startswith('Waiting: ')


def test_what_a_run_leaves_running_does_not_keep_the_turn(start: Start) -> None:
    """The tests start programs of their own. One that outlives its run holds nobody up."""
    leaves = f'"{sys.executable}" -c "import subprocess as s; print(s.Popen([\'sleep\', \'600\'], stdout=-3).pid)"'
    left = int(start('one', leaves).communicate(timeout=HANG)[0])
    try:
        assert start('two', 'echo mine').communicate(timeout=HANG)[0] == 'mine\n'
        os.kill(left, 0)  # it still runs
    finally:
        os.kill(left, 9)


def test_the_run_gives_its_own_exit_code(start: Start) -> None:
    run = start('one', 'exit 7')
    run.communicate(timeout=HANG)
    assert run.returncode == 7


class _BecameTheRunError(Exception):
    pass


@pytest.mark.parametrize('written', ['', '{"folder": "/x"', '[]'])
def test_a_turn_nobody_wrote_down_well_is_still_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], written: str
) -> None:
    file = tmp_path / 'home/.local/state/marcel/agent-tests.turn'
    file.parent.mkdir(parents=True)
    file.write_text(written)
    asked: list[int] = []

    def busy_once(_file: int, how: int) -> None:
        asked.append(how)
        if len(asked) == 1:
            raise BlockingIOError

    def become(program: str, command: list[str]) -> None:
        raise _BecameTheRunError(program, command)

    monkeypatch.setattr(turn.fcntl, 'flock', busy_once)
    monkeypatch.setattr(turn.os, 'execvp', become)
    monkeypatch.chdir(tmp_path)

    with pytest.raises(_BecameTheRunError) as became:
        main(['pytest', '-n', '4'])

    assert became.value.args == ('pytest', ['pytest', '-n', '4'])
    assert capsys.readouterr().out == (
        "Waiting: another run of the agent's tests has the turn. "
        'One run at a time on this computer; mine starts by itself.\n'
    )
    assert asked == [turn.fcntl.LOCK_EX | turn.fcntl.LOCK_NB, turn.fcntl.LOCK_EX]
    noted = json.loads(file.read_text())
    assert (noted['folder'], noted['process']) == (str(tmp_path), os.getpid())
    assert os.environ[HELD] == str(os.getpid())

    # Inside that turn: no lock is asked for again.
    with pytest.raises(_BecameTheRunError):
        main(['pytest'])
    assert len(asked) == 2


def _would_run(*targets: str) -> list[str]:
    """The commands make would give, without running one."""
    clean = {name: value for name, value in os.environ.items() if name not in ('MAKEFLAGS', 'MAKELEVEL', 'MFLAGS')}
    done = subprocess.run(
        ['make', '-n', *targets], cwd=REPO / 'src/agent', env=clean, capture_output=True, text=True, check=True
    )
    return [line for line in done.stdout.splitlines() if 'pytest' in line or 'mutmut run' in line or 'plant' in line]


def test_a_landing_takes_a_turn_for_each_of_its_two_test_runs_and_none_for_the_rest() -> None:
    """So it waits like anybody else, lets others in between, and never holds a turn while it asks for one."""
    tests, other_provider = _would_run(*AGENT.split()[3:])

    assert tests.startswith('uv run python -m factory.turn pytest -n 4 --cov ')
    assert other_provider == 'MARCEL_MODEL=openai:gpt-5 uv run python -m factory.turn pytest -n 4'


def test_a_planted_bug_run_takes_no_turn() -> None:
    """It can take hours: it neither waits for the others nor makes them wait."""
    commands = _would_run('mutation', 'mutation-changed', 'PLANT_IN=marcel_agent/jobs.py')

    assert 'uv run mutmut run' in commands
    assert 'uv run python -m factory.plant marcel_agent/jobs.py' in commands
    assert not any('factory.turn' in command for command in commands)
