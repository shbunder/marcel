"""The owner's command for the family: add a member, list them, give one a new link, remove one.

    python -m marcel_agent.members add "Cas"
    python -m marcel_agent.members add "Dee de Vos" --role parent --daily-budget 3.50 --id dee
    python -m marcel_agent.members list
    python -m marcel_agent.members add "Cas" --assistant-name Juno --tone warm
    python -m marcel_agent.members change cas --role parent --daily-budget 4.50   (or --no-daily-limit)
    python -m marcel_agent.members change cas --assistant-name Juno --tone playful
    python -m marcel_agent.members relink cas      a new pairing link; their old phone is cut off
    python -m marcel_agent.members remove cas

Each member's assistant has its own name (1 to 30 characters, Marcel unless given) and tone
(plain, warm or playful; plain unless given).

Adding asks for the member's connections token without showing it, and prints a link that
pairs their phone. A link works once and for 24 hours. Nobody edits `family.json` by hand.
"""

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation

from marcel_agent.config import Settings
from marcel_agent.family import Assistant, FamilyFile, Member

_AS = {'owner': 'the owner', 'parent': 'a parent', 'member': 'a member'}


def pairing_link(public_url: str, code: str) -> str:
    """What the owner hands to the new member, as a link to paste or a QR code to scan.

    The code comes after the #, the part of a link that is never sent to a server, so it does
    not end up in the access log of whatever sits in front of Marcel.
    """
    return f'{public_url.removesuffix("/")}/pair#{code}'


def _amount(text: str) -> Decimal:
    """A daily limit: an ordinary number of zero or more."""
    try:
        amount = Decimal(text)
    except InvalidOperation:
        amount = None
    if amount is None or not amount.is_finite() or amount < 0:
        raise argparse.ArgumentTypeError(f'{text!r} is not an amount')
    return amount


_NEEDS_THE_ADDRESS = (
    'Set MARCEL_PUBLIC_URL to the address phones reach Marcel at, for example https://marcel.example.org'
)


def main(argv: Sequence[str] | None = None, *, ask: Callable[[str], str] = getpass.getpass) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action')
    parser.add_argument('who', nargs='?')
    parser.add_argument('--role', choices=['owner', 'parent', 'member'])
    parser.add_argument('--daily-budget', type=_amount)
    parser.add_argument('--no-daily-limit', action='store_true')
    parser.add_argument('--id')
    parser.add_argument('--assistant-name')
    parser.add_argument('--tone', choices=['plain', 'warm', 'playful'])
    wanted = parser.parse_args(argv)

    settings = Settings()
    family = FamilyFile(settings.data_dir / 'family.json')
    if wanted.action == 'list':
        _list(family)
        return
    _check(parser, wanted)
    if wanted.action == 'remove':
        _remove(family, wanted.who)
    elif wanted.action == 'change':
        _change(family, wanted)
    # The two that make a pairing link need to know where phones reach Marcel.
    elif not settings.public_url.startswith(('https://', 'http://')):
        sys.exit(_NEEDS_THE_ADDRESS)
    elif wanted.action == 'relink':
        _relink(family, wanted.who, settings.public_url)
    else:
        _add(family, wanted, settings.public_url, ask)


def _check(parser: argparse.ArgumentParser, wanted: argparse.Namespace) -> None:
    """Refuse, before anything is changed, a command that does not say enough or says too much."""
    if wanted.action not in ('add', 'change', 'relink', 'remove'):
        parser.error(f'cannot {wanted.action!r}: use add, list, change, relink or remove')
    if wanted.who is None:
        parser.error(f'say who: {wanted.action} <name or id>')
    if wanted.daily_budget is not None and wanted.no_daily_limit:
        parser.error('a daily limit, or no daily limit: not both')
    if wanted.action == 'change' and not _says_what_changes(wanted):
        parser.error('say what changes: --role, --daily-budget, --no-daily-limit, --assistant-name or --tone')


def _says_what_changes(wanted: argparse.Namespace) -> bool:
    # An empty name is a change too: one to refuse, with the reason, not to take for no change.
    given = (wanted.role, wanted.tone, wanted.no_daily_limit)
    return any(given) or wanted.daily_budget is not None or wanted.assistant_name is not None


def _add(family: FamilyFile, wanted: argparse.Namespace, public_url: str, ask: Callable[[str], str]) -> None:
    connections_token = ask(f'Connections token for {wanted.who} (what you type stays hidden): ').strip()
    if not connections_token:
        sys.exit('Not added: a member needs a connections token')
    try:
        code = family.add(
            name=wanted.who,
            role=wanted.role,
            daily_budget_usd=wanted.daily_budget,
            member_id=wanted.id,
            connections_token=connections_token,
            assistant=_assistant_wanted(wanted),
        )
    except ValueError as problem:
        sys.exit(f'Not added: {problem}')
    added = family.members()[-1]

    # Printing is the point in this file: it is what the owner reads and passes on.
    print(f'Added {added.name} as {_AS[added.role]}.')  # noqa: T201
    print('Pairing link for their phone. It works once, and for 24 hours:')  # noqa: T201
    print(f'  {pairing_link(public_url, code)}')  # noqa: T201
    print('Open the Marcel app on that phone and scan or paste it.')  # noqa: T201


def _relink(family: FamilyFile, member_id: str, public_url: str) -> None:
    try:
        code = family.relink(member_id)
    except ValueError as problem:
        sys.exit(f'No new link: {problem}')
    [member] = [member for member in family.members() if member.id == member_id]

    print(f"{member.name}'s phone is cut off.")  # noqa: T201
    print('Pairing link for their next phone. It works once, and for 24 hours:')  # noqa: T201
    print(f'  {pairing_link(public_url, code)}')  # noqa: T201
    print('Open the Marcel app on that phone and scan or paste it.')  # noqa: T201


def _change(family: FamilyFile, wanted: argparse.Namespace) -> None:
    try:
        changed = family.change(
            wanted.who,
            role=wanted.role,
            daily_budget_usd=wanted.daily_budget,
            no_daily_limit=wanted.no_daily_limit,
            assistant_name=wanted.assistant_name,
            tone=wanted.tone,
        )
    except ValueError as problem:
        sys.exit(f'Not changed: {problem}')
    print(f'{changed.name} is now {_AS[changed.role]}, {_limit(changed)}, {_assistant(changed)}.')  # noqa: T201


def _limit(member: Member) -> str:
    return 'no daily limit' if member.daily_budget_usd is None else f'${member.daily_budget_usd} a day'


def _assistant(member: Member) -> str:
    return f'assistant {member.assistant.name} ({member.assistant.tone})'


def _assistant_wanted(wanted: argparse.Namespace) -> Assistant:
    """The new member's assistant: Marcel, in a plain tone, unless the command says otherwise."""
    default = Assistant()
    name = default.name if wanted.assistant_name is None else wanted.assistant_name
    return Assistant(name, wanted.tone or default.tone)


def _remove(family: FamilyFile, member_id: str) -> None:
    try:
        removed = family.remove(member_id)
    except ValueError as problem:
        sys.exit(f'Not removed: {problem}')

    print(f'Removed {removed.name}. Their phone is cut off.')  # noqa: T201
    print('Their conversation and what Marcel remembers about them are still on the server.')  # noqa: T201


def _list(family: FamilyFile) -> None:
    members = family.members()
    if not members:
        print('Nobody yet. Add the first member: python -m marcel_agent.members add "<name>"')  # noqa: T201
    for member in members:
        phone = 'phone paired' if member.token_sha256 else 'waiting for their phone'
        print(f'{member.id}: {member.name}, {member.role}, {_limit(member)}, {phone}, {_assistant(member)}')  # noqa: T201


# Not covered: this line only runs when the file is started as a program, and the tests call main().
if __name__ == '__main__':  # pragma: no cover
    main()
