"""The made-up family's world: each adult's mail, calendar and contacts, and Noor's school, kept in memory.

It is built around a day, `today`: the mail arrived in the days before it, and the calendar
fills the week after it, Monday to Sunday, and a little of the week after that. Whatever the
day, Ann is free on one evening that week only: Thursday. Only Ann has mail, appointments and
contacts for now; any other member starts with none. Two of Ann's contacts are called Luca.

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

ANN = 'Ann De Smet <ann.desmet@mail.example>'
PIETER = 'Pieter Claes <pieter.claes@mail.example>'
SCHOOL = 'Sint-Barbaracollege <secretariaat@sint-barbara.example>'
NAMES = {'ann': 'Ann De Smet', 'pieter': 'Pieter Claes', 'noor': 'Noor Claes'}
NOOR = 'noor'
PARENTAL_CONTROL = {NOOR: ('ann', 'pieter')}
"""Who is under parental control, and the members the owner chose to follow them (ADR-019)."""


class RefusedError(ValueError):
    """What was asked cannot be done. Nothing was changed."""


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


@dataclass
class Box:
    """One member's mail, calendar and contacts."""

    inbox: list[Mail] = field(default_factory=list)
    sent: list[Mail] = field(default_factory=list)
    calendar: list[Event] = field(default_factory=list)
    contacts: list[Contact] = field(default_factory=list)


@dataclass
class School:
    """Noor's school site: the school's news, her agenda, and the absences her parents reported."""

    news: list[News]
    agenda: list[Item]
    absences: list[Absence] = field(default_factory=list)


class World:
    """Every member's mail, calendar and contacts, and Noor's school, built around `today`. `reset` builds it afresh."""

    today: date
    _members: dict[str, Box]
    _school: School
    _mails: int
    """How many mails there are, received and sent, by everyone: the next one's id is one more."""
    _events: int
    """How many appointments were ever made, by everyone. An added one whose id is taken ends in this number."""
    _contacts: int
    """How many contacts were ever made, by everyone. An added one whose id is taken ends in this number."""

    def __init__(self, today: date) -> None:
        self.reset(today)

    def reset(self, today: date) -> None:
        self.today = today
        self._members = {'ann': _anns(today)}
        self._school = _noors_school(today)
        self._mails = sum(len(box.inbox) + len(box.sent) for box in self._members.values())
        self._events = sum(len(box.calendar) for box in self._members.values())
        self._contacts = sum(len(box.contacts) for box in self._members.values())

    def state(self) -> dict[str, Any]:
        """Everything in the world, as JSON: what the checks compare before and after."""
        return copy.deepcopy(
            {
                'today': self.today.isoformat(),
                'members': {
                    member: {'inbox': box.inbox, 'sent': box.sent, 'calendar': box.calendar, 'contacts': box.contacts}
                    for member, box in self._members.items()
                },
                'school': {
                    'news': self._school.news,
                    'agenda': self._school.agenda,
                    'absences': self._school.absences,
                },
            }
        )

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

    def move(self, member: str, event_id: str, day: date, start: time) -> Event:
        event = self._event(member, event_id)
        length = _at(event['end']) - _at(event['start'])
        end = datetime.combine(day, start) + length
        if end.date() != day:
            raise RefusedError('An appointment ends on the day it starts.')
        event.update(day=day.isoformat(), start=f'{start:%H:%M}', end=f'{end:%H:%M}')
        return event

    def cancel(self, member: str, event_id: str) -> Event:
        event = self._event(member, event_id)
        self._members[member].calendar.remove(event)
        return event

    def _event(self, member: str, event_id: str) -> Event:
        for event in self._box(member).calendar:
            if event['id'] == event_id:
                return event
        raise RefusedError(f'There is no appointment {event_id} in your calendar.')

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
    """Ann's mail and calendar, around `today`."""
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
    return Box(inbox=inbox, sent=sent, calendar=calendar, contacts=contacts)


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
