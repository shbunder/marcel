"""A tool as it is served: handed its caller, and its answer checked before it leaves the service.

A tool that takes a parameter typed `Caller` is handed the member the call is made for, as the
door let it in (caller.py). That parameter is taken out of what the AI sees, so the AI can
neither see nor choose it. Called directly, as in a family's own tests, the tool is an ordinary
function: pass a `Caller` like any other argument.

A tool runs only when the calling member's connection to its connector is on: the connector is for them
(connections.py decides, with or without a sign-in), and a connector with a sign-in has theirs. The
tool is handed their sign-in, with the entries of the connector's lists, in a parameter typed
`SignIn`, hidden from the AI in the same way, and its connector's data folder in a parameter typed
`Folder`: the member's own on a connector a member connects, the family's otherwise. A connector
with lists and no sign-in is on once one of the member's lists has an entry.
When the connection is not on, the tool does not run: the answer is an error with a sentence the
AI can pass on ("Admin is for the owner only.", "ben has not connected Vault yet"), and in its
`_meta`, under `marcel/notConnected`, the connection, its state and, if it stopped, when and why.
A tool that raises `SignInRefused` marks the member's sign-in as stopped, and is answered the
same way: but only while that sign-in is still the one the call was given. A sign-in given since
the call began is left on. When the service's key cannot open the member's kept sign-ins, the tool does not run
either: the answer says so plainly, and the file's path goes to the server's log alone.

Every answer is checked against the tool's declared shape. A wrong answer becomes an error that
names only the place that is wrong, never the value: the value may be a member's private data,
and the error is read by the AI and may be logged.
"""

import base64
import functools
import inspect
from collections.abc import Callable
from typing import Any

import anyio
import mcp.types as mt
from fastmcp.exceptions import ToolError
from fastmcp.tools import ToolResult
from pydantic import TypeAdapter, ValidationError
from pydantic_core import PydanticSerializationError, to_json

from marcel_kit.caller import calling
from marcel_kit.connections import KEY_CHANGED, Look, folder, key_changed, look, meet, sentence, stop
from marcel_kit.declare import Connector, Declared, Picture
from marcel_kit.kept import Keep, KeyChangedError
from marcel_kit.signins import Form, SignInRefused


def checked(connector: Connector, tool: Declared, keep: Keep | None) -> Callable[..., Any]:
    """The tool's function as served: same name and docstring, what it asks for handed in, its answer checked.

    A plain (not async) tool runs in a worker thread, as the MCP library runs one, so it never holds up the others.
    """
    shape = TypeAdapter(tool.shape)
    function = tool.function

    @functools.wraps(function)
    async def answer(**kwargs: Any) -> Any:
        seen = _looked(connector, keep)
        if isinstance(seen, ToolResult):
            return seen
        try:
            handed = await _hand(connector, tool, keep, kwargs, seen)
            if inspect.iscoroutinefunction(function):
                result = await function(**handed)
            else:
                result = await anyio.to_thread.run_sync(functools.partial(function, **handed))
        except SignInRefused as refused:
            return _stopped(connector, tool, keep, refused, seen)
        return _check(tool, shape, result)

    return _without_hidden(answer, tool)


def _looked(connector: Connector, keep: Keep | None) -> Look | ToolResult:
    """The calling member's connection as it stands, or, when it is not on, or cannot be read, the answer instead."""
    caller = calling()
    try:
        meet(caller, keep)
        seen = look(connector, caller, keep)
    except KeyChangedError as error:
        key_changed(error)
        return ToolResult(f'{connector.name} {KEY_CHANGED} Nothing was done.', is_error=True)
    if seen.state != 'on':
        return _not_connected(connector, seen, sentence(connector, caller, seen))
    return seen


async def _hand(
    connector: Connector, tool: Declared, keep: Keep | None, kwargs: dict[str, Any], seen: Look
) -> dict[str, Any]:
    """The arguments the tool runs with. The client is built for this call alone, from the sign-in it was seen with.

    It may raise SignInRefused.
    """
    caller = calling()
    hidden: dict[str | None, Any] = {tool.caller: caller, tool.sign_in: seen.sign_in}
    if tool.folder is not None:
        hidden[tool.folder] = folder(connector, caller, keep)
    if tool.client is not None:
        hidden[tool.client] = await connector.open(seen.sign_in)
    return {**kwargs, **{name: value for name, value in hidden.items() if name is not None}}


def _stopped(connector: Connector, tool: Declared, keep: Keep | None, refused: SignInRefused, seen: Look) -> ToolResult:
    if not isinstance(connector.sign_in, Form):
        raise ToolError(f'{tool.name} said a sign-in was refused, but {connector.name} has no sign-in: {refused}')
    caller = calling()
    stop(connector, caller, keep, str(refused), given=seen.values)
    again = look(connector, caller, keep)
    if again.state == 'on':
        # Signed in again since this call began: the refusal was for the old values, and the new ones stay on.
        return ToolResult(
            f'{connector.name} refused the sign-in this call used, and {caller.member} has signed in again since. '
            'Nothing was done.',
            is_error=True,
        )
    return _not_connected(connector, again, sentence(connector, caller, again))


def _not_connected(connector: Connector, seen: Look, said: str) -> ToolResult:
    connection = {'connection': connector.id, 'state': seen.state, 'stopped': seen.stopped}
    return ToolResult(f'{said} Nothing was done.', meta={'marcel/notConnected': connection}, is_error=True)


def _without_hidden(served: Callable[..., Any], tool: Declared) -> Callable[..., Any]:
    """What the AI sees of the tool's arguments: all of them but what the kit hands the tool."""
    hidden = {tool.caller, tool.sign_in, tool.client, tool.folder}
    signature = inspect.signature(served)
    served.__signature__ = signature.replace(  # type: ignore[attr-defined]
        parameters=[parameter for name, parameter in signature.parameters.items() if name not in hidden]
    )
    served.__annotations__ = {name: hint for name, hint in served.__annotations__.items() if name not in hidden}
    return served


def _check(tool: Declared, shape: TypeAdapter[Any], answer: Any) -> Any:
    """Checked as JSON, strictly: what the client would receive must fit the shape as declared."""
    if issubclass(tool.shape, Picture):
        return _picture(tool, answer)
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


def _picture(tool: Declared, answer: Any) -> ToolResult:
    if not isinstance(answer, Picture):
        raise ToolError(_message(tool, 'the whole answer'))
    said = answer.model_dump(mode='json')
    picture = mt.ImageContent(type='image', data=base64.b64encode(answer.png).decode(), mime_type='image/png')
    # In words too: a client that is given a picture may look at nothing but the content.
    return ToolResult(
        content=[picture, mt.TextContent(type='text', text=to_json(said).decode())], structured_content=said
    )


def _message(tool: Declared, places: str) -> str:
    message = f'{tool.name} gave an answer that does not fit its declared shape, at: {places}.'
    if tool.kind == 'writes':
        return f'{message} The change may already have happened: check before trying again.'
    return f'{message} It only reads, so nothing was changed.'
