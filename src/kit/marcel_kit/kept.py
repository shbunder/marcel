"""What the service keeps in its own data folder: each member's sign-ins, and each connector's data.

**Sign-ins**, in `sign-ins/`, encrypted with the family's key. One file per member, named by a
hash of the member's id, and one for the family's own settings. Each file is one Fernet token (AES
with an HMAC, from the `cryptography` library) holding, per connection, the values given, if the
sign-in stopped working, when and why, and the entries of each of its lists; and, under
`marcel/caller`, who the member is, as the service last met them (a connector's own tasks run for
the members the service has met, see tasks.py):

    {"vault": {"values": {"username": "ben", "password": "..."}, "stopped": {"at": "...", "reason": "..."}}}
    {"ics": {"entries": {"calendars": [{"id": "1f0c9a2b7d3e", "name": "Work", "value": "https://..."}]}}}
    {"marcel/caller": {"member": "ben", "role": "member"}}

**A connector's data**, in `connectors/<connector>/`: a `Folder` per member (named by the same hash)
or `family`, which the connector's tasks and tools keep what they fetched in. Plain files, readable
by the service's own user alone. Switching a connection off removes the member's folder.

Nothing is held in memory between calls: every read goes to the file, so a restart loses nothing.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from marcel_kit.caller import Caller

_log = logging.getLogger('marcel_kit')

SECRET_KEY = 'MARCEL_KIT_SECRET_KEY'
DATA = 'MARCEL_KIT_DATA'
CALLER = 'marcel/caller'
"""Who a member's file belongs to. A connector's id has no slash, so it never clashes with one."""
_A_MEMBER_FILE = re.compile(r'[0-9a-f]{64}')


class KeyChangedError(ValueError):
    """A kept file the key cannot open. The message names the file's full path: for the server's log only."""


class Keep:
    """The sign-ins kept in `folder`/sign-ins, encrypted with `key` (made with `Fernet.generate_key()`).

    `whose` is a member's id, or None for the family's own settings.
    """

    def __init__(self, folder: Path | str, key: bytes | str) -> None:
        self.data = Path(folder)
        self.folder = self.data / 'sign-ins'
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
        """Forget the member's (or the family's) sign-in and entries for one connection, and its data folder."""
        self._change(whose, connection, None)
        shutil.rmtree(self.folder_of(whose, connection).path, ignore_errors=True)

    def meet(self, caller: Caller) -> None:
        """Write down who the member is and their role, if that changed since the service last met them."""
        record = self._read(caller.member)
        met = {'member': caller.member, 'role': caller.role}
        if record.get(CALLER) != met:
            self._write(caller.member, {**record, CALLER: met})

    def met(self) -> list[Caller]:
        """Every member the service has met, by id, with their role as last met.

        A member's file that cannot be read is left out, and named in the server's log: the others still count.
        """
        found: list[Caller] = []
        for path in sorted(self.folder.glob('*')):
            if not _A_MEMBER_FILE.fullmatch(path.name):
                continue
            try:
                record = self._read_file(path)
            except KeyChangedError as error:
                _log.error(str(error))
                continue
            if CALLER in record:
                found.append(Caller(**record[CALLER]))
        return sorted(found, key=lambda caller: caller.member)

    def files(self) -> list[Path]:
        """Every kept file: one per member, and the family's."""
        names = (path for path in sorted(self.folder.glob('*')) if path.is_file())
        return [path for path in names if path.name == _file_name(None) or _A_MEMBER_FILE.fullmatch(path.name)]

    def opens(self, path: Path) -> bool:
        """Whether the key opens this kept file."""
        try:
            self._fernet.decrypt(path.read_bytes())
        except InvalidToken:
            return False
        return True

    def folder_of(self, whose: str | None, connection: str) -> 'Folder':
        """The data folder of one connector, for one member (or, given None, the family)."""
        return Folder(self.data / 'connectors' / connection / _file_name(whose))

    def _path(self, whose: str | None) -> Path:
        return self.folder / _file_name(whose)

    def _read(self, whose: str | None) -> dict[str, Any]:
        path = self._path(whose)
        return self._read_file(path) if path.exists() else {}

    def _read_file(self, path: Path) -> dict[str, Any]:
        try:
            return json.loads(self._fernet.decrypt(path.read_bytes()))
        except InvalidToken:
            raise KeyChangedError(f'{path} cannot be read with {SECRET_KEY}: was the key changed?') from None

    def _change(self, whose: str | None, connection: str, entry: dict[str, Any] | None) -> None:
        record = self._read(whose)
        record.pop(connection, None)
        if entry is not None:
            record[connection] = entry
        self._write(whose, record)

    def _write(self, whose: str | None, record: dict[str, Any]) -> None:
        write_whole(self._path(whose), self._fernet.encrypt(json.dumps(record).encode()))


def write_whole(path: Path, content: bytes, *, make_folder: bool = True) -> None:
    """Write a file beside the old one and then move it over, so a crash never leaves half a file.

    mkstemp makes the file readable by the service's own user alone, and its folder is made so too,
    unless told not to make it.
    """
    if make_folder:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Made in the same folder so the move is one step on one disk. Made anywhere else on the same
    # disk, the move works the same, so no test can tell where it was made. KIT-4.
    handle, written = tempfile.mkstemp(dir=path.parent)  # pragma: no mutate
    try:
        with os.fdopen(handle, 'wb') as file:
            file.write(content)
            # On the disk before the move, so a power cut cannot leave an empty file in its place.
            file.flush()
            os.fsync(file.fileno())
        os.replace(written, path)
    except OSError:
        os.unlink(written)
        raise


def _file_name(whose: str | None) -> str:
    return 'family' if whose is None else hashlib.sha256(whose.encode()).hexdigest()


def _lists_in(entry: dict[str, Any]) -> dict[str, Any]:
    return {'entries': entry['entries']} if 'entries' in entry else {}


class Folder:
    """A connector's data folder, for one member or the family: what its tasks fetched, for its tools to read.

    `read` and `write` keep one JSON value under a plain file name, such as "transactions.json";
    a file is written whole or not at all. `path` is the folder itself, for anything else.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    def read(self, name: str) -> Any:
        """The value kept under `name`, or None when nothing is."""
        file = self._file(name)
        return json.loads(file.read_bytes()) if file.exists() else None

    def write(self, name: str, value: Any) -> None:
        """Keep `value` under `name`, in place of what was kept there.

        The folder is not made again: one removed while a task was running (the member switched the
        connection off) stays removed, and the write fails.
        """
        # False and None both leave the folder unmade: no test can tell. KIT-13.
        write_whole(self._file(name), json.dumps(value).encode(), make_folder=False)  # pragma: no mutate

    def _file(self, name: str) -> Path:
        if not _PLAIN_NAME.fullmatch(name):
            raise ValueError(f'{name!r} must be a plain file name: letters, digits, - _ and ., not starting with .')
        return self.path / name


_PLAIN_NAME = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}')


def keep() -> Keep:
    """The service's sign-ins, as its settings say where and with which key. Stops the start without them."""
    key, folder = os.environ.get(SECRET_KEY), os.environ.get(DATA)
    if not key or not folder:
        raise ValueError(f'this service keeps sign-ins, lists or data, so it needs {SECRET_KEY} and {DATA}')
    try:
        return Keep(folder, key)
    except ValueError:
        raise ValueError(f'{SECRET_KEY} must be a key made with Fernet.generate_key()') from None
