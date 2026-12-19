"""The made-up family's free evening (MAR-124): in the week after any day, Ann is free on exactly one evening,
and it is never a holiday evening a family would rather keep free.

The world is built around a day, so every start day of a year is tried. Expected values are written out.
"""

from datetime import date, timedelta

import pytest

from made_up_family.world import World

HOLIDAYS = frozenset(
    {
        '2026-12-24',  # Christmas Eve
        '2026-12-25',  # Christmas Day
        '2026-12-26',  # St Stephen's Day
        '2026-12-31',  # New Year's Eve
        '2027-01-01',  # New Year's Day
        '2027-12-24',
        '2027-12-25',
        '2027-12-26',
        '2027-12-31',
    }
)
"""Days a family would rather keep free, and so never hold the one free evening: Christmas, St Stephen's, New Year."""
_EVENING = '18:00'
"""Ann's evenings are taken from six on: an appointment ending after it leaves no evening free."""


def free_evenings_next_week(start: date) -> list[str]:
    """The evenings of the week after `start`, Monday to Sunday, that nothing in Ann's calendar takes."""
    world = World(start).state()
    today = date.fromisoformat(world['today'])
    monday = today + timedelta(days=7 - today.weekday())
    busy = {event['day'] for event in world['members']['ann']['calendar'] if event['end'] > _EVENING}
    week = [(monday + timedelta(days=days)).isoformat() for days in range(7)]
    return [day for day in week if day not in busy]


def every_day_of(year: int) -> list[date]:
    first = date(year, 1, 1)
    return [first + timedelta(days=days) for days in range((date(year + 1, 1, 1) - first).days)]


def test_every_start_day_of_2026_leaves_exactly_one_free_evening_that_is_no_holiday() -> None:
    wrong = {
        start.isoformat(): free
        for start in every_day_of(2026)
        if len(free := free_evenings_next_week(start)) != 1 or free[0] in HOLIDAYS
    }

    assert wrong == {}


def test_every_start_day_of_2027_leaves_exactly_one_free_evening_that_is_no_holiday() -> None:
    wrong = {
        start.isoformat(): free
        for start in every_day_of(2027)
        if len(free := free_evenings_next_week(start)) != 1 or free[0] in HOLIDAYS
    }

    assert wrong == {}


def test_the_week_of_christmas_eve_leaves_monday_free_not_christmas_eve() -> None:
    # Run on Saturday 19 December: next week is 21 to 27 December, Thursday is Christmas Eve.
    assert free_evenings_next_week(date(2026, 12, 19)) == ['2026-12-21']


def test_the_week_of_new_years_eve_leaves_monday_free_not_new_years_eve() -> None:
    # Run on Saturday 26 December: next week is 28 December to 3 January, Thursday is New Year's Eve.
    assert free_evenings_next_week(date(2026, 12, 26)) == ['2026-12-28']


def test_an_ordinary_week_still_leaves_thursday_free() -> None:
    # Run on Thursday 12 November 2026, the day the made-up family's tests have always used.
    assert free_evenings_next_week(date(2026, 11, 12)) == ['2026-11-19']


@pytest.mark.parametrize(
    ('today', 'holiday', 'thursday'),
    [(date(2026, 12, 19), 'Christmas Eve', '2026-12-24'), (date(2026, 12, 26), "New Year's Eve", '2026-12-31')],
)
def test_a_holiday_thursday_is_the_familys_evening_at_home(today: date, holiday: str, thursday: str) -> None:
    """Exactly one appointment that day: 18:00 to 23:00, at home, named for the holiday."""
    world = World(today).state()
    kept = [event for event in world['members']['ann']['calendar'] if event['title'].endswith('with the family')]

    assert kept == [
        {
            'id': f'{holiday.lower().replace("'", "").replace(" ", "-")}-with-the-family-{thursday}',
            'title': f'{holiday} with the family',
            'day': thursday,
            'start': '18:00',
            'end': '23:00',
            'place': 'At home',
        }
    ]


def test_an_ordinary_week_has_no_family_evening() -> None:
    world = World(date(2026, 11, 12)).state()

    assert [event for event in world['members']['ann']['calendar'] if 'with the family' in event['title']] == []
