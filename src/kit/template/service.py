"""Our family's connection service, built with Marcel's connection kit.

It gives Marcel (and our own Claude) tools, one connector at a time. A connector is what a member
connects: it says who may have it and how they sign in, and holds the few tools someone would ask
for. This one starts with two:

- notes: the family notes. No sign-in. Reading them runs at once; adding a line asks first.
- library: your library card's loans. Each member signs in with their own card number and PIN,
  in the Marcel app. The library here is a pretend one: replace `Library` with the real calls.

Change them, remove them, add your own. The guide is "Make your family's connection service" in
Marcel's repository: docs/make-your-family-service.md.

Run it on this machine:  uv run uvicorn --factory service:service.app --port 7430
"""

from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from marcel_kit import Connector, Field, Form, SignIn, SignInRefused, Words, serve

HERE = Path(__file__).parent
"""This folder, where each connector's icon is: a PNG named after it. Draw your own for yours."""

# --- notes: no sign-in ----------------------------------------------------------------------

notes = Connector(
    'notes',
    # What the member reads may come in English and Dutch: the app shows each member their own. A
    # plain text, as in `library` below, is the same for everyone.
    Words(en='The family notes: read them, add a line', nl='De notities van het gezin: lees ze, zet er een regel bij'),
    for_='everyone',
    png=HERE / 'notes.png',
    name=Words(en='Notes', nl='Notities'),
    main=True,
    icon='note.text',
)

NOTES: list[str] = []
"""Kept in memory, so they are gone after a restart. Keep yours in a file under MARCEL_KIT_DATA."""


class Notes(TypedDict):
    lines: list[str]


class Added(TypedDict):
    line: str
    count: int


@notes.tool(
    read_only=True,
    summary=Words(en='I read the family notes', nl='Ik lees de notities van het gezin'),
    open_world=False,
    starts_loaded=True,
)
def notes_list() -> Notes:
    """All lines of the family notes, oldest first. To add one, call notes_add."""
    return {'lines': list(NOTES)}


@notes.tool(
    read_only=False,
    summary=Words(en='I add a line to the family notes', nl='Ik zet een regel bij de notities van het gezin'),
    ask='Add "{line}" to the family notes?',
    button='Add it',
    destructive=False,
    open_world=False,
)
def notes_add(line: str) -> Added:
    """Add one line at the end of the family notes. Lines are never changed or removed."""
    NOTES.append(line)
    return {'line': line, 'count': len(NOTES)}


# --- library: each member signs in with a form ----------------------------------------------


@dataclass
class Library:
    """The client: how the service reaches the library. Plain Python; the AI never sees it.

    The pretend library accepts PIN 0000. Replace these with the real calls to your library.
    A client may do more than the tools use: only what someone would ask for becomes a tool.
    """

    card: str

    @classmethod
    def from_sign_in(cls, sign_in: SignIn) -> 'Library':
        """Opened for each call, with the calling member's own card. Raise SignInRefused if refused."""
        if sign_in['pin'] != '0000':
            raise SignInRefused('the library did not accept that card number and PIN')
        return cls(sign_in['card'])

    def loans(self) -> list[str]:
        return ['The Hobbit', 'Matilda']


def library_check(library: Library) -> None:
    """Tried once when a member signs in, before their card and PIN are kept: opening it is the test."""


library = Connector(
    'library',
    'Your library card: what you have on loan',
    for_='adults',
    png=HERE / 'library.png',
    name='Library',
    icon='books.vertical',
    sign_in=Form(
        fields=[
            Field('card', 'Card number', 'The number on your library card', example='2000 1234 5678'),
            Field('pin', 'PIN', 'The PIN you use at the library website', secret=True),
        ],
        check=library_check,
    ),
    client=Library.from_sign_in,
)


class Loans(TypedDict):
    titles: list[str]


@library.tool(read_only=True, summary='I look at what you have on loan from the library')
def library_loans(library: Library) -> Loans:
    """The titles the member has on loan with their own library card."""
    return {'titles': library.loans()}


# --- The service: our connectors, in the order the app lists them ---------------------------

# The name marcel-agent knows this service by (its setting MARCEL_CONNECTIONS_SERVICE).
service = serve('our-family', notes, library, kit=1)
