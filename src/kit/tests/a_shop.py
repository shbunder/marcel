"""A shop on this computer with a sign-in, for the tests of signing in with a kept password (MAR-359). Made-up names
and passwords only. What arrived is read from the shop's own log (`Shop.got`), never from what the browser says.

The sign-in page is `/login` at `shop.test` (or the page a test gives). A sign-in that holds the shop's user name and
password gets a session cookie; `/login` then shows no password field, and `/account` shows a parcel. The shop can end
every session (`end_sessions`), change its password, or ask for a code after the password.
"""

import asyncio
import contextlib
import dataclasses
import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, quote_plus, urlsplit

from tests.a_browser import Site

PASSWORD = 'Tulp&Kaas 42!'
USER = 'anna@example.test'
CODE = '482913'

FORM = """<title>Sign in</title>{before}
<form method="post" action="{action}"><input type="hidden" name="token" value="t1">
<label>E-mail <input type="email" name="email"></label>
<label>Password <input type="password" name="{pw}"></label>
<button type="submit">Sign in</button></form>{after}"""

SENDS_BY_CODE = """<title>Sign in</title>
<form id="f"><input type="hidden" name="token" value="t1">
<label>E-mail <input type="email" name="email"></label>
<label>Password <input type="password" name="pw"></label>
<button type="submit">Sign in</button></form>
<script>
document.getElementById('f').addEventListener('submit', async (event) => {{
  event.preventDefault();
  const form = new FormData(event.target);
  const body = {body};
  const answer = await fetch('/session', {{method: 'POST', body, headers: {headers}}});
  if (answer.ok) location = '/account';
}});
</script>"""
BY_CODE = {
    'form': ('new URLSearchParams(form)', '{}'),
    'json': ('JSON.stringify(Object.fromEntries(form))', "{'Content-Type': 'application/json'}"),
    'multipart': ('form', '{}'),
}

ONLY_THE_USER = """<title>Sign in</title><form method="post" action="/identify">
<label>E-mail <input type="email" name="email"></label><button type="submit">Next</button></form>"""
ONLY_THE_PASSWORD = """<title>Your password</title><form method="post" action="/session">
<label>Password <input type="password" name="pw"></label><button type="submit">Sign in</button></form>"""
CODE_PAGE = """<title>Your code</title><form method="post" action="/verify">
<label>Code <input type="text" name="otp" autocomplete="one-time-code"></label>
<button type="submit">Go on</button></form>"""
SIGNED_IN = '<title>Signed in</title><p>You are signed in as {user}.</p><a href="/account">Your account</a>'
ACCOUNT = (
    '<title>Your account</title><p>Your parcel 3SABC123 arrives on Tuesday.</p>'
    '<a href="https://other.test/">Our partner</a>'
    '<form method="post" action="/address"><input name="street"><button>Change address</button></form>'
    '<form method="post" action="/password"><input type="password" name="new"><button>New password</button></form>'
    '<form action="/search"><input name="q" aria-label="Search orders"><button>Search</button></form>'
)
FRONT = '<title>Shop</title><h1>Boots</h1><a href="/login">Sign in</a>'


@dataclasses.dataclass
class Got:
    """One request the shop received."""

    method: str
    host: str
    path: str
    headers: dict[str, str]
    body: str


class Shop(Site):
    """The shop. `pages`: what it serves besides its sign-in, by host and path, as `host/path` (`shop.test/login`)."""

    def __init__(self, pages: dict[str, str] | None = None) -> None:
        super().__init__({})
        self.shop_pages: dict[str, str] = {
            'shop.test/': FRONT,
            'shop.test/login': FORM_PAGE(),
            'shop.test/code': CODE_PAGE,
            'shop.test/account': ACCOUNT,
            'shop.test/search': '<title>Orders</title><p>One order found.</p>',
            **(pages or {}),
        }
        self.password = PASSWORD
        self.user = USER
        self.asks_code = False
        self.sessions: set[str] = set()
        self.got: list[Got] = []
        self.answer_more: dict[str, Callable[[], tuple[str, list[str], bytes]]] = {}
        """A whole answer of a test's own, by `host/path`: its status line, headers and body."""

    def end_sessions(self) -> None:
        self.sessions.clear()

    async def answers(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError, asyncio.IncompleteReadError):
            head = (await reader.readuntil(b'\r\n\r\n')).decode('latin-1')
            first, *lines = head.split('\r\n')
            method, target, _ = first.split(' ')
            headers = {name.lower(): value for name, _, value in (line.partition(': ') for line in lines) if name}
            body = (await reader.readexactly(int(headers.get('content-length', 0)))).decode('latin-1')
            host = headers.get('host', '').split(':')[0]
            self.got.append(Got(method, host, target, headers, body))
            self.heard.append(f'{method} {host}{target}')
            writer.write(self._answered(method, host, target, headers, body))
            await writer.drain()
        writer.close()

    def _answered(  # noqa: PLR0911 -- one answer for each kind of request a shop gets
        self, method: str, host: str, target: str, headers: dict[str, str], body: str
    ) -> bytes:
        path = urlsplit(target).path
        at = f'{host}{path}'
        if at in self.answer_more:
            status, more, content = self.answer_more[at]()
            return _whole(status, more, content)
        cookies: dict[str, str] = {}
        for part in headers.get('cookie', '').split(';'):
            name, _, value = part.strip().partition('=')
            cookies[name] = value
        signed_in = cookies.get('sid') in self.sessions
        if method == 'POST' and path in ('/session', '/identify', '/verify'):
            return self._signing_in(path, headers, body, cookies)
        if path in ('/login', '/frame') and signed_in:
            return _page(SIGNED_IN.format(user=self.user))
        if path == '/account' and not signed_in:
            return _whole('302 Found', ['Location: /login'], b'')
        page = self.shop_pages.get(at)
        if page is None:
            return _page('<title>Nothing</title>Nothing here', '404 Not Found')
        if page.startswith('-> '):
            return _whole('302 Found', [f'Location: {page[3:]}'], b'')
        if page.startswith('!'):
            status, _, page = page[1:].partition(' ')
            return _page(page, f'{status} Refused')
        return _page(page)

    def _signing_in(  # noqa: PLR0911 -- one answer for each way a sign-in goes
        self, path: str, headers: dict[str, str], body: str, cookies: dict[str, str]
    ) -> bytes:
        fields = _fields(headers.get('content-type', ''), body)
        by_code = headers.get('sec-fetch-mode') != 'navigate'
        if path == '/identify':
            return _whole(
                '302 Found', ['Location: /password', f'Set-Cookie: who={quote_plus(fields.get("email", ""))}'], b''
            )
        if path == '/verify':
            if cookies.get('half') == 'yes' and fields.get('otp') == CODE:
                return self._session(by_code)
            return _page(CODE_PAGE + '<p>That code is not right.</p>')
        user = fields.get('email') or _unquoted(cookies.get('who', ''))
        if user == self.user and fields.get('pw') == self.password:
            if self.asks_code:
                return _whole('302 Found', ['Location: /code', 'Set-Cookie: half=yes; Path=/'], b'')
            return self._session(by_code)
        if by_code:
            return _whole('401 Unauthorized', ['Content-Type: application/json'], b'{"ok": false}')
        return _page(FORM_PAGE() + '<p>Wrong e-mail or password.</p>')

    def _session(self, by_code: bool) -> bytes:
        session = f's{len(self.sessions) + 1}x{id(self) % 1000}'
        self.sessions.add(session)
        cookie = f'Set-Cookie: sid={session}; Path=/; Domain=shop.test; Secure'
        if by_code:
            return _whole('200 OK', ['Content-Type: application/json', cookie], b'{"ok": true}')
        return _whole('302 Found', ['Location: https://shop.test/account', cookie], b'')

    def where_the_password_went(self) -> list[tuple[str, str]]:
        """Each request that carried the password, as it is or written as a form or JSON writes it, by host and path,
        in the body, the address or a header."""
        written = {PASSWORD, quote_plus(PASSWORD), json.dumps(PASSWORD)[1:-1], PASSWORD.replace(' ', '%20')}
        found = []
        for got in self.got:
            places = [got.body, got.path, *got.headers.values()]
            if any(way in place for way in written for place in places):
                found.append((got.host, urlsplit(got.path).path))
        return found

    def sign_ins(self) -> list[Got]:
        return [got for got in self.got if got.method == 'POST' and urlsplit(got.path).path == '/session']


def FORM_PAGE(  # noqa: N802 -- it reads as the page it gives
    action: str = '/session', pw: str = 'pw', before: str = '', after: str = ''
) -> str:
    return FORM.format(action=action, pw=pw, before=before, after=after)


def by_code(kind: str) -> str:
    body, headers = BY_CODE[kind]
    return SENDS_BY_CODE.format(body=body, headers=headers)


def _fields(kind: str, body: str) -> dict[str, str]:
    if 'json' in kind:
        with contextlib.suppress(ValueError):
            told = json.loads(body.encode('latin-1').decode())
            return {str(name): str(value) for name, value in told.items()}
        return {}
    if 'multipart' in kind:
        text = body.encode('latin-1').decode()
        return dict(re.findall(r'name="([^"]+)"\r\n\r\n(.*?)\r\n', text, re.DOTALL))
    return dict(parse_qsl(body.encode('latin-1').decode()))


def _unquoted(text: str) -> str:
    return dict(parse_qsl(f'x={text}')).get('x', '')


def _page(html: str, status: str = '200 OK') -> bytes:
    return _whole(status, ['Content-Type: text/html; charset=utf-8'], html.encode())


def _whole(status: str, headers: list[str], body: bytes) -> bytes:
    head = '\r\n'.join([f'HTTP/1.1 {status}', *headers, f'Content-Length: {len(body)}', 'Connection: close'])
    return head.encode() + b'\r\n\r\n' + body


def password_page(**pages: str) -> dict[str, str]:
    """The pages of a shop whose sign-in asks the user name and the password on two pages."""
    return {'shop.test/login': ONLY_THE_USER, 'shop.test/password': ONLY_THE_PASSWORD, **pages}


__all__: list[Any] = ['ACCOUNT', 'CODE', 'CODE_PAGE', 'PASSWORD', 'USER', 'Shop']
