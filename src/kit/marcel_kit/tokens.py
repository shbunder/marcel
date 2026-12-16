"""Personal tokens for a member's own Claude Code or Claude Desktop, which send one as a fixed header.

    python -m marcel_kit.tokens new <member> <role>   make one; it is shown this once
    python -m marcel_kit.tokens list                  who has one, with a fingerprint of each
    python -m marcel_kit.tokens remove <member>       take away all of a member's tokens
    python -m marcel_kit.tokens hash                  keep each token in the setting as its hash only

Run it where the service's settings are (in its container: `docker compose exec`). It reads the
tokens there are now from `MARCEL_KIT_PERSONAL_TOKENS` and writes no file: it prints the whole new
setting, which the owner puts in `.env.local` in place of the old line, and then restarts the
service. The setting it prints holds each token's hash, never the token (KIT-5b): the door hashes
what a caller sends and compares that (see caller.py). A setting from before still works as it is.
"""

import argparse
import json
import os
import re
import secrets
import sys
from collections.abc import Mapping

from marcel_kit.caller import HASHED, PERSONAL_TOKENS, Caller, hashed, personal_tokens

ROLES = ('owner', 'parent', 'member', 'child')
ROLE_WIDTH = max(len(role) for role in ROLES) + 2
# A member id as marcel-agent makes one from a name: lower case letters and digits, words joined by a dash.
MEMBER_ID = re.compile(r'[^\W_A-Z]+(?:-[^\W_A-Z]+)*')
TOKEN_BYTES = 32
PUT_IT_IN = 'Put this line in .env.local in place of the one there, then restart the service:'


class RefusedError(Exception):
    """What the owner is told when nothing could be done. The message is the sentence they read."""


def main(argv: list[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    settings = os.environ if environ is None else environ
    try:
        tokens = _tokens(settings.get(PERSONAL_TOKENS))
        sys.stdout.write(_do(arguments, tokens))
    except RefusedError as refused:
        sys.stderr.write(f'{refused}\n')
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='python -m marcel_kit.tokens', description='Personal tokens for Claude')
    commands = parser.add_subparsers(dest='command', required=True)
    new = commands.add_parser('new', help='make a token for a member; it is shown this once')
    new.add_argument('member', help='the member id, as `members list` shows it')
    new.add_argument('role', choices=ROLES)
    commands.add_parser('list', help='who has a token, with a fingerprint of each')
    remove = commands.add_parser('remove', help="take away all of a member's tokens")
    remove.add_argument('member')
    commands.add_parser('hash', help='keep each token in the setting as its hash only, so the file holds none of them')
    return parser


def _tokens(setting: str | None) -> dict[str, Caller]:
    try:
        return personal_tokens(setting)
    except json.JSONDecodeError:
        raise RefusedError(f'{PERSONAL_TOKENS} is not JSON. Put back the line this command printed last.') from None
    except ValueError as unreadable:
        raise RefusedError(str(unreadable)) from None


def _do(arguments: argparse.Namespace, tokens: dict[str, Caller]) -> str:
    if arguments.command == 'new':
        return _new(tokens, arguments.member, arguments.role)
    if arguments.command == 'remove':
        return _remove(tokens, arguments.member)
    if arguments.command == 'hash':
        return _hash(tokens)
    return _list(tokens)


def _new(tokens: dict[str, Caller], member: str, role: str) -> str:
    if not MEMBER_ID.fullmatch(member):
        raise RefusedError(
            f'{member!r} is not a member id. Use the id `members list` shows: lower case letters and digits, '
            'words joined by a dash.'
        )
    # Left out, the length is 32 bytes too (the library's default), so no test can tell. KIT-5.
    token = secrets.token_urlsafe(TOKEN_BYTES)  # pragma: no mutate
    return (
        f'A new personal token for {member} ({role}). It is shown this once: copy it now.\n\n'
        f'    {token}\n\n' + _setting({**tokens, token: Caller(member, role)})
    )


def _remove(tokens: dict[str, Caller], member: str) -> str:
    kept = {token: caller for token, caller in tokens.items() if caller.member != member}
    removed = len(tokens) - len(kept)
    if not removed:
        raise RefusedError(f'{member} has no personal token. Nothing was changed.')
    return f'Removed {removed} personal token{"s" if removed > 1 else ""} of {member}.\n\n' + _setting(kept)


def _hash(tokens: dict[str, Caller]) -> str:
    if not tokens:
        return _NONE
    return 'Each personal token is now kept as its hash only; the tokens themselves keep working.\n\n' + _setting(
        tokens
    )


_NONE = f'No personal tokens: {PERSONAL_TOKENS} is empty.\n'


def _list(tokens: dict[str, Caller]) -> str:
    if not tokens:
        return _NONE
    rows = sorted((caller.member, caller.role, _fingerprint(token)) for token, caller in tokens.items())
    rows.insert(0, ('member', 'role', 'fingerprint'))
    width = max(len(member) for member, _, _ in rows) + 2
    return ''.join(f'{member.ljust(width)}{role.ljust(ROLE_WIDTH)}{seen}\n' for member, role, seen in rows)


def _fingerprint(token: str) -> str:
    """Enough to tell two tokens apart, nothing to find the token by. The same for a token and its hash."""
    return _kept(token).removeprefix(HASHED)[:8]


def _kept(token: str) -> str:
    """How the setting keeps a token: as its hash, whether it was written as the token or as the hash."""
    return token if token.startswith(HASHED) else hashed(token)


def _setting(tokens: dict[str, Caller]) -> str:
    written = json.dumps(
        {_kept(token): {'member': caller.member, 'role': caller.role} for token, caller in tokens.items()}
    )
    return f"{PUT_IT_IN}\n\n{PERSONAL_TOKENS}='{written}'\n"


if __name__ == '__main__':
    sys.exit(main())
