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

A connection's lists (`<connection>.lists`) are changed with three more requests, each answered
200 {"connection": <connection>}; a new entry the list's check refuses is answered 422 as above:

    POST /connections/<id>/lists/<list>/entries                  {"name": "Work", "value": "..."}
    POST /connections/<id>/lists/<list>/entries/<entry>/rename   {"name": "Office"}
    POST /connections/<id>/lists/<list>/entries/<entry>/remove   {}

The entries are the member's own: another member's entry does not exist for them (404).

Anything else is `{"error": "<what is wrong>"}`: 401 without a note or token the door accepts,
404 for a connection that does not exist, 403 for one the member may not have, 400 for a request
that does not fit, 500 when the service's key cannot open the member's kept sign-ins (the file's
path goes to the server's log alone). No answer ever holds a value the member gave in a sign-in
or as a secret entry: no secret ever comes back.
"""

import re
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from marcel_kit.caller import Caller, Door
from marcel_kit.connections import (
    KEY_CHANGED,
    Look,
    NotAccepted,
    add_entry,
    fields_for,
    key_changed,
    look,
    meet,
    remove_entry,
    rename_entry,
    sign_in,
    switch_off,
)
from marcel_kit.declare import Connector, Service
from marcel_kit.kept import Keep, KeyChangedError
from marcel_kit.signins import Entries, Form, SignInRefused

Handler = Callable[[Request, Caller], Awaitable[dict[str, Any]]]
WHO = 'who is calling? Send a signed note from marcel-agent or a personal token'
NOT_AN_OBJECT = 'the body must be a JSON object'
AUTHORIZATION = 'authorization'
BEARER = re.compile(r'bearer (\S+)', re.IGNORECASE)
POST = ['POST']


def routes(service: Service, door: Door, keep: Keep | None) -> list[Route]:
    connectors = {connector.id: connector for connector in service.connectors}

    def connector_of(request: Request) -> Connector:
        wanted = request.path_params['id']
        if wanted not in connectors:
            raise NotAccepted(404, f'there is no connection {wanted!r}')
        return connectors[wanted]

    async def listing(_: Request, caller: Caller) -> dict[str, Any]:
        return {'connections': [shown(connector, caller, keep) for connector in service.connectors]}

    async def signing_in(request: Request, caller: Caller) -> dict[str, Any]:
        connector = connector_of(request)
        await sign_in(connector, caller, keep, (await _body(request)).get('values'))
        return {'connection': shown(connector, caller, keep)}

    async def switching_off(request: Request, caller: Caller) -> dict[str, Any]:
        connector = connector_of(request)
        forget = (await _body(request)).get('forget', False)
        if not isinstance(forget, bool):
            raise NotAccepted(400, 'forget must be true or false')
        await switch_off(connector, caller, keep, forget)
        return {'connection': shown(connector, caller, keep)}

    async def adding(request: Request, caller: Caller) -> dict[str, Any]:
        connector = connector_of(request)
        await add_entry(connector, caller, keep, request.path_params['list'], await _body(request))
        return {'connection': shown(connector, caller, keep)}

    async def renaming(request: Request, caller: Caller) -> dict[str, Any]:
        connector, params = connector_of(request), request.path_params
        rename_entry(connector, caller, keep, params['list'], params['entry'], (await _body(request)).get('name'))
        return {'connection': shown(connector, caller, keep)}

    async def removing(request: Request, caller: Caller) -> dict[str, Any]:
        connector, params = connector_of(request), request.path_params
        remove_entry(connector, caller, keep, params['list'], params['entry'])
        return {'connection': shown(connector, caller, keep)}

    entries = '/connections/{id}/lists/{list}/entries'
    own = [
        Route(screen.path, _answered(screen.handle, door, keep, app_only=True), methods=[screen.method])
        for connector in service.connectors
        for screen in connector.screens
    ]
    return [
        *own,
        Route('/connections', _answered(listing, door, keep)),  # GET, as for every route not told otherwise
        Route('/connections/{id}/sign-in', _answered(signing_in, door, keep), methods=POST),
        Route('/connections/{id}/switch-off', _answered(switching_off, door, keep), methods=POST),
        Route(entries, _answered(adding, door, keep), methods=POST),
        Route(entries + '/{entry}/rename', _answered(renaming, door, keep), methods=POST),
        Route(entries + '/{entry}/remove', _answered(removing, door, keep), methods=POST),
    ]


def _answered(
    handle: Handler, door: Door, keep: Keep | None, *, app_only: bool = False
) -> Callable[[Request], Awaitable[JSONResponse]]:
    """Let in only a caller the door accepts, write down that the service met them, and answer in JSON. `app_only`:
    a screen a personal token cannot use, nor a child (MAR-359)."""

    async def endpoint(request: Request) -> JSONResponse:
        tokens = [found[1] for header in request.headers.getlist(AUTHORIZATION) if (found := BEARER.fullmatch(header))]
        access = await door.verify_token(tokens[0]) if tokens else None
        if access is None:
            return JSONResponse({'error': WHO}, status_code=401)
        caller = Caller(access.claims['sub'], access.claims['role'])
        if app_only and (refused := _not_for(caller, access.claims.get('by'))):
            return JSONResponse(refused, status_code=403)
        try:
            meet(caller, keep)
            return JSONResponse(await handle(request, caller))
        except NotAccepted as no:
            return JSONResponse({'error': str(no)}, status_code=no.status)
        except SignInRefused as refused:
            why = {} if refused.why is None else {'why': refused.why}
            return JSONResponse({'refused': str(refused), **why}, status_code=422)
        except KeyChangedError as error:
            key_changed(error)
            return JSONResponse({'error': f'The service {KEY_CHANGED}'}, status_code=500)

    return endpoint


APP_ONLY = 'only the app can use this screen: a password is typed there, and a personal token never sees it'
ADULTS_ONLY = 'only an adult can keep a password for a site'


def _not_for(caller: Caller, by: object) -> dict[str, str] | None:
    """Why a screen of the app alone is refused to this caller, or None."""
    if by != 'note':
        return {'error': APP_ONLY, 'why': 'app-only'}
    if caller.role == 'child':
        return {'error': ADULTS_ONLY, 'why': 'adults-only'}
    return None


async def body_of(request: Request) -> dict[str, Any]:
    """The JSON object a request brings. Raises NotAccepted when it is not one."""
    return await _body(request)


async def _body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        raise NotAccepted(400, NOT_AN_OBJECT) from None
    if not isinstance(body, dict):
        raise NotAccepted(400, NOT_AN_OBJECT)
    return body


def shown(connector: Connector, caller: Caller, keep: Keep | None) -> dict[str, Any]:
    """One connection as the app shows it to this member. Never a sign-in's values, nor a secret list's."""
    seen = look(connector, caller, keep)
    return {
        'id': connector.id,
        'name': connector.name,
        'description': connector.description,
        'for': connector.for_,
        'icon': connector.icon,
        'state': seen.state,
        'stopped': seen.stopped,
        'reads': [{'tool': tool.name, 'summary': tool.summary} for tool in connector.tools if tool.kind == 'reads'],
        'writes': [{'tool': tool.name, 'summary': tool.summary} for tool in connector.tools if tool.kind == 'writes'],
        'signIn': _sign_in(connector, caller),
        # Only on the browser's, for an adult: the sites a member keeps a password for (MAR-359).
        **({'sites': True} if connector.screens and caller.role != 'child' else {}),
        'lists': [_list(listed, seen) for listed in connector.lists],
    }


def _list(listed: Entries, seen: Look) -> dict[str, Any]:
    """One list as the app shows it: what it is for, and its entries, a secret value never."""
    value = {
        'label': listed.value,
        'help': listed.value_help,
        'example': listed.example,
        'link': listed.link,
        'secret': listed.secret,
    }
    entries = [
        {'id': entry.id, 'name': entry.name, 'value': None if listed.secret else entry.value}
        for entry in seen.lists.get(listed.id, ())
    ]
    return {
        'id': listed.id,
        'label': listed.label,
        'help': listed.help,
        'value': value,
        'entries': entries,
    }


def _sign_in(connector: Connector, caller: Caller) -> dict[str, Any]:
    form = connector.sign_in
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
