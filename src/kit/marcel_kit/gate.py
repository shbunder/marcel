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

**Nothing is sent without a yes** (MAR-357). The gate takes the encryption off what the browser says, with a key of its
own that only that browser trusts, and checks each site's certificate itself. A plain read passes. Everything else is
held back here, however a page sent it, and kept for the family's service, which asks the person. After a yes
the gate lets one request through that is the same as what they were shown (sending.py).

The service gives its orders over a socket in a folder it shares with the gate (`MARCEL_KIT_GATE_ORDERS`), which the
browser's container does not have. So nothing in the browser can say yes.

The gate sees all that the browser sends. It writes down no content, no cookie, and of an address only the host. Its
key is made when it starts, and is gone when it stops. It runs from the family service's own image.
"""

import asyncio
import base64
import dataclasses
import datetime
import functools
import hashlib
import ipaddress
import json
import logging
import os
import socket
import ssl
import tempfile
import time
import urllib.request
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any
from urllib.parse import SplitResult, urlsplit

import h11
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from marcel_kit import password as kept_password
from marcel_kit.sending import READS, SOCKET, Sending, is_what_it_says, only_reads

HOME = 'MARCEL_KIT_HOME'
ORDERS = 'MARCEL_KIT_GATE_ORDERS'
ORDERS_AT = '/gate/orders'
"""Where the family's service gives the gate its orders."""
WHAT_IS_MY_ADDRESS = 'https://checkip.amazonaws.com'
REFUSED = 'Marcel-Gate'
"""The header by which an answer of the gate's own is told from a site's."""

_ASK_AGAIN_AFTER = 600.0
"""Seconds after which the home's address is asked for again: a provider changes it now and then."""
_HEAD_WITHIN = 30.0
_REACHED_WITHIN = 15.0
_LARGEST_HEAD = 256 * 1024
_PIECE = 64 * 1024
_LARGEST_BODY = 64 * 1024
"""The most of a sending that is kept. A person could not be shown more."""
_MOST_HELD = 40
"""How many sendings are kept between two orders. More are held back too, and forgotten."""
LARGEST_ORDER = 8 * 1024 * 1024
"""More than one order, or its answer, can hold."""
_USUAL = {'http': 80, 'https': 443}
_SPOKEN = 'http/1.1'
_HOLD_AN_OLDER_ONE = (ipaddress.ip_network('64:ff9b::/96'), ipaddress.ip_network('::/96'))
_ONLY_WEB = 'only web pages are, http and https on their usual ports'
_FOR_ONE_LINE = (b'connection', b'proxy-connection', b'keep-alive', b'proxy-authenticate', b'upgrade', b'alt-svc')
"""Headers about the line to the site, or about other ways to it than this gate."""
_NOT_PASSED_ON = (
    *_FOR_ONE_LINE,
    b'proxy-authorization',
    b'expect',
    # Said anew by the gate, for what it really sends and where.
    b'host',
    b'content-length',
    b'transfer-encoding',
)

_log = logging.getLogger('marcel_kit.gate')

type LookUp = Callable[[str], Awaitable[Sequence[str]]]
type Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]


class NotOpenedError(Exception):
    """An address the gate does not open. Its text says why, for the AI."""


class _OutOfReachError(Exception):
    """A site that does not answer. Its text is the site's name."""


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


class Key:
    """The gate's own key, made when it starts and never kept. The browser is told its fingerprint, to trust it."""

    def __init__(self) -> None:
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "The gate of Marcel's browser")])
        # On a computer whose clock is on UTC, as a container's is, the plain time is the same (MAR-357).
        now = datetime.datetime.now(datetime.UTC)  # pragma: no mutate
        certificate = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .sign(key, hashes.SHA256())
        )
        public = key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.fingerprint = base64.b64encode(hashlib.sha256(public).digest()).decode()
        self.opens = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.opens.set_alpn_protocols([_SPOKEN])
        # Python reads a key from a file only. This one is gone as soon as it is read.
        with tempfile.NamedTemporaryFile() as file:
            file.write(
                key.private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
                )
                + certificate.public_bytes(serialization.Encoding.PEM)
            )
            file.flush()
            self.opens.load_cert_chain(file.name)


def sites_own() -> ssl.SSLContext:
    """How a site's certificate is checked: as a browser would, by the makers of certificates this computer knows."""
    checks = ssl.create_default_context()
    checks.set_alpn_protocols([_SPOKEN])
    return checks


@dataclasses.dataclass(frozen=True)
class _Site:
    """The kept site a task is for (MAR-359). `names`: its own, and those its sign-in may be at. The password is held
    for the whole task, to put it in and to look for it in what comes back."""

    names: frozenset[str] = dataclasses.field(repr=False)
    password: str = dataclasses.field(repr=False)
    user: str = dataclasses.field(repr=False)

    def owns(self, host: str) -> bool:
        """Whether a page at this host is of the site: one of its names, or under one without `www.`."""
        return any(host == name or host.endswith('.' + name.removeprefix('www.')) for name in self.names)


@dataclasses.dataclass
class _Armed:
    """The way through for a sign-in (ADR-031 point 2, rule 8): the learned sendings, each once, in their order."""

    sendings: list[kept_password.Learned]
    stand_in: str = dataclasses.field(repr=False)
    until: float
    code: str = dataclasses.field(default='', repr=False)


@dataclasses.dataclass
class _Kept:
    """What the gate keeps for one browser: what it held back since it was last asked, and the one yes there may be.
    For a task at a kept site, also the site, what set-up learns, and the way through for its sign-in."""

    held: list[Sending] = dataclasses.field(default_factory=list[Sending])
    yes: Sending | None = None
    used: bool = False
    lines: set[asyncio.Task[Any]] = dataclasses.field(default_factory=set[asyncio.Task[Any]])
    """The browser's connections, which end with it."""
    site: _Site | None = None
    learning: dict[str, str] | None = dataclasses.field(default=None, repr=False)
    """The secrets set-up types, to learn which sending carries each."""
    learned: list[kept_password.Seen] = dataclasses.field(default_factory=list[kept_password.Seen])
    armed: _Armed | None = None
    sent: bool = False
    """Whether the password went out since the way was opened."""
    spoiled: bool = False
    """Whether a sending broke the rules of the sign-in, so that the password was not put in."""
    seen: bool = False
    """Whether a page of the task showed the password."""

    def lets_go(self, sending: Sending) -> bool:
        """Whether the person said yes to just this. A yes counts once. At a kept site nobody is asked."""
        if self.site is None and sending.whole and sending == self.yes:
            self.yes, self.used = None, True
            return True
        self.keep(sending)
        return False

    def keep(self, sending: Sending) -> None:
        if len(self.held) < _MOST_HELD:
            self.held.append(sending)

    def signs_in(self, sending: Sending, headers: Mapping[str, str], now: float) -> Sending | None:
        """The sending as it may go during a sign-in, with the password put in where it belongs. None: it may not."""
        if self.site is None:
            return None
        armed = self.armed if self.armed is not None and now < self.armed.until else None
        secrets = {
            'user': self.site.user,
            'stand_in': armed.stand_in if armed else '',
            'code': armed.code if armed else '',
        }
        if self.learning is not None:
            secrets = {**secrets, **self.learning}
            if len(self.learned) < _MOST_HELD:
                self.learned.append(kept_password.seen(sending, headers, secrets))
            return None
        if armed is None or not armed.sendings:
            return None
        found = kept_password.seen(sending, headers, secrets)
        if not armed.sendings[0].fits(found) or sending.may_order():
            if found.carries and found.holds.keys() != {'user'}:
                # The stand-in is spent: nothing of this sign-in goes any more.
                self.spoiled, self.armed = True, None
            return None
        step = armed.sendings.pop(0)
        if step.step != 'password':
            return sending
        self.sent = True
        body = kept_password.put_in(sending, armed.stand_in, self.site.password)
        return dataclasses.replace(sending, body=body)

    def answered_sign_in(self) -> None:
        """Once the last learned sending is answered, the way is closed."""
        if self.armed is not None and not self.armed.sendings:
            self.armed = None

    def ordered(self, asked: Mapping[str, Any], now: float) -> None:
        """Take an order of the family's service about a kept site."""
        if site := asked.get('site'):
            self.site = _Site(frozenset(site['names']), site['password'], site['user'])
        if 'learn' in asked:
            self.learning, self.learned = asked['learn'], []
        if 'arm' in asked:
            arm = asked['arm']
            self.sent = self.spoiled = False
            self.armed = arm and _Armed(
                [kept_password.Learned.heard(learned) for learned in arm['sendings']],
                arm['stand_in'],
                now + arm['for'],
                arm.get('code', ''),
            )
        if 'code' in asked and self.armed is not None:
            self.armed.code = asked['code']

    def report(self) -> dict[str, Any]:
        learned, self.learned = self.learned, []
        return {
            'learned': [found.told() for found in learned],
            'sent': self.sent,
            'spoiled': self.spoiled,
            'seen': self.seen,
            'armed': self.armed is not None and bool(self.armed.sendings),
        }


@dataclasses.dataclass(frozen=True)
class _Way:
    """Where a site is reached. `address`: one that was checked. `scheme`: how the page's address begins."""

    scheme: str
    host: str
    port: int
    address: str = ''

    @property
    def named(self) -> str:
        """The host as an address names it."""
        return self.host if self.port == _USUAL[self.scheme] else f'{self.host}:{self.port}'


class _Line:
    """One connection that speaks the web's language: to the browser, or to a site."""

    def __init__(self, streams: Streams, role: type[h11.CLIENT] | type[h11.SERVER]) -> None:
        self.reader, self.writer = streams
        self.speaks = h11.Connection(role, max_incomplete_event_size=_LARGEST_HEAD)

    async def hears(self) -> Any:
        while (heard := self.speaks.next_event()) is h11.NEED_DATA:
            self.speaks.receive_data(await self.reader.read(_PIECE))
        return heard

    async def says(self, *events: Any) -> None:
        for event in events:
            self.writer.write(self.speaks.send(event) or b'')
        await self.writer.drain()

    async def body(self) -> tuple[bytes, bool]:
        """What comes with a request, and whether that is all: too much of it is not read on."""
        body = b''
        while isinstance(piece := await self.hears(), h11.Data):
            body += piece.data
            if len(body) > _LARGEST_BODY:
                return b'', False
        return body, True


class Gate:
    """`connect`: how an address that was checked is reached. `checks`: how a site's certificate is checked.

    Each task of the browser has a door of its own here, a port, which its Chromium sends everything to. So the gate
    knows whose sending it holds, and one member's yes is never another's.
    """

    def __init__(
        self,
        home: Home,
        *,
        look_up: LookUp = look_up,
        connect: Callable[[str, int], Awaitable[Streams]] = asyncio.open_connection,
        checks: ssl.SSLContext | None = None,
    ) -> None:
        self.home = home
        self.key = Key()
        self._look_up = look_up
        self._connect = connect
        self._checks = checks or sites_own()

    async def serve(self, orders: str, host: str) -> asyncio.Server:
        """Stand for the family's service at `orders`, a socket in a folder that the browser does not have. The doors
        for its browsers are opened at `host`."""
        return await asyncio.start_unix_server(functools.partial(self._for_a_task, host), orders, limit=LARGEST_ORDER)

    async def _for_a_task(self, host: str, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """One task of the browser, for as long as the service stays on the line.

        The gate says the port and its key's fingerprint. Then each order is a line of JSON: `yes`, the one sending
        that may go once, or null for none; left out, the yes stays. Each is answered with `held`, what was held back
        since the last answer, and `used`, whether the yes was used.
        """
        kept = _Kept()
        # No port named is any free one too, so that bug changes nothing (MAR-357).
        door = await asyncio.start_server(functools.partial(self._answer, kept), host, 0)  # pragma: no mutate
        try:
            _tell(writer, {'port': door.sockets[0].getsockname()[1], 'key': self.key.fingerprint})
            while order := await reader.readline():
                asked = json.loads(order)
                if 'yes' in asked:
                    if asked['yes'] is not None:
                        kept.used = False
                    kept.yes = asked['yes'] and Sending.heard(asked['yes'])
                kept.ordered(asked, time.monotonic())
                held, kept.held = kept.held, []
                told = {'held': [sending.told() for sending in held], 'used': kept.used}
                _tell(writer, {**told, **kept.report()} if kept.site else told)
                await writer.drain()
        except OSError as gone:
            _ended_early(gone)
        finally:
            door.close()
            for line in kept.lines:
                line.cancel()
            writer.close()

    async def _answer(self, kept: _Kept, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """One connection of the browser."""
        this = asyncio.current_task()
        assert this is not None
        kept.lines.add(this)
        this.add_done_callback(kept.lines.discard)
        try:
            await self._listen(kept, _Line((reader, writer), h11.SERVER))
        except (OSError, h11.ProtocolError) as gone:
            # The browser or a site went away, or did not speak as the web does.
            _ended_early(gone)
        finally:
            writer.close()

    async def _listen(self, kept: _Kept, line: _Line) -> None:
        """Request after request, until the browser has no more, or one was not opened."""
        inside: _Way | None = None
        while True:
            async with asyncio.timeout(_HEAD_WITHIN):
                asked = await line.hears()
            if not isinstance(asked, h11.Request):
                return
            try:
                if asked.method == b'CONNECT' and inside is None:
                    inside = await self._checked(_tunnel(asked.target))
                    line = await self._opened(line, inside)
                    continue
                await self._pass_on(kept, line, asked, inside)
            except NotOpenedError as refused:
                _log.info('Not opened: %s', refused)
                await _refuse(line, 403, f'Not opened: {refused}.')
            except _OutOfReachError as silent:
                await _refuse(line, 502, f'{silent} could not be reached.')
            if {line.speaks.our_state, line.speaks.their_state} != {h11.DONE}:
                return
            line.speaks.start_next_cycle()

    async def _opened(self, line: _Line, way: _Way) -> _Line:
        """What the browser says inside its tunnel, with the encryption taken off by the gate's own key."""
        await line.says(h11.Response(status_code=200, headers=[], reason=b'Connection established'))
        if way.scheme == 'https':
            await line.writer.start_tls(self.key.opens)
        return _Line((line.reader, line.writer), h11.SERVER)

    async def _pass_on(self, kept: _Kept, line: _Line, asked: h11.Request, inside: _Way | None) -> None:
        way, path = _wanted(asked.target, inside)
        # Python takes the name of an encoding in capitals too, so that bug changes nothing (MAR-357).
        headers = {name.decode(): value.decode('latin-1') for name, value in asked.headers}  # pragma: no mutate
        method = asked.method.decode()
        body, whole = await line.body()
        reads = only_reads(method, path, headers)
        if reads and kept.site is not None and _opens_a_page(headers) and not kept.site.owns(way.host):
            raise NotOpenedError('this task is for one site, and opens no page of another')
        signing_in = False
        if not reads:
            # What is more than it says cannot be shown for what it is, so nobody can say yes to it.
            whole = whole and is_what_it_says(method, headers)
            what = SOCKET if 'upgrade' in headers else method
            sending = Sending(what, f'{way.scheme}://{way.named}{path}', headers.get('content-type', ''), body, whole)
            goes = kept.signs_in(sending, headers, time.monotonic()) if way.scheme == 'https' else None
            if goes is None and not kept.lets_go(sending):
                await _hold(line, headers)
                return
            if goes is not None:
                body, signing_in = goes.body, True
        if inside is None:
            way = await self._checked(way)
        if kept.site is None:
            await self._fetch(line, asked, way, path, body)
            return
        await self._fetch_watched(line, kept, asked, way, path, body, signing_in=signing_in)

    async def _fetch(self, line: _Line, asked: h11.Request, way: _Way, path: str, body: bytes) -> None:
        """Ask the site, and pass its answer on as it comes."""
        site = await self._reached(way)
        try:
            answer = await self._answered(site, way, _request(asked, way, path, body), body)
            kept = [(name, value) for name, value in answer.headers.raw_items() if name.lower() not in _FOR_ONE_LINE]
            await line.says(h11.Response(status_code=answer.status_code, headers=kept, reason=answer.reason))
            while isinstance(piece := await site.hears(), h11.Data):
                await line.says(h11.Data(data=piece.data))
            await line.says(h11.EndOfMessage())
        finally:
            site.writer.close()

    async def _fetch_watched(  # noqa: PLR0913 -- each is a separate part of one request
        self, line: _Line, kept: _Kept, asked: h11.Request, way: _Way, path: str, body: bytes, *, signing_in: bool
    ) -> None:
        """Ask the site for a task that holds a password, and pass its answer on only once it was searched for it
        (MAR-359). In the answer to the sign-in the password is replaced by the stand-in; on any other page, or in an
        answer that cannot be taken apart, the page is not passed on, and the service hears it."""
        assert kept.site is not None
        site = await self._reached(way)
        try:
            answer = await self._answered(site, way, _request(asked, way, path, body), body)
            content, whole = b'', True
            while isinstance(piece := await site.hears(), h11.Data):
                content += piece.data
                if len(content) > kept_password.LARGEST_ANSWER:
                    whole = False
                    break
        finally:
            site.writer.close()
        stand_in = kept.armed.stand_in if kept.armed else kept_password.stand_in()
        if signing_in:
            kept.answered_sign_in()
        headers = [(name.decode(), value.decode('latin-1')) for name, value in answer.headers.raw_items()]
        shown = _searched(content if whole else None, headers, kept.site.password, stand_in, signing_in=signing_in)
        if shown is None:
            kept.seen = True
            _log.warning('A page of %s was not passed on: it may show a kept password', way.host)
            await _refuse(line, 403, 'Not shown: this page may show a kept password.', 'password')
            return
        passed = [
            (name, value)
            for name, value in headers
            if name.lower().encode()
            not in (*_FOR_ONE_LINE, b'content-length', b'transfer-encoding', b'content-encoding')
        ]
        await line.says(
            h11.Response(
                status_code=answer.status_code,
                headers=[*passed, ('Content-Length', str(len(shown)))] if _has_body(asked, answer) else passed,
                reason=answer.reason,
            )
        )
        if _has_body(asked, answer):
            await line.says(h11.Data(data=shown))
        await line.says(h11.EndOfMessage())

    async def _answered(self, site: _Line, way: _Way, request: h11.Request, body: bytes) -> h11.Response:
        """How a site begins its answer to this."""
        try:
            await site.says(request, h11.Data(data=body))
            while isinstance(answer := await site.hears(), h11.InformationalResponse):
                pass
        except (OSError, h11.RemoteProtocolError):
            raise _OutOfReachError(way.host) from None
        return answer

    async def _reached(self, way: _Way) -> _Line:
        """A line to the site, at the address that was checked. A secure one only when its certificate is good."""
        try:
            async with asyncio.timeout(_REACHED_WITHIN):
                reader, writer = await self._connect(way.address, way.port)
                try:
                    if way.scheme == 'https':
                        await writer.start_tls(self._checks, server_hostname=way.host)
                except BaseException:
                    writer.close()
                    raise
        except ssl.SSLCertVerificationError:
            raise NotOpenedError(f'{way.host} has no certificate that shows it is that site') from None
        except OSError:
            raise _OutOfReachError(way.host) from None
        return _Line((reader, writer), h11.CLIENT)

    async def _checked(self, way: _Way) -> _Way:
        """With the address to connect to. Raises NotOpenedError when any of the name's addresses may not be reached."""
        host = way.host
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
        return dataclasses.replace(way, address=older[0])


def _request(asked: h11.Request, way: _Way, path: str, body: bytes) -> h11.Request:
    headers = [(name, value) for name, value in asked.headers.raw_items() if name.lower() not in _NOT_PASSED_ON]
    told = [(b'Host', way.named.encode()), *headers, (b'Connection', b'close')]
    if asked.method.decode() not in READS:
        told.append((b'Content-Length', b'%d' % len(body)))
    return h11.Request(method=asked.method, target=path, headers=told)


def _has_body(asked: h11.Request, answer: h11.Response) -> bool:
    return asked.method != b'HEAD' and answer.status_code not in (204, 304)


def _opens_a_page(headers: Mapping[str, str]) -> bool:
    """Whether a request opens a page, or a page in a frame: what a task at one site does only at that site."""
    return headers.get('sec-fetch-mode') == 'navigate' or headers.get('sec-fetch-dest') in (
        'document',
        'iframe',
        'frame',
    )


def _searched(
    content: bytes | None, headers: Sequence[tuple[str, str]], password: str, stand_in: str, *, signing_in: bool
) -> bytes | None:
    """What of an answer may be passed on, unpacked: None when it may show the password, or cannot be searched."""
    if content is None or kept_password.holds_it(headers, password):
        return None
    said = {name.lower(): value for name, value in headers}
    kind = said.get('content-type', '')
    try:
        content = kept_password.unpacked(content, said.get('content-encoding', ''))
        if not kept_password.searched(kind):
            return content
        if signing_in:
            content = kept_password.cleaned(content, kind, password, stand_in)
        shows = kept_password.shows(kept_password.texts(content, kind), password)
    except kept_password.Unreadable:
        return None
    return None if shows else content


def _tunnel(target: bytes) -> _Way:
    """Where a tunnel is asked to. One to the port for pages that are not secure is for a socket."""
    host, port, _ = _web_address(b'//' + target, scheme='')
    if port is None:
        raise NotOpenedError(_ONLY_WEB)
    return _Way('https' if port == _USUAL['https'] else 'http', host, port)


def _wanted(target: bytes, inside: _Way | None) -> tuple[_Way, str]:
    """Which site is asked for, and what of it. Inside a tunnel that is only what is asked of its own site."""
    if inside is not None:
        if not target.startswith(b'/'):
            raise NotOpenedError(_ONLY_WEB)
        return inside, target.decode()
    host, port, url = _web_address(target, scheme='http')
    path = (url.path or '/') + (f'?{url.query}' if url.query else '')
    return _Way('http', host, port or _USUAL['http']), path


def _web_address(target: bytes, *, scheme: str) -> tuple[str, int | None, SplitResult]:
    """The host and port of a web address. The port is a usual one, or None when it names none."""
    try:
        url = urlsplit(target.decode())
        host, port = url.hostname, url.port
    except ValueError:
        raise NotOpenedError(_ONLY_WEB) from None
    if not host or port not in (None, *_USUAL.values()) or url.scheme != scheme:
        raise NotOpenedError(_ONLY_WEB)
    return host, port, url


async def _hold(line: _Line, headers: Mapping[str, str]) -> None:
    """Say that it was not sent. A page that would open with it stays as it is: `204` opens nothing."""
    if headers.get('sec-fetch-mode') == 'navigate' or 'upgrade-insecure-requests' in headers:
        # It has no body, so its end says nothing.
        await line.says(h11.Response(status_code=204, headers=[(REFUSED, 'held'), ('Connection', 'close')]))
    else:
        await _refuse(line, 403, 'Not sent.', 'held')


async def _refuse(line: _Line, status: int, text: str, why: str = 'refused') -> None:
    body = text.encode()
    headers = [(REFUSED, why), ('Content-Type', 'text/plain; charset=utf-8'), ('Content-Length', str(len(body)))]
    await line.says(
        h11.Response(status_code=status, headers=[*headers, ('Connection', 'close')]),
        h11.Data(data=body),
    )


def _tell(writer: asyncio.StreamWriter, what: Mapping[str, Any]) -> None:
    writer.write(json.dumps(what).encode() + b'\n')


def _ended_early(gone: Exception) -> None:
    # Only what kind of end it was: its own words can hold what a page sent.
    _log.debug('A connection ended early: %s', type(gone).__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
    named = [name.strip() for name in os.environ.get(HOME, '').split(',')]
    orders = os.environ.get(ORDERS) or ORDERS_AT

    async def stand() -> None:
        # Its doors are on every network it is on: the browser's own is one of them.
        async with await Gate(Home([name for name in named if name])).serve(orders, '0.0.0.0') as gate:
            _log.info('The gate stands, and takes orders at %s', orders)
            await gate.serve_forever()

    asyncio.run(stand())


if __name__ == '__main__':  # pragma: no cover - started as a program; main() is tested
    main()
