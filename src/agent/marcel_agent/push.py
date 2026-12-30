"""PUSH-1: a notification on the member's phone when Marcel's reply ends while nobody is watching.

Each phone gives its push address after pairing. When a turn ends and no app is following it, the
member's phones are told through Apple's push service: each of them that did not show the reply (MAR-306).
The notification says only that the assistant answered, never what: what is in a notification passes through Apple.
It is in the language the phone gave with its address (MAR-250).
"""

import json
import logging
import os
import time
from collections.abc import Callable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol

import httpx2
import jwt

from marcel_agent.family import Member
from marcel_agent.words import DUTCH, ENGLISH, Language, Said

_log = logging.getLogger(__name__)

ANSWERED = Said('Answered your message.', 'Heeft je bericht beantwoord.')

GO_ON = Said('Open Marcel to go on.', 'Open Marcel om verder te gaan.')
"""PUSH-2: the reply stopped at a step that needs the phone, or the member's yes, and waits for the app."""


@dataclass(frozen=True)
class PushAddress:
    """Where Apple reaches one phone. `sandbox`: an app built from Xcode, reached at Apple's test address.
    `language`: the phone's, which its notifications are in."""

    address: str
    sandbox: bool
    language: Language = ENGLISH


class Outcome(Enum):
    """What became of one notification. Only SENT counts as told; FAILED is tried again at a later look."""

    SENT = 'sent'
    GONE = 'gone'
    """Apple says the address will never work again."""
    FAILED = 'failed'
    """Apple could not be reached, or refused the notification for a reason other than the address."""


class Sender(Protocol):
    async def send(self, to: PushAddress, *, title: str, body: str) -> Outcome:
        """Show a notification."""
        ...


class PushAddresses:
    """The push address of each paired phone, in a file in the data folder.

    Kept by the hash of the phone's app token, so each phone of a member has its own (MAR-306). A file from
    before held one address per member, by the member's id, with the phone's token hash in it: it is read so.
    """

    def __init__(self, path: Path) -> None:
        self._path = path

    def _read(self) -> dict[str, dict[str, object]]:
        kept: dict[str, dict[str, object]] = json.loads(self._path.read_text()) if self._path.exists() else {}
        return dict(_by_phone(key, record) for key, record in kept.items())

    def keep(self, member_id: str, to: PushAddress, *, token_sha256: str) -> None:
        kept = self._read()
        kept[token_sha256] = {
            'member': member_id,
            'address': to.address,
            'sandbox': to.sandbox,
            'language': to.language,
        }
        self._write(kept)

    def _write(self, kept: dict[str, dict[str, object]]) -> None:
        # Closed to everyone but Marcel from the moment it exists: it says whose phone is whose.
        fresh = self._path.with_name(f'{self._path.name}.new')
        fresh.unlink(missing_ok=True)
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
            json.dump(kept, file)
        fresh.replace(self._path)

    def of(self, member: Member) -> dict[str, PushAddress]:
        """The address of each phone the member has paired now, by its token hash: a phone cut off is told nothing."""
        kept = self._read()
        return {
            phone.token_sha256: PushAddress(
                str(record['address']), sandbox=bool(record['sandbox']), language=_spoken(record)
            )
            for phone in member.phones
            if (record := kept.get(phone.token_sha256)) is not None and record['member'] == member.id
        }

    def forget(self, token_sha256: str, to: PushAddress) -> None:
        kept = self._read()
        record = kept.get(token_sha256)
        if record is not None and record['address'] == to.address:
            del kept[token_sha256]
            self._write(kept)

    def forget_phone(self, token_sha256: str) -> None:
        """Forget the address of the phone with this token hash, whatever it is: the phone disconnected (MAR-261)."""
        kept = self._read()
        if kept.pop(token_sha256, None) is not None:
            self._write(kept)


def _spoken(record: dict[str, object]) -> Language:
    """The language of a kept address. One kept before MAR-250 has none: English, as everything was then."""
    return DUTCH if record.get('language') == DUTCH else ENGLISH


def _by_phone(key: str, record: dict[str, object]) -> tuple[str, dict[str, object]]:
    """One kept address, by the phone's token hash. One from before is kept by the member's id instead."""
    if 'token_sha256' not in record:
        return key, record
    return str(record['token_sha256']), {'member': key, 'address': record['address'], 'sandbox': record['sandbox']}


class Push:
    """Tells a member's phone that their assistant answered."""

    def __init__(self, addresses: PushAddresses, sender: Sender | None) -> None:
        self.addresses = addresses
        # None: no key from Apple yet, so nothing is sent; the addresses are kept all the same.
        self.sender = sender

    async def answered(self, member: Member, *, body: Said = ANSWERED, not_to: AbstractSet[str] = frozenset()) -> bool:
        """Tell each of the member's phones, but those `not_to` names by their token hash: the phones that showed
        the reply already. `body`: one of the fixed texts, never anything Marcel said, sent in each phone's language.
        True only when Apple took it for one phone at least: anything else is tried again at a later look, and an
        address Apple says is gone is forgotten."""
        if self.sender is None:
            return False
        told = False
        for phone, to in self.addresses.of(member).items():
            if phone in not_to:
                continue
            outcome = await self.sender.send(to, title=member.assistant.name, body=body.in_(to.language))
            if outcome is Outcome.GONE:
                self.addresses.forget(phone, to)
            told = told or outcome is Outcome.SENT
        return told


# Apple refuses a key that signs anew more often than every 20 minutes, and a signature older than an hour.
_SIGN_AGAIN_AFTER = 40 * 60
# What Apple answers for an address that will never work again.
_GONE = {(410, 'Unregistered'), (400, 'BadDeviceToken')}


class ApplePush:
    """Apple's push service, signed with the family's key from the Apple developer account."""

    def __init__(
        self,
        *,
        key_pem: str,
        key_id: str,
        team_id: str,
        topic: str,
        client: httpx2.AsyncClient,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._key_pem = key_pem
        self._key_id = key_id
        self._team_id = team_id
        self._topic = topic
        self.client = client
        self._clock = clock
        self._signed: tuple[float, str] | None = None

    def _signature(self) -> str:
        now = self._clock()
        if self._signed is None or now - self._signed[0] >= _SIGN_AGAIN_AFTER:
            token = jwt.encode(
                {'iss': self._team_id, 'iat': int(now)}, self._key_pem, algorithm='ES256', headers={'kid': self._key_id}
            )
            self._signed = (now, token)
        return self._signed[1]

    async def send(self, to: PushAddress, *, title: str, body: str) -> Outcome:
        payload = {'aps': {'alert': {'title': title, 'body': body}, 'sound': 'default'}}
        return await self._post(to.address, sandbox=to.sandbox, kind='alert', topic=self._topic, payload=payload)

    async def send_island(self, token: str, *, sandbox: bool, aps: dict[str, object], urgent: bool) -> Outcome:
        """A Live Activity push (MAR-372): to the activity's own token, under the app's topic for Live Activities.
        `urgent`: delivered at once, which Apple counts against a budget; otherwise when it suits the phone."""
        return await self._post(
            token,
            sandbox=sandbox,
            kind='liveactivity',
            topic=f'{self._topic}.push-type.liveactivity',
            payload={'aps': aps},
            priority='10' if urgent else '5',
        )

    async def _post(
        self, address: str, *, sandbox: bool, kind: str, topic: str, payload: object, priority: str | None = None
    ) -> Outcome:
        # Read without regard to letter case, so no test can tell 'API.PUSH.APPLE.COM' from it (PUSH-1).
        host = 'api.sandbox.push.apple.com' if sandbox else 'api.push.apple.com'  # pragma: no mutate
        headers = {'authorization': f'bearer {self._signature()}', 'apns-topic': topic, 'apns-push-type': kind}
        if priority is not None:
            headers['apns-priority'] = priority
        try:
            answer = await self.client.post(f'https://{host}/3/device/{address}', headers=headers, json=payload)
        except httpx2.HTTPError as error:
            _log.warning("Apple's push service could not be reached: %s", error)
            return Outcome.FAILED
        if answer.status_code == 200:
            # Never the address: it says which phone is whose.
            _log.info("Apple took a notification for Apple's test service" if sandbox else 'Apple took a notification')
            return Outcome.SENT
        if _gone(answer):
            return Outcome.GONE
        _log.warning('Apple refused a notification: %s %s', answer.status_code, answer.text)
        return Outcome.FAILED


def _gone(answer: httpx2.Response) -> bool:
    try:
        reason = answer.json().get('reason')
    except ValueError:
        return False
    return (answer.status_code, reason) in _GONE
