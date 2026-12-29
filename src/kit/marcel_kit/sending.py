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
from email import message_from_bytes
from typing import Any
from urllib.parse import parse_qsl, unquote_plus, urlsplit

FORM = 'application/x-www-form-urlencoded'

READS = ('GET', 'HEAD', 'OPTIONS')
SOCKET = 'socket'
"""Stands for the method of a request that turns into a socket."""
_ANOTHER_METHOD = ('x-http-method-override', 'x-http-method', 'x-method-override')
"""Headers by which some servers take a GET for something else."""
_METHOD_IN_ADDRESS = re.compile(r'[/?&;]_method([=&;]|$)', re.IGNORECASE)
_BY_ITSELF = ('text/ping', 'application/csp-report', 'application/reports+json')
"""What a browser reports without anybody's click."""

_BOUNDARY = re.compile(r'boundary="?([^";]+)"?', re.IGNORECASE)
_OUR_BOUNDARY = 'marcels-own-boundary'
"""Stands for the line between the parts of a form, which the browser makes up anew each time."""
_LONGEST_CODE = 200
"""A longer value without a space in it is a page's own code, such as a token. It is said to be there, not shown."""

_COIN = r'(?:[€$£¥₹₺₽₩₴₪]|\b(?:EUR|USD|GBP|CHF|SEK|NOK|DKK|PLN|CZK|HUF)\b)'
_AMOUNT = re.compile(
    rf'{_COIN}\s*-?\d|\d(?:[.,]-+)?\s*{_COIN}|\d,-|\d\s*(?:euros?|dollars?|cents?|kr|zł)\b'
    r'|(?:price|amount|total|prijs|bedrag|totaal|prix|montant|preis|betrag)[^\n:]*:\s*\d',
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
        found = _BOUNDARY.search(self.kind)
        if found is None or found[1] == _OUR_BOUNDARY:
            return
        ours = _OUR_BOUNDARY.encode()
        # A page that writes our line itself could show other parts than it sends.
        object.__setattr__(self, 'whole', self.whole and ours not in self.body)
        object.__setattr__(self, 'body', self.body.replace(b'--' + found[1].encode(), b'--' + ours))
        object.__setattr__(self, 'kind', f'multipart/form-data; boundary={_OUR_BOUNDARY}')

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
        """What stands in it, by name. None when it cannot be read as text."""
        kind = self.kind.partition(';')[0].strip().lower()
        try:
            if kind == FORM:
                return parse_qsl(self.body.decode(), keep_blank_values=True, errors='strict')
            if kind == 'multipart/form-data':
                return _parts(self.kind, self.body)
            text = self.body.decode()
        except UnicodeDecodeError:
            return None
        try:
            return list(_flat('', json.loads(text)))
        except (ValueError, RecursionError):
            return [('', text)]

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
        """Whether its address or content names an amount of money or a choice of payment."""
        return may_order(filter(None, [self.address, self.shown()]))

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


def _parts(kind: str, body: bytes) -> list[tuple[str, str]] | None:
    """The parts of a form. None when one of them has parts of its own, which no browser sends."""
    message = message_from_bytes(f'Content-Type: {kind}\r\n\r\n'.encode() + body)
    parts: Any = message.get_payload()
    if not isinstance(parts, list):
        return [('', body.decode())]
    if any(part.is_multipart() for part in parts):
        return None
    return [_part(part) for part in parts]


def _part(part: Any) -> tuple[str, str]:
    # Capitals make no difference in either, so that bug changes nothing (MAR-357).
    name = str(part.get_param('name', '', 'content-disposition'))  # pragma: no mutate
    content = part.get_payload(decode=True)
    return name, content.decode()


def _flat(name: str, value: Any) -> Iterable[tuple[str, str]]:
    """JSON as names with values: `person.name`, `sizes.0`."""
    if isinstance(value, dict | list) and value:
        inside = value.items() if isinstance(value, dict) else enumerate(value)
        for key, held in inside:
            yield from _flat(f'{name}.{key}' if name else str(key), held)
    else:
        yield name, value if isinstance(value, str) else json.dumps(value)
