"""Who may talk to this backend.

One backend is one family. Every member has their own Marcel: own conversation, own memory,
own connections. The owner installed the backend; parents help manage the family.
"""

import hashlib
import hmac
import json
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Literal

Role = Literal['owner', 'parent', 'member']

_MANAGING_ROLES: frozenset[Role] = frozenset({'owner', 'parent'})


def hash_token(token: str) -> str:
    """The form in which an app token is stored. The token itself is never kept."""
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Member:
    id: str
    name: str
    role: Role
    # SHA-256 of the token this member's app sends.
    token_sha256: str
    # This member's own token for the connections gateway.
    connections_token: str
    # What this member may spend per day, in US dollars. None means no limit.
    daily_budget_usd: Decimal | None = None

    @property
    def can_manage_family(self) -> bool:
        return self.role in _MANAGING_ROLES


class Family:
    def __init__(self, members: Iterable[Member]) -> None:
        self.members = tuple(members)

    @classmethod
    def from_file(cls, path: Path) -> 'Family':
        """Load the family from a JSON list of members."""
        return cls(_member_from_record(record) for record in json.loads(path.read_text()))

    def authenticate(self, token: str) -> Member | None:
        """The member this app token belongs to, or None."""
        digest = hash_token(token)
        for member in self.members:
            if hmac.compare_digest(member.token_sha256, digest):
                return member
        return None


def _member_from_record(record: dict[str, str | None]) -> Member:
    budget = record.get('daily_budget_usd')
    return Member(
        id=_required(record, 'id'),
        name=_required(record, 'name'),
        role=_role(_required(record, 'role')),
        token_sha256=_required(record, 'token_sha256'),
        connections_token=_required(record, 'connections_token'),
        daily_budget_usd=None if budget is None else Decimal(budget),
    )


def _required(record: dict[str, str | None], key: str) -> str:
    value = record.get(key)
    if not value:
        raise ValueError(f'family member is missing {key!r}')
    return value


def _role(value: str) -> Role:
    if value == 'owner' or value == 'parent' or value == 'member':
        return value
    raise ValueError(f'unknown role {value!r}: use owner, parent or member')
