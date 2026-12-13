"""The owner's command for adding a family member.

    python -m marcel_agent.members add "Cas"
    python -m marcel_agent.members add "Dee de Vos" --role parent --daily-budget 3.50 --id dee

It asks for the member's connections token without showing it, and prints a link that pairs
their phone. The link works once and for 24 hours. Nobody edits `family.json` by hand.
"""

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation

from marcel_agent.config import Settings
from marcel_agent.family import FamilyFile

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


def main(argv: Sequence[str] | None = None, *, ask: Callable[[str], str] = getpass.getpass) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action')
    parser.add_argument('name')
    parser.add_argument('--role', choices=['owner', 'parent', 'member'])
    parser.add_argument('--daily-budget', type=_amount)
    parser.add_argument('--id')
    wanted = parser.parse_args(argv)
    if wanted.action != 'add':
        parser.error(f"cannot {wanted.action!r}: the one thing this command does is 'add'")

    settings = Settings()
    if not settings.public_url.startswith(('https://', 'http://')):
        sys.exit('Set MARCEL_PUBLIC_URL to the address phones reach Marcel at, for example https://marcel.example.org')
    connections_token = ask(f'Connections token for {wanted.name} (what you type stays hidden): ').strip()
    if not connections_token:
        sys.exit('Not added: a member needs a connections token')

    family = FamilyFile(settings.data_dir / 'family.json')
    try:
        code = family.add(
            name=wanted.name,
            role=wanted.role,
            daily_budget_usd=wanted.daily_budget,
            member_id=wanted.id,
            connections_token=connections_token,
        )
    except ValueError as problem:
        sys.exit(f'Not added: {problem}')
    added = family.members()[-1]

    # Printing is the point here: this is what the owner reads and passes on.
    print(f'Added {added.name} as {_AS[added.role]}.')  # noqa: T201
    print('Pairing link for their phone. It works once, and for 24 hours:')  # noqa: T201
    print(f'  {pairing_link(settings.public_url, code)}')  # noqa: T201
    print('Open the Marcel app on that phone and scan or paste it.')  # noqa: T201


# Not covered: this line only runs when the file is started as a program, and the tests call main().
if __name__ == '__main__':  # pragma: no cover
    main()
