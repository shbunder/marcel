"""What a page in the family's browser wants to send: what counts as sending, and what a person is shown (MAR-357).

The gate (gate.py) holds back every request that is more than a plain read, and keeps it as a `Sending`. The browser's
steps (browser.py) ask the person about one with what stands in it, read here by code. After a yes the gate lets one
request through that is the same `Sending`.

What is not compared, and not shown: the cookies, and the headers a page adds of its own. Many pages add one that is
new each time, such as the number of a visit, so comparing them would refuse what the person said yes to.

A `Sending` holds what a person typed. Nothing here logs, and its `repr` leaves the content out.
"""

import base64
import dataclasses
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import parse_qsl, unquote_plus, urlsplit

FORM = 'application/x-www-form-urlencoded'
_IN_PARTS = 'multipart/form-data'

READS = ('GET', 'HEAD', 'OPTIONS')
SOCKET = 'socket'
"""Stands for the method of a request that turns into a socket."""
_ANOTHER_METHOD = ('x-http-method-override', 'x-http-method', 'x-method-override')
"""Headers by which some servers take a GET for something else."""
_METHOD_IN_ADDRESS = re.compile(r'[/?&;]_method([=&;]|$)', re.IGNORECASE)
_BY_ITSELF = ('text/ping', 'application/csp-report', 'application/reports+json')
"""What a browser reports without anybody's click."""

_BOUNDARY = re.compile(rf'{_IN_PARTS};\s*boundary=("?)([^";\s]+)\1', re.IGNORECASE)
_OUR_BOUNDARY = 'marcels-own-boundary'
"""Stands for the line between the parts of a form, which the browser makes up anew each time."""
_IN_OUR_PARTS = f'{_IN_PARTS}; boundary={_OUR_BOUNDARY}'
_PART = re.compile(
    r'\r\nContent-Disposition: form-data; name="([^"\r\n]*)"'
    r'(?:; filename="([^"\r\n]*)"\r\nContent-Type: ([^\r\n]*))?\r\n\r\n(.*)\r\n',
    re.DOTALL,
)
"""A part just as Chromium writes it, a field or a file."""
_NO_FILE = ('', 'application/octet-stream', '')
"""The name, kind and content of a file that nobody chose."""
_LETTERS = re.compile(r';\s*charset="?([^";\s]*)', re.IGNORECASE)
_LONGEST_CODE = 200
"""A longer value without a space in it is a page's own code, such as a token. It is said to be there, not shown."""

_COIN = r'(?:[€$£¥₹₺₽₩₴₪]|(?<![a-z])(?:EUR|USD|GBP|CHF|SEK|NOK|DKK|PLN|CZK|HUF)(?![a-z]))'
_AMOUNT = re.compile(
    rf'{_COIN}\s*-?\d|\d(?:[.,]-+)?\s*{_COIN}|\d,-|\d\s*(?:euros?|dollars?|cents?|kr|zł)\b'
    r'|(?:price|amount|total|prijs|bedrag|totaal|prix|montant|preis|betrag)[^\n:]{0,200}:[\s"\'\\]*\d',
    re.IGNORECASE,
)
_PAYING = re.compile(
    r'\b(?:payments?|pay (?:on|at|by|with|in|now|later|cash|upon)|paying (?:on|at|by|with|in)|checkout|invoice'
    r'|(?:credit|debit|gift) ?cards?|cash (?:on|at)|bank transfer'
    r'|betaal\w*|betaling\w*|betalen|afrekenen|factuur|rembours|contant\w*|kredietkaart|bankkaart|overschrijving'
    r'|paiements?|payer|payez|facture|contre remboursement|carte (?:bancaire|de cr[eé]dit)|virement'
    r'|zahlung\w*|bezahl\w*|barzahlung|rechnung|nachnahme|kreditkarte|[uü]berweisung'
    r'|pagos?|pagar|pagament[oi]|contrareembolso|contrassegno|tarjeta de cr[eé]dito|carta di credito'
    r'|pay ?pal|bancontact|master ?card|maestro|klarna|payconiq|giropay|sepa|after ?pay|riverty'
    r'|(?:apple|google) ?pay|(?-i:i DEAL))\b',
    re.IGNORECASE,
)
_BETWEEN_WORDS = re.compile(r'[_-]|(?<=[a-z])(?=[A-Z])')
_PASSWORD = re.compile(r'passw|pwd|wachtwoord|mot.?de.?passe|kennwort', re.IGNORECASE)


@dataclasses.dataclass(frozen=True)
class Sending:
    """One request that is more than a read. `whole`: whether `body` is all of it, and it can be asked about."""

    method: str
    address: str = dataclasses.field(repr=False)
    kind: str = ''
    """Its content type."""
    body: bytes = dataclasses.field(default=b'', repr=False)
    whole: bool = True

    def __post_init__(self) -> None:
        """The browser's own line between the parts of a form is left out: it is another one each time."""
        found = _BOUNDARY.fullmatch(self.kind)
        if found is None or found[2] == _OUR_BOUNDARY:
            return
        ours = _OUR_BOUNDARY.encode()
        # A page that writes our line itself could show other parts than it sends.
        object.__setattr__(self, 'whole', self.whole and ours not in self.body)
        object.__setattr__(self, 'body', self.body.replace(b'--' + found[2].encode(), b'--' + ours))
        object.__setattr__(self, 'kind', _IN_OUR_PARTS)

    @property
    def host(self) -> str:
        return urlsplit(self.address).hostname or ''

    @property
    def where(self) -> str:
        """Its method, host and path, without what stands after a question mark."""
        url = urlsplit(self.address)
        return f'{self.method} {url.hostname}{url.path}'

    @property
    def by_itself(self) -> bool:
        """Whether nobody can have clicked for it: a socket, or a report the browser makes."""
        return self.method == SOCKET or self.kind.partition(';')[0].strip().lower() in _BY_ITSELF

    def fields(self) -> list[tuple[str, str]] | None:
        """What stands in it, by name. None when it cannot be read as text, or another reader could find more in it."""
        if any(letters.lower() not in ('utf-8', 'us-ascii') for letters in _LETTERS.findall(self.kind)):
            return None
        kind = self.kind.partition(';')[0].strip().lower()
        try:
            text = self.body.decode()
            if kind == FORM:
                return parse_qsl(text, keep_blank_values=True, errors='strict')
        except UnicodeDecodeError:
            return None
        if kind == _IN_PARTS:
            return _parts(text) if self.kind == _IN_OUR_PARTS else None
        return _json(text)

    def shown(self) -> str | None:
        """What stands in it, for a person. None when it cannot be shown."""
        fields = self.fields() if self.whole else None
        if fields is None:
            return None
        return '\n'.join(f'{name}: {_short(value)}' if name else _short(value) for name, value in fields) or '(nothing)'

    def holds_a_password(self) -> bool:
        return any(value and _PASSWORD.search(name) for name, value in self.fields() or [])

    def is_for_the_site_of(self, page: str) -> bool:
        """Whether it stays with the site of the page at this address: its host without www, or one under it."""
        host = urlsplit(page).hostname
        if host is None:
            return False
        own = host.removeprefix('www.')
        return self.host == own or self.host.endswith(f'.{own}')

    def may_order(self) -> bool:
        """Whether its address or content names an amount of money or a choice of payment. All of it is searched, also
        what is too long to be shown whole."""
        asks = parse_qsl(urlsplit(self.address).query, keep_blank_values=True)
        return may_order([self.address, *(f'{name}: {value}' for name, value in [*asks, *(self.fields() or [])])])

    def told(self) -> dict[str, Any]:
        """As the gate and the service tell it to each other."""
        return {**dataclasses.asdict(self), 'body': base64.b64encode(self.body).decode()}

    @classmethod
    def heard(cls, told: Mapping[str, Any]) -> 'Sending':
        body = base64.b64decode(told['body'])
        return cls(told['method'], told['address'], told['kind'], body, told['whole'])


def only_reads(method: str, address: str, headers: Mapping[str, str]) -> bool:
    """Whether a request is a plain read. `headers`: by their names in small letters.

    A GET is not when it asks the server to take it for another method, when something is sent along with it, or when it
    turns into a socket.
    """
    query = unquote_plus(address)
    return (
        method in READS
        and not any(name in headers for name in (*_ANOTHER_METHOD, 'upgrade', 'transfer-encoding'))
        and headers.get('content-length', '0') == '0'
        and not _METHOD_IN_ADDRESS.search(query)
    )


def is_what_it_says(method: str, headers: Mapping[str, str]) -> bool:
    """Whether a sending can be told by its method, so a person can say yes to it. A GET that is held back is more than
    a GET, and a POST can ask the server, in a header, to be taken for something else."""
    return method not in READS and not any(name in headers for name in _ANOTHER_METHOD)


def may_order(texts: Iterable[str]) -> bool:
    """Whether one of these shows an amount of money or a choice of payment. It does not know every way to say so."""
    return any(_AMOUNT.search(text) or _PAYING.search(_BETWEEN_WORDS.sub(' ', text)) for text in texts)


def _short(value: str) -> str:
    if len(value) <= _LONGEST_CODE or re.search(r'\s', value):
        return value
    return f"{value[:20]}… ({len(value)} characters of the page's own code)"


def _parts(text: str) -> list[tuple[str, str]] | None:
    """The parts of a form. None when it is not just as the browser makes one: what stands around the parts, or in a
    line of its own above one, does reach the site, and would not be shown."""
    before, *parts = text.split(f'--{_OUR_BOUNDARY}')
    if before or not parts or parts.pop() not in ('--', '--\r\n'):
        return None
    found = [_PART.fullmatch(part) for part in parts]
    return None if None in found else [_part(*part.groups()) for part in found if part]


def _part(name: str, file: str | None, kind: str, content: str) -> tuple[str, str]:
    if file is None or (file, kind, content) == _NO_FILE:
        return name, content
    return f'{name} (file "{file}", {kind})', content


def _json(text: str) -> list[tuple[str, str]] | None:
    """JSON as names with values, and other text as it is. None when a name stands twice in one piece of it: one reader
    takes the first and another the last."""
    left_out: list[int] = []

    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        held = dict(pairs)
        left_out.append(len(pairs) - len(held))
        return held

    try:
        # Numbers stay as they are written: 1.00000000000000000001 is not 1.
        fields = list(_flat('', json.loads(text, object_pairs_hook=once, parse_float=str, parse_int=str)))
    except (ValueError, RecursionError):
        return [('', text)]
    return None if any(left_out) else fields


def _flat(name: str, value: Any) -> Iterable[tuple[str, str]]:
    """JSON as names with values: `person.name`, `sizes.0`."""
    if isinstance(value, dict | list) and value:
        inside = value.items() if isinstance(value, dict) else enumerate(value)
        for key, held in inside:
            yield from _flat(f'{name}.{key}' if name else str(key), held)
    else:
        yield name, value if isinstance(value, str) else json.dumps(value)
