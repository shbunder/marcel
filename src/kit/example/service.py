"""A tiny family service, built with the kit.

Two groups for the family, each with a tool that reads and a tool that writes, and one group for
the owner alone. Nothing here reaches outside: the films are a fixed list and the notes live in
memory. It is what the kit's own tests run
against, and the seed of the template a family starts from.

Run it with:  uv run uvicorn --factory example.service:service.app
"""

from typing import Literal, TypedDict

from pydantic import BaseModel

from marcel_kit import Caller, Service

service = Service('example-family', kit=1)

media = service.group('media', 'Films and series: look one up, ask for one', for_='everyone', main=True)
notes = service.group('notes', 'The family notes: read them, add a line', for_='adults', opt_in=True)
admin = service.group('admin', 'Looking after this service: what it holds', for_='owner')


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


@media.reads(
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


@media.writes(
    summary='I ask for a film or series to be added for the family',
    asks='Request {title}[ as a {kind}] for the family?',
    button='Request',
    destructive=False,
    open_world=False,
)
def media_request(title: str, kind: Literal['film', 'series'] = 'film') -> Requested:
    """Ask for a film or series that is not here yet. It arrives later, usually within a day.

    Look it up with media_search first: a film that is already available needs no request.
    """
    return {'title': title, 'kind': kind, 'status': 'requested'}


@notes.reads(summary='I read the family notes', open_world=False)
def notes_list() -> Notes:
    """All lines of the family notes, oldest first."""
    return Notes(lines=list(NOTES))


@notes.writes(
    summary='I add a line to the family notes',
    asks='Add "{line}" to the family notes?',
    button='Add it',
    may_stand=True,
    destructive=False,
    open_world=False,
)
def notes_add(line: str) -> Added:
    """Add one line at the end of the family notes. Lines are never changed or removed."""
    NOTES.append(line)
    return Added(line=line, count=len(NOTES))


@admin.reads(summary='I tell how many films and notes this service holds', open_world=False)
def admin_status(caller: Caller) -> Status:
    """How many films and how many lines of notes this service holds, and who asked. For the owner only."""
    return {'films': len(FILMS), 'notes': len(NOTES), 'asked_by': caller.member}
