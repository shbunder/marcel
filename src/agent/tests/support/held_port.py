"""A free port that stays ours, for a test that starts a service as its own program (MAR-43).

Asking for a free port, letting go of it and then starting the service on it leaves a moment in
which another program can take the port, and a test then talks to that one. So the socket stays
open, and the service is handed it: `pass_fds=[held.fileno()]`, and uvicorn's `--fd`.

Keep it open until the service has stopped. Until a service listens on it, whoever calls is refused.
"""

import socket


def hold_a_port() -> socket.socket:
    """A socket on a free port of this computer, which no one else can take until it is closed."""
    held = socket.socket()
    held.bind(('127.0.0.1', 0))
    return held


def address_of(held: socket.socket) -> str:
    """Where a service that is handed this socket is reached."""
    return f'http://127.0.0.1:{held.getsockname()[1]}'
