"""Calls the wrong method for its folder, which the registry refuses."""

from marcel_conn.sdk import Context, Registry


def register(registry: Registry, context: Context) -> None:
    registry.tool(lambda: 'this is not a connector')
