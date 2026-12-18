"""The stand-ins for a service that does not answer behave the same on Linux and on a Mac (MAR-58)."""

import socket
from urllib.parse import urlsplit

import pytest

from tests.support.held_port import never_accepting, refusing, silent


def _call(address: str) -> socket.socket:
    return socket.create_connection(('127.0.0.1', urlsplit(address).port or 0), timeout=0.5)


def test_a_service_that_is_down_refuses_every_caller_at_once() -> None:
    with refusing() as address:
        for _ in range(3):
            with pytest.raises(ConnectionRefusedError):
                _call(address)


def test_the_port_of_a_service_that_is_down_is_not_free_for_another_program() -> None:
    """Without SO_REUSEADDR: with it, a Mac gives the port to a program that asks for its very number."""
    with refusing() as address, socket.socket() as other, pytest.raises(OSError, match='Address already in use'):
        other.bind(('127.0.0.1', urlsplit(address).port or 0))


def test_a_silent_service_takes_the_connection_and_says_nothing() -> None:
    with silent() as address, _call(address) as caller:
        caller.sendall(b'GET / HTTP/1.1\r\n\r\n')
        with pytest.raises(TimeoutError):
            caller.recv(1)


def test_a_service_that_never_accepts_leaves_every_caller_waiting_for_the_connection() -> None:
    with never_accepting() as address:
        for _ in range(3):
            with pytest.raises(TimeoutError):
                _call(address)
