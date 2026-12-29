"""BE-7: a turn that a restart of the server cut off is told to the member.

A turn lives in memory and is saved at its end, so a stop of the server loses it, with the member's message.
It may have done something outside by then. So before a turn of a member's conversation begins, that it runs is
kept in their folder, and taken away when it ends, however it ends. What is still there at the next start was
cut off: the conversation gets one plain line that says so, and the phone is told unless the app shows it.

The line waits while the member owes Marcel an answer, so it never comes between a question and its answer;
the app is shown it meanwhile. A turn that was saved just before the stop was not cut off, and gets no line.

A side chat's turn is told the same way, in that side chat only and never on the phone, as with its other turns
(MAR-313). What the member typed is kept with it meanwhile, and stands before the line.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterable, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, TypeAdapter
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import DataCapabilityPart, ModelMessage, ModelRequest, OperatorSource, UserPromptPart
from pydantic_ai.ui._utils import set_ui_message_id

from marcel_agent.conversations import MemberConversations
from marcel_agent.family import FamilyFile, Member
from marcel_agent.files import folder_of, write_whole
from marcel_agent.push import Push
from marcel_agent.sent_before import CannotKeepError
from marcel_agent.turns import Turns
from marcel_agent.words import ENGLISH, Language, Said, day_and_month

_log = logging.getLogger(__name__)

RUNNING = '.turns-running'
"""The file in the member's folder. Its dot keeps it out of what a member takes along (DATA-4)."""

CUT_OFF = 'A reply to you was cut off.'
"""What the member's phone says. Never what the turn was about."""

_CUT_OFF_ON_THE_PHONE = Said(CUT_OFF, 'Een antwoord aan jou is afgebroken.')
"""That in both languages (MAR-250): each phone gets its own."""

SHOWN_WITHIN = 30.0
"""How many seconds after the start an open app has to load the conversation, before the phone is told. The app
tries for about half a minute to reach a server that went away."""

LOOK_EVERY = 60.0
"""How often what could not be told yet is tried again, in seconds."""

_LINE = Said(
    'My reply to your message of {when} was cut off by a restart of the home server, '
    'so what you asked may or may not have been done.',
    'Mijn antwoord op je bericht van {when} is afgebroken doordat de server thuis opnieuw opstartte, '
    'dus wat je vroeg, is misschien wel en misschien niet gedaan.',
)

_LINE_AFTER_A_YES = Said(
    'My reply to your yes of {when} was cut off by a restart of the home server, '
    'so what you said yes to may have been done, and it will not be done again.',
    'Mijn antwoord op je ja van {when} is afgebroken doordat de server thuis opnieuw opstartte, '
    'dus waar je ja op zei, kan gedaan zijn, en het wordt niet nog eens gedaan.',
)

_AT = Said('{day} at {time}', '{day} om {time}')
"""For a turn that answered a question with yes: in the words a second yes is refused in (MAR-200)."""


@dataclass(kw_only=True)
class CutOffPart(
    DataCapabilityPart[str],
    namespace='marcel',
    name='cut_off',
    tag='cut_off',
    note=(
        'The accompanying {frame} was shown to the person. What you did for their message is not in this '
        'conversation, and the message itself may not be either. Before you do such a thing again, find out '
        'whether it was done.'
    ),
):
    """That a turn was cut off, at the end of the member's conversation."""

    # Which turn, so the line is not added a second time. Never sent to the model.
    run: str


def cut_off_in(message: ModelMessage) -> CutOffPart | None:
    """The line about a turn that was cut off a stored message carries, if it is one."""
    return next((part for part in message.parts if isinstance(part, CutOffPart)), None)


class Said(BaseModel):
    """What the member typed in one message, under the id their app gave it."""

    id: str
    text: str


class Begun(BaseModel):
    """A turn that began, kept until it ended or until the member was told it was cut off."""

    run: str
    at: AwareDatetime
    side_chat: str | None = None
    """The side chat it is in; None: the member's conversation."""
    said: list[Said] = []
    """What it answers, oldest first. Only in a side chat: it is put back there if the turn is cut off."""
    yes: bool = False
    """It carries out a yes to a question, which is not carried out again (MAR-200)."""
    language: Language = ENGLISH
    """The language of the request that began it, which its line is written in (MAR-250). English for a turn kept
    before there was Dutch."""
    cut_off: bool = False
    """Found at a start: the turn is gone."""
    added: bool = False
    """The line is in the conversation."""
    told: bool = False
    """The phone was told, or the app was shown the line."""


# An error about the file goes to the log, where no words of a member may be.
_KEPT = TypeAdapter(list[Begun], config=ConfigDict(hide_input_in_errors=True))


@dataclass(kw_only=True)
class CutOffTurns:
    conversations: MemberConversations
    family: FamilyFile
    turns: Turns
    side_turns: Turns
    push: Push
    zone: ZoneInfo
    shown_within: float = SHOWN_WITHIN
    _started: float = field(default=0.0, init=False)

    def begin(
        self,
        member_id: str,
        run: str,
        *,
        side_chat: str | None = None,
        said: Sequence[Said] = (),
        yes: bool,
        language: Language = ENGLISH,
    ) -> None:
        """Keep that this turn begins. Called before it does. Raises CannotKeepError: it may not begin then.
        `yes`: it carries out a yes to a question. `language`: the member's, which a line about it is written in."""
        # The phone is never told of a side chat's turn, so that counts as done.
        begun = Begun(
            run=run,
            at=datetime.now(UTC),
            side_chat=side_chat,
            said=list(said),
            yes=yes,
            language=language,
            told=side_chat is not None,
        )
        kept = self._read(member_id)
        for turn in kept:
            # A new message comes from an app that is there, and has shown the line.
            turn.told = turn.told or (turn.cut_off and turn.side_chat == side_chat)
        try:
            self._write(member_id, [*kept, begun])
        except OSError as error:
            _log.error('%s cannot be written, so a message is not answered', self._file(member_id), exc_info=error)
            raise CannotKeepError from error

    def ended(self, member_id: str, run: str, *, side_chat: str | None = None) -> None:
        """This turn has ended, well or not: nobody has to be told it was cut off."""
        try:
            # With the side chat: an app could give a turn there an id it used before.
            others = [turn for turn in self._read(member_id) if (turn.run, turn.side_chat) != (run, side_chat)]
            self._write(member_id, others)
        except OSError as error:
            _log.error('%s cannot be written', self._file(member_id), exc_info=error)

    async def until_ended[Piece](
        self, member_id: str, run: str, reply: AsyncIterable[Piece], *, side_chat: str | None = None
    ) -> AsyncGenerator[Piece]:
        """The turn's reply, and at its end, also after an error, that it has ended. Not when the server stops: that
        cancels the turn, which is not an `Exception`, and leaves it kept as running."""
        try:
            async for piece in reply:
                yield piece
        except Exception:
            self.ended(member_id, run, side_chat=side_chat)
            raise
        self.ended(member_id, run, side_chat=side_chat)

    def waiting(self, member_id: str, *, side_chat: str | None = None) -> list[tuple[Begun, str]]:
        """The turns that were cut off whose line is not in the conversation, or this side chat, yet, with that
        line."""
        return [(turn, self._line(turn)) for turn in self._to_add(member_id) if turn.side_chat == side_chat]

    def _to_add(self, member_id: str) -> list[Begun]:
        return [turn for turn in self._read(member_id) if turn.cut_off and not turn.added]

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
        found = [
            turn for turn in kept if turn.cut_off or not _saved(turn, await self._whole(member.id, turn.side_chat))
        ]
        self._write(member.id, [turn.model_copy(update={'cut_off': True}) for turn in found])

    async def _add(self, member: Member) -> None:
        """Adds the lines to the member's conversation and to each side chat that has any."""
        for side_chat in {turn.side_chat for turn in self._to_add(member.id)}:
            await self._add_to(member.id, side_chat)

    async def _add_to(self, member_id: str, side_chat: str | None) -> None:
        """Adds the lines after everything already in the conversation, so its prompt cache holds. Not while a
        turn runs, and never between a question of Marcel's and the member's answer."""
        turns, conversation_id = (self.turns, member_id) if side_chat is None else (self.side_turns, side_chat)
        if turns.running(conversation_id):
            return
        waiting = self.waiting(member_id, side_chat=side_chat)
        # No wait between the check above and being kept busy, so no turn starts in between.
        with turns.kept_busy(conversation_id):
            if not await self._add_lines(member_id, side_chat, waiting):
                return
        added = {turn.run for turn, _ in waiting}
        # Read again: the app may have been shown the lines meanwhile.
        kept = self._read(member_id)
        for turn in kept:
            turn.added = turn.added or (turn.side_chat == side_chat and turn.run in added)
        self._write(member_id, kept)

    async def _add_lines(self, member_id: str, side_chat: str | None, waiting: list[tuple[Begun, str]]) -> bool:
        """Adds the lines the conversation does not hold yet, each after what the member typed when that was kept.
        False: not now, a question is open."""
        conversation_id = side_chat or member_id
        store = self.conversations.for_the_model(member_id)
        # Stored under the member's id and scope only, so the scopes here cannot change what is
        # read. Kept as a second lock. BE-7.
        conversation = await store.load(conversation_id, scope=member_id)  # pragma: no mutate
        if conversation is None:
            if side_chat is not None:
                # Deleted meanwhile. It does not come back for a line.
                return True
            conversation = Conversation(conversation_id=conversation_id)
        if conversation.deferred_tool_requests is not None:
            return False
        # The server can stop between adding a line and keeping that it was added.
        there = {line.run for message in await self._whole(member_id, side_chat) if (line := cut_off_in(message))}
        for turn, line in waiting:
            if turn.run not in there:
                part = CutOffPart(content=line, source=OperatorSource(), run=turn.run)
                line_itself = ModelRequest(parts=[part], timestamp=datetime.now(UTC))
                conversation.messages += [*_as_typed(turn), line_itself]
        await store.save(conversation, scope=member_id)
        return True

    async def _tell_the_phone(self, member: Member) -> None:
        """One notification for all of a member's turns. Not told unless Apple took it: then again at a later look."""
        if not any(turn.cut_off and not turn.told for turn in self._read(member.id)):
            return
        if await self.push.answered(member, body=_CUT_OFF_ON_THE_PHONE):
            self.shown(member.id, waiting_too=True)

    async def _whole(self, member_id: str, side_chat: str | None) -> list[ModelMessage]:
        """The whole conversation, or this side chat, not the model's copy: a summary may have taken the place of
        a message there."""
        conversation_id = side_chat or member_id
        store = self.conversations.of(member_id)
        # See `_add_lines`. Kept as a second lock. BE-7.
        whole = await store.load(conversation_id, scope=member_id)  # pragma: no mutate
        return [] if whole is None else whole.messages

    def _line(self, turn: Begun) -> str:
        at = turn.at.astimezone(self.zone)
        when = _AT.in_(turn.language).format(day=day_and_month(at, turn.language), time=f'{at:%H:%M}')
        return (_LINE_AFTER_A_YES if turn.yes else _LINE).in_(turn.language).format(when=when)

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


def _as_typed(turn: Begun) -> list[ModelMessage]:
    """What the member typed, as the conversation keeps it: at its own time and under the id their app gave it."""
    messages: list[ModelMessage] = []
    for said in turn.said:
        message = ModelRequest(parts=[UserPromptPart(content=said.text, timestamp=turn.at)], timestamp=turn.at)
        set_ui_message_id(message, said.id)
        messages.append(message)
    return messages


def _saved(turn: Begun, messages: list[ModelMessage]) -> bool:
    """Whether the conversation holds this turn: the server stopped after saving it. Nothing else of the model's
    is added while a turn runs, and a line or a note is of no run."""
    return any(
        message.run_id is not None and message.timestamp is not None and message.timestamp >= turn.at
        for message in messages
    )
