"""The gate: the browser's only way out. It opens public web addresses and nothing at home, and lets nothing be sent
without a yes."""

import asyncio
import base64
import contextlib
import dataclasses
import datetime
import hashlib
import io
import json
import logging
import re
import socket
import ssl
import tempfile
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator, Sequence
from pathlib import Path
from typing import Any

import h11
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization

from marcel_kit import gate as the_gate
from marcel_kit import orders as the_orders
from marcel_kit.gate import Gate, Home, HomeNotKnownError, Key, ask_outside, look_up, not_public
from marcel_kit.orders import Orders
from marcel_kit.sending import FORM, Sending
from tests.a_browser import certificates

pytestmark = pytest.mark.anyio

SHOP = '93.184.215.14'
HOME = '81.82.83.84'
NAMES = {
    'shop.test': [SHOP],
    'router.test': ['192.168.1.1'],
    'half.test': [SHOP, '10.0.0.7'],
    'six.test': ['2606:2800:220:1:248:1893:25c8:1946'],
    'both.test': [SHOP, '2606:2800:220:1:248:1893:25c8:1946'],
    'mapped.test': ['::ffff:10.0.0.1'],
    'us.test': [HOME],
    'wrong.test': [SHOP],
    'other.test': [SHOP],
}


@pytest.mark.parametrize(
    'address',
    [
        '127.0.0.1',
        '127.8.8.8',
        '::1',
        '::2',
        '0.0.0.0',
        '10.0.0.1',
        '172.16.0.1',
        '172.31.255.254',
        '192.168.1.1',
        '169.254.169.254',
        'fe80::1',
        'fe80::1%eth0',
        'fc00::1',
        'fd12::1',
        '100.64.0.1',
        '100.127.255.254',
        '224.0.0.1',
        '239.255.255.250',
        'ff02::1',
        '240.0.0.1',
        '255.255.255.255',
        # The same, written as IPv6 in the four ways there are.
        '::ffff:10.0.0.1',
        '::10.0.0.1',
        '2002:c0a8:0101::1',
        '64:ff9b::c0a8:0101',
        '2001:0:4136:e378:8000:63bf:3f57:fefe',
    ],
)
def test_an_address_at_home_or_of_no_use_on_the_web_is_not_public(address: str) -> None:
    assert not_public(address)


@pytest.mark.parametrize(
    'address',
    [
        '8.8.8.8',
        SHOP,
        '172.32.0.1',
        '172.15.0.1',
        '100.63.0.1',
        '2606:4700::1111',
        '::ffff:8.8.8.8',
        '64:ff9b::808:808',
    ],
)
def test_an_address_on_the_web_is_public(address: str) -> None:
    assert not not_public(address)


type Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]


async def names(host: str) -> Sequence[str]:
    if host == 'nowhere.test':
        raise OSError('no such name')
    return NAMES.get(host, [host])


async def its_own_address() -> str:
    return HOME


class Site:
    """A web server at home that stands in for the shop on the internet. Keeps what it was sent, and answers with
    `says`, or not at all."""

    def __init__(self) -> None:
        self.heard: list[bytes] = []
        self.dialled: list[tuple[str, int]] = []
        self.says = b'HTTP/1.1 200 OK\r\nContent-Length: 5\r\nX-Of: the site\r\n\r\nhello'
        self.ports: dict[int, int] = {}
        self.hung_up = asyncio.Event()

    async def answers(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError, asyncio.IncompleteReadError):
            head = await reader.readuntil(b'\r\n\r\n')
            length = re.search(rb'content-length: (\d+)', head.lower())
            self.heard.append(head + await reader.readexactly(int(length[1]) if length else 0))
            writer.write(self.says)
            await writer.drain()
            if b'Content-Length' in self.says:
                # It would hold the line; the gate is the one to hang up.
                await reader.read()
                self.hung_up.set()
        writer.close()

    async def dial(self, address: str, port: int) -> Streams:
        """The last hop, to here instead of to the internet: what address the gate chose is kept."""
        self.dialled.append((address, port))
        return await asyncio.open_connection('127.0.0.1', self.ports[port])


@dataclasses.dataclass
class Standing:
    """A gate with a site behind it, a task at it, and a browser's connection to say things over."""

    site: Site
    gate: Gate
    orders: Orders
    socket: str

    async def line(self) -> Streams:
        return await asyncio.open_connection('127.0.0.1', self.orders.port)

    async def send(self, sent: bytes) -> bytes:
        """Say this, and read all that is answered."""
        reader, writer = await self.line()
        writer.write(sent)
        writer.write_eof()
        try:
            return await asyncio.wait_for(reader.read(), 5)
        finally:
            writer.close()

    async def inside(self, to: str, sent: bytes, *, secure: bool = True) -> bytes:
        """The same inside a tunnel."""
        reader, writer = await self.line()
        writer.write(tunnel(to))
        assert (await reader.readuntil(b'\r\n\r\n')).startswith(b'HTTP/1.1 200 Connection established\r\n')
        if secure:
            trusts = ssl.create_default_context()
            trusts.check_hostname, trusts.verify_mode = False, ssl.CERT_NONE
            await writer.start_tls(trusts)
            shown = writer.get_extra_info('ssl_object').getpeercert(binary_form=True)
            assert fingerprint(shown) == self.orders.key
        writer.write(sent)
        try:
            return await asyncio.wait_for(reader.read(), 5)
        finally:
            writer.close()


async def test_the_gates_certificate_says_what_it_is_and_lasts() -> None:
    async with standing() as gate:
        reader, writer = await gate.line()
        writer.write(tunnel('shop.test:443'))
        await reader.readuntil(b'\r\n\r\n')
        trusts = ssl.create_default_context()
        trusts.check_hostname, trusts.verify_mode = False, ssl.CERT_NONE
        await writer.start_tls(trusts)
        shown = x509.load_der_x509_certificate(writer.get_extra_info('ssl_object').getpeercert(binary_form=True))
        writer.close()

    assert shown.subject.rfc4514_string() == "CN=The gate of Marcel's browser" == shown.issuer.rfc4514_string()
    # A clock that is a little behind does no harm, and a gate that stands for years does none either.
    since = datetime.datetime.now(datetime.UTC) - shown.not_valid_before_utc
    assert datetime.timedelta(days=1) <= since < datetime.timedelta(days=1, minutes=5)
    assert (shown.not_valid_after_utc - shown.not_valid_before_utc).days == 3651


def fingerprint(certificate: bytes) -> str:
    public = x509.load_der_x509_certificate(certificate).public_key()
    whole = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(whole).digest()).decode()


@contextlib.asynccontextmanager
async def nothing_left_hanging() -> AsyncGenerator[None]:
    """Ends what was started here, so a test that fails halfway a connection fails at once, and does not hang."""
    before = asyncio.all_tasks()
    try:
        yield
    finally:
        for task in asyncio.all_tasks() - before:
            task.cancel()


@contextlib.asynccontextmanager
async def standing(
    look_up: Callable[[str], Awaitable[Sequence[str]]] = names,
    home: Home | None = None,
    connect: Callable[[str, int], Awaitable[Streams]] | None = None,
    *,
    knows_the_site: bool = True,
) -> AsyncGenerator[Standing]:
    site = Site()
    shows, checks = certificates()
    async with (
        await asyncio.start_server(site.answers, '127.0.0.1', 0, limit=2**20) as served,
        await asyncio.start_server(site.answers, '127.0.0.1', 0, ssl=shows) as secure,
        nothing_left_hanging(),
    ):
        site.ports = {80: served.sockets[0].getsockname()[1], 443: secure.sockets[0].getsockname()[1]}
        gate = Gate(
            home or Home(ask=its_own_address),
            look_up=look_up,
            connect=connect or site.dial,
            checks=checks if knows_the_site else None,
        )
        with tempfile.TemporaryDirectory() as folder:
            listens = f'{folder}/orders'
            async with await gate.serve(listens, '127.0.0.1'), nothing_left_hanging():
                orders = await Orders.to(listens)
                try:
                    yield Standing(site, gate, orders, listens)
                finally:
                    orders.close()


def get(url: str, *more: str, method: str = 'GET') -> bytes:
    headers = ''.join(f'{line}\r\n' for line in more)
    for_the_gate = 'Proxy-Connection: keep-alive\r\nProxy-Authorization: a:b\r\n'
    return f'{method} {url} HTTP/1.1\r\nHost: x\r\n{for_the_gate}Accept: */*\r\n{headers}\r\n'.encode()


def post(url: str, body: bytes = b'who=anna', *more: str) -> bytes:
    return get(url, f'Content-Length: {len(body)}', f'Content-Type: {FORM}', *more, method='POST') + body


def tunnel(to: str) -> bytes:
    return f'CONNECT {to} HTTP/1.1\r\nHost: {to}\r\n\r\n'.encode()


async def test_a_public_page_is_fetched_from_the_address_that_was_checked() -> None:
    async with standing() as gate:
        answer = await gate.send(get('http://shop.test/a?b=c#d'.partition('#')[0]))
        await asyncio.wait_for(gate.site.hung_up.wait(), 5)

    assert answer == b'HTTP/1.1 200 OK\r\nContent-Length: 5\r\nX-Of: the site\r\n\r\nhello'
    assert gate.site.dialled == [(SHOP, 80)]
    # Sent as a web server expects it, for one request, and nothing of the gate in it.
    assert gate.site.heard == [b'GET /a?b=c HTTP/1.1\r\nHost: shop.test\r\nAccept: */*\r\nConnection: close\r\n\r\n']


async def test_a_site_may_have_kept_a_lot_in_the_browser() -> None:
    cookie = f'Cookie: Zo\xeb={"x" * 100_000}'
    async with standing() as gate:
        answer = await gate.send(get('http://shop.test/', cookie))

    assert answer.endswith(b'hello')
    assert cookie.encode() in gate.site.heard[0]


async def test_an_address_without_a_path_asks_for_the_front_page() -> None:
    async with standing() as gate:
        await gate.send(get('http://shop.test'))
        await gate.send(get('http://shop.test:80/?q'))

    assert [heard.split(b'\r\n')[0] for heard in gate.site.heard] == [b'GET / HTTP/1.1', b'GET /?q HTTP/1.1']


async def test_a_secure_page_is_opened_by_the_gate_and_fetched_securely() -> None:
    async with standing() as gate:
        answer = await gate.inside('shop.test:443', get('/a?b=c', 'Connection: close'))

    assert answer.endswith(b'\r\n\r\nhello')
    assert gate.site.dialled == [(SHOP, 443)]
    # The site is asked for the host of the tunnel, whatever the browser says inside it.
    assert gate.site.heard[0].startswith(b'GET /a?b=c HTTP/1.1\r\nHost: shop.test\r\n')


async def test_one_connection_carries_one_request_after_another() -> None:
    async with standing() as gate:
        answer = await gate.inside(
            'shop.test:443', get('/one') + get('/two', method='HEAD') + get('/three', 'Connection: close')
        )

    assert [heard.split()[1] for heard in gate.site.heard] == [b'/one', b'/two', b'/three']
    assert answer.count(b'HTTP/1.1 200 OK') == 3 and answer.count(b'hello') == 2


@pytest.mark.parametrize(
    ('says', 'body'),
    [
        (b'HTTP/1.1 200 OK\r\n\r\nuntil it hangs up', b'until it hangs up'),
        (b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n', b'abc'),
        (b'HTTP/1.1 103 Early Hints\r\nLink: </a>\r\n\r\nHTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\nx', b'x'),
        (b'HTTP/1.1 304 Not Modified\r\nContent-Length: 9\r\n\r\n', b''),
    ],
)
async def test_every_way_a_site_ends_its_answer_is_passed_on(says: bytes, body: bytes) -> None:
    async with standing() as gate:
        gate.site.says = says
        said = h11.Connection(h11.CLIENT)
        said.send(h11.Request(method='GET', target='/', headers=[('Host', 'x')]))
        said.send(h11.EndOfMessage())
        said.receive_data(await gate.send(get('http://shop.test/')))
        answer = said.next_event()
        assert isinstance(answer, h11.Response)
        got = b''
        while isinstance(piece := said.next_event(), h11.Data):
            got += piece.data

    assert got == body
    assert isinstance(piece, h11.EndOfMessage)


async def test_what_a_site_says_of_its_own_line_or_another_way_to_it_stays_here() -> None:
    async with standing() as gate:
        gate.site.says = (
            b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\nKeep-Alive: 5\r\nAlt-Svc: h3=":443"\r\n'
            b'Set-Cookie: a=b\r\nSet-Cookie: c=d\r\n\r\n'
        )
        answer = await gate.send(get('http://shop.test/'))

    assert answer == b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\nSet-Cookie: a=b\r\nSet-Cookie: c=d\r\n\r\n'


async def test_a_site_with_both_kinds_of_address_is_reached_by_the_older_one() -> None:
    async with standing() as gate:
        await gate.send(get('http://both.test/'))

    assert gate.site.dialled == [(SHOP, 80)]


# What is held back, and the yes.


async def test_a_sending_is_held_back_and_kept_for_the_service() -> None:
    async with standing() as gate:
        plain = await gate.send(post('http://shop.test/in?a=b'))
        secure = await gate.inside('shop.test:443', post('/in'))
        held, used = await gate.orders.held()
        again, _ = await gate.orders.held()

    for answer in (plain, secure):
        assert answer == (
            b'HTTP/1.1 403 \r\nMarcel-Gate: held\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: 9\r\n'
            b'Connection: close\r\n\r\nNot sent.'
        )
    assert held == [
        Sending('POST', 'http://shop.test/in?a=b', FORM, b'who=anna'),
        Sending('POST', 'https://shop.test/in', FORM, b'who=anna'),
    ]
    assert (used, again) == (False, [])
    assert gate.site.dialled == []


@pytest.mark.parametrize('says', ['Upgrade-Insecure-Requests: 1', 'Sec-Fetch-Mode: navigate'])
async def test_a_page_that_would_open_with_a_sending_stays_as_it_is(says: str) -> None:
    async with standing() as gate:
        answer = await gate.send(post('http://shop.test/in', b'a', says))

    assert answer == b'HTTP/1.1 204 \r\nMarcel-Gate: held\r\nConnection: close\r\n\r\n'


@pytest.mark.parametrize(
    ('asked', 'method'),
    [
        (get('http://shop.test/', 'Upgrade: websocket', 'Connection: Upgrade'), 'socket'),
        (get('http://shop.test/', 'X-HTTP-Method-Override: POST'), 'GET'),
        (get('http://shop.test/?_method=put'), 'GET'),
        (get('http://shop.test/', 'Content-Length: 1') + b'x', 'GET'),
        (post('http://shop.test/', b'a', 'X-HTTP-Method-Override: DELETE'), 'POST'),
        (get('http://shop.test/', method='DELETE'), 'DELETE'),
    ],
)
async def test_what_is_more_than_a_read_is_held_and_only_a_method_that_says_so_can_be_asked_about(
    asked: bytes, method: str
) -> None:
    async with standing() as gate:
        await gate.send(asked)
        [held], _ = await gate.orders.held()
        # Not even a yes to it lets it go.
        gate.orders.yes(held)
        await gate.send(asked)

    assert (held.method, held.whole) == (method, method == 'DELETE')
    assert len(gate.site.heard) == (1 if method == 'DELETE' else 0)


async def test_a_socket_to_a_page_that_is_not_secure_is_held_inside_its_tunnel() -> None:
    async with standing() as gate:
        await gate.inside('shop.test:80', get('/live', 'Upgrade: websocket', 'Connection: Upgrade'), secure=False)
        held, _ = await gate.orders.held()

    assert [sending.address for sending in held] == ['http://shop.test/live']
    assert gate.site.dialled == []


async def test_a_yes_lets_one_same_sending_go() -> None:
    async with standing() as gate:
        gate.orders.yes(Sending('POST', 'http://shop.test/in', FORM, b'who=anna'))
        others = (
            post('http://shop.test/in', b'who=bram'),
            post('http://shop.test/in?a'),
            post('http://other.test/in'),
            post('http://shop.test:443/in'),
            post('http://shop.test/in').replace(FORM.encode(), b'text/plain'),
            post('http://shop.test/in').replace(b'POST', b'PUT', 1),
        )
        for other in others:
            assert (await gate.send(other)).startswith(b'HTTP/1.1 403 ')
        held, before = await gate.orders.held()
        went = await gate.send(post('http://shop.test/in', b'who=anna', 'Cookie: a=b'))
        _, used = await gate.orders.held()
        second = await gate.send(post('http://shop.test/in'))
        _, still = await gate.orders.held()

    assert (len(held), before, used, still) == (len(others), False, True, True)
    assert held[3].address == 'http://shop.test:443/in'
    assert went.endswith(b'hello') and second.startswith(b'HTTP/1.1 403 ')
    [heard] = gate.site.heard
    assert (
        heard
        == (
            f'POST /in HTTP/1.1\r\nHost: shop.test\r\nAccept: */*\r\nContent-Type: {FORM}\r\nCookie: a=b\r\n'
            'Connection: close\r\nContent-Length: 8\r\n\r\nwho=anna'
        ).encode()
    )


async def test_what_was_sent_in_pieces_goes_whole_after_a_yes() -> None:
    pieces = get('http://shop.test/', 'Transfer-Encoding: chunked', method='POST') + b'3\r\nabc\r\n2\r\nde\r\n0\r\n\r\n'
    async with standing() as gate:
        await gate.send(pieces)
        [held], _ = await gate.orders.held()
        gate.orders.yes(held)
        await gate.send(pieces)

    assert (held.body, held.kind) == (b'abcde', '')
    assert gate.site.heard[0].endswith(b'Content-Length: 5\r\n\r\nabcde')


async def test_a_large_sending_goes_after_a_yes() -> None:
    large = b'\x01' * 60_000
    async with standing() as gate:
        await gate.send(post('http://shop.test/in', large))
        [held], _ = await gate.orders.held()
        gate.orders.yes(held)
        await gate.orders.held()
        await gate.send(post('http://shop.test/in', large))

    assert gate.site.heard[0].endswith(large)


async def test_a_yes_can_be_taken_back_and_a_new_one_begins_unused() -> None:
    said = Sending('POST', 'http://shop.test/in', FORM, b'who=anna')
    async with standing() as gate:
        gate.orders.yes(said)
        gate.orders.no_more()
        await gate.orders.held()
        assert (await gate.send(post('http://shop.test/in'))).startswith(b'HTTP/1.1 403 ')
        gate.orders.yes(said)
        await gate.orders.held()
        await gate.send(post('http://shop.test/in'))
        # Taking back what was used does not make it unused.
        gate.orders.no_more()
        assert (await gate.orders.held())[1]
        gate.orders.yes(said)
        assert not (await gate.orders.held())[1]


async def test_a_yes_and_what_was_held_are_one_browsers_only() -> None:
    async with standing() as gate:
        others = await Orders.to(gate.socket)
        others.yes(Sending('POST', 'http://shop.test/in', FORM, b'who=anna'))
        await others.held()
        await gate.send(post('http://shop.test/in'))

        assert await others.held() == ([], False)
        assert len((await gate.orders.held())[0]) == 1
        assert others.port != gate.orders.port
        others.close()


@pytest.mark.parametrize(('size', 'whole'), [(64 * 1024, True), (64 * 1024 + 1, False)])
async def test_too_much_to_show_is_held_and_not_kept(size: int, whole: bool) -> None:
    async with standing() as gate:
        with contextlib.suppress(ConnectionError):
            await gate.send(post('http://shop.test/in', b'x' * size))
        [held], _ = await gate.orders.held()

    assert (held.whole, len(held.body)) == (whole, size if whole else 0)
    assert gate.site.heard == []


async def test_only_so_many_are_kept_and_all_are_held() -> None:
    async with standing() as gate:
        for _ in range(42):
            assert (await gate.send(post('http://shop.test/in'))).startswith(b'HTTP/1.1 403 ')
        held, _ = await gate.orders.held()

    assert len(held) == 40


async def test_answers_that_were_not_read_come_with_the_next() -> None:
    async with standing() as gate:
        await gate.send(post('http://shop.test/one'))
        gate.orders.no_more()
        await asyncio.sleep(0.05)
        await gate.send(post('http://shop.test/two'))
        held, _ = await gate.orders.held()

    assert [sending.where for sending in held] == ['POST shop.test/one', 'POST shop.test/two']


async def test_when_a_task_ends_its_door_is_shut_and_its_connections_end() -> None:
    async with standing() as gate:
        reader, writer = await gate.line()
        writer.write(b'GET http://shop.test/ HT')
        await gate.orders.held()
        assert not gate.orders.closed
        gate.orders.close()
        assert gate.orders.closed
        assert await asyncio.wait_for(reader.read(), 5) == b''
        with pytest.raises(OSError):
            await gate.line()
        writer.close()


@pytest.fixture
def folder() -> Generator[Path]:
    """One with a short name: macOS takes no socket at a path of over 103 letters, and that of `tmp_path` can be longer
    (MAR-357)."""
    with tempfile.TemporaryDirectory() as made:
        yield Path(made)


async def test_a_gate_that_says_nothing_is_not_waited_for(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(the_orders, '_BEGINS_WITHIN', 0.1)
    left = asyncio.Event()

    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read()
        left.set()
        writer.close()

    async with await asyncio.start_unix_server(silent, folder / 'a'):
        begins = asyncio.create_task(Orders.to(str(folder / 'a')))
        # It gives up by itself: `wait` ends nothing.
        assert (await asyncio.wait({begins}, timeout=5))[0] == {begins}
        with pytest.raises(TimeoutError):
            await begins
        await asyncio.wait_for(left.wait(), 5)


async def test_a_gate_that_goes_is_noticed(folder: Path) -> None:
    async def goes(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(b'{"port": 1, "key": "k"}\n')
        writer.close()

    async def says_nothing(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.close()

    async with await asyncio.start_unix_server(goes, folder / 'a'):
        orders = await Orders.to(str(folder / 'a'))
        assert (orders.port, orders.key) == (1, 'k')
        with pytest.raises(ConnectionError):
            await orders.held()
        assert orders.closed
        orders.close()
    async with await asyncio.start_unix_server(says_nothing, folder / 'b'):
        with pytest.raises(ConnectionError, match=r'^the gate has gone$'):
            await Orders.to(str(folder / 'b'))


# What is not opened.


@pytest.mark.parametrize(
    ('host', 'why'),
    [
        ('router.test', 'router.test leads to an address that is not on the public internet'),
        # One private address among its addresses is enough.
        ('half.test', 'half.test leads to an address that is not on the public internet'),
        ('mapped.test', 'mapped.test leads to an address that is not on the public internet'),
        ('us.test', "us.test leads to this home's own address"),
        ('six.test', 'six.test has only an IPv6 address, which this browser does not use'),
        ('nowhere.test', 'nowhere.test could not be found'),
    ],
)
async def test_a_name_that_leads_home_or_nowhere_is_refused_in_words(host: str, why: str) -> None:
    async with standing() as gate:
        page = await gate.send(get(f'http://{host}/'))
        secure = await gate.send(tunnel(f'{host}:443'))

    assert gate.site.dialled == []
    for answer in (page, secure):
        assert answer.startswith(b'HTTP/1.1 403 ')
        assert b'\r\nMarcel-Gate: refused\r\n' in answer
        assert answer.endswith(f'\r\n\r\nNot opened: {why}.'.encode())


@pytest.mark.parametrize(
    'host',
    ['127.0.0.1', 'localhost', '10.1.2.3', '172.16.0.1', '192.168.0.1', '169.254.169.254', '2130706433', '[::1]'],
)
async def test_an_address_at_home_is_refused_however_it_is_written(host: str) -> None:
    """With this computer's own look-up, which also reads 2130706433 as 127.0.0.1."""
    async with standing(look_up) as gate:
        page = await gate.send(get(f'http://{host}/'))
        secure = await gate.send(tunnel(f'{host}:443'))

    assert gate.site.dialled == []
    assert page.startswith(b'HTTP/1.1 403 ')
    assert secure.startswith(b'HTTP/1.1 403 ')


@pytest.mark.parametrize(
    'sent',
    [
        get('http://shop.test:22/'),
        get('http://shop.test:8080/'),
        tunnel('shop.test:25'),
        tunnel('shop.test'),
        get('ftp://shop.test/'),
        get('https://shop.test/'),
        get('http://shop.test:port/'),
        get('/only/a/path'),
    ],
)
async def test_only_web_pages_on_their_usual_ports_are_opened(sent: bytes) -> None:
    async with standing() as gate:
        answer = await gate.send(sent)

    assert gate.site.dialled == []
    assert answer.endswith(b'\r\n\r\nNot opened: only web pages are, http and https on their usual ports.')


@pytest.mark.parametrize('inside', [get('http://router.test/'), get('*', method='OPTIONS')])
async def test_a_tunnel_leads_to_its_own_site_only(inside: bytes) -> None:
    async with standing() as gate:
        answer = await gate.inside('shop.test:443', inside)

    assert answer.endswith(b'Not opened: only web pages are, http and https on their usual ports.')
    assert gate.site.dialled == []


@pytest.mark.parametrize('host', ['wrong.test', '8.8.8.8'])
async def test_a_site_whose_certificate_is_another_ones_is_refused(host: str) -> None:
    async with standing() as gate:
        answer = await gate.inside(f'{host}:443', get('/'))

    assert answer.startswith(b'HTTP/1.1 403 ')
    assert answer.endswith(f'Not opened: {host} has no certificate that shows it is that site.'.encode())
    assert gate.site.heard == []


async def test_a_certificate_that_nobody_known_made_is_refused_also_after_a_yes() -> None:
    async with standing(knows_the_site=False) as gate:
        gate.orders.yes(Sending('POST', 'https://shop.test/in', FORM, b'who=anna'))
        await gate.orders.held()
        read = await gate.inside('shop.test:443', get('/'))
        sent = await gate.inside('shop.test:443', post('/in'))

    for answer in (read, sent):
        assert answer.endswith(b'shop.test has no certificate that shows it is that site.')
    assert gate.site.heard == []


@pytest.mark.parametrize(
    'sent', [b'nonsense\r\n\r\n', b'GET http://shop.test/ HTTP/1.1\r\nX: ' + b'x' * 300_000, b'GET http://sh', b'']
)
async def test_what_is_no_request_is_dropped(sent: bytes) -> None:
    async with standing() as gate:
        with contextlib.suppress(ConnectionError):
            assert await gate.send(sent) == b''

    assert gate.site.dialled == []


@pytest.mark.parametrize('port', [80, 443])
async def test_a_site_that_does_not_answer_is_said_to_be_out_of_reach(port: int) -> None:
    async def refuses(address: str, port: int) -> Streams:
        raise ConnectionRefusedError

    async with standing(connect=refuses) as gate:
        answer = await gate.inside(f'shop.test:{port}', get('/'), secure=port == 443)

    assert answer.startswith(b'HTTP/1.1 502 ')
    assert answer.endswith(b'\r\n\r\nshop.test could not be reached.')


async def test_a_site_that_hangs_up_without_a_word_is_said_to_be_out_of_reach() -> None:
    async with standing() as gate:
        gate.site.says = b''
        answer = await gate.send(get('http://shop.test/'))

    assert answer.endswith(b'\r\n\r\nshop.test could not be reached.')


async def hangs(*_: object) -> Any:
    await asyncio.Event().wait()


async def test_nobody_waits_longer_than_a_moment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not for a look-up, not for a site, and not for a browser that does not say what it wants."""
    monkeypatch.setattr(the_gate, '_REACHED_WITHIN', 0.1)
    monkeypatch.setattr(the_gate, '_HEAD_WITHIN', 0.1)
    async with standing(hangs) as gate:
        assert (await gate.send(get('http://shop.test/'))).endswith(b'Not opened: shop.test could not be found.')
        reader, writer = await gate.line()
        writer.write(b'GET http://shop.test/')
        assert await asyncio.wait_for(reader.read(), 5) == b''
        writer.close()
    async with standing(connect=hangs) as gate:
        assert (await gate.send(get('http://shop.test/'))).endswith(b'shop.test could not be reached.')


class ToSite:
    """The gate's way to a site, watched: whether it was closed. `breaks`: the site hangs up on what is sent."""

    def __init__(self, answers: asyncio.StreamReader, *, breaks: bool) -> None:
        self.answers, self.breaks, self.closed = answers, breaks, False

    def write(self, _: bytes) -> None:
        pass

    async def drain(self) -> None:
        self.answers.feed_data(b'HTTP/1.1 200 OK\r\n\r\nbye')
        self.answers.feed_eof()
        if self.breaks:
            raise ConnectionResetError

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize(('breaks', 'says'), [(False, b'bye'), (True, b'shop.test could not be reached.')])
async def test_the_way_to_a_site_is_closed_when_it_said_everything_also_when_it_hung_up(
    breaks: bool, says: bytes
) -> None:
    ways: list[ToSite] = []

    async def dial(*_: object) -> Any:
        ways.append(ToSite(asyncio.StreamReader(), breaks=breaks))
        return ways[0].answers, ways[0]

    async with standing(connect=dial) as gate:
        assert says in await gate.send(get('http://shop.test/'))

    assert [way.closed for way in ways] == [True]


async def test_the_gate_stands_at_the_address_it_is_given_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Not on every network of the computer. Read off its doors: a Mac has no second address of its own to try."""
    doors: list[tuple[str, int]] = []
    opens = asyncio.start_server

    async def seen(*how: Any, **more: Any) -> asyncio.Server:
        door = await opens(*how, **more)
        doors.extend(socket.getsockname()[:2] for socket in door.sockets)
        return door

    monkeypatch.setattr(asyncio, 'start_server', seen)
    async with standing() as gate:
        assert [host for host, port in doors if port == gate.orders.port] == ['127.0.0.1']


async def test_a_service_that_breaks_off_is_said_in_the_log_and_its_door_closes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with standing() as gate:
        service = socket.socket(socket.AF_UNIX)
        await asyncio.to_thread(service.connect, gate.socket)
        port = json.loads(await asyncio.to_thread(service.recv, 1000))['port']
        with caplog.at_level(logging.DEBUG, logger='marcel_kit.gate'):
            # It is gone before the gate can answer, so for the gate this is no ordinary end. Nothing is waited for in
            # between: an answer that is there but not read is an error on Linux only.
            service.sendall(b'{}\n')
            service.close()
            await asyncio.sleep(0.2)
        with pytest.raises(ConnectionRefusedError):
            await asyncio.open_connection('127.0.0.1', port)

    assert [line.message for line in caplog.records] == ['A connection ended early: ConnectionResetError']


async def test_the_log_names_hosts_and_kinds_of_endings_and_nothing_that_was_said(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG):
        async with standing() as gate:
            await gate.send(get('http://router.test/?SECRET', 'Cookie: SECRET'))
            await gate.send(post('http://shop.test/?SECRET', b'SECRET', 'Cookie: SECRET'))
            await gate.send(b'SECRET\r\n\r\n')
            await gate.send(get('http://shop.test/', 'Bad SECRET: SECRET'))
            await gate.send(post('http://shop.test/', b'SECRET')[:-1])

    said = [(line.levelname, line.message) for line in caplog.records if line.name == 'marcel_kit.gate']
    assert said[0] == ('INFO', 'Not opened: router.test leads to an address that is not on the public internet')
    assert said[1:] == [('DEBUG', 'A connection ended early: RemoteProtocolError')] * 3
    assert 'SECRET' not in caplog.text + ''.join(repr(vars(line)) for line in caplog.records)


def test_the_gate_checks_a_sites_certificate_as_a_browser_would() -> None:
    checks = the_gate.sites_own()

    assert checks.check_hostname and checks.verify_mode is ssl.CERT_REQUIRED


def test_the_gates_key_is_a_new_one_each_time_and_leaves_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))

    assert Key().fingerprint != Key().fingerprint
    assert list(tmp_path.iterdir()) == []


# The home's own public address.


class Asked:
    """Who is asked for the home's address: the answers given, one after the other."""

    def __init__(self, *answers: str | Exception) -> None:
        self.answers = list(answers)
        self.times = 0

    async def __call__(self) -> str:
        self.times += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


async def test_while_the_homes_address_is_not_known_nothing_is_opened(caplog: pytest.LogCaptureFixture) -> None:
    async with standing(home=Home(ask=Asked(OSError('offline'), HOME))) as gate:
        refused = await gate.send(get('http://shop.test/'))
        dialled = list(gate.site.dialled)
        # Asked again at the next page.
        opened = await gate.send(get('http://shop.test/'))

    assert refused.endswith(b"\r\n\r\nNot opened: this home's own address is not known yet, so nothing is opened.")
    assert dialled == []
    assert opened.endswith(b'hello')
    [warned] = [line for line in caplog.records if line.levelname == 'WARNING']
    assert warned.message == "The home's own address could not be found"
    assert warned.exc_info and str(warned.exc_info[1]) == 'offline'


async def test_an_answer_that_is_no_address_is_not_taken_for_one() -> None:
    with pytest.raises(HomeNotKnownError):
        await Home(ask=Asked('<html>')).addresses()


async def test_the_homes_address_is_asked_again_after_ten_minutes_and_old_ones_stay_refused() -> None:
    now = [5000.0]
    asked = Asked(f'{HOME}\n', '81.0.0.1', OSError('offline'))
    home = Home(ask=asked, now=lambda: now[0])

    assert await home.addresses() == {HOME}
    now[0] = 5599
    assert (await home.addresses(), asked.times) == ({HOME}, 1)
    now[0] = 5600
    assert (await home.addresses(), asked.times) == ({HOME, '81.0.0.1'}, 2)
    # Not answered this time: what is known holds.
    now[0] = 6200
    assert (await home.addresses(), asked.times) == ({HOME, '81.0.0.1'}, 3)


async def test_a_family_that_names_its_home_asks_nobody_outside() -> None:
    asked = Asked()
    home = Home(['us.test', '5.6.7.8'], ask=asked, look_up=names)

    assert await home.addresses() == {HOME, '5.6.7.8'}
    assert asked.times == 0


async def test_a_name_of_the_home_that_cannot_be_found_leaves_it_unknown() -> None:
    with pytest.raises(HomeNotKnownError):
        await Home(['nowhere.test'], look_up=names).addresses()


async def test_the_homes_address_is_asked_of_one_checker_and_a_little_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, float]] = []

    def opened(url: str, timeout: float) -> io.BytesIO:
        asked.append((url, timeout))
        return io.BytesIO(b'8' * 1000)

    monkeypatch.setattr(the_gate.urllib.request, 'urlopen', opened)

    assert await ask_outside() == '8' * 100
    assert asked == [('https://checkip.amazonaws.com', 15.0)]


async def test_a_name_is_looked_up_itself_and_each_address_is_given_once() -> None:
    assert await look_up('8.8.8.8') == ['8.8.8.8']


@pytest.mark.parametrize('orders', ['/else/where', '', None])
@pytest.mark.parametrize(('setting', 'named'), [(' us.test, 5.6.7.8 ,', ['us.test', '5.6.7.8']), ('', []), (None, [])])
def test_the_program_reads_the_familys_settings(
    setting: str | None,
    named: list[str],
    orders: str | None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    if setting is None:
        monkeypatch.delenv('MARCEL_KIT_HOME', raising=False)
    else:
        monkeypatch.setenv('MARCEL_KIT_HOME', setting)
    if orders is None:
        monkeypatch.delenv('MARCEL_KIT_GATE_ORDERS', raising=False)
    else:
        monkeypatch.setenv('MARCEL_KIT_GATE_ORDERS', orders)
    logs: list[dict[str, object]] = []
    monkeypatch.setattr(the_gate.logging, 'basicConfig', lambda **how: logs.append(how))
    served: list[tuple[list[str], str, str]] = []

    class Stands:
        async def __aenter__(self) -> 'Stands':
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

        async def serve_forever(self) -> None:
            raise KeyboardInterrupt

    class Stops(Gate):
        async def serve(self, orders: str, host: str) -> Any:
            served.append((list(self.home.named), orders, host))
            return Stands()

    monkeypatch.setattr(the_gate, 'Gate', Stops)
    with caplog.at_level(logging.INFO), pytest.raises(KeyboardInterrupt):
        the_gate.main()

    assert served == [(named, orders or '/gate/orders', '0.0.0.0')]
    assert logs == [{'level': logging.INFO, 'format': '%(levelname)s %(name)s: %(message)s'}]
    assert f'The gate stands, and takes orders at {orders or "/gate/orders"}' in caplog.messages
