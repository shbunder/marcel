"""Where the service keeps each member's sign-ins: its own data folder, encrypted with the family's key.

One file per member, named by a hash of the member's id, and one for the family's own settings.
Each file is one Fernet token (AES with an HMAC, from the `cryptography` library) holding, per
connection, the values given, if the sign-in stopped working, when and why, and the entries of
each of its lists:

    {"vault": {"values": {"username": "ben", "password": "..."}, "stopped": {"at": "...", "reason": "..."}}}
    {"ics": {"entries": {"calendars": [{"id": "1f0c9a2b7d3e", "name": "Work", "value": "https://..."}]}}}

Nothing is held in memory between calls: every read goes to the file, so a restart loses nothing.
"""

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

SECRET_KEY = 'MARCEL_KIT_SECRET_KEY'
DATA = 'MARCEL_KIT_DATA'


class KeyChangedError(ValueError):
    """A kept file the key cannot open. The message names the file's full path: for the server's log only."""


class Keep:
    """The sign-ins kept in `folder`/sign-ins, encrypted with `key` (made with `Fernet.generate_key()`).

    `whose` is a member's id, or None for the family's own settings.
    """

    def __init__(self, folder: Path | str, key: bytes | str) -> None:
        self.folder = Path(folder) / 'sign-ins'
        self._fernet = Fernet(key)

    def entry(self, whose: str | None, connection: str) -> dict[str, Any]:
        """What is kept for one member (or, given None, the family) and one connection. Empty if nothing is."""
        return self._read(whose).get(connection, {})

    def put(self, whose: str | None, connection: str, values: dict[str, str]) -> None:
        """Keep these values, in place of any earlier ones and any mark that they stopped working. The lists stay."""
        self._change(whose, connection, {**_lists_in(self.entry(whose, connection)), 'values': values})

    def entries(self, whose: str | None, connection: str, list_id: str) -> list[dict[str, str]]:
        """The entries of one list, each {"id", "name", "value"}, in the order they were added."""
        return self.entry(whose, connection).get('entries', {}).get(list_id, [])

    def put_entries(self, whose: str | None, connection: str, list_id: str, entries: list[dict[str, str]]) -> None:
        """Keep these entries of one list, in place of the earlier ones. Everything else stays."""
        kept = self.entry(whose, connection)
        self._change(whose, connection, {**kept, 'entries': {**kept.get('entries', {}), list_id: entries}})

    def stop(self, whose: str | None, connection: str, reason: str) -> None:
        """Mark the sign-in as stopped working, now, for this reason. The values stay until replaced or removed."""
        at = datetime.now(UTC).isoformat(timespec='seconds')
        self._change(whose, connection, {**self.entry(whose, connection), 'stopped': {'at': at, 'reason': reason}})

    def remove(self, whose: str | None, connection: str) -> None:
        self._change(whose, connection, None)

    def _path(self, whose: str | None) -> Path:
        return self.folder / ('family' if whose is None else hashlib.sha256(whose.encode()).hexdigest())

    def _read(self, whose: str | None) -> dict[str, Any]:
        path = self._path(whose)
        if not path.exists():
            return {}
        try:
            return json.loads(self._fernet.decrypt(path.read_bytes()))
        except InvalidToken:
            raise KeyChangedError(f'{path} cannot be read with {SECRET_KEY}: was the key changed?') from None

    def _change(self, whose: str | None, connection: str, entry: dict[str, Any] | None) -> None:
        record = self._read(whose)
        record.pop(connection, None)
        if entry is not None:
            record[connection] = entry
        # Written beside the old file and then moved over it, so a crash never leaves half a file.
        # mkstemp makes the file readable by the service's own user alone.
        self.folder.mkdir(parents=True, exist_ok=True)
        # Made in the same folder so the move is one step on one disk. Made anywhere else on the same
        # disk, the move works the same, so no test can tell where it was made. KIT-4.
        handle, written = tempfile.mkstemp(dir=self.folder)  # pragma: no mutate
        with os.fdopen(handle, 'wb') as file:
            file.write(self._fernet.encrypt(json.dumps(record).encode()))
        os.replace(written, self._path(whose))


def _lists_in(entry: dict[str, Any]) -> dict[str, Any]:
    return {'entries': entry['entries']} if 'entries' in entry else {}


def keep() -> Keep:
    """The service's sign-ins, as its settings say where and with which key. Stops the start without them."""
    key, folder = os.environ.get(SECRET_KEY), os.environ.get(DATA)
    if not key or not folder:
        raise ValueError(f'this service keeps sign-ins or lists, so it needs {SECRET_KEY} and {DATA}')
    try:
        return Keep(folder, key)
    except ValueError:
        raise ValueError(f'{SECRET_KEY} must be a key made with Fernet.generate_key()') from None
