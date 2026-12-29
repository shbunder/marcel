"""Words the member reads, in more than one language: English and Dutch.

A request to the connection screens says in its `Accept-Language` header which language the member reads (marcel-agent
passes the app's on). A text is a plain `str`, the same for everyone, or `Words(en='Calendar', nl='Agenda')`: then the
screens show the language the header wants most, or without one of its languages, the first one given.

What the AI reads stays in one language, whoever asks: `str(words)`, the first one given.
"""

import re
from collections.abc import Sequence
from typing import TypedDict, Unpack

_WANTED = re.compile(r'\s*([a-z]{2})(?:-[a-z0-9-]+)?\s*(?:;\s*q=([0-9](?:\.[0-9]*)?)\s*)?')
"""One language of an `Accept-Language` header, in small letters: `nl`, `nl-be`, `nl-be;q=0.8`."""


class _Languages(TypedDict, total=False):
    en: str
    nl: str


class Words:
    """One text in English, Dutch or both: `Words(en='Calendar', nl='Agenda')`. The first one given is shown to a
    member who reads neither, and is what the AI reads."""

    def __init__(self, **said: Unpack[_Languages]) -> None:
        others = sorted(set(said) - {'en', 'nl'})
        if others or not said:
            given = ', '.join(repr(language) for language in others) or 'nothing'
            raise ValueError(f'Words takes en=, nl= or both, and was given: {given}')
        self.said: dict[str, str] = {language: str(text) for language, text in said.items()}

    def __str__(self) -> str:
        return next(iter(self.said.values()))

    def pick(self, languages: Sequence[str]) -> str:
        """The text in the first of these languages it has, or else the first one given."""
        return next((self.said[language] for language in languages if language in self.said), str(self))


def in_language[T](text: T | Words, languages: Sequence[str]) -> T | str:
    """`Words` in the member's language. Anything else stands as it is: a plain text is the same for everyone."""
    return text.pick(languages) if isinstance(text, Words) else text


def in_both(en: str, nl: str, **values: object) -> Words:
    """One of the kit's own sentences. Its `{blanks}` are filled in with `values`, each in the sentence's language."""

    def filled(sentence: str, language: str) -> str:
        return sentence.format(**{name: in_language(value, [language]) for name, value in values.items()})

    return Words(en=filled(en, 'en'), nl=filled(nl, 'nl'))


def wanted(accept_language: str) -> list[str]:
    """The languages of an `Accept-Language` header, the one wanted most first. `nl-BE` is `nl`. One that weighs
    nothing, or that cannot be read, is left out."""
    found = [match for part in accept_language.lower().split(',') if (match := _WANTED.fullmatch(part))]
    weighed = [(float(match[2] or 1), match[1]) for match in found]
    return [language for weight, language in sorted(weighed, key=lambda each: -each[0]) if weight > 0]
