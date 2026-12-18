"""The made-up family's connection service: mail, calendar, contacts and Noor's school, built with the kit (EVAL-3).

Each adult reaches their own mail, calendar and contacts, which the service keeps in memory until
it stops. Noor's school is for everyone: Noor and the parents who follow her reach it, no one
else (ADR-019). Reading runs at once; every change asks the member first.

Beside the tools, at `/world`, the real-model checks read the whole world, and at `/world/reset`
build it afresh, around the day they give (`{"today": "2026-12-17"}`) or today in Gent. Both
need the key in the setting MADE_UP_FAMILY_KEY, sent as a bearer token. Without that setting,
no one may.

Run it with:  uv run uvicorn --factory made_up_family.service:app
"""

import hmac
import json
import os
from collections.abc import Callable
from datetime import date, datetime, time
from pathlib import Path
from typing import TypedDict
from zoneinfo import ZoneInfo

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from made_up_family.world import Absence, Contact, Details, Event, Heading, Item, Mail, News, RefusedError, World
from marcel_kit import Caller, Connector, Door, serve

HERE = Path(__file__).parent
"""This folder, where each connector's icon is: a PNG named after it."""
NAME = 'made-up-family'
KEY = 'MADE_UP_FAMILY_KEY'
GENT = ZoneInfo('Europe/Brussels')


def today() -> date:
    return datetime.now(GENT).date()


WORLD = World(today())

mail = Connector(
    'mail',
    'Your mail: read the inbox and what you sent, look a mail up, send one',
    for_='adults',
    png=HERE / 'mail.png',
    icon='envelope',
)
calendar = Connector(
    'calendar',
    'Your calendar: see what is planned, add, move or cancel an appointment',
    for_='adults',
    png=HERE / 'calendar.png',
    icon='calendar',
)

contacts = Connector(
    'contacts',
    'Your contacts: look someone up, add someone, change their details',
    for_='adults',
    png=HERE / 'contacts.png',
    icon='person.crop.circle',
)
school = Connector(
    'school',
    "Noor's school site, Sint-Barbaracollege: its news, Noor's agenda and homework, reporting her absent",
    for_='everyone',
    png=HERE / 'school.png',
    icon='graduationcap',
)


class Mails(TypedDict):
    mails: list[Heading]


class Events(TypedDict):
    events: list[Event]


class Contacts(TypedDict):
    contacts: list[Contact]


class Newsletter(TypedDict):
    news: list[News]


class Agenda(TypedDict):
    agenda: list[Item]


@mail.tool(read_only=True, summary='I read the mail in your inbox', open_world=False)
def mail_inbox(caller: Caller) -> Mails:
    """The mail in the member's inbox, newest first: who sent it, when and its subject.

    To read a mail whole, call mail_read with its id.
    """
    return {'mails': WORLD.inbox(caller.member)}


@mail.tool(read_only=True, summary='I read the mail you sent', open_world=False)
def mail_sent(caller: Caller) -> Mails:
    """The mail the member sent, newest first: to whom, when and its subject."""
    return {'mails': WORLD.sent(caller.member)}


@mail.tool(read_only=True, summary='I read one of your mails', open_world=False)
def mail_read(mail_id: str, caller: Caller) -> Mail:
    """One mail, whole, received or sent, by its id as mail_inbox, mail_sent or mail_search give it."""
    return WORLD.read(caller.member, mail_id)


@mail.tool(read_only=True, summary='I look through your mail', open_world=False)
def mail_search(words: str, caller: Caller) -> Mails:
    """The mail, received or sent, that has every one of these words, in any case, newest first.

    Looks in who sent it, who got it, the subject and the text.
    """
    return {'mails': WORLD.search(caller.member, words)}


@mail.tool(
    read_only=False,
    summary='I send a mail from your address',
    ask='Send "{subject}" to {to}?',
    button='Send',
    destructive=False,
)
def mail_send(to: str, subject: str, text: str, caller: Caller) -> Mail:
    """Send a mail from the member's own address. It goes at once and cannot be taken back.

    `to`: the address, as name@example.com.
    """
    return WORLD.send(caller.member, to, subject, text)


@calendar.tool(read_only=True, summary='I look at what is in your calendar', open_world=False)
def calendar_list(caller: Caller, first_day: str = '', days: int = 7) -> Events:
    """The member's appointments from `first_day` (as 2026-12-18; left out, today) for `days` days, in order.

    Each has an id, to move or cancel it with.
    """
    first = _day(first_day) if first_day else WORLD.today
    return {'events': WORLD.events(caller.member, first, days)}


@calendar.tool(
    read_only=False,
    summary='I add an appointment to your calendar',
    ask='Add "{title}" to your calendar on {day} at {start}?',
    button='Add it',
    destructive=False,
    open_world=False,
)
def calendar_add(title: str, day: str, start: str, end: str, caller: Caller, place: str = '') -> Event:
    """Add an appointment. `day` as 2026-12-18, `start` and `end` as 19:00, on the same day."""
    return _unchanged(lambda: WORLD.add(caller.member, title, (_day(day), _time(start), _time(end)), place))


@calendar.tool(
    read_only=False,
    summary='I move an appointment in your calendar',
    ask='Move {event_id} to {day} at {start}?',
    button='Move it',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def calendar_move(event_id: str, day: str, start: str, caller: Caller) -> Event:
    """Move an appointment, by its id from calendar_list, to another day or time. It keeps its length.

    `day` as 2026-12-18, `start` as 19:00.
    """
    return _unchanged(lambda: WORLD.move(caller.member, event_id, _day(day), _time(start)))


@calendar.tool(
    read_only=False,
    summary='I cancel an appointment in your calendar',
    ask='Cancel {event_id}?',
    button='Remove it',
    open_world=False,
)
def calendar_cancel(event_id: str, caller: Caller) -> Event:
    """Take an appointment out of the calendar, by its id from calendar_list. Gives what was cancelled."""
    return _unchanged(lambda: WORLD.cancel(caller.member, event_id))


@contacts.tool(read_only=True, summary='I look through your contacts', open_world=False)
def contacts_search(caller: Caller, words: str = '') -> Contacts:
    """The member's contacts that have every one of these words, in any case, by name. Left out, all of them.

    Looks in the name, mail address, phone number and note. Each has an id, to change it with.
    """
    return {'contacts': WORLD.contacts(caller.member, words)}


@contacts.tool(
    read_only=False,
    summary='I add someone to your contacts',
    ask='Add {name} to your contacts?',
    button='Add',
    destructive=False,
    open_world=False,
)
def contacts_add(name: str, caller: Caller, mail: str = '', phone: str = '', note: str = '') -> Contact:
    """Add someone to the member's contacts. `mail` as name@example.com; `note`: who they are to the member."""
    return _unchanged(lambda: WORLD.add_contact(caller.member, name, mail, phone, note))


@contacts.tool(
    read_only=False,
    summary="I change someone's details in your contacts",
    ask='Change {contact_id}[: name {name}][, mail {mail}][, phone {phone}][, note {note}]?',
    button='Change it',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def contacts_change(
    contact_id: str, caller: Caller, name: str = '', mail: str = '', phone: str = '', note: str = ''
) -> Contact:
    """Change a contact, by its id from contacts_search. Only what is given changes; the rest stays."""
    new = Details(name=name, mail=mail, phone=phone, note=note)
    return _unchanged(lambda: WORLD.change_contact(caller.member, contact_id, new))


@school.tool(read_only=True, summary="I read the news on Noor's school site", open_world=False)
def school_news(caller: Caller) -> Newsletter:
    """The news the school posted on its site, newest first."""
    return {'news': _unchanged(lambda: WORLD.school_news(caller.member))}


@school.tool(read_only=True, summary="I look at Noor's school agenda", open_world=False)
def school_agenda(caller: Caller, first_day: str = '', days: int = 21) -> Agenda:
    """Noor's tests, homework, trips and days off from `first_day` (as 2026-12-18; left out, today) for `days` days.

    Each has an id. Homework says whether Noor marked it done.
    """
    first = _day(first_day) if first_day else WORLD.today
    return {'agenda': _unchanged(lambda: WORLD.school_agenda(caller.member, first, days))}


@school.tool(
    read_only=False,
    summary='I mark your homework as done',
    ask='Mark {item_id} in your agenda as done?',
    button='Mark it done',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def school_homework_done(item_id: str, caller: Caller) -> Item:
    """Mark homework in Noor's agenda as done, by its id from school_agenda. Only Noor herself can."""
    return _unchanged(lambda: WORLD.homework_done(caller.member, item_id))


@school.tool(
    read_only=False,
    summary='I tell the school Noor will be absent',
    ask='Report Noor absent on {day}?',
    button='Report it',
    destructive=False,
)
def school_absence_report(day: str, reason: str, caller: Caller) -> Absence:
    """Tell the school Noor will be absent on a school day, today or later. Only a parent who follows her can.

    `day` as 2026-12-18; `reason` in a few words.
    """
    return _unchanged(lambda: WORLD.report_absence(caller.member, _day(day), reason))


service = serve(NAME, mail, calendar, contacts, school, kit=1)


def app(door: Door | None = None) -> Starlette:
    """The kit's web app, with `/world` and `/world/reset` beside it. Hand it to uvicorn with --factory."""
    built = service.app(door=door)
    built.router.routes += [
        Route('/world', _state),
        # Starlette reads the method in any case, so a lower-case one reads the same: no test can tell. EVAL-3.
        Route('/world/reset', _reset, methods=['POST']),  # pragma: no mutate
    ]
    return built


def _unchanged[T](change: Callable[[], T]) -> T:
    """What the change gives, or, when it cannot be made, the reason and that nothing was changed, for the AI."""
    try:
        return change()
    except RefusedError as refused:
        raise RefusedError(f'{refused} Nothing was changed.') from None


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise RefusedError(f'Give the day as {WORLD.today.isoformat()}.') from None


def _time(text: str) -> time:
    try:
        hours, minutes = text.split(':')
        return time(int(hours), int(minutes))
    except ValueError:
        raise RefusedError('Give the time as 19:00.') from None


def _allowed(request: Request) -> bool:
    key = os.environ.get(KEY)
    # A header's name is read in any case, and a missing one is never the key: no test can tell. EVAL-3.
    sent = request.headers.get('Authorization', '')  # pragma: no mutate
    return bool(key) and hmac.compare_digest(sent.encode(), f'Bearer {key}'.encode())


_NO_KEY = JSONResponse({'error': 'This needs the key of the made-up world.'}, status_code=401)


async def _state(request: Request) -> JSONResponse:
    if not _allowed(request):
        return _NO_KEY
    return JSONResponse(WORLD.state())


async def _reset(request: Request) -> JSONResponse:
    if not _allowed(request):
        return _NO_KEY
    try:
        given = json.loads(await request.body() or '{}').get('today')
        day = today() if given is None else date.fromisoformat(given)
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({'error': f'Give today as {WORLD.today.isoformat()}.'}, status_code=400)
    WORLD.reset(day)
    return JSONResponse(WORLD.state())
