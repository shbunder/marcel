"""Who may talk to this backend.

One backend is one family. Every member has their own Marcel: own conversation, own memory,
own connections. The owner installed the backend; parents help manage the family.
"""

import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import unicodedata
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

Role = Literal['owner', 'parent', 'member']

# How the member's assistant speaks to them. The member picks it, with its name.
Tone = Literal['plain', 'warm', 'playful']

_LONGEST_ASSISTANT_NAME = 30
# The app's code for an avatar: the animal's name. Which animals there are is the app's to know, so a new
# one needs no new server. The groups after it are of codes from before the ready-made animals: a family
# file can still hold one, and the app shows its stand-in for it.
_AVATAR = re.compile(r'[a-z]{1,20}(-[0-9a-z]{4}-[0-9a-z]{4})?')
# Control characters, and the two Unicode characters that end a line or a paragraph.
_NOT_IN_A_NAME = frozenset({'Cc', 'Zl', 'Zp'})

# How long after a member is added their phone can still pair.
_PAIRING_LASTS = timedelta(hours=24)


def hash_token(token: str) -> str:
    """The form in which an app token is stored. The token itself is never kept."""
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Pairing:
    """A code that lets a member's phone collect its app token, once and for a limited time."""

    # SHA-256 of the code, like the app token: the code itself is never kept.
    code_sha256: str
    expires: datetime


def _assistant_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise ValueError('an assistant needs a name')
    if len(name) > _LONGEST_ASSISTANT_NAME:
        raise ValueError(f"an assistant's name is at most {_LONGEST_ASSISTANT_NAME} characters")
    if any(unicodedata.category(character) in _NOT_IN_A_NAME for character in name):
        raise ValueError("an assistant's name is one line of plain text")
    if '<' in name or '>' in name:
        raise ValueError("an assistant's name cannot hold < or >")
    return name


def _tone(value: str) -> Tone:
    if value == 'plain' or value == 'warm' or value == 'playful':
        return value
    raise ValueError(f'unknown tone {value!r}: use plain, warm or playful')


@dataclass(frozen=True)
class Assistant:
    """A member's own assistant: what they call it, how it speaks to them (ADR-018) and how it looks.

    The name goes into what the assistant is told on every turn, so it is checked here, wherever it
    comes from: trimmed, 1 to 30 characters, on one line, without `<` or `>`, so it cannot pass for a
    tag of the system's (NAME-3c). The avatar is for the app alone: the assistant is never told it.
    """

    name: str = 'Marcel'
    tone: Tone = 'plain'
    # None until the member has picked one.
    avatar: str | None = None

    def __post_init__(self) -> None:
        # Frozen, so the trimmed name is put in place the way the dataclass itself does it.
        object.__setattr__(self, 'name', _assistant_name(self.name))
        _tone(self.tone)
        if self.avatar is not None and not _AVATAR.fullmatch(self.avatar):
            raise ValueError('an avatar is a code like giraffe')

    def changed(self, *, name: str | None = None, tone: str | None = None, avatar: str | None = None) -> 'Assistant':
        """This assistant with what is given changed. What is not given stays as it was."""
        return Assistant(
            self.name if name is None else name,
            self.tone if tone is None else _tone(tone),
            self.avatar if avatar is None else avatar,
        )


@dataclass(frozen=True)
class Phone:
    """One of a member's paired phones or iPads, each with its own app token (MAR-306)."""

    # What the owner names it by in `members list` and `members relink <id> --phone <number>`: 1, 2, ...
    id: str
    # SHA-256 of the token this phone's app sends. It also tells this phone apart from the member's others.
    token_sha256: str
    # When it paired. None for a phone that paired before phones were kept one by one.
    paired: datetime | None = None


@dataclass(frozen=True)
class Member:
    id: str
    name: str
    role: Role
    # Every phone of theirs that is paired, each with its own token. Empty until their first phone has paired.
    phones: tuple[Phone, ...] = ()
    # What this member may spend per day, in US dollars. None means no limit.
    daily_budget_usd: Decimal | None = None
    # Waiting for this member's phone. None once it has paired.
    pairing: Pairing | None = None
    # What this member calls their own assistant, and how it speaks to them (ADR-018).
    assistant: Assistant = Assistant()
    # Whether Marcel may search the web and read pages for them (WEB-1).
    web: bool = True


class Family:
    def __init__(self, members: Iterable[Member]) -> None:
        self.members = tuple(members)

    @classmethod
    def from_file(cls, path: Path) -> 'Family':
        """Load the family from a JSON list of members.

        What cannot be read is named for the owner: the file, the member's place in it and their id (BE-11b).
        """
        try:
            records = json.loads(path.read_text())
        except json.JSONDecodeError as error:
            raise ValueError(
                f'{path.name} is not JSON: {error.msg}, line {error.lineno}, column {error.colno}'
            ) from None
        if not isinstance(records, list):
            raise ValueError(f'{path.name} is not a list of members')
        return cls(_member_in(path.name, place, record) for place, record in enumerate(records, start=1))

    def authenticate(self, token: str) -> Member | None:
        """The member this app token belongs to, or None."""
        found = self.phone(token)
        return None if found is None else found[0]

    def phone(self, token: str) -> tuple[Member, Phone] | None:
        """The member this app token belongs to and which of their phones sends it, or None."""
        digest = hash_token(token)
        for member in self.members:
            for phone in member.phones:
                if hmac.compare_digest(phone.token_sha256, digest):
                    return member, phone
        return None


class FamilyFile:
    """The family as kept in `family.json`. Nobody edits that file by hand: this class writes it.

    The file is read again for every question, so a member the owner adds with the command
    (another program) is known to the running backend at once.
    """

    def __init__(self, path: Path, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._path = path
        self._clock = clock

    def members(self) -> tuple[Member, ...]:
        # A backend that has just been installed has no family file yet, and so no members.
        return Family.from_file(self._path).members if self._path.exists() else ()

    def authenticate(self, token: str) -> Member | None:
        """The member this app token belongs to, or None."""
        return Family(self.members()).authenticate(token)

    def phones_of(self, member_id: str) -> frozenset[str]:
        """The token hashes of the member's paired phones now: none for a member who is gone."""
        return frozenset(
            phone.token_sha256 for member in self.members() if member.id == member_id for phone in member.phones
        )

    def add(
        self,
        *,
        name: str,
        role: Role | None = None,
        daily_budget_usd: Decimal | None = None,
        member_id: str | None = None,
        assistant: Assistant = Assistant(),
        same_person: bool = False,
    ) -> str:
        """Add a member and return the code that pairs their phone. The code is shown this once.

        The first member of a family is its owner; after that a new member is a plain member
        unless a role is given.

        Someone who was removed left their conversation, memory and jobs in the folder of their id. So an
        id with a folder is refused, unless `same_person` says that it is they who come back (MAR-202).
        """
        name = name.strip()
        if not name:
            raise ValueError('a member needs a name')
        new_id = member_id or _id_from(name)
        code = secrets.token_urlsafe()
        waiting = Pairing(hash_token(code), self._clock() + _PAIRING_LASTS)
        with self._changing() as members:
            if any(member.id == new_id for member in members):
                raise ValueError(f'there is already a member with the id {new_id!r}; choose another id')
            self._check_what_is_left(new_id, same_person)
            member = Member(
                id=new_id,
                name=name,
                role=role or ('member' if members else 'owner'),
                daily_budget_usd=daily_budget_usd,
                pairing=waiting,
                assistant=assistant,
            )
            self._write((*members, member))
        return code

    def pair(self, code: str) -> tuple[Member, str] | None:
        """Trade a pairing code for the member it was made for and a new app token, shown this once.

        The phone is added to the member's others, which stay paired (MAR-306). None for a code that was never
        given out, was used before, or is too old.
        """
        digest, now = hash_token(code), self._clock()
        with self._changing() as members:
            for member in members:
                waiting = member.pairing
                if waiting and hmac.compare_digest(waiting.code_sha256, digest) and now <= waiting.expires:
                    app_token = secrets.token_urlsafe()
                    phone = Phone(_next_phone_id(member.phones), hash_token(app_token), now)
                    paired = replace(member, phones=(*member.phones, phone), pairing=None)
                    self._write(tuple(paired if other is member else other for other in members))
                    return paired, app_token
        return None

    def relink(self, member_id: str, *, phone: str | None = None) -> str:
        """Cut this member's phones off and return a new code to pair their next one.

        Every phone of theirs, unless `phone` names one: then only that one, and the others stay paired.
        For a phone that was lost or replaced, and for a pairing link that ran out unused.
        """
        code = secrets.token_urlsafe()
        waiting = Pairing(hash_token(code), self._clock() + _PAIRING_LASTS)
        with self._changing() as members:
            member = _named(members, member_id)
            kept = () if phone is None else tuple(other for other in member.phones if other.id != phone)
            if phone is not None and len(kept) == len(member.phones):
                raise ValueError(f'{member.name} has no paired phone {phone!r}; members list shows their phones')
            unpaired = replace(member, phones=kept, pairing=waiting)
            self._write(tuple(unpaired if other is member else other for other in members))
        return code

    def disconnect(self, token_sha256: str) -> bool:
        """The phone with this token hash disconnects itself: it is let in no longer (MAR-261).

        The member's other phones stay paired, and a pairing code waiting for them stays good. False when no phone
        has this token.
        """
        with self._changing() as members:
            for member in members:
                kept = tuple(phone for phone in member.phones if phone.token_sha256 != token_sha256)
                if len(kept) < len(member.phones):
                    left = replace(member, phones=kept)
                    self._write(tuple(left if other is member else other for other in members))
                    return True
        return False

    def another_phone(self, member_id: str) -> str:
        """Return a code that pairs one more phone of this member. Their phones that are paired stay so (MAR-306).

        A code given out before for this member and not used stops working.
        """
        code = secrets.token_urlsafe()
        waiting = Pairing(hash_token(code), self._clock() + _PAIRING_LASTS)
        with self._changing() as members:
            member = _named(members, member_id)
            self._write(tuple(replace(member, pairing=waiting) if other is member else other for other in members))
        return code

    def change(
        self,
        member_id: str,
        *,
        role: Role | None = None,
        daily_budget_usd: Decimal | None = None,
        no_daily_limit: bool = False,
        assistant_name: str | None = None,
        tone: Tone | None = None,
    ) -> Member:
        """Change a member's role, daily limit, or their assistant's name or tone. What is not given stays as it was.

        A new name reaches the assistant on the member's next turn, as a line added to the conversation.
        """
        with self._changing() as members:
            member = _named(members, member_id)
            changed = replace(
                member,
                role=role or member.role,
                daily_budget_usd=None if no_daily_limit else _given_or(daily_budget_usd, member.daily_budget_usd),
                assistant=member.assistant.changed(name=assistant_name, tone=tone),
            )
            _keep_an_owner(member, changed, members)
            self._write(tuple(changed if other is member else other for other in members))
        return changed

    def switch_web(self, member_id: str, *, on: bool) -> Member:
        """Whether Marcel may search the web and read pages for this member (WEB-1). Holds from their next message."""
        with self._changing() as members:
            member = _named(members, member_id)
            changed = replace(member, web=on)
            self._write(tuple(changed if other is member else other for other in members))
        return changed

    def change_assistant(
        self, member_id: str, *, name: str | None = None, tone: str | None = None, avatar: str | None = None
    ) -> Member:
        """What a member changes themselves, in the app: their assistant and nothing else (AVATAR-2)."""
        with self._changing() as members:
            member = _named(members, member_id)
            changed = replace(member, assistant=member.assistant.changed(name=name, tone=tone, avatar=avatar))
            self._write(tuple(changed if other is member else other for other in members))
        return changed

    def remove(self, member_id: str) -> Member:
        """Take this member out of the family. Their phone is let in no longer.

        Their conversation and memory are kept elsewhere and are not touched: `add` gives them back
        only to the same person.
        """
        with self._changing() as members:
            member = _named(members, member_id)
            _keep_an_owner(member, None, members)
            self._write(tuple(other for other in members if other is not member))
        return member

    def _check_what_is_left(self, new_id: str, same_person: bool) -> None:
        # The folder `files.MEMBERS` names; this module is in the same layer as that one and cannot import it. Found by
        # the names on the disk, so the capitals count on a Mac too.
        left = any(folder.name == 'members' and (folder / new_id).exists() for folder in self._path.parent.iterdir())
        if left and not same_person:
            raise ValueError(
                f'the conversation and files of an earlier member with the id {new_id!r} are still on the server; '
                'add --same-person if this is that person coming back, or choose another id with --id'
            )
        if same_person and not left:
            raise ValueError(
                f'nothing of an earlier member with the id {new_id!r} is on the server; '
                'give the id they had with --id, or leave out --same-person'
            )

    @contextmanager
    def _changing(self) -> Generator[tuple[Member, ...]]:
        """The members, read while no other program can change the file.

        The owner's command and a phone pairing can come at the same moment. Without this, one
        would write over what the other had just written: a new member gone, or a used code
        working again.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path.with_name(f'{self._path.name}.lock'), 'w') as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            yield self.members()

    def _write(self, members: Iterable[Member]) -> None:
        # Written beside the real file and then swapped in, so a crash never leaves half a family.
        fresh = self._path.with_name(f'{self._path.name}.new')
        fresh.unlink(missing_ok=True)
        # Closed to everyone but its owner from the moment it exists: it holds every member's app token hash.
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
            json.dump([_record_from_member(member) for member in members], file)
            # On the disk before the swap, so a power cut cannot leave an empty file in its place.
            file.flush()
            os.fsync(file.fileno())
        fresh.replace(self._path)


def _given_or(given: Decimal | None, before: Decimal | None) -> Decimal | None:
    # Not `given or before`: a limit of zero is a limit.
    return before if given is None else given


def _keep_an_owner(member: Member, becomes: Member | None, members: Iterable[Member]) -> None:
    """Refuse a change that would leave the family without an owner."""
    still_owner = becomes is not None and becomes.role == 'owner'
    others = [other for other in members if other is not member and other.role == 'owner']
    if member.role == 'owner' and not still_owner and not others:
        raise ValueError(f'{member.name} is the only owner, and a family needs one')


def _named(members: Iterable[Member], member_id: str) -> Member:
    for member in members:
        if member.id == member_id:
            return member
    raise ValueError(f'there is no member with the id {member_id!r}')


def _next_phone_id(phones: Iterable[Phone]) -> str:
    """One more than the highest number among the member's phones, so no two of theirs share one."""
    return str(max((int(phone.id) for phone in phones), default=0) + 1)


def _id_from(name: str) -> str:
    """A member id made from a name: lower case, with a dash for whatever is not a letter or digit."""
    made = '-'.join(re.findall(r'[^\W_]+', name.lower()))
    if not made:
        raise ValueError(f'cannot make an id from the name {name!r}; choose an id')
    return made


def _assistant_from(record: dict[str, str]) -> Assistant:
    default = Assistant()
    name, tone = record.get('name', default.name), _tone(record.get('tone', default.tone))
    return Assistant(name, tone, record.get('avatar'))


def _member_in(file: str, place: int, record: object) -> Member:
    if not isinstance(record, dict):
        raise ValueError(f"{file}, member {place}: not a member's record")
    known = record.get('id')
    where = f'{file}, member {place} ({known!r})' if isinstance(known, str) and known else f'{file}, member {place}'
    try:
        return _member_from_record(record)
    except ValueError as error:
        raise ValueError(f'{where}: {error}') from None


def _amount(value: object) -> Decimal:
    try:
        return Decimal(value)  # type: ignore[arg-type]  # whatever the file holds, checked here
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'the daily limit {value!r} is not an amount') from None


def _web(value: object) -> bool:
    # Checked, not guessed: the word "false" would otherwise switch the web on.
    if not isinstance(value, bool):
        raise ValueError(f'web is {value!r}, and must be true or false')
    return value


def _pairing(waiting: Any) -> Pairing:
    try:
        return Pairing(waiting['code_sha256'], datetime.fromisoformat(waiting['expires']))
    except (KeyError, TypeError, ValueError):
        raise ValueError('its pairing cannot be read') from None


def _phones(record: dict[str, Any]) -> tuple[Phone, ...]:
    listed = record.get('phones')
    if listed is None:
        # A family file from before phones were kept one by one: the one token there is is the member's first phone.
        token = record.get('token_sha256') or ''
        return (Phone('1', token),) if token else ()
    try:
        return tuple(
            Phone(
                str(_phone_number(phone['id'])),
                str(phone['token_sha256']),
                None if phone.get('paired') is None else datetime.fromisoformat(phone['paired']),
            )
            for phone in listed
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError('its phones cannot be read') from None


def _phone_number(value: object) -> int:
    # Digits only: the owner names a phone by its number in the command, and the next one counts on from it.
    if not isinstance(value, str) or not value.isdigit():
        raise ValueError
    return int(value)


def _record_from_phone(phone: Phone) -> dict[str, Any]:
    paired = None if phone.paired is None else phone.paired.isoformat()
    return {'id': phone.id, 'token_sha256': phone.token_sha256, 'paired': paired}


def _member_from_record(record: dict[str, Any]) -> Member:
    budget = record.get('daily_budget_usd')
    waiting = record.get('pairing')
    return Member(
        id=_required(record, 'id'),
        name=_required(record, 'name'),
        role=_role(_required(record, 'role')),
        phones=_phones(record),
        daily_budget_usd=None if budget is None else _amount(budget),
        pairing=None if waiting is None else _pairing(waiting),
        # A family file from before assistants had names: each member's is Marcel, in a plain tone.
        assistant=_assistant_from(record.get('assistant') or {}),
        web=_web(record.get('web', True)),
    )


def _record_from_member(member: Member) -> dict[str, Any]:
    budget, waiting = member.daily_budget_usd, member.pairing
    return {
        'id': member.id,
        'name': member.name,
        'role': member.role,
        # Still written, as the first phone's: an older version, which reads only this, keeps that phone paired.
        'token_sha256': member.phones[0].token_sha256 if member.phones else '',
        'phones': [_record_from_phone(phone) for phone in member.phones],
        'daily_budget_usd': None if budget is None else str(budget),
        'pairing': None
        if waiting is None
        else {'code_sha256': waiting.code_sha256, 'expires': waiting.expires.isoformat()},
        'assistant': {
            'name': member.assistant.name,
            'tone': member.assistant.tone,
            'avatar': member.assistant.avatar,
        },
        'web': member.web,
    }


def _required(record: dict[str, Any], key: str) -> str:
    value = record.get(key)
    if not value:
        raise ValueError(f'{key!r} is missing')
    return value


def _role(value: str) -> Role:
    if value == 'owner' or value == 'parent' or value == 'member':
        return value
    raise ValueError(f'unknown role {value!r}: use owner, parent or member')
