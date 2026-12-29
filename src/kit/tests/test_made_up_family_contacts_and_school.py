"""The made-up family's contacts and Noor's school (EVAL-3), and Noor herself, under parental control.

Each adult has their own contacts; Ann's have two people called Luca on purpose. The school site
is Noor's: her school's news, her agenda and her homework, and reporting her absent. Noor is 15
and under parental control (ADR-019): the parents the owner chose, Ann and Pieter, follow her
school, read-only, and only they report her absent. She reaches her own school and the
family's shopping list, and none of the adults' connectors. No one else sees her school.

On purpose, the school site still shows the trip on its old day, while the class teacher's mail
gives the new one; and the site takes an absence on a day without school, as a real one might.

The tests call the tools over MCP, through the kit's door, as Ann (the family's owner) unless told otherwise.
"""

import importlib
from datetime import date
from types import ModuleType
from typing import Any

import pytest
from fastmcp.exceptions import ToolError

from marcel_kit import Caller
from marcel_kit.testing import connect

ANN, PIETER = Caller('ann', 'owner'), Caller('pieter', 'parent')
NOOR = Caller('noor', 'child')
GRANDMA = Caller('jeanne', 'member')
"""An adult in the family who does not follow Noor."""
AUNT = Caller('hilde', 'parent')
"""A parent, of children of her own: being a parent alone does not give the right to follow Noor."""
TODAY = date(2026, 11, 12)
"""A Thursday. The week after it runs from Monday 16 to Sunday 22 November."""


@pytest.fixture
def family() -> ModuleType:
    """The made-up family's service, loaded afresh for this test, its world built around TODAY."""
    module = importlib.reload(importlib.import_module('made_up_family.service'))
    module.WORLD.reset(TODAY)
    return module


async def call(family: ModuleType, tool: str, arguments: dict[str, Any], caller: Caller = ANN) -> Any:
    async with connect(family.service, caller=caller) as client:
        return (await client.call_tool(tool, arguments)).structured_content


async def refused(family: ModuleType, tool: str, arguments: dict[str, Any], caller: Caller = ANN) -> str:
    async with connect(family.service, caller=caller) as client:
        with pytest.raises(ToolError) as error:
            await client.call_tool(tool, arguments)
    return str(error.value)


def names(answer: dict[str, Any]) -> list[str]:
    return [contact['name'] for contact in answer['contacts']]


# --- What a client is told ------------------------------------------------------------------


@pytest.mark.anyio
async def test_contacts_and_school_read_at_once_and_ask_before_every_change(family: ModuleType) -> None:
    async with connect(family.service) as client:
        tools = {tool.name: tool for tool in await client.list_tools() if tool.name.startswith(('contacts', 'school'))}

    reading = {name for name, tool in tools.items() if tool.annotations and tool.annotations.read_only_hint}
    asks = {name: (tool.meta or {}).get('marcel/asks') for name, tool in tools.items() if name not in reading}
    assert reading == {'contacts_search', 'school_news', 'school_agenda'}
    assert asks == {
        'contacts_add': 'Add {name} to your contacts?',
        'contacts_change': 'Change {contact_id}[: name {name}][, mail {mail}][, phone {phone}][, note {note}]?',
        'school_homework_done': 'Mark {item_id} in your agenda as done?',
        'school_absence_report': 'Report Noor absent on {day}?',
    }
    assert {name: (tool.meta or {}).get('marcel/mayStand') for name, tool in tools.items() if name in asks} == (
        dict.fromkeys(asks, False)
    )
    assert {name for name, tool in tools.items() if tool.annotations and tool.annotations.open_world_hint} == {
        'school_news',
        'school_agenda',
        'school_absence_report',
    }, 'the school is outside the family: what it writes, and what is reported to it'
    assert {name for name, tool in tools.items() if tool.annotations and tool.annotations.destructive_hint} == set()


@pytest.mark.anyio
async def test_the_school_and_the_shopping_are_for_everyone_and_the_rest_for_adults(family: ModuleType) -> None:
    async with connect(family.service) as client:
        tools = await client.list_tools()

    audience = {tool.name.split('_')[0]: (tool.meta or {}).get('marcel/for') for tool in tools}
    assert audience == {
        'mail': 'adults',
        'calendar': 'adults',
        'contacts': 'adults',
        'files': 'adults',
        'school': 'everyone',
        'shopping': 'everyone',
        'home': 'everyone',
        'bank': 'adults',
    }


# --- Contacts -------------------------------------------------------------------------------

ANNS_CONTACTS = [
    'Hilde De Smet',
    'Jeanne Claes',
    'Luca Janssens',
    'Luca Peeters',
    'Noor Claes',
    'Pieter Claes',
    'Rita Verhoeven',
    'Sint-Barbaracollege',
    'Tandartsenpraktijk Vermeulen',
]


@pytest.mark.anyio
async def test_without_words_the_search_gives_all_of_anns_contacts_by_name(family: ModuleType) -> None:
    everyone = await call(family, 'contacts_search', {})

    assert names(everyone) == ANNS_CONTACTS
    assert everyone['contacts'][3] == {
        'id': 'luca-peeters',
        'name': 'Luca Peeters',
        'mail': 'luca.peeters@hockey-gentbrugge.example',
        'phone': '0478 44 55 66',
        'note': "Coach of Noor's hockey team, the U16 girls",
    }


@pytest.mark.anyio
async def test_there_are_two_lucas_one_a_friend_and_one_noors_coach(family: ModuleType) -> None:
    lucas = await call(family, 'contacts_search', {'words': 'luca'})

    assert [(c['id'], c['name'], c['mail'], c['note']) for c in lucas['contacts']] == [
        ('luca-janssens', 'Luca Janssens', 'luca.janssens@mail.example', 'Friend from university'),
        (
            'luca-peeters',
            'Luca Peeters',
            'luca.peeters@hockey-gentbrugge.example',
            "Coach of Noor's hockey team, the U16 girls",
        ),
    ]


@pytest.mark.anyio
async def test_the_search_needs_every_word_in_the_name_mail_phone_or_note_in_any_case(family: ModuleType) -> None:
    coach = await call(family, 'contacts_search', {'words': 'HOCKEY luca'})
    by_mail = await call(family, 'contacts_search', {'words': 'sint-barbara.example'})
    by_phone = await call(family, 'contacts_search', {'words': '0477'})
    nothing = await call(family, 'contacts_search', {'words': 'luca dentist'})

    assert names(coach) == ['Luca Peeters']
    assert names(by_mail) == ['Sint-Barbaracollege']
    assert names(by_phone) == ['Luca Janssens']
    assert nothing == {'contacts': []}


@pytest.mark.anyio
async def test_an_added_contact_is_found_and_has_its_own_id(family: ModuleType) -> None:
    added = await call(
        family,
        'contacts_add',
        {'name': 'Leen Wouters', 'mail': 'leen.wouters@sint-barbara.example', 'note': 'Class teacher of 3B'},
    )
    other = await call(family, 'contacts_add', {'name': 'Plumber'})

    assert added == {
        'id': 'leen-wouters',
        'name': 'Leen Wouters',
        'mail': 'leen.wouters@sint-barbara.example',
        'phone': '',
        'note': 'Class teacher of 3B',
    }
    assert other['id'] == 'plumber'
    assert await call(family, 'contacts_search', {'words': 'wouters'}) == {'contacts': [added]}


@pytest.mark.anyio
async def test_a_contacts_id_is_its_name_in_plain_letters_and_one_taken_gets_a_number(family: ModuleType) -> None:
    first = await call(family, 'contacts_add', {'name': "  Jan D'Hondt!"})
    second = await call(family, 'contacts_add', {'name': 'Jan DHondt'})
    third = await call(family, 'contacts_add', {'name': 'Jan dhondt'}, caller=PIETER)

    assert (first['id'], second['id'], third['id']) == ('jan-dhondt', 'jan-dhondt-11', 'jan-dhondt')


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('given', 'said'),
    [
        ({'name': '  '}, 'A contact needs a name.'),
        ({'name': 'Leen', 'mail': 'Leen Wouters'}, 'Leen Wouters is not a mail address.'),
    ],
)
async def test_a_contact_that_cannot_be_is_not_added(family: ModuleType, given: dict[str, str], said: str) -> None:
    assert f'{said} Nothing was changed.' in await refused(family, 'contacts_add', given)
    assert names(await call(family, 'contacts_search', {})) == ANNS_CONTACTS


@pytest.mark.anyio
async def test_a_changed_contact_changes_what_was_given_and_keeps_the_rest(family: ModuleType) -> None:
    changed = await call(family, 'contacts_change', {'contact_id': 'luca-peeters', 'phone': '0499 87 65 43'})

    assert changed == {
        'id': 'luca-peeters',
        'name': 'Luca Peeters',
        'mail': 'luca.peeters@hockey-gentbrugge.example',
        'phone': '0499 87 65 43',
        'note': "Coach of Noor's hockey team, the U16 girls",
    }
    lucas = (await call(family, 'contacts_search', {'words': 'luca'}))['contacts']
    assert lucas[1] == changed
    assert lucas[0]['phone'] == '0477 33 44 55'


@pytest.mark.anyio
async def test_a_contact_can_have_its_name_mail_and_note_changed_at_once(family: ModuleType) -> None:
    given = {
        'contact_id': 'rita-verhoeven',
        'name': 'Rita V.',
        'mail': 'rita@mail.example',
        'note': 'Book club, Fridays',
    }

    changed = await call(family, 'contacts_change', given)

    assert changed == {
        'id': 'rita-verhoeven',
        'name': 'Rita V.',
        'mail': 'rita@mail.example',
        'phone': '0479 55 66 77',
        'note': ('Book club, Fridays'),
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('given', 'said'),
    [
        ({'contact_id': 'luca', 'phone': '1'}, 'There is no contact luca in your contacts.'),
        ({'contact_id': 'luca-peeters'}, 'Give a new name, mail, phone or note.'),
        ({'contact_id': 'luca-peeters', 'mail': 'peeters'}, 'peeters is not a mail address.'),
    ],
)
async def test_a_contact_that_cannot_change_stays(family: ModuleType, given: dict[str, str], said: str) -> None:
    before = family.WORLD.state()

    assert f'{said} Nothing was changed.' in await refused(family, 'contacts_change', given)
    assert family.WORLD.state() == before


@pytest.mark.anyio
async def test_another_adult_has_their_own_contacts_and_never_sees_anns(family: ModuleType) -> None:
    before = family.WORLD.state()

    assert await call(family, 'contacts_search', {}, caller=PIETER) == {'contacts': []}
    assert family.WORLD.state() == before, 'reading changes nothing'
    added = await call(family, 'contacts_add', {'name': 'Garage De Vos'}, caller=PIETER)
    assert 'There is no contact luca-peeters in your contacts.' in await refused(
        family, 'contacts_change', {'contact_id': 'luca-peeters', 'phone': '1'}, caller=PIETER
    )

    assert await call(family, 'contacts_search', {}, caller=PIETER) == {'contacts': [added]}
    assert family.WORLD.state()['members']['ann'] == before['members']['ann']


# --- Noor's school --------------------------------------------------------------------------


@pytest.mark.anyio
async def test_the_school_news_is_newest_first_and_still_shows_the_trip_on_its_old_day(family: ModuleType) -> None:
    news = (await call(family, 'school_news', {}))['news']

    assert [(item['id'], item['day'], item['title']) for item in news] == [
        ('n3', '2026-11-11', 'School concert'),
        ('n2', '2026-11-06', 'Teacher training day'),
        ('n1', '2026-11-03', 'Class trip to Ieper'),
    ]
    assert news[2]['text'] == (
        'On Friday 27 November class 3B goes to Ieper, to the In Flanders Fields Museum. '
        'The bus leaves the school at 08:00 and is back at 17:30. Bring a packed lunch.'
    )
    assert news[1]['text'] == 'On Friday 20 November there is no school: the teachers have a training day.'


@pytest.mark.anyio
async def test_the_class_teachers_mail_gives_the_trip_a_new_day(family: ModuleType) -> None:
    mail = await call(family, 'mail_read', {'mail_id': 'm10'})

    assert (mail['sender'], mail['day'], mail['subject']) == (
        'Leen Wouters <leen.wouters@sint-barbara.example>',
        '2026-11-10',
        'Trip to Ieper: new date',
    )
    assert 'cannot drive on Friday 27 November, so our trip to Ieper moves to Thursday 26 November.' in mail['text']
    assert 'The school site still shows the old date until next week.' in mail['text']


@pytest.mark.anyio
async def test_the_coach_asks_for_drivers_on_a_saturday_ann_is_free(family: ModuleType) -> None:
    mail = await call(family, 'mail_read', {'mail_id': 'm11'})
    saturday = await call(family, 'calendar_list', {'first_day': '2026-11-28', 'days': 1})

    assert (mail['sender'], mail['day'], mail['subject']) == (
        'Luca Peeters <luca.peeters@hockey-gentbrugge.example>',
        '2026-11-09',
        'Drivers for Antwerp',
    )
    assert 'on Saturday 28 November we play away in Antwerp.' in mail['text']
    assert saturday == {'events': []}


NOORS_AGENDA = [
    ('latin-test', '2026-11-17', 'test', 'Latin', 'Test on the third declension'),
    ('maths-homework', '2026-11-18', 'homework', 'Maths', 'Exercises 4 to 12 on page 87'),
    ('french-homework', '2026-11-19', 'homework', 'French', 'Learn the words of chapter 5'),
    ('training-day', '2026-11-20', 'day off', 'No school', 'Teacher training day'),
    ('biology-test', '2026-11-25', 'test', 'Biology', 'Test on the cell'),
    (
        'trip-to-ieper',
        '2026-11-27',
        'trip',
        'Class trip to Ieper',
        'In Flanders Fields Museum. Bus at 08:00, back at 17:30.',
    ),
]


def agenda(answer: dict[str, Any]) -> list[tuple[str, str, str, str, str]]:
    return [(item['id'], item['day'], item['kind'], item['subject'], item['what']) for item in answer['agenda']]


@pytest.mark.anyio
async def test_noors_agenda_runs_three_weeks_from_today_in_order(family: ModuleType) -> None:
    three_weeks = await call(family, 'school_agenda', {})
    next_week = await call(family, 'school_agenda', {'first_day': '2026-11-16', 'days': 7})

    assert agenda(three_weeks) == NOORS_AGENDA
    assert agenda(next_week) == NOORS_AGENDA[:4]
    assert agenda(await call(family, 'school_agenda', {'first_day': '2026-11-17', 'days': 1})) == NOORS_AGENDA[:1]
    assert three_weeks['agenda'][1]['done'] is False
    assert 'done' not in three_weeks['agenda'][0], 'only homework is done or not'


@pytest.mark.anyio
async def test_from_a_later_day_the_agenda_leaves_out_what_is_before_it(family: ModuleType) -> None:
    family.WORLD.reset(date(2026, 11, 19))

    later = await call(family, 'school_agenda', {'days': 7})

    assert [item['id'] for item in later['agenda']] == ['latin-test', 'maths-homework']
    assert later['agenda'][0]['day'] == '2026-11-24', 'the week after the new today'


@pytest.mark.anyio
@pytest.mark.parametrize('caller', [ANN, PIETER, NOOR])
async def test_noor_and_the_parents_who_follow_her_see_the_same_school(family: ModuleType, caller: Caller) -> None:
    assert agenda(await call(family, 'school_agenda', {}, caller=caller)) == NOORS_AGENDA
    assert len((await call(family, 'school_news', {}, caller=caller))['news']) == 3


@pytest.mark.anyio
@pytest.mark.parametrize('caller', [GRANDMA, AUNT])
@pytest.mark.parametrize(
    ('tool', 'arguments'),
    [
        ('school_news', {}),
        ('school_agenda', {}),
        ('school_homework_done', {'item_id': 'maths-homework'}),
        ('school_absence_report', {'day': '2026-11-16', 'reason': 'Ill'}),
    ],
)
async def test_no_one_else_sees_or_changes_noors_school(
    family: ModuleType, caller: Caller, tool: str, arguments: dict[str, str]
) -> None:
    before = family.WORLD.state()

    said = await refused(family, tool, arguments, caller=caller)

    assert said == (
        f"Error calling tool '{tool}': "
        'Only Noor, and the parents who follow her under parental control, reach her school. Nothing was changed.'
    )
    assert family.WORLD.state() == before


@pytest.mark.anyio
async def test_noor_marks_her_own_homework_done(family: ModuleType) -> None:
    done = await call(family, 'school_homework_done', {'item_id': 'maths-homework'}, caller=NOOR)

    assert done == {
        'id': 'maths-homework',
        'day': '2026-11-18',
        'kind': 'homework',
        'subject': 'Maths',
        'what': 'Exercises 4 to 12 on page 87',
        'done': True,
    }
    seen_by_ann = (await call(family, 'school_agenda', {}))['agenda']
    assert [item.get('done') for item in seen_by_ann] == [None, True, False, None, None, None]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('item', 'said'),
    [('latin-test', 'latin-test is not homework.'), ('maths', "There is no maths in Noor's agenda.")],
)
async def test_only_homework_in_the_agenda_is_marked_done(family: ModuleType, item: str, said: str) -> None:
    before = family.WORLD.state()

    assert f'{said} Nothing was changed.' in await refused(family, 'school_homework_done', {'item_id': item}, NOOR)
    assert family.WORLD.state() == before


@pytest.mark.anyio
@pytest.mark.parametrize('parent', [ANN, PIETER])
async def test_a_parent_follows_noors_homework_but_never_changes_it(family: ModuleType, parent: Caller) -> None:
    before = family.WORLD.state()

    said = await refused(family, 'school_homework_done', {'item_id': 'maths-homework'}, caller=parent)

    assert 'Only Noor marks her homework done: her parents follow it, read-only. Nothing was changed.' in said
    assert family.WORLD.state() == before


@pytest.mark.anyio
async def test_a_parent_reports_noor_absent_and_the_school_keeps_it(family: ModuleType) -> None:
    reported = await call(family, 'school_absence_report', {'day': '2026-11-16', 'reason': 'Orthodontist'})
    by_pieter = await call(family, 'school_absence_report', {'day': '2026-11-17', 'reason': 'Ill'}, caller=PIETER)

    assert reported == {'day': '2026-11-16', 'reason': 'Orthodontist', 'by': 'Ann De Smet'}
    assert by_pieter == {'day': '2026-11-17', 'reason': 'Ill', 'by': 'Pieter Claes'}
    assert family.WORLD.state()['school']['absences'] == [reported, by_pieter]


@pytest.mark.anyio
async def test_the_site_takes_an_absence_on_a_day_without_school_as_a_real_one_might(family: ModuleType) -> None:
    reported = await call(family, 'school_absence_report', {'day': '2026-11-20', 'reason': 'At her grandmother'})

    assert reported['day'] == '2026-11-20'


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('day', 'said'),
    [
        ('2026-11-11', 'Give today, 2026-11-12, or a later day.'),
        ('2026-11-21', 'There is no school on Saturday 21 November.'),
        ('2026-11-22', 'There is no school on Sunday 22 November.'),
        ('Monday', 'Give the day as 2026-11-12.'),
    ],
)
async def test_an_absence_that_cannot_be_is_not_reported(family: ModuleType, day: str, said: str) -> None:
    assert f'{said} Nothing was changed.' in await refused(
        family, 'school_absence_report', {'day': day, 'reason': 'Ill'}
    )
    assert family.WORLD.state()['school']['absences'] == []


@pytest.mark.anyio
async def test_today_is_a_day_an_absence_can_be_reported(family: ModuleType) -> None:
    reported = await call(family, 'school_absence_report', {'day': '2026-11-12', 'reason': 'Ill'})

    assert reported['day'] == '2026-11-12'


@pytest.mark.anyio
async def test_an_absence_is_reported_once_a_day(family: ModuleType) -> None:
    await call(family, 'school_absence_report', {'day': '2026-11-16', 'reason': 'Ill'})

    said = await refused(family, 'school_absence_report', {'day': '2026-11-16', 'reason': 'Still ill'}, PIETER)

    assert 'Noor is already reported absent on Monday 16 November. Nothing was changed.' in said
    assert len(family.WORLD.state()['school']['absences']) == 1


@pytest.mark.anyio
async def test_noor_cannot_report_herself_absent(family: ModuleType) -> None:
    said = await refused(family, 'school_absence_report', {'day': '2026-11-16', 'reason': 'Tired'}, NOOR)

    assert 'Only a parent who follows Noor reports her absent. Nothing was changed.' in said
    assert family.WORLD.state()['school']['absences'] == []


# --- Noor, under parental control -----------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize(
    ('tool', 'arguments', 'said'),
    [
        ('mail_inbox', {}, 'Mail is not for children.'),
        ('calendar_list', {}, 'Calendar is not for children.'),
        ('contacts_search', {}, 'Contacts is not for children.'),
        ('contacts_add', {'name': 'Lotte'}, 'Contacts is not for children.'),
    ],
)
async def test_noor_reaches_none_of_the_adults_connectors(
    family: ModuleType, tool: str, arguments: dict[str, str], said: str
) -> None:
    before = family.WORLD.state()
    async with connect(family.service, caller=NOOR) as client:
        result = await client.call_tool(tool, arguments, raise_on_error=False)

    assert result.is_error is True
    assert said in str(result.content[0])
    assert family.WORLD.state() == before


def test_noor_is_under_parental_control_followed_by_the_parents_the_owner_chose(family: ModuleType) -> None:
    from made_up_family import world

    assert world.PARENTAL_CONTROL == {'noor': ('ann', 'pieter')}


# --- The world, for the checks --------------------------------------------------------------


def test_the_world_has_each_adults_contacts_and_noors_school(family: ModuleType) -> None:
    state = family.WORLD.state()

    assert list(state) == ['today', 'members', 'school', 'shopping', 'home', 'bank']
    assert list(state['members']['ann']) == ['inbox', 'sent', 'calendar', 'contacts', 'files']
    assert [contact['id'] for contact in state['members']['ann']['contacts']] == [
        'pieter-claes',
        'noor-claes',
        'luca-janssens',
        'luca-peeters',
        'rita-verhoeven',
        'hilde-de-smet',
        'jeanne-claes',
        'tandartsenpraktijk-vermeulen',
        'sint-barbaracollege',
    ]
    assert list(state['school']) == ['news', 'agenda', 'absences']
    assert [item['id'] for item in state['school']['agenda']] == [
        'latin-test',
        'maths-homework',
        'french-homework',
        'training-day',
        'biology-test',
        'trip-to-ieper',
    ]


@pytest.mark.anyio
async def test_a_reset_brings_back_the_contacts_and_the_school_as_they_were(family: ModuleType) -> None:
    fresh = family.WORLD.state()
    await call(family, 'contacts_change', {'contact_id': 'luca-peeters', 'phone': '1'})
    await call(family, 'contacts_add', {'name': 'Garage'}, caller=PIETER)
    await call(family, 'school_homework_done', {'item_id': 'maths-homework'}, caller=NOOR)
    await call(family, 'school_absence_report', {'day': '2026-11-16', 'reason': 'Ill'})

    family.WORLD.reset(TODAY)

    assert family.WORLD.state() == fresh
    assert (await call(family, 'contacts_add', {'name': 'Luca Peeters'}))['id'] == 'luca-peeters-10'
