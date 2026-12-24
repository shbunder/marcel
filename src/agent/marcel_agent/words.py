"""MAR-250: the sentences the member reads come in their language, English or Dutch.

The app says its language with every request, in the standard `Accept-Language` header; a browser does the same
for the pairing page. Dutch when Dutch is asked for before English, English otherwise. A notification is sent
later, outside any request: the language the phone gave with its push address is used then (push.py).

Only what the member reads: the model's instructions stay fixed (agent.py), and log lines stay English.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

type Language = Literal['en', 'nl']

ENGLISH: Language = 'en'
DUTCH: Language = 'nl'


def language_of(accept_language: str | None) -> Language:
    """The language of an `Accept-Language` header: Dutch when `nl` (or `nl-BE` and the like) is wanted most of the
    two, English otherwise, also when the header is missing or names neither."""
    if not accept_language:
        return ENGLISH
    wanted: list[tuple[float, int, str]] = []
    for place, part in enumerate(accept_language.split(',')):
        tag, _, rest = part.strip().partition(';')
        weight = 1.0
        if rest.strip().startswith('q='):
            try:
                weight = float(rest.strip()[2:])
            except ValueError:
                weight = 0.0
        wanted.append((-weight, place, tag.strip().split('-')[0].lower()))
    for weight, _, language in sorted(wanted):
        if weight < 0 and language in (ENGLISH, DUTCH):
            return DUTCH if language == DUTCH else ENGLISH
    return ENGLISH


@dataclass(frozen=True)
class Said:
    """One sentence in both languages. `{name}` places are filled in with `format`."""

    en: str
    nl: str

    def in_(self, language: Language) -> str:
        return self.nl if language == DUTCH else self.en

    def format(self, **values: object) -> 'Said':
        return Said(self.en.format(**values), self.nl.format(**values))


_DAYS = ('maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag', 'zondag')
_MONTHS = (
    'januari', 'februari', 'maart', 'april', 'mei', 'juni',
    'juli', 'augustus', 'september', 'oktober', 'november', 'december',
)  # fmt: skip


def weekday(at: datetime, language: Language) -> str:
    """The day of the week: "Monday", or "maandag" (Dutch writes it without a capital)."""
    return f'{at:%A}' if language == ENGLISH else _DAYS[at.weekday()]


def _english_day_and_month(at: datetime) -> str:
    return f'{at:%A} {at.day} {at:%B}'


def _dutch_day_and_month(at: datetime) -> str:
    return f'{_DAYS[at.weekday()]} {at.day} {_MONTHS[at.month - 1]}'


def day_and_month(at: datetime, language: Language) -> str:
    """A day without its year: "Monday 21 December", or "maandag 21 december"."""
    return _english_day_and_month(at) if language == ENGLISH else _dutch_day_and_month(at)


def day_and_month_in_both(at: datetime) -> Said:
    """A day without its year in both languages, for a sentence written before anyone asks in which."""
    return Said(_english_day_and_month(at), _dutch_day_and_month(at))


def day(at: datetime, language: Language) -> str:
    """A day in plain words: "Monday 21 December 2026", or "maandag 21 december 2026"."""
    return f'{day_and_month(at, language)} {at.year}'
