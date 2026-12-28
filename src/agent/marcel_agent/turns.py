"""Turns that outlive the connection they were asked over.

The app's connection can drop while Marcel is answering. The turn belongs to the server: it runs
to its end, and is saved, whoever is still listening, and the app can ask for it again.

Only each member's latest turn is kept, and only in memory: a restart of the server forgets it,
and ends a turn that is still running. The member is then told (`cut_off.py`).
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator, Callable, Coroutine, Generator
from collections.abc import Set as AbstractSet
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

type Piece = str | bytes | memoryview

_log = logging.getLogger(__name__)

# A tool can take minutes and say nothing meanwhile. A phone, or something between it and the
# server, takes a long silence for a dead connection. So a listener is sent a comment line,
# which every reader of server-sent events skips, after this many quiet seconds.
_SIGN_OF_LIFE_AFTER = 15.0
_SIGN_OF_LIFE = ': still working\n\n'

# The app says it has shown a reply's end (PUSH-3). A reply not confirmed this many seconds after its end is
# announced on the phone. A few seconds: the app confirms at once, but the phone's connection may be slow.
SEEN_WITHIN = 10.0


def cannot_be_stopped() -> None:
    """What stops a turn that cannot be stopped, such as a side chat's: nothing."""


def no_phones() -> frozenset[str]:
    """The phones of nobody: a turn shown on any phone is then seen."""
    return frozenset()


@dataclass(frozen=True)
class Unheard:
    """What a turn does when it ends and is not shown on every phone of the member (PUSH-1, PUSH-3, MAR-306).

    `tell` is given the phones that showed it, by their token hash, so it tells only the others. `phones` gives
    the member's phones now: once each has shown the turn, there is nothing to tell and nothing is waited for.
    """

    tell: Callable[[frozenset[str]], Coroutine[Any, Any, None]]
    phones: Callable[[], AbstractSet[str]] = no_phones


class Turn:
    """One turn's reply, kept piece by piece as it is produced, for whoever listens now or later."""

    def __init__(
        self,
        reply: AsyncIterable[Piece],
        *,
        media_type: str | None,
        run_id: str,
        sign_of_life_after: float = _SIGN_OF_LIFE_AFTER,
        seen_within: float = SEEN_WITHIN,
        when_unheard: Unheard | None = None,
    ) -> None:
        self.media_type = media_type
        # What ends the turn early when the member asks (MAR-259). Left as it is, a stop only waits for the end.
        self.stopping: Callable[[], None] = cannot_be_stopped
        # The id the app gave the turn, which it names when it says it showed the turn's end.
        self.run_id = run_id
        # What a repeat of its request is known by (MAR-110); whoever starts it adds the ids of the messages it answers.
        self.ids = frozenset({run_id})
        self._sign_of_life_after = sign_of_life_after
        self._pieces: list[Piece] = []
        self._news = asyncio.Event()
        # A turn the app does not say it showed calls `when_unheard` once it has ended (PUSH-1, PUSH-3), with the
        # phones that did say so (MAR-306). `_seen` is set once there is nobody left to tell.
        self._seen = asyncio.Event()
        self._seen_on: set[str] = set()
        self._seen_within = seen_within
        self._when_unheard = when_unheard
        self._telling: asyncio.Task[None] | None = None
        # A task of its own, so that the turn carries on when the request that asked for it is
        # gone. Kept here because asyncio itself does not hold on to a running task.
        self._recording = asyncio.create_task(self._record(reply))
        self._recording.add_done_callback(self._ended)

    @property
    def running(self) -> bool:
        return not self._recording.done()

    async def _record(self, reply: AsyncIterable[Piece]) -> None:
        """Take the reply to its end. Reaching the end is also what saves the conversation."""
        async for piece in reply:
            self._pieces.append(piece)
            self._tell_listeners()

    def _ended(self, recording: asyncio.Task[None]) -> None:
        # Nobody waits for this task, so an error has to be reported here or it is seen by no one.
        # Being stopped, as when the server shuts down, is not an error.
        if not recording.cancelled() and (error := recording.exception()) is not None:
            _log.error('A turn ended with an error; its reply is cut short', exc_info=error)
        # The last piece of news is that there is no more to come.
        self._tell_listeners()
        if not recording.cancelled() and self._when_unheard is not None:
            # Kept, because asyncio itself does not hold on to a running task.
            self._telling = asyncio.create_task(self._tell_unless_seen(self._when_unheard))

    async def _tell_unless_seen(self, unheard: Unheard) -> None:
        try:
            await asyncio.wait_for(self._seen.wait(), self._seen_within)
        except TimeoutError:
            await unheard.tell(frozenset(self._seen_on))

    def seen(self, phone: str | None = None) -> None:
        """The app on this phone (its token hash) has shown this turn's end, so that phone is not told. Without a
        phone, or once every phone of the member has shown it, there is nothing to announce."""
        if phone is not None:
            self._seen_on.add(phone)
        everyone = self._when_unheard.phones() if self._when_unheard is not None else no_phones()
        if phone is None or self._seen_on >= everyone:
            self._seen.set()

    async def stop(self) -> None:
        """End the turn early, as the member asked (MAR-259), and wait until it is over. The member saw where it
        ended, so it is not announced."""
        self.seen()
        self.stopping()
        await self.ended()

    def _tell_listeners(self) -> None:
        self._news.set()
        self._news = asyncio.Event()

    async def ended(self) -> None:
        """Wait for the turn to end, and for what its end set off."""
        await self.recorded()
        if self._telling is not None:
            await self._telling

    async def recorded(self) -> None:
        """Wait for the turn to end, and so to be kept, but not for what its end sets off."""
        await asyncio.wait({self._recording})

    async def follow(self) -> AsyncGenerator[Piece]:
        """The whole reply from its first piece, waiting for whatever is still to come."""
        async for piece in self._pieces_as_they_come():
            yield piece

    async def _pieces_as_they_come(self) -> AsyncIterator[Piece]:
        heard = 0
        while True:
            # Taken before looking, so that news arriving while the pieces are handed on is not missed.
            news = self._news
            pieces, running = self._pieces[heard:], self.running
            for piece in pieces:
                yield piece
            heard += len(pieces)
            if not running:
                return
            try:
                await asyncio.wait_for(news.wait(), self._sign_of_life_after)
            except TimeoutError:
                # Sent to this listener only, never kept: a replay has no use for it.
                yield _SIGN_OF_LIFE


class Turns:
    """Every member's latest turn."""

    def __init__(self, *, seen_within: float = SEEN_WITHIN) -> None:
        self._seen_within = seen_within
        self._latest: dict[str, Turn] = {}
        self._kept_busy: set[str] = set()

    def latest(self, member_id: str) -> Turn | None:
        return self._latest.get(member_id)

    def running(self, member_id: str) -> bool:
        turn = self.latest(member_id)
        return member_id in self._kept_busy or (turn is not None and turn.running)

    @contextmanager
    def kept_busy(self, member_id: str) -> Generator[None]:
        """Count as running meanwhile, so no turn starts while something else writes to the conversation.

        A turn that started would find the conversation changed when it saves, and lose its answer.
        """
        self._kept_busy.add(member_id)
        try:
            yield
        finally:
            self._kept_busy.discard(member_id)

    def start(
        self,
        member_id: str,
        reply: AsyncIterable[Piece],
        *,
        media_type: str | None,
        run_id: str,
        when_unheard: Unheard | None = None,
        phone: str | None = None,
    ) -> Turn:
        if (earlier := self.latest(member_id)) is not None:
            # A new message comes from an app that is there, so the reply before it was seen on that phone (PUSH-3).
            # This is also how the turn that asked the phone a question is seen: the app's answer is the next turn.
            earlier.seen(phone)
        turn = self._latest[member_id] = Turn(
            reply, media_type=media_type, run_id=run_id, seen_within=self._seen_within, when_unheard=when_unheard
        )
        return turn

    def seen(self, member_id: str, run_id: str, phone: str | None = None) -> None:
        """The member's app on this phone has shown the end of their turn by this id. A word for an earlier turn
        changes nothing."""
        turn = self.latest(member_id)
        if turn is not None and turn.run_id == run_id:
            turn.seen(phone)

    async def all_recorded(self) -> None:
        """Wait until every turn running now has ended, and so is kept (MAR-333)."""
        await asyncio.gather(*(turn.recorded() for turn in list(self._latest.values()) if turn.running))

    async def stop(self, member_id: str) -> None:
        """End this member's running turn early, and wait until it is over (MAR-259). Without one, nothing happens."""
        turn = self.latest(member_id)
        if turn is not None and turn.running:
            await turn.stop()
