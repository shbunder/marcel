"""What the browser's tests stand on: a real Chromium behind Playwright's own server, the real gate, and a web site on
this computer that stands in for the internet. Nothing leaves the computer."""

import asyncio
import contextlib
import subprocess
import sys
from collections.abc import AsyncGenerator, Generator, Mapping, Sequence
from urllib.parse import unquote_plus, urlsplit

from marcel_kit.browser import Browsers
from marcel_kit.gate import Gate, Home

SHOP = '93.184.215.14'
HOME = '81.82.83.84'
NAMES = {
    'shop.test': SHOP,
    'other.test': SHOP,
    # A browser takes this name for a secure site.
    'shop.localhost': SHOP,
    'router.test': '192.168.1.1',
    'us.test': HOME,
}


_SERVES = """
import os, signal, subprocess, sys
subprocess.Popen([sys.executable, '-m', 'playwright', 'run-server', '--host', '127.0.0.1', '--port', '0'])
sys.stdin.read()
os.killpg(0, signal.SIGKILL)
"""
"""Playwright's server starts a program of its own, which stays when only the server is stopped. So both run in a group
of their own, and end together once the tests let go of it, also when those were broken off."""


@contextlib.contextmanager
def a_browser_server() -> Generator[str]:
    """Playwright's own server, as in the browser's container. Gives its address."""
    asked = [sys.executable, '-c', _SERVES]
    with subprocess.Popen(
        asked, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, start_new_session=True
    ) as server:
        assert server.stdin is not None and server.stdout is not None
        yield server.stdout.readline().split()[-1]
        server.stdin.close()


class Site:
    """Every public address of these tests. `pages`: the HTML by path, or the address it leads on to (`-> …`).
    `{cookie}` in a page is what the visitor came with."""

    def __init__(self, pages: Mapping[str, str]) -> None:
        self.pages = pages
        self.sent: list[tuple[str, str]] = []
        """What was sent to it: the path and the body of every POST."""
        self.heard: list[str] = []
        """Each request's method, host and path."""
        self.cookies: list[str] = []
        self.dialled: list[str] = []
        self.slow: dict[str, float] = {}
        """Seconds before it answers, by path."""
        self.over = asyncio.Event()
        """The test is over, so nothing waits any longer."""
        self.port = 0

    async def answers(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError, asyncio.IncompleteReadError):
            head = (await reader.readuntil(b'\r\n\r\n')).decode()
            first, *lines = head.split('\r\n')
            method, path, _ = first.split(' ')
            headers = {name.lower(): value for name, _, value in (line.partition(': ') for line in lines)}
            body = (await reader.readexactly(int(headers.get('content-length', 0)))).decode()
            self.heard.append(f'{method} {headers["host"]}{path}')
            self.cookies.append(headers.get('cookie', ''))
            if method != 'GET':
                self.sent.append((path, unquote_plus(body)))
            if seconds := self.slow.get(path):
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.over.wait(), seconds)
            writer.write(self._answer(urlsplit(path).path, headers.get('cookie', 'nothing')))
            await writer.drain()
        writer.close()

    def _answer(self, path: str, cookie: str) -> bytes:
        page = self.pages.get(path, '<title>Nothing</title>Nothing here').replace('{cookie}', cookie)
        kind = '200 OK'
        more = 'Set-Cookie: basket=full; Path=/'
        if page.startswith('-> '):
            kind, more, page = '302 Found', f'Location: {page[3:]}', ''
        body = page.encode()
        what = 'javascript' if path.endswith('.js') else 'html'
        return (
            f'HTTP/1.1 {kind}\r\nContent-Type: text/{what}; charset=utf-8\r\n{more}\r\n'
            f'Content-Length: {len(body)}\r\nConnection: close\r\n\r\n'
        ).encode() + body

    async def dial(self, address: str, _: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        self.dialled.append(address)
        return await asyncio.open_connection('127.0.0.1', self.port)


async def _names(host: str) -> Sequence[str]:
    return [NAMES.get(host, host)]


async def _its_own_address() -> str:
    return HOME


@contextlib.asynccontextmanager
async def a_web(pages: Mapping[str, str]) -> AsyncGenerator[tuple[Site, str]]:
    """A web of these pages, and the address of a gate to it."""
    site = Site(pages)
    async with await asyncio.start_server(site.answers, '127.0.0.1', 0) as served:
        site.port = served.sockets[0].getsockname()[1]
        gate = Gate(Home(ask=_its_own_address), look_up=_names, connect=site.dial)
        async with await gate.serve('127.0.0.1', 0) as listening:
            try:
                yield site, f'http://127.0.0.1:{listening.sockets[0].getsockname()[1]}'
            finally:
                site.over.set()


@contextlib.asynccontextmanager
async def browsers_on(
    server: str, pages: Mapping[str, str], *, idle: float = 60
) -> AsyncGenerator[tuple[Site, Browsers]]:
    async with a_web(pages) as (site, gate):
        browsers = Browsers(server, gate, idle=idle)
        try:
            yield site, browsers
        finally:
            await browsers.close_all()
