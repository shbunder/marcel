"""What the card the app asks with shows (MAR-10): the question in the connection's own words, each value the AI
chose kept apart from those words, and every value whole.

The app draws a value as a value, so a cleverly worded one cannot pass for the question (KIT-2b). The question as
one sentence (connections.py) stays in the interrupt's `message` for an app that draws no card.

A card is built from the tool call and what the tool declared, both when the turn ends with the question and when
the app loads the conversation, so an open question is still there after a restart and on a second phone. What was
answered is read from the conversation: a no is a denied call, or the member typing something else; a yes is a call
whose yes began (sent_before.py), and when what it did is not known, the card says so (MAR-200).
"""

import json
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, NotRequired, TypedDict

from pydantic_ai.messages import (
    SYNTHESIZED_TOOL_RETURN_METADATA_KEY,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)

from marcel_agent.at_the_limit import ASKED, GO_ON
from marcel_agent.outside import is_outside, starts_a_turn
from marcel_agent.words import ENGLISH, Language, Said

LONGEST_VALUE = 200
"""Characters of one value the question's sentence shows, the … of a longer one included."""

LONGEST_DETAIL = 4000
"""Characters of one value the card shows whole, the … of a longer one included."""

QUESTION_ID_PREFIX = 'int-'
"""What the model library puts before a tool call's id to make the question's id."""

_PART = re.compile(r'\[([^\[\]]*)\]')
_BLANK = re.compile(r'\{([^{}]*)\}')
QUOTES = '"“”„‟«»″‶〝〞〟\uff02˝ˮʺ'
"""Every character that reads as a double quote: inside a value it could seem to end it."""
_AS_WRITTEN = json.JSONEncoder(ensure_ascii=False, indent=1)
"""A list or an object on the card: over several lines, its accents as they are and not as codes."""
_NO_QUOTES = str.maketrans(QUOTES, "'" * len(QUOTES))

Answer = Literal['yes', 'no', 'not_known']


class Words(TypedDict):
    words: str


class Value(TypedDict):
    value: str


class Detail(TypedDict):
    name: str
    value: str


class Card(TypedDict):
    # The question: the connection's words and the values the AI chose, in order.
    says: list[Words | Value]
    # The connection's words for the yes button; None: the app says "Yes".
    button: str | None
    # Every value the AI chose, whole, by the argument's name.
    details: list[Detail]
    # In the conversation only: the question's id, and what was answered; None while it is open.
    id: NotRequired[str]
    answer: NotRequired[Answer | None]


MARCELS_OWN_QUESTIONS: Mapping[str, tuple[Said, Said | None]] = {
    'write_memory': (
        Said('Keep this in your memory?', 'Dit in je geheugen bewaren?'),
        Said('Keep it', 'Bewaar het'),
    ),
    'delete_memory': (
        Said('Take this out of your memory?', 'Dit uit je geheugen halen?'),
        Said('Take it out', 'Haal het eruit'),
    ),
    'phone_location': (Said('Look where this phone is?', 'Kijken waar deze telefoon is?'), Said('Look', 'Kijk')),
    'phone_calendar': (
        Said('Look in your calendar and reminders?', 'In je agenda en herinneringen kijken?'),
        Said('Look', 'Kijk'),
    ),
    'phone_contacts': (Said('Look in your contacts?', 'In je contacten kijken?'), Said('Look', 'Kijk')),
    'schedule_job': (
        Said('Make this job, which runs later on its own?', 'Deze taak maken, die later vanzelf loopt?'),
        Said('Make it', 'Maak het'),
    ),
    GO_ON: (ASKED, None),
}
"""Marcel's own words for the questions of its own tools, which ask only after a turn read a mail or a page (SAFE-1),
in both languages (MAR-355). Which tools ask is decided where they are asked about (agent.py), not here: one not in
this list gets the tool's name. No button: the app's own "Yes"."""


def written(value: Any) -> str:
    """A value the AI chose, as the question's sentence shows it: one plain line, cut short, with no double quotes of
    its own. Characters nobody sees, such as line breaks and those that turn the text around, become spaces."""
    text = value if isinstance(value, str) else json.dumps(value, separators=(',', ':'))
    seen = ''.join(' ' if unicodedata.category(character).startswith('C') else character for character in text)
    # `split` takes every kind of space and line end as one.
    line = ' '.join(seen.split()).translate(_NO_QUOTES)
    return _cut(line, LONGEST_VALUE)


def whole(value: Any) -> str:
    """A value the AI chose, as the card shows it whole: its lines kept, every other character nobody sees, and those
    that turn the direction of the text, a space; cut short only when very long."""
    text = value if isinstance(value, str) else _AS_WRITTEN.encode(value)
    text = text.replace('\r\n', '\n')
    kept = ''.join(_whole_character(character) for character in text)
    return _cut(kept.strip(), LONGEST_DETAIL)


def _whole_character(character: str) -> str:
    if character == '\n':
        return character
    category = unicodedata.category(character)
    if category in ('Zl', 'Zp') or character == '\r':
        return '\n'
    return ' ' if category.startswith('C') else character


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else f'{text[: most - 1].rstrip()}…'


def declared_card(asks: str, button: str, arguments: Mapping[str, Any]) -> Card | None:
    """The card of a question the connection declared: its {blanks} filled, an [optional part] kept only if all its
    blanks have a value. None if a blank outside an optional part has none."""

    def has(name: str) -> bool:
        return arguments.get(name) not in (None, '')

    def part(found: re.Match[str]) -> str:
        return found[1] if all(has(name) for name in _BLANK.findall(found[1])) else ''

    kept = _PART.sub(part, asks)
    if not all(has(name) for name in _BLANK.findall(kept)):
        return None
    # The connection's words, and the values, each with True. Splitting gives them in turn, first words, last words.
    pieces = [
        (written(arguments[text]), True) if at % 2 else (text, False) for at, text in enumerate(_BLANK.split(kept))
    ]
    return {'says': _says(_unquoted(pieces)), 'button': button, 'details': details(arguments)}


_USE = (Said('Use ', 'Nu '), Said(' now?', ' gebruiken?'))
"""The question of a tool nobody put in words, around its name."""


def own_card(tool: str, arguments: Mapping[str, Any], language: Language = ENGLISH) -> Card:
    """The card of a question no connection put in words, in the member's language (MAR-355): Marcel's own for its
    own tools, else the tool's name. Built again on every load, from the call, so it follows the language asked for
    then."""
    own = MARCELS_OWN_QUESTIONS.get(tool)
    if own is not None:
        question, button = own
        return {
            'says': [{'words': question.in_(language)}],
            'button': None if button is None else button.in_(language),
            'details': details(arguments),
        }
    before, after = _USE
    return {
        'says': [{'words': before.in_(language)}, {'value': written(tool)}, {'words': after.in_(language)}],
        'button': None,
        'details': details(arguments),
    }


def details(arguments: Mapping[str, Any]) -> list[Detail]:
    """Every value the AI chose, whole, by its name. The names too are the AI's: it may add one the tool lacks."""
    return [{'name': written(name), 'value': whole(value)} for name, value in arguments.items() if value is not None]


def _unquoted(pieces: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """The connection's own quotes around a value taken off: the app draws its own. Every second piece is a value,
    with the connection's words, maybe none, on both sides."""
    shown = list(pieces)
    for at in range(1, len(shown), 2):
        (before, _), (after, _) = shown[at - 1], shown[at + 1]
        if before[-1:] in QUOTES and after[:1] in QUOTES and before and after:
            shown[at - 1], shown[at + 1] = (before[:-1], False), (after[1:], False)
    return shown


def _says(pieces: list[tuple[str, bool]]) -> list[Words | Value]:
    return [{'value': text} if is_value else {'words': text} for text, is_value in pieces if text or is_value]


def question_id(call_id: str) -> str:
    return f'{QUESTION_ID_PREFIX}{call_id}'


@dataclass
class _Read:
    """The calls in a stretch of conversation, each with whether its turn had read outside content before it, their
    results, and the calls still unanswered when the member said something new."""

    calls: dict[str, tuple[ToolCallPart, bool]] = field(default_factory=dict[str, tuple[ToolCallPart, bool]])
    results: dict[str, ToolReturnPart] = field(default_factory=dict[str, ToolReturnPart])
    typed_after: set[str] = field(default_factory=set[str])

    @classmethod
    def of(cls, messages: Iterable[ModelMessage]) -> '_Read':
        read = cls()
        outside = False
        for message in messages:
            if isinstance(message, ModelResponse):
                read._called(message, outside=outside)
            else:
                outside = read._answered(message, outside=outside)
        return read

    def _called(self, message: ModelResponse, *, outside: bool) -> None:
        calls = [part for part in message.parts if isinstance(part, ToolCallPart)]
        self.calls.update((call.tool_call_id, (call, outside)) for call in calls)

    def _answered(self, message: ModelRequest, *, outside: bool) -> bool:
        """Takes in a request; whether its turn has read outside content by now."""
        begins = starts_a_turn(message)
        if begins:
            self.typed_after.update(call for call in self.calls if call not in self.results)
        self.results.update((part.tool_call_id, part) for part in message.parts if isinstance(part, ToolReturnPart))
        return (outside and not begins) or any(is_outside(part) for part in message.parts)


def asked_in(
    messages: Iterable[ModelMessage],
    *,
    card_of: Callable[[ToolCallPart, bool], Card | None],
    said_yes: Callable[[str], bool],
    not_known: Callable[[ToolReturnPart], bool],
    running: bool,
) -> list[Card]:
    """The cards of the questions in these messages, oldest first, each with what was answered.

    `card_of`: the card of a call that may have been asked about, given whether its turn had read a mail or a page
    before it (SAFE-1); None for one that never asks then (one that only reads, or a phone tool, which waits for the
    phone). `said_yes`: whether a yes to the question by this id began. `not_known`: whether a result says nobody
    knows whether it was done. `running`: a turn runs now.
    """
    read = _Read.of(messages)
    cards: list[Card] = []
    for call_id, (call, after_outside) in read.calls.items():
        answer = _answer(
            read.results.get(call_id),
            yes=said_yes(question_id(call_id)),
            typed_after=call_id in read.typed_after,
            not_known=not_known,
            running=running,
        )
        if answer == 'not asked':
            continue
        card = card_of(call, after_outside)
        if card is not None:
            cards.append({**card, 'id': question_id(call_id), 'answer': answer})
    return cards


def _answer(
    result: ToolReturnPart | None,
    *,
    yes: bool,
    typed_after: bool,
    not_known: Callable[[ToolReturnPart], bool],
    running: bool,
) -> Answer | Literal['not asked'] | None:
    if result is not None and result.outcome == 'denied':
        return 'no'
    if yes:
        return _after_a_yes(result, not_known=not_known, running=running)
    return _without_a_yes(result, typed_after=typed_after)


def _after_a_yes(
    result: ToolReturnPart | None, *, not_known: Callable[[ToolReturnPart], bool], running: bool
) -> Answer:
    if result is None:
        # Being carried out now; or the turn that would have done it ended without a word on it (MAR-200).
        return 'yes' if running else 'not_known'
    return 'not_known' if not_known(result) else 'yes'


def _without_a_yes(result: ToolReturnPart | None, *, typed_after: bool) -> Answer | Literal['not asked'] | None:
    if result is not None:
        # A result the library made up to close a call nobody answered: the member typed something else.
        return 'no' if (result.metadata or {}).get(SYNTHESIZED_TOOL_RETURN_METADATA_KEY) else 'not asked'
    # Nobody answered it: open, unless the member typed something else since, which counts as a no.
    return 'no' if typed_after else None
