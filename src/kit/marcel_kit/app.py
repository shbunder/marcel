"""The service as one web app: an MCP address per group, one for everything, and /health.

Each address is its own FastMCP server over streamable HTTP, so a client that adds only
`/mcp/media` sees only the media tools. What travels (see `meta` and `description` below):

- Standard MCP wherever it exists: the tool's title, the four hints, the output schema.
- Marcel's additions in the tool's `_meta`, under `marcel/`. Other clients ignore them.
- The service's own description in the `experimental` capability, under `marcel/kit`. The
  library cannot put `_meta` on serverInfo or on the initialize result, and the newer
  `extensions` capability is dropped on connections that use the older handshake (which
  Claude's apps use today). `experimental` reaches every client, in either protocol era.
"""

import contextlib
from collections.abc import AsyncGenerator, Sequence
from typing import Any

import mcp.types as mt
from fastmcp import FastMCP
from fastmcp.tools import Tool
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from marcel_kit.answers import checked
from marcel_kit.caller import Door
from marcel_kit.declare import Declared, Group, Service

DESCRIPTION = 'marcel/kit'


def build_app(service: Service, door: Door) -> Starlette:
    """Every MCP address checks its caller at the same door. /health answers anyone."""
    addresses = {'/mcp': _server(service, service.groups, door).http_app(path='/mcp')}
    for group in service.groups:
        path = f'/mcp/{group.id}'
        addresses[path] = _server(service, [group], door).http_app(path=path)

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncGenerator[None]:
        async with contextlib.AsyncExitStack() as stack:
            for address in addresses.values():
                await stack.enter_async_context(address.router.lifespan_context(address))
            yield

    routes = [Route('/health', _health), *(Route(path, address) for path, address in addresses.items())]
    return Starlette(routes=routes, lifespan=lifespan)


async def _health(_: Request) -> JSONResponse:
    return JSONResponse({'status': 'ok'})


def _server(service: Service, groups: Sequence[Group], door: Door) -> FastMCP:
    server = FastMCP(service.name, auth=door, experimental_capabilities={DESCRIPTION: description(service, groups)})
    for group in groups:
        for tool in group.tools:
            server.add_tool(
                Tool.from_function(
                    checked(tool),
                    title=tool.title,
                    description=tool.description,
                    annotations=mt.ToolAnnotations(
                        read_only_hint=tool.kind == 'reads',
                        destructive_hint=tool.destructive,
                        idempotent_hint=tool.idempotent,
                        open_world_hint=tool.open_world,
                    ),
                    meta=meta(group, tool),
                )
            )
    return server


def description(service: Service, groups: Sequence[Group]) -> dict[str, Any]:
    """What the service says about itself at one address: the kit version and the groups there."""
    return {
        'kit': service.kit,
        'groups': [
            {
                'id': group.id,
                'description': group.description,
                'for': group.for_,
                'main': group.main,
                'optIn': group.opt_in,
            }
            for group in groups
        ],
    }


def meta(group: Group, tool: Declared) -> dict[str, Any]:
    """Marcel's additions to one tool. A reading tool carries no question, so none is sent."""
    added: dict[str, Any] = {
        'marcel/summary': tool.summary,
        'marcel/group': group.id,
        'marcel/for': group.for_,
        'marcel/startsLoaded': tool.starts_loaded,
    }
    if tool.kind == 'writes':
        added |= {'marcel/asks': tool.asks, 'marcel/button': tool.button, 'marcel/mayStand': tool.may_stand}
    return added
