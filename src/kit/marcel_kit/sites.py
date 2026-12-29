"""The sites a member keeps a password for, so that the browser signs in there by itself (MAR-359, ADR-031 point 1).

Per member and per site: the user name and the password, the exact names the member said yes to, the sign-in page,
what set-up learned of its sendings, the session (cookies and what the pages keep), and how the last sign-ins went.
The member is known from the signed note, never from what the AI says.

**Where.** In `sites/` of the service's data folder, one file per member, named by a hash of the member's id. Each is
encrypted (Fernet) with a key made from the family's key and a random salt that lies in that folder. The backup skips
the folder (backup.py), so a backup holds neither a password, a session, nor what opens them: after the server is lost,
each member types their passwords again (the owner's answer to question 77).

**What the encryption protects against:** a loose copy of a file. **Not against** whoever controls the server: the
key lies on it.

**How long.** A password stays until the member forgets it (the owner's answer to question 78). A session that was not
used for 30 days goes; Marcel then signs in again.

**When it signs in, and when it stops.** "Tried" is written before the password may go, so a restart in the middle
counts as a wrong try. One wrong try, and the password is not used again until the member types it anew. Two in a row,
and no new password is taken for an hour. At most three sign-ins in a day.
"""

import base64
import dataclasses
import hashlib
import json
import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from marcel_kit.kept import DATA, SECRET_KEY, KeyChangedError, write_whole

FOLDER = 'sites'
_SALT = 'salt'
SESSION_DAYS = 30
_DAY = 24 * 3600.0
WAIT = 3600.0
"""Seconds after a second refusal in a row before a new password is taken."""
A_DAY = 3
"""The most sign-ins at one site in a day."""

READY, TYPE_AGAIN, WAITS, ON_A_PAGE, CODE = 'ready', 'type-again', 'wait', 'password-on-a-page', 'code'


def site_id(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:12]


@dataclasses.dataclass
class Site:
    """One kept site. `name`: the host the member gave. `names`: those they said yes to, where the password may go
    and the pages around it may be. `page`: the sign-in page, without what follows a question mark."""

    name: str
    page: str
    names: list[str]
    user: str
    password: str = dataclasses.field(repr=False)
    sendings: list[dict[str, Any]]
    """What set-up learned, as `password.Learned.told` writes it, in their order."""
    session: dict[str, Any] | None = dataclasses.field(default=None, repr=False)
    """The browser's cookies and what the pages kept, as Playwright gives them."""
    refusals: int = 0
    """Wrong tries in a row."""
    stopped: str | None = None
    """Why it does not sign in until the member types the password again: `type-again` or `password-on-a-page`."""
    waits_until: float | None = None
    trying: float | None = None
    """When the password was last let go and no outcome is known yet."""
    sign_ins: list[float] = dataclasses.field(default_factory=list[float])
    used: float = dataclasses.field(default_factory=time.time)
    code: bool = False
    """Whether the site asks for a code now, which the member types in the app."""

    @property
    def id(self) -> str:
        return site_id(self.name)

    def state(self, now: float) -> str:
        if self.stopped is not None:
            return WAITS if self.waits_until is not None and now < self.waits_until else self.stopped
        return CODE if self.code else READY

    def may_sign_in(self, now: float) -> bool:
        """Whether a sign-in may be tried now: not stopped, and fewer than three in the last day."""
        return self.stopped is None and len(self.today(now)) < A_DAY

    def today(self, now: float) -> list[float]:
        return [at for at in self.sign_ins if now - at < _DAY]

    def tried(self, now: float) -> None:
        """Written before the password may go: a try is spent unless it is known that nothing went."""
        self.trying, self.sign_ins = now, [*self.today(now), now]

    def nothing_went(self) -> None:
        self.trying = None
        if self.sign_ins:
            self.sign_ins.pop()

    def went(self, *, signed_in: bool, now: float) -> None:
        """How the try went. Every outcome but signed in is a wrong one."""
        self.trying, self.code = None, False
        if signed_in:
            self.refusals = 0
            return
        self.refusals += 1
        self.stopped = TYPE_AGAIN
        self.session = None
        if self.refusals >= 2:
            self.waits_until = now + WAIT

    def shown(self, now: float) -> dict[str, Any]:
        """As the app shows it: never the password, nor the session."""
        waits = self.waits_until if self.state(now) == WAITS else None
        return {
            'id': self.id,
            'name': self.name,
            'signInNames': self.names,
            'userName': self.user,
            'state': self.state(now),
            'waitUntil': None if waits is None else _iso(waits),
        }


def _iso(at: float) -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(at))


class NotTakenError(Exception):
    """A new password that is not taken now. The text is for the member."""


class Sites:
    """The kept sites of every member, in `data`/sites, encrypted with a key made from the family's `key`."""

    def __init__(self, data: Path | str, key: bytes | str, *, now: Callable[[], float] = time.time) -> None:
        self.folder = Path(data) / FOLDER
        self._family = key.encode() if isinstance(key, str) else key
        Fernet(self._family)
        self._fernet: Fernet | None = None
        self.now = now

    def all_of(self, member: str) -> list[Site]:
        """The member's sites, with every session that was not used for 30 days gone."""
        found = [Site(**told) for told in self._read(member)]
        if any(self._old(site) for site in found):
            for site in found:
                if self._old(site):
                    site.session = None
            self._write(member, found)
        return found

    def _old(self, site: Site) -> bool:
        return site.session is not None and self.now() - site.used > SESSION_DAYS * _DAY

    def get(self, member: str, wanted: str) -> Site | None:
        """One of the member's sites, by its id or its name."""
        return next((site for site in self.all_of(member) if wanted in (site.id, site.name)), None)

    def keep(self, member: str, site: Site) -> None:
        """Keep it, in place of the member's site of the same name."""
        others = [kept for kept in self.all_of(member) if kept.name != site.name]
        self._write(member, [*others, site])

    def forget(self, member: str, wanted: str) -> bool:
        """Delete everything of that site. Whether there was one."""
        kept = self.all_of(member)
        left = [site for site in kept if wanted not in (site.id, site.name)]
        self._write(member, left)
        return len(left) < len(kept)

    def forget_old_sessions(self) -> None:
        """Every member's sessions that were not used for 30 days go."""
        for path in sorted(self.folder.glob('*')):
            if path.name != _SALT:
                self._write_file(path, [self._unused(Site(**told)) for told in self._read_file(path)])

    def _unused(self, site: Site) -> dict[str, Any]:
        if self._old(site):
            site.session = None
        return dataclasses.asdict(site)

    def new_password(self, member: str, wanted: str, password: str) -> Site:
        """The member typed the password again. Not taken within an hour of a second refusal in a row."""
        site = self.get(member, wanted)
        if site is None:
            raise KeyError(wanted)
        if site.state(self.now()) == WAITS:
            raise NotTakenError('wait')
        site.password, site.stopped, site.waits_until, site.trying, site.session = password, None, None, None, None
        self.keep(member, site)
        return site

    def files(self) -> list[Path]:
        return [path for path in sorted(self.folder.glob('*')) if path.name != _SALT]

    def _path(self, member: str) -> Path:
        return self.folder / hashlib.sha256(member.encode()).hexdigest()

    def _key(self) -> Fernet:
        if self._fernet is None:
            salt_file = self.folder / _SALT
            if not salt_file.exists():
                write_whole(salt_file, secrets.token_bytes(16))
            made = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt_file.read_bytes(), info=b'marcel-kit sites')
            self._fernet = Fernet(base64.urlsafe_b64encode(made.derive(self._family)))
        return self._fernet

    def _read(self, member: str) -> list[dict[str, Any]]:
        path = self._path(member)
        return self._read_file(path) if path.exists() else []

    def _read_file(self, path: Path) -> list[dict[str, Any]]:
        try:
            return json.loads(self._key().decrypt(path.read_bytes()))
        except InvalidToken:
            raise KeyChangedError(f'{path} cannot be read with {SECRET_KEY}: was the key changed?') from None

    def _write(self, member: str, sites: list[Site]) -> None:
        self._write_file(self._path(member), [dataclasses.asdict(site) for site in sites])

    def _write_file(self, path: Path, sites: list[dict[str, Any]]) -> None:
        if not sites:
            path.unlink(missing_ok=True)
            return
        write_whole(path, self._key().encrypt(json.dumps(sites).encode()))


def sites() -> Sites:
    """The kept sites, where the service's settings say, with its key. Raises ValueError without them."""
    key, folder = os.environ.get(SECRET_KEY), os.environ.get(DATA)
    if not key or not folder:
        raise ValueError(f'keeping passwords for sites needs {SECRET_KEY} and {DATA}')
    return Sites(folder, key)
