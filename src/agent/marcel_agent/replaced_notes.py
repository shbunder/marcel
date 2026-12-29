"""What a write took out of a member's notes is shown to Marcel (MAR-350).

The library's answer to a replacement says only "updated". Marcel sometimes replaced a whole note by a fact on
something else, and nothing told it that the old fact was gone. The words are in the tool's answer and not in the
fixed instructions, so every kept conversation gets them and its start stays as it was.
"""

from dataclasses import dataclass
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition

WRITE_BACK = (
    'The text in taken_out is no longer in this file. If it held anything that is still true and that the new text '
    'does not say, add that back now. Never add back what the member asked you to forget or said is wrong.'
)


@dataclass(kw_only=True)
class ShowWhatWasTakenOut(AbstractCapability[Any]):
    """Adds to the answer of a replacement the text it took out. A removal without new text is meant, so its answer
    stays as it is. One part of a note is forgotten by writing the rest as new text, which looks the same as a fact
    lost by accident: only Marcel knows which it is, so the words name what is never written back."""

    async def after_tool_execute(
        self, ctx: RunContext[Any], *, call: ToolCallPart, tool_def: ToolDefinition, args: Any, result: Any
    ) -> Any:
        if tool_def.name != 'write_memory':
            return result
        old, new = args.get('old_text'), args['content'].strip()
        if not old or not new or old.strip() in new:
            return result
        return {**result, 'taken_out': old, 'check': WRITE_BACK}
