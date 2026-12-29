"""The owner's command for the family: add a member, list them, pair one more phone, give a new link, remove one.

    python -m marcel_agent.members add "Cas"
    python -m marcel_agent.members add "Dee de Vos" --role parent --daily-budget 3.50 --id dee
    python -m marcel_agent.members list
    python -m marcel_agent.members add "Cas" --assistant-name Juno --tone warm
    python -m marcel_agent.members change cas --role parent --daily-budget 4.50   (or --no-daily-limit)
    python -m marcel_agent.members change cas --assistant-name Juno --tone playful
    python -m marcel_agent.members change cas --web off      Marcel does not use the web for Cas (or: on)
    python -m marcel_agent.members another-phone cas      a pairing link for one more phone; the others stay on
    python -m marcel_agent.members relink cas      a new pairing link; every phone of theirs is cut off
    python -m marcel_agent.members relink cas --phone 2      only their phone 2 is cut off (list shows the numbers)
    python -m marcel_agent.members remove cas
    python -m marcel_agent.members add "Cas" --same-person      Cas, who was removed, comes back

Each member's assistant has its own name (1 to 30 characters, Marcel unless given) and tone
(plain, warm or playful; plain unless given).

Adding prints a link that pairs their phone, in a terminal also as a QR code. A link works once and for 24 hours.
A member can have several phones or iPads paired at the same time, each with its own app token (MAR-306).
Nobody edits `family.json` by hand.
"""

import argparse
import os
import shutil
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from qrcode.main import QRCode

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


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action')
    parser.add_argument('who', nargs='?')
    parser.add_argument('--role', choices=['owner', 'parent', 'member'])
    parser.add_argument('--daily-budget', type=_amount)
    parser.add_argument('--no-daily-limit', action='store_true')
    parser.add_argument('--id')
    parser.add_argument('--same-person', action='store_true')
    parser.add_argument('--assistant-name')
    parser.add_argument('--tone', choices=['plain', 'warm', 'playful'])
    parser.add_argument('--web', choices=['on', 'off'])
    parser.add_argument('--phone')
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
        _relink(family, wanted.who, wanted.phone, settings.public_url)
    elif wanted.action == 'another-phone':
        _another_phone(family, wanted.who, settings.public_url)
    else:
        _add(family, wanted, settings.public_url)


def _check(parser: argparse.ArgumentParser, wanted: argparse.Namespace) -> None:
    """Refuse, before anything is changed, a command that does not say enough or says too much."""
    if wanted.action not in ('add', 'change', 'another-phone', 'relink', 'remove'):
        parser.error(f'cannot {wanted.action!r}: use add, list, change, another-phone, relink or remove')
    if wanted.who is None:
        parser.error(f'say who: {wanted.action} <name or id>')
    if wanted.daily_budget is not None and wanted.no_daily_limit:
        parser.error('a daily limit, or no daily limit: not both')
    if wanted.phone is not None and wanted.action != 'relink':
        parser.error('--phone names the one phone relink cuts off; it goes with relink only')
    if wanted.action == 'change' and not _says_what_changes(wanted):
        parser.error('say what changes: --role, --daily-budget, --no-daily-limit, --web, --assistant-name or --tone')


def _says_what_changes(wanted: argparse.Namespace) -> bool:
    # An empty name is a change too: one to refuse, with the reason, not to take for no change.
    given = (wanted.role, wanted.tone, wanted.no_daily_limit, wanted.web)
    return any(given) or wanted.daily_budget is not None or wanted.assistant_name is not None


def _add(family: FamilyFile, wanted: argparse.Namespace, public_url: str) -> None:
    try:
        code = family.add(
            name=wanted.who,
            role=wanted.role,
            daily_budget_usd=wanted.daily_budget,
            member_id=wanted.id,
            assistant=_assistant_wanted(wanted),
            same_person=wanted.same_person,
        )
    except ValueError as problem:
        sys.exit(f'Not added: {problem}')
    added = family.members()[-1]
    if wanted.web == 'off':
        # Before their phone can pair: nobody has the code yet.
        family.switch_web(added.id, on=False)

    # Printing is the point in this file: it is what the owner reads and passes on.
    print(f'Added {added.name} as {_AS[added.role]}.')  # noqa: T201
    print('Pairing link for their phone. It works once, and for 24 hours:')  # noqa: T201
    _hand_over(pairing_link(public_url, code))


def _hand_over(link: str) -> None:
    """The link on its own line to copy and, where the owner's terminal can show one, as a QR code under it."""
    print(f'  {link}')  # noqa: T201
    for line in _code_to_scan(link):
        print(line)  # noqa: T201
    print('Open the Marcel app on that phone and scan or paste it.')  # noqa: T201


# Black on white whatever the terminal's own colours are: not every camera reads a light code on a
# dark background. These two of the 256 colours are the ones a terminal's theme does not change.
_BLACK_ON_WHITE = '\x1b[38;5;16;48;5;231m'
_OWN_COLOURS = '\x1b[0m'
# A character is about twice as high as it is wide, so each one shows two squares, one above the other.
_TWO_SQUARES = {(False, False): ' ', (True, False): '▀', (False, True): '▄', (True, True): '█'}


def _code_to_scan(link: str) -> list[str]:
    """The link as a QR code, in lines to print. No lines when it would not arrive as a code: the
    output goes to a file or another program, or the terminal is too narrow or cannot show it."""
    if not sys.stdout.isatty() or os.environ.get('TERM') == 'dumb' or not _can_show_squares(sys.stdout.encoding):
        return []
    # Drawn here and nowhere else: the link is a key to the family.
    code = QRCode()
    code.add_data(link)
    try:
        # With the empty border a camera needs, four squares on every side.
        squares = code.get_matrix()
    except ValueError:  # a link longer than any QR code can hold
        return []
    size = len(squares)
    if size > shutil.get_terminal_size().columns:
        return []
    # The number of rows is always odd, so the last line has only an upper half.
    squares.append([False] * size)
    return [
        _BLACK_ON_WHITE
        + ''.join(_TWO_SQUARES[squares[row][column], squares[row + 1][column]] for column in range(size))
        + _OWN_COLOURS
        for row in range(0, size, 2)
    ]


def _can_show_squares(encoding: str) -> bool:
    try:
        for squares in _TWO_SQUARES.values():
            squares.encode(encoding)
    except UnicodeEncodeError:
        return False
    return True


def _relink(family: FamilyFile, member_id: str, phone: str | None, public_url: str) -> None:
    had = sum(len(member.phones) for member in family.members() if member.id == member_id)
    try:
        code = family.relink(member_id, phone=phone)
    except ValueError as problem:
        sys.exit(f'No new link: {problem}')
    [member] = [member for member in family.members() if member.id == member_id]

    if phone is None:
        print(f"{member.name}'s {'phones are' if had > 1 else 'phone is'} cut off.")  # noqa: T201
    else:
        print(f"{member.name}'s phone {phone} is cut off; {_phones(member)}.")  # noqa: T201
    print('Pairing link for their next phone. It works once, and for 24 hours:')  # noqa: T201
    _hand_over(pairing_link(public_url, code))


def _another_phone(family: FamilyFile, member_id: str, public_url: str) -> None:
    try:
        code = family.another_phone(member_id)
    except ValueError as problem:
        sys.exit(f'No new link: {problem}')
    [member] = [member for member in family.members() if member.id == member_id]

    print(f'One more phone for {member.name}; what is paired stays so ({_phones(member)}).')  # noqa: T201
    print('Pairing link for that phone. It works once, and for 24 hours:')  # noqa: T201
    _hand_over(pairing_link(public_url, code))


def _phones(member: Member) -> str:
    """Which of the member's phones are paired, by the numbers `relink --phone` takes."""
    if not member.phones:
        return 'no phone paired'
    if len(member.phones) == 1:
        return f'phone {member.phones[0].id} paired'
    return f'phones {", ".join(phone.id for phone in member.phones)} paired'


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
        if wanted.web is not None:
            changed = family.switch_web(wanted.who, on=wanted.web == 'on')
    except ValueError as problem:
        sys.exit(f'Not changed: {problem}')
    print(f'{changed.name} is now {_AS[changed.role]}, {_limit(changed)}{_web(changed)}, {_assistant(changed)}.')  # noqa: T201


def _limit(member: Member) -> str:
    return 'no daily limit' if member.daily_budget_usd is None else f'${member.daily_budget_usd} a day'


def _web(member: Member) -> str:
    return '' if member.web else ', web off'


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
        phone = _phones(member)
        if member.pairing is not None:
            phone = 'waiting for their phone' if not member.phones else f'{phone}, waiting for one more'
        may = f'{_limit(member)}{_web(member)}'
        print(f'{member.id}: {member.name}, {member.role}, {may}, {phone}, {_assistant(member)}')  # noqa: T201


# Not covered: this line only runs when the file is started as a program, and the tests call main().
if __name__ == '__main__':  # pragma: no cover
    main()
