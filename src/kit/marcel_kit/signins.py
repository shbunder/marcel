"""What a member signs in to a connector with, and what a tool is handed of it.

A connector declares its sign-in: nothing (left out), a `Form` the app shows and sends past the AI,
or `OAuth` (declared only, for now: the sign-in flow comes later). Each form field says whether
it is the member's own or one setting for the whole family, which the owner gives.

A connector may also declare lists (`Entries`): settings a member changes after connecting, each
entry a name and a value, such as the calendars they subscribe to by link. A member's entries are
their own: no one else sees or changes them.

A tool that takes a parameter typed `SignIn` is handed the calling member's values (and the
family's) and the entries of each list, as kept by the service. The AI never sees that
parameter. A tool, or a check, raises `SignInRefused` when the outside does not accept the values.
"""

import inspect
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import anyio.to_thread

from marcel_kit.caller import Caller
from marcel_kit.words import Words


class SignInRefused(Exception):  # noqa: N818 -- it reads as what happened: the sign-in was refused
    """The outside did not accept the sign-in. The message is the reason, in plain words, for the member."""


class TaskFailed(Exception):  # noqa: N818 -- it reads as what happened: the task failed
    """A connector's task could not do its work. The message says why, in plain words: /health shows it."""


@dataclass(frozen=True)
class Entry:
    """One entry of a member's list: its id, the name the member gave it, and its value (never in a repr)."""

    id: str
    name: str
    value: str = field(repr=False)


@dataclass(frozen=True)
class SignIn:
    """The calling member's sign-in values, read like a mapping: `sign_in['password']`. Never shown in a repr."""

    values: Mapping[str, str] = field(repr=False)
    lists: Mapping[str, Sequence[Entry]] = field(default_factory=dict, repr=False)

    def __getitem__(self, name: str) -> str:
        return self.values[name]

    def entries(self, list_id: str) -> Sequence[Entry]:
        """The member's entries in one of the connector's lists, in the order they were added."""
        return self.lists[list_id]


@dataclass(frozen=True)
class Field:
    """One field of a form. `link`: a page on how to get one. `per`: the member's own, or one for the family.

    `example`: greyed text the empty field shows, such as "name@icloud.com". Never on a secret field.
    `label`, `help` and `example` may be `Words(en='...', nl='...')`, one text for each language.
    """

    name: str
    label: str | Words
    help: str | Words
    link: str | None = None
    secret: bool = False
    per: Literal['member', 'family'] = 'member'
    example: str | Words | None = None


Check = Callable[[Any], Awaitable[None] | None]
"""Handed the member's `SignIn`, or the connector's client built from it when that is what it asks for."""
SwitchedOff = Callable[[Caller, bool], Awaitable[None] | None]


@dataclass(frozen=True)
class Form:
    """A sign-in with fields the member fills in, in the app.

    `check` is called with the values before they are kept (or with the connector's client, built
    from them, if it asks for it by its type), and raises `SignInRefused` with the reason to
    refuse them. A plain (not async) check runs in a worker thread. `switched_off` is called with
    the member and whether to forget what was learned from the connection, after the member
    switches it off; a plain one runs in a worker thread too.
    """

    fields: Sequence[Field]
    check: Check | None = None
    switched_off: SwitchedOff | None = None


EntryCheck = Callable[[Entry], Awaitable[None] | None]


@dataclass(frozen=True)
class Entries:
    """A list of named entries the member keeps for a connector, beside its sign-in or instead of one.

    `value`: the label of an entry's value, such as "Link"; `value_help`, `example` and `link`
    say more about it, as for a form's field. `secret`: kept encrypted and never sent back, so
    it takes no example. `check` is called with each new entry before it is kept, and raises
    `SignInRefused` with the reason to refuse it. A plain (not async) check runs in a worker
    thread. A renamed entry is not checked again: its value did not change. `label`, `help`, `value`,
    `value_help` and `example` may be `Words(en='...', nl='...')`, one text for each language.
    """

    id: str
    label: str | Words
    help: str | Words
    value: str | Words
    value_help: str | Words | None = None
    example: str | Words | None = None
    link: str | None = None
    secret: bool = False
    check: EntryCheck | None = None


async def run_declared(function: Callable[..., Awaitable[None] | None], *given: Any) -> None:
    """Run a form's or a list's check, or a form's `switched_off`, on what it is given. What it raises is passed on.

    It is called in a worker thread, like a plain tool: a plain function may wait on the outside, and
    must not hold up the other members' calls. What an async one hands back is waited for here, on
    the service's own loop. A plain function cannot start a task on that loop itself: make it async.
    """
    waiting = await anyio.to_thread.run_sync(function, *given)
    if inspect.isawaitable(waiting):
        await waiting


@dataclass(frozen=True)
class OAuth:
    """A sign-in on the outside service's own page. Declared only, for now: its tools say "not connected"."""

    authorize_url: str
    token_url: str
    scopes: Sequence[str] = ()
