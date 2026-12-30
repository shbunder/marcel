"""MAR-372: Marcel in the Dynamic Island and on the lock screen (Apple's Live Activity), true while the app is closed.

The app starts the Live Activity while it is open, and gives the server two tokens Apple gives it: `update`, which
changes the activity running now, and `start`, which starts a new one. The server says by push what Marcel does:
working, once a turn of the member's conversation runs longer than a moment; asks ("?") or needs ("!") when the turn
ends waiting for the member; free otherwise. So the sign goes once a question is answered, on whichever phone.

Apple ends an activity after eight hours (it stays on the lock screen up to four more, unchanged). An `update` token
older than that is not used: what needs the member then starts a new activity with the `start` token. Being free
starts nothing: the app starts one when it opens.

What the island is told is the assistant's name, its avatar and what it does: never what a question is about, since
anyone near the phone can read the lock screen. It passes through Apple, as a notification does.
"""

import asyncio
import json
import os
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic_ai.messages import ToolCallPart

from marcel_agent.at_the_limit import GO_ON, GO_ON_WITH_TASK
from marcel_agent.family import Member
from marcel_agent.push import Outcome
from marcel_agent.turns import Turn
from marcel_agent.words import DUTCH, ENGLISH, Language, Said

Doing = Literal['free', 'working', 'asks', 'needs']

MOMENT = 3.0
"""Seconds a turn runs before the island shows Marcel working: a quick answer does not make it flicker."""

ACTIVITY_LASTS = 8 * 60 * 60
"""Seconds Apple keeps a Live Activity going after it starts, then ends it."""

ATTRIBUTES_TYPE = 'MarcelIsland'
"""The name of the app's type for the activity (MarcelCore), which Apple needs to start one by push."""

_STARTED: dict[Doing, Said] = {
    'working': Said('Is working.', 'Is bezig.'),
    'asks': Said('Asks you something.', 'Vraagt je iets.'),
    'needs': Said('Needs you.', 'Heeft je nodig.'),
}
"""What a start by push shows, as Apple wants an alert with it: what Marcel does, never what about."""

_ASKS = frozenset({GO_ON, GO_ON_WITH_TASK})
"""The tools with which Marcel asks the member something rather than asks for a yes: whether to go on."""


def doing_after(waiting: Sequence[ToolCallPart] | None) -> Doing:
    """What Marcel does once a turn ended, given the steps it waits on. One sign at a time: a question before a yes."""
    if not waiting:
        return 'free'
    return 'asks' if any(part.tool_name in _ASKS for part in waiting) else 'needs'


@dataclass(frozen=True)
class Shown:
    """What the island shows: the app's `MarcelIsland.ContentState`, key by key."""

    name: str
    avatar: str | None
    doing: Doing

    def content_state(self) -> dict[str, object]:
        return {'name': self.name, 'avatar': self.avatar, 'doing': self.doing}


@dataclass(frozen=True)
class Tokens:
    """One phone's tokens. `since`: when its `update` token was given, which is when its activity started."""

    update: str | None
    start: str | None
    sandbox: bool
    since: float
    language: Language = ENGLISH


class IslandTokens:
    """The island tokens of each paired phone, by the hash of its app token, in a file in the data folder."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> dict[str, dict[str, Any]]:
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def _write(self, kept: dict[str, dict[str, Any]]) -> None:
        # Closed to everyone but Marcel from the moment it exists: it says whose phone is whose.
        fresh = self.path.with_name(f'{self.path.name}.new')
        fresh.unlink(missing_ok=True)
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
            json.dump(kept, file)
        fresh.replace(self.path)

    def keep(self, member_id: str, phone: str, given: Tokens) -> None:
        """Keep what the phone gave. A token it left out stays as it was. A new `update` token is a new activity, so
        Apple's hours start again at `given.since`."""
        kept = self._read()
        record = kept.get(phone, {})
        if record.get('member') != member_id:
            record = {}
        record = {**record, 'member': member_id, 'sandbox': given.sandbox, 'language': given.language}
        if given.update is not None:
            record |= {'update': given.update, 'since': given.since}
        if given.start is not None:
            record['start'] = given.start
        kept[phone] = record
        self._write(kept)

    def drop(self, phone: str, token: str) -> None:
        """Forget one token of this phone: Apple says it will never work again."""
        kept = self._read()
        record = kept.get(phone)
        if record is None:
            return
        for name in ('update', 'start'):
            if record.get(name) == token:
                del record[name]
        self._write(kept)

    def forget_phone(self, phone: str) -> None:
        """Forget every token of this phone: its switch went off, or it disconnected."""
        kept = self._read()
        if kept.pop(phone, None) is not None:
            self._write(kept)

    def of(self, member: Member) -> dict[str, Tokens]:
        """The tokens of each phone the member has paired now, by its token hash: a phone cut off is told nothing."""
        kept = self._read()
        return {
            phone.token_sha256: _tokens(record)
            for phone in member.phones
            if (record := kept.get(phone.token_sha256)) is not None and record.get('member') == member.id
        }


def _tokens(record: dict[str, Any]) -> Tokens:
    return Tokens(
        update=record.get('update'),
        start=record.get('start'),
        sandbox=bool(record['sandbox']),
        since=float(record.get('since', 0.0)),
        language=DUTCH if record['language'] == DUTCH else ENGLISH,
    )


class IslandSender(Protocol):
    async def send_island(self, token: str, *, sandbox: bool, aps: dict[str, object], urgent: bool) -> Outcome:
        """Send a Live Activity push. `urgent`: Apple delivers it at once, counted against a budget."""
        ...


class Island:
    """Says on each of a member's phones what Marcel does, in the Dynamic Island and on the lock screen."""

    def __init__(
        self,
        tokens: IslandTokens,
        sender: IslandSender | None,
        *,
        clock: Callable[[], float] = time.time,
        moment: float = MOMENT,
    ) -> None:
        self.tokens = tokens
        # None: no key from Apple, so nothing is sent; the tokens are kept all the same.
        self.sender = sender
        self.clock = clock
        self.moment = moment
        # Kept, because asyncio itself does not hold on to a running task.
        self._following: set[asyncio.Task[None]] = set()

    async def show(self, member: Member, doing: Doing) -> None:
        """Tell each of the member's phones. One whose activity is past Apple's hours gets a new one when Marcel
        works or needs the member; when Marcel is free, nothing is started."""
        if self.sender is None:
            return
        now = self.clock()
        shown = Shown(member.assistant.name, member.assistant.avatar, doing).content_state()
        urgent = doing in ('asks', 'needs')
        for phone, tokens in self.tokens.of(member).items():
            aps: dict[str, object] = {'timestamp': int(now), 'content-state': shown}
            if tokens.update is not None and now - tokens.since < ACTIVITY_LASTS:
                token, aps = tokens.update, {**aps, 'event': 'update'}
            elif tokens.start is not None and doing != 'free':
                alert = {'title': member.assistant.name, 'body': _STARTED[doing].in_(tokens.language)}
                token = tokens.start
                aps |= {'event': 'start', 'attributes-type': ATTRIBUTES_TYPE, 'attributes': {}, 'alert': alert}
            else:
                continue
            outcome = await self.sender.send_island(token, sandbox=tokens.sandbox, aps=aps, urgent=urgent)
            if outcome is Outcome.GONE:
                self.tokens.drop(phone, token)

    def follow(self, member: Member, turn: Turn, after: Callable[[], Awaitable[Doing]]) -> None:
        """Show the turn on the island: working once it runs longer than a moment, then `after` once it ended."""
        task = asyncio.create_task(self._follow(member, turn, after))
        self._following.add(task)
        task.add_done_callback(self._following.discard)

    async def _follow(self, member: Member, turn: Turn, after: Callable[[], Awaitable[Doing]]) -> None:
        try:
            await asyncio.wait_for(turn.recorded(), self.moment)
        except TimeoutError:
            await self.show(member, 'working')
            await turn.recorded()
        await self.show(member, await after())
