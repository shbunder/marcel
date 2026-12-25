"""MAR-229: a picture Marcel made in the member's own outputs/ is shown in the conversation, and served only to them.

Marcel writes an SVG or a PNG with its file tools and calls `show_picture`. The app is sent a line for it, kept in
the conversation, and fetches the picture from GET /files/outputs/<name>, which reads only from the outputs/ of
the member whose app token asks.
"""

import struct
import zlib
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from marcel_agent import pictures
from marcel_agent.config import Settings
from marcel_agent.files import MEMBERS
from marcel_agent.pictures import PICTURE, PictureRefusedError, as_png, picture_at, show
from tests.support import app_driver
from tests.support.app_driver import AppDriver, events_in, start_marcel
from tests.unit.test_files import streaming

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><rect width="40" height="20" fill="#3a7"/></svg>'


def png(width: int = 2, height: int = 2, colour: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    """A PNG of one colour."""
    rows = b''.join(b'\0' + bytes(colour) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')


def size_of(picture: bytes) -> tuple[int, int]:
    assert picture.startswith(b'\x89PNG'), picture[:20]
    width, height = struct.unpack('>II', picture[16:24])
    return width, height


@contextmanager
def marcel_with_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AppDriver]:
    """A Marcel whose file tools and endpoints see the same members' folders, as on the home server."""
    (tmp_path / MEMBERS).mkdir()
    monkeypatch.setattr(app_driver, 'members_folder', lambda: tmp_path / MEMBERS)
    with start_marcel(Settings(data_dir=tmp_path)) as driver:
        yield driver


@pytest.fixture
def marcel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[AppDriver]:
    with marcel_with_files(tmp_path, monkeypatch) as driver:
        yield driver


def outputs(marcel: AppDriver, member: str = 'ann') -> Path:
    folder = marcel.conversations.members_dir / member / 'outputs'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def shown(marcel: AppDriver, *calls: tuple[str, dict[str, object]]) -> list[dict[str, Any]]:
    """One turn of Ann's in which Marcel makes these calls; the events the app is sent."""
    with marcel.agent.override(model=streaming(*calls)):
        response = marcel.post_turn('Draw me something', token='ann-app-token')
    assert response.status_code == 200, response.text
    return events_in(response.text)


def lines_in(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event for event in events if event.get('activityType') == PICTURE]


def results_in(events: list[dict[str, Any]]) -> list[str]:
    return [event['content'] for event in events if event['type'] == 'TOOL_CALL_RESULT']


def write_and_show(path: str = 'outputs/chart.svg', content: str = SVG) -> list[tuple[str, dict[str, object]]]:
    return [('write_file', {'path': path, 'content': content}), ('show_picture', {'path': path})]


def test_a_picture_marcel_writes_and_shows_is_announced_to_the_app(marcel: AppDriver) -> None:
    events = shown(marcel, *write_and_show())

    [line] = lines_in(events)
    assert line['type'] == 'ACTIVITY_SNAPSHOT'
    assert line['content'] == {'name': 'chart.svg', 'kind': 'svg', 'address': '/files/outputs/chart.svg?as=png'}
    # Right after the tool's own result, which tells Marcel the member sees it.
    assert events[events.index(line) - 1]['type'] == 'TOOL_CALL_RESULT'
    assert 'The person now sees outputs/chart.svg' in results_in(events)[-1]


def test_the_picture_stays_in_the_conversation_the_app_loads(marcel: AppDriver) -> None:
    shown(marcel, *write_and_show())

    messages = marcel.client.get('/conversation', headers=ANN).json()['messages']
    [line] = [message for message in messages if message.get('activityType') == PICTURE]
    assert line['content']['address'] == '/files/outputs/chart.svg?as=png'
    assert messages[messages.index(line) - 1]['role'] == 'tool'
    # With an id of its own that stays the same from one load to the next.
    again = marcel.client.get('/conversation', headers=ANN).json()['messages']
    assert [message['id'] for message in again] == [message['id'] for message in messages]


def test_the_same_picture_shown_twice_is_two_lines(marcel: AppDriver) -> None:
    events = shown(marcel, *write_and_show(), ('show_picture', {'path': 'outputs/chart.svg'}))

    first, second = lines_in(events)
    assert first['messageId'] != second['messageId']


def test_the_member_gets_their_own_picture_drawn_as_a_png(marcel: AppDriver) -> None:
    shown(marcel, *write_and_show())

    response = marcel.client.get('/files/outputs/chart.svg?as=png', headers=ANN)

    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/png'
    # Drawn wide enough to be sharp on a phone, in the SVG's own proportions.
    assert size_of(response.content) == (pictures.WIDTH, pictures.WIDTH // 2)


def test_the_svg_itself_is_served_so_that_a_browser_runs_nothing_in_it(marcel: AppDriver) -> None:
    (outputs(marcel) / 'chart.svg').write_text(SVG)

    response = marcel.client.get('/files/outputs/chart.svg', headers=ANN)

    assert response.status_code == 200
    assert response.text == SVG
    assert response.headers['content-type'] == 'image/svg+xml'
    assert 'sandbox' in response.headers['content-security-policy']
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['cache-control'] == 'private, no-cache'


def test_a_png_is_served_as_it_is(marcel: AppDriver) -> None:
    (outputs(marcel) / 'photo.png').write_bytes(png())

    for address in ('/files/outputs/photo.png', '/files/outputs/photo.png?as=png'):
        response = marcel.client.get(address, headers=ANN)
        assert (response.status_code, response.content) == (200, png())
        assert response.headers['content-type'] == 'image/png'


def test_a_picture_in_a_folder_of_outputs_is_served_too(marcel: AppDriver) -> None:
    (outputs(marcel) / 'trips').mkdir()
    (outputs(marcel) / 'trips' / 'map.png').write_bytes(png())

    assert marcel.client.get('/files/outputs/trips/map.png', headers=ANN).status_code == 200


def test_another_member_does_not_get_the_picture(marcel: AppDriver) -> None:
    (outputs(marcel) / 'chart.svg').write_text(SVG)
    outputs(marcel, 'ben')

    for address in (
        '/files/outputs/chart.svg',
        '/files/outputs/chart.svg?as=png',
        '/files/outputs/..%2F..%2Fann%2Foutputs%2Fchart.svg',
        '/files/outputs/%2E%2E/%2E%2E/ann/outputs/chart.svg',
    ):
        response = marcel.client.get(address, headers=BEN)
        assert response.status_code == 404, address
        assert response.json() == {'detail': 'There is no such picture.'}


def test_without_an_app_token_no_picture_is_served(marcel: AppDriver) -> None:
    (outputs(marcel) / 'chart.svg').write_text(SVG)

    assert marcel.client.get('/files/outputs/chart.svg').status_code == 401
    assert marcel.client.get('/files/outputs/chart.svg', headers={'Authorization': 'Bearer nobody'}).status_code == 401


def test_nothing_outside_outputs_is_served(marcel: AppDriver) -> None:
    folder = outputs(marcel).parent
    (folder / 'work').mkdir()
    (folder / 'work' / 'draft.png').write_bytes(png())
    (folder / 'inbox').mkdir()
    (folder / 'inbox' / 'scan.png').write_bytes(png())
    # A link in outputs/ to a picture elsewhere leads outside it too.
    (outputs(marcel) / 'link.png').symlink_to(folder / 'work' / 'draft.png')

    for address in (
        '/files/outputs/..%2Fwork%2Fdraft.png',
        '/files/outputs/%2E%2E/inbox/scan.png',
        '/files/outputs/link.png',
        '/files/outputs/%2Fetc%2Fpasswd',
        '/files/outputs/',
    ):
        assert marcel.client.get(address, headers=ANN).status_code == 404, address


def test_only_svg_and_png_are_served(marcel: AppDriver) -> None:
    (outputs(marcel) / 'notes.txt').write_text('private')
    (outputs(marcel) / 'fake.png').write_text('not a picture')

    for address in ('/files/outputs/notes.txt', '/files/outputs/fake.png'):
        assert marcel.client.get(address, headers=ANN).status_code == 404, address


@pytest.mark.parametrize(
    ('path', 'told'),
    [
        ('work/draft.svg', 'outside outputs/'),
        ('chart.svg', 'outside outputs/'),
        ('outputs/../work/draft.svg', 'outside outputs/'),
        ('/etc/passwd', 'outside outputs/'),
        ('outputs//etc/passwd', 'names no file'),
        ('outputs/notes.txt', 'not an SVG or a PNG'),
        ('outputs/missing.svg', 'There is no file outputs/missing.svg'),
    ],
)
def test_marcel_is_told_why_a_picture_cannot_be_shown(marcel: AppDriver, path: str, told: str) -> None:
    (outputs(marcel).parent / 'work').mkdir()
    (outputs(marcel).parent / 'work' / 'draft.svg').write_text(SVG)
    (outputs(marcel) / 'notes.txt').write_text('private')

    events = shown(marcel, ('show_picture', {'path': path}))

    assert told in results_in(events)[-1]
    assert lines_in(events) == []


def test_marcel_is_told_when_its_svg_cannot_be_drawn(marcel: AppDriver) -> None:
    events = shown(marcel, *write_and_show(content='<svg xmlns="http://www.w3.org/2000/svg"'))

    assert 'The SVG cannot be read' in results_in(events)[-1]
    assert lines_in(events) == []


def show_in(folder: Path, name: str, content: bytes) -> tuple[str, dict[str, object]]:
    (folder / 'ann' / 'outputs').mkdir(parents=True, exist_ok=True)
    (folder / 'ann' / 'outputs' / name).write_bytes(content)
    return show(folder, 'ann', f'outputs/{name}')


def test_a_path_is_taken_as_the_file_tools_take_it(tmp_path: Path) -> None:
    for path in ('outputs/chart.svg', './outputs/chart.svg', ' outputs/chart.svg '):
        (tmp_path / 'ann' / 'outputs').mkdir(parents=True, exist_ok=True)
        (tmp_path / 'ann' / 'outputs' / 'chart.svg').write_text(SVG)
        _, line = show(tmp_path, 'ann', path)
        assert line['content'] == {'name': 'chart.svg', 'kind': 'svg', 'address': '/files/outputs/chart.svg?as=png'}


def test_a_png_needs_no_drawing_and_its_address_has_no_question(tmp_path: Path) -> None:
    said, line = show_in(tmp_path, 'My Photo.PNG', png())

    assert said == 'The person now sees outputs/My Photo.PNG in the conversation.'
    assert line['content'] == {'name': 'My Photo.PNG', 'kind': 'png', 'address': '/files/outputs/My%20Photo.PNG'}
    assert line['activityType'] == PICTURE


def test_an_svg_draws_no_file_it_links_to(tmp_path: Path) -> None:
    """A link in an SVG to another member's picture, or any file on the server, is left out (MAR-229)."""
    secret = tmp_path / 'ben' / 'outputs' / 'secret.png'
    secret.parent.mkdir(parents=True)
    secret.write_bytes(png(colour=(255, 0, 0)))
    empty = '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"></svg>'

    for link in (str(secret), '../../ben/outputs/secret.png', f'file://{secret}'):
        linking = (
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="4" height="4">'
            f'<image width="4" height="4" xlink:href="{link}"/><image width="4" height="4" href="{link}"/></svg>'
        )
        assert as_png(linking.encode(), 'svg') == as_png(empty.encode(), 'svg'), link


def test_an_svg_keeps_what_it_holds_itself(tmp_path: Path) -> None:
    import base64

    held = base64.b64encode(png(colour=(255, 0, 0))).decode()
    empty = '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"></svg>'
    holding = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4">'
        '<defs><rect id="r" width="4" height="4" fill="#00f"/></defs>'
        f'<image width="4" height="4" href="data:image/png;base64,{held}"/><use href=" #r" x="2"/></svg>'
    )
    own = '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><use href="#r"/></svg>'

    assert as_png(holding.encode(), 'svg') != as_png(empty.encode(), 'svg')
    assert as_png(own.encode(), 'svg') == as_png(empty.encode(), 'svg')


def test_an_svg_inside_an_svg_is_not_drawn(tmp_path: Path) -> None:
    """It could link a file itself."""
    import base64

    inner = base64.b64encode(SVG.encode()).decode()
    empty = '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"></svg>'
    nested = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4">'
        f'<image width="4" height="4" href="data:image/svg+xml;base64,{inner}"/></svg>'
    )

    assert as_png(nested.encode(), 'svg') == as_png(empty.encode(), 'svg')


@pytest.mark.parametrize(
    ('content', 'told'),
    [
        (b'<html xmlns="http://www.w3.org/1999/xhtml"/>', 'does not start with an <svg>'),
        (b'<svg/>', 'does not start with an <svg>'),
        (b'<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>', 'cannot be read'),
        (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 41"/>', 'more than 4 times taller'),
        (b'<svg xmlns="http://www.w3.org/2000/svg" width="10px" height="41px"/>', 'more than 4 times taller'),
        (b'<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0"/>', 'cannot be drawn'),
    ],
)
def test_an_svg_that_cannot_be_drawn_is_refused(tmp_path: Path, content: bytes, told: str) -> None:
    with pytest.raises(PictureRefusedError, match=told):
        show_in(tmp_path, 'bad.svg', content)


@pytest.mark.parametrize(
    'content',
    [
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 40"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="40" viewBox="0 0 40 10"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="40"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg" width="10"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 0 40" width="10" height="10"/>',
    ],
)
def test_an_svg_up_to_four_times_taller_than_wide_is_drawn(tmp_path: Path, content: bytes) -> None:
    show_in(tmp_path, 'tall.svg', content)


def test_a_picture_larger_than_ten_megabytes_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pictures, 'LARGEST', len(png()) - 1)

    with pytest.raises(PictureRefusedError, match='larger than'):
        show_in(tmp_path, 'big.png', png())
    # Exactly as large is shown.
    show_in(tmp_path, 'big.png', png()[:-1])


def test_a_folder_named_like_a_picture_is_no_picture(tmp_path: Path) -> None:
    (tmp_path / 'ann' / 'outputs' / 'album.png').mkdir(parents=True)

    with pytest.raises(PictureRefusedError, match='There is no file'):
        picture_at(tmp_path, 'ann', 'album.png')


@pytest.mark.parametrize('name', ['', 'a\\b.png', 'a\0.png', '/etc/x.png', '.', 'sub/..'])
def test_a_name_that_names_no_file_in_outputs_is_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(PictureRefusedError):
        picture_at(tmp_path, 'ann', name)
