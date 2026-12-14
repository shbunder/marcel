"""A member's connection to one group: whether it is on, and the sign-in a tool is handed.

The one place that decides it, for the tools (answers.py) and for the app's screens (screens.py):

- `owner-only`: the group is for the owner, and the caller is not.
- `not-for-children`: the caller's role is `child`, and the group is for adults, or for children
  with a parent's permission (asking a parent is not built yet).
- `on`: the group needs no sign-in, or every field of its form is kept.
- `stopped`: the member's sign-in stopped working; when and why are kept with it.
- `waiting-for-owner`: a setting for the whole family is not given yet, and only the owner gives it.
- `off`: the member can switch it on by signing in. An OAuth sign-in is always off, for now.
"""

import inspect
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from marcel_kit.caller import Caller
from marcel_kit.declare import Group
from marcel_kit.kept import Keep, KeyChangedError
from marcel_kit.signins import Field, Form, SignIn

_log = logging.getLogger('marcel_kit')

KEY_CHANGED = (
    "cannot read its kept sign-ins: the service's key changed. "
    'The owner needs to set it back, or everyone signs in again.'
)
"""Said after the connection's or the service's name. Never the file's path: the AI and the app read it."""


def key_changed(error: KeyChangedError) -> None:
    """Write down, on the server alone, which kept file could not be opened and why."""
    _log.error(str(error))


class NotAccepted(Exception):  # noqa: N818 -- it reads as the answer: not accepted
    """A request from the app that cannot be done. `status` is the web answer's code."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Look:
    """A member's connection to one group, as it stands now."""

    state: str
    stopped: dict[str, str] | None = None
    values: dict[str, str] = field(default_factory=dict, repr=False)


def look(group: Group, caller: Caller, keep: Keep | None) -> Look:
    barred = _barred(group.for_, caller.role)
    if barred is not None:
        return Look(barred)
    form = group.sign_in
    if form is None:
        return Look('on')
    if not isinstance(form, Form):
        return Look('off')
    return _form_look(group.id, form, caller, _kept(keep))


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


def _barred(audience: str, role: str) -> str | None:
    if audience == 'owner' and role != 'owner':
        return 'owner-only'
    if role == 'child' and audience in ('adults', 'children-with-permission'):
        return 'not-for-children'
    return None


def fields_for(form: Form, caller: Caller) -> list[Field]:
    """The fields this caller fills in: their own, and the family's when they are the owner."""
    return [entry for entry in form.fields if entry.per == 'member' or caller.role == 'owner']


def sentence(group: Group, caller: Caller, seen: Look) -> str:
    """Why a connection that is not on cannot be used, in a sentence the AI can pass on."""
    if seen.state == 'stopped':
        stopped = seen.stopped or {}
        return (
            f"{caller.member}'s sign-in to {group.name} stopped working on {stopped['at'][:10]}: "
            f'{stopped["reason"]}. They can sign in again in the Marcel app.'
        )
    return {
        'owner-only': f'{group.name} is for the owner only.',
        'not-for-children': f'{group.name} is not for children.',
        'waiting-for-owner': f'{group.name} is not set up for the family yet. The owner switches it on first.',
    }.get(seen.state, f'{caller.member} has not connected {group.name} yet. They can switch it on in the Marcel app.')


async def sign_in(group: Group, caller: Caller, keep: Keep | None, given: object) -> None:
    """Keep the values the member gave, once the form's check (if any) accepts them.

    Raises NotAccepted when they cannot be taken, and SignInRefused (from the check) when the
    outside refuses them. Nothing is kept in either case.
    """
    form = _form_to_fill(group, caller, keep)
    fields = {entry.name: entry.per for entry in fields_for(form, caller)}
    values = _fitting(group, fields, given)
    kept = _kept(keep)
    family = {name: value for name, value in values.items() if fields[name] == 'family'}
    if form.check is not None:
        await _done(form.check(SignIn({**kept.entry(None, group.id).get('values', {}), **values})))
    if family:
        kept.put(None, group.id, family)
    kept.put(caller.member, group.id, {name: value for name, value in values.items() if name not in family})


def _fitting(group: Group, fields: Mapping[str, str], given: object) -> dict[str, str]:
    """The values given, if they are text for exactly the fields this member fills in."""
    if not isinstance(given, dict) or not all(isinstance(value, str) for value in given.values()):
        raise NotAccepted(400, 'values must be an object of field names and text')
    if set(given) != set(fields):
        raise NotAccepted(400, f'{group.name} takes exactly these fields: {", ".join(sorted(fields))}')
    return given


def _form_to_fill(group: Group, caller: Caller, keep: Keep | None) -> Form:
    """The group's form, if this member may sign in to it with one."""
    seen = look(group, caller, keep)
    if seen.state in ('owner-only', 'not-for-children'):
        raise NotAccepted(403, sentence(group, caller, seen))
    if not isinstance(group.sign_in, Form):
        raise NotAccepted(400, f'{group.name} ' + ('needs no sign-in' if group.sign_in is None else _NO_OAUTH))
    return group.sign_in


_NO_OAUTH = 'signs in with OAuth, which is not built yet'


async def switch_off(group: Group, caller: Caller, keep: Keep | None, forget: bool) -> None:
    """Remove the member's sign-in; the owner's removes the family's settings too. Then tell the connection."""
    form = group.sign_in
    if not isinstance(form, Form):
        return
    kept = _kept(keep)
    kept.remove(caller.member, group.id)
    if caller.role == 'owner':
        kept.remove(None, group.id)
    if form.switched_off is not None:
        await _done(form.switched_off(caller, forget))


def stop(group: Group, caller: Caller, keep: Keep | None, reason: str) -> None:
    _kept(keep).stop(caller.member, group.id, reason)


def _kept(keep: Keep | None) -> Keep:
    """The keep, for a group with a form: a service with a form sign-in does not start without one (Service.app)."""
    # Only tells the type checker what Service.app already made sure of; it does nothing when run. KIT-4.
    return cast(Keep, keep)  # pragma: no mutate


async def _done(result: Any) -> None:
    """A declared function may be plain or async: wait for it if it is async."""
    if inspect.isawaitable(result):
        await result
