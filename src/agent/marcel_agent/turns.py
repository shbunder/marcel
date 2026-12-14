"""Turns that outlive the connection they were asked over.

The app's connection can drop while Marcel is answering. The turn belongs to the server: it runs
to its end, and is saved, whoever is still listening, and the app can ask for it again.

Only each member's latest turn is kept, and only in memory: a restart of the server forgets it,
and ends a turn that is still running.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator, Callable, Coroutine, Generator
from contextlib import contextmanager
from typing import Any

type Piece = str | bytes | memoryview

_log = logging.getLogger(__name__)

# A tool can take minutes and say nothing meanwhile. A phone, or something between it and the
# server, takes a long silence for a dead connection. So a listener is sent a comment line,
# which every reader of server-sent events skips, after this many quiet seconds.
_SIGN_OF_LIFE_AFTER = 15.0
_SIGN_OF_LIFE = ': still working\n\n'


class Turn:
    """One turn's reply, kept piece by piece as it is produced, for whoever listens now or later."""

    def __init__(
        self,
        reply: AsyncIterable[Piece],
        *,
        media_type: str | None,
        sign_of_life_after: float = _SIGN_OF_LIFE_AFTER,
        when_unheard: Callable[[], Coroutine[Any, Any, None]] | None = None,
    ) -> None:
        self.media_type = media_type
        self._sign_of_life_after = sign_of_life_after
        self._pieces: list[Piece] = []
        self._news = asyncio.Event()
        # Who follows the turn now. A turn that ends with nobody following calls `when_unheard` (PUSH-1).
        self._listening = 0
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
        if not recording.cancelled() and self._listening == 0 and self._when_unheard is not None:
            # Kept, because asyncio itself does not hold on to a running task.
            self._telling = asyncio.create_task(self._when_unheard())

    def _tell_listeners(self) -> None:
        self._news.set()
        self._news = asyncio.Event()

    async def ended(self) -> None:
        """Wait for the turn to end, and for what its end set off."""
        await asyncio.wait({self._recording})
        if self._telling is not None:
            await self._telling

    def follow(self) -> AsyncGenerator[Piece]:
        """The whole reply from its first piece, waiting for whatever is still to come.

        Counts as listening from this call, before the first piece is read, until the listener leaves
        before the end."""
        self._listening += 1
        return self._follow()

    async def _follow(self) -> AsyncGenerator[Piece]:
        try:
            async for piece in self._pieces_as_they_come():
                yield piece
        except BaseException:
            # Left before the end, as when the app is closed. One that read to the end has heard the
            # turn, even if it is gone before the turn has finished ending.
            self._listening -= 1
            raise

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

    def __init__(self) -> None:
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
        when_unheard: Callable[[], Coroutine[Any, Any, None]] | None = None,
    ) -> Turn:
        turn = self._latest[member_id] = Turn(reply, media_type=media_type, when_unheard=when_unheard)
        return turn
