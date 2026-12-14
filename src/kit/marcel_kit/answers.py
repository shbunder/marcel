"""A tool as it is served: handed its caller, and its answer checked before it leaves the service.

A tool that takes a parameter typed `Caller` is handed the member the call is made for, as the
door let it in (caller.py). That parameter is taken out of what the AI sees, so the AI can
neither see nor choose it. Called directly, as in a family's own tests, the tool is an ordinary
function: pass a `Caller` like any other argument.

Every answer is checked against the tool's declared shape. A wrong answer becomes an error that
names only the place that is wrong, never the value: the value may be a member's private data,
and the error is read by the AI and may be logged.
"""

import functools
import inspect
from collections.abc import Callable
from typing import Any

from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter, ValidationError
from pydantic_core import PydanticSerializationError, to_json

from marcel_kit.caller import calling
from marcel_kit.declare import Declared


def checked(tool: Declared) -> Callable[..., Any]:
    """The tool's function as served: same name and docstring, its caller handed in, its answer checked."""
    shape = TypeAdapter(tool.shape)
    function = tool.function

    def handed(kwargs: dict[str, Any]) -> dict[str, Any]:
        return kwargs if tool.caller is None else {**kwargs, tool.caller: calling()}

    if inspect.iscoroutinefunction(function):

        @functools.wraps(function)
        async def answer_async(**kwargs: Any) -> Any:
            return _check(tool, shape, await function(**handed(kwargs)))

        return _without_caller(answer_async, tool.caller)

    @functools.wraps(function)
    def answer(**kwargs: Any) -> Any:
        return _check(tool, shape, function(**handed(kwargs)))

    return _without_caller(answer, tool.caller)


def _without_caller(served: Callable[..., Any], caller: str | None) -> Callable[..., Any]:
    """What the AI sees of the tool's arguments: all of them but the caller."""
    signature = inspect.signature(served)
    served.__signature__ = signature.replace(  # type: ignore[attr-defined]
        parameters=[parameter for name, parameter in signature.parameters.items() if name != caller]
    )
    served.__annotations__ = {name: hint for name, hint in served.__annotations__.items() if name != caller}
    return served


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
