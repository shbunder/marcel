"""The gate: the only way out of the family's browser (browser.py). A small web proxy, a program of its own.

    python -m marcel_kit.gate

The browser runs inside the home, so a page could try to reach the router, the storage box or Marcel itself. Its
container is on a network with no way out but this gate (the template's compose.yml), so every address it opens,
a redirect, a picture and a frame included, is asked for here. The gate looks each name up itself, refuses it when
any address it leads to is not on the public internet, and connects only to an address it checked: a name that
changes its address after the check gains nothing.

Refused too is the home's own public address, which leads back to the router. The family names it in the setting
MARCEL_KIT_HOME (names or addresses, with commas between); left out, the gate asks Amazon's address checker
(`WHAT_IS_MY_ADDRESS`), which is told nothing but the address it sees. While the address is not known, nothing is
opened. There is no setting that opens an address at home.

Plain Python, so it runs from the family service's own image.
"""

import asyncio
import contextlib
import ipaddress
import logging
import os
import socket
import time
import urllib.request
from collections.abc import Awaitable, Callable, Sequence
from urllib.parse import SplitResult, urlsplit

HOME = 'MARCEL_KIT_HOME'
PORT = 3128
WHAT_IS_MY_ADDRESS = 'https://checkip.amazonaws.com'
REFUSED = 'Marcel-Gate'
"""The header by which an answer of the gate's own is told from a site's."""

_ASK_AGAIN_AFTER = 600.0
"""Seconds after which the home's address is asked for again: a provider changes it now and then."""
_HEAD_WITHIN = 30.0
_REACHED_WITHIN = 15.0
_LARGEST_HEAD = 256 * 1024
_PIECE = 64 * 1024
_WEB_PORTS = (80, 443)
_HOLD_AN_OLDER_ONE = (ipaddress.ip_network('64:ff9b::/96'), ipaddress.ip_network('::/96'))
_ONLY_WEB = 'only web pages are, http and https on their usual ports'
_FOR_THE_GATE = (b'connection', b'proxy-connection', b'keep-alive', b'proxy-authorization')
"""Headers meant for the gate itself, not for the site."""

_log = logging.getLogger('marcel_kit.gate')

type LookUp = Callable[[str], Awaitable[Sequence[str]]]
type Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]


class NotOpenedError(Exception):
    """An address the gate does not open. Its text says why, for the AI."""


class HomeNotKnownError(Exception):
    """The home's own public address is not known."""


def not_public(address: str) -> bool:
    """Whether an address is anything but a computer on the public internet: this machine, a private network, a
    link-local, shared, multicast or reserved address, or one of these written as IPv6."""
    ip = ipaddress.ip_address(address)
    inside = _written_as_ipv6(ip) if isinstance(ip, ipaddress.IPv6Address) else None
    if inside is not None:
        return not_public(str(inside))
    return not ip.is_global or ip.is_multicast


def _written_as_ipv6(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    """The older address an IPv6 address holds, if it is one of the forms made to hold one."""
    if ip.teredo is not None:
        return ip.teredo[1]
    holds = any(ip in network for network in _HOLD_AN_OLDER_ONE)
    return ip.ipv4_mapped or ip.sixtofour or (ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if holds else None)


async def look_up(host: str) -> Sequence[str]:
    """Every address this name leads to, of both kinds. Raises OSError when it leads nowhere."""
    found = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [str(address[0]) for *_, address in found]


async def ask_outside() -> str:
    def ask() -> str:
        with urllib.request.urlopen(WHAT_IS_MY_ADDRESS, timeout=_REACHED_WITHIN) as answer:
            return answer.read(100).decode()

    return await asyncio.to_thread(ask)


class Home:
    """The home's own public addresses: named by the family, or asked for outside."""

    def __init__(
        self,
        named: Sequence[str] = (),
        *,
        ask: Callable[[], Awaitable[str]] = ask_outside,
        look_up: LookUp = look_up,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self.named = named
        self._ask = ask
        self._look_up = look_up
        self._now = now
        self._known: set[str] = set()
        self._asked: float | None = None

    async def addresses(self) -> set[str]:
        """Every address the home is known to have or have had. Raises HomeNotKnownError when there is none."""
        if self._asked is None or self._now() - self._asked >= _ASK_AGAIN_AFTER:
            try:
                self._known |= await self._found()
                self._asked = self._now()
            except (OSError, ValueError) as error:
                _log.warning("The home's own address could not be found", exc_info=error)
        if not self._known:
            raise HomeNotKnownError
        return self._known

    async def _found(self) -> set[str]:
        if self.named:
            return {address for name in self.named for address in await self._look_up(name)}
        return {str(ipaddress.ip_address((await self._ask()).strip()))}


class Gate:
    """`connect`: how an address that was checked is reached."""

    def __init__(
        self,
        home: Home,
        *,
        look_up: LookUp = look_up,
        connect: Callable[[str, int], Awaitable[Streams]] = asyncio.open_connection,
    ) -> None:
        self.home = home
        self._look_up = look_up
        self._connect = connect

    async def serve(self, host: str, port: int) -> asyncio.Server:
        return await asyncio.start_server(self._answer, host, port, limit=_LARGEST_HEAD)

    async def _answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """One request, or one tunnel, for each connection."""
        try:
            async with asyncio.timeout(_HEAD_WITHIN):
                head = await reader.readuntil(b'\r\n\r\n')
            await self._pass_on(head, reader, writer)
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as gone:
            # The browser went away, or never said what it wanted.
            _log.debug('A connection ended early', exc_info=gone)
        finally:
            writer.close()

    async def _pass_on(self, head: bytes, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            host, port, first = _wanted(head)
            address = await self._checked(host)
        except NotOpenedError as refused:
            _log.info('Not opened: %s', refused)
            await _say(writer, '403 Forbidden', f'Not opened: {refused}.')
            return
        try:
            async with asyncio.timeout(_REACHED_WITHIN):
                site_reader, site_writer = await self._connect(address, port)
        except OSError:
            await _say(writer, '502 Bad Gateway', f'{host} could not be reached.')
            return
        if first is None:
            writer.write(b'HTTP/1.1 200 Connection established\r\n\r\n')
        else:
            site_writer.write(first)
        await _between((reader, writer), (site_reader, site_writer))

    async def _checked(self, host: str) -> str:
        """The address to connect to. Raises NotOpenedError when any of the name's addresses may not be reached."""
        try:
            async with asyncio.timeout(_REACHED_WITHIN):
                found = await self._look_up(host)
        except (OSError, UnicodeError):
            raise NotOpenedError(f'{host} could not be found') from None
        if any(not_public(address) for address in found):
            raise NotOpenedError(f'{host} leads to an address that is not on the public internet')
        try:
            home = await self.home.addresses()
        except HomeNotKnownError:
            raise NotOpenedError("this home's own address is not known yet, so nothing is opened") from None
        if not home.isdisjoint(found):
            raise NotOpenedError(f"{host} leads to this home's own address")
        # The computers at home can have public IPv6 addresses, which no list tells from others.
        older = [address for address in found if ':' not in address]
        if not older:
            raise NotOpenedError(f'{host} has only an IPv6 address, which this browser does not use')
        return older[0]


def _wanted(head: bytes) -> tuple[str, int, bytes | None]:
    """Which host and port is asked for, and what to send there first: None for a tunnel."""
    request, *headers = head.removesuffix(b'\r\n\r\n').split(b'\r\n')
    method, _, rest = request.partition(b' ')
    target, _, version = rest.rpartition(b' ')
    if method == b'CONNECT':
        host, port, _ = _web_address(b'//' + target, scheme='', usual=None)
        return host, port, None
    host, port, url = _web_address(target, scheme='http', usual=80)
    path = (url.path or '/') + (f'?{url.query}' if url.query else '')
    kept = [line for line in headers if line.partition(b':')[0].strip().lower() not in _FOR_THE_GATE]
    lines = [b'%s %s %s' % (method, path.encode(), version), *kept, b'Connection: close']
    return host, port, b'\r\n'.join(lines) + b'\r\n\r\n'


def _web_address(target: bytes, *, scheme: str, usual: int | None) -> tuple[str, int, SplitResult]:
    """The host and port of a web address. `usual`: the port when it names none."""
    try:
        # Python takes the name of an encoding in capitals too, so that bug changes nothing (MAR-278).
        url = urlsplit(target.decode('ascii'))  # pragma: no mutate
        host, port = url.hostname, url.port or usual
    except ValueError:
        raise NotOpenedError(_ONLY_WEB) from None
    if not host or port not in _WEB_PORTS or url.scheme != scheme:
        raise NotOpenedError(_ONLY_WEB)
    return host, port, url


async def _say(writer: asyncio.StreamWriter, status: str, text: str) -> None:
    body = text.encode()
    writer.write(
        f'HTTP/1.1 {status}\r\n{REFUSED}: refused\r\nContent-Type: text/plain; charset=utf-8\r\n'
        f'Content-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode()
        + body
    )
    await writer.drain()


async def _between(browser: Streams, site: Streams) -> None:
    """Pass bytes both ways until the site has said everything."""
    sending = asyncio.create_task(_pour(browser[0], site[1]))
    try:
        await _pour(site[0], browser[1])
    finally:
        sending.cancel()
        with contextlib.suppress(asyncio.CancelledError, OSError):
            await sending
        site[1].close()


async def _pour(source: asyncio.StreamReader, into: asyncio.StreamWriter) -> None:
    while piece := await source.read(_PIECE):
        into.write(piece)
        await into.drain()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
    named = [name.strip() for name in os.environ.get(HOME, '').split(',')]

    async def stand() -> None:
        # Every network it is on: the browser's own, and the one that leads out.
        async with await Gate(Home([name for name in named if name])).serve('0.0.0.0', PORT) as gate:
            _log.info('The gate stands at port %s', PORT)
            await gate.serve_forever()

    asyncio.run(stand())


if __name__ == '__main__':  # pragma: no cover - started as a program; main() is tested
    main()
