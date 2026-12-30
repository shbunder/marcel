"""MAR-164: a member's open phones are told at once when their conversation changed (ADR-026, point 8).

Through the HTTP address, as the app reaches it. A phone's connection is read in a thread, so a test can wait for
what it is told while the rest of the test goes on.
"""

import asyncio
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Coroutine, Generator, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest

from marcel_agent.live import Live
from tests.support.app_driver import FAMILY, PATIENCE, AppDriver, family_file, nothing_else_moves, start_marcel
from tests.support.held_port import address_of, hold_a_port

ANN_TOKEN = 'ann-app-token'
# From the top of the repository: planted bugs run the tests in a copy of this package without the Dockerfile.
REPO = next(folder for folder in Path(__file__).resolve().parents if (folder / 'docker-compose.yml').exists())
DOCKERFILE = REPO / 'src/agent/Dockerfile'
ANN = {'Authorization': f'Bearer {ANN_TOKEN}'}
BEN = {'Authorization': 'Bearer ben-app-token'}

WAIT_SECONDS = PATIENCE
"""Longest a test waits for the server to tell a phone something: only a guard against a hang, as a busy machine may
take long though the server looks once a second (MAR-301)."""


class Phone:
    """One open connection to `GET /conversation/changes`, read in a thread: each event it is sent, in order."""

    def __init__(self, lines: 'queue.Queue[str | None]') -> None:
        self._lines = lines
        self._name = ''
        # Each event as `{'event': name, ...its data}`. A comment that keeps the connection alive is not an event.
        self.events: list[dict[str, Any]] = []
        # How many comments went down the connection to keep it alive.
        self.kept_alive = 0
        self.ended = threading.Event()

    def changes(self) -> list[dict[str, Any]]:
        return [event for event in self.events if event['event'] == 'changed']

    def next_change(self, *, after: int = -1) -> dict[str, Any]:
        """The first `changed` event, sent so far or still to come, with a number above `after`."""
        deadline = time.monotonic() + WAIT_SECONDS
        while True:
            for told in self.changes():
                if told['number'] > after:
                    return told
            if (remaining := deadline - time.monotonic()) <= 0:
                raise AssertionError(f'no change above {after} was told in {WAIT_SECONDS} seconds: {self.events}')
            self._read(timeout=remaining)

    def hear_comments(self, count: int) -> None:
        """Reads what the phone is sent until `count` more comments came. Fails at once if an event comes instead, or if
        the connection ends."""
        enough = self.kept_alive + count
        events = len(self.events)
        deadline = time.monotonic() + WAIT_SECONDS
        while self.kept_alive < enough:
            if (remaining := deadline - time.monotonic()) <= 0:
                raise AssertionError(f'{self.kept_alive} of {enough} comments came in {WAIT_SECONDS} seconds')
            self._read(timeout=remaining)
            assert len(self.events) == events, f'told of something while it should be quiet: {self.events}'

    def _read(self, *, timeout: float) -> None:
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            return
        if line is None:
            raise AssertionError(f'the connection ended early: {self.events}')
        if line.startswith('event: '):
            self._name = line.removeprefix('event: ')
        elif line.startswith('data: '):
            self.events.append({'event': self._name, **json.loads(line.removeprefix('data: '))})
        elif line.startswith(':'):
            self.kept_alive += 1
        else:
            assert not line, f'sent a line that is no event and no comment: {line!r}'


@contextmanager
def open_phone(marcel: AppDriver, headers: dict[str, str]) -> Generator[Phone]:
    """Opens a phone's connection the way the app does, and reads it in the background until it is closed."""
    lines: queue.Queue[str | None] = queue.Queue()
    with marcel.client.stream('GET', '/conversation/changes', headers=headers) as response:
        assert response.status_code == 200, response.read()
        phone = Phone(lines)

        def read() -> None:
            # A read the test cuts short by closing the phone's connection is how a phone ends, not an error.
            with suppress(Exception):
                for line in response.iter_lines():
                    lines.put(line)
            lines.put(None)
            phone.ended.set()

        threading.Thread(target=read, daemon=True).start()
        yield phone


@pytest.fixture
def marcel() -> Iterator[AppDriver]:
    with start_marcel() as driver:
        yield driver


def newest(marcel: AppDriver, headers: dict[str, str]) -> dict[str, Any]:
    response = marcel.client.get('/conversation?limit=50', headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_message_from_one_phone_is_told_to_the_other_and_asking_after_its_number_gives_it_once(
    marcel: AppDriver,
) -> None:
    # Two phones of Ann: each opens its connection, and each reads the newest part to learn its number.
    with open_phone(marcel, ANN) as phone_that_sends, open_phone(marcel, ANN) as phone_that_hears:
        number_now = newest(marcel, ANN)['latest']['number']
        assert phone_that_hears.next_change()['number'] == number_now == 0
        assert phone_that_sends.next_change()['number'] == 0

        assert marcel.say_with(ANN_TOKEN, 'Book the plumber for Tuesday') == (
            'Heard 1. Last: Book the plumber for Tuesday'
        )

        told = phone_that_hears.next_change(after=number_now)
        assert told['number'] > number_now
        assert phone_that_sends.next_change(after=number_now)['number'] == told['number']

    # The phone that hears asks for what came after the number it has, as it does on every start.
    since = marcel.client.get(f'/conversation?after={number_now}&after_entry=', headers=ANN).json()
    said = [
        message['content']
        for change in since['changes']
        for message in change.get('messages', [])
        if message.get('role') == 'user'
    ]
    assert said.count('Book the plumber for Tuesday') == 1, since


def test_asking_after_the_number_told_gives_the_newest_number_the_server_has(marcel: AppDriver) -> None:
    with open_phone(marcel, ANN) as phone:
        phone.next_change()

        marcel.say_with(ANN_TOKEN, 'Hello')

        told = phone.next_change(after=0)
        assert newest(marcel, ANN)['latest']['number'] == told['number']


def test_another_members_phone_hears_nothing(marcel: AppDriver) -> None:
    live = marcel.server.state.live
    # No comment goes down a connection until Ann's change was told, however long her message takes (MAR-386).
    live._keep_alive = float('inf')
    with open_phone(marcel, ANN) as ann, open_phone(marcel, BEN) as ben:
        assert ann.next_change()['number'] == 0
        assert ben.next_change()['number'] == 0

        marcel.say_with(ANN_TOKEN, 'A secret for Ann only')
        ann.next_change(after=0)

        # From now on every look that finds nothing for Ben sends him a comment. The look behind the first may have
        # begun before Ann's change; the one behind the second did not, so by then he would have been told of it.
        live._keep_alive = 0
        ben.hear_comments(2)
        assert ben.events == [{'event': 'changed', 'number': 0}]


def test_a_phone_whose_token_was_taken_back_is_cut_off(marcel: AppDriver) -> None:
    with open_phone(marcel, ANN) as phone:
        phone.next_change()

        marcel.family.relink('ann')

        assert phone.ended.wait(WAIT_SECONDS), 'the connection stayed open after its token was taken back'
        assert marcel.client.get('/conversation/changes', headers=ANN).status_code == 401


def test_a_connection_that_drops_leaves_nothing_behind_on_the_server(marcel: AppDriver) -> None:
    with open_phone(marcel, ANN) as phone:
        phone.next_change()
        assert marcel.server.state.live.open_count == 1
        with open_phone(marcel, BEN) as another:
            another.next_change()
            assert marcel.server.state.live.open_count == 2

    deadline = time.monotonic() + WAIT_SECONDS
    while marcel.server.state.live.open_count and time.monotonic() < deadline:
        time.sleep(0.05)
    assert marcel.server.state.live.open_count == 0


def test_the_server_stops_without_waiting_for_open_phones(tmp_path: Path) -> None:
    """A real server, started the way the image starts it, with a phone still connected: its stop ends the phone's
    connection itself, before uvicorn's graceful wait (`--timeout-graceful-shutdown`) runs out and cancels it.

    In-process, a test's own shutdown would cancel the phone's connection and prove nothing. So this runs uvicorn as
    its own program with the image's `CMD`, and sends it the stop signal (SIGTERM) as the server manager does. What
    decides is what came first, as uvicorn's log tells it, not a number of seconds: a busy machine is slower, but it
    does not change the order (MAR-333).
    """
    folder = Path(family_file(FAMILY)).parent
    held = hold_a_port()
    held.listen()
    command = [sys.executable, '-m', 'uvicorn', *_the_image_arguments(), '--fd', str(held.fileno())]
    env = {**os.environ, 'MARCEL_DATA_DIR': str(folder), 'MARCEL_MODEL': 'test'}
    log = tmp_path / 'server.log'
    server = subprocess.Popen(
        command, env=env, pass_fds=[held.fileno()], stdout=subprocess.DEVNULL, stderr=log.open('wb')
    )
    try:
        address = address_of(held)
        _wait_until_answering(address, server)
        with httpx2.stream('GET', f'{address}/conversation/changes', headers=ANN, timeout=30) as phone:
            ended = threading.Event()

            def read() -> None:
                with suppress(Exception):
                    for _ in phone.iter_lines():
                        pass
                ended.set()

            threading.Thread(target=read, daemon=True).start()
            time.sleep(0.5)

            server.send_signal(signal.SIGTERM)

            # uvicorn ends by sending the signal to itself again once it has stopped, so that is its exit.
            assert server.wait(timeout=PATIENCE) in (0, -signal.SIGTERM)
            assert ended.wait(WAIT_SECONDS), 'the phone was left open after the server stopped'
        said = log.read_text()
        assert 'Shutting down' in said, said
        # uvicorn writes this when its graceful wait ran out and it had to cancel the phone's connection itself.
        assert 'timeout graceful shutdown exceeded' not in said, said
    finally:
        held.close()
        if server.poll() is None:
            server.kill()
            server.wait()


def test_a_stop_signal_closes_the_connections_once_the_running_turns_are_kept() -> None:
    """On the signal, before uvicorn waits for connections, and handled by uvicorn as before (MAR-333)."""
    handled: list[int] = []

    def uvicorns(sig: int, _: object) -> None:
        handled.append(sig)

    async def run() -> None:
        live = Live(SimpleNamespace(), SimpleNamespace())  # type: ignore[arg-type]
        waiting = asyncio.Event()
        turns_kept = asyncio.Event()

        async def after() -> None:
            waiting.set()
            await turns_kept.wait()

        with live.closed_at_the_stop_signal(after=after):
            signal.raise_signal(signal.SIGTERM)
            await nothing_else_moves()
            assert waiting.is_set(), 'the signal set nothing off'
            assert handled == [signal.SIGTERM]
            assert not live._closing.is_set(), 'closed while a turn was still running'

            turns_kept.set()
            await nothing_else_moves()
            assert live._closing.is_set(), 'left open once the turns were kept'
            signal.raise_signal(signal.SIGTERM)
            await asyncio.sleep(0)
        assert handled == [signal.SIGTERM, signal.SIGTERM]
        assert signal.getsignal(signal.SIGTERM) is uvicorns

    before = signal.signal(signal.SIGTERM, uvicorns)
    try:
        asyncio.run(run())
    finally:
        signal.signal(signal.SIGTERM, before)


def test_off_the_main_thread_no_signal_is_listened_to() -> None:
    """Signals reach only the main thread, so a server in another thread, as in a test, keeps its handlers."""
    before = signal.getsignal(signal.SIGTERM)
    seen: list[object] = []

    async def run() -> None:
        async def after() -> None:
            pass

        with Live(SimpleNamespace(), SimpleNamespace()).closed_at_the_stop_signal(after=after):  # type: ignore[arg-type]
            seen.append(signal.getsignal(signal.SIGTERM))

    thread = threading.Thread(target=asyncio.run, args=(run(),))
    thread.start()
    thread.join(WAIT_SECONDS)
    assert seen == [before]


def _the_image_arguments() -> list[str]:
    """The arguments the image's CMD gives uvicorn, without the program and the address it listens on: a socket is
    handed to it instead (see `--fd`)."""
    line = next(line for line in DOCKERFILE.read_text().splitlines() if line.startswith('CMD ['))
    arguments = json.loads(line.removeprefix('CMD '))[1:]
    for flag in ('--host', '--port'):
        at = arguments.index(flag)
        del arguments[at : at + 2]
    return arguments


def _wait_until_answering(address: str, server: subprocess.Popen[bytes]) -> None:
    """Until the server answers. On a busy machine its start can take long, so the limit only guards against a hang;
    a server that has died fails at once."""
    deadline = time.monotonic() + PATIENCE
    while time.monotonic() < deadline:
        if (code := server.poll()) is not None:
            raise AssertionError(f'the server stopped before it answered, with exit code {code}')
        with suppress(httpx2.HTTPError):
            if httpx2.get(f'{address}/health').status_code == 200:
                return
        time.sleep(0.1)
    raise AssertionError('the server did not start')


def test_a_quiet_connection_is_kept_alive_with_a_comment(marcel: AppDriver) -> None:
    # The server sends a comment down a connection with nothing to tell for this long (15 seconds in the server).
    marcel.server.state.live._keep_alive = 0.5
    with open_phone(marcel, ANN) as phone:
        phone.next_change()

        phone.hear_comments(2)

        assert phone.events == [{'event': 'changed', 'number': 0}]


def test_a_comment_comes_once_the_connection_was_quiet_for_exactly_that_long_and_not_before(marcel: AppDriver) -> None:
    clock = SimpleNamespace(now=100.0)

    def look(_: str) -> None:
        """The change log, empty. Each look at it takes a second of the test's clock, and no other time passes."""
        clock.now += 1
        assert clock.now < 200, 'no comment came, however long the connection was quiet'

    conversations = SimpleNamespace(changes=SimpleNamespace(latest=look))
    live = Live(conversations, marcel.family, tick=0, keep_alive=15)  # type: ignore[arg-type]

    async def heard() -> list[str]:
        # Only this loop's clock is the test's: the server's loop and the guard keep their own (MAR-301).
        asyncio.get_running_loop().time = lambda: clock.now
        told: list[str] = []
        async for piece in live.stream(FAMILY[0], ANN_TOKEN):
            told.append(f'{clock.now:g} {piece}')
            if len(told) == 3:
                live.close()
        return told

    # The second comment comes as long after the first as the first after the number.
    assert _on_a_loop_of_its_own(heard) == [
        '101 event: changed\ndata: {"number": 0}\n\n',
        '116 : keep-alive\n\n',
        '131 : keep-alive\n\n',
    ]


def _on_a_loop_of_its_own(run: Callable[[], Coroutine[Any, Any, list[str]]]) -> list[str]:
    """What `run` gives, run on an event loop of its own in a thread of its own. The guard waits here, on the real
    clock, whatever that loop's clock says or however it hangs: a run that never ends fails after the patience."""
    given: list[list[str]] = []
    failed: list[BaseException] = []

    def on_its_own() -> None:
        try:
            given.append(asyncio.run(run()))
        except BaseException as error:  # handed to the test's own thread
            failed.append(error)

    # A daemon, so that one that hangs keeps no test process from ending.
    thread = threading.Thread(target=on_its_own, daemon=True)
    thread.start()
    thread.join(PATIENCE)
    assert not thread.is_alive(), f'the run did not end within {PATIENCE} seconds'
    if failed:
        raise failed[0]
    return given[0]


def test_a_token_that_is_now_another_members_ends_the_connection(marcel: AppDriver) -> None:
    _, ben = FAMILY

    async def heard() -> list[str]:
        live = Live(marcel.conversations, marcel.family, tick=0)
        told: list[str] = []
        async for piece in live.stream(ben, ANN_TOKEN):
            told.append(piece)
            live.close()
        return told

    assert asyncio.run(asyncio.wait_for(heard(), WAIT_SECONDS)) == []


def test_a_phone_without_a_token_is_refused(marcel: AppDriver) -> None:
    assert marcel.client.get('/conversation/changes').status_code == 401
