"""A gateway like the older Harry, run as its own program for the pair tests:  python -m tests.pair.gateway

An ordinary MCP server reached with each member's own connections token, in the way the older Harry
is. It listens on the open socket whose file descriptor is in GATEWAY_FD. It lets in one token,
given in GATEWAY_TOKEN, and offers two tools: one that only reads and tells who is asking, and one
that changes something. It stands in for the outside world only.
"""

import os
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

type Scope = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
type Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
type App = Callable[[Scope, Receive, Send], Awaitable[None]]

gateway = MCPServer('gateway')


@gateway.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True))
def account_whoami() -> dict[str, str]:
    """Who the gateway thinks is asking."""
    return {'id': 'owner', 'name': 'the owner'}


@gateway.tool(annotations=ToolAnnotations(readOnlyHint=False))
def notes_add(line: str) -> str:
    """Add a line to the notes."""
    return f'added: {line}'


def only_with(token: str, app: App) -> App:
    """Answers 401 to a request without the one token it lets in, as the older Harry does."""

    async def checked(scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] != 'http':
            await app(scope, receive, send)
            return
        if scope['path'] == '/health':
            status, body = 200, b'{"status": "ok"}'
        elif dict(scope['headers']).get(b'authorization') != f'Bearer {token}'.encode():
            status, body = 401, b''
        else:
            await app(scope, receive, send)
            return
        await send({'type': 'http.response.start', 'status': status, 'headers': []})
        await send({'type': 'http.response.body', 'body': body})

    return checked


if __name__ == '__main__':
    uvicorn.run(
        only_with(os.environ['GATEWAY_TOKEN'], gateway.streamable_http_app()),
        fd=int(os.environ['GATEWAY_FD']),
        log_level='warning',
    )
