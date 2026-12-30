"""What the browser's tests stand on: a real Chromium behind Playwright's own server, the real gate, and a web site on
this computer that stands in for the internet. Nothing leaves the computer."""

import asyncio
import contextlib
import dataclasses
import datetime
import ssl
import subprocess
import sys
import tempfile
from collections.abc import AsyncGenerator, Generator, Mapping, Sequence
from pathlib import Path
from urllib.parse import unquote_plus, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from marcel_kit.browser import Browsers
from marcel_kit.gate import Gate, Home

SHOP = '93.184.215.14'
HOME = '81.82.83.84'
NAMES = {
    'shop.test': SHOP,
    'other.test': SHOP,
    # A browser takes this name for a secure site.
    'shop.localhost': SHOP,
    # Its certificate is another site's.
    'wrong.test': SHOP,
    'api.shop.test': SHOP,
    # The shop of the tests of signing in (MAR-359), its other names, and a look-alike.
    'login.shop.test': SHOP,
    'account.company.test': SHOP,
    'login-shop.test': SHOP,
    'router.test': '192.168.1.1',
    'us.test': HOME,
}


_SERVES = """
import os, signal, subprocess, sys
subprocess.Popen([sys.executable, '-m', 'playwright', 'run-server', '--host', '127.0.0.1', '--port', '0', '--unsafe'])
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


def certificates() -> tuple[ssl.SSLContext, ssl.SSLContext]:
    """How the sites of these tests show who they are, and how a gate checks that. `wrong.test` is not among them."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'The web of these tests')])
    now = datetime.datetime.now(datetime.UTC)
    names = [x509.DNSName(site) for site in NAMES if site != 'wrong.test']
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    ).public_bytes(serialization.Encoding.PEM)
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    shows = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with tempfile.NamedTemporaryFile() as file:
        file.write(private + certificate)
        file.flush()
        shows.load_cert_chain(file.name)
    return shows, ssl.create_default_context(cadata=certificate.decode())


class Site:
    """Every public address of these tests. `pages`: the HTML by path, or the address it leads on to (`-> …`;
    `=> …` takes what was sent along).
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
        self.secure_port = 0
        self.more: dict[str, str] = {}
        """A header a page comes with besides, by path."""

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
        if page.startswith('=> '):
            kind, more, page = '307 Temporary Redirect', f'Location: {page[3:]}', ''
        if path in self.more:
            more = self.more[path]
        body = page.encode()
        what = 'javascript' if path.endswith('.js') else 'html'
        return (
            f'HTTP/1.1 {kind}\r\nContent-Type: text/{what}; charset=utf-8\r\n{more}\r\n'
            f'Content-Length: {len(body)}\r\nConnection: close\r\n\r\n'
        ).encode() + body

    async def dial(self, address: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        self.dialled.append(address)
        return await asyncio.open_connection('127.0.0.1', self.secure_port if port == 443 else self.port)


async def _names(host: str) -> Sequence[str]:
    return [NAMES.get(host, host)]


async def _its_own_address() -> str:
    return HOME


@dataclasses.dataclass(frozen=True)
class Web:
    """A web of pages, and a gate to it. `gate` and `orders`: as `Browsers` takes them."""

    site: Site
    gate: str
    orders: str


@contextlib.asynccontextmanager
async def a_web(pages: Mapping[str, str], site: Site | None = None) -> AsyncGenerator[Web]:
    """A web of these pages, over http and https, and a gate to it. `site`: one of a test's own, in their place."""
    site = site or Site(pages)
    shows, checks = certificates()
    async with (
        await asyncio.start_server(site.answers, '127.0.0.1', 0) as served,
        await asyncio.start_server(site.answers, '127.0.0.1', 0, ssl=shows) as secure,
    ):
        site.port = served.sockets[0].getsockname()[1]
        site.secure_port = secure.sockets[0].getsockname()[1]
        gate = Gate(Home(ask=_its_own_address), look_up=_names, connect=site.dial, checks=checks)
        with tempfile.TemporaryDirectory() as folder:
            orders = str(Path(folder) / 'orders')
            async with await gate.serve(orders, '127.0.0.1'):
                try:
                    yield Web(site, 'http://127.0.0.1', orders)
                finally:
                    site.over.set()


@contextlib.asynccontextmanager
async def browsers_on(
    server: str, pages: Mapping[str, str], *, idle: float = 60, site: Site | None = None
) -> AsyncGenerator[tuple[Site, Browsers]]:
    async with a_web(pages, site) as web:
        browsers = Browsers(server, web.gate, web.orders, idle=idle)
        try:
            yield web.site, browsers
        finally:
            await browsers.close_all()
