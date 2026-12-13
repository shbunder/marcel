"""Every answer is checked against the tool's declared shape before it leaves the service.

A wrong answer becomes an error that names only the place that is wrong, never the value:
the value may be a member's private data, and the error is read by the AI and may be logged.
"""

import functools
import inspect
from collections.abc import Callable
from typing import Any

from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter, ValidationError
from pydantic_core import PydanticSerializationError, to_json

from marcel_kit.declare import Declared


def checked(tool: Declared) -> Callable[..., Any]:
    """The tool's function, with its answer checked. Same name, arguments and docstring."""
    shape = TypeAdapter(tool.shape)
    function = tool.function

    if inspect.iscoroutinefunction(function):

        @functools.wraps(function)
        async def answer_async(*args: Any, **kwargs: Any) -> Any:
            return _check(tool, shape, await function(*args, **kwargs))

        return answer_async

    @functools.wraps(function)
    def answer(*args: Any, **kwargs: Any) -> Any:
        return _check(tool, shape, function(*args, **kwargs))

    return answer


def _check(tool: Declared, shape: TypeAdapter[Any], answer: Any) -> Any:
    """Checked as JSON, strictly: what the client would receive must fit the shape as declared."""
    try:
        shape.validate_json(to_json(answer), strict=True)
    except ValidationError as wrong:
        places = sorted(
            {'.'.join(str(part) for part in error['loc']) or 'the whole answer' for error in wrong.errors()}
        )
        raise ToolError(_message(tool, ', '.join(places))) from None
    except PydanticSerializationError:
        raise ToolError(_message(tool, 'the whole answer')) from None
    return answer


def _message(tool: Declared, places: str) -> str:
    message = f'{tool.name} gave an answer that does not fit its declared shape, at: {places}.'
    if tool.kind == 'writes':
        return f'{message} The change may already have happened: check before trying again.'
    return f'{message} It only reads, so nothing was changed.'
