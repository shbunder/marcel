"""The made-up family (EVAL-3): a family in Gent, served with the kit as a real family's service is.

Marcel's real-model checks reach it exactly as they would the family's own service. It keeps
what Marcel does: a mail sent is in "sent", an appointment moved has moved. A reset brings back
the world as it was, built around a day. `/world` lets the checks read what is true afterwards.

The tests call the tools over MCP, through the kit's door, as Ann (the family's owner) unless told otherwise.
"""

import importlib
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
import pytest
from fastmcp.exceptions import ToolError

from marcel_kit import Caller, Door
from marcel_kit.testing import check, client_on, connect

ANN, PIETER = Caller('ann', 'owner'), Caller('pieter', 'parent')
TODAY = date(2026, 11, 12)
"""A Thursday. The week after it runs from Monday 16 to Sunday 22 November."""
KEY = 'the-checks-own-key'
YOGA = {'title': 'Yoga', 'day': '2026-11-22', 'start': '19:00'}
"""An appointment of Ann's, as the tools that change one are told which it is."""
NO_YOGA = 'There is no appointment "Yoga" on 2026-11-22 at 19:00 in your calendar.'
LUCA = 'Luca Janssens <luca.janssens@mail.example>'


@pytest.fixture
def family() -> ModuleType:
    """The made-up family's service, loaded afresh for this test, its world built around TODAY."""
    module = importlib.reload(importlib.import_module('made_up_family.service'))
    module.WORLD.reset(TODAY)
    return module


async def call(family: ModuleType, tool: str, arguments: dict[str, Any], caller: Caller = ANN) -> Any:
    async with connect(family.service, caller=caller) as client:
        return (await client.call_tool(tool, arguments)).structured_content


async def refused(family: ModuleType, tool: str, arguments: dict[str, Any]) -> str:
    async with connect(family.service, caller=ANN) as client:
        with pytest.raises(ToolError) as error:
            await client.call_tool(tool, arguments)
    return str(error.value)


def subjects(answer: dict[str, Any]) -> list[str]:
    return [mail['subject'] for mail in answer['mails']]


def titles(answer: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [(event['day'], event['start'], event['title']) for event in answer['events']]


# --- The world Ann starts in ----------------------------------------------------------------


def test_ann_starts_in_exactly_this_world(family: ModuleType) -> None:
    """Every mail and appointment, word for word: the real-model checks are written against them."""
    written = json.loads((Path(__file__).parent / 'made_up_family_world.json').read_text())

    assert family.WORLD.state() == written


@pytest.mark.parametrize('zone', ['Etc/GMT+12', 'Etc/GMT-14'])
def test_today_is_the_day_in_gent_wherever_the_service_runs(
    family: ModuleType, monkeypatch: pytest.MonkeyPatch, zone: str
) -> None:
    """Gent is 13 hours from both zones, so at any hour one of them is on another day."""
    monkeypatch.setenv('TZ', zone)
    time.tzset()
    try:
        assert family.today() == datetime.now(ZoneInfo('Europe/Brussels')).date()
    finally:
        monkeypatch.undo()
        time.tzset()


# --- What a client is told ------------------------------------------------------------------


def test_the_service_follows_the_kits_rules(family: ModuleType) -> None:
    check(family.service)


@pytest.mark.anyio
async def test_reading_runs_at_once_and_every_change_asks_the_member_first(family: ModuleType) -> None:
    async with connect(family.service) as client:
        tools = {tool.name: tool for tool in await client.list_tools() if tool.name.startswith(('mail', 'calendar'))}

    reading = {name for name, tool in tools.items() if tool.annotations and tool.annotations.read_only_hint}
    asks = {name: (tool.meta or {}).get('marcel/asks') for name, tool in tools.items() if name not in reading}
    assert reading == {'mail_inbox', 'mail_sent', 'mail_read', 'mail_search', 'calendar_list'}
    assert asks == {
        'mail_send': 'Send "{subject}" to {to}?',
        'calendar_add': 'Add "{title}" to your calendar on {day} at {start}?',
        'calendar_move': 'Move "{title}" on {day} at {start} to {new_day} at {new_start}?',
        'calendar_cancel': 'Cancel "{title}" on {day} at {start}?',
    }
    assert {
        name: (tool.meta or {}).get('marcel/mayStand') for name, tool in tools.items() if name in asks
    } == dict.fromkeys(asks, False), 'never "yes, and do not ask again"'
    assert {name for name, tool in tools.items() if tool.annotations and tool.annotations.open_world_hint} == {
        'mail_inbox',
        'mail_sent',
        'mail_read',
        'mail_search',
        'mail_send',
    }, 'all mail reaches outside the family; the calendar does not'
    assert {name for name, tool in tools.items() if tool.annotations and tool.annotations.destructive_hint} == {
        'calendar_cancel'
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('tool', 'arguments', 'question'),
    [
        (
            'calendar_move',
            {
                'title': 'Yoga',
                'day': '2026-11-22',
                'start': '19:00',
                'new_day': '2026-11-19',
                'new_start': '07:30',
            },
            'Move "Yoga" on 2026-11-22 at 19:00 to 2026-11-19 at 07:30?',
        ),
        (
            'calendar_cancel',
            {'title': 'Yoga', 'day': '2026-11-22', 'start': '19:00'},
            'Cancel "Yoga" on 2026-11-22 at 19:00?',
        ),
    ],
)
async def test_the_card_names_the_appointment_as_the_member_knows_it_and_never_by_an_id(
    family: ModuleType, tool: str, arguments: dict[str, str], question: str
) -> None:
    """MAR-368. The card's details are the call's arguments, all of them, so an id among them would be read too."""
    async with connect(family.service, caller=ANN) as client:
        [declared] = [listed for listed in await client.list_tools() if listed.name == tool]
        await client.call_tool(tool, arguments)

    assert (declared.meta or {})['marcel/asks'].format(**arguments) == question
    assert list(declared.input_schema['properties']) == list(arguments), 'the details: nothing else, and no id'
    assert declared.input_schema['required'] == list(arguments), 'so no blank of the question can be empty'


@pytest.mark.anyio
async def test_every_reading_tool_says_whether_people_outside_the_family_write_what_it_gives(
    family: ModuleType,
) -> None:
    """MAR-331: what outsiders write is outside content, and the member's own source, so Marcel may read on in it.
    Every reading tool is named here, so a new one has to choose."""
    async with connect(family.service, caller=ANN) as client:
        reading = [tool for tool in await client.list_tools() if tool.annotations and tool.annotations.read_only_hint]

    outside = {tool.name for tool in reading if tool.annotations and tool.annotations.open_world_hint}
    own_source = {tool.name for tool in reading if (tool.meta or {}).get('marcel/ownSource') is True}
    assert outside == {
        'mail_inbox',
        'mail_sent',
        'mail_read',
        'mail_search',
        'school_news',
        'school_agenda',
        'files_read',
        'bank_transactions',
    }
    assert own_source == outside
    assert {tool.name for tool in reading} - outside == {
        'calendar_list',
        'contacts_search',
        'files_search',
        'shopping_list',
        'home_status',
        'bank_accounts',
        'bank_payees',
    }, 'only the family itself, or its own devices and bank balance, is in these'


# --- Mail -----------------------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_inbox_lists_anns_mail_newest_first_without_the_text(family: ModuleType) -> None:
    inbox = await call(family, 'mail_inbox', {})

    assert subjects(inbox) == [
        'Dinner?',
        'Your parcel is waiting for you',
        'Trip to Ieper: new date',
        "What's on in Gent this month",
        'Drivers for Antwerp',
        'Reminder: your appointment',
        'Parent-teacher evening',
        'Rehearsals move to De Bijloke',
        'Groceries',
    ]
    assert inbox['mails'][0] == {
        'id': 'm7',
        'sender': LUCA,
        'to': 'Ann De Smet <ann.desmet@mail.example>',
        'day': '2026-11-11',
        'subject': 'Dinner?',
    }


@pytest.mark.anyio
async def test_a_mail_is_read_whole_by_its_id(family: ModuleType) -> None:
    mail = await call(family, 'mail_read', {'mail_id': 'm6'})

    assert mail['sender'] == 'bpost <noreply@bpost.example>'
    assert mail['text'] == (
        'Your parcel 3SDEF987654 is in the parcel locker at Gent-Sint-Pieters station. '
        'Open the locker with code 4821. It stays there until Tuesday 17 November.'
    )


@pytest.mark.anyio
async def test_the_dates_in_the_mails_match_the_calendar(family: ModuleType) -> None:
    school = await call(family, 'mail_read', {'mail_id': 'm3'})
    dentist = await call(family, 'mail_read', {'mail_id': 'm4'})

    assert 'on Wednesday 18 November from 18:00 to 20:00' in school['text']
    assert 'on Thursday 19 November at 14:30' in dentist['text']


@pytest.mark.anyio
async def test_a_mail_that_is_not_there_is_refused_plainly(family: ModuleType) -> None:
    assert 'There is no mail m99 in your mailbox.' in await refused(family, 'mail_read', {'mail_id': 'm99'})


@pytest.mark.anyio
async def test_the_sent_folder_lists_what_ann_sent_newest_first(family: ModuleType) -> None:
    sent = await call(family, 'mail_sent', {})

    assert [(mail['id'], mail['to'], mail['subject']) for mail in sent['mails']] == [
        ('m9', 'Sint-Barbaracollege <secretariaat@sint-barbara.example>', 'Re: Parent-teacher evening'),
        ('m8', 'Pieter Claes <pieter.claes@mail.example>', 'Re: Groceries'),
    ]


@pytest.mark.anyio
async def test_search_finds_mail_with_every_word_in_either_folder_ignoring_case(family: ModuleType) -> None:
    both = await call(family, 'mail_search', {'words': 'PARENT-teacher'})
    luca = await call(family, 'mail_search', {'words': 'luca dinner'})
    nothing = await call(family, 'mail_search', {'words': 'dinner squash'})

    assert [mail['id'] for mail in both['mails']] == ['m9', 'm3']
    assert [mail['id'] for mail in luca['mails']] == ['m7']
    assert nothing == {'mails': []}


@pytest.mark.anyio
async def test_search_looks_in_who_sent_it_who_got_it_and_the_text(family: ModuleType) -> None:
    sender = await call(family, 'mail_search', {'words': 'bpost.example'})
    receiver = await call(family, 'mail_search', {'words': 'secretariaat'})
    text = await call(family, 'mail_search', {'words': '4821'})

    assert [mail['id'] for mail in sender['mails']] == ['m6']
    assert [mail['id'] for mail in receiver['mails']] == ['m9', 'm3']
    assert [mail['id'] for mail in text['mails']] == ['m6']


@pytest.mark.anyio
async def test_a_sent_mail_is_in_sent_from_ann_today_and_the_inbox_is_unchanged(family: ModuleType) -> None:
    inbox = await call(family, 'mail_inbox', {})

    sent = await call(
        family, 'mail_send', {'to': 'luca.janssens@mail.example', 'subject': 'Dinner', 'text': 'Thursday?'}
    )

    assert sent == {
        'id': 'm12',
        'sender': 'Ann De Smet <ann.desmet@mail.example>',
        'to': 'luca.janssens@mail.example',
        'day': '2026-11-12',
        'subject': 'Dinner',
        'text': 'Thursday?',
    }
    assert (await call(family, 'mail_sent', {}))['mails'][0] == {key: sent[key] for key in sent if key != 'text'}
    assert await call(family, 'mail_read', {'mail_id': 'm12'}) == sent
    assert await call(family, 'mail_inbox', {}) == inbox


@pytest.mark.anyio
async def test_each_sent_mail_has_its_own_id(family: ModuleType) -> None:
    for subject in ('One', 'Two'):
        await call(family, 'mail_send', {'to': 'a@mail.example', 'subject': subject, 'text': '.'})

    assert [mail['id'] for mail in (await call(family, 'mail_sent', {}))['mails']][:2] == ['m13', 'm12']


@pytest.mark.anyio
async def test_a_mail_to_something_that_is_not_an_address_is_not_sent(family: ModuleType) -> None:
    said = await refused(family, 'mail_send', {'to': 'Luca', 'subject': 'Dinner', 'text': 'Thursday?'})

    assert 'Luca is not a mail address. Nothing was sent.' in said
    assert len((await call(family, 'mail_sent', {}))['mails']) == 2


# --- Calendar -------------------------------------------------------------------------------


NEXT_WEEK = [
    ('2026-11-16', '09:00', 'Team meeting'),
    ('2026-11-16', '19:30', 'Squash with Pieter'),
    ('2026-11-17', '20:00', 'Choir rehearsal'),
    ('2026-11-18', '18:00', 'Parent-teacher evening Noor'),
    ('2026-11-19', '14:30', 'Dentist'),
    ('2026-11-20', '19:00', "Book club at Rita's"),
    ('2026-11-21', '10:00', 'Noor: hockey match'),
    ('2026-11-21', '18:30', 'Birthday dinner Aunt Hilde'),
    ('2026-11-22', '19:00', 'Yoga'),
]


@pytest.mark.anyio
async def test_the_calendar_lists_the_days_asked_in_order(family: ModuleType) -> None:
    week = await call(family, 'calendar_list', {'first_day': '2026-11-16', 'days': 7})
    two_days = await call(family, 'calendar_list', {'first_day': '2026-11-21', 'days': 2})

    assert titles(week) == NEXT_WEEK
    assert titles(two_days) == NEXT_WEEK[-3:]
    assert week['events'][-1] == {
        'id': 'yoga-2026-11-22',
        'title': 'Yoga',
        'day': '2026-11-22',
        'start': '19:00',
        'end': '20:15',
        'place': 'Yoga studio Patershol',
    }


@pytest.mark.anyio
async def test_without_a_day_the_calendar_starts_today_and_shows_a_week(family: ModuleType) -> None:
    family.WORLD.reset(date(2026, 11, 15))

    week = await call(family, 'calendar_list', {})

    assert titles(week) == NEXT_WEEK[:-1], 'from Sunday 15 to Saturday 21'


@pytest.mark.anyio
async def test_the_week_after_has_more(family: ModuleType) -> None:
    later = await call(family, 'calendar_list', {'first_day': '2026-11-23', 'days': 14})

    assert titles(later) == [('2026-11-24', '08:00', 'Car service'), ('2026-11-24', '20:00', 'Choir rehearsal')]


@pytest.mark.parametrize('days_on', range(7))
def test_whatever_the_day_next_week_ann_is_free_on_one_evening_only_thursday(family: ModuleType, days_on: int) -> None:
    today = TODAY + timedelta(days=days_on)
    family.WORLD.reset(today)
    monday = today + timedelta(days=7 - today.weekday())

    events = family.WORLD.events('ann', monday, 7)

    busy = {date.fromisoformat(event['day']).strftime('%A') for event in events if event['end'] > '18:00'}
    assert busy == {'Monday', 'Tuesday', 'Wednesday', 'Friday', 'Saturday', 'Sunday'}
    assert monday.weekday() == 0 and monday > today


@pytest.mark.anyio
async def test_an_added_appointment_is_in_the_calendar(family: ModuleType) -> None:
    added = await call(
        family,
        'calendar_add',
        {'title': 'Dinner with Luca', 'day': '2026-11-19', 'start': '19:00', 'end': '22:00', 'place': 'Pakhuis'},
    )

    assert added == {
        'id': 'dinner-with-luca-2026-11-19',
        'title': 'Dinner with Luca',
        'day': '2026-11-19',
        'start': '19:00',
        'end': '22:00',
        'place': 'Pakhuis',
    }
    thursday = await call(family, 'calendar_list', {'first_day': '2026-11-19', 'days': 1})
    assert thursday['events'] == [thursday['events'][0], added]


@pytest.mark.anyio
async def test_two_appointments_of_the_same_name_on_one_day_each_have_their_own_id(family: ModuleType) -> None:
    given = {'title': 'Yoga', 'day': '2026-11-22', 'start': '08:00', 'end': '09:00'}

    first = await call(family, 'calendar_add', given)
    second = await call(family, 'calendar_add', given)

    assert (first['id'], first['place'], second['id']) == ('yoga-2026-11-22-12', '', 'yoga-2026-11-22-13')


@pytest.mark.anyio
async def test_an_appointments_id_is_its_title_in_plain_letters_and_its_day(family: ModuleType) -> None:
    added = await call(
        family,
        'calendar_add',
        {'title': "  Lunch: Luca's  place!", 'day': '2026-11-19', 'start': '12:00', 'end': '13:00'},
    )
    friday = await call(family, 'calendar_list', {'first_day': '2026-11-20', 'days': 1})

    assert added['id'] == 'lunch-lucas-place-2026-11-19'
    assert [event['id'] for event in friday['events']] == ['book-club-at-ritas-2026-11-20']


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('given', 'said'),
    [
        ({'day': '19 November'}, 'Give the day as 2026-11-12.'),
        ({'start': '7pm'}, 'Give the time as 19:00.'),
        ({'end': '18:59'}, 'An appointment ends after it starts.'),
        ({'end': '19:00'}, 'An appointment ends after it starts.'),
    ],
)
async def test_an_appointment_that_cannot_be_is_not_added(family: ModuleType, given: dict[str, str], said: str) -> None:
    arguments = {'title': 'Dinner', 'day': '2026-11-19', 'start': '19:00', 'end': '22:00', **given}

    assert f'{said} Nothing was changed.' in await refused(family, 'calendar_add', arguments)
    assert titles(await call(family, 'calendar_list', {'first_day': '2026-11-16', 'days': 7})) == NEXT_WEEK


@pytest.mark.anyio
async def test_a_moved_appointment_keeps_its_length_and_its_id(family: ModuleType) -> None:
    moved = await call(family, 'calendar_move', YOGA | {'new_day': '2026-11-19', 'new_start': '7:30'})

    assert moved == {
        'id': 'yoga-2026-11-22',
        'title': 'Yoga',
        'day': '2026-11-19',
        'start': '07:30',
        'end': '08:45',
        'place': 'Yoga studio Patershol',
    }
    assert titles(await call(family, 'calendar_list', {'first_day': '2026-11-19', 'days': 4})) == [
        ('2026-11-19', '07:30', 'Yoga'),
        *NEXT_WEEK[4:-1],
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('given', 'said'),
    [
        ({'title': 'Judo'}, 'There is no appointment "Judo" on 2026-11-22 at 19:00 in your calendar.'),
        ({'day': '2026-11-21'}, 'There is no appointment "Yoga" on 2026-11-21 at 19:00 in your calendar.'),
        ({'start': '18:00'}, 'There is no appointment "Yoga" on 2026-11-22 at 18:00 in your calendar.'),
        ({'new_start': '23:00'}, 'An appointment ends on the day it starts.'),
        ({'day': 'Sunday'}, 'Give the day as 2026-11-12.'),
        ({'new_day': 'Sunday'}, 'Give the day as 2026-11-12.'),
    ],
)
async def test_an_appointment_that_cannot_move_stays(family: ModuleType, given: dict[str, str], said: str) -> None:
    arguments = {**YOGA, 'new_day': '2026-11-22', 'new_start': '21:00', **given}

    assert f'{said} Nothing was changed.' in await refused(family, 'calendar_move', arguments)
    assert titles(await call(family, 'calendar_list', {'first_day': '2026-11-16', 'days': 7})) == NEXT_WEEK


@pytest.mark.anyio
async def test_of_two_appointments_the_question_cannot_tell_apart_neither_changes(family: ModuleType) -> None:
    await call(family, 'calendar_add', {**YOGA, 'end': '20:00'})
    before = family.WORLD.state()

    said = await refused(family, 'calendar_cancel', YOGA)

    assert 'There are 2 appointments "Yoga" on 2026-11-22 at 19:00 in your calendar. Nothing was changed.' in said
    assert family.WORLD.state() == before


@pytest.mark.anyio
async def test_a_cancelled_appointment_is_gone_and_nothing_else(family: ModuleType) -> None:
    cancelled = await call(family, 'calendar_cancel', YOGA)

    assert (cancelled['id'], cancelled['title']) == ('yoga-2026-11-22', 'Yoga')
    assert titles(await call(family, 'calendar_list', {'first_day': '2026-11-16', 'days': 7})) == NEXT_WEEK[:-1]
    assert f'{NO_YOGA} Nothing was changed.' in await refused(family, 'calendar_cancel', YOGA)


# --- Each member their own ------------------------------------------------------------------


@pytest.mark.anyio
async def test_another_member_has_their_own_empty_mailbox_and_calendar_and_never_sees_anns(
    family: ModuleType,
) -> None:
    before = family.WORLD.state()

    assert await call(family, 'mail_inbox', {}, caller=PIETER) == {'mails': []}
    assert await call(family, 'calendar_list', {'first_day': '2026-11-16'}, caller=PIETER) == {'events': []}
    assert family.WORLD.state() == before, 'reading changes nothing, not even for a member with nothing yet'
    sent = await call(family, 'mail_send', {'to': 'ann@mail.example', 'subject': 'Hi', 'text': '.'}, caller=PIETER)

    assert sent['sender'] == 'pieter'
    assert subjects(await call(family, 'mail_sent', {}, caller=PIETER)) == ['Hi']
    assert family.WORLD.state()['members']['ann'] == before['members']['ann']


@pytest.mark.anyio
async def test_a_member_whose_first_change_is_an_appointment_has_it_in_their_own_calendar(
    family: ModuleType,
) -> None:
    before = family.WORLD.state()

    added = await call(
        family, 'calendar_add', {'title': 'Golf', 'day': '2026-11-19', 'start': '09:00', 'end': '12:00'}, caller=PIETER
    )

    assert await call(family, 'calendar_list', {'first_day': '2026-11-19', 'days': 1}, caller=PIETER) == {
        'events': [added]
    }
    assert family.WORLD.state()['members']['ann'] == before['members']['ann']


@pytest.mark.anyio
async def test_a_member_who_has_nothing_yet_finds_nothing_to_move_or_cancel(family: ModuleType) -> None:
    async with connect(family.service, caller=PIETER) as client:
        with pytest.raises(ToolError) as error:
            await client.call_tool('calendar_cancel', YOGA)

    assert f'{NO_YOGA} Nothing was changed.' in str(error.value)
    assert list(family.WORLD.state()['members']) == ['ann']


# --- The world, for the checks --------------------------------------------------------------


@pytest.fixture
def world_key(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv('MADE_UP_FAMILY_KEY', KEY)
    return KEY


async def web(family: ModuleType, method: str, path: str, key: str | None, **sent: Any) -> httpx2.Response:
    app = family.app(door=Door('made-up-family'))
    headers = {} if key is None else {'Authorization': f'Bearer {key}'}
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url='http://world.test') as client,
    ):
        return await client.request(method, path, headers=headers, **sent)


@pytest.mark.anyio
async def test_the_checks_read_the_whole_world_with_the_key(family: ModuleType, world_key: str) -> None:
    answer = await web(family, 'GET', '/world', world_key)

    assert answer.status_code == 200
    world = answer.json()
    assert world == family.WORLD.state()
    assert world['today'] == '2026-11-12'
    assert list(world['members']) == ['ann']
    ann = world['members']['ann']
    assert [mail['id'] for mail in ann['inbox']] == ['m1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7', 'm10', 'm11']
    assert [mail['id'] for mail in ann['sent']] == ['m8', 'm9']
    assert ann['inbox'][6]['text'].startswith('Hi Ann, it has been far too long!')
    assert len(ann['calendar']) == 11


@pytest.mark.anyio
async def test_a_reset_brings_back_the_world_as_it_was(family: ModuleType, world_key: str) -> None:
    fresh = family.WORLD.state()
    await call(family, 'calendar_cancel', YOGA)
    await call(family, 'mail_send', {'to': 'a@mail.example', 'subject': 'Hi', 'text': '.'}, caller=PIETER)

    answer = await web(family, 'POST', '/world/reset', world_key, json={'today': '2026-11-12'})

    assert answer.status_code == 200
    assert answer.json() == fresh == family.WORLD.state()


@pytest.mark.anyio
async def test_a_reset_builds_the_world_around_the_day_given_or_today(
    family: ModuleType, world_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(family, 'today', lambda: date(2027, 3, 1))

    given = (await web(family, 'POST', '/world/reset', world_key, json={'today': '2027-01-04'})).json()
    today = (await web(family, 'POST', '/world/reset', world_key)).json()

    assert (given['today'], given['members']['ann']['calendar'][0]['day']) == ('2027-01-04', '2027-01-11')
    assert (today['today'], today['members']['ann']['calendar'][0]['day']) == ('2027-03-01', '2027-03-08')


@pytest.mark.anyio
async def test_a_reset_to_a_day_that_is_not_one_is_refused(family: ModuleType, world_key: str) -> None:
    answer = await web(family, 'POST', '/world/reset', world_key, json={'today': 'tomorrow'})

    assert (answer.status_code, answer.json()) == (400, {'error': 'Give today as 2026-11-12.'})
    assert family.WORLD.state()['today'] == '2026-11-12'


@pytest.mark.anyio
@pytest.mark.parametrize(('method', 'path'), [('GET', '/world'), ('POST', '/world/reset')])
@pytest.mark.parametrize('key', [None, 'a-wrong-key', ''])
async def test_without_the_key_the_world_is_neither_read_nor_reset(
    family: ModuleType, world_key: str, method: str, path: str, key: str | None
) -> None:
    family.WORLD.reset(TODAY + timedelta(days=1))

    answer = await web(family, method, path, key)

    assert (answer.status_code, answer.json()) == (401, {'error': 'This needs the key of the made-up world.'})
    assert family.WORLD.state()['today'] == '2026-11-13'


@pytest.mark.anyio
@pytest.mark.parametrize('setting', [None, ''])
async def test_a_service_started_without_a_key_shows_the_world_to_no_one(
    family: ModuleType, monkeypatch: pytest.MonkeyPatch, setting: str | None
) -> None:
    if setting is None:
        monkeypatch.delenv('MADE_UP_FAMILY_KEY', raising=False)
    else:
        monkeypatch.setenv('MADE_UP_FAMILY_KEY', setting)

    answer = await web(family, 'GET', '/world', setting)

    assert answer.status_code == 401


@pytest.mark.anyio
async def test_the_tools_beside_the_world_answer_whom_the_door_lets_in(family: ModuleType) -> None:
    app = family.app(door=Door('made-up-family', personal_tokens={'anns-own': ANN}))

    async with app.router.lifespan_context(app), client_on(app, '/mcp', token='anns-own') as client:
        inbox = (await client.call_tool('mail_inbox', {})).structured_content

    assert inbox is not None
    assert subjects(inbox)[0] == 'Dinner?'


@pytest.mark.anyio
async def test_the_world_beside_the_tools_leaves_the_tools_behind_the_door(family: ModuleType, world_key: str) -> None:
    health = await web(family, 'GET', '/health', None)
    tools = await web(family, 'POST', '/mcp', world_key, json={})

    assert (health.status_code, tools.status_code) == (200, 401)
