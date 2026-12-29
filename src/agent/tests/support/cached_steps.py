"""A scripted model for the per-message spending limit: each step calls the memory tool, and every step reports
the same usage, as a long conversation does: most of its tokens read from the prompt cache (AUDIT-2)."""

import json
from collections.abc import AsyncIterator

from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.usage import RequestUsage

# The model's name in the model library's price list, so the per-message dollar limit prices its steps.
PRICED_MODEL = 'claude-opus-5-5'


def cached_steps(steps: int, *, cached: int = 140_000, written: int = 0, tool: str = 'write_memory') -> FunctionModel:
    """Asks for `steps` memory writes (or for `tool`, without arguments), then answers. Each request reads `cached`
    tokens from the cache and writes `written` new ones. A streamed reply (the app's) carries the model's
    estimate of its usage instead."""
    made = 0

    def answer(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        nonlocal made
        made += 1
        usage = RequestUsage(
            input_tokens=cached + written,
            cache_read_tokens=cached,
            cache_write_tokens=written,
            output_tokens=50,
        )
        if made <= steps:
            arguments = {'content': f'note {made}'} if tool == 'write_memory' else {}
            return ModelResponse(parts=[ToolCallPart(tool, arguments)], usage=usage)
        return ModelResponse(parts=[TextPart('Done')], usage=usage)

    async def stream(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        nonlocal made
        made += 1
        if made <= steps:
            yield {0: DeltaToolCall(name='write_memory', json_args=json.dumps({'content': f'note {made}'}))}
        else:
            yield 'Done'

    return FunctionModel(answer, stream_function=stream, model_name=PRICED_MODEL)
