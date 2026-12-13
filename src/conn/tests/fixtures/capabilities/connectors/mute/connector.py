"""Registers a client and no runner."""

from marcel_conn.sdk import Context, Registry


def register(registry: Registry, context: Context) -> None:
    registry.connector(object())
