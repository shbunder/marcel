"""Our family's connection service, built with Marcel's connection kit.

It gives Marcel (and our own Claude) tools, in groups. This one starts with two:

- notes: the family notes. No sign-in. Reading them runs at once; adding a line asks first.
- library: your library card's loans. Each member signs in with their own card number and PIN,
  in the Marcel app. The library here is a pretend one: replace `library_login` with the real call.

Change them, remove them, add your own. The guide is "Make your family's connection service" in
Marcel's repository: docs/make-your-family-service.md.

Run it on this machine:  uv run uvicorn --factory service:service.app --port 7430
"""

from typing import TypedDict

from marcel_kit import Field, Form, Service, SignIn, SignInRefused

# The name marcel-agent knows this service by (its setting MARCEL_CONNECTIONS_SERVICE).
service = Service('our-family', kit=1)


# --- notes: no sign-in ----------------------------------------------------------------------

notes = service.group('notes', 'The family notes: read them, add a line', for_='everyone', main=True, icon='note.text')

NOTES: list[str] = []
"""Kept in memory, so they are gone after a restart. Keep yours in a file under MARCEL_KIT_DATA."""


class Notes(TypedDict):
    lines: list[str]


class Added(TypedDict):
    line: str
    count: int


@notes.reads(summary='I read the family notes', open_world=False, starts_loaded=True)
def notes_list() -> Notes:
    """All lines of the family notes, oldest first. To add one, call notes_add."""
    return {'lines': list(NOTES)}


@notes.writes(
    summary='I add a line to the family notes',
    asks='Add "{line}" to the family notes?',
    button='Add it',
    destructive=False,
    open_world=False,
)
def notes_add(line: str) -> Added:
    """Add one line at the end of the family notes. Lines are never changed or removed."""
    NOTES.append(line)
    return {'line': line, 'count': len(NOTES)}


# --- library: each member signs in with a form ----------------------------------------------


def library_login(sign_in: SignIn) -> list[str]:
    """The pretend library: the titles on loan with this card, if it accepts the PIN.

    Replace this with the real call to your library. Raise SignInRefused when it refuses the card
    or PIN: the member is told why, and asked to sign in again.
    """
    if sign_in['pin'] != '0000':
        raise SignInRefused('the library did not accept that card number and PIN')
    return ['The Hobbit', 'Matilda']


def library_check(sign_in: SignIn) -> None:
    """Tried once when a member signs in, before their card and PIN are kept."""
    library_login(sign_in)


library = service.group(
    'library',
    'Your library card: what you have on loan',
    for_='adults',
    name='Library',
    icon='books.vertical',
    sign_in=Form(
        fields=[
            Field('card', 'Card number', 'The number on your library card', example='2000 1234 5678'),
            Field('pin', 'PIN', 'The PIN you use at the library website', secret=True),
        ],
        check=library_check,
    ),
)


class Loans(TypedDict):
    titles: list[str]


@library.reads(summary='I look at what you have on loan from the library')
def library_loans(sign_in: SignIn) -> Loans:
    """The titles the member has on loan with their own library card."""
    return {'titles': library_login(sign_in)}
