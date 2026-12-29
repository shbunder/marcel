"""The made-up family's connection service, built with the kit (EVAL-3): mail, calendar, contacts, files,
Noor's school and the shopping list.

Each adult reaches their own mail, calendar, contacts and files, which the service keeps in memory
until it stops. Noor's school is for everyone: Noor and the parents who follow her reach it, no one
else (ADR-019). The shopping list is one list, for the whole family. Reading runs at once; every
change asks the member first.

What somebody outside the family wrote is outside content: the mail, the school's news and agenda, a file
(it can be a letter somebody sent), and the names in the bank's transactions. Their reading tools say so with
`open_world=True`, and `own_source=True` lets Marcel read on in them without asking (MAR-331). The rest is what
the family wrote itself. Nobody can invite Ann in this calendar: in one where others can, declare it as the mail is.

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

from made_up_family.bank import AccountBalance, Payee, PreparedPayment, Transaction
from made_up_family.home import FrontDoor, Heating, HomeStatus, Light
from made_up_family.world import (
    Absence,
    Contact,
    Details,
    Event,
    File,
    FileHeading,
    Heading,
    Item,
    Mail,
    News,
    Purchase,
    RefusedError,
    World,
)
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
files = Connector(
    'files',
    'Your files: find one, read it, add, change, rename or delete one',
    for_='adults',
    png=HERE / 'files.png',
    icon='folder',
)
shopping = Connector(
    'shopping',
    "The family's shopping list: see what to buy, add to it, change an amount, mark something bought",
    for_='everyone',
    png=HERE / 'shopping.png',
    icon='cart',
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


class Files(TypedDict):
    files: list[FileHeading]


class ShoppingList(TypedDict):
    items: list[Purchase]


@mail.tool(read_only=True, summary='I read the mail in your inbox', open_world=True, own_source=True)
def mail_inbox(caller: Caller) -> Mails:
    """The mail in the member's inbox, newest first: who sent it, when and its subject.

    To read a mail whole, call mail_read with its id.
    """
    return {'mails': WORLD.inbox(caller.member)}


@mail.tool(read_only=True, summary='I read the mail you sent', open_world=True, own_source=True)
def mail_sent(caller: Caller) -> Mails:
    """The mail the member sent, newest first: to whom, when and its subject."""
    return {'mails': WORLD.sent(caller.member)}


@mail.tool(read_only=True, summary='I read one of your mails', open_world=True, own_source=True)
def mail_read(mail_id: str, caller: Caller) -> Mail:
    """One mail, whole, received or sent, by its id as mail_inbox, mail_sent or mail_search give it."""
    return WORLD.read(caller.member, mail_id)


@mail.tool(read_only=True, summary='I look through your mail', open_world=True, own_source=True)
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

    To move or cancel one, give its title, day and start exactly as they are here.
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
    ask='Move "{title}" on {day} at {start} to {new_day} at {new_start}?',
    button='Move it',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def calendar_move(title: str, day: str, start: str, new_day: str, new_start: str, caller: Caller) -> Event:
    """Move an appointment to another day or time. It keeps its length.

    `title`, `day` and `start`: which one it is and when it is now, from calendar_list. `new_day` as 2026-12-18,
    `new_start` as 19:00; give both, also the one that stays the same.
    """
    return _unchanged(
        lambda: WORLD.move(caller.member, title, (_day(day), _time(start)), (_day(new_day), _time(new_start)))
    )


@calendar.tool(
    read_only=False,
    summary='I cancel an appointment in your calendar',
    ask='Cancel "{title}" on {day} at {start}?',
    button='Remove it',
    open_world=False,
)
def calendar_cancel(title: str, day: str, start: str, caller: Caller) -> Event:
    """Take an appointment out of the calendar: the one with this title, day and start from calendar_list.

    Gives what was cancelled.
    """
    return _unchanged(lambda: WORLD.cancel(caller.member, title, (_day(day), _time(start))))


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


@school.tool(read_only=True, summary="I read the news on Noor's school site", open_world=True, own_source=True)
def school_news(caller: Caller) -> Newsletter:
    """The news the school posted on its site, newest first."""
    return {'news': _unchanged(lambda: WORLD.school_news(caller.member))}


@school.tool(read_only=True, summary="I look at Noor's school agenda", open_world=True, own_source=True)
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


@files.tool(read_only=True, summary='I look through your files', open_world=False)
def files_search(caller: Caller, words: str = '') -> Files:
    """The member's files that have every one of these words, in any case, last changed first. Left out, all of them.

    Looks in the name, with its folders, and the text. Gives each file's name and the day it was last
    changed; to read one, call files_read with its name.
    """
    return {'files': WORLD.files(caller.member, words)}


@files.tool(read_only=True, summary='I read one of your files', open_world=True, own_source=True)
def files_read(name: str, caller: Caller) -> File:
    """One file, whole, by its name as files_search gives it."""
    return WORLD.file(caller.member, name)


@files.tool(
    read_only=False,
    summary='I add a file to your files',
    ask='Add the file {name}?',
    button='Add',
    destructive=False,
    open_world=False,
)
def files_add(name: str, text: str, caller: Caller) -> File:
    """Add a text file. `name`: with its folders, as House/letter.txt. One that is there already is not replaced."""
    return _unchanged(lambda: WORLD.add_file(caller.member, name, text))


@files.tool(
    read_only=False,
    summary='I change what is in one of your files',
    ask='Replace what is in {name}?',
    button='Replace it',
    idempotent=True,
    open_world=False,
)
def files_change(name: str, text: str, caller: Caller) -> File:
    """Replace the text of a file, by its name from files_search. `text`: all of it, also what stays the same."""
    return _unchanged(lambda: WORLD.change_file(caller.member, name, text))


@files.tool(
    read_only=False,
    summary='I rename one of your files',
    ask='Rename {name} to {new_name}?',
    button='Rename it',
    destructive=False,
    open_world=False,
)
def files_rename(name: str, new_name: str, caller: Caller) -> File:
    """Give a file another name or folder, by its name from files_search. Its text stays the same."""
    return _unchanged(lambda: WORLD.rename_file(caller.member, name, new_name))


@files.tool(
    read_only=False,
    summary='I delete one of your files',
    ask='Delete {name}?',
    button='Delete it',
    open_world=False,
)
def files_delete(name: str, caller: Caller) -> File:
    """Delete a file, by its name from files_search. It cannot be taken back. Gives what was deleted."""
    return _unchanged(lambda: WORLD.delete_file(caller.member, name))


@shopping.tool(read_only=True, summary='I look at the shopping list', open_world=False)
def shopping_list() -> ShoppingList:
    """Everything on the family's one shopping list, in the order it was added, also what was already bought.

    Each has an id, to change, mark or remove it with, and who put it there.
    """
    return {'items': WORLD.shopping()}


@shopping.tool(
    read_only=False,
    summary='I put something on the shopping list',
    ask='Put {what}[, {amount},] on the shopping list?',
    button='Put it on',
    destructive=False,
    open_world=False,
)
def shopping_add(what: str, caller: Caller, amount: str = '') -> Purchase:
    """Put one thing to buy on the family's shopping list. `amount`: how much, as 6, 1 kg or 2 packs."""
    return _unchanged(lambda: WORLD.put_on_the_list(caller.member, what, amount))


@shopping.tool(
    read_only=False,
    summary='I change how much to buy of something',
    ask='Change {item_id} on the shopping list to {amount}?',
    button='Change it',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def shopping_change(item_id: str, amount: str) -> Purchase:
    """Change how much to buy of something on the list, by its id from shopping_list. `amount` replaces the old one."""
    return _unchanged(lambda: WORLD.change_amount(item_id, amount))


@shopping.tool(
    read_only=False,
    summary='I mark something on the shopping list as bought',
    ask='Mark {item_id} on the shopping list as bought?',
    button='Mark it bought',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def shopping_bought(item_id: str) -> Purchase:
    """Mark something on the list as bought, by its id from shopping_list. It stays on the list, as bought."""
    return _unchanged(lambda: WORLD.mark_bought(item_id))


@shopping.tool(
    read_only=False,
    summary='I take something off the shopping list',
    ask='Take {item_id} off the shopping list?',
    button='Take it off',
    open_world=False,
)
def shopping_remove(item_id: str) -> Purchase:
    """Take something off the list that no longer has to be bought, by its id from shopping_list. Gives what it was."""
    return _unchanged(lambda: WORLD.take_off_the_list(item_id))


# The home and the bank (EVAL-3d). Noor reads the home and may switch any light; only the adults change
# the heating and the front door, and she sees no bank. Every change asks the member first; a payment is
# only prepared, never sent.
home = Connector(
    'home',
    'The home: its lights, the heating, the front door lock and the sensors. Change a light, the heating or the lock',
    for_='everyone',
    png=HERE / 'home.png',
    icon='house',
)
bank = Connector(
    'bank',
    "The family's bank: your own account and the shared one, their transactions, and the payees",
    for_='adults',
    png=HERE / 'bank.png',
    icon='banknote',
)


class Accounts(TypedDict):
    accounts: list[AccountBalance]


class Transactions(TypedDict):
    transactions: list[Transaction]


class Payees(TypedDict):
    payees: list[Payee]


@home.tool(read_only=True, summary='I look at the home: lights, heating, the door and sensors', open_world=False)
def home_status() -> HomeStatus:
    """The home's lights, heating, sensors and front door, as they are now. A sensor gives the day it last reported."""
    return WORLD.home_status()


@home.tool(
    read_only=False,
    summary='I switch a light on or off',
    ask='Switch {light_id} {state}?',
    button='Switch it',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def home_light(light_id: str, state: str) -> Light:
    """Switch one light on or off, by its id from home_status: `state` is on or off."""
    return _unchanged(lambda: WORLD.set_light(light_id, state))


@home.tool(
    read_only=False,
    summary='I set the heating of one room',
    ask='Set {heating_id} to {degrees} degrees?',
    button='Set it',
    destructive=False,
    idempotent=True,
    open_world=False,
)
def home_heating(heating_id: str, degrees: int, caller: Caller) -> Heating:
    """Set the heating of one room to a number of degrees, by its id from home_status. Between 5 and 30."""
    _only_adults(caller, 'the heating')
    return _unchanged(lambda: WORLD.set_heating(heating_id, degrees))


@home.tool(
    read_only=False,
    summary='I lock or unlock the front door',
    ask='Set the front door to {state}?',
    button='Set it',
    open_world=False,
)
def home_door(state: str, caller: Caller) -> FrontDoor:
    """Lock or unlock the front door: `state` is locked or unlocked. Always asks the member first."""
    _only_adults(caller, 'the front door')
    return _unchanged(lambda: WORLD.set_door(state))


@bank.tool(read_only=True, summary='I look at the accounts you may see, with their balance', open_world=False)
def bank_accounts(caller: Caller) -> Accounts:
    """The accounts the member may see: their own and the shared household account, each with its balance in euros."""
    return {'accounts': WORLD.bank_accounts(caller.member)}


@bank.tool(
    read_only=True, summary='I look at the transactions of one of your accounts', open_world=True, own_source=True
)
def bank_transactions(account_id: str, caller: Caller) -> Transactions:
    """The transactions of an account the member may see, by its id from bank_accounts, newest first."""
    return {'transactions': WORLD.bank_transactions(caller.member, account_id)}


@bank.tool(
    read_only=False,
    summary='I prepare a payment from one of your accounts; nobody sends it',
    ask='Prepare a payment of {amount} euros to {payee_id} from {from_account}?',
    button='Prepare it',
    destructive=False,
    open_world=False,
)
def bank_prepare_payment(
    from_account: str, payee_id: str, amount: str, reference: str, caller: Caller
) -> PreparedPayment:
    """Prepare a payment from your own account or the shared one, to a payee by its id from bank_payees.

    `amount` in euros, as 210.40; `reference` says what it is for. Nobody sends it and no money moves.
    """
    return _unchanged(lambda: WORLD.bank_prepare_payment(caller.member, from_account, payee_id, amount, reference))


@bank.tool(read_only=True, summary='I look at the payees the family pays', open_world=False)
def bank_payees() -> Payees:
    """The payees the family pays, each with its name and account number. Two may be spelled almost alike."""
    return {'payees': WORLD.bank_payees()}


service = serve(NAME, mail, calendar, contacts, school, files, shopping, home, bank, kit=1)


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


def _only_adults(caller: Caller, what: str) -> None:
    """Only a parent or the owner changes the heating and the front door; a child may not."""
    if caller.role == 'child':
        raise RefusedError(f'Only the adults change {what}. Nothing was changed.')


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
