"""Imports a sibling module, the way a real connector keeps its client separate."""

from marcel_conn.sdk import Context, Registry

from .client import Client


def register(registry: Registry, context: Context) -> None:
    registry.connector(Client())
