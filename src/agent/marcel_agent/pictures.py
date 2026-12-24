"""A picture Marcel made, in the member's own outputs/, shown in the conversation (MAR-229).

Marcel writes an SVG or a PNG with its file tools and shows it with `show_picture`. The app is sent a
line for it, an AG-UI activity of type `picture`, kept with the tool's result in the conversation like a
job's line. The app then fetches it from GET /files/outputs/<name>, which reads only from the outputs/
of the member whose app token asks. An SVG is drawn into a PNG for the app: a phone shows no SVG, and
Photos keeps no SVG.
"""

import re
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from xml.etree import ElementTree

import defusedxml.ElementTree
import resvg_py
from defusedxml import DefusedXmlException

from marcel_agent.files import folder_of

PICTURE = 'picture'
"""The activity type of a picture's line for the app."""

OUTPUTS = 'outputs'

Kind = Literal['svg', 'png']
KINDS: dict[str, Kind] = {'.svg': 'svg', '.png': 'png'}
MEDIA_TYPES: dict[Kind, str] = {'svg': 'image/svg+xml', 'png': 'image/png'}

LARGEST = 10 * 1024 * 1024
"""The largest picture shown, in bytes."""

WIDTH = 1200
"""How wide an SVG is drawn for the app, in pixels: sharp on a phone held either way."""

_TALLEST = 4
"""An SVG may be at most this many times taller than wide: one taller would be drawn far too large."""

_PNG_START = b'\x89PNG\r\n\x1a\n'

# The only pictures an SVG may hold from elsewhere: written into it. A link to a file would draw that file,
# whatever folder it is in, and an SVG inside one could link a file itself.
_HELD = ('data:image/png', 'data:image/jpeg', 'data:image/gif', 'data:image/webp')


class PictureRefusedError(Exception):
    """Said to Marcel, or answered to the app as not found: the picture cannot be shown."""


def picture_at(members_dir: Path, member_id: str, name: str) -> tuple[Path, Kind]:
    """The file `name` in the member's own outputs/, and its kind. Refused when it is outside outputs/, also
    through a link; when it is not an SVG or a PNG; and when there is no such file."""
    outputs = (folder_of(members_dir, member_id) / OUTPUTS).resolve()
    if not name or name.startswith('/') or '\\' in name or '\0' in name:
        raise PictureRefusedError(f'`{name}` names no file in outputs/.')
    path = (outputs / name).resolve()
    if not path.is_relative_to(outputs) or path == outputs:
        raise PictureRefusedError(f'`{name}` is outside outputs/. Only pictures in outputs/ can be shown.')
    if (kind := KINDS.get(path.suffix.lower())) is None:
        raise PictureRefusedError(f'`{name}` is not an SVG or a PNG. Only those can be shown.')
    if not path.is_file():
        raise PictureRefusedError(f'There is no file outputs/{name}. Write it first.')
    return path, kind


def read_picture(path: Path, kind: Kind) -> bytes:
    """The picture's own bytes, when it is what its name says and not too large."""
    if path.stat().st_size > LARGEST:
        raise PictureRefusedError(f'The picture is larger than {LARGEST // (1024 * 1024)} MB.')
    data = path.read_bytes()
    if kind == 'png' and not data.startswith(_PNG_START):
        raise PictureRefusedError('The file is not a PNG, though its name says so.')
    return data


def as_png(data: bytes, kind: Kind) -> bytes:
    """The picture as a PNG for the app. An SVG is drawn WIDTH pixels wide, without anything it links to."""
    if kind == 'png':
        return data
    try:
        return resvg_py.svg_to_bytes(svg_string=_held_only(data), width=WIDTH)
    except ValueError as broken:
        raise PictureRefusedError(f'The SVG cannot be drawn: {broken}') from broken


def _held_only(svg: bytes) -> str:
    """The SVG without its links to anything outside it. It may refer to its own parts (`#id`), and hold a
    picture written into it."""
    try:
        root = defusedxml.ElementTree.fromstring(svg)
    except (ElementTree.ParseError, DefusedXmlException) as broken:
        raise PictureRefusedError(f'The SVG cannot be read: {broken}') from broken
    if root.tag != '{http://www.w3.org/2000/svg}svg':
        raise PictureRefusedError('The file is not an SVG: it does not start with an <svg> element.')
    if (tallness := _tallness(root)) is not None and tallness > _TALLEST:
        raise PictureRefusedError(f'The SVG is more than {_TALLEST} times taller than wide.')
    for element in root.iter():
        for attribute, value in list(element.attrib.items()):
            if attribute.rsplit('}', 1)[-1] == 'href' and not _held_or_own(value):
                del element.attrib[attribute]
    return ElementTree.tostring(root, encoding='unicode')


def _held_or_own(link: str) -> bool:
    link = link.strip()
    return link.startswith('#') or link.lower().startswith(_HELD)


_NUMBER = re.compile(r'\s*([0-9]*\.?[0-9]+)')


def _tallness(root: ElementTree.Element) -> float | None:
    """Height divided by width, from the viewBox or else from width and height; None when they do not say."""
    box = [float(number) for number in re.findall(r'-?[0-9]*\.?[0-9]+', root.get('viewBox', ''))]
    if len(box) == 4:
        width, height = box[2], box[3]
    else:
        sizes = [_NUMBER.match(root.get(side, '')) for side in ('width', 'height')]
        if not all(sizes):
            return None
        width, height = (float(size.group(1)) for size in sizes if size)
    return height / width if width > 0 else None


def address_of(name: str, kind: Kind) -> str:
    """Where the app fetches the picture, as a PNG."""
    address = f'/files/{OUTPUTS}/{quote(name)}'
    return f'{address}?as=png' if kind == 'svg' else address


def picture_line(name: str, kind: Kind) -> dict[str, object]:
    """A picture's line for the app, as an AG-UI activity: sent with the tool's result and kept with it in
    the conversation, never sent to the model. A new id each time: the same file can be shown twice."""
    return {
        'type': 'ACTIVITY_SNAPSHOT',
        'messageId': f'picture-{uuid.uuid4().hex}',
        'activityType': PICTURE,
        'content': {'name': name, 'kind': kind, 'address': address_of(name, kind)},
    }


def show(members_dir: Path, member_id: str, path: str) -> tuple[str, dict[str, object]]:
    """What `show_picture` says to Marcel and the line it sends the app, for `path` as Marcel names it
    (outputs/chart.svg). The picture is drawn once here, so a broken one is told to Marcel, not the member."""
    # Relative to the member's folder, as with the file tools.
    path = path.strip().removeprefix('./')
    if not path.startswith(f'{OUTPUTS}/'):
        raise PictureRefusedError(f'`{path}` is outside outputs/. Only pictures in outputs/ can be shown.')
    name = path.removeprefix(f'{OUTPUTS}/')
    file, kind = picture_at(members_dir, member_id, name)
    as_png(read_picture(file, kind), kind)
    return f'The person now sees outputs/{name} in the conversation.', picture_line(name, kind)
