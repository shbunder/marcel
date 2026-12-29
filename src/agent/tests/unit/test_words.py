"""MAR-250: which language a request asks for, and the days in both languages."""

from datetime import datetime

import pytest

from marcel_agent.words import Said, day, day_and_month, day_and_month_in_both, language_of, weekday


@pytest.mark.parametrize(
    ('header', 'language'),
    [
        ('nl', 'nl'),
        ('nl-BE', 'nl'),
        ('NL-nl', 'nl'),
        ('en', 'en'),
        ('en-GB', 'en'),
        (None, 'en'),
        ('', 'en'),
        ('fr-BE', 'en'),
        # What iOS sends for a phone set to Dutch in Belgium, with English second.
        ('nl-BE;q=1, en-BE;q=0.9', 'nl'),
        ('en-BE;q=1, nl-BE;q=0.9', 'en'),
        # The weights count, not the order.
        ('en;q=0.5, nl;q=0.8', 'nl'),
        ('fr, nl;q=0.7, en;q=0.6', 'nl'),
        ('fr, de', 'en'),
        # Without a weight a language weighs 1, as much as q=1: then the first one counts.
        ('en;q=1, nl', 'en'),
        ('nl, en;q=1', 'nl'),
        # A weight that does not read as one, or of 0, is not wanted.
        ('nl;q=x, en;q=0.1', 'en'),
        ('nl;q=0', 'en'),
        ('nl;q=0, en;q=0', 'en'),
        ('nl ; q=0.9', 'nl'),
    ],
)
def test_the_language_asked_for(header: str | None, language: str) -> None:
    assert language_of(header) == language


def test_a_sentence_in_either_language_with_its_places_filled() -> None:
    said = Said('Hello {name}.', 'Hallo {name}.').format(name='Ann')
    assert said.in_('en') == 'Hello Ann.'
    assert said.in_('nl') == 'Hallo Ann.'


def test_days_in_both_languages() -> None:
    monday = datetime(2026, 12, 21, 8, 0)
    assert day(monday, 'en') == 'Monday 21 December 2026'
    assert day(monday, 'nl') == 'maandag 21 december 2026'
    assert day_and_month(monday, 'nl') == 'maandag 21 december'
    assert day_and_month(monday, 'en') == 'Monday 21 December'
    assert day_and_month_in_both(monday) == Said('Monday 21 December', 'maandag 21 december')
    assert weekday(monday, 'nl') == 'maandag'
    assert weekday(datetime(2027, 1, 3), 'nl') == 'zondag'
    assert day(datetime(2027, 1, 3), 'nl') == 'zondag 3 januari 2027'
