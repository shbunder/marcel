"""Where a kept password may go, and where it may never be seen (MAR-359): the rules alone, without a browser."""

import base64
import gzip
import json
import zlib

import brotli
import pytest
import zstandard

from marcel_kit.password import (
    LARGEST_ANSWER,
    Learned,
    Seen,
    Unreadable,
    cleaned,
    holds_it,
    put_in,
    searched,
    seen,
    shows,
    stand_in,
    texts,
    too_weak,
    unpacked,
    where,
)
from marcel_kit.sending import FORM, Sending

PASSWORD = 'Tulp&Kaas 42!'
USER = 'anna@example.test'
STAND_IN = 'Q7wErTy9uIoP3aSdFgHj2kLz'
SIGN_IN = 'https://login.shop.test/session'


def a_form(body: str, address: str = SIGN_IN, kind: str = FORM) -> Sending:
    return Sending('POST', address, kind, body.encode())


def secrets(**more: str) -> dict[str, str]:
    return {'user': USER, 'stand_in': STAND_IN, **more}


LEARNED = Learned('password', 'POST', 'https://login.shop.test/session', FORM, ('email', 'pw', 'token'), 'pw', 'email')
GOOD = f'email=anna%40example.test&pw={STAND_IN}&token=abc'


def test_a_stand_in_is_new_each_time_and_written_the_same_everywhere() -> None:
    made = {stand_in() for _ in range(20)}

    assert len(made) == 20
    assert all(len(one) == 24 and one.isalnum() and one.isascii() for one in made)


@pytest.mark.parametrize(
    ('password', 'weak'),
    [
        ('short1!', True),
        ('password123', True),
        ('Password123', True),
        ('12345678', True),
        ('a\nb' * 4, True),
        (PASSWORD, False),
        ('correct horse', False),
    ],
)
def test_a_short_or_much_used_password_is_not_taken(password: str, weak: bool) -> None:
    assert too_weak(password) is weak


def test_the_sign_in_as_learned_fits() -> None:
    found = seen(a_form(GOOD), {}, secrets())

    assert found.holds == {'user': 'email', 'stand_in': 'pw'}
    assert not found.stray
    assert LEARNED.fits(found)


@pytest.mark.parametrize(
    'body',
    [
        f'email=anna%40example.test&pw={STAND_IN}&token=abc&more=1',  # one field more
        f'email=anna%40example.test&pw={STAND_IN}',  # one field less
        f'email=ben%40example.test&pw={STAND_IN}&token=abc',  # another user name
        f'email={STAND_IN}&pw={STAND_IN}&token=abc',  # in the user name field too
        f'email=anna%40example.test&pw=x&token={STAND_IN}',  # in a hidden field
        f'email=anna%40example.test&pw={STAND_IN}x&token=abc',  # part of a value
        f'email=anna%40example.test&pw={STAND_IN}&token={STAND_IN}',  # twice
        f'email=anna%40example.test&pw={STAND_IN}&{STAND_IN}=abc',  # as a name
        'email=anna%40example.test&pw=hash0f1t&token=abc',  # the page made a hash of it
    ],
)
def test_a_sending_that_differs_from_the_learned_one_does_not_fit(body: str) -> None:
    assert not LEARNED.fits(seen(a_form(body), {}, secrets()))


@pytest.mark.parametrize(
    ('address', 'headers'),
    [
        ('https://login.shop.test/other', {}),  # another path
        ('https://shop.test/session', {}),  # another host
        ('http://login.shop.test/session', {}),  # not secure
        (f'{SIGN_IN}?then={STAND_IN}', {}),  # in the address
        (SIGN_IN, {'x-pass': STAND_IN}),  # in a header
        (SIGN_IN, {'cookie': f'p={STAND_IN}'}),  # in a cookie
    ],
)
def test_a_sending_elsewhere_or_with_the_stand_in_beside_it_does_not_fit(address: str, headers: dict[str, str]) -> None:
    assert not LEARNED.fits(seen(a_form(GOOD, address), headers, secrets()))


def test_another_kind_of_content_does_not_fit() -> None:
    body = json.dumps({'email': USER, 'pw': STAND_IN, 'token': 'abc'})

    assert not LEARNED.fits(seen(a_form(body, kind='application/json'), {}, secrets()))


def test_another_method_does_not_fit() -> None:
    found = seen(Sending('PUT', SIGN_IN, FORM, GOOD.encode()), {}, secrets())

    assert not LEARNED.fits(found)


def test_a_sending_that_cannot_be_read_holds_nothing_that_may_go() -> None:
    found = seen(Sending('POST', SIGN_IN, f'{FORM}; charset=utf-16', GOOD.encode()), {}, secrets())

    assert not found.readable
    assert not LEARNED.fits(found)


def test_the_user_name_may_stand_elsewhere_and_is_still_found() -> None:
    found = seen(a_form(GOOD), {'cookie': f'last={USER}'}, secrets())

    assert found.holds['user'] == 'email'
    assert not found.stray


def test_a_code_is_found_only_as_a_whole_value() -> None:
    code = Learned('code', 'POST', SIGN_IN, FORM, ('otp',), 'otp')

    assert code.fits(seen(a_form('otp=482913'), {}, {'user': USER, 'code': '482913'}))
    assert not code.fits(seen(a_form('otp=482913&email=x'), {}, {'user': USER, 'code': '482913'}))
    assert not code.fits(seen(a_form('otp=4829131'), {}, {'user': USER, 'code': '482913'}))


def test_a_code_sending_with_the_stand_in_does_not_fit() -> None:
    code = Learned('code', 'POST', SIGN_IN, FORM, ('otp', 'pw'), 'otp')
    found = seen(a_form(f'otp=482913&pw={STAND_IN}'), {}, secrets(code='482913'))

    assert not code.fits(found)


def test_what_was_seen_and_learned_travel_as_they_are() -> None:
    found = seen(a_form(GOOD), {}, secrets())

    assert Seen.heard(json.loads(json.dumps(found.told()))) == found
    assert Learned.heard(json.loads(json.dumps(LEARNED.told()))) == LEARNED
    assert LEARNED.host == 'login.shop.test'


@pytest.mark.parametrize(
    ('kind', 'body', 'expected'),
    [
        (FORM, f'pw={STAND_IN}&a=1', 'pw=Tulp%26Kaas+42%21&a=1'),
        ('application/json', json.dumps({'pw': STAND_IN}), json.dumps({'pw': PASSWORD})),
        ('text/plain', STAND_IN, PASSWORD),
    ],
)
def test_the_password_is_put_in_as_its_kind_writes_it(kind: str, body: str, expected: str) -> None:
    assert put_in(a_form(body, kind=kind), STAND_IN, PASSWORD).decode() == expected


def test_the_password_is_put_in_a_part_of_a_form_as_it_is() -> None:
    body = f'--b\r\nContent-Disposition: form-data; name="pw"\r\n\r\n{STAND_IN}\r\n--b--\r\n'
    sending = a_form(body, kind='multipart/form-data; boundary=b')

    assert PASSWORD.encode() in put_in(sending, STAND_IN, PASSWORD)


def test_an_address_is_compared_without_what_follows_a_question_mark() -> None:
    assert where('https://shop.test:8443/a/b?c=d#e') == 'https://shop.test:8443/a/b'
    assert where('https://shop.test') == 'https://shop.test/'


ENCODED = [
    PASSWORD,
    'Tulp&amp;Kaas 42!',
    ''.join(f'&#{ord(sign)};' for sign in PASSWORD),
    ''.join(f'&#x{ord(sign):x};' for sign in PASSWORD),
    ''.join(f'\\u{ord(sign):04x}' for sign in PASSWORD),
    ''.join(f'\\x{ord(sign):02x}' for sign in PASSWORD),
    json.dumps(PASSWORD),
    'Tulp%26Kaas%2042%21',
    'Tulp%26Kaas+42%21',
    base64.b64encode(PASSWORD.encode()).decode(),
    base64.b64encode(b'x' + PASSWORD.encode()).decode(),
    base64.b64encode(b'xy' + PASSWORD.encode()).decode(),
    base64.urlsafe_b64encode(b'?' + PASSWORD.encode()).decode(),
    '&amp;#84;ulp&amp;amp;Kaas 42!',
]


@pytest.mark.parametrize('written', ENCODED)
def test_the_password_is_found_however_a_page_writes_it(written: str) -> None:
    page = f'<p>Welcome back. <a href="/x?{written}">{written}</a></p>'

    assert shows(texts(page.encode(), 'text/html'), PASSWORD)


@pytest.mark.parametrize('letters', ['utf-16', 'utf-16-le', 'utf-16-be', 'cp1252', 'utf-8'])
def test_the_password_is_found_in_every_usual_character_set(letters: str) -> None:
    body = f'<p>{PASSWORD}</p>'.encode(letters)

    assert shows(texts(body, 'text/html'), PASSWORD)
    assert shows(texts(body, f'text/html; charset={letters}'), PASSWORD)


def test_a_page_without_the_password_does_not_show_it() -> None:
    assert not shows(texts(b'<p>Your parcel arrives on Tuesday.</p>', 'text/html'), PASSWORD)


def test_reversed_is_not_caught_as_the_record_says() -> None:
    assert not shows(texts(PASSWORD[::-1].encode(), 'text/plain'), PASSWORD)


@pytest.mark.parametrize(
    ('packing', 'packed'),
    [
        ('gzip', gzip.compress),
        ('deflate', zlib.compress),
        ('deflate', lambda body: zlib.compress(body)[2:-4]),
        ('br', brotli.compress),
        ('zstd', zstandard.ZstdCompressor().compress),
        ('identity', lambda body: body),
        ('gzip, br', lambda body: brotli.compress(gzip.compress(body))),
    ],
)
def test_an_answer_is_unpacked_before_it_is_searched(packing: str, packed: object) -> None:
    assert callable(packed)
    body = f'<p>{PASSWORD}</p>'.encode()

    assert unpacked(packed(body), packing) == body


@pytest.mark.parametrize(('packing', 'body'), [('compress', b'x'), ('gzip', b'not gzip'), ('br', b'\xff' * 9)])
def test_an_answer_that_cannot_be_unpacked_is_unreadable(packing: str, body: bytes) -> None:
    with pytest.raises(Unreadable):
        unpacked(body, packing)


def test_an_answer_that_unpacks_too_large_is_unreadable() -> None:
    with pytest.raises(Unreadable):
        unpacked(gzip.compress(b'0' * (LARGEST_ANSWER + 1)), 'gzip')


def test_an_unknown_character_set_is_unreadable() -> None:
    with pytest.raises(Unreadable):
        texts(b'x', 'text/html; charset=martian')


def test_pictures_fonts_and_video_are_not_searched() -> None:
    assert not searched('image/png')
    assert not searched('font/woff2')
    assert not searched('video/mp4')
    assert searched('text/html; charset=utf-8')
    assert searched('application/json')


def test_a_header_with_the_password_holds_it() -> None:
    assert holds_it([('Location', '/welcome?p=Tulp%26Kaas%2042%21')], PASSWORD)
    assert not holds_it([('Location', '/welcome')], PASSWORD)


def test_in_the_answer_to_the_sign_in_the_password_is_replaced_by_the_stand_in() -> None:
    body = cleaned(f'<input value="{PASSWORD}">'.encode(), 'text/html', PASSWORD, STAND_IN)

    assert body == f'<input value="{STAND_IN}">'.encode()
    assert cleaned(PASSWORD.encode('utf-16'), 'text/html; charset=utf-16', PASSWORD, STAND_IN) != b''


def test_cleaning_in_an_unknown_character_set_is_unreadable() -> None:
    with pytest.raises(Unreadable):
        cleaned(b'x', 'text/html; charset=martian', PASSWORD, STAND_IN)
