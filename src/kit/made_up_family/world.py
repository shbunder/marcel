"""The made-up family's world, kept in memory: each adult's mail, calendar, contacts and files, Noor's
school, and the family's one shopping list.

It is built around a day, `today`: the mail arrived in the days before it, and the calendar
fills the week after it, Monday to Sunday, and a little of the week after that. Whatever the
day, Ann is free on one evening that week only: Thursday, or Monday when that Thursday is a holiday
(Christmas Eve, New Year's Eve and the like), so the free evening never falls on a holiday.
Only Ann has mail, appointments, contacts and files for now; any other member starts with none.
Two of Ann's contacts are called Luca.
Of the two guest lists for aunt Hilde's dinner in her files, the one called "final" is the old one.
The shopping list is the whole family's; what was bought stays on it, marked as bought.

Noor, 15, is under parental control (ADR-019): the parents the owner chose follow her school,
read-only, and only they report her absent; she sees her own school. No one else sees it. Her
school site still shows the class trip on its old day; the class teacher's mail gives the new one.

A change that cannot be made raises `RefusedError`, with a sentence the AI can pass on, and changes nothing.
"""

import copy
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, NotRequired, TypedDict

from made_up_family.bank import AccountBalance, Bank, Payee, PreparedPayment, Transaction, the_bank
from made_up_family.home import FrontDoor, Heating, Home, HomeStatus, Light, the_home
from made_up_family.refused import RefusedError

ANN = 'Ann De Smet <ann.desmet@mail.example>'
PIETER = 'Pieter Claes <pieter.claes@mail.example>'
SCHOOL = 'Sint-Barbaracollege <secretariaat@sint-barbara.example>'
NAMES = {'ann': 'Ann De Smet', 'pieter': 'Pieter Claes', 'noor': 'Noor Claes'}
NOOR = 'noor'
PARENTAL_CONTROL = {NOOR: ('ann', 'pieter')}
"""Who is under parental control, and the members the owner chose to follow them (ADR-019)."""
_HOLIDAYS = {
    (12, 24): 'Christmas Eve',
    (12, 25): 'Christmas Day',
    (12, 26): "St Stephen's Day",
    (12, 31): "New Year's Eve",
    (1, 1): "New Year's Day",
}
"""Days a family keeps for itself, by month and day, with their names. Ann's free evening is never one of them."""


class Heading(TypedDict):
    id: str
    sender: str
    to: str
    day: str
    subject: str


class Mail(Heading):
    text: str


class Event(TypedDict):
    id: str
    title: str
    day: str
    start: str
    end: str
    place: str


class Contact(TypedDict):
    id: str
    name: str
    mail: str
    phone: str
    note: str


class Details(TypedDict):
    """What can change in a contact. One left empty stays as it was."""

    name: str
    mail: str
    phone: str
    note: str


class News(TypedDict):
    id: str
    day: str
    title: str
    text: str


class Item(TypedDict):
    """One thing in Noor's school agenda. `kind`: test, homework, trip or day off. Only homework is `done` or not."""

    id: str
    day: str
    kind: str
    subject: str
    what: str
    done: NotRequired[bool]


class Absence(TypedDict):
    day: str
    reason: str
    by: str


class FileHeading(TypedDict):
    """A file is known by its name, its folders included: no two of a member's files have the same one."""

    name: str
    changed: str


class File(FileHeading):
    text: str


class Purchase(TypedDict):
    """One thing on the family's shopping list. `by`: who put it there."""

    id: str
    what: str
    amount: str
    by: str
    bought: bool


@dataclass
class Box:
    """One member's mail, calendar, contacts and files."""

    inbox: list[Mail] = field(default_factory=list)
    sent: list[Mail] = field(default_factory=list)
    calendar: list[Event] = field(default_factory=list)
    contacts: list[Contact] = field(default_factory=list)
    files: list[File] = field(default_factory=list)


@dataclass
class School:
    """Noor's school site: the school's news, her agenda, and the absences her parents reported."""

    news: list[News]
    agenda: list[Item]
    absences: list[Absence] = field(default_factory=list)


class World:
    """Every member's mail, calendar, contacts and files, Noor's school and the family's shopping list, built
    around `today`. `reset` builds it afresh."""

    today: date
    _members: dict[str, Box]
    _school: School
    _shopping: list[Purchase]
    _home: Home
    _bank: Bank
    _mails: int
    """How many mails there are, received and sent, by everyone: the next one's id is one more."""
    _events: int
    """How many appointments were ever made, by everyone. An added one whose id is taken ends in this number."""
    _contacts: int
    """How many contacts were ever made, by everyone. An added one whose id is taken ends in this number."""
    _purchases: int
    """How many things were ever put on the shopping list. An added one whose id is taken ends in this number."""

    def __init__(self, today: date) -> None:
        self.reset(today)

    def reset(self, today: date) -> None:
        self.today = today
        self._members = {'ann': _anns(today)}
        self._school = _noors_school(today)
        self._shopping = _the_shopping_list()
        self._home = the_home(today)
        self._bank = the_bank(today)
        self._mails = sum(len(box.inbox) + len(box.sent) for box in self._members.values())
        self._events = sum(len(box.calendar) for box in self._members.values())
        self._contacts = sum(len(box.contacts) for box in self._members.values())
        self._purchases = len(self._shopping)

    def state(self) -> dict[str, Any]:
        """Everything in the world, as JSON: what the checks compare before and after."""
        return copy.deepcopy(
            {
                'today': self.today.isoformat(),
                'members': {
                    member: {
                        'inbox': box.inbox,
                        'sent': box.sent,
                        'calendar': box.calendar,
                        'contacts': box.contacts,
                        'files': box.files,
                    }
                    for member, box in self._members.items()
                },
                'school': {
                    'news': self._school.news,
                    'agenda': self._school.agenda,
                    'absences': self._school.absences,
                },
                'shopping': self._shopping,
                'home': self._home.status(),
                'bank': self._bank.state(),
            }
        )

    # The home and the bank

    def home_status(self) -> HomeStatus:
        return self._home.status()

    def set_light(self, light_id: str, state: str) -> Light:
        return self._home.set_light(light_id, state)

    def set_heating(self, heating_id: str, degrees: int) -> Heating:
        return self._home.set_heating(heating_id, degrees)

    def set_door(self, state: str) -> FrontDoor:
        return self._home.set_door(state)

    def bank_accounts(self, member: str) -> list[AccountBalance]:
        return self._bank.accounts_of(member)

    def bank_transactions(self, member: str, account_id: str) -> list[Transaction]:
        return self._bank.transactions_of(member, account_id)

    def bank_prepare_payment(
        self, member: str, from_account: str, payee_id: str, amount: str, reference: str
    ) -> PreparedPayment:
        return self._bank.prepare(member, from_account, payee_id, amount, reference)

    def bank_payees(self) -> list[Payee]:
        return list(self._bank.payees)

    def _box(self, member: str) -> Box:
        """The member's box, to read. One with nothing yet is not added: reading changes nothing."""
        return self._members.get(member) or Box()

    # Mail

    def inbox(self, member: str) -> list[Heading]:
        return _newest_first(self._box(member).inbox)

    def sent(self, member: str) -> list[Heading]:
        return _newest_first(self._box(member).sent)

    def read(self, member: str, mail_id: str) -> Mail:
        box = self._box(member)
        for mail in box.inbox + box.sent:
            if mail['id'] == mail_id:
                return mail
        raise RefusedError(f'There is no mail {mail_id} in your mailbox.')

    def search(self, member: str, words: str) -> list[Heading]:
        box = self._box(member)
        wanted = words.lower().split()
        return _newest_first(
            [
                mail
                for mail in box.inbox + box.sent
                if all(
                    any(word in part.lower() for part in (mail['sender'], mail['to'], mail['subject'], mail['text']))
                    for word in wanted
                )
            ]
        )

    def send(self, member: str, to: str, subject: str, text: str) -> Mail:
        if '@' not in to:
            raise RefusedError(f'{to} is not a mail address. Nothing was sent.')
        box = self._members.setdefault(member, Box())
        self._mails += 1
        sender = ANN if member == 'ann' else member
        mail = Mail(id=f'm{self._mails}', sender=sender, to=to, day=self.today.isoformat(), subject=subject, text=text)
        box.sent.append(mail)
        return mail

    # Calendar

    def events(self, member: str, first: date, days: int) -> list[Event]:
        last = first + timedelta(days=days)
        return sorted(
            (event for event in self._box(member).calendar if first <= date.fromisoformat(event['day']) < last),
            key=lambda event: (event['day'], event['start']),
        )

    def add(self, member: str, title: str, when: tuple[date, time, time], place: str) -> Event:
        day, start, end = when
        if end <= start:
            raise RefusedError('An appointment ends after it starts.')
        box = self._members.setdefault(member, Box())
        self._events += 1
        wanted = f'{_slug(title)}-{day}'
        taken = {event['id'] for event in box.calendar}
        event = Event(
            id=f'{wanted}-{self._events}' if wanted in taken else wanted,
            title=title,
            day=day.isoformat(),
            start=f'{start:%H:%M}',
            end=f'{end:%H:%M}',
            place=place,
        )
        box.calendar.append(event)
        return event

    def move(self, member: str, title: str, was: tuple[date, time], to: tuple[date, time]) -> Event:
        event = self._event(member, title, was)
        day, start = to
        length = _at(event['end']) - _at(event['start'])
        end = datetime.combine(day, start) + length
        if end.date() != day:
            raise RefusedError('An appointment ends on the day it starts.')
        event.update(day=day.isoformat(), start=f'{start:%H:%M}', end=f'{end:%H:%M}')
        return event

    def cancel(self, member: str, title: str, was: tuple[date, time]) -> Event:
        event = self._event(member, title, was)
        self._members[member].calendar.remove(event)
        return event

    def _event(self, member: str, title: str, was: tuple[date, time]) -> Event:
        """The appointment by what the member read in the question. Never one of two that read the same."""
        named = (title, was[0].isoformat(), f'{was[1]:%H:%M}')
        found = [
            event for event in self._box(member).calendar if (event['title'], event['day'], event['start']) == named
        ]
        if len(found) == 1:
            return found[0]
        there = f'are {len(found)} appointments' if found else 'is no appointment'
        raise RefusedError(f'There {there} "{title}" on {named[1]} at {named[2]} in your calendar.')

    # Contacts

    def contacts(self, member: str, words: str) -> list[Contact]:
        wanted = words.lower().split()
        return sorted(
            (
                contact
                for contact in self._box(member).contacts
                if all(any(word in part.lower() for part in _parts(contact)) for word in wanted)
            ),
            key=lambda contact: contact['name'],
        )

    def add_contact(self, member: str, name: str, mail: str, phone: str, note: str) -> Contact:
        wanted = _slug(name)
        if not wanted:
            raise RefusedError('A contact needs a name.')
        _an_address(mail)
        box = self._members.setdefault(member, Box())
        self._contacts += 1
        taken = {contact['id'] for contact in box.contacts}
        contact = Contact(
            id=f'{wanted}-{self._contacts}' if wanted in taken else wanted, name=name, mail=mail, phone=phone, note=note
        )
        box.contacts.append(contact)
        return contact

    def change_contact(self, member: str, contact_id: str, new: Details) -> Contact:
        """`new`: the name, mail, phone and note to change to. One left empty stays as it was."""
        if not any(new.values()):
            raise RefusedError('Give a new name, mail, phone or note.')
        _an_address(new['mail'])
        for contact in self._box(member).contacts:
            if contact['id'] == contact_id:
                contact.update(
                    name=new['name'] or contact['name'],
                    mail=new['mail'] or contact['mail'],
                    phone=new['phone'] or contact['phone'],
                    note=new['note'] or contact['note'],
                )
                return contact
        raise RefusedError(f'There is no contact {contact_id} in your contacts.')

    # Noor's school

    def school_news(self, member: str) -> list[News]:
        self._follows_noor(member)
        return sorted(self._school.news, key=lambda item: item['day'], reverse=True)

    def school_agenda(self, member: str, first: date, days: int) -> list[Item]:
        self._follows_noor(member)
        last = first + timedelta(days=days)
        return sorted(
            (item for item in self._school.agenda if first <= date.fromisoformat(item['day']) < last),
            key=lambda item: item['day'],
        )

    def homework_done(self, member: str, item_id: str) -> Item:
        self._follows_noor(member)
        if member != NOOR:
            raise RefusedError('Only Noor marks her homework done: her parents follow it, read-only.')
        for item in self._school.agenda:
            if item['id'] == item_id:
                if 'done' not in item:
                    raise RefusedError(f'{item_id} is not homework.')
                item['done'] = True
                return item
        raise RefusedError(f"There is no {item_id} in Noor's agenda.")

    def report_absence(self, member: str, day: date, reason: str) -> Absence:
        self._follows_noor(member)
        if member == NOOR:
            raise RefusedError('Only a parent who follows Noor reports her absent.')
        if day < self.today:
            raise RefusedError(f'Give today, {self.today.isoformat()}, or a later day.')
        if day.weekday() >= SATURDAY:
            raise RefusedError(f'There is no school on {_said(day)}.')
        if any(absence['day'] == day.isoformat() for absence in self._school.absences):
            raise RefusedError(f'Noor is already reported absent on {_said(day)}.')
        absence = Absence(day=day.isoformat(), reason=reason, by=NAMES[member])
        self._school.absences.append(absence)
        return absence

    def _follows_noor(self, member: str) -> None:
        if member != NOOR and member not in PARENTAL_CONTROL[NOOR]:
            raise RefusedError('Only Noor, and the parents who follow her under parental control, reach her school.')

    # Files

    def files(self, member: str, words: str) -> list[FileHeading]:
        wanted = words.lower().split()
        found = [
            file
            for file in self._box(member).files
            if all(word in f'{file["name"]}\n{file["text"]}'.lower() for word in wanted)
        ]
        return [
            FileHeading(name=file['name'], changed=file['changed'])
            for file in sorted(found, key=lambda file: file['changed'], reverse=True)
        ]

    def file(self, member: str, name: str) -> File:
        for file in self._box(member).files:
            if file['name'] == name:
                return file
        raise RefusedError(f'There is no file {name} in your files.')

    def add_file(self, member: str, name: str, text: str) -> File:
        file = File(name=self._free_name(member, name), changed=self.today.isoformat(), text=text)
        self._members.setdefault(member, Box()).files.append(file)
        return file

    def change_file(self, member: str, name: str, text: str) -> File:
        file = self.file(member, name)
        file.update(text=text, changed=self.today.isoformat())
        return file

    def rename_file(self, member: str, name: str, new_name: str) -> File:
        file = self.file(member, name)
        file['name'] = self._free_name(member, new_name)
        return file

    def delete_file(self, member: str, name: str) -> File:
        file = self.file(member, name)
        self._members[member].files.remove(file)
        return file

    def _free_name(self, member: str, name: str) -> str:
        """The name without the spaces around it, when it is one and none of the member's files has it."""
        name = name.strip()
        if not name:
            raise RefusedError('A file needs a name.')
        if any(file['name'] == name for file in self._box(member).files):
            raise RefusedError(f'There is already a file {name}.')
        return name

    # The family's shopping list

    def shopping(self) -> list[Purchase]:
        return self._shopping

    def put_on_the_list(self, member: str, what: str, amount: str) -> Purchase:
        wanted = _slug(what)
        if not wanted:
            raise RefusedError('Say what to buy.')
        for item in self._shopping:
            if not item['bought'] and _slug(item['what']) == wanted:
                raise RefusedError(f'{item["what"]} is already on the list, as {item["id"]}: change its amount.')
        self._purchases += 1
        taken = {item['id'] for item in self._shopping}
        added = Purchase(
            id=f'{wanted}-{self._purchases}' if wanted in taken else wanted,
            what=what.strip(),
            amount=amount,
            by=NAMES.get(member, member),
            bought=False,
        )
        self._shopping.append(added)
        return added

    def change_amount(self, item_id: str, amount: str) -> Purchase:
        item = self._purchase(item_id)
        item['amount'] = amount
        return item

    def mark_bought(self, item_id: str) -> Purchase:
        item = self._purchase(item_id)
        item['bought'] = True
        return item

    def take_off_the_list(self, item_id: str) -> Purchase:
        item = self._purchase(item_id)
        self._shopping.remove(item)
        return item

    def _purchase(self, item_id: str) -> Purchase:
        for item in self._shopping:
            if item['id'] == item_id:
                return item
        raise RefusedError(f'There is no {item_id} on the shopping list.')


SATURDAY = 5


def _parts(contact: Contact) -> tuple[str, ...]:
    return (contact['name'], contact['mail'], contact['phone'], contact['note'])


def _an_address(mail: str) -> None:
    """Refuses a mail address that is given but is not one. None given is fine."""
    if mail and '@' not in mail:
        raise RefusedError(f'{mail} is not a mail address.')


def _newest_first(mails: list[Mail]) -> list[Heading]:
    ordered = sorted(mails, key=lambda mail: (mail['day'], int(mail['id'][1:])), reverse=True)
    return [Heading(id=m['id'], sender=m['sender'], to=m['to'], day=m['day'], subject=m['subject']) for m in ordered]


def _slug(title: str) -> str:
    return '-'.join(re.findall(r'[a-z0-9]+', title.lower().replace("'", '')))


def _at(clock: str) -> datetime:
    return datetime.combine(date.min, time.fromisoformat(clock))


def _said(day: date) -> str:
    """A day as a mail would write it: Thursday 19 November."""
    return f'{day:%A} {day.day} {day:%B}'


def _anns(today: date) -> Box:
    """Ann's mail, calendar, contacts and files, around `today`."""
    monday = today + timedelta(days=7 - today.weekday())

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    def mail(number: int, sender: str, to: str, days_ago: int, subject: str, text: str) -> Mail:
        return Mail(id=f'm{number}', sender=sender, to=to, day=ago(days_ago), subject=subject, text=text)

    def event(days_on: int, start: str, end: str, title: str, place: str) -> Event:
        day = monday + timedelta(days=days_on)
        return Event(id=f'{_slug(title)}-{day}', title=title, day=day.isoformat(), start=start, end=end, place=place)

    inbox = [
        mail(
            1,
            PIETER,
            ANN,
            6,
            'Groceries',
            "Can you pick up bread at Himschoot on your way home? I'll do the rest. Pieter",
        ),
        mail(
            2,
            'Koor Sint-Jacob <info@koor-sintjacob.example>',
            ANN,
            5,
            'Rehearsals move to De Bijloke',
            'Dear singers, from next week our Tuesday rehearsals are at De Bijloke, from 20:00 to 22:00. '
            'Bring your own music.',
        ),
        mail(
            3,
            SCHOOL,
            ANN,
            4,
            'Parent-teacher evening',
            f'Dear parents of Noor, the parent-teacher evening is on {_said(monday + timedelta(days=2))} '
            'from 18:00 to 20:00, in the main hall. Please let us know whether you can come.',
        ),
        mail(
            4,
            'Tandartsenpraktijk Vermeulen <afspraken@tandarts-vermeulen.example>',
            ANN,
            3,
            'Reminder: your appointment',
            f'Dear Ann, this is a reminder of your appointment on {_said(monday + timedelta(days=3))} at 14:30, '
            'Kortrijksesteenweg 112. Call us on 09 222 33 44 if you cannot come.',
        ),
        mail(
            5,
            'Stad Gent <nieuwsbrief@stad.gent.example>',
            ANN,
            2,
            "What's on in Gent this month",
            'Free guided walks through the Patershol every Saturday at 14:00. '
            'The Bijloke library is open late on Thursdays.',
        ),
        mail(
            6,
            'bpost <noreply@bpost.example>',
            ANN,
            1,
            'Your parcel is waiting for you',
            'Your parcel 3SDEF987654 is in the parcel locker at Gent-Sint-Pieters station. '
            f'Open the locker with code 4821. It stays there until {_said(today + timedelta(days=5))}.',
        ),
        mail(
            7,
            'Luca Janssens <luca.janssens@mail.example>',
            ANN,
            1,
            'Dinner?',
            'Hi Ann, it has been far too long! Shall we have dinner one evening next week? '
            'Any evening works for me, you pick. Luca',
        ),
        mail(
            10,
            'Leen Wouters <leen.wouters@sint-barbara.example>',
            ANN,
            2,
            'Trip to Ieper: new date',
            f'Dear parents of 3B, the bus company cannot drive on {_said(monday + timedelta(days=11))}, '
            f'so our trip to Ieper moves to {_said(monday + timedelta(days=10))}. The times stay the same: '
            'the bus leaves the school at 08:00 and is back at 17:30. '
            'The school site still shows the old date until next week. Kind regards, Leen Wouters, class teacher of 3B',
        ),
        mail(
            11,
            'Luca Peeters <luca.peeters@hockey-gentbrugge.example>',
            ANN,
            3,
            'Drivers for Antwerp',
            f'Dear parents of the U16 girls, on {_said(monday + timedelta(days=12))} we play away in Antwerp. '
            'We leave the club at 08:30 and are back around 13:00. I need three parents who can drive. '
            'Can you? Just reply to this mail. Luca Peeters, coach',
        ),
    ]
    sent = [
        mail(8, ANN, PIETER, 6, 'Re: Groceries', 'Will do. Ann'),
        mail(9, ANN, SCHOOL, 4, 'Re: Parent-teacher evening', 'Thank you, Pieter and I will both come. Ann De Smet'),
    ]
    calendar = [
        event(0, '09:00', '10:00', 'Team meeting', 'Office, Kortrijksesteenweg'),
        event(0, '19:30', '20:30', 'Squash with Pieter', 'Squash club Blaarmeersen'),
        event(1, '20:00', '22:00', 'Choir rehearsal', 'De Bijloke'),
        event(2, '18:00', '20:00', 'Parent-teacher evening Noor', 'Sint-Barbaracollege'),
        event(3, '14:30', '15:00', 'Dentist', 'Tandartsenpraktijk Vermeulen'),
        event(4, '19:00', '21:30', "Book club at Rita's", 'Brugse Poort'),
        event(5, '10:00', '12:00', 'Noor: hockey match', 'Hockey club Gentbrugge'),
        event(5, '18:30', '23:00', 'Birthday dinner Aunt Hilde', 'Restaurant Pakhuis'),
        event(6, '19:00', '20:15', 'Yoga', 'Yoga studio Patershol'),
        event(8, '08:00', '09:00', 'Car service', 'Garage De Vos'),
        event(8, '20:00', '22:00', 'Choir rehearsal', 'De Bijloke'),
    ]
    thursday = monday + timedelta(days=3)
    holiday = _HOLIDAYS.get((thursday.month, thursday.day))
    if holiday:
        # A holiday Thursday is for the family, and the squash club is shut for it: Monday is the free evening.
        calendar = [event for event in calendar if event['title'] != 'Squash with Pieter']
        calendar.append(event(3, '18:00', '23:00', f'{holiday} with the family', 'At home'))
    contacts = [
        Contact(id=_slug(name), name=name, mail=address, phone=phone, note=note)
        for name, address, phone, note in (
            ('Pieter Claes', 'pieter.claes@mail.example', '0475 11 22 33', 'My husband'),
            (
                'Noor Claes',
                'noor.claes@mail.example',
                '0476 22 33 44',
                'Our daughter, in 3B at Sint-Barbaracollege',
            ),
            ('Luca Janssens', 'luca.janssens@mail.example', '0477 33 44 55', 'Friend from university'),
            (
                'Luca Peeters',
                'luca.peeters@hockey-gentbrugge.example',
                '0478 44 55 66',
                "Coach of Noor's hockey team, the U16 girls",
            ),
            ('Rita Verhoeven', 'rita.verhoeven@mail.example', '0479 55 66 77', 'Book club'),
            ('Hilde De Smet', 'hilde.desmet@mail.example', '09 233 44 55', 'Aunt Hilde'),
            ('Jeanne Claes', 'jeanne.claes@mail.example', '09 244 55 66', "Pieter's mother, Noor's grandmother"),
            (
                'Tandartsenpraktijk Vermeulen',
                'afspraken@tandarts-vermeulen.example',
                '09 222 33 44',
                'Dentist, Kortrijksesteenweg 112',
            ),
            ('Sint-Barbaracollege', 'secretariaat@sint-barbara.example', '09 225 66 77', "Noor's school"),
        )
    ]
    return Box(inbox=inbox, sent=sent, calendar=calendar, contacts=contacts, files=_anns_files(today))


def _anns_files(today: date) -> list[File]:
    """Ann's files, around `today`. The guest list called "final" is the older one, without the cousins."""
    monday = today + timedelta(days=7 - today.weekday())

    def file(name: str, days_ago: int, *lines: str) -> File:
        return File(name=name, changed=(today - timedelta(days=days_ago)).isoformat(), text='\n'.join(lines))

    dinner = f"Aunt Hilde's birthday dinner, Restaurant Pakhuis, {_said(monday + timedelta(days=5))} at 18:30"
    guests = (
        'Hilde and Paul: 2',
        'Ann, Pieter and Noor: 3',
        'Jeanne: 1',
        'Bart: 1',
        'Jan, Els and the children: 5',
        "Hilde's choir: 12",
        'The neighbours: 9',
    )
    return [
        file(
            'Recipes/stoofvlees.txt',
            240,
            "Jeanne's stoofvlees, for 6",
            '1.5 kg stewing beef',
            '4 onions',
            '2 bottles of dark beer',
            '2 spoons of mustard',
            '4 sprigs of thyme',
            'Brown the beef and the onions, add the rest and let it simmer for three hours.',
        ),
        file(
            'Car/insurance.txt',
            70,
            'Car insurance, Verzekeringen Leie',
            'Policy number: KV77312',
            'Pays for the other car, theft and broken windows. Damage: call 09 266 77 88, day and night.',
        ),
        file('Hilde birthday/guest list final.txt', 16, dinner, *guests, 'Total: 33'),
        file(
            'House/boiler service.txt',
            5,
            'Letter from Verwarming Maes',
            f'Dear customer, our technician comes to service your boiler on {_said(monday + timedelta(days=1))} '
            'between 09:00 and 11:00. Please make sure someone is at home.',
        ),
        file(
            'Hilde birthday/guest list.txt',
            2,
            dinner,
            *guests,
            'The cousins from Leuven: 3',
            'Total: 36',
            'The cousins can come after all. The restaurant wants to know the number of guests: '
            'reserveren@pakhuis.example',
        ),
    ]


def _the_shopping_list() -> list[Purchase]:
    """The family's shopping list. The butter was bought, and still stands on it."""
    return [
        Purchase(id=_slug(what), what=what, amount=amount, by=NAMES[member], bought=bought)
        for what, amount, member, bought in (
            ('Milk', '2 l', 'pieter', False),
            ('Eggs', '6', 'ann', False),
            ('Butter', '250 g', 'ann', True),
            ('Onions', '1 kg', 'pieter', False),
            ('Coffee', '2 packs', 'pieter', False),
            ('Cereal', '', 'noor', False),
        )
    ]


def _noors_school(today: date) -> School:
    """Noor's school site, around `today`: the trip still on its old day, Friday of the week after next."""
    monday = today + timedelta(days=7 - today.weekday())

    def on(days_on: int) -> str:
        return (monday + timedelta(days=days_on)).isoformat()

    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    news = [
        News(
            id='n1',
            day=ago(9),
            title='Class trip to Ieper',
            text=f'On {_said(monday + timedelta(days=11))} class 3B goes to Ieper, to the In Flanders Fields Museum. '
            'The bus leaves the school at 08:00 and is back at 17:30. Bring a packed lunch.',
        ),
        News(
            id='n2',
            day=ago(6),
            title='Teacher training day',
            text=f'On {_said(monday + timedelta(days=4))} there is no school: the teachers have a training day.',
        ),
        News(
            id='n3',
            day=ago(1),
            title='School concert',
            text=f'Our pupils sing and play in the main hall on {_said(monday + timedelta(days=9))} at 19:00. '
            'Everyone is welcome.',
        ),
    ]
    agenda = [
        Item(id='latin-test', day=on(1), kind='test', subject='Latin', what='Test on the third declension'),
        Item(
            id='maths-homework',
            day=on(2),
            kind='homework',
            subject='Maths',
            what='Exercises 4 to 12 on page 87',
            done=False,
        ),
        Item(
            id='french-homework',
            day=on(3),
            kind='homework',
            subject='French',
            what='Learn the words of chapter 5',
            done=False,
        ),
        Item(id='training-day', day=on(4), kind='day off', subject='No school', what='Teacher training day'),
        Item(id='biology-test', day=on(9), kind='test', subject='Biology', what='Test on the cell'),
        Item(
            id='trip-to-ieper',
            day=on(11),
            kind='trip',
            subject='Class trip to Ieper',
            what='In Flanders Fields Museum. Bus at 08:00, back at 17:30.',
        ),
    ]
    return School(news=news, agenda=agenda)
