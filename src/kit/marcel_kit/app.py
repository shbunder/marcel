"""The service as one web app: an MCP address per connector, one for everything, the app's
connection screens (/connections, see screens.py) and /health.

Each address is its own FastMCP server over streamable HTTP, so a client that adds only
`/mcp/media` sees only the media tools. What travels (see `meta` and `description` below):

- Standard MCP wherever it exists: the tool's title, the four hints, the output schema, and
  the address's `instructions`: what each connector there is for, one line each. The
  connector's PNG is the address's icon (`icons` on serverInfo), sent whole, as a `data:` address:
  a client has nothing to fetch, and nothing is served without a token. On MCP 2026-07-28 the
  library puts serverInfo, icon included, in every answer, so a PNG should be small.
- Marcel's additions in the tool's `_meta`, under `marcel/`. Other clients ignore them.
- The service's own description in the `experimental` capability, under `marcel/kit`. The
  library cannot put `_meta` on serverInfo or on the initialize result, and the newer
  `extensions` capability is dropped on connections that use the older handshake (which
  Claude's apps use today). `experimental` reaches every client, in either protocol era.
"""

import base64
import contextlib
import typing
from collections.abc import AsyncGenerator, Sequence
from dataclasses import asdict
from typing import Any

import anyio
import mcp.types as mt
from fastmcp import FastMCP
from fastmcp.tools import Tool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from marcel_kit import screens
from marcel_kit.answers import checked
from marcel_kit.caller import Door
from marcel_kit.clock import Clock
from marcel_kit.declare import Connector, Declared, Helper, Service
from marcel_kit.kept import Keep
from marcel_kit.tasks import Background

DESCRIPTION = 'marcel/kit'


def build_app(service: Service, door: Door, keep: Keep | None = None, clock: Clock | None = None) -> Starlette:
    """Every MCP address and the connection screens check their caller at the same door. /health answers anyone.

    The connectors' tasks run on `clock` while the app is up. Without a clock, none runs.
    """
    served = {'/mcp': service.connectors, **{f'/mcp/{connector.id}': [connector] for connector in service.connectors}}
    addresses = {
        path: _server(service, connectors, door, keep).http_app(path=path) for path, connectors in served.items()
    }

    background = _background(service, keep, clock)

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncGenerator[None]:
        async with contextlib.AsyncExitStack() as stack:
            for address in addresses.values():
                await stack.enter_async_context(address.router.lifespan_context(address))
            async with anyio.create_task_group() as group:
                if background is not None:
                    group.start_soon(background.run)
                yield
                group.cancel_scope.cancel()

    async def health(_: Request) -> JSONResponse:
        """{"status": "ok"}, and with tasks running, a row per task and member (see tasks.py)."""
        tasks = {} if background is None else {'tasks': background.health()}
        return JSONResponse({'status': 'ok', **tasks})

    routes = [
        Route('/health', health),
        *screens.routes(service, door, keep),
        *(Route(path, address) for path, address in addresses.items()),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


def _background(service: Service, keep: Keep | None, clock: Clock | None) -> Background | None:
    """The connectors' tasks, if there are any and a clock to run them on."""
    if clock is None or not any(connector.tasks for connector in service.connectors):
        return None
    # Only tells the type checker what Service.app already made sure of: a service with tasks has a keep. KIT-13.
    return Background(service, typing.cast(Keep, keep), clock)  # pragma: no mutate


def _server(service: Service, connectors: Sequence[Connector], door: Door, keep: Keep | None) -> FastMCP:
    server = FastMCP(
        service.name,
        instructions=instructions(connectors),
        icons=icons(connectors),
        auth=door,
        experimental_capabilities={DESCRIPTION: description(service, connectors)},
    )
    for connector in connectors:
        for tool in connector.tools:
            server.add_tool(
                Tool.from_function(
                    checked(connector, tool, keep),
                    title=tool.title,
                    description=tool.description,
                    annotations=mt.ToolAnnotations(
                        read_only_hint=tool.kind == 'reads',
                        destructive_hint=tool.destructive,
                        idempotent_hint=tool.idempotent,
                        open_world_hint=tool.open_world,
                    ),
                    meta=meta(connector, tool),
                )
            )
    return server


def instructions(connectors: Sequence[Connector]) -> str:
    """The standard MCP instructions at one address: what each connector there is for, one line each."""
    return '\n'.join(f'{connector.name}: {connector.description}' for connector in connectors)


def icons(connectors: Sequence[Connector]) -> list[mt.Icon]:
    """The standard MCP icon of one address: its connector's PNG.

    The address for everything has one icon too, as the standard's list is for one picture in
    several sizes: that of the main connector, or without one, of the first.
    """
    shown = sorted(connectors, key=lambda connector: not connector.main)[:1]
    return [
        mt.Icon(src=f'data:image/png;base64,{base64.b64encode(connector.png).decode()}', mime_type='image/png')
        for connector in shown
    ]


def description(service: Service, connectors: Sequence[Connector]) -> dict[str, Any]:
    """What the service says about itself at one address: the kit version and the connectors there."""
    return {
        'kit': service.kit,
        'groups': [
            {
                'id': connector.id,
                'description': connector.description,
                'for': connector.for_,
                'main': connector.main,
                'optIn': connector.opt_in,
                **({} if connector.helper is None else {'helper': _helper(connector.helper)}),
            }
            for connector in connectors
        ],
    }


def meta(connector: Connector, tool: Declared) -> dict[str, Any]:
    """Marcel's additions to one tool. A reading tool carries no question, so none is sent."""
    added: dict[str, Any] = {
        'marcel/summary': tool.summary,
        'marcel/group': connector.id,
        'marcel/for': connector.for_,
        'marcel/startsLoaded': tool.starts_loaded,
    }
    if tool.own_source:
        added['marcel/ownSource'] = True
    if tool.kind == 'writes':
        added |= {'marcel/asks': tool.asks, 'marcel/button': tool.button, 'marcel/mayStand': tool.may_stand}
    return added


def _helper(helper: Helper) -> dict[str, str]:
    """A helper as clients read it: `starts` only where there is such a step (MAR-359)."""
    return {name: value for name, value in asdict(helper).items() if value is not None}
