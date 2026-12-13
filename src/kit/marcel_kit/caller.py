"""Who may call the service. The one place where that is decided.

KIT-2 replaces the body of `door()`: it will return a FastMCP auth provider that checks the
short-lived signed note marcel-agent sends with every call, and refuses a call without one.
A tool then learns the calling member from it (FastMCP's `get_access_token()`; the raw headers
are at `fastmcp.server.dependencies.get_http_headers()`).

Until then every caller is let in. Do not run a service built on this outside the home network.
"""

from fastmcp.server.auth import AuthProvider


def door() -> AuthProvider | None:
    """The check every MCP address of the service applies to a caller. None lets everyone in."""
    return None
