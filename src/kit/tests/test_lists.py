"""KIT-12: a connector's settings as a list of named entries, which a member changes after connecting.

A member adds, renames and removes their own entries, such as the calendars they subscribe to by
link; no one else sees or changes them (owner, 2026-12-17: "each user can connect it and add ics
calendars for themselves, no sharing"). An entry's value may be secret: kept encrypted, never sent
back. The connector's check is run on each new entry before it is kept. A tool is handed the
entries through its `SignIn` (or its client), so the AI never sees a value.
"""

import re
import threading
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict

import anyio
import anyio.to_thread
import httpx2
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastmcp.client.client import CallToolResult
from jwt.algorithms import OKPAlgorithm

from marcel_kit import (
    Caller,
    Connector,
    DeclarationError,
    Door,
    Entries,
    Entry,
    Field,
    Form,
    Keep,
    Service,
    SignIn,
    SignInRefused,
    serve,
)
from marcel_kit.testing import connect

PNG = Path(__file__).with_name('icon.png')

pytestmark = pytest.mark.anyio

KEY = Fernet.generate_key()
MARCEL = Ed25519PrivateKey.generate()
ANN, BEN, CAS = Caller('ann', 'owner'), Caller('ben', 'member'), Caller('cas', 'child')
TOKENS = {'ann-token': ANN, 'ben-token': BEN, 'cas-token': CAS}
WORK = 'https://calendar.example/work.ics'
SCHOOL = 'https://school.example/holidays.ics'
DEAD = 'https://calendar.example/withdrawn.ics'
CHECKED: list[tuple[str, str]] = []


def check_link(entry: Entry) -> None:
    """The pretend outside: every link answers but one, which was withdrawn."""
    CHECKED.append((entry.name, entry.value))
    if entry.value == DEAD:
        raise SignInRefused('The calendar could not be read: it answered 404')


calendars = Entries(
    'calendars',
    'Calendars',
    'Calendars you subscribe to with a link',
    value='Link',
    value_help='The .ics or webcal address of the calendar',
    secret=True,
    check=check_link,
)
ics = Connector(
    'ics',
    'Calendars you subscribe to with a link',
    for_='everyone',
    png=PNG,
    name='ICS Calendars',
    icon='calendar',
    lists=[calendars],
)


class Seen(TypedDict):
    calendars: list[list[str]]


@ics.tool(read_only=True, summary='I look at the calendars you subscribe to', open_world=False)
def ics_calendars(sign_in: SignIn) -> Seen:
    """The calendars this member reads."""
    return {'calendars': [[entry.name, entry.value] for entry in sign_in.entries('calendars')]}


SERVICE = serve('example-family', ics, kit=1)


@pytest.fixture(autouse=True)
def nothing_checked_yet() -> None:
    CHECKED.clear()


@pytest.fixture
def keep(tmp_path: Path) -> Keep:
    return Keep(tmp_path / 'data', KEY)


def door() -> Door:
    jwk = OKPAlgorithm.to_jwk(MARCEL.public_key(), as_dict=True)
    keys = {'keys': [{**jwk, 'kid': 'k', 'alg': 'EdDSA', 'use': 'sig'}]}
    return Door('example-family', agent_keys=keys, personal_tokens=TOKENS)


def note(member: str, role: str) -> str:
    now = datetime.now(UTC)
    claims = {'iss': 'marcel-agent', 'sub': member, 'role': role, 'aud': 'example-family'}
    return jwt.encode(
        {**claims, 'iat': now, 'exp': now + timedelta(minutes=1)}, MARCEL, algorithm='EdDSA', headers={'kid': 'k'}
    )


@asynccontextmanager
async def web(service: Service, keep: Keep) -> AsyncGenerator[httpx2.AsyncClient]:
    served = service.app(door=door(), keep=keep)
    transport = httpx2.ASGITransport(app=served)
    async with (
        served.router.lifespan_context(served),
        httpx2.AsyncClient(transport=transport, base_url='http://service.test') as client,
    ):
        yield client


async def post(keep: Keep, token: str, path: str, body: Any, service: Service = SERVICE) -> httpx2.Response:
    async with web(service, keep) as client:
        return await client.post(path, json=body, headers={'Authorization': f'Bearer {token}'})


async def add(keep: Keep, token: str, name: str, value: str) -> httpx2.Response:
    return await post(keep, token, '/connections/ics/lists/calendars/entries', {'name': name, 'value': value})


async def connection(keep: Keep, token: str, service: Service = SERVICE, which: str = 'ics') -> dict[str, Any]:
    async with web(service, keep) as client:
        answer = await client.get('/connections', headers={'Authorization': f'Bearer {token}'})
    assert answer.status_code == 200, answer.text
    return next(shown for shown in answer.json()['connections'] if shown['id'] == which)


def entries_of(shown: dict[str, Any]) -> list[tuple[str, Any]]:
    [listed] = shown['lists']
    return [(entry['name'], entry['value']) for entry in listed['entries']]


def id_of(shown: dict[str, Any], name: str) -> str:
    [listed] = shown['lists']
    return next(entry['id'] for entry in listed['entries'] if entry['name'] == name)


async def call(keep: Keep, caller: Caller, tool: str = 'ics_calendars', service: Service = SERVICE) -> CallToolResult:
    async with connect(service, caller=caller, keep=keep) as client:
        return await client.call_tool(tool, {}, raise_on_error=False)


# What the app is shown.


async def test_a_connection_with_a_list_and_no_sign_in_is_off_until_it_has_an_entry(keep: Keep) -> None:
    shown = await connection(keep, 'ben-token')

    assert shown['state'] == 'off'
    assert shown['signIn'] == {'kind': 'none'}
    assert shown['lists'] == [
        {
            'id': 'calendars',
            'label': 'Calendars',
            'help': 'Calendars you subscribe to with a link',
            'value': {
                'label': 'Link',
                'help': 'The .ics or webcal address of the calendar',
                'example': None,
                'link': None,
                'secret': True,
            },
            'entries': [],
        }
    ]


async def test_a_member_adds_an_entry_the_check_accepts_and_the_connection_is_on(keep: Keep) -> None:
    answer = await add(keep, 'ben-token', 'Work', WORK)

    assert answer.status_code == 200, answer.text
    shown = answer.json()['connection']
    assert shown['state'] == 'on'
    assert entries_of(shown) == [('Work', None)]
    assert CHECKED == [('Work', WORK)]
    assert shown == await connection(keep, 'ben-token')


async def test_an_entry_has_a_short_id_safe_in_an_address(keep: Keep) -> None:
    answer = await add(keep, 'ben-token', 'Work', WORK)

    assert re.fullmatch(r'[0-9a-f]{12}', id_of(answer.json()['connection'], 'Work'))


async def test_a_member_keeps_several_entries_in_the_order_they_were_added(keep: Keep) -> None:
    await add(keep, 'ben-token', 'Work', WORK)
    await add(keep, 'ben-token', 'Club', 'https://club.example/matches.ics')

    assert entries_of(await connection(keep, 'ben-token')) == [('Work', None), ('Club', None)]


async def test_a_member_a_connection_is_not_for_is_shown_its_lists_without_entries(keep: Keep) -> None:
    grown_up = Connector('cal', 'Calendars by link', for_='adults', png=PNG, name='Calendars', lists=[calendars])
    service = serve('example-family', grown_up, kit=1)

    shown = await connection(keep, 'cas-token', service, 'cal')

    assert (shown['state'], entries_of(shown)) == ('not-for-children', [])


async def test_a_secret_value_never_comes_back_and_is_kept_encrypted(keep: Keep, tmp_path: Path) -> None:
    answer = await add(keep, 'ben-token', 'Work', WORK)

    assert WORK not in answer.text
    assert WORK not in (await connection(keep, 'ben-token')).__repr__()
    assert all(WORK.encode() not in path.read_bytes() for path in (tmp_path / 'data').rglob('*') if path.is_file())


async def test_a_value_that_is_not_secret_is_shown(keep: Keep) -> None:
    open_list = Entries('places', 'Places', 'Places to look up the weather for', value='Town')
    weather = Connector('weather', 'The weather for your places', for_='everyone', png=PNG, lists=[open_list])
    service = serve('example-family', weather, kit=1)

    answer = await post(
        keep, 'ben-token', '/connections/weather/lists/places/entries', {'name': 'Home', 'value': 'Leuven'}, service
    )

    assert answer.status_code == 200, answer.text
    assert entries_of(answer.json()['connection']) == [('Home', 'Leuven')]


async def test_an_entry_the_check_refuses_is_refused_with_the_outsides_reason_and_nothing_is_kept(keep: Keep) -> None:
    answer = await add(keep, 'ben-token', 'Old', DEAD)

    assert (answer.status_code, answer.json()) == (422, {'refused': 'The calendar could not be read: it answered 404'})
    shown = await connection(keep, 'ben-token')
    assert (shown['state'], entries_of(shown)) == ('off', [])


async def test_each_member_sees_only_their_own_entries(keep: Keep) -> None:
    await add(keep, 'ben-token', 'Work', WORK)
    await add(keep, 'ann-token', 'Club', 'https://club.example/matches.ics')

    assert entries_of(await connection(keep, 'ben-token')) == [('Work', None)]
    assert entries_of(await connection(keep, 'ann-token')) == [('Club', None)]
    cas = await connection(keep, 'cas-token')
    assert (cas['state'], entries_of(cas)) == ('off', [])


# Renaming and removing.


async def test_a_member_renames_their_own_entry_and_its_value_stays(keep: Keep) -> None:
    await add(keep, 'ben-token', 'Work', WORK)
    entry = id_of(await connection(keep, 'ben-token'), 'Work')

    answer = await post(
        keep, 'ben-token', f'/connections/ics/lists/calendars/entries/{entry}/rename', {'name': 'Office'}
    )

    assert answer.status_code == 200, answer.text
    assert entries_of(answer.json()['connection']) == [('Office', None)]
    assert (await call(keep, BEN)).structured_content == {'calendars': [['Office', WORK]]}
    assert CHECKED == [('Work', WORK)]


async def test_renaming_changes_only_that_entry_and_refuses_a_name_another_has(keep: Keep) -> None:
    await add(keep, 'ben-token', 'Work', WORK)
    await add(keep, 'ben-token', 'Club', 'https://club.example/matches.ics')
    entry = id_of(await connection(keep, 'ben-token'), 'Work')
    rename = f'/connections/ics/lists/calendars/entries/{entry}/rename'

    taken = await post(keep, 'ben-token', rename, {'name': 'Club'})
    same = await post(keep, 'ben-token', rename, {'name': 'Work'})
    renamed = await post(keep, 'ben-token', rename, {'name': 'Office'})

    assert (taken.status_code, taken.json()) == (400, {'error': "Calendars already has an entry named 'Club'"})
    assert same.status_code == 200, same.text
    assert entries_of(renamed.json()['connection']) == [('Office', None), ('Club', None)]


async def test_a_member_removes_their_own_entry_and_with_none_left_the_connection_is_off(keep: Keep) -> None:
    await add(keep, 'ben-token', 'Work', WORK)
    entry = id_of(await connection(keep, 'ben-token'), 'Work')

    answer = await post(keep, 'ben-token', f'/connections/ics/lists/calendars/entries/{entry}/remove', {})

    assert answer.status_code == 200, answer.text
    assert (answer.json()['connection']['state'], entries_of(answer.json()['connection'])) == ('off', [])


async def test_another_members_entry_cannot_be_renamed_or_removed(keep: Keep) -> None:
    await add(keep, 'ben-token', 'Work', WORK)
    entry = id_of(await connection(keep, 'ben-token'), 'Work')

    renamed = await post(keep, 'ann-token', f'/connections/ics/lists/calendars/entries/{entry}/rename', {'name': 'X'})
    removed = await post(keep, 'ann-token', f'/connections/ics/lists/calendars/entries/{entry}/remove', {})

    assert [(answer.status_code, answer.json()) for answer in (renamed, removed)] == 2 * [
        (404, {'error': f'Calendars has no entry {entry!r}'})
    ]
    assert entries_of(await connection(keep, 'ben-token')) == [('Work', None)]


# What the tools are handed.


async def test_a_tool_is_handed_the_members_own_entries_and_the_ai_sees_none(keep: Keep) -> None:
    await add(keep, 'ann-token', 'School', SCHOOL)
    await add(keep, 'ben-token', 'Work', WORK)
    await add(keep, 'ben-token', 'Club', 'https://club.example/matches.ics')

    bens = await call(keep, BEN)
    anns = await call(keep, ANN)

    assert bens.structured_content == {'calendars': [['Work', WORK], ['Club', 'https://club.example/matches.ics']]}
    assert anns.structured_content == {'calendars': [['School', SCHOOL]]}
    async with connect(SERVICE, caller=BEN, keep=keep) as client:
        [tool] = await client.list_tools()
    assert tool.input_schema.get('properties', {}) == {}


async def test_a_tool_of_a_list_connection_without_entries_says_not_connected(keep: Keep) -> None:
    result = await call(keep, BEN)

    assert result.is_error
    assert (result.meta or {})['marcel/notConnected'] == {'connection': 'ics', 'state': 'off', 'stopped': None}


class Reader:
    def __init__(self, sign_in: SignIn) -> None:
        self.links = [entry.value for entry in sign_in.entries('calendars')]


async def test_a_client_is_built_from_the_entries(keep: Keep) -> None:
    with_client = Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[calendars], client=Reader)

    @with_client.tool(read_only=True, summary='I count the links you gave')
    def ics_links(reader: Reader) -> Seen:
        """How many calendar links the member reads."""
        return {'calendars': [reader.links]}

    service = serve('example-family', with_client, kit=1)
    await add(keep, 'ben-token', 'Work', WORK)

    assert (await call(keep, BEN, 'ics_links', service)).structured_content == {'calendars': [[WORK]]}


# Lists beside a sign-in.


async def test_a_new_sign_in_keeps_the_members_entries(keep: Keep) -> None:
    account = Form(fields=[Field('user', 'User', 'Your name at the calendar service')])
    both = Connector('cal', 'Your calendars', for_='everyone', png=PNG, sign_in=account, lists=[calendars])

    @both.tool(read_only=True, summary='I look at your calendars')
    def cal_seen(sign_in: SignIn) -> Seen:
        """The member's name and calendars."""
        return {'calendars': [[sign_in['user']], [entry.name for entry in sign_in.entries('calendars')]]}

    service = serve('example-family', both, kit=1)
    await post(keep, 'ben-token', '/connections/cal/sign-in', {'values': {'user': 'ben'}}, service)
    await post(keep, 'ben-token', '/connections/cal/lists/calendars/entries', {'name': 'Work', 'value': WORK}, service)
    before = await call(keep, BEN, 'cal_seen', service)
    await post(keep, 'ben-token', '/connections/cal/sign-in', {'values': {'user': 'benjamin'}}, service)

    assert before.structured_content == {'calendars': [['ben'], ['Work']]}
    assert (await call(keep, BEN, 'cal_seen', service)).structured_content == {'calendars': [['benjamin'], ['Work']]}


async def test_changing_one_list_leaves_the_others(keep: Keep) -> None:
    places = Entries('places', 'Places', 'Places to look up the weather for', value='Town')
    two = Connector('ics', 'Calendars and places', for_='everyone', png=PNG, lists=[calendars, places])

    @two.tool(read_only=True, summary='I look at your calendars and places')
    def ics_both(sign_in: SignIn) -> Seen:
        """The member's calendars and places."""
        return {'calendars': [[entry.name for entry in sign_in.entries(listed)] for listed in ('calendars', 'places')]}

    service = serve('example-family', two, kit=1)
    await post(keep, 'ben-token', '/connections/ics/lists/calendars/entries', {'name': 'Work', 'value': WORK}, service)
    await post(keep, 'ben-token', '/connections/ics/lists/places/entries', {'name': 'Home', 'value': 'Leuven'}, service)

    assert (await call(keep, BEN, 'ics_both', service)).structured_content == {'calendars': [['Work'], ['Home']]}


def test_a_service_with_a_list_does_not_start_without_its_key_and_data_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('MARCEL_KIT_SECRET_KEY', raising=False)
    monkeypatch.delenv('MARCEL_KIT_DATA', raising=False)

    with pytest.raises(
        ValueError, match=r'^this service keeps sign-ins, lists or data, so it needs MARCEL_KIT_SECRET_KEY'
    ):
        SERVICE.app(door=door())


async def test_switching_off_removes_the_members_entries_and_no_one_elses(keep: Keep) -> None:
    await add(keep, 'ann-token', 'Club', 'https://club.example/matches.ics')
    await add(keep, 'ben-token', 'Work', WORK)

    answer = await post(keep, 'ann-token', '/connections/ics/switch-off', {})

    assert answer.status_code == 200, answer.text
    assert (answer.json()['connection']['state'], entries_of(answer.json()['connection'])) == ('off', [])
    assert entries_of(await connection(keep, 'ben-token')) == [('Work', None)]


# Requests that do not fit.


@pytest.mark.parametrize(
    ('body', 'error'),
    [
        ({'name': '', 'value': WORK}, 'name must be text of 1 to 60 characters on one line'),
        ({'name': 'a\nb', 'value': WORK}, 'name must be text of 1 to 60 characters on one line'),
        ({'name': 'x' * 61, 'value': WORK}, 'name must be text of 1 to 60 characters on one line'),
        ({'name': ' ', 'value': WORK}, 'name must be text of 1 to 60 characters on one line'),
        ({'name': 'a\tb', 'value': WORK}, 'name must be text of 1 to 60 characters on one line'),
        ({'name': 3, 'value': WORK}, 'name must be text of 1 to 60 characters on one line'),
        ({'name': 'Work', 'value': ''}, 'value must be text, not empty'),
        ({'name': 'Work', 'value': None}, 'value must be text, not empty'),
    ],
)
async def test_an_entry_that_does_not_fit_is_refused_saying_why(keep: Keep, body: dict[str, Any], error: str) -> None:
    answer = await post(keep, 'ben-token', '/connections/ics/lists/calendars/entries', body)

    assert (answer.status_code, answer.json()) == (400, {'error': error})
    assert CHECKED == []


async def test_a_name_of_sixty_characters_is_taken(keep: Keep) -> None:
    answer = await add(keep, 'ben-token', 'x' * 60, WORK)

    assert entries_of(answer.json()['connection']) == [('x' * 60, None)]


async def test_a_second_entry_with_the_same_name_is_refused(keep: Keep) -> None:
    await add(keep, 'ben-token', 'Work', WORK)

    answer = await add(keep, 'ben-token', 'Work', 'https://calendar.example/other.ics')

    assert (answer.status_code, answer.json()) == (400, {'error': "Calendars already has an entry named 'Work'"})
    assert CHECKED == [('Work', WORK)]


async def test_a_list_that_does_not_exist_is_not_found(keep: Keep) -> None:
    answer = await post(keep, 'ben-token', '/connections/ics/lists/films/entries', {'name': 'A', 'value': 'b'})

    assert (answer.status_code, answer.json()) == (404, {'error': "ICS Calendars has no list 'films'"})


async def test_a_list_of_a_connection_the_member_may_not_have_is_refused(keep: Keep) -> None:
    grown_up = Connector('cal', 'Calendars by link', for_='adults', png=PNG, name='Calendars', lists=[calendars])
    service = serve('example-family', grown_up, kit=1)

    answer = await post(
        keep, 'cas-token', '/connections/cal/lists/calendars/entries', {'name': 'A', 'value': WORK}, service
    )

    assert (answer.status_code, answer.json()) == (403, {'error': 'Calendars is not for children.'})


async def test_the_list_requests_take_only_post(keep: Keep) -> None:
    async with web(SERVICE, keep) as client:
        answer = await client.get(
            '/connections/ics/lists/calendars/entries', headers={'Authorization': 'Bearer ben-token'}
        )

    assert answer.status_code == 405


async def test_the_list_requests_need_a_signed_note_or_a_personal_token(keep: Keep) -> None:
    async with web(SERVICE, keep) as client:
        anonymous = await client.post('/connections/ics/lists/calendars/entries', json={'name': 'A', 'value': WORK})
        noted = await client.post(
            '/connections/ics/lists/calendars/entries',
            json={'name': 'Work', 'value': WORK},
            headers={'Authorization': f'Bearer {note("ben", "member")}'},
        )

    assert anonymous.status_code == 401
    assert noted.status_code == 200


# Declaring.


def declared(listed: Entries) -> Connector:
    return Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[listed])


@pytest.mark.parametrize(
    ('listed', 'problem'),
    [
        (Entries('Bad id', 'Calendars', 'Calendars by link', value='Link'), "list id 'Bad id' must be lowercase"),
        (Entries('calendars', 'Two\nlines', 'Calendars by link', value='Link'), "list 'calendars': label must be one"),
        (Entries('calendars', 'Calendars', ' ', value='Link'), "list 'calendars': help must be one"),
        (Entries('calendars', 'Calendars', 'Calendars by link', value=''), "list 'calendars': value must be one"),
        (
            Entries('calendars', 'Calendars', 'Calendars by link', value='Link', value_help='a\nb'),
            "list 'calendars': value_help must be one",
        ),
        (
            Entries('calendars', 'Calendars', 'Calendars by link', value='Link', link='http://help.example'),
            "list 'calendars': link must start with https://",
        ),
        (
            Entries(
                'calendars',
                'Calendars',
                'Calendars by link',
                value='Link',
                secret=True,
                example='https://x.example/a.ics',
            ),
            "list 'calendars': a secret value may not have an example",
        ),
        (
            Entries('calendars', 'Calendars', 'Calendars by link', value='Link', example='x' * 81),
            "list 'calendars': example must be at most 80",
        ),
    ],
)
def test_a_list_is_declared_as_the_rules_say(listed: Entries, problem: str) -> None:
    with pytest.raises(DeclarationError, match=rf'^connector \'ics\': {problem}'):
        declared(listed)


def test_a_list_says_what_it_is_and_may_link_to_help() -> None:
    listed = Entries(
        'calendars',
        'Calendars',
        'Calendars by link',
        value='Link',
        value_help='Its address',
        example='Work',
        link='https://help.example',
    )

    assert declared(listed).lists == [listed]


def test_every_problem_of_every_list_is_said_at_once() -> None:
    lists = [
        'calendars',
        Entries('Bad id', 'Calendars', 'Calendars by link', value='Link'),
        Entries('places', 'Two\nlines', 'Places', value='Town', value_help='a\nb', link='http://help.example'),
    ]

    with pytest.raises(DeclarationError) as refused:
        Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=lists)  # type: ignore[arg-type]

    assert str(refused.value) == (
        "connector 'ics': lists= takes only Entries(...); "
        "list id 'Bad id' must be lowercase letters, digits and _, start with a letter, at most 32 long; "
        "list 'places': label must be one line that is not empty; "
        "list 'places': value_help must be one line that is not empty; "
        "list 'places': link must start with https://"
    )


def test_a_connector_lists_each_list_once() -> None:
    with pytest.raises(DeclarationError, match=r"two lists are named 'calendars'"):
        Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[calendars, calendars])


def test_a_tool_may_take_a_sign_in_in_a_connector_with_lists_only() -> None:
    plain = Connector('plain', 'Nothing to sign in to', for_='everyone', png=PNG)

    with pytest.raises(DeclarationError, match=r'takes a SignIn'):

        @plain.tool(read_only=True, summary='I look')
        def plain_look(sign_in: SignIn) -> Seen:
            """Looks."""
            return {'calendars': []}


def test_a_client_of_a_connector_with_lists_takes_the_sign_in() -> None:
    def no_argument() -> Reader: ...

    with pytest.raises(DeclarationError, match=r"client= takes one argument, the member's SignIn"):
        Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[calendars], client=no_argument)


def test_an_entry_never_shows_its_value_in_a_repr() -> None:
    assert WORK not in repr(Entry('e1', 'Work', WORK))


# Found by the test critic.


async def test_a_connector_with_two_lists_is_on_with_an_entry_in_one(keep: Keep) -> None:
    places = Entries('places', 'Places', 'Places to look up the weather for', value='Town')
    service = serve(
        'example-family',
        Connector('ics', 'Calendars and places', for_='everyone', png=PNG, lists=[calendars, places]),
        kit=1,
    )

    await post(keep, 'ben-token', '/connections/ics/lists/calendars/entries', {'name': 'Work', 'value': WORK}, service)

    assert (await connection(keep, 'ben-token', service))['state'] == 'on'


@pytest.mark.parametrize('wrapped', [False, True], ids=['async', 'plain, handing back an async one'])
async def test_a_check_may_be_async_and_runs_on_the_services_own_loop(keep: Keep, wrapped: bool) -> None:
    where: list[bool] = []

    async def answers(entry: Entry) -> None:
        where.append(threading.current_thread() is threading.main_thread())
        if entry.value == DEAD:
            raise SignInRefused('The calendar could not be read: it answered 404')

    check = (lambda entry: answers(entry)) if wrapped else answers
    listed = Entries('calendars', 'Calendars', 'Calendars by link', value='Link', check=check)
    service = serve(
        'example-family', Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[listed]), kit=1
    )

    answer = await post(
        keep, 'ben-token', '/connections/ics/lists/calendars/entries', {'name': 'Old', 'value': DEAD}, service
    )

    assert (answer.status_code, answer.json()) == (422, {'refused': 'The calendar could not be read: it answered 404'})
    assert entries_of(await connection(keep, 'ben-token', service)) == []
    assert where == [True], "it may use what belongs to the service's own loop, such as a web client"


async def test_another_members_call_is_answered_while_a_plain_check_is_still_waiting(keep: Keep) -> None:
    started, answered = threading.Event(), threading.Event()
    in_time: list[bool] = []
    refused: list[httpx2.Response] = []

    def waits(entry: Entry) -> None:
        """A check waiting on the outside: it goes on once the other member has their answer, or after five seconds."""
        started.set()
        in_time.append(answered.wait(5))
        raise SignInRefused('The calendar could not be read: it answered 404')

    await add(keep, 'ann-token', 'School', SCHOOL)
    listed = Entries('calendars', 'Calendars', 'Calendars by link', value='Link', check=waits)
    slow = serve(
        'example-family', Connector('slow', 'Calendars by link', for_='everyone', png=PNG, lists=[listed]), kit=1
    )

    async def bens_entry() -> None:
        path = '/connections/slow/lists/calendars/entries'
        refused.append(await post(keep, 'ben-token', path, {'name': 'Work', 'value': WORK}, slow))

    async with anyio.create_task_group() as group:
        group.start_soon(bens_entry)
        assert await anyio.to_thread.run_sync(started.wait, 5)
        # Served beside the slow one on the same event loop, as every call to one service is.
        anns = await call(keep, ANN)
        answered.set()

    assert anns.structured_content == {'calendars': [['School', SCHOOL]]}
    assert in_time == [True], "the other member's call waited for the check"
    assert [(answer.status_code, answer.json()) for answer in refused] == [
        (422, {'refused': 'The calendar could not be read: it answered 404'})
    ]


@pytest.mark.parametrize('body', [{'name': ''}, {}, {'name': 'x' * 61}, {'name': 'a\nb'}])
async def test_a_new_name_that_does_not_fit_is_refused(keep: Keep, body: dict[str, Any]) -> None:
    await add(keep, 'ben-token', 'Work', WORK)
    entry = id_of(await connection(keep, 'ben-token'), 'Work')

    answer = await post(keep, 'ben-token', f'/connections/ics/lists/calendars/entries/{entry}/rename', body)

    assert (answer.status_code, answer.json()) == (
        400,
        {'error': 'name must be text of 1 to 60 characters on one line'},
    )
    assert entries_of(await connection(keep, 'ben-token')) == [('Work', None)]


SEEN_BY_CHECK: list[list[str]] = []


def reader_check(reader: Reader) -> None:
    SEEN_BY_CHECK.append(reader.links)


async def test_a_form_check_that_asks_for_the_client_is_handed_the_members_entries(keep: Keep) -> None:
    SEEN_BY_CHECK.clear()
    account = Form(fields=[Field('user', 'User', 'Your name at the calendar service')], check=reader_check)
    both = Connector(
        'cal', 'Your calendars', for_='everyone', png=PNG, sign_in=account, lists=[calendars], client=Reader
    )
    service = serve('example-family', both, kit=1)
    await post(keep, 'ben-token', '/connections/cal/lists/calendars/entries', {'name': 'Work', 'value': WORK}, service)

    answer = await post(keep, 'ben-token', '/connections/cal/sign-in', {'values': {'user': 'ben'}}, service)

    assert answer.status_code == 200, answer.text
    assert SEEN_BY_CHECK == [[WORK]]


async def test_a_sign_in_that_stopped_working_keeps_the_entries(keep: Keep) -> None:
    account = Form(fields=[Field('user', 'User', 'Your name at the calendar service')])
    both = Connector('cal', 'Your calendars', for_='everyone', png=PNG, sign_in=account, lists=[calendars])

    @both.tool(read_only=True, summary='I look at your calendars')
    def cal_seen(sign_in: SignIn) -> Seen:
        """The member's calendars, unless the service refuses their name."""
        if sign_in['user'] == 'expired':
            raise SignInRefused('the name is no longer known')
        return {'calendars': [[entry.name for entry in sign_in.entries('calendars')]]}

    service = serve('example-family', both, kit=1)
    await post(keep, 'ben-token', '/connections/cal/sign-in', {'values': {'user': 'expired'}}, service)
    await post(keep, 'ben-token', '/connections/cal/lists/calendars/entries', {'name': 'Work', 'value': WORK}, service)
    stopped = await call(keep, BEN, 'cal_seen', service)
    await post(keep, 'ben-token', '/connections/cal/sign-in', {'values': {'user': 'ben'}}, service)

    assert (stopped.meta or {})['marcel/notConnected']['state'] == 'stopped'
    assert (await call(keep, BEN, 'cal_seen', service)).structured_content == {'calendars': [['Work']]}


# Found by the review: a change made while a new entry is being checked is not lost.


def meanwhile(keep: Keep, name: str) -> Service:
    """A list whose check, while it waits on the outside, lets another request add an entry named `name`."""

    async def slow(entry: Entry) -> None:
        if entry.name != name:
            await post(
                keep, 'ben-token', '/connections/ics/lists/calendars/entries', {'name': name, 'value': SCHOOL}, service
            )

    listed = Entries('calendars', 'Calendars', 'Calendars by link', value='Link', check=slow)
    service = serve(
        'example-family', Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[listed]), kit=1
    )
    return service


async def test_an_entry_added_while_another_is_checked_is_kept(keep: Keep) -> None:
    service = meanwhile(keep, 'School')

    answer = await post(
        keep, 'ben-token', '/connections/ics/lists/calendars/entries', {'name': 'Work', 'value': WORK}, service
    )

    assert entries_of(answer.json()['connection']) == [
        ('School', SCHOOL),
        ('Work', WORK),
    ]


async def test_a_name_taken_while_the_entry_was_checked_is_refused(keep: Keep) -> None:
    first = Entries('calendars', 'Calendars', 'Calendars by link', value='Link')

    async def slow(entry: Entry) -> None:
        await post(
            keep, 'ben-token', '/connections/ics/lists/calendars/entries', {'name': 'Work', 'value': SCHOOL}, plain
        )

    plain = serve(
        'example-family', Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[first]), kit=1
    )
    checked = Entries('calendars', 'Calendars', 'Calendars by link', value='Link', check=slow)
    service = serve(
        'example-family', Connector('ics', 'Calendars by link', for_='everyone', png=PNG, lists=[checked]), kit=1
    )

    answer = await post(
        keep, 'ben-token', '/connections/ics/lists/calendars/entries', {'name': 'Work', 'value': WORK}, service
    )

    assert (answer.status_code, answer.json()) == (400, {'error': "Calendars already has an entry named 'Work'"})
    assert entries_of(await connection(keep, 'ben-token', plain)) == [('Work', SCHOOL)]
