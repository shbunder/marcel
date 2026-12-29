"""What counts as sending, what a person is shown of it, and what may be an order (MAR-357)."""

import json

import pytest

from marcel_kit.sending import FORM, SOCKET, Sending, may_order, only_reads

HERE = 'https://shop.test/in'


@pytest.mark.parametrize('method', ['GET', 'HEAD', 'OPTIONS'])
def test_a_plain_read_is_no_sending(method: str) -> None:
    assert only_reads(method, '/a?q=boots&payment_method=1&x=my_method=2', {'accept': '*/*', 'content-length': '0'})


@pytest.mark.parametrize('method', ['POST', 'PUT', 'PATCH', 'DELETE', 'ORDER', 'get'])
def test_every_other_method_sends(method: str) -> None:
    assert not only_reads(method, '/', {})


@pytest.mark.parametrize(
    'headers',
    [
        {'x-http-method-override': 'POST'},
        {'x-http-method': 'GET'},
        {'x-method-override': ''},
        {'upgrade': 'websocket'},
        {'transfer-encoding': 'chunked'},
        {'content-length': '1'},
    ],
)
def test_a_get_that_is_more_than_it_says_sends(headers: dict[str, str]) -> None:
    assert not only_reads('GET', '/', headers)


@pytest.mark.parametrize(
    'address',
    ['/a?_method=delete', '/a?b=c&_method=put', '/a?_METHOD=put', '/a?%5Fmethod=put', '/a;_method=put', '/a?_method'],
)
def test_a_get_with_another_method_in_its_address_sends(address: str) -> None:
    assert not only_reads('GET', address, {})


def of(kind: str, body: bytes) -> Sending:
    return Sending('POST', HERE, kind, body)


@pytest.mark.parametrize(
    ('kind', 'body', 'shown'),
    [
        (FORM, b'who=Zo%C3%AB+P&news=&n=1', 'who: Zoë P\nnews: \nn: 1'),
        (f'{FORM.upper()} ; charset=UTF-8', b'a=b', 'a: b'),
        ('application/json', b'{"who": {"name": "Anna"}, "sizes": [41, true], "no": {}}', None),
        ('text/plain;charset=UTF-8', b'hello there', 'hello there'),
        ('text/plain;charset=UTF-8', b'[' * 100_000, None),
        ('', b'', '(nothing)'),
        ('', b'"yes"', 'yes'),
    ],
)
def test_a_person_is_shown_what_stands_in_it(kind: str, body: bytes, shown: str | None) -> None:
    if body.startswith(b'{'):
        shown = 'who.name: Anna\nsizes.0: 41\nsizes.1: true\nno: {}'
    if body.startswith(b'[['):
        shown = f"{'[' * 20}… (100000 characters of the page's own code)"
    assert of(kind, body).shown() == shown


def test_a_long_code_is_said_to_be_there_and_a_long_text_is_shown() -> None:
    assert of('', b'x' * 200).shown() == 'x' * 200
    assert of(FORM, b'state=' + b'x' * 201).shown() == f"state: {'x' * 20}… (201 characters of the page's own code)"
    assert of('', b'x y' * 100).shown() == 'x y' * 100


@pytest.mark.parametrize('kind', [FORM, 'multipart/form-data; boundary=b', 'application/json'])
def test_what_is_no_text_cannot_be_shown(kind: str) -> None:
    body = b'--b\r\nContent-Disposition: form-data; name="a"\r\n\r\n\xff\r\n--b--\r\n' if 'multi' in kind else b'a=\xff'
    assert of(kind, body).shown() is None
    assert of(kind, body).fields() is None
    assert not of(kind, body).holds_a_password()


def test_an_escaped_sign_that_is_no_text_cannot_be_shown() -> None:
    assert of(FORM, b'a=%FF').shown() is None


def test_a_part_without_a_name_and_parts_within_a_part_are_shown_too() -> None:
    nameless = b'--b\r\nContent-Type: text/plain\r\n\r\nhello\r\n'
    within = (
        b'--b\r\nContent-Disposition: form-data; name="more"\r\nContent-Type: multipart/mixed; boundary=c\r\n\r\n'
        b'--c\r\n\r\nhidden\r\n--c--\r\n'
    )
    kind = 'multipart/form-data; boundary=b'

    assert of(kind, nameless + b'--b--\r\n').fields() == [('', 'hello')]
    # Browsers do not send these. Nobody can say yes to what was not shown.
    assert of(kind, within + b'--b--\r\n').shown() is None


def test_a_single_value_has_no_name() -> None:
    assert of('application/json', b'12').fields() == [('', '12')]


def test_what_is_not_whole_cannot_be_shown() -> None:
    assert Sending('POST', HERE, '', b'a', whole=False).shown() is None


def in_parts(boundary: str, value: str = 'Anna') -> Sending:
    body = ''.join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{held}\r\n'
        for name, held in (('who', value), ('size', '41'))
    )
    return of(f'multipart/form-data; boundary={boundary}', f'{body}--{boundary}--\r\n'.encode())


def test_a_form_in_parts_is_the_same_whatever_line_the_browser_put_between_them() -> None:
    assert in_parts('----WebKitOne') == in_parts('"----WebKitTwo"'.strip('"'))
    assert in_parts('one') != in_parts('two', 'Bram')
    assert in_parts('one').shown() == 'who: Anna\nsize: 41'
    assert in_parts('one').whole
    # As it comes back from the gate.
    assert Sending.heard(in_parts('one').told()) == in_parts('one')


def test_a_page_cannot_show_other_parts_than_it_sends() -> None:
    assert not in_parts('one', '\r\n--marcels-own-boundary\r\n').whole
    assert of('multipart/form-data; boundary=b', b'no parts').shown() == 'no parts'


def test_the_gate_and_the_service_tell_it_to_each_other_whole() -> None:
    sending = Sending('PUT', HERE, 'text/plain', b'\x00\xff', whole=False)

    assert Sending.heard(json.loads(json.dumps(sending.told()))) == sending


def test_it_is_named_without_what_it_holds() -> None:
    sending = Sending('POST', 'https://Shop.test:443/in/a?who=anna', FORM, b'who=anna')

    assert (sending.host, sending.where) == ('shop.test', 'POST shop.test/in/a')
    assert 'anna' not in repr(sending)
    assert Sending('POST', '/nowhere').host == ''


@pytest.mark.parametrize(
    ('sending', 'by_itself'),
    [
        (Sending(SOCKET, HERE), True),
        (of('text/ping', b'PING'), True),
        (of('application/csp-report', b'{}'), True),
        (of('Application/Reports+JSON; charset=utf-8', b'[]'), True),
        (of(FORM, b''), False),
        (of('', b''), False),
    ],
)
def test_a_socket_and_a_browsers_own_report_are_nobodys_click(sending: Sending, by_itself: bool) -> None:
    assert sending.by_itself is by_itself


@pytest.mark.parametrize(
    ('body', 'holds'),
    [(b'password=x', True), (b'Wachtwoord=x', True), (b'password=', False), (b'word=x', False), (b'', False)],
)
def test_a_password_in_it_is_seen(body: bytes, holds: bool) -> None:
    assert of(FORM, body).holds_a_password() is holds


@pytest.mark.parametrize(
    'text',
    [
        '€ 12,50',
        '12,50 €',
        '€12',
        '€\n12',
        '€ -5',
        '$12',
        '12.- CHF',
        'EUR 12',
        'eur 12',
        '12 EUR',
        '12,-',
        '12 euro',
        '1 euros',
        '50 cent',
        '5 dollars',
        '99 kr',
        '10 zł',
        'total: 12',
        'orderAmount: 12.5',
        'Totaalbedrag: 12',
        'Payment',
        'paymentMethod: 3',
        'payment_method: 3',
        'pay-later: yes',
        'Pay on collection',
        'Betaalwijze',
        'Betalen bij afhaling',
        'Paiement à la livraison',
        'Carte bancaire',
        'Zahlungsart',
        'Auf Rechnung',
        'Pago con tarjeta',
        'PayPal',
        'MasterCard',
        'iDEAL',
        'Bancontact',
        'Cash on delivery',
        'Credit card',
        'Apple Pay',
    ],
)
def test_an_amount_or_a_choice_of_payment_may_be_an_order(text: str) -> None:
    assert may_order(['Hello', f'Here: {text}.'])


@pytest.mark.parametrize(
    'text',
    [
        '',
        'Book a table for 4 on 12 May at 19:30',
        'An ideal evening',
        'Pay attention to the step',
        'We are 12, you are 13',
        'Room 101, Europe 2026',
        'Name: Anna\nSize: 41',
        'Call 02 123 45 67',
        'Total\nWelcome: 3 rooms',
    ],
)
def test_other_text_is_no_order(text: str) -> None:
    assert not may_order([text])


@pytest.mark.parametrize(
    ('address', 'page', 'same'),
    [
        ('https://shop.test/in', 'https://shop.test/a', True),
        ('http://SHOP.test/in', 'https://www.Shop.test/', True),
        ('https://api.shop.test/', 'https://www.shop.test:443/', True),
        ('https://shop.test/', 'https://nl.shop.test/', False),
        ('https://other.test/', 'https://shop.test/', False),
        ('https://myshop.test/', 'https://shop.test/', False),
        ('https://shop.test.evil.test/', 'https://shop.test/', False),
        ('/', 'about:blank', False),
        ('https://shop.test/', 'about:blank', False),
        ('https://xxxx/', 'about:blank', False),
    ],
)
def test_a_site_is_its_host_and_what_is_under_it(address: str, page: str, same: bool) -> None:
    assert Sending('POST', address).is_for_the_site_of(page) is same


@pytest.mark.parametrize(
    ('address', 'body', 'may'),
    [
        (HERE, b'who=anna', False),
        (f'{HERE}/checkout', b'who=anna', True),
        (HERE, b'pay_later=1', True),
        (HERE, b'\xff', False),
    ],
)
def test_a_sending_that_names_money_may_be_an_order(address: str, body: bytes, may: bool) -> None:
    assert Sending('POST', address, FORM, body).may_order() is may
