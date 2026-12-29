"""A photo or a file the member sends with a message (MAR-242): kept in their inbox/, sent to the model, shown again
by GET /conversation, readable by them alone, and refused plainly when it is too large or of a kind Marcel does not
take."""

import base64
import json
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.messages import BinaryContent, ModelRequest, UserPromptPart

from marcel_agent.api import LARGEST_BODY
from marcel_agent.attachments import LARGEST_ALL, LARGEST_FILE, LARGEST_WORDS, MOST_FILES, TOO_LONG, taken_from
from marcel_agent.backup import back_up
from tests.support.app_driver import AppDriver, reply_text

PHOTO = b'\xff\xd8\xff\xe0' + b'a photo of the fridge' * 10
PDF = b'%PDF-1.7\n' + b'a scanned letter from school' * 10
PNG = b'\x89PNG\r\n\x1a\n' + b'a screenshot'
ZIP = b'PK\x03\x04' + b'an archive'


def media(kind: str, data: bytes, mime_type: str) -> dict[str, Any]:
    return {'type': kind, 'source': {'type': 'data', 'value': base64.b64encode(data).decode(), 'mimeType': mime_type}}


def photo(data: bytes = PHOTO, mime_type: str = 'image/jpeg') -> dict[str, Any]:
    return media('image', data, mime_type)


def pdf(data: bytes = PDF) -> dict[str, Any]:
    return media('document', data, 'application/pdf')


def body(*parts: dict[str, Any]) -> dict[str, Any]:
    return {
        'threadId': 'from-the-app',
        'runId': str(uuid.uuid4()),
        'state': None,
        'messages': [{'id': str(uuid.uuid4()), 'role': 'user', 'content': list(parts)}],
        'tools': [],
        'context': [],
        'forwardedProps': None,
    }


def text(words: str) -> dict[str, Any]:
    return {'type': 'text', 'text': words}


def send(marcel: AppDriver, *parts: dict[str, Any], member: str = 'ann', path: str = '/agent') -> Any:
    return marcel.client.post(path, json=body(*parts), headers={'Authorization': f'Bearer {member}-app-token'})


def get(marcel: AppDriver, path: str, member: str | None = 'ann') -> Any:
    headers = {} if member is None else {'Authorization': f'Bearer {member}-app-token'}
    return marcel.client.get(path, headers=headers)


def sent_files(marcel: AppDriver) -> list[BinaryContent]:
    """The photos and files the model was handed in its last request."""
    _, messages = marcel.model.sent[-1]
    return [
        item
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, UserPromptPart) and not isinstance(part.content, str)
        for item in part.content
        if isinstance(item, BinaryContent)
    ]


def inbox(marcel: AppDriver, member: str = 'ann') -> list[Path]:
    return sorted((marcel.conversations.members_dir / member / 'inbox').glob('*'))


def shown_parts(marcel: AppDriver, member: str = 'ann') -> list[dict[str, Any]]:
    """The parts of the member's last message, as GET /conversation gives it."""
    messages = get(marcel, '/conversation', member).json()['messages']
    [said] = [message for message in messages if message['role'] == 'user'][-1:]
    return said['content']


def test_a_photo_and_a_pdf_reach_the_model(marcel: AppDriver) -> None:
    response = send(marcel, text('What does this say?'), photo(), pdf())

    assert response.status_code == 200, response.text
    assert [(file.media_type, file.data) for file in sent_files(marcel)] == [
        ('image/jpeg', PHOTO),
        ('application/pdf', PDF),
    ]
    assert reply_text(response.text) == 'Heard 1. Last: What does this say? [image/jpeg] [application/pdf]'


def test_they_are_kept_in_the_members_inbox(marcel: AppDriver) -> None:
    send(marcel, text('Keep these'), photo(), pdf())

    assert sorted(path.read_bytes() for path in inbox(marcel)) == sorted([PHOTO, PDF])
    assert {path.suffix for path in inbox(marcel)} == {'.jpg', '.pdf'}
    assert all(path.stat().st_mode & 0o077 == 0 for path in inbox(marcel))


def test_they_come_back_after_a_reload_without_their_bytes(marcel: AppDriver) -> None:
    send(marcel, text('What does this say?'), photo(), pdf())

    words, image, document = shown_parts(marcel)

    assert words == {'type': 'text', 'text': 'What does this say?'}
    assert image['type'] == 'image'
    assert image['source']['type'] == 'url'
    assert image['source']['mimeType'] == 'image/jpeg'
    assert document['type'] == 'document'
    assert document['source']['mimeType'] == 'application/pdf'
    assert get(marcel, image['source']['value']).content == PHOTO
    pdf_again = get(marcel, document['source']['value'])
    assert pdf_again.content == PDF
    assert pdf_again.headers['content-type'] == 'application/pdf'


def test_a_change_since_brings_them_too(marcel: AppDriver) -> None:
    send(marcel, text('Look'), photo())

    [change] = get(marcel, '/conversation?after=0').json()['changes'][:1]

    [said] = [message for message in change['messages'] if message['role'] == 'user']
    assert said['content'][1]['source']['type'] == 'url'


def test_the_inbox_is_closed_to_everyone_but_the_service_user(marcel: AppDriver) -> None:
    send(marcel, text('The fridge'), photo())

    [kept] = inbox(marcel)
    assert kept.parent.stat().st_mode & 0o777 == 0o700


def test_the_same_photo_twice_is_kept_once(marcel: AppDriver) -> None:
    send(marcel, text('Once'), photo())
    send(marcel, text('Twice'), photo())

    assert len(inbox(marcel)) == 1
    assert sent_files(marcel)[-1].data == PHOTO


def test_another_member_cannot_read_them(marcel: AppDriver) -> None:
    send(marcel, text('Only for me'), photo())
    [_, image] = shown_parts(marcel)
    address = image['source']['value']

    assert get(marcel, address, member='ben').status_code == 404
    assert get(marcel, address, member=None).status_code == 401
    assert all(message['role'] != 'user' for message in get(marcel, '/conversation', 'ben').json()['messages'])


@pytest.mark.parametrize('name', ['../family.json', '..%2Fconversation.sqlite', 'notes.md', 'a' * 32 + '.exe'])
def test_nothing_else_in_the_folder_can_be_read_this_way(marcel: AppDriver, name: str) -> None:
    send(marcel, text('Hello'))

    assert get(marcel, f'/files/inbox/{name}').status_code == 404


def test_an_oversized_file_is_refused_plainly(marcel: AppDriver) -> None:
    large = b'%PDF-1.7\n' + b'x' * LARGEST_FILE

    response = send(marcel, text('A large one'), pdf(large))

    assert response.status_code == 413
    assert response.json()['detail'] == 'This file is larger than 5 MB, so Marcel cannot take it. Send a smaller one.'
    assert marcel.model.sent == []
    assert inbox(marcel) == []


def test_a_file_of_exactly_5_mb_is_taken() -> None:
    largest = b'%PDF-1.7\n' + b'x' * (LARGEST_FILE - 9)

    [taken] = taken_from(json.dumps(body(text('Just fits'), pdf(largest))).encode())

    assert taken.data == largest


def test_both_kinds_of_gif_are_taken() -> None:
    gifs = [b'GIF87a' + b'an older one', b'GIF89a' + b'a moving one']

    taken = taken_from(json.dumps(body(*(photo(gif, 'image/gif') for gif in gifs))).encode())

    assert [attachment.data for attachment in taken] == gifs


def test_too_many_files_in_one_message_are_refused_plainly(marcel: AppDriver) -> None:
    many = [photo(PHOTO + bytes([number])) for number in range(MOST_FILES + 1)]

    response = send(marcel, text('All of them'), *many)

    assert response.status_code == 413
    assert response.json()['detail'] == 'A message can carry at most 5 photos or files. Send the rest in another one.'
    assert marcel.model.sent == []


@pytest.mark.parametrize(
    'part',
    [
        media('document', ZIP, 'application/zip'),
        # Said to be a photo, but it is not one.
        photo(ZIP, 'image/png'),
        photo(PNG, 'image/jpeg'),
        media('audio', b'ID3' + b'a song', 'audio/mpeg'),
        {'type': 'image', 'source': {'type': 'url', 'value': 'http://192.168.1.1/admin.png'}},
        # By its address, of a kind Marcel takes: the server would fetch it.
        {'type': 'image', 'source': {'type': 'url', 'value': 'http://192.168.1.1/a.jpg', 'mimeType': 'image/jpeg'}},
        # A sound file, which begins as a WebP does.
        photo(b'RIFF\x10\x00\x00\x00WAVE' + b'a sound', 'image/webp'),
    ],
)
def test_an_unknown_kind_is_refused_plainly(marcel: AppDriver, part: dict[str, Any]) -> None:
    response = send(marcel, text('What is this?'), part)

    assert response.status_code == 415
    assert response.json()['detail'] == (
        'Marcel takes photos (JPEG, PNG, GIF or WebP) and PDF files. This one is another kind, so it was not sent.'
    )
    assert marcel.model.sent == []
    assert inbox(marcel) == []


@pytest.mark.parametrize(
    'value',
    [
        'not base64!',
        # A photo whose bytes came with a sign in them that base64 has not: it is not passed over.
        base64.b64encode(PHOTO).decode()[:8] + '*' + base64.b64encode(PHOTO).decode()[8:],
    ],
)
def test_a_file_that_cannot_be_read_is_refused_plainly(marcel: AppDriver, value: str) -> None:
    broken = {'type': 'image', 'source': {'type': 'data', 'value': value, 'mimeType': 'image/jpeg'}}

    response = send(marcel, text('Broken'), broken)

    assert response.status_code == 422
    assert response.json()['detail'] == 'This photo or file could not be read, so it was not sent. Try it again.'


def test_every_kind_marcel_takes_is_taken(marcel: AppDriver) -> None:
    kinds = [
        photo(PHOTO),
        photo(PNG, 'image/png'),
        photo(b'GIF89a' + b'a moving one', 'image/gif'),
        photo(b'RIFF\x10\x00\x00\x00WEBP' + b'a webp', 'image/webp'),
        pdf(),
    ]

    response = send(marcel, text('All kinds'), *kinds)

    assert response.status_code == 200, response.text
    assert {path.suffix for path in inbox(marcel)} == {'.jpg', '.png', '.gif', '.webp', '.pdf'}


def test_a_side_chat_refuses_an_unknown_kind_too(marcel: AppDriver) -> None:
    side_chat = marcel.start_side_chat('ann')

    response = send(
        marcel, text('Here'), media('document', ZIP, 'application/zip'), path=f'/side-chats/{side_chat}/agent'
    )

    assert response.status_code == 415


def test_a_side_chat_keeps_a_photo_in_the_inbox_too(marcel: AppDriver) -> None:
    side_chat = marcel.start_side_chat('ann')

    response = send(marcel, text('Here'), photo(), path=f'/side-chats/{side_chat}/agent')

    assert response.status_code == 200, response.text
    assert [path.read_bytes() for path in inbox(marcel)] == [PHOTO]


def test_they_go_into_the_backups(marcel: AppDriver, tmp_path: Path) -> None:
    send(marcel, text('Keep this safe'), photo())
    [kept] = inbox(marcel)

    copies = back_up(marcel.conversations.members_dir.parent, tmp_path / 'backups', day=date(2026, 12, 28), keep=3)

    assert any(copy.name == kept.name and copy.read_bytes() == PHOTO for copy in copies)


def test_a_request_may_bring_the_most_words_and_the_most_files_together() -> None:
    assert LARGEST_BODY >= LARGEST_WORDS + LARGEST_ALL * 4 // 3 + 64 * 1024


@pytest.mark.parametrize('content', ['string', 'parts'])
@pytest.mark.parametrize('where', ['conversation', 'side chat'])
def test_words_over_the_limit_are_refused_plainly(marcel: AppDriver, where: str, content: str) -> None:
    path = '/agent' if where == 'conversation' else f'/side-chats/{marcel.start_side_chat("ann")}/agent'
    # One letter that takes two bytes: the limit is in bytes, as the request brings them.
    words = 'é' * (LARGEST_WORDS // 2) + 'x'
    request = body(text(words))
    if content == 'string':
        request['messages'][0]['content'] = words

    response = marcel.client.post(path, json=request, headers={'Authorization': 'Bearer ann-app-token'})

    assert response.status_code == 413
    assert response.json()['detail'] == TOO_LONG.en
    assert marcel.model.sent == []


def test_words_of_two_messages_count_together(marcel: AppDriver) -> None:
    request = body(text('x' * (LARGEST_WORDS // 2)))
    request['messages'].append({'id': str(uuid.uuid4()), 'role': 'user', 'content': 'y' * (LARGEST_WORDS // 2 + 1)})

    response = marcel.client.post('/agent', json=request, headers={'Authorization': 'Bearer ann-app-token'})

    assert response.status_code == 413
    assert marcel.model.sent == []


@pytest.mark.parametrize('where', ['conversation', 'side chat'])
def test_the_most_words_with_the_largest_files_still_go_through(marcel: AppDriver, where: str) -> None:
    path = '/agent' if where == 'conversation' else f'/side-chats/{marcel.start_side_chat("ann")}/agent'
    largest = [pdf(b'%PDF-1.7\n' + bytes([number]) * (LARGEST_FILE - 9)) for number in range(MOST_FILES)]

    response = send(marcel, text('x' * LARGEST_WORDS), *largest, path=path)

    assert response.status_code == 200, response.text
    assert len(sent_files(marcel)) == MOST_FILES
