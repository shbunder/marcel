"""Where a kept password may go, and where it may never be seen (MAR-359, ADR-031 point 1).

The family's browser never holds a kept password. Code types a **stand-in** in the password field: a random text, new
for each sign-in. The gate (gate.py) knows the password, and puts it in where the stand-in is, once, only in a sending
that is just as the one learned when the member added the site:

- to the learned address (without what stands after a question mark), by the learned method, in the learned kind of
  content, with exactly the learned field names, no more;
- with the stand-in as the whole value of the learned password field, and nowhere else: not in another field, not as
  part of a value, not twice, not in the address, a header or a cookie;
- with the kept user name as the whole value of the learned user name field.

A sending that breaks one of these is refused, and the password is not put in. What is held here is read from the
sending as `Sending.fields` reads it for a person, and that reader refuses what another reader could read otherwise.

**What the site sends back** is searched for the password while a task holds one: first taken apart (unpacked from
gzip, deflate, brotli or zstd, read in its stated character set and in the usual others, UTF-16 too), then searched as
it stands and as each usual way of writing it would show it (HTML names and number codes, the escapes of JSON and
scripts, those of an address, and base64). An answer that cannot be taken apart is treated as one that shows it.
Not caught: a password drawn in a picture, reversed, split over two tags or put together by the page's own script.

Nothing here logs, and no `repr` holds a secret.
"""

import base64
import dataclasses
import gzip
import html
import json
import re
import secrets
import string
import zlib
from collections.abc import Iterable, Mapping, Sequence
from typing import Any
from urllib.parse import quote_plus, unquote, unquote_plus, urlsplit

import brotli
import zstandard

from marcel_kit.sending import FORM, Sending

LARGEST_ANSWER = 20 * 1024 * 1024
"""The most of an answer that is taken apart and searched. A larger one is not passed on while a password is held."""
_STAND_IN_LENGTH = 24
_LETTERS = string.ascii_letters + string.digits
_IN_PARTS = 'multipart/form-data'
_NOT_SEARCHED = ('image/', 'font/', 'video/', 'audio/')
"""What a page shows that is no text: the AI does not read it."""
_CHARSET = re.compile(r';\s*charset="?([^";\s]*)', re.IGNORECASE)
_JS_ESCAPE = re.compile(r'\\(u\{[0-9a-fA-F]{1,6}\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|[0-7]{1,3}|.)', re.DOTALL)
_SIMPLE = {'n': '\n', 'r': '\r', 't': '\t', 'b': '\b', 'f': '\f', 'v': '\v', '0': '\0'}
_WAYS_DEEP = 2
"""How many ways of writing, one inside the other, are undone: a script in a page writes `&amp;#104;` too."""

SHORTEST = 8
MUCH_USED = frozenset(
    {
        '12345678',
        '123456789',
        '1234567890',
        '11111111',
        '00000000',
        '87654321',
        '12341234',
        '11223344',
        'password',
        'password1',
        'password12',
        'password123',
        'passw0rd',
        'wachtwoord',
        'wachtwoord1',
        'qwertyui',
        'qwerty123',
        'qwertyuiop',
        'azertyui',
        'azerty123',
        'azertyuiop',
        'iloveyou',
        'sunshine',
        'princess',
        'football',
        'baseball',
        'welcome1',
        'welkom01',
        'welkom123',
        'abc12345',
        'abcd1234',
        'letmein1',
        'trustno1',
        'superman',
        'starwars',
        'whatever',
        'computer',
        'michelle',
        'jennifer',
        'zaq12wsx',
        '1q2w3e4r',
        '1qaz2wsx',
        'aa123456',
        'admin123',
        'changeme',
        'monkey123',
        'dragon123',
    }
)
"""The most used passwords of eight signs or more, in lists that were leaked. A guess with these comes first."""


def stand_in() -> str:
    """A random text that stands for the password in the browser: only letters and digits, so it is written the same
    way in a form, JSON, a part of a form and an address."""
    return ''.join(secrets.choice(_LETTERS) for _ in range(_STAND_IN_LENGTH))


def too_weak(password: str) -> bool:
    """Whether a password is not taken: shorter than eight signs, much used, or with a sign that ends a line."""
    return len(password) < SHORTEST or password.casefold() in MUCH_USED or bool(re.search(r'[\r\n\0]', password))


def kind_of(sending: Sending) -> str:
    """The kind of its content, without what follows the semicolon: `application/x-www-form-urlencoded`."""
    return sending.kind.partition(';')[0].strip().lower()


def where(address: str) -> str:
    """The scheme, host, port and path of an address: what a sending is learned and compared by."""
    url = urlsplit(address)
    port = f':{url.port}' if url.port else ''
    return f'{url.scheme}://{url.hostname}{port}{url.path or "/"}'


@dataclasses.dataclass(frozen=True)
class Seen:
    """What a sending holds of the secrets it was searched for. `holds`: by each secret's name, the field that holds it
    as its whole value. `stray`: a secret stands somewhere else besides, or in two fields. `readable`: whether its
    content could be read at all; one that cannot holds nothing that may go."""

    method: str
    where: str
    kind: str
    names: tuple[str, ...]
    holds: Mapping[str, str]
    stray: bool
    readable: bool

    @property
    def carries(self) -> bool:
        """Whether it carries a secret, where it may or where it may not."""
        return bool(self.holds) or self.stray

    def told(self) -> dict[str, Any]:
        return {**dataclasses.asdict(self), 'names': list(self.names), 'holds': dict(self.holds)}

    @classmethod
    def heard(cls, told: Mapping[str, Any]) -> 'Seen':
        found: dict[str, Any] = {**told, 'names': tuple(told['names']), 'holds': dict(told['holds'])}
        return cls(**found)


def seen(sending: Sending, headers: Mapping[str, str], secrets_in: Mapping[str, str]) -> Seen:
    """What this sending holds of each secret, by name (`user`, `stand_in`, `code`). The user name is no secret here:
    many sites show it on every page, so only its field is looked for, and not where else it stands."""
    fields = sending.fields() if sending.whole else None
    names = tuple(name for name, _ in fields or [])
    holds: dict[str, str] = {}
    stray = False
    for name, secret in secrets_in.items():
        if not secret:
            continue
        found = [field for field, value in fields or [] if value == secret]
        if len(found) == 1:
            holds[name] = found[0]
        if name != 'user':
            stray = stray or _stray(sending, headers, secret, fields or [], len(found))
    return Seen(
        sending.method, where(sending.address), kind_of(sending), names, holds, stray, readable=fields is not None
    )


def _stray(
    sending: Sending, headers: Mapping[str, str], secret: str, fields: Sequence[tuple[str, str]], whole: int
) -> bool:
    """Whether a secret stands anywhere but as the whole value of one field."""
    if whole > 1 or secret in unquote(sending.address):
        return True
    if any(secret in unquote(value) for value in headers.values()):
        return True
    if any(secret in name or (secret in value and value != secret) for name, value in fields):
        return True
    # Each reader of the content sees it as often: a page cannot hide one more from the reader here.
    return sending.body.count(secret.encode()) != whole


@dataclasses.dataclass(frozen=True)
class Learned:
    """One sending of a site's sign-in, as set-up learned it. `step`: what it carries, `user`, `password` or `code`.
    `field`: the field that holds that. `user_field`: the field with the user name besides, in a password's sending."""

    step: str
    method: str
    where: str
    kind: str
    names: tuple[str, ...]
    field: str
    user_field: str | None = None

    @property
    def host(self) -> str:
        return urlsplit(self.where).hostname or ''

    def fits(self, found: Seen) -> bool:
        """Whether a sending is just as this one was learned, with its secret where it belongs and nowhere else."""
        secret = {'user': 'user', 'password': 'stand_in', 'code': 'code'}[self.step]
        return (
            found.readable
            and not found.stray
            and (found.method, found.where, found.kind) == (self.method, self.where, self.kind)
            and len(set(found.names)) == len(found.names)
            and sorted(found.names) == sorted(self.names)
            and found.holds.get(secret) == self.field
            and (self.user_field is None or found.holds.get('user') == self.user_field)
            and all(name == secret or name == 'user' for name in found.holds)
        )

    def told(self) -> dict[str, Any]:
        return {**dataclasses.asdict(self), 'names': list(self.names)}

    @classmethod
    def heard(cls, told: Mapping[str, Any]) -> 'Learned':
        learned: dict[str, Any] = {**told, 'names': tuple(told['names'])}
        return cls(**learned)


def put_in(sending: Sending, stand_in_was: str, password: str) -> bytes:
    """Its content with the password where the stand-in is, written as its kind writes a value. It stands there once:
    `seen` made sure of that."""
    kind = kind_of(sending)
    fields = sending.fields() or []
    if kind == FORM:
        written = quote_plus(password)
    elif kind == _IN_PARTS or [name for name, _ in fields] == ['']:
        written = password
    else:
        written = json.dumps(password)[1:-1]
    return sending.body.replace(stand_in_was.encode(), written.encode(), 1)


class Unreadable(Exception):  # noqa: N818 -- it reads as what an answer is
    """An answer that cannot be taken apart: an unknown or broken packing, an unknown character set, or too large."""


def unpacked(body: bytes, packings: str) -> bytes:
    """The content of an answer, unpacked as its `Content-Encoding` says, the last packing first."""
    for packing in reversed([way.strip().lower() for way in packings.split(',') if way.strip()]):
        body = _unpack(body, packing)
        if len(body) > LARGEST_ANSWER:
            raise Unreadable
    return body


def _unpack(body: bytes, packing: str) -> bytes:
    try:
        match packing:
            case 'identity':
                return body
            case 'gzip' | 'x-gzip':
                return gzip.decompress(body)
            case 'deflate':
                return _inflated(body)
            case 'br':
                return brotli.decompress(body)
            case 'zstd':
                return zstandard.ZstdDecompressor().decompressobj().decompress(body)
    except (OSError, EOFError, zlib.error, brotli.error, zstandard.ZstdError):
        raise Unreadable from None
    raise Unreadable


def _inflated(body: bytes) -> bytes:
    """Deflate as servers send it: with zlib's frame, as the standard says, or without, as some do."""
    try:
        return zlib.decompress(body)
    except zlib.error:
        return zlib.decompress(body, -zlib.MAX_WBITS)


def searched(kind: str) -> bool:
    """Whether an answer of this kind is searched: a picture, a font or a video is not."""
    return not kind.strip().lower().startswith(_NOT_SEARCHED)


def texts(body: bytes, kind: str) -> list[str]:
    """The answer as text, as each reader may read it: its stated character set, and the usual others."""
    stated = _CHARSET.search(kind)
    read: list[str] = []
    if stated:
        try:
            read.append(body.decode(stated[1], 'replace'))
        except LookupError:
            raise Unreadable from None
    read += [body.decode(letters, 'replace') for letters in ('utf-8', 'cp1252', 'utf-16-le', 'utf-16-be')]
    read += [body[1:].decode(letters, 'replace') for letters in ('utf-16-le', 'utf-16-be')]
    return read


def shows(found_in: Iterable[str], password: str) -> bool:
    """Whether any of these texts holds the password, as it is or in a usual way of writing it."""
    needles = [password, *_in_base64(password)]
    return any(needle in variant for text in found_in for variant in _variants(text) for needle in needles)


def _variants(text: str) -> set[str]:
    found = {text}
    for _ in range(_WAYS_DEEP):
        found |= {undo(variant) for variant in found for undo in (html.unescape, _unescaped, unquote, unquote_plus)}
    return found


def _unescaped(text: str) -> str:
    """A text as a script or JSON reads its escapes: `\\u0068`, `\\x68`, `\\150`, `\\/`."""

    def one(found: re.Match[str]) -> str:
        said = found[1]
        if said.startswith('u{'):
            return _sign(int(said[2:-1], 16))
        if said[0] in 'ux' and len(said) > 1:
            return _sign(int(said[1:], 16))
        if said.isdigit() and len(said) > 1:
            return _sign(int(said, 8))
        return _SIMPLE.get(said, said)

    return _JS_ESCAPE.sub(one, text)


def _sign(number: int) -> str:
    try:
        return chr(number)
    except (ValueError, OverflowError):
        return ''


def _in_base64(password: str) -> list[str]:
    """The password in base64, as it stands at each of the three places it can begin, in both alphabets. Only the
    signs that depend on the password alone are kept."""
    raw = password.encode()
    found: list[str] = []
    for before in range(3):
        written = base64.b64encode(b'\0' * before + raw).decode()
        begins = -(-before * 8 // 6)
        ends = (before + len(raw)) * 8 // 6
        part = written[begins:ends]
        if len(part) >= 4:
            found += [part, part.replace('+', '-').replace('/', '_')]
    return found


def holds_it(headers: Iterable[tuple[str, str]], password: str) -> bool:
    """Whether a header of an answer holds the password, as it is or written as an address or a page would."""
    return shows([value for _, value in headers], password)


def cleaned(body: bytes, kind: str, password: str, stand_in_now: str) -> bytes:
    """The answer with the password, where it stands as it is, replaced by the stand-in: for the answer to a sign-in."""
    stated = _CHARSET.search(kind)
    letters = stated[1] if stated else 'utf-8'
    try:
        return body.replace(password.encode(letters), stand_in_now.encode(letters))
    except (LookupError, UnicodeError):
        raise Unreadable from None
