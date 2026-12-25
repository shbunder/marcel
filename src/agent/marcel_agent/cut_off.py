"""BE-7: a turn that a restart of the server cut off is told to the member.

A turn lives in memory and is saved at its end, so a stop of the server loses it, with the member's message.
It may have done something outside by then. So before a turn of a member's conversation begins, that it runs is
kept in their folder, and taken away when it ends, however it ends. What is still there at the next start was
cut off: the conversation gets one plain line that says so, and the phone is told unless the app shows it.

The line waits while the member owes Marcel an answer, so it never comes between a question and its answer;
the app is shown it meanwhile. A turn that was saved just before the stop was not cut off, and gets no line.
Side chats are left out: their turns are not told on the phone either.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterable, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, TypeAdapter
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import DataCapabilityPart, ModelMessage, ModelRequest, OperatorSource

from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile, Member
from marcel_agent.files import folder_of, write_whole
from marcel_agent.push import Push
from marcel_agent.sent_before import CannotKeepError
from marcel_agent.turns import Turns

_log = logging.getLogger(__name__)

RUNNING = '.turns-running'
"""The file in the member's folder. Its dot keeps it out of what a member takes along (DATA-4)."""

CUT_OFF = 'A reply to you was cut off.'
"""What the member's phone says. Never what the turn was about."""

SHOWN_WITHIN = 30.0
"""How many seconds after the start an open app has to load the conversation, before the phone is told. The app
tries for about half a minute to reach a server that went away."""

LOOK_EVERY = 60.0
"""How often what could not be told yet is tried again, in seconds."""

_LINE = (
    'My reply to your message of {when} was cut off by a restart of the home server, '
    'so what you asked may or may not have been done.'
)


@dataclass(kw_only=True)
class CutOffPart(
    DataCapabilityPart[str],
    namespace='marcel',
    name='cut_off',
    tag='cut_off',
    note=(
        'The accompanying {frame} was shown to the person. Their message and what you did for it are not in this '
        'conversation. Before you do such a thing again, find out whether it was done.'
    ),
):
    """That a turn was cut off, at the end of the member's conversation."""

    # Which turn, so the line is not added a second time. Never sent to the model.
    run: str


def cut_off_in(message: ModelMessage) -> CutOffPart | None:
    """The line about a turn that was cut off a stored message carries, if it is one."""
    return next((part for part in message.parts if isinstance(part, CutOffPart)), None)


class Begun(BaseModel):
    """A turn that began, kept until it ended or until the member was told it was cut off."""

    run: str
    at: AwareDatetime
    cut_off: bool = False
    """Found at a start: the turn is gone."""
    added: bool = False
    """The line is in the conversation."""
    told: bool = False
    """The phone was told, or the app was shown the line."""


_KEPT = TypeAdapter(list[Begun])


@dataclass(kw_only=True)
class CutOffTurns:
    conversations: MemberConversations
    family: FamilyFile
    turns: Turns
    push: Push
    zone: ZoneInfo
    shown_within: float = SHOWN_WITHIN
    _started: float = field(default=0.0, init=False)

    def begin(self, member_id: str, run: str) -> None:
        """Keep that this turn begins. Called before it does. Raises CannotKeepError: it may not begin then."""
        # A new message comes from an app that is there, and has shown the line.
        kept = [turn.model_copy(update={'told': turn.cut_off}) for turn in self._read(member_id)]
        try:
            self._write(member_id, [*kept, Begun(run=run, at=datetime.now(UTC))])
        except OSError as error:
            _log.error('%s cannot be written, so a message is not answered', self._file(member_id), exc_info=error)
            raise CannotKeepError from error

    def ended(self, member_id: str, run: str) -> None:
        """This turn has ended, well or not: nobody has to be told it was cut off."""
        try:
            self._write(member_id, [turn for turn in self._read(member_id) if turn.run != run])
        except OSError as error:
            _log.error('%s cannot be written', self._file(member_id), exc_info=error)

    async def until_ended[Piece](self, member_id: str, run: str, reply: AsyncIterable[Piece]) -> AsyncGenerator[Piece]:
        """The turn's reply, and at its end, also after an error, that it has ended. Not when the server stops: that
        cancels the turn, which is not an `Exception`, and leaves it kept as running."""
        try:
            async for piece in reply:
                yield piece
        except Exception:
            self.ended(member_id, run)
            raise
        self.ended(member_id, run)

    def waiting(self, member_id: str) -> list[tuple[Begun, str]]:
        """The turns that were cut off whose line is not in the conversation yet, with that line."""
        return [(turn, self._line(turn)) for turn in self._read(member_id) if turn.cut_off and not turn.added]

    def shown(self, member_id: str, *, waiting_too: bool) -> None:
        """The app was given the conversation, so the phone need not be told. `waiting_too`: also the lines that
        are not in the conversation yet."""
        kept = self._read(member_id)
        news = [turn for turn in kept if turn.cut_off and not turn.told and (turn.added or waiting_too)]
        if not news:
            return
        for turn in news:
            turn.told = True
        try:
            self._write(member_id, kept)
        except OSError as error:
            _log.error('%s cannot be written', self._file(member_id), exc_info=error)

    async def start(self) -> None:
        """At the start, before any request: find the turns that were cut off and add their lines."""
        self._started = asyncio.get_running_loop().time()
        await self._for_each_member(self._find)
        await self._for_each_member(self._add)

    async def look(self) -> None:
        """Add the lines that had to wait, and tell the phones, once an open app had the time to show them."""
        await self._for_each_member(self._add)
        await asyncio.sleep(self._started + self.shown_within - asyncio.get_running_loop().time())
        await self._for_each_member(self._tell_the_phone)

    async def _for_each_member(self, do: Callable[[Member], Awaitable[None]]) -> None:
        for member in self.family.members():
            if not self._file(member.id).exists():
                continue
            try:
                await do(member)
            except Exception:
                # One member's trouble holds up neither the start nor the others.
                _log.exception('A turn that was cut off could not be told; trying again later')

    async def _find(self, member: Member) -> None:
        kept = self._read(member.id)
        whole = await self._whole(member.id)
        found = [turn for turn in kept if turn.cut_off or not _saved(turn, whole)]
        self._write(member.id, [turn.model_copy(update={'cut_off': True}) for turn in found])

    async def _add(self, member: Member) -> None:
        """Adds the lines after everything already in the conversation, so its prompt cache holds. Not while a
        turn runs, and never between a question of Marcel's and the member's answer."""
        waiting = self.waiting(member.id)
        if not waiting or self.turns.running(member.id):
            return
        # No wait between the check above and being kept busy, so no turn starts in between.
        with self.turns.kept_busy(member.id):
            if not await self._add_lines(member.id, waiting):
                return
        added = {turn.run for turn, _ in waiting}
        # Read again: the app may have been shown the lines meanwhile.
        kept = self._read(member.id)
        self._write(member.id, [turn.model_copy(update={'added': turn.added or turn.run in added}) for turn in kept])

    async def _add_lines(self, member_id: str, waiting: list[tuple[Begun, str]]) -> bool:
        """Adds the lines the conversation does not hold yet. False: not now, a question is open."""
        store = self.conversations.for_the_model(member_id)
        # Stored under the member's id and scope only, so the scopes here cannot change what is
        # read. Kept as a second lock. BE-7.
        main = await store.load(member_id, scope=member_id)  # pragma: no mutate
        main = main or Conversation(conversation_id=member_id)
        if main.deferred_tool_requests is not None:
            return False
        # The server can stop between adding a line and keeping that it was added.
        there = {line.run for message in await self._whole(member_id) if (line := cut_off_in(message))}
        for turn, line in waiting:
            if turn.run not in there:
                part = CutOffPart(content=line, source=OperatorSource(), run=turn.run)
                main.messages.append(ModelRequest(parts=[part], timestamp=datetime.now(UTC)))
        await store.save(main, scope=member_id)
        return True

    async def _tell_the_phone(self, member: Member) -> None:
        """One notification for all of a member's turns. Not told unless Apple took it: then again at a later look."""
        if not any(turn.cut_off and not turn.told for turn in self._read(member.id)):
            return
        if await self.push.answered(member, body=CUT_OFF):
            self.shown(member.id, waiting_too=True)

    async def _whole(self, member_id: str) -> list[ModelMessage]:
        """The whole conversation, not the model's copy: a summary may have taken the place of a message there."""
        # See `_add_lines`. Kept as a second lock. BE-7.
        whole = await self.conversations.of(member_id).load(member_id, scope=member_id)  # pragma: no mutate
        return [] if whole is None else whole.messages

    def _line(self, turn: Begun) -> str:
        at = turn.at.astimezone(self.zone)
        return _LINE.format(when=f'{at:%A} {at.day} {at:%B} at {at:%H:%M}')

    def _file(self, member_id: str) -> Path:
        return folder_of(self.conversations.members_dir, member_id) / RUNNING

    def _read(self, member_id: str) -> list[Begun]:
        """A file that cannot be read counts as empty: it may not hold the member up."""
        file = self._file(member_id)
        try:
            return _KEPT.validate_json(file.read_bytes())
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            _log.error('%s cannot be read, so no turn in it is told as cut off', file, exc_info=error)
            return []

    def _write(self, member_id: str, kept: list[Begun]) -> None:
        """What is both in the conversation and told is done with."""
        write_whole(self._file(member_id), _KEPT.dump_json([turn for turn in kept if not (turn.added and turn.told)]))


def _saved(turn: Begun, messages: list[ModelMessage]) -> bool:
    """Whether the conversation holds this turn: the server stopped after saving it. Nothing else of the model's
    is added while a turn runs, and a line or a note is of no run."""
    return any(
        message.run_id is not None and message.timestamp is not None and message.timestamp >= turn.at
        for message in messages
    )
