"""The gate: the browser's only way out. It opens public web addresses, and nothing at home."""

import asyncio
import contextlib
import io
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from typing import Any

import pytest

from marcel_kit import gate as the_gate
from marcel_kit.gate import Gate, Home, HomeNotKnownError, ask_outside, look_up, not_public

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
}


@pytest.mark.parametrize(
    'address',
    [
        '127.0.0.1',
        '127.8.8.8',
        '::1',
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


class Site:
    """A web server at home that stands in for the shop on the internet. Keeps what it was sent."""

    def __init__(self) -> None:
        self.heard: list[bytes] = []
        self.dialled: list[tuple[str, int]] = []
        self.port = 0

    async def answers(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError, asyncio.IncompleteReadError):
            head = await reader.readuntil(b'\r\n\r\n')
            length = next(
                (int(line[16:]) for line in head.lower().split(b'\r\n') if line[:15] == b'content-length:'), 0
            )
            self.heard.append(head + await reader.readexactly(length))
            writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nhello')
            await writer.drain()
        writer.close()

    async def dial(self, address: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """The last hop, to here instead of to the internet: what address the gate chose is kept."""
        self.dialled.append((address, port))
        return await asyncio.open_connection('127.0.0.1', self.port)


async def names(host: str) -> Sequence[str]:
    if host == 'nowhere.test':
        raise OSError('no such name')
    return NAMES.get(host, [host])


async def its_own_address() -> str:
    return HOME


@contextlib.asynccontextmanager
async def standing(
    look_up: Callable[[str], Awaitable[Sequence[str]]] = names, home: Home | None = None
) -> AsyncGenerator[tuple[Site, Callable[[bytes], Awaitable[bytes]]]]:
    """A gate with a site behind it, and a way to send it bytes and read the whole answer."""
    site = Site()
    async with await asyncio.start_server(site.answers, '127.0.0.1', 0) as served:
        site.port = served.sockets[0].getsockname()[1]
        gate = Gate(home or Home(ask=its_own_address), look_up=look_up, connect=site.dial)
        async with await gate.serve('127.0.0.1', 0) as listening:
            port = listening.sockets[0].getsockname()[1]

            async def send(sent: bytes) -> bytes:
                reader, writer = await asyncio.open_connection('127.0.0.1', port)
                writer.write(sent)
                answer = await asyncio.wait_for(reader.read(), 20)
                writer.close()
                return answer

            yield site, send


def get(url: str) -> bytes:
    return f'GET {url} HTTP/1.1\r\nHost: x\r\nProxy-Connection: keep-alive\r\nAccept: */*\r\n\r\n'.encode()


def tunnel(to: str) -> bytes:
    return f'CONNECT {to} HTTP/1.1\r\nHost: {to}\r\n\r\n'.encode()


async def test_a_public_page_is_fetched_from_the_address_that_was_checked() -> None:
    async with standing() as (site, send):
        answer = await send(get('http://shop.test/a?b=c'))

    assert answer.startswith(b'HTTP/1.1 200 OK')
    assert answer.endswith(b'hello')
    assert site.dialled == [(SHOP, 80)]
    # Sent as a web server expects it, for one request, and nothing of the gate in it.
    assert site.heard == [b'GET /a?b=c HTTP/1.1\r\nHost: x\r\nAccept: */*\r\nConnection: close\r\n\r\n']


async def test_what_a_page_sends_goes_along_whole() -> None:
    body = b'x' * 200_000
    async with standing() as (site, send):
        await send(b'POST http://shop.test HTTP/1.1\r\nHost: x\r\nContent-Length: 200000\r\n\r\n' + body)

    [heard] = site.heard
    assert heard.startswith(b'POST / HTTP/1.1\r\n')
    assert heard.endswith(b'\r\n\r\n' + body)


async def test_a_secure_page_gets_a_tunnel_to_the_address_that_was_checked() -> None:
    async with standing() as (site, send):
        answer = await send(tunnel('shop.test:443') + b'GET / HTTP/1.1\r\n\r\n')

    assert answer.startswith(b'HTTP/1.1 200 Connection established\r\n\r\nHTTP/1.1 200 OK')
    assert site.dialled == [(SHOP, 443)]
    assert site.heard == [b'GET / HTTP/1.1\r\n\r\n']


async def test_a_site_with_both_kinds_of_address_is_reached_by_the_older_one() -> None:
    async with standing() as (site, send):
        await send(get('http://both.test/'))

    assert site.dialled == [(SHOP, 80)]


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
    async with standing() as (site, send):
        page = await send(get(f'http://{host}/'))
        secure = await send(tunnel(f'{host}:443'))

    assert site.dialled == []
    for answer in (page, secure):
        assert answer.startswith(b'HTTP/1.1 403 Forbidden\r\n')
        assert b'\r\nMarcel-Gate: refused\r\n' in answer
        assert answer.endswith(f'\r\n\r\nNot opened: {why}.'.encode())


@pytest.mark.parametrize(
    'host',
    ['127.0.0.1', 'localhost', '10.1.2.3', '172.16.0.1', '192.168.0.1', '169.254.169.254', '2130706433', '[::1]'],
)
async def test_an_address_at_home_is_refused_however_it_is_written(host: str) -> None:
    """With this computer's own look-up, which also reads 2130706433 as 127.0.0.1."""
    async with standing(look_up) as (site, send):
        page = await send(get(f'http://{host}/'))
        secure = await send(tunnel(f'{host}:443'))

    assert site.dialled == []
    assert page.startswith(b'HTTP/1.1 403 Forbidden\r\n')
    assert secure.startswith(b'HTTP/1.1 403 Forbidden\r\n')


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
        b'nonsense\r\n\r\n',
    ],
)
async def test_only_web_pages_on_their_usual_ports_are_opened(sent: bytes) -> None:
    async with standing() as (site, send):
        answer = await send(sent)

    assert site.dialled == []
    assert answer.endswith(b'\r\n\r\nNot opened: only web pages are, http and https on their usual ports.')


async def test_a_request_whose_head_never_ends_is_dropped() -> None:
    async with standing() as (site, send):
        assert await send(b'GET http://shop.test/ HTTP/1.1\r\nX: ' + b'x' * 300_000) == b''

    assert site.dialled == []


async def test_a_site_that_does_not_answer_is_said_to_be_out_of_reach() -> None:
    async def refuses(address: str, port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        raise ConnectionRefusedError

    async with await Gate(Home(ask=its_own_address), look_up=names, connect=refuses).serve('127.0.0.1', 0) as gate:
        reader, writer = await asyncio.open_connection(*gate.sockets[0].getsockname())
        writer.write(get('http://shop.test/'))
        answer = await reader.read()
        writer.close()

    assert answer.startswith(b'HTTP/1.1 502 Bad Gateway\r\n')
    assert answer.endswith(b'\r\n\r\nshop.test could not be reached.')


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


async def test_while_the_homes_address_is_not_known_nothing_is_opened() -> None:
    async with standing(home=Home(ask=Asked(OSError('offline'), HOME))) as (site, send):
        refused = await send(get('http://shop.test/'))
        dialled = list(site.dialled)
        # Asked again at the next page.
        opened = await send(get('http://shop.test/'))

    assert refused.endswith(b"\r\n\r\nNot opened: this home's own address is not known yet, so nothing is opened.")
    assert dialled == []
    assert opened.endswith(b'hello')


async def test_an_answer_that_is_no_address_is_not_taken_for_one() -> None:
    with pytest.raises(HomeNotKnownError):
        await Home(ask=Asked('<html>')).addresses()


async def test_the_homes_address_is_asked_again_after_ten_minutes_and_old_ones_stay_refused() -> None:
    now = [0.0]
    asked = Asked(f'{HOME}\n', '81.0.0.1', OSError('offline'))
    home = Home(ask=asked, now=lambda: now[0])

    assert await home.addresses() == {HOME}
    now[0] = 599
    assert (await home.addresses(), asked.times) == ({HOME}, 1)
    now[0] = 600
    assert (await home.addresses(), asked.times) == ({HOME, '81.0.0.1'}, 2)
    # Not answered this time: what is known holds.
    now[0] = 1200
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


@pytest.mark.parametrize(('setting', 'named'), [(' us.test, 5.6.7.8 ,', ['us.test', '5.6.7.8']), ('', []), (None, [])])
def test_the_program_reads_the_familys_setting(
    setting: str | None, named: list[str], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    if setting is None:
        monkeypatch.delenv('MARCEL_KIT_HOME', raising=False)
    else:
        monkeypatch.setenv('MARCEL_KIT_HOME', setting)
    logs: list[dict[str, object]] = []
    monkeypatch.setattr(the_gate.logging, 'basicConfig', lambda **how: logs.append(how))
    served: list[tuple[list[str], str, int]] = []

    class Standing:
        async def __aenter__(self) -> 'Standing':
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

        async def serve_forever(self) -> None:
            raise KeyboardInterrupt

    class Stops(Gate):
        async def serve(self, host: str, port: int) -> Any:
            served.append((list(self.home.named), host, port))
            return Standing()

    monkeypatch.setattr(the_gate, 'Gate', Stops)
    with caplog.at_level(logging.INFO), pytest.raises(KeyboardInterrupt):
        the_gate.main()

    assert served == [(named, '0.0.0.0', 3128)]
    assert logs == [{'level': logging.INFO, 'format': '%(levelname)s %(name)s: %(message)s'}]
    assert 'The gate stands at port 3128' in caplog.messages
