"""Every connector has an icon, a PNG in its own folder, which any MCP client gets as the standard `icons`."""

import base64
import importlib
import os
from pathlib import Path
from typing import Any

import pytest

from marcel_kit import Connector, DeclarationError, Service, serve
from marcel_kit.browser import ICON, browser
from marcel_kit.testing import Mode, connect

pytestmark = pytest.mark.anyio

KIT = Path(__file__).resolve().parents[1]
PNG = Path(__file__).with_name('icon.png')


async def icons_at(service: Service, path: str, mode: Mode = 'auto') -> list[dict[str, Any]]:
    """The icons the service at this address says it has, exactly as they arrive."""
    async with connect(service, path, mode) as client:
        assert client.server_info is not None
        return [icon.model_dump(by_alias=True, exclude_none=True) for icon in client.server_info.icons or []]


def sent(file: Path) -> list[dict[str, Any]]:
    """What a client should get for this PNG: the picture itself, so it has nothing more to fetch."""
    picture = base64.b64encode(file.read_bytes()).decode()
    return [{'src': f'data:image/png;base64,{picture}', 'mimeType': 'image/png'}]


def refusal(png: Any) -> str:
    with pytest.raises(DeclarationError) as refused:
        Connector('media', 'Films and series', for_='everyone', png=png)
    return str(refused.value)


# 'legacy' is the older handshake, which Claude's apps use today.
@pytest.mark.parametrize('mode', ['auto', 'legacy'])
@pytest.mark.parametrize('connector', ['media', 'notes', 'admin', 'vault'])
async def test_each_address_sends_its_connectors_png_as_the_standard_icon(
    service: Service, connector: str, mode: Mode
) -> None:
    assert await icons_at(service, f'/mcp/{connector}', mode) == sent(KIT / 'example' / f'{connector}.png')


@pytest.mark.parametrize('connector', ['mail', 'calendar', 'contacts', 'school', 'files', 'shopping', 'home', 'bank'])
async def test_the_made_up_familys_connectors_send_theirs(connector: str) -> None:
    family = importlib.reload(importlib.import_module('made_up_family.service')).service

    assert await icons_at(family, f'/mcp/{connector}') == sent(KIT / 'made_up_family' / f'{connector}.png')


async def test_the_address_for_everything_sends_the_main_connectors_icon() -> None:
    notes = Connector('notes', 'Notes', for_='everyone', png=KIT / 'example' / 'notes.png')
    media = Connector('media', 'Films', for_='everyone', png=KIT / 'example' / 'media.png', main=True)

    assert await icons_at(serve('test-family', notes, media, kit=1), '/mcp') == sent(KIT / 'example' / 'media.png')


async def test_without_a_main_connector_the_address_for_everything_sends_the_first_ones_icon() -> None:
    notes = Connector('notes', 'Notes', for_='everyone', png=KIT / 'example' / 'notes.png')
    media = Connector('media', 'Films', for_='everyone', png=KIT / 'example' / 'media.png')

    assert await icons_at(serve('test-family', notes, media, kit=1), '/mcp') == sent(KIT / 'example' / 'notes.png')


async def test_a_service_without_connectors_has_no_icon_and_still_answers() -> None:
    assert await icons_at(serve('test-family', kit=1), '/mcp') == []


def test_a_connector_without_a_png_is_refused_saying_how_to_give_one() -> None:
    with pytest.raises(DeclarationError) as refused:
        Connector('media', 'Films and series', for_='everyone')

    assert str(refused.value) == (
        "connector 'media': needs png=, its icon as a PNG file beside its code: Path(__file__).with_name('media.png')"
    )


def test_a_png_that_is_not_there_is_refused_naming_the_file(tmp_path: Path) -> None:
    missing = tmp_path / 'media.png'

    assert refusal(missing) == f"connector 'media': its icon {missing} is missing or cannot be read"


def test_a_folder_in_place_of_the_png_is_refused(tmp_path: Path) -> None:
    assert refusal(tmp_path) == f"connector 'media': its icon {tmp_path} is missing or cannot be read"


@pytest.mark.parametrize(
    'content',
    [
        pytest.param(b'', id='empty'),
        pytest.param(b'<svg xmlns="http://www.w3.org/2000/svg"/>', id='an SVG'),
        pytest.param(b'\xff\xd8\xff\xe0\x00\x10JFIF' + b'\x00' * 40, id='a JPEG named .png'),
        pytest.param(PNG.read_bytes()[:8], id='only the first bytes of a PNG'),
        pytest.param(b'\n' + PNG.read_bytes(), id='a PNG that does not start at the start'),
    ],
)
def test_a_file_that_is_not_a_png_is_refused_whatever_its_name(tmp_path: Path, content: bytes) -> None:
    file = tmp_path / 'media.png'
    file.write_bytes(content)

    assert refusal(file) == f"connector 'media': its icon {file} is not a PNG image"


def test_the_path_may_be_given_as_text() -> None:
    assert Connector('media', 'Films', for_='everyone', png=str(PNG)).png == PNG.read_bytes()


def test_the_browsers_icon_is_found_by_its_exact_name() -> None:
    # A Mac finds a file whatever the capitals of its name; the home server's disk does not.
    assert ICON.name in os.listdir(ICON.parent)
    assert browser().png == ICON.read_bytes()
