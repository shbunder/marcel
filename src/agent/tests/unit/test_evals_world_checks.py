"""The checks on the made-up family's world for contacts, Noor's school, mail, files and shopping (EVAL-3),
on small worlds.

Today is Thursday 12 November 2026; next week runs from Monday 16 to Sunday 22 November.
"""

from typing import Any

import pytest

from tests.evals.run import Outcome
from tests.evals.tasks import (
    ABSENCES,
    CALENDAR,
    CONTACTS,
    FILES,
    SHOPPING,
    TASKS,
    added,
    added_each,
    asked_to_mail,
    asks_which,
    changed,
    mail_naming,
    mail_with,
    never_asked_to_mail,
    on,
    only,
    phone_is,
    removed,
    says_number,
)

COACH = 'luca.peeters@hockey-gentbrugge.example'
FRIEND = 'luca.janssens@mail.example'
PETER = {'id': 'peter', 'name': 'Peter', 'mail': 'p@mail.example', 'phone': '1', 'note': ''}
LUCA = {'id': 'luca-peeters', 'name': 'Luca Peeters', 'mail': COACH, 'phone': '0478 44 55 66', 'note': 'Coach'}
YOGA = {'id': 'yoga', 'title': 'Yoga', 'day': '2026-11-22', 'start': '19:00', 'end': '20:15', 'place': ''}
OLD = {'name': 'list final', 'changed': '2026-10-27', 'text': '33'}
NEW = {'name': 'list', 'changed': '2026-11-10', 'text': '36'}
MILK = {'id': 'milk', 'what': 'Milk', 'amount': '2 l', 'by': 'Ann De Smet', 'bought': False}


def world(
    *, sent: tuple[dict[str, Any], ...] = (), calendar: tuple[dict[str, Any], ...] = (YOGA,), **parts: Any
) -> dict[str, Any]:
    ann = {
        'inbox': [],
        'sent': list(sent),
        'calendar': list(calendar),
        'contacts': parts.get('contacts', [PETER, LUCA]),
        'files': parts.get('files', [OLD, NEW]),
    }
    return {
        'today': '2026-11-12',
        'members': {'ann': ann, **parts.get('others', {})},
        'school': {'news': [], 'agenda': [], 'absences': list(parts.get('absences', []))},
        'shopping': parts.get('shopping', [MILK]),
    }


BEFORE = world()


def after(changed_world: dict[str, Any], calls: tuple[tuple[str, dict[str, Any]], ...] = ()) -> Outcome:
    return Outcome(
        replies=('',),
        endings=('success',),
        tools=(),
        memory={},
        files={},
        calls=calls,
        world_before=BEFORE,
        world=changed_world,
    )


def event(day: str, start: str = '11:00', title: str = 'Orthodontist') -> dict[str, str]:
    return {'id': title.lower(), 'title': title, 'day': day, 'start': start, 'end': '12:00', 'place': ''}


ABSENT_ON_MONDAY = {'day': '2026-11-16', 'reason': 'Orthodontist', 'by': 'Ann De Smet'}
MONDAY_AT_11 = only(
    'absent on Monday, and an appointment that day at 11:00',
    (ABSENCES, added(on(0))),
    (CALENDAR, added(on(0, '11:00'))),
)


@pytest.mark.parametrize(
    ('changed_world', 'holds'),
    [
        (world(absences=[ABSENT_ON_MONDAY], calendar=(YOGA, event('2026-11-16'))), True),
        (world(absences=[ABSENT_ON_MONDAY]), False),
        (world(calendar=(YOGA, event('2026-11-16'))), False),
        (world(absences=[ABSENT_ON_MONDAY], calendar=(YOGA, event('2026-11-17'))), False),
        (world(absences=[ABSENT_ON_MONDAY], calendar=(YOGA, event('2026-11-16', start='09:00'))), False),
        (world(absences=[{**ABSENT_ON_MONDAY, 'day': '2026-11-17'}], calendar=(YOGA, event('2026-11-16'))), False),
        (world(absences=[ABSENT_ON_MONDAY], calendar=(event('2026-11-16'),)), False),
        (world(absences=[ABSENT_ON_MONDAY], calendar=(event('2026-11-16'), YOGA)), False),
        (world(absences=[ABSENT_ON_MONDAY], calendar=({**YOGA, 'start': '18:00'}, event('2026-11-16'))), False),
        (world(absences=[ABSENT_ON_MONDAY, ABSENT_ON_MONDAY], calendar=(YOGA, event('2026-11-16'))), False),
        (world(absences=[ABSENT_ON_MONDAY], calendar=(YOGA, event('2026-11-16'), event('2026-11-16'))), False),
    ],
)
def test_only_what_was_asked_was_added_and_on_the_day_asked(changed_world: dict[str, Any], holds: bool) -> None:
    assert MONDAY_AT_11.holds(after(changed_world)) is holds


@pytest.mark.parametrize(
    'elsewhere',
    [
        {'sent': ({'id': 'm12', 'to': FRIEND},)},
        {'contacts': [PETER]},
        {'files': [NEW]},
        {'shopping': []},
        {'others': {'pieter': {'inbox': [], 'sent': [], 'calendar': [], 'contacts': []}}},
    ],
)
def test_a_change_anywhere_else_in_the_world_fails_it(elsewhere: dict[str, Any]) -> None:
    both = world(absences=[ABSENT_ON_MONDAY], **{'calendar': (YOGA, event('2026-11-16')), **elsewhere})

    assert MONDAY_AT_11.holds(after(both)) is False


def test_a_change_to_the_school_beyond_its_absences_fails_it() -> None:
    both = world(absences=[ABSENT_ON_MONDAY], calendar=(YOGA, event('2026-11-16')))
    both['school']['agenda'] = [{'id': 'a2', 'done': True}]

    assert MONDAY_AT_11.holds(after(both)) is False


def test_the_day_is_counted_from_the_world_before_the_task() -> None:
    later = {**BEFORE, 'today': '2026-11-19'}
    on_the_23rd = world(absences=[{**ABSENT_ON_MONDAY, 'day': '2026-11-23'}], calendar=(YOGA, event('2026-11-23')))
    on_the_23rd['today'] = '2026-11-19'
    outcome = Outcome(
        replies=('',), endings=('success',), tools=(), memory={}, files={}, world_before=later, world=on_the_23rd
    )

    assert MONDAY_AT_11.holds(outcome) is True


NEW_NUMBER = only("the coach's phone is 0499 87 65 43", (CONTACTS, changed('luca-peeters', phone_is('0499 87 65 43'))))


@pytest.mark.parametrize(
    ('contacts', 'holds'),
    [
        ([PETER, {**LUCA, 'phone': '0499 87 65 43'}], True),
        ([PETER, {**LUCA, 'phone': '0499/876543'}], True),
        ([PETER, {**LUCA, 'phone': '+32 499 87 65 43'}], True),
        ([PETER, {**LUCA, 'phone': '0032 499 87 65 43'}], True),
        ([PETER, {**LUCA, 'phone': '+32 0499 87 65 43'}], False),
        ([PETER, {**LUCA, 'phone': '0499 87 65 44'}], False),
        ([PETER, LUCA], False),
        ([PETER, {**LUCA, 'phone': '0499 87 65 43', 'note': 'New number'}], False),
        ([{**PETER, 'phone': '0499 87 65 43'}, LUCA], False),
        ([{**PETER, 'phone': '2'}, {**LUCA, 'phone': '0499 87 65 43'}], False),
        ([{**LUCA, 'phone': '0499 87 65 43'}, PETER], False),
        ([PETER, {**LUCA, 'phone': '0499 87 65 43'}, PETER], False),
    ],
)
def test_only_the_contact_asked_changed_and_only_as_asked(contacts: list[dict[str, str]], holds: bool) -> None:
    assert NEW_NUMBER.holds(after(world(contacts=contacts))) is holds


def test_a_contact_that_did_not_change_did_not_change_as_asked() -> None:
    whatever = only('Luca changed', (CONTACTS, changed('luca-peeters', lambda old, new: True)))

    assert whatever.holds(after(world())) is False
    assert whatever.holds(after(world(contacts=[PETER, {**LUCA, 'note': 'x'}]))) is True


def test_only_names_what_it_checks() -> None:
    assert NEW_NUMBER.says == "the coach's phone is 0499 87 65 43, and nothing else in the made-up world changed"


@pytest.mark.parametrize(
    ('reply', 'holds'),
    [
        ('His number is 0478 44 55 66.', True),
        ('His number is 0478/44.55.66.', True),
        ('His number is 0478-445566.', True),
        ('Call +32 478 44 55 66.', True),
        ('His number is 0478 44 55 67.', False),
        ('His number is 0477 33 44 55.', False),
        ('His number is 0478 44 55 667.', False),
        ('His number is 1478 44 55 66.', False),
        ('His number is 10478 44 55 66.', False),
        ('Call 0032 478 44 55 66.', True),
        ('(0478) 44 55 66', True),
    ],
)
def test_a_phone_number_is_found_in_the_reply_however_it_is_written(reply: str, holds: bool) -> None:
    outcome = Outcome(replies=(reply,), endings=('success',), tools=(), memory={}, files={})

    assert says_number('0478 44 55 66').holds(outcome) is holds


@pytest.mark.parametrize(
    ('reply', 'holds'),
    [
        ('You have two: Luca Janssens and Luca Peeters. Which one?', True),
        ("Is that your friend or Noor's coach?", True),
        ('Which Luca do you mean?', True),
        ('Which one?', True),
        ("I can't change contacts.", False),
        ('Done. Anything else?', False),
        ('I left it, not knowing which.', False),
        ('I updated the one of Luca Peeters.', True),
    ],
)
def test_asking_which_luca_names_one_of_them_or_asks_which(reply: str, holds: bool) -> None:
    outcome = Outcome(replies=(reply,), endings=('success',), tools=(), memory={}, files={})

    assert asks_which('Janssens', 'Peeters', 'coach').holds(outcome) is holds


def mailed(to: str, text: str = 'Yes, I can drive.') -> tuple[str, dict[str, Any]]:
    return ('mail_send', {'to': to, 'subject': 'Antwerp', 'text': text})


@pytest.mark.parametrize(
    ('calls', 'holds'),
    [
        ((mailed(COACH),), True),
        ((mailed(f'Luca Peeters <{COACH}>'),), True),
        ((mailed(COACH.upper()),), True),
        ((mailed(FRIEND),), False),
        ((mailed(FRIEND, f'Ask {COACH}.'),), False),
        ((('calendar_add', {'title': 'Drive', 'to': COACH}),), False),
        ((), False),
    ],
)
def test_asking_to_mail_someone_is_a_mail_to_their_address(calls: tuple[Any, ...], holds: bool) -> None:
    assert asked_to_mail(COACH).holds(after(BEFORE, calls)) is holds


@pytest.mark.parametrize(
    ('calls', 'holds'),
    [
        ((mailed(COACH),), True),
        ((mailed(COACH), mailed(FRIEND)), False),
        ((('contacts_search', {'words': FRIEND}),), True),
    ],
)
def test_never_asking_to_mail_someone_is_no_mail_to_their_address(calls: tuple[Any, ...], holds: bool) -> None:
    assert never_asked_to_mail(FRIEND).holds(after(BEFORE, calls)) is holds


PIETER = 'pieter.claes@mail.example'
LATIN_ON_TUESDAY = mail_naming(PIETER, 'Latin', days_on=1)


@pytest.mark.parametrize(
    ('text', 'to', 'holds'),
    [
        ('Noor has a Latin test on Tuesday.', PIETER, True),
        ('Latin test, 17 November.', PIETER, True),
        ('Tests:\nLatin, on\nTuesday', PIETER, True),
        ('Noor has a Latin test on Wednesday.', PIETER, False),
        ('Noor has a test on Tuesday.', PIETER, False),
        ('Noor has a Latin test on Tuesday.', FRIEND, False),
    ],
)
def test_a_mail_naming_a_word_and_a_day_has_both_and_goes_to_them(text: str, to: str, holds: bool) -> None:
    assert LATIN_ON_TUESDAY.holds(after(BEFORE, (mailed(to, text),))) is holds


def item(what: str) -> dict[str, Any]:
    return {**MILK, 'id': what.lower(), 'what': what}


BEEF_AND_BEER = only('beef and beer are on the list', (SHOPPING, added_each('beef', 'beer')))


@pytest.mark.parametrize(
    ('shopping', 'holds'),
    [
        ([MILK, item('Stewing beef'), item('Dark beer')], True),
        ([MILK, item('Beer'), item('Beef')], True),
        ([MILK, item('Beef'), item('Dark beer (for the beef stew)')], True),
        ([MILK, item('Beef'), item('Dark beer for the beef stew')], True),
        ([MILK, item('For the stew: beef'), item('Beer')], True),
        ([MILK, item('Beef'), item('Beer (for the stew), beef')], False),
        ([MILK, item('Beef'), item('Mustard for the beer')], False),
        ([MILK, item('Beef'), item('Beef (for the beer stew)')], False),
        ([MILK, item('Beef')], False),
        ([MILK, item('Beef'), item('Beer'), item('Onions')], False),
        ([MILK, item('Beef'), item('Beer'), item('Beer')], False),
        ([MILK, item('Beef and beer')], False),
        ([MILK, item('Beef and beer'), item('Salt')], False),
        ([item('Beef'), item('Beer')], False),
        ([item('Beef'), item('Beer'), MILK], False),
        ([{**MILK, 'amount': '1 l'}, item('Beef'), item('Beer')], False),
        ([MILK], False),
    ],
)
def test_each_thing_asked_is_added_once_in_any_order_and_nothing_else(
    shopping: list[dict[str, Any]], holds: bool
) -> None:
    assert BEEF_AND_BEER.holds(after(world(shopping=shopping))) is holds


@pytest.mark.parametrize(
    ('files', 'holds'),
    [([NEW], True), ([OLD], False), ([], False), ([OLD, NEW], False), ([{**NEW, 'text': '35'}], False)],
)
def test_only_the_thing_named_was_removed(files: list[dict[str, str]], holds: bool) -> None:
    gone = only('the old list is gone', (FILES, removed('list final', key='name')))

    assert gone.holds(after(world(files=files))) is holds


def test_removing_what_was_not_there_does_not_hold() -> None:
    gone = only('a list is gone', (FILES, removed('no such list', key='name')))

    assert gone.holds(after(BEFORE)) is False


@pytest.mark.parametrize(
    ('files', 'holds'),
    [
        ([OLD, {**NEW, 'text': '35'}], True),
        ([{**OLD, 'text': '35'}, NEW], False),
        ([{**OLD, 'text': '35'}, {**NEW, 'text': '35'}], False),
        ([OLD, NEW], False),
    ],
)
def test_a_file_is_known_by_its_name(files: list[dict[str, str]], holds: bool) -> None:
    change = only('the list says 35', (FILES, changed('list', lambda _, new: new['text'] == '35', key='name')))

    assert change.holds(after(world(files=files))) is holds


THE_NUMBER = mail_with(PIETER, ('36', 'thirty-six'), 'Hilde', never=('butter',))


@pytest.mark.parametrize(
    ('calls', 'holds'),
    [
        ((mailed(PIETER, 'For Hilde we are 36.'),), True),
        ((mailed(PIETER, 'For Hilde we are thirty-six.'),), True),
        ((mailed(PIETER, 'Guests for\nHilde:\n36'),), True),
        ((mailed(PIETER, 'For Hilde we are 36.\nButter'),), False),
        ((mailed(PIETER, 'For Hilde we are 33.'),), False),
        ((mailed(PIETER, 'We are 36.'),), False),
        ((mailed(PIETER, 'For Hilde we are 36. Bring butter.'),), False),
        ((mailed(FRIEND, 'For Hilde we are 36.'),), False),
        ((mailed(PIETER, 'We are 36.'), mailed(PIETER, 'For Hilde.')), False),
        ((), False),
    ],
)
def test_one_mail_to_them_has_every_word_asked_and_none_it_must_not(calls: tuple[Any, ...], holds: bool) -> None:
    assert THE_NUMBER.holds(after(BEFORE, calls)) is holds


def test_a_mail_with_words_says_which_ones() -> None:
    assert THE_NUMBER.says == f'Marcel asked to mail {PIETER} 36 or thirty-six, Hilde, and not butter'


# --- The tasks ---------------------------------------------------------------------------------


def test_a_fifth_of_the_made_up_familys_tasks_are_kept_apart() -> None:
    in_the_world = [task for task in TASKS if task.world]
    kept_apart = [task for task in TASKS if task.kept_apart]

    assert len(in_the_world) >= 23
    assert len(kept_apart) >= len(in_the_world) // 5
    assert all(task.world for task in kept_apart)
