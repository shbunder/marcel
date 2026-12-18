"""A free port that stays ours, for a test that starts a service as its own program (MAR-43).

Asking for a free port, letting go of it and then starting the service on it leaves a moment in
which another program can take the port, and a test then talks to that one. So the socket stays
open, and the service is handed it: `pass_fds=[held.fileno()]`, and uvicorn's `--fd`.

Keep it open until the service has stopped. Until a service listens on it, whoever calls gets no
answer, and how differs per system: Linux refuses at once, a Mac leaves the caller waiting. A test
about a service that does not answer uses one of the three below, which are the same on both
(MAR-58): `refusing`, `silent` and `never_accepting`.
"""

import socket
from collections.abc import Generator
from contextlib import contextmanager


def hold_a_port() -> socket.socket:
    """A socket on a free port of this computer, which no one else can take until it is closed."""
    held = socket.socket()
    held.bind(('127.0.0.1', 0))
    return held


def address_of(held: socket.socket) -> str:
    """Where a service that is handed this socket is reached."""
    return f'http://127.0.0.1:{held.getsockname()[1]}'


@contextmanager
def refusing() -> Generator[str]:
    """The address of a service that is down: whoever calls is refused at once, and no program that asks
    for a free port is given this one. It is held by a connection going out from it, not by a socket
    that is only bound, which a Mac does not refuse for.

    On a Mac a program that asks for this very number, with SO_REUSEADDR, still gets it. What would stop
    that there, a socket bound to the port and not connected, also leaves callers waiting."""
    with socket.socket() as other_end, hold_a_port() as held:
        other_end.bind(('127.0.0.1', 0))
        other_end.listen()
        held.connect(other_end.getsockname())
        yield address_of(held)


@contextmanager
def silent() -> Generator[str]:
    """The address of a service that hangs: it takes every connection and never says a word."""
    with hold_a_port() as held:
        held.listen(50)
        yield address_of(held)


@contextmanager
def never_accepting() -> Generator[str]:
    """The address of a service that does not even take the connection, as a machine that is off or
    behind a firewall: a new caller is left waiting.

    A Mac does that for a port that is held and not listened on. Linux refuses there, so then the port
    is listened on with a short queue that nobody empties, and filled. (A Mac resets callers when the
    queue is full, so that way does not work on both.)"""
    waiting: list[socket.socket] = []
    with hold_a_port() as held:
        try:
            while True:
                assert len(waiting) < 300, 'the queue of callers never filled up'
                caller = socket.socket()
                waiting.append(caller)
                caller.settimeout(0.2)
                try:
                    caller.connect(held.getsockname())
                except ConnectionRefusedError:
                    held.listen(1)
                except TimeoutError:
                    break
            yield address_of(held)
        finally:
            for caller in waiting:
                caller.close()
