"""The family service's side of the browser's gate (gate.py): a line to it for each task, over their own socket."""

import asyncio
import dataclasses
import json
from collections.abc import Collection, Sequence
from typing import Any

from marcel_kit.gate import LARGEST_ORDER
from marcel_kit.password import Learned, Seen
from marcel_kit.sending import Sending

_BEGINS_WITHIN = 5.0
"""Seconds the gate has to open a door for a browser."""


@dataclasses.dataclass(frozen=True)
class Report:
    """What the gate says of a task at a kept site (MAR-359), besides what it held. `learned`: what set-up's sendings
    held of the secrets, since the last report. `sent`: whether the password went out since the way was opened.
    `spoiled`: a sending broke the rules of the sign-in. `seen`: a page of the task may have shown the password.
    `armed`: whether the way for the sign-in still waits for a learned sending."""

    held: list[Sending]
    learned: list[Seen]
    sent: bool
    spoiled: bool
    seen: bool
    armed: bool


class Orders:
    """What the service asks and tells the gate about one browser. The gate forgets the browser when this closes."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, port: int, key: str) -> None:
        self._reader, self._writer = reader, writer
        self.port = port
        """The door this browser has at the gate."""
        self.key = key
        """The fingerprint of the gate's own key."""
        self._due = 0

    @classmethod
    async def to(cls, gate: str) -> 'Orders':
        """Begin a task. Raises OSError when no gate stands there, or it says nothing."""
        reader, writer = await asyncio.open_unix_connection(gate, limit=LARGEST_ORDER)
        try:
            async with asyncio.timeout(_BEGINS_WITHIN):
                return cls(reader, writer, **_told(await reader.readline()))
        except BaseException:
            writer.close()
            raise

    async def held(self) -> tuple[list[Sending], bool]:
        """What was held back since this was last asked, and whether the last yes was used. The yes, if any, stays."""
        held, answer = await self._answers()
        return held, answer['used']

    async def report(self) -> Report:
        """What the gate says of this task at a kept site, since it was last asked."""
        held, answer = await self._answers()
        learned = [Seen.heard(seen) for seen in answer.get('learned', [])]
        said = {name: bool(answer.get(name)) for name in ('sent', 'spoiled', 'seen', 'armed')}
        return Report(held, learned, **said)

    async def _answers(self) -> tuple[list[Sending], dict[str, Any]]:
        self._give({})
        held: list[Sending] = []
        learned: list[Any] = []
        # More than one answer is due when an earlier step was broken off before it was read.
        while True:
            answer = _told(await self._reader.readline())
            self._due -= 1
            held += [Sending.heard(sending) for sending in answer['held']]
            learned += answer.get('learned', [])
            if not self._due:
                return held, {**answer, 'learned': learned}

    def for_site(self, names: Collection[str], user: str, password: str) -> None:
        """Make this a task at a kept site, for good: nothing is asked any more, only a read goes, no page of another
        site is opened, and every answer is searched for the password."""
        self._give({'site': {'names': sorted(names), 'user': user, 'password': password}})

    def learn(self, **secrets: str) -> None:
        """Hold every sending, and say what each holds of these secrets (`stand_in`, `code`)."""
        self._give({'learn': secrets})

    def stop_learning(self) -> None:
        self._give({'learn': None})

    def open_way(self, sendings: Sequence[Learned], stand_in: str, seconds: float, code: str = '') -> None:
        """Let these learned sendings go, each once, in their order, for so many seconds: the password where the
        stand-in is, in the one that carries it."""
        told = [learned.told() for learned in sendings]
        self._give({'arm': {'sendings': told, 'stand_in': stand_in, 'for': seconds, 'code': code}})

    def close_way(self) -> None:
        self._give({'arm': None})

    def code(self, code: str) -> None:
        """The code the member typed, which may go only in the learned code sending."""
        self._give({'code': code})

    def yes(self, sending: Sending) -> None:
        """Let this go, once."""
        self._give({'yes': sending.told()})

    def no_more(self) -> None:
        """Take back a yes that was not used."""
        self._give({'yes': None})

    def _give(self, order: dict[str, Any]) -> None:
        self._writer.write(json.dumps(order).encode() + b'\n')
        self._due += 1

    @property
    def closed(self) -> bool:
        """Whether the gate has gone, or this was closed."""
        return self._reader.at_eof() or self._writer.is_closing()

    def close(self) -> None:
        self._writer.close()


def _told(line: bytes) -> dict[str, Any]:
    if not line:
        raise ConnectionResetError('the gate has gone')
    return json.loads(line)
