"""A tiny family service, built with the kit.

Two connectors for the family, each with a tool that reads and a tool that writes, one connector for the
owner alone, and a vault each member signs in to with a form, with a list of spare keys each
member keeps. Nothing here reaches outside: the films are a fixed list, the notes live in memory,
and the vault is a pretend outside service that accepts one test password and knows a key by how
it starts. It is what the kit's own tests run against, and the seed of the
template a family starts from.

Run it with:  uv run uvicorn --factory example.service:service.app
"""

from pathlib import Path
from typing import Literal, TypedDict

from pydantic import BaseModel

from marcel_kit import Caller, Connector, Entries, Entry, Field, Form, SignIn, SignInRefused, serve

HERE = Path(__file__).parent
"""This folder, where each connector's icon is: a PNG named after it."""
ACCEPTED = {'password': 'open-sesame'}
"""The one password the pretend vault accepts, for any username. A test may change it."""
OUTSIDE: list[str] = []
"""Every call to the pretend vault, by username, so a test can see whether it was called."""
VAULTS: dict[str, list[str]] = {}
SWITCHED_OFF: list[tuple[str, bool]] = []


def open_vault(sign_in: SignIn) -> list[str]:
    """The pretend outside service: the items in this username's vault, if it accepts the password."""
    OUTSIDE.append(sign_in['username'])
    if sign_in['password'] != ACCEPTED['password']:
        raise SignInRefused('the vault did not accept that password')
    return VAULTS.setdefault(sign_in['username'], [])


def vault_check(sign_in: SignIn) -> None:
    """Tried once before a member's sign-in is kept: the vault says whether it accepts it."""
    open_vault(sign_in)


def key_check(entry: Entry) -> None:
    """Tried on each new spare key before it is kept: the pretend vault knows a key by how it starts."""
    if not entry.value.startswith('key-'):
        raise SignInRefused('the vault does not know that key')


def vault_switched_off(caller: Caller, forget: bool) -> None:
    SWITCHED_OFF.append((caller.member, forget))


media = Connector(
    'media',
    'Films and series: look one up, ask for one',
    for_='everyone',
    png=HERE / 'media.png',
    main=True,
    icon='film',
)
notes = Connector(
    'notes',
    'The family notes: read them, add a line',
    for_='adults',
    png=HERE / 'notes.png',
    opt_in=True,
    icon='note.text',
)
admin = Connector(
    'admin', 'Looking after this service: what it holds', for_='owner', png=HERE / 'admin.png', icon='gearshape'
)
vault = Connector(
    'vault',
    'A pretend outside vault, for trying sign-ins: one test password opens it',
    for_='adults',
    png=HERE / 'vault.png',
    name='Vault',
    icon='lock',
    sign_in=Form(
        fields=[
            Field('username', 'Username', 'The name you use at the vault', example='name@vault.example'),
            Field(
                'password',
                'App password',
                'Not your own password: an app password made for Marcel',
                link='https://vault.example/app-passwords',
                secret=True,
            ),
        ],
        check=vault_check,
        switched_off=vault_switched_off,
    ),
    lists=[
        Entries(
            'keys',
            'Spare keys',
            'Keys to other vaults you can open',
            value='Key',
            value_help='The key the other vault gave you',
            secret=True,
            check=key_check,
        )
    ],
)


class Status(TypedDict):
    films: int
    notes: int
    asked_by: str


class Film(TypedDict):
    title: str
    year: int
    status: Literal['available', 'requested']


class Found(TypedDict):
    films: list[Film]


class Requested(TypedDict):
    title: str
    kind: Literal['film', 'series']
    status: Literal['requested']


class Notes(BaseModel):
    lines: list[str]


class Added(BaseModel):
    line: str
    count: int


FILMS: list[Film] = [
    {'title': 'Up', 'year': 2009, 'status': 'available'},
    {'title': 'Paddington 2', 'year': 2017, 'status': 'available'},
    {'title': 'Wallace and Gromit: Vengeance Most Fowl', 'year': 2024, 'status': 'requested'},
]
NOTES: list[str] = []


@media.tool(
    read_only=True,
    summary='I look up which films and series are here or on their way',
    title='Find a film',
    open_world=False,
    starts_loaded=True,
)
def media_search(title: str) -> Found:
    """Find films and series whose title contains the given words, ignoring case.

    Each one says whether it can be watched now or has been requested. To ask for one that is
    not here, call media_request with its title.
    """
    wanted = title.lower()
    return {'films': [film for film in FILMS if wanted in film['title'].lower()]}


@media.tool(
    read_only=False,
    summary='I ask for a film or series to be added for the family',
    ask='Request {title}[ as a {kind}] for the family?',
    button='Request',
    destructive=False,
    open_world=False,
)
def media_request(title: str, kind: Literal['film', 'series'] = 'film') -> Requested:
    """Ask for a film or series that is not here yet. It arrives later, usually within a day.

    Look it up with media_search first: a film that is already available needs no request.
    """
    return {'title': title, 'kind': kind, 'status': 'requested'}


@notes.tool(read_only=True, summary='I read the family notes', open_world=False)
def notes_list() -> Notes:
    """All lines of the family notes, oldest first."""
    return Notes(lines=list(NOTES))


@notes.tool(
    read_only=False,
    summary='I add a line to the family notes',
    ask='Add "{line}" to the family notes?',
    button='Add it',
    may_stand=True,
    destructive=False,
    open_world=False,
)
def notes_add(line: str) -> Added:
    """Add one line at the end of the family notes. Lines are never changed or removed."""
    NOTES.append(line)
    return Added(line=line, count=len(NOTES))


@admin.tool(read_only=True, summary='I tell how many films and notes this service holds', open_world=False)
def admin_status(caller: Caller) -> Status:
    """How many films and how many lines of notes this service holds, and who asked. For the owner only."""
    return {'films': len(FILMS), 'notes': len(NOTES), 'asked_by': caller.member}


class Items(TypedDict):
    username: str
    items: list[str]


class Put(TypedDict):
    item: str
    count: int


@vault.tool(read_only=True, summary='I look at what is in your vault')
def vault_list(sign_in: SignIn) -> Items:
    """What is in the member's own vault."""
    return {'username': sign_in['username'], 'items': list(open_vault(sign_in))}


@vault.tool(
    read_only=False, summary='I put an item in your vault', ask='Put "{item}" in your vault?', button='Put it in'
)
def vault_add(item: str, sign_in: SignIn) -> Put:
    """Put one item in the member's own vault."""
    items = open_vault(sign_in)
    items.append(item)
    return {'item': item, 'count': len(items)}


service = serve('example-family', media, notes, admin, vault, kit=1)
