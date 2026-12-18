"""A connection service that opens its session and can then go wrong on its list of tools (MAR-59).

A real MCP server in this process, with a thin layer in front that holds back the answer to `tools/list`.
It answers at any path, so it can be a gateway, a kit service or one group of a kit service.
"""

import json
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from typing import Literal

import anyio
import mcp.types as mcp_types
import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.types import Message, Receive, Scope, Send

from tests.support.held_port import address_of, hold_a_port

SLOW_TOOL_TAKES = 0.1
"""Seconds the tool weather_slowly takes."""
SLOW_OPENING_TAKES = 0.2
"""Seconds a service that opens slowly lets a caller wait for its session."""
LEFT = 'left while the session was opening'


class ListingService:
    """`listing`: what it does when asked for its tools; a test may change it while the service runs.
    A number is an HTTP status it answers with, and nothing else.
    `opens_slowly`: whether it takes SLOW_OPENING_TAKES to open a session.
    `asked`: the MCP methods it was asked for, in order, DELETE when a session was closed, and LEFT when the
    caller gave up on a slow opening."""

    def __init__(self, *, era: Literal['modern', 'older'] = 'modern') -> None:
        """`era`: the older one opens a session with a handshake and closes it at the end, as an older gateway does."""
        self.listing: Literal['answers', 'hangs', 'fails'] | int = 'answers'
        self.opens_slowly = False
        self.asked: list[str] = []
        self._older = era == 'older'
        server = MCPServer('listing')
        reads = mcp_types.ToolAnnotations(read_only_hint=True)

        @server.tool(annotations=reads)
        def weather_forecast() -> str:
            """The weather where the family lives."""
            return 'sunny, says the service'

        @server.tool(annotations=reads)
        async def weather_slowly() -> str:
            """The weather, after a while."""
            await anyio.sleep(SLOW_TOOL_TAKES)
            return 'sunny at last'

        self._server = server.streamable_http_app()
        held = hold_a_port()
        self.url = f'{address_of(held)}/mcp'
        self._web = uvicorn.Server(
            uvicorn.Config(self._answer, interface='asgi3', log_level='warning', timeout_graceful_shutdown=1)
        )
        # The web server closes the socket when it stops.
        self._running = threading.Thread(target=self._web.run, kwargs={'sockets': [held]}, daemon=True)
        self._running.start()
        deadline = time.monotonic() + 10
        while not self._web.started:
            assert time.monotonic() < deadline, 'the stand-in service did not start'
            time.sleep(0.02)

    def stop(self) -> None:
        self._web.should_exit = True
        self._running.join(timeout=10)

    async def _answer(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] != 'http':
            return await self._server(scope, receive, send)
        body = await _whole_body(receive) if scope['method'] == 'POST' else b''
        request = json.loads(body) if body else {}
        method = request.get('method', scope['method'])
        self.asked.append(method)
        if method == 'tools/list' and self.listing != 'answers':
            return await self._goes_wrong(request, receive, send)
        if method == 'server/discover' and self.opens_slowly and await _gone_within(SLOW_OPENING_TAKES, receive):
            self.asked.append(LEFT)
        if method == 'server/discover' and self._older:
            return await _refuse(request, send)
        handed = False

        async def from_the_start() -> Message:
            nonlocal handed
            if handed:
                return await receive()
            handed = True
            return {'type': 'http.request', 'body': body, 'more_body': False}

        return await self._server({**scope, 'path': '/mcp', 'raw_path': b'/mcp'}, from_the_start, send)

    async def _goes_wrong(self, request: dict[str, object], receive: Receive, send: Send) -> None:
        if self.listing == 'hangs':
            await _gone(receive)
        elif self.listing == 'fails':
            await _refuse(request, send)
        else:
            await send({'type': 'http.response.start', 'status': self.listing, 'headers': []})
            await send({'type': 'http.response.body', 'body': b''})


async def _gone(receive: Receive) -> None:
    """Waits until the caller gives up."""
    while (await receive())['type'] != 'http.disconnect':
        pass


async def _gone_within(seconds: float, receive: Receive) -> bool:
    with anyio.move_on_after(seconds) as waiting:
        await _gone(receive)
    return not waiting.cancelled_caught


async def _whole_body(receive: Receive) -> bytes:
    body = b''
    while True:
        message = await receive()
        body += message.get('body', b'')
        if not message.get('more_body'):
            return body


async def _refuse(request: dict[str, object], send: Send) -> None:
    """Answers that the service has no such method, as MCP says it."""
    error = {'code': mcp_types.METHOD_NOT_FOUND, 'message': 'Method not found'}
    content = json.dumps({'jsonrpc': '2.0', 'id': request['id'], 'error': error}).encode()
    await send(
        {'type': 'http.response.start', 'status': 200, 'headers': [(b'content-type', b'application/json')]},
    )
    await send({'type': 'http.response.body', 'body': content})


@contextmanager
def listing_service(*, era: Literal['modern', 'older'] = 'modern') -> Generator[ListingService]:
    running = ListingService(era=era)
    try:
        yield running
    finally:
        running.stop()
