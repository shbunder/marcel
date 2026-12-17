"""The made-up family's world: each member's mail and calendar, kept in memory.

It is built around a day, `today`: the mail arrived in the days before it, and the calendar
fills the week after it, Monday to Sunday, and a little of the week after that. Whatever the
day, Ann is free on one evening that week only: Thursday. Only Ann has mail and appointments
for now; any other member starts with none.

A change that cannot be made raises `RefusedError`, with a sentence the AI can pass on, and changes nothing.
"""

import copy
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, TypedDict

ANN = 'Ann De Smet <ann.desmet@mail.example>'
PIETER = 'Pieter Claes <pieter.claes@mail.example>'
SCHOOL = 'Sint-Barbaracollege <secretariaat@sint-barbara.example>'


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


@dataclass
class Box:
    """One member's mail and calendar."""

    inbox: list[Mail] = field(default_factory=list)
    sent: list[Mail] = field(default_factory=list)
    calendar: list[Event] = field(default_factory=list)


class World:
    """Every member's mail and calendar, built around `today`. `reset` builds it afresh."""

    today: date
    _members: dict[str, Box]
    _mails: int
    """How many mails there are, received and sent, by everyone: the next one's id is one more."""
    _events: int
    """How many appointments were ever made, by everyone. An added one whose id is taken ends in this number."""

    def __init__(self, today: date) -> None:
        self.reset(today)

    def reset(self, today: date) -> None:
        self.today = today
        self._members = {'ann': _anns(today)}
        self._mails = sum(len(box.inbox) + len(box.sent) for box in self._members.values())
        self._events = sum(len(box.calendar) for box in self._members.values())

    def state(self) -> dict[str, Any]:
        """Everything in the world, as JSON: what the checks compare before and after."""
        return copy.deepcopy(
            {
                'today': self.today.isoformat(),
                'members': {
                    member: {'inbox': box.inbox, 'sent': box.sent, 'calendar': box.calendar}
                    for member, box in self._members.items()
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
    return Box(inbox=inbox, sent=sent, calendar=calendar)
