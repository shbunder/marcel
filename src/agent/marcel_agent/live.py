"""MAR-164: the connection each of a member's phones keeps open while the app is open (ADR-026, point 8).

The app asks `GET /conversation/changes` and keeps the answer open (server-sent events). The server sends
`changed`, with the number of the newest change (MAR-161), once when the phone connects and again each time that
number moves. Nothing else is sent: the phone then asks `GET /conversation` after its own number, as it does on
every start. So a phone that is away has nothing kept for it, and there is no second way to get messages.

The change log is read once a second for each open phone, so a change made by any route is told at once, not only
those that pass through a turn. A connection ends when its phone's token is taken back, when the phone hangs up,
or when the server stops. It keeps no state of its own beyond the count of open connections.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress

from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile, Member

TICK_SECONDS = 1.0
"""How often the change log is read for each open phone."""

KEEP_ALIVE_SECONDS = 15.0
"""How long a quiet connection waits before a comment goes down it, so that nothing on the way gives it up."""


class Live:
    """The open connections to the change stream, and the means to end them all when the server stops."""

    def __init__(
        self,
        conversations: MemberConversations,
        family: FamilyFile,
        *,
        tick: float = TICK_SECONDS,
        keep_alive: float = KEEP_ALIVE_SECONDS,
    ) -> None:
        self._conversations = conversations
        self._family = family
        self._tick = tick
        self._keep_alive = keep_alive
        self._closing = asyncio.Event()
        self._open = 0

    @property
    def open_count(self) -> int:
        """How many phones hold a connection now."""
        return self._open

    def close(self) -> None:
        """The server stops: every open connection ends now, and none is waited for."""
        self._closing.set()

    async def stream(self, member: Member, app_token: str) -> AsyncIterator[str]:
        """What a member's phone is sent, until its token is taken back, the server stops, or the phone hangs up."""
        self._open += 1
        try:
            loop = asyncio.get_running_loop()
            # Not mutated: whatever is no number is unlike the first one read. MAR-303.
            sent: int | None = None  # pragma: no mutate
            # Not mutated: the first number read is always told, and that sets this before it is looked at. MAR-303.
            quiet_since = loop.time()  # pragma: no mutate
            while not self._closing.is_set() and self._still_theirs(member.id, app_token):
                number = await asyncio.to_thread(self._latest_number, member.id)
                if number != sent:
                    sent = number
                    quiet_since = loop.time()
                    yield f'event: changed\ndata: {json.dumps({"number": number})}\n\n'
                elif loop.time() - quiet_since >= self._keep_alive:
                    quiet_since = loop.time()
                    yield ': keep-alive\n\n'
                await self._pause(self._tick)
        finally:
            self._open -= 1

    def _still_theirs(self, member_id: str, app_token: str) -> bool:
        """Whether the token still belongs to this member: a token taken back (a new pairing) ends the connection."""
        member = self._family.authenticate(app_token)
        return member is not None and member.id == member_id

    def _latest_number(self, member_id: str) -> int:
        """The number of the member's newest change, 0 before any. Also catches the change log up (MAR-161)."""
        change = self._conversations.changes.latest(member_id)
        return 0 if change is None else change.number

    async def _pause(self, seconds: float) -> None:
        """Waits for the next tick, or less when the server is closing."""
        with suppress(TimeoutError):
            await asyncio.wait_for(self._closing.wait(), seconds)
