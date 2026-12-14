"""What the app's connection screens ask the service, over plain web requests outside MCP.

The AI cannot reach these: they are not MCP tools. marcel-agent relays them from the app, with its
signed note for the member (a member's own Claude may use their personal token). The note, never
the request, decides whose connections these are. Every answer is JSON:

    GET  /connections                     -> 200 {"connections": [<connection>, ...]}
    POST /connections/<id>/sign-in        {"values": {"<field>": "<text>", ...}}
                                          -> 200 {"connection": <connection>}
                                          -> 422 {"refused": "<the outside's reason>"}
    POST /connections/<id>/switch-off     {"forget": true}   (forget may be left out: false)
                                          -> 200 {"connection": <connection>}

Anything else is `{"error": "<what is wrong>"}`: 401 without a note or token the door accepts,
404 for a connection that does not exist, 403 for one the member may not have, 400 for a request
that does not fit, 500 when the service's key cannot open the member's kept sign-ins (the file's
path goes to the server's log alone). No answer ever holds a value the member gave: no secret
ever comes back.
"""

import re
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from marcel_kit.caller import Caller, Door
from marcel_kit.connections import KEY_CHANGED, NotAccepted, fields_for, key_changed, look, sign_in, switch_off
from marcel_kit.declare import Group, Service
from marcel_kit.kept import Keep, KeyChangedError
from marcel_kit.signins import Form, SignInRefused

Handler = Callable[[Request, Caller], Awaitable[dict[str, Any]]]
WHO = 'who is calling? Send a signed note from marcel-agent or a personal token'
NOT_AN_OBJECT = 'the body must be a JSON object'
AUTHORIZATION = 'authorization'
BEARER = re.compile(r'bearer (\S+)', re.IGNORECASE)
POST = ['POST']


def routes(service: Service, door: Door, keep: Keep | None) -> list[Route]:
    groups = {group.id: group for group in service.groups}

    def group_of(request: Request) -> Group:
        wanted = request.path_params['id']
        if wanted not in groups:
            raise NotAccepted(404, f'there is no connection {wanted!r}')
        return groups[wanted]

    async def listing(_: Request, caller: Caller) -> dict[str, Any]:
        return {'connections': [shown(group, caller, keep) for group in service.groups]}

    async def signing_in(request: Request, caller: Caller) -> dict[str, Any]:
        group = group_of(request)
        await sign_in(group, caller, keep, (await _body(request)).get('values'))
        return {'connection': shown(group, caller, keep)}

    async def switching_off(request: Request, caller: Caller) -> dict[str, Any]:
        group = group_of(request)
        forget = (await _body(request)).get('forget', False)
        if not isinstance(forget, bool):
            raise NotAccepted(400, 'forget must be true or false')
        await switch_off(group, caller, keep, forget)
        return {'connection': shown(group, caller, keep)}

    return [
        Route('/connections', _answered(listing, door)),  # GET, as for every route not told otherwise
        Route('/connections/{id}/sign-in', _answered(signing_in, door), methods=POST),
        Route('/connections/{id}/switch-off', _answered(switching_off, door), methods=POST),
    ]


def _answered(handle: Handler, door: Door) -> Callable[[Request], Awaitable[JSONResponse]]:
    """Let in only a caller the door accepts, and turn every outcome into a JSON answer."""

    async def endpoint(request: Request) -> JSONResponse:
        tokens = [found[1] for header in request.headers.getlist(AUTHORIZATION) if (found := BEARER.fullmatch(header))]
        access = await door.verify_token(tokens[0]) if tokens else None
        if access is None:
            return JSONResponse({'error': WHO}, status_code=401)
        try:
            return JSONResponse(await handle(request, Caller(access.claims['sub'], access.claims['role'])))
        except NotAccepted as no:
            return JSONResponse({'error': str(no)}, status_code=no.status)
        except SignInRefused as refused:
            return JSONResponse({'refused': str(refused)}, status_code=422)
        except KeyChangedError as error:
            key_changed(error)
            return JSONResponse({'error': f'The service {KEY_CHANGED}'}, status_code=500)

    return endpoint


async def _body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        raise NotAccepted(400, NOT_AN_OBJECT) from None
    if not isinstance(body, dict):
        raise NotAccepted(400, NOT_AN_OBJECT)
    return body


def shown(group: Group, caller: Caller, keep: Keep | None) -> dict[str, Any]:
    """One connection as the app shows it to this member. Never the values they gave."""
    seen = look(group, caller, keep)
    return {
        'id': group.id,
        'name': group.name,
        'description': group.description,
        'for': group.for_,
        'icon': group.icon,
        'state': seen.state,
        'stopped': seen.stopped,
        'reads': [{'tool': tool.name, 'summary': tool.summary} for tool in group.tools if tool.kind == 'reads'],
        'writes': [{'tool': tool.name, 'summary': tool.summary} for tool in group.tools if tool.kind == 'writes'],
        'signIn': _sign_in(group, caller),
    }


def _sign_in(group: Group, caller: Caller) -> dict[str, Any]:
    form = group.sign_in
    if not isinstance(form, Form):
        return {'kind': 'none' if form is None else 'oauth'}
    fields = [
        {
            'name': entry.name,
            'label': entry.label,
            'help': entry.help,
            'example': entry.example,
            'link': entry.link,
            'secret': entry.secret,
            'per': entry.per,
        }
        for entry in fields_for(form, caller)
    ]
    return {'kind': 'form', 'fields': fields}
