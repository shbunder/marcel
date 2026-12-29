"""Who is calling the service. The one place where that is decided.

Every call to an MCP address of the service carries a bearer token, and nothing reaches a tool
without one this door accepts. Two kinds are accepted:

- **A note from marcel-agent**, made for each call: a standard JSON Web Token, signed with
  marcel-agent's Ed25519 key (EdDSA), naming the member (`sub`) and their role, for this service
  (`aud`, the service's name), valid for a minute. The service checks it with marcel-agent's
  public key set, which marcel-agent publishes at `/.well-known/jwks.json` and the family copies
  into the setting `MARCEL_KIT_AGENT_KEYS`. No password is shared.
- **A personal token**, for a member's own Claude Code or Claude Desktop, which send a fixed
  header. `MARCEL_KIT_PERSONAL_TOKENS` maps each token to a member and a role. The setting may
  hold `sha256:` and the token's SHA-256 in hex instead of the token, so it holds nothing a
  caller could send (KIT-5b); `python -m marcel_kit.tokens` writes it that way.

Anything else is answered 401 before any tool runs. A tool learns who is calling by taking a
parameter typed `Caller` (see answers.py); the AI never sees that parameter.
"""

import hashlib
import hmac
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import jwt
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.dependencies import get_access_token

ISSUER = 'marcel-agent'
AGENT_KEYS = 'MARCEL_KIT_AGENT_KEYS'
PERSONAL_TOKENS = 'MARCEL_KIT_PERSONAL_TOKENS'
_REQUIRED = ['iss', 'sub', 'aud', 'iat', 'exp']
HASHED = 'sha256:'
_A_HASH = re.compile(r'sha256:[0-9a-f]{64}')


@dataclass(frozen=True)
class Caller:
    """The member a call is made for. `role`: owner, parent or member, as marcel-agent says."""

    member: str
    role: str


class Door(TokenVerifier):
    """Lets in a call with a valid note from marcel-agent for this service, or a personal token."""

    def __init__(
        self,
        audience: str,
        *,
        agent_keys: Mapping[str, Any] | None = None,
        personal_tokens: Mapping[str, Caller] | None = None,
    ) -> None:
        super().__init__()
        self.audience = audience
        self.agent_keys = agent_keys
        self.personal_tokens = dict(personal_tokens or {})
        self._keys = {key.key_id: key for key in jwt.PyJWKSet.from_dict(dict(agent_keys)).keys} if agent_keys else {}

    async def verify_token(self, token: str) -> AccessToken | None:
        """`by` in the claims says how the caller came in: `note`, from marcel-agent, which only the app's screens
        and Marcel send; or `token`, a personal one, which a member's own Claude sends."""
        personal = self._personal(token)
        caller = personal or self._from_note(token)
        if caller is None:
            return None
        by = 'token' if personal else 'note'
        claims = {'sub': caller.member, 'role': caller.role, 'by': by}
        return AccessToken(token=token, client_id=caller.member, scopes=[], claims=claims)

    def _personal(self, token: str) -> Caller | None:
        # Every token is compared, in constant time, so the time taken says nothing about any of them.
        # As bytes: compared as text, a token with a letter outside ASCII would raise instead of failing.
        sent, its_hash = token.encode(), hashed(token).encode()
        found = [
            caller
            for known, caller in self.personal_tokens.items()
            if hmac.compare_digest(known.encode(), its_hash if known.startswith(HASHED) else sent)
        ]
        return found[0] if found else None

    def _from_note(self, token: str) -> Caller | None:
        try:
            key = self._keys.get(jwt.get_unverified_header(token).get('kid'))
            if key is None:
                return None
            claims = jwt.decode(
                token,
                key,
                algorithms=['EdDSA'],
                audience=self.audience,
                issuer=ISSUER,
                options={'require': _REQUIRED},
            )
        except jwt.PyJWTError:
            return None
        member, role = claims['sub'], claims.get('role')
        return Caller(member, role) if isinstance(member, str) and isinstance(role, str) else None


def door(service: str) -> Door:
    """The door of the service named `service`, set from its environment. Without settings, no one gets in."""
    return Door(service, agent_keys=_agent_keys(), personal_tokens=_personal_tokens())


def _agent_keys() -> dict[str, Any] | None:
    written = os.environ.get(AGENT_KEYS)
    if written is None:
        return None
    try:
        keys = json.loads(written)
        jwt.PyJWKSet.from_dict(keys)
    except (ValueError, jwt.PyJWTError):
        raise ValueError(f'{AGENT_KEYS} must be the key set marcel-agent publishes') from None
    return keys


def _personal_tokens() -> dict[str, Caller]:
    return personal_tokens(os.environ.get(PERSONAL_TOKENS))


def personal_tokens(setting: str | None) -> dict[str, Caller]:
    """The personal tokens the setting `MARCEL_KIT_PERSONAL_TOKENS` holds, each with its member, as written:
    a token or its hash. Empty: none."""
    written = json.loads(setting or '{}')
    try:
        tokens = {token: Caller(member=named['member'], role=named['role']) for token, named in written.items()}
    except (AttributeError, KeyError, TypeError):
        raise ValueError(f'{PERSONAL_TOKENS} must map each token to {{"member": ..., "role": ...}}') from None
    for token in tokens:
        if token.startswith(HASHED) and not _A_HASH.fullmatch(token):
            raise ValueError(
                f"{PERSONAL_TOKENS}: {token!r} is not a token's hash, which is sha256: and 64 of 0-9 and a-f"
            )
    return tokens


def hashed(token: str) -> str:
    """How a personal token is kept in the setting when the setting is not to hold it."""
    return HASHED + hashlib.sha256(token.encode()).hexdigest()


def calling() -> Caller:
    """Who is calling the tool that runs now. Only inside a call the door let in."""
    token = get_access_token()
    if token is None:
        raise LookupError('no caller: this runs outside a call to the service')
    return Caller(member=token.claims['sub'], role=token.claims['role'])
