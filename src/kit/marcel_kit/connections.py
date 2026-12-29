"""A member's connection to one connector: whether it is on, the sign-in a tool is handed, and its lists.

The one place that decides it, for the tools (answers.py) and for the app's screens (screens.py):

- `owner-only`: the connector is for the owner, and the caller is not.
- `not-for-children`: the caller's role is `child`, and the connector is for adults, or for children
  with a parent's permission (asking a parent is not built yet).
- `on`: the connector needs no sign-in (and, if it has lists, one has an entry), or every field of its
  form is kept.
- `stopped`: the member's sign-in stopped working; when and why are kept with it.
- `waiting-for-owner`: a setting for the whole family is not given yet, and only the owner gives it.
- `off`: the member can switch it on by signing in, or by adding an entry to a list. An OAuth
  sign-in is always off, for now.

A list holds the member's own entries: no one else sees or changes them. A new entry is kept once
the list's check accepts it.
"""

import logging
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import cast

from marcel_kit.caller import Caller
from marcel_kit.declare import Connector
from marcel_kit.kept import Folder, Keep, KeyChangedError
from marcel_kit.signins import Entries, Entry, Field, Form, SignIn, run_declared
from marcel_kit.words import Words, in_both

_log = logging.getLogger('marcel_kit')

KEY_CHANGED = Words(
    en="cannot read its kept sign-ins: the service's key changed. "
    'The owner needs to set it back, or everyone signs in again.',
    nl='kan de bewaarde inloggegevens niet lezen: de sleutel van de dienst is veranderd. '
    'De eigenaar moet de oude terugzetten, of iedereen logt opnieuw in.',
)
"""Said after the connection's or the service's name. Never the file's path: the AI and the app read it."""


def key_changed(error: KeyChangedError) -> None:
    """Write down, on the server alone, which kept file could not be opened and why."""
    _log.error(str(error))


class NotAccepted(Exception):  # noqa: N818 -- it reads as the answer: not accepted
    """A request from the app that cannot be done. `status` is the web answer's code, `said` why not,
    for the member, in each language."""

    def __init__(self, status: int, said: Words) -> None:
        super().__init__(str(said))
        self.status = status
        self.said = said


@dataclass(frozen=True)
class Look:
    """A member's connection to one connector, as it stands now."""

    state: str
    stopped: dict[str, str] | None = None
    values: dict[str, str] = field(default_factory=dict, repr=False)
    lists: dict[str, tuple[Entry, ...]] = field(default_factory=dict, repr=False)

    @property
    def sign_in(self) -> SignIn:
        """What a tool, or the connector's client, is handed."""
        return SignIn(self.values, self.lists)


def look(connector: Connector, caller: Caller, keep: Keep | None) -> Look:
    barred = _barred(connector.for_, caller.role)
    if barred is not None:
        return Look(barred)
    lists = _lists(connector, caller, _kept(keep))
    form = connector.sign_in
    if form is None:
        return Look('on' if not lists or any(lists.values()) else 'off', lists=lists)
    if not isinstance(form, Form):
        return Look('off')
    seen = _form_look(connector.id, form, caller, _kept(keep))
    return Look(seen.state, seen.stopped, seen.values, lists)


def _form_look(connection: str, form: Form, caller: Caller, kept: Keep) -> Look:
    own = kept.entry(caller.member, connection)
    if 'stopped' in own:
        return Look('stopped', stopped=own['stopped'])
    values = {**kept.entry(None, connection).get('values', {}), **own.get('values', {})}
    missing = {entry.per for entry in form.fields if entry.name not in values}
    if not missing:
        return Look('on', values=values)
    if 'family' in missing and caller.role != 'owner':
        return Look('waiting-for-owner')
    return Look('off')


def _lists(connector: Connector, caller: Caller, kept: Keep) -> dict[str, tuple[Entry, ...]]:
    """Each list's entries, the member's own, in the order they were added."""
    return {
        listed.id: tuple(
            Entry(entry['id'], entry['name'], entry['value'])
            for entry in kept.entries(caller.member, connector.id, listed.id)
        )
        for listed in connector.lists
    }


def meet(caller: Caller, keep: Keep | None) -> None:
    """Write down that the service met this member, with their role, so the connectors' tasks can run for them."""
    if keep is not None:
        keep.meet(caller)


def folder(connector: Connector, caller: Caller | None, keep: Keep | None) -> Folder:
    """The connector's data folder: the member's own on a connector a member connects, the family's otherwise."""
    whose = caller.member if connector.per_member and caller is not None else None
    found = _kept(keep).folder_of(whose, connector.id)
    found.path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return found


def _barred(audience: str, role: str) -> str | None:
    if audience == 'owner' and role != 'owner':
        return 'owner-only'
    if role == 'child' and audience in ('adults', 'children-with-permission'):
        return 'not-for-children'
    return None


def fields_for(form: Form, caller: Caller) -> list[Field]:
    """The fields this caller fills in: their own, and the family's when they are the owner."""
    return [entry for entry in form.fields if entry.per == 'member' or caller.role == 'owner']


def sentence(connector: Connector, caller: Caller, seen: Look) -> Words:
    """Why a connection that is not on cannot be used, in a sentence the AI can pass on: it reads the English."""
    who, name = caller.member, connector.name
    if seen.state == 'stopped':
        stopped = seen.stopped or {}
        return in_both(
            "{who}'s sign-in to {name} stopped working on {day}: {reason}. They can sign in again in the Marcel app.",
            'Het inloggen van {who} bij {name} werkt niet meer sinds {day}: {reason}. '
            'Opnieuw inloggen kan in de Marcel-app.',
            who=who,
            name=name,
            day=stopped['at'][:10],
            reason=stopped['reason'],
        )
    english, dutch = _WHY_NOT_ON.get(seen.state, _NOT_CONNECTED_YET)
    return in_both(english, dutch, who=who, name=name)


_NOT_CONNECTED_YET = (
    '{who} has not connected {name} yet. They can switch it on in the Marcel app.',
    '{who} heeft {name} nog niet verbonden. Aanzetten kan in de Marcel-app.',
)
_WHY_NOT_ON = {
    'owner-only': ('{name} is for the owner only.', '{name} is alleen voor de eigenaar.'),
    'not-for-children': ('{name} is not for children.', '{name} is niet voor kinderen.'),
    'waiting-for-owner': (
        '{name} is not set up for the family yet. The owner switches it on first.',
        '{name} is nog niet ingesteld voor het gezin. De eigenaar zet het eerst aan.',
    ),
}


async def sign_in(connector: Connector, caller: Caller, keep: Keep | None, given: object) -> None:
    """Keep the values the member gave, once the form's check (if any) accepts them.

    Raises NotAccepted when they cannot be taken, and SignInRefused (from the check) when the
    outside refuses them. Nothing is kept in either case.
    """
    form = _form_to_fill(connector, caller, keep)
    fields = {entry.name: entry.per for entry in fields_for(form, caller)}
    values = _fitting(connector, fields, given)
    kept = _kept(keep)
    family = {name: value for name, value in values.items() if fields[name] == 'family'}
    family_values = kept.entry(None, connector.id).get('values', {})
    await connector.check(SignIn({**family_values, **values}, _lists(connector, caller, kept)))
    if family:
        kept.put(None, connector.id, family)
    kept.put(caller.member, connector.id, {name: value for name, value in values.items() if name not in family})


def _fitting(connector: Connector, fields: Mapping[str, str], given: object) -> dict[str, str]:
    """The values given, if they are text for exactly the fields this member fills in."""
    if not isinstance(given, dict) or not all(isinstance(value, str) for value in given.values()):
        raise NotAccepted(400, _NO_VALUES)
    if set(given) != set(fields):
        exactly = in_both(
            '{name} takes exactly these fields: {fields}',
            '{name} vraagt precies deze velden: {fields}',
            name=connector.name,
            fields=', '.join(sorted(fields)),
        )
        raise NotAccepted(400, exactly)
    return given


_NO_VALUES = Words(
    en='values must be an object of field names and text', nl='values moet een object met veldnamen en tekst zijn'
)


def _form_to_fill(connector: Connector, caller: Caller, keep: Keep | None) -> Form:
    """The connector's form, if this member may sign in to it with one."""
    _may_have(connector, caller, keep)
    if not isinstance(connector.sign_in, Form):
        english, dutch = _NO_SIGN_IN if connector.sign_in is None else _NO_OAUTH
        raise NotAccepted(400, in_both(english, dutch, name=connector.name))
    return connector.sign_in


def _may_have(connector: Connector, caller: Caller, keep: Keep | None) -> None:
    """Refuse a member the connector is not for."""
    seen = look(connector, caller, keep)
    if seen.state in ('owner-only', 'not-for-children'):
        raise NotAccepted(403, sentence(connector, caller, seen))


_NO_SIGN_IN = ('{name} needs no sign-in', 'Bij {name} hoef je niet in te loggen')
_NO_OAUTH = (
    '{name} signs in with OAuth, which is not built yet',
    'Inloggen bij {name} gaat met OAuth, en dat is nog niet gebouwd',
)


async def switch_off(connector: Connector, caller: Caller, keep: Keep | None, forget: bool) -> None:
    """Remove the member's sign-in and entries (the owner's, the family's settings too). Then tell the connection."""
    form = connector.sign_in
    if not isinstance(form, Form) and not connector.lists:
        return
    kept = _kept(keep)
    kept.remove(caller.member, connector.id)
    if caller.role == 'owner':
        kept.remove(None, connector.id)
    if isinstance(form, Form) and form.switched_off is not None:
        await run_declared(form.switched_off, caller, forget)


MAX_NAME = 60
_NO_NAME = in_both(
    'name must be text of 1 to {most} characters on one line',
    'De naam moet tekst van 1 tot {most} tekens op één regel zijn',
    most=MAX_NAME,
)
_NO_VALUE = Words(en='value must be text, not empty', nl='De waarde moet tekst zijn, en niet leeg')


async def add_entry(
    connector: Connector, caller: Caller, keep: Keep | None, list_id: str, given: Mapping[str, object]
) -> None:
    """Keep a new entry, {"name", "value"}, in one of the member's lists, once the list's check (if any) accepts it.

    Raises NotAccepted when it cannot be taken, and SignInRefused (from the check) when the
    outside refuses it. Nothing is kept in either case.
    """
    listed = _list_to_change(connector, caller, keep, list_id)
    name, value = _name(given.get('name')), given.get('value')
    if not isinstance(value, str) or not value:
        raise NotAccepted(400, _NO_VALUE)
    kept = _kept(keep)
    _not_named(listed, kept.entries(caller.member, connector.id, listed.id), name, but=None)
    entry = Entry(secrets.token_hex(6), name, value)
    if listed.check is not None:
        await run_declared(listed.check, entry)
    # The check may wait on the outside, while other requests change the list: read it again.
    entries = kept.entries(caller.member, connector.id, listed.id)
    _not_named(listed, entries, name, but=None)
    new = {'id': entry.id, 'name': name, 'value': value}
    kept.put_entries(caller.member, connector.id, listed.id, [*entries, new])


def rename_entry(
    connector: Connector, caller: Caller, keep: Keep | None, list_id: str, entry_id: str, given: object
) -> None:
    """Give one of the member's entries a new name, `given`. Its value stays, so it is not checked again."""
    listed = _list_to_change(connector, caller, keep, list_id)
    name = _name(given)
    entries = _found(connector, caller, _kept(keep), listed, entry_id)
    _not_named(listed, entries, name, but=entry_id)
    renamed = [{**entry, 'name': name} if entry['id'] == entry_id else entry for entry in entries]
    _kept(keep).put_entries(caller.member, connector.id, listed.id, renamed)


def remove_entry(connector: Connector, caller: Caller, keep: Keep | None, list_id: str, entry_id: str) -> None:
    listed = _list_to_change(connector, caller, keep, list_id)
    entries = _found(connector, caller, _kept(keep), listed, entry_id)
    left = [entry for entry in entries if entry['id'] != entry_id]
    _kept(keep).put_entries(caller.member, connector.id, listed.id, left)


def _list_to_change(connector: Connector, caller: Caller, keep: Keep | None, list_id: str) -> Entries:
    """The connector's list, if this member may have the connector."""
    _may_have(connector, caller, keep)
    listed = next((listed for listed in connector.lists if listed.id == list_id), None)
    if listed is None:
        none = in_both(
            '{name} has no list {list_id!r}',
            '{name} heeft geen lijst {list_id!r}',
            name=connector.name,
            list_id=list_id,
        )
        raise NotAccepted(404, none)
    return listed


def _name(given: object) -> str:
    if not isinstance(given, str) or not given.strip() or len(given) > MAX_NAME or not given.isprintable():
        raise NotAccepted(400, _NO_NAME)
    return given


def _found(connector: Connector, caller: Caller, kept: Keep, listed: Entries, entry_id: str) -> list[dict[str, str]]:
    """The member's entries, if the entry is one of them."""
    entries = kept.entries(caller.member, connector.id, listed.id)
    if not any(entry['id'] == entry_id for entry in entries):
        none = in_both(
            '{label} has no entry {entry!r}',
            '{label} heeft niets met het id {entry!r}',
            label=listed.label,
            entry=entry_id,
        )
        raise NotAccepted(404, none)
    return entries


def _not_named(listed: Entries, entries: list[dict[str, str]], name: str, but: str | None) -> None:
    if any(entry['name'] == name and entry['id'] != but for entry in entries):
        taken = in_both(
            '{label} already has an entry named {name!r}',
            '{label} heeft al iets met de naam {name!r}',
            label=listed.label,
            name=name,
        )
        raise NotAccepted(400, taken)


def stop(connector: Connector, caller: Caller, keep: Keep | None, reason: str, *, given: Mapping[str, str]) -> None:
    """Mark the member's sign-in as stopped, but only if it is still on, with the values the failing call was given.

    A sign-in given since that call began is not stopped by its failure. A member who switched the
    connection off has nothing to stop, and nothing is written for them.
    """
    seen = look(connector, caller, keep)
    if seen.state == 'on' and seen.values == dict(given):
        _kept(keep).stop(caller.member, connector.id, reason)


def _kept(keep: Keep | None) -> Keep:
    """The keep, for a connector with a form: a service with a form sign-in does not start without one (Service.app)."""
    # Only tells the type checker what Service.app already made sure of; it does nothing when run. KIT-4.
    return cast(Keep, keep)  # pragma: no mutate
