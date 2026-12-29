"""The family service's side of the browser's gate (gate.py): a line to it for each task, over their own socket."""

import asyncio
import json
from typing import Any

from marcel_kit.gate import LARGEST_ORDER
from marcel_kit.sending import Sending

_BEGINS_WITHIN = 5.0
"""Seconds the gate has to open a door for a browser."""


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
        self._give({})
        held: list[Sending] = []
        used = False
        # More than one answer is due when an earlier step was broken off before it was read.
        while self._due:
            answer = _told(await self._reader.readline())
            self._due -= 1
            held += [Sending.heard(sending) for sending in answer['held']]
            used = answer['used']
        return held, used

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
