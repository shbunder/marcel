"""PUSH-1: a notification on the member's phone when Marcel's reply ends while nobody is watching.

The phone gives its push address after pairing. When a turn ends and no app is following it, the
member's phone is told through Apple's push service. The notification says only that the assistant
answered, never what: what is in a notification passes through Apple. It is in the language the phone
gave with its address (MAR-250).
"""

import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol

import httpx2
import jwt

from marcel_agent.family import Member
from marcel_agent.words import ENGLISH, Language, Said, language_of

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
    """Each member's push address, with the phone it came from, in a file in the data folder."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _read(self) -> dict[str, dict[str, object]]:
        return json.loads(self._path.read_text()) if self._path.exists() else {}

    def keep(self, member_id: str, to: PushAddress, *, token_sha256: str) -> None:
        kept = self._read()
        kept[member_id] = {
            'address': to.address,
            'sandbox': to.sandbox,
            'language': to.language,
            'token_sha256': token_sha256,
        }
        self._write(kept)

    def _write(self, kept: dict[str, dict[str, object]]) -> None:
        # Closed to everyone but Marcel from the moment it exists: it says whose phone is whose.
        fresh = self._path.with_name(f'{self._path.name}.new')
        fresh.unlink(missing_ok=True)
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
            json.dump(kept, file)
        fresh.replace(self._path)

    def of(self, member_id: str, *, token_sha256: str) -> PushAddress | None:
        """The address, only if it came from the phone the member uses now: a phone cut off is told nothing."""
        record = self._read().get(member_id)
        if record is None or record['token_sha256'] != token_sha256:
            return None
        # An address kept before MAR-250 has no language: English, as everything was then.
        language = language_of(str(record.get('language', ENGLISH)))
        return PushAddress(str(record['address']), sandbox=bool(record['sandbox']), language=language)

    def forget(self, member_id: str, to: PushAddress) -> None:
        kept = self._read()
        record = kept.get(member_id)
        if record is not None and record['address'] == to.address:
            del kept[member_id]
            self._write(kept)


class Push:
    """Tells a member's phone that their assistant answered."""

    def __init__(self, addresses: PushAddresses, sender: Sender | None) -> None:
        self.addresses = addresses
        # None: no key from Apple yet, so nothing is sent; the addresses are kept all the same.
        self.sender = sender

    async def answered(self, member: Member, *, body: Said = ANSWERED) -> bool:
        """`body`: one of the fixed texts, never anything Marcel said, sent in the phone's language. True only when
        Apple took it: anything else is tried again at a later look, and an address Apple says is gone is forgotten."""
        to = self.addresses.of(member.id, token_sha256=member.token_sha256)
        if self.sender is None or to is None:
            return False
        outcome = await self.sender.send(to, title=member.assistant.name, body=body.in_(to.language))
        if outcome is Outcome.GONE:
            self.addresses.forget(member.id, to)
        return outcome is Outcome.SENT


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
        # Read without regard to letter case, so no test can tell 'API.PUSH.APPLE.COM' from it (PUSH-1).
        host = 'api.sandbox.push.apple.com' if to.sandbox else 'api.push.apple.com'  # pragma: no mutate
        try:
            answer = await self.client.post(
                f'https://{host}/3/device/{to.address}',
                headers={
                    'authorization': f'bearer {self._signature()}',
                    'apns-topic': self._topic,
                    'apns-push-type': 'alert',
                },
                json={'aps': {'alert': {'title': title, 'body': body}, 'sound': 'default'}},
            )
        except httpx2.HTTPError as error:
            _log.warning("Apple's push service could not be reached: %s", error)
            return Outcome.FAILED
        if answer.status_code == 200:
            # Never the address: it says which phone is whose.
            _log.info(
                "Apple took a notification for Apple's test service" if to.sandbox else 'Apple took a notification'
            )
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
