"""The photos and files a member sends with a message (MAR-242).

They arrive inside the message, as AG-UI image and document parts that carry their bytes. Before a turn begins each
one is checked: a kind Marcel takes, no larger than it takes, at most a few in one message. Then it is kept in the
member's inbox/, named by a checksum of its bytes, so the same photo sent twice is kept once. The message goes on to
the model as it came; the conversation's own database keeps the bytes the model is sent again.

The app is shown each one by its address, `/files/inbox/<name>`, not by its bytes: a conversation with many photos
would otherwise be loaded whole on every start. Only the member whose inbox it is can read it there.
"""

import base64
import binascii
import hashlib
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ag_ui.core import DataSource, DocumentPart, ImagePart, RunAgentInput, TextPart, UrlSource, UserMessage
from pydantic import ValidationError

from marcel_agent.files import write_whole
from marcel_agent.words import Said

INBOX = 'inbox'

ADDRESS = '/files/inbox/'
"""Where the app reads a photo or file of the member's inbox, followed by its name."""

KINDS = {
    'image/jpeg': 'jpg',
    'image/png': 'png',
    'image/gif': 'gif',
    'image/webp': 'webp',
    'application/pdf': 'pdf',
}
"""What Marcel takes, and the ending its file gets: the photos and documents every major model reads."""

_MEDIA_TYPES = {ending: media_type for media_type, ending in KINDS.items()}

LARGEST_WORDS = 4 * 1024 * 1024
"""The most bytes the words of one request may bring (MAR-203, MAR-343), as UTF-8. The app sets no limit to a message,
so this is what the largest model window holds: a million tokens, about four million letters. A longer message could
not be answered."""

LARGEST_FILE = 5 * 1024 * 1024
"""The most bytes one photo or file may have: the largest photo Claude takes. A scan of ten pages fits."""

MOST_FILES = 5
"""The most photos and files one message may carry."""

LARGEST_ALL = MOST_FILES * LARGEST_FILE
"""The most bytes the photos and files of one message bring, before they are written as text in the request."""

TOO_LARGE = Said(
    'This file is larger than 5 MB, so Marcel cannot take it. Send a smaller one.',
    'Dit bestand is groter dan 5 MB, dus Marcel kan het niet aannemen. Stuur een kleiner bestand.',
)
TOO_MANY = Said(
    'A message can carry at most 5 photos or files. Send the rest in another one.',
    "Een bericht kan hoogstens 5 foto's of bestanden meenemen. Stuur de rest in een volgend bericht.",
)
UNKNOWN_KIND = Said(
    'Marcel takes photos (JPEG, PNG, GIF or WebP) and PDF files. This one is another kind, so it was not sent.',
    "Marcel neemt foto's (JPEG, PNG, GIF of WebP) en pdf-bestanden aan. Dit is een andere soort, dus het is niet "
    'verstuurd.',
)
TOO_LONG = Said(
    'This message is longer than Marcel can read at once, about 4 MB of text. Send it in shorter parts.',
    'Dit bericht is langer dan Marcel in één keer kan lezen, ongeveer 4 MB tekst. Stuur het in kortere delen.',
)
UNREADABLE = Said(
    'This photo or file could not be read, so it was not sent. Try it again.',
    'Deze foto of dit bestand kon niet gelezen worden, dus het is niet verstuurd. Probeer het opnieuw.',
)

_NAME = re.compile(r'[0-9a-f]{32}\.(' + '|'.join(KINDS.values()) + ')')


class RefusedError(Exception):
    """A photo or file Marcel does not take. `status` is the HTTP status, `said` what the member is told, in both
    languages (MAR-250); the error's own text is the English."""

    def __init__(self, status: int, said: Said) -> None:
        super().__init__(said.en)
        self.status = status
        self.said = said


@dataclass(frozen=True)
class Attachment:
    """One photo or file, checked, by the name it is kept under."""

    name: str
    data: bytes


def taken_from(body: bytes) -> list[Attachment]:
    """The photos and files of the member's messages in a turn's request, checked. Raises RefusedError for one Marcel
    does not take, and for words longer than LARGEST_WORDS together (MAR-343). A request that is no valid turn holds
    none: the model library refuses it as before."""
    try:
        run = RunAgentInput.model_validate_json(body)
    except ValidationError:
        return []
    messages = [message for message in run.messages if isinstance(message, UserMessage)]
    if _bytes_of_words(messages) > LARGEST_WORDS:
        raise RefusedError(413, TOO_LONG)
    parts = [part for message in messages for part in _parts_of(message)]
    if len(parts) > MOST_FILES:
        raise RefusedError(413, TOO_MANY)
    return [_checked(part) for part in parts]


def _bytes_of_words(messages: Sequence[UserMessage]) -> int:
    """How many bytes the words of these messages take together, as UTF-8."""
    return sum(len(words.encode()) for message in messages for words in _words_in(message))


def _words_in(message: UserMessage) -> Iterator[str]:
    """Every part of a message that is words."""
    content = message.content
    if isinstance(content, str):
        yield content
    else:
        yield from (part.text for part in content if isinstance(part, TextPart))


def _parts_of(message: UserMessage) -> Iterator[Any]:
    """Every part of a message that is not words."""
    content = message.content
    if not isinstance(content, str):
        yield from (part for part in content if not isinstance(part, TextPart))


def _checked(part: Any) -> Attachment:
    # A photo or file by its address would have the server fetch it; only one sent along is taken.
    if not isinstance(part, ImagePart | DocumentPart) or not isinstance(part.source, DataSource):
        raise RefusedError(415, UNKNOWN_KIND)
    ending = KINDS.get(part.source.mime_type)
    if ending is None:
        raise RefusedError(415, UNKNOWN_KIND)
    try:
        data = base64.b64decode(part.source.value, validate=True)
    except (binascii.Error, ValueError):
        raise RefusedError(422, UNREADABLE) from None
    if len(data) > LARGEST_FILE:
        raise RefusedError(413, TOO_LARGE)
    if not _is(data, ending):
        # Said to be one kind and another inside: the model would refuse the whole turn.
        raise RefusedError(415, UNKNOWN_KIND)
    return Attachment(name_of(data, ending), data)


def _is(data: bytes, ending: str) -> bool:
    """Whether the bytes begin as a file of this kind does."""
    if ending == 'webp':
        return data[:4] == b'RIFF' and data[8:12] == b'WEBP'
    starts = {
        'jpg': (b'\xff\xd8\xff',),
        'png': (b'\x89PNG\r\n\x1a\n',),
        'gif': (b'GIF87a', b'GIF89a'),
        'pdf': (b'%PDF-',),
    }
    return data.startswith(starts[ending])


def name_of(data: bytes, ending: str) -> str:
    """The name a photo or file is kept under: its checksum, so the same bytes always get the same name."""
    return f'{hashlib.sha256(data).hexdigest()[:32]}.{ending}'


def keep(folder: Path, attachments: Sequence[Attachment]) -> None:
    """Keeps each one in the member's inbox/, closed to everyone but the service user. One kept before stays."""
    if not attachments:
        return
    inbox = folder / INBOX
    for made in (folder, inbox):
        made.mkdir(mode=0o700, exist_ok=True)
    for attachment in attachments:
        path = inbox / attachment.name
        if not path.exists():
            write_whole(path, attachment.data)


def kept(folder: Path, name: str) -> tuple[Path, str] | None:
    """The file of the member's inbox with this name and its media type, or None when there is none. Only a name this
    module gives is looked for, so no other file in the folder can be reached by it."""
    named = _NAME.fullmatch(name)
    if named is None:
        return None
    path = folder / INBOX / name
    if not path.is_file() or path.is_symlink():
        return None
    return path, _MEDIA_TYPES[named.group(1)]


def shown_by_address(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The parts of a member's message as the app is shown them: a photo or file by its address in the inbox, not by
    its bytes. Words, and anything else, as they are."""
    return [_by_address(part) for part in content]


def _by_address(part: dict[str, Any]) -> dict[str, Any]:
    source = part.get('source')
    if not isinstance(source, dict) or source.get('type') != 'data':
        return part
    mime_type = source.get('mimeType')
    if mime_type not in KINDS:
        return part
    data = base64.b64decode(source['value'])
    address = UrlSource(value=ADDRESS + name_of(data, KINDS[mime_type]), mime_type=mime_type)
    return {**part, 'source': address.model_dump(by_alias=True)}
