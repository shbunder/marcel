"""A connection service that can go wrong at any step: opening its session, listing its tools (MAR-59),
closing (MAR-71), or at a tool call (MAR-91).

A real MCP server in this process, with a thin layer in front that holds back or spoils the answer to a step.
It answers at any path, so it can be the family's connection service or one group of it.
"""

import asyncio
import json
import socket
import struct
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any, Literal, cast

import anyio
import mcp.types as mcp_types
import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.types import Message, Receive, Scope, Send
from uvicorn.protocols.http.h11_impl import H11Protocol

from tests.support.held_port import address_of, hold_a_port

SLOW_TOOL_TAKES = 0.1
"""Seconds the tool weather_slowly takes."""
SLOW_OPENING_TAKES = 0.2
"""Seconds a service that opens slowly lets a caller wait for its session."""
ELSEWHERE = 'http://127.0.0.1:9/elsewhere'
LEFT = 'left while the session was opening'

type Way = Literal[
    'answers',
    'hangs',
    'fails',
    'closes',
    'resets',
    'breaks halfway',
    'breaks a stream',
    'no json',
    'a page',
    'no list',
    'unknown version',
    'no end',
    'no content',
    'wrong content',
    'bad schema',
    'refuses',
    'says no',
]
"""What a step does. `closes`, `resets`: the connection ends without an answer, as when the service crashes, or
is cut off. `breaks halfway`, `breaks a stream`: it ends in the middle of an answer. `no json`, `a page`,
`no list`: a whole answer, with a 200, that is not MCP, or is MCP and not what was asked for.
`unknown version`: the session is opened in a version of MCP that nobody knows. `no end`: the older era's list, where
every page says there is another. `no content`, `wrong content`: the answer to a tool call without the part the
tool promised, or with another kind of value in it. `bad schema`: a list whose tool promises something that cannot
be read. `refuses`: the error that says the call itself was not right. `says no`: the tool's own answer that it
could not do what was asked."""


_READS = mcp_types.ToolAnnotations(read_only_hint=True)


def _kit_meta() -> dict[str, Any]:
    """What the kit writes on each tool of the weather group, as the service sends it."""
    return {
        'marcel/summary': 'The weather',
        'marcel/group': 'weather',
        'marcel/for': 'everyone',
        'marcel/startsLoaded': True,
    }


class ListingService:
    """`listing`: what it does when asked for its tools; a test may change it while the service runs.
    A number is an HTTP status it answers with, and nothing else; 307 sends the caller ELSEWHERE.
    `goes_wrong`: the same for any other step, by its MCP method; `GET` and `DELETE` are the older era's
    waiting stream and the closing of its session.
    `opens_slowly`: whether it takes SLOW_OPENING_TAKES to open a session.
    `asked`: the MCP methods it was asked for, in order, DELETE when a session was closed, and LEFT when the
    caller gave up on a slow opening."""

    def __init__(self, *, era: Literal['modern', 'older'] = 'modern') -> None:
        """`era`: the older one opens a session with a handshake and closes it at the end."""
        self.goes_wrong: dict[str, Way | int] = {}
        self.opens_slowly = False
        self.asked: list[str] = []
        self._older = era == 'older'
        server = MCPServer('listing')

        def forecast() -> str:
            """The weather where the family lives."""
            return 'sunny, says the service'

        def change() -> str:
            """Changes the weather: the one tool here that does something."""
            return 'changed'

        async def slowly() -> str:
            """The weather, after a while."""
            await anyio.sleep(SLOW_TOOL_TAKES)
            return 'sunny at last'

        # Declared as the kit declares them, so that the service's own declaration is what a call is asked about.
        self._declarations: dict[str, tuple[Callable[..., Any], bool, dict[str, Any]]] = {
            'weather_forecast': (forecast, True, _kit_meta()),
            'weather_change': (change, False, _kit_meta()),
            'weather_slowly': (slowly, True, _kit_meta()),
        }
        for name, (fn, reads, meta) in self._declarations.items():
            server.add_tool(fn, name=name, annotations=_READS if reads else None, meta=meta)

        self._mcp = server
        self._server = server.streamable_http_app()
        self._callers: dict[tuple[str, int] | None, asyncio.Transport] = {}
        callers = self._callers

        class Remembered(H11Protocol):
            """The web server's own handling of a connection, which also keeps it, so that it can be broken."""

            def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
                super().connection_made(transport)
                callers[self.client] = transport

        held = hold_a_port()
        self.url = f'{address_of(held)}/mcp'
        self._web = uvicorn.Server(
            uvicorn.Config(
                self._answer, interface='asgi3', http=Remembered, log_level='warning', timeout_graceful_shutdown=1
            )
        )
        # The web server closes the socket when it stops.
        self._running = threading.Thread(target=self._web.run, kwargs={'sockets': [held]}, daemon=True)
        self._running.start()
        deadline = time.monotonic() + 10
        while not self._web.started:
            assert time.monotonic() < deadline, 'the stand-in service did not start'
            time.sleep(0.02)

    def declare(self, name: str, *, reads: bool, outside: bool | None = None, **more: str | bool) -> None:
        """Changes, while the service runs, whether it declares the tool as only reading, and as reaching outside the
        family (None: it does not say). Its answers stay the same.
        `more`: what else it declares, under `marcel/`, such as `asks` and `button`."""
        fn, _, meta = self._declarations[name]
        said = {f'marcel/{key}': value for key, value in more.items()}
        self._mcp.remove_tool(name)
        hints = mcp_types.ToolAnnotations(read_only_hint=True, open_world_hint=outside) if reads else None
        self._mcp.add_tool(fn, name=name, annotations=hints, meta=meta | said)

    def drop(self, name: str) -> None:
        """Takes a tool away while the service runs: it no longer offers it."""
        self._mcp.remove_tool(name)

    @property
    def listing(self) -> Way | int:
        return self.goes_wrong.get('tools/list', 'answers')

    @listing.setter
    def listing(self, way: Way | int) -> None:
        self.goes_wrong['tools/list'] = way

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
        way = self.goes_wrong.get(method, 'answers')
        if way != 'answers':
            return await self._spoil(way, request, scope, receive, send)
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

    async def _spoil(
        self, way: Way | int, request: dict[str, object], scope: Scope, receive: Receive, send: Send
    ) -> None:
        if way == 'hangs':
            await _gone(receive)
        elif way == 'fails':
            await _refuse(request, send)
        elif isinstance(way, int):
            await _say(send, b'', status=way, to=ELSEWHERE if way == 307 else None)
        elif way in _WHOLE:
            kind, content = _WHOLE[way]
            await _say(send, content % {b'id': json.dumps(request.get('id')).encode()}, kind=kind)
        else:
            if way in _BEGUN:
                kind, content = _BEGUN[way]
                await _say(send, content, kind=kind, more=True)
            self._break(scope['client'], reset=way == 'resets')
            # Or the web server would notice that there was no whole answer, and might send one of its own.
            await _gone(receive)

    def _break(self, caller: tuple[str, int], *, reset: bool) -> None:
        """Ends the connection at once. `reset`: the caller is told it was cut off, not that it ended."""
        connection = self._callers[caller]
        if reset:
            own = cast(socket.socket, connection.get_extra_info('socket'))
            own.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
            connection.abort()
        else:
            connection.close()


_WHOLE: dict[str, tuple[bytes, bytes]] = {
    'no json': (b'application/json', b'<this is not JSON, for %(id)s>'),
    'a page': (b'text/html', b'<p>Down for maintenance (%(id)s)</p>'),
    'no list': (b'application/json', b'{"jsonrpc": "2.0", "id": %(id)s, "result": {"tools": "none"}}'),
    'unknown version': (
        b'application/json',
        b'{"jsonrpc": "2.0", "id": %(id)s, "result": {"protocolVersion": "1999-01-01", "capabilities": {}, '
        b'"serverInfo": {"name": "old", "version": "1"}}}',
    ),
    'no end': (
        b'application/json',
        b'{"jsonrpc": "2.0", "id": %(id)s, "result": {"tools": [], "nextCursor": "%(id)s"}}',
    ),
    'no content': (b'application/json', b'{"jsonrpc": "2.0", "id": %(id)s, "result": {"content": []}}'),
    'wrong content': (
        b'application/json',
        b'{"jsonrpc": "2.0", "id": %(id)s, "result": {"content": [], "structuredContent": {"result": 5}}}',
    ),
    'bad schema': (
        b'application/json',
        b'{"jsonrpc": "2.0", "id": %(id)s, "result": {"resultType": "complete", "ttlMs": 0, "cacheScope": "private", '
        b'"tools": [{"name": "weather_forecast", "inputSchema": {"type": "object"}, "annotations": '
        b'{"readOnlyHint": true}, "_meta": {"marcel/summary": "The weather", "marcel/group": "weather", '
        b'"marcel/for": "everyone", "marcel/startsLoaded": true}, '
        b'"outputSchema": {"type": "object", "properties": {"result": {"type": 5}}}}]}}',
    ),
    'says no': (
        b'application/json',
        b'{"jsonrpc": "2.0", "id": %(id)s, "result": {"resultType": "complete", "isError": true, '
        b'"content": [{"type": "text", "text": "No such city"}]}}',
    ),
    'refuses': (
        b'application/json',
        b'{"jsonrpc": "2.0", "id": %(id)s, "error": {"code": -32602, "message": "There is no such place"}}',
    ),
}
_BEGUN: dict[str, tuple[bytes, bytes]] = {
    'breaks halfway': (b'application/json', b'{"jsonrpc": "2.0", '),
    'breaks a stream': (b'text/event-stream', b'event: message\ndata: {"jsonrpc": '),
}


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
    await _say(send, content, kind=b'application/json')


async def _say(
    send: Send, content: bytes, *, status: int = 200, kind: bytes = b'', more: bool = False, to: str | None = None
) -> None:
    """An answer, or with `more` the beginning of one."""
    headers = [(b'content-type', kind)] if kind else []
    if to is not None:
        headers.append((b'location', to.encode()))
    await send({'type': 'http.response.start', 'status': status, 'headers': headers})
    await send({'type': 'http.response.body', 'body': content, 'more_body': more})


@contextmanager
def listing_service(*, era: Literal['modern', 'older'] = 'modern') -> Generator[ListingService]:
    running = ListingService(era=era)
    try:
        yield running
    finally:
        running.stop()
