"""Declaring a sign-in: a group says what its members sign in with, checked the moment it is written."""

from collections.abc import Callable
from typing import Any, TypedDict

import pytest

from marcel_kit import DeclarationError, Field, Form, OAuth, Service, SignIn


class Answer(TypedDict):
    ok: bool


def refusal(declare: Callable[[], Any]) -> str:
    with pytest.raises(DeclarationError) as refused:
        declare()
    return str(refused.value)


def a_form(*fields: Field) -> Form:
    return Form(fields=list(fields) or [Field('password', 'Password', 'The one you chose')])


def test_a_field_is_a_member_setting_that_is_not_secret_and_has_no_link_or_example_unless_it_says_so() -> None:
    field = Field('username', 'Username', 'The name you sign in with')

    assert (field.link, field.secret, field.per, field.example) == (None, False, 'member', None)


def test_a_group_keeps_its_sign_in_and_its_name() -> None:
    family = Service('test-family', kit=1)
    form = a_form()

    group = family.group('vault', 'A vault', for_='adults', name='The vault', sign_in=form)

    assert (group.name, group.sign_in) == ('The vault', form)


def test_a_group_without_a_name_is_named_after_its_id_and_needs_no_sign_in() -> None:
    group = Service('test-family', kit=1).group('family_vault', 'A vault', for_='adults')

    assert (group.name, group.sign_in) == ('Family vault', None)


def test_an_oauth_sign_in_is_declared_with_its_addresses_and_scopes() -> None:
    oauth = OAuth('https://example.com/authorize', 'https://example.com/token', scopes=['calendar.read'])

    group = Service('test-family', kit=1).group('calendar', 'Calendar', for_='adults', sign_in=oauth)

    assert group.sign_in == OAuth('https://example.com/authorize', 'https://example.com/token', ['calendar.read'])
    assert OAuth('https://a.example', 'https://b.example').scopes == ()


@pytest.mark.parametrize(
    ('sign_in', 'message'),
    [
        pytest.param(Form(fields=[]), 'a form sign-in needs at least one field', id='no fields'),
        pytest.param(
            a_form(Field('code', 'Code', 'A'), Field('code', 'Code', 'B'), Field('pin', 'Pin', 'C')),
            "two fields are named 'code'",
            id='two fields with one name',
        ),
        pytest.param(
            a_form(Field('Pass word', 'Password', 'The one you chose')),
            "field name 'Pass word' must be lowercase letters, digits and _, start with a letter, at most 32 long",
            id='a field name with a space',
        ),
        pytest.param(
            a_form(Field('p' * 33, 'Password', 'The one you chose')),
            f'field name {"p" * 33!r} must be lowercase letters, digits and _, start with a letter, at most 32 long',
            id='a field name that is too long',
        ),
        pytest.param(
            a_form(Field('password', 'Pass\nword', 'The one you chose')),
            "field 'password': label must be one line that is not empty",
            id='a label of two lines',
        ),
        pytest.param(
            a_form(Field('password', 'Password', ' ')),
            "field 'password': help must be one line that is not empty",
            id='an empty help line',
        ),
        pytest.param(
            a_form(Field('password', 'Password', 'Make one', link='http://example.com')),
            "field 'password': link must start with https://",
            id='a link that is not https',
        ),
        pytest.param(
            a_form(Field('code', ' ', 'A', link='http://example.com'), Field('pin', 'Pin', '')),
            "field 'code': label must be one line that is not empty; field 'code': link must start with https://; "
            "field 'pin': help must be one line that is not empty",
            id='every problem of every field',
        ),
        pytest.param(
            a_form(Field('password', 'Password', 'Make one', per='house')),  # type: ignore[arg-type]
            "field 'password': per must be member or family",
            id='per neither member nor family',
        ),
        pytest.param(
            OAuth('http://example.com/authorize', 'https://example.com/token'),
            'authorize_url must start with https://',
            id='an authorize address that is not https',
        ),
        pytest.param(
            OAuth('https://example.com/authorize', 'example.com/token'),
            'token_url must start with https://',
            id='a token address that is not https',
        ),
        pytest.param('form', 'sign_in must be Form(...), OAuth(...) or left out', id='not a sign-in'),
        pytest.param(
            a_form(Field('email', 'Email', 'Yours', example='name@\nicloud.com')),
            "field 'email': example must be one line that is not empty",
            id='an example of two lines',
        ),
        pytest.param(
            a_form(Field('email', 'Email', 'Yours', example=' ')),
            "field 'email': example must be one line that is not empty",
            id='an empty example',
        ),
        pytest.param(
            a_form(Field('email', 'Email', 'Yours', example='e' * 81)),
            "field 'email': example must be at most 80 characters, it has 81",
            id='an example that is too long',
        ),
        pytest.param(
            a_form(Field('password', 'Password', 'Make one', secret=True, example='hunter2')),
            "field 'password': a secret field may not have an example: an example of a secret invites a real one",
            id='an example on a secret field',
        ),
    ],
)
def test_a_sign_in_that_breaks_a_rule_is_refused_saying_which(sign_in: Any, message: str) -> None:
    family = Service('test-family', kit=1)

    assert (
        refusal(lambda: family.group('vault', 'A vault', for_='adults', sign_in=sign_in)) == f"group 'vault': {message}"
    )


def test_a_group_name_must_be_one_line() -> None:
    family = Service('test-family', kit=1)

    assert refusal(lambda: family.group('vault', 'A vault', for_='adults', name='The\nvault')) == (
        "group 'vault': name must be one line that is not empty"
    )


def test_a_field_example_of_one_line_up_to_80_characters_is_accepted() -> None:
    form = a_form(Field('email', 'Email', 'Yours', example='e' * 80), Field('pin', 'Pin', 'Yours', example='1234'))

    assert Service('test-family', kit=1).group('vault', 'A vault', for_='adults', sign_in=form).sign_in == form


def test_a_group_has_no_icon_unless_it_says_so() -> None:
    assert Service('test-family', kit=1).group('vault', 'A vault', for_='adults').icon is None


@pytest.mark.parametrize('icon', ['calendar', 'envelope.badge', 'person.2.fill', 'a' * 64])
def test_a_group_keeps_its_icon_the_name_of_an_sf_symbol(icon: str) -> None:
    assert Service('test-family', kit=1).group('vault', 'A vault', for_='adults', icon=icon).icon == icon


@pytest.mark.parametrize(
    'icon',
    [
        pytest.param('Calendar', id='a capital'),
        pytest.param('lock fill', id='two words'),
        pytest.param('lock_fill', id='an underscore'),
        pytest.param('', id='empty'),
        pytest.param('lock\n', id='a new line'),
        pytest.param('a' * 65, id='too long'),
        pytest.param(7, id='not text'),
    ],
)
def test_an_icon_that_is_not_an_sf_symbol_name_is_refused_saying_why(icon: Any) -> None:
    family = Service('test-family', kit=1)

    assert refusal(lambda: family.group('vault', 'A vault', for_='adults', icon=icon)) == (
        f"group 'vault': icon {icon!r} must be the name of an SF Symbol: lowercase letters, digits and dots, "
        'at most 64 long'
    )


def test_a_field_link_to_an_https_page_is_accepted() -> None:
    form = a_form(Field('password', 'Password', 'Make one', link='https://example.com/new'))

    assert Service('test-family', kit=1).group('vault', 'A vault', for_='adults', sign_in=form).sign_in == form


@pytest.mark.parametrize('sign_in', [None, OAuth('https://a.example', 'https://b.example')], ids=['none', 'oauth'])
def test_a_tool_that_takes_a_sign_in_must_be_in_a_group_with_a_form_sign_in(sign_in: Any) -> None:
    group = Service('test-family', kit=1).group('vault', 'A vault', for_='adults', sign_in=sign_in)

    def declare() -> None:
        @group.reads(summary='I open the vault')
        def vault_open(sign_in: SignIn) -> Answer:
            """Open it."""
            return {'ok': True}

    assert refusal(declare) == "vault.vault_open: takes a SignIn, but group 'vault' declares no form sign-in"


def test_a_question_cannot_name_the_sign_in_as_a_blank() -> None:
    group = Service('test-family', kit=1).group('vault', 'A vault', for_='adults', sign_in=a_form())

    def declare() -> None:
        @group.writes(summary='I put an item in', asks='Put {item} in with {login}?', button='Put it in')
        def vault_put(item: str, login: SignIn) -> Answer:
            """Put an item in."""
            return {'ok': True}

    assert refusal(declare) == "vault.vault_put: asks: {login} is not one of this tool's arguments (item)"


def test_a_sign_in_is_read_like_a_mapping_and_never_shows_its_values() -> None:
    sign_in = SignIn({'username': 'ann', 'password': 'open-sesame'})

    assert sign_in['password'] == 'open-sesame'
    assert 'open-sesame' not in repr(sign_in)
    assert 'ann' not in repr(sign_in)
