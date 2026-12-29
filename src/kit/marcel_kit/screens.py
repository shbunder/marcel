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

The words come in the language of the request's `Accept-Language`, English or Dutch: the kit's own
sentences, and the family's where they gave `Words` (words.py). A plain text of theirs, and the
outside's reason, stand as they are.
"""

import re
from collections.abc import Awaitable, Callable, Sequence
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
from marcel_kit.words import Words, in_both, in_language, wanted

Handler = Callable[[Request, Caller], Awaitable[dict[str, Any]]]
WHO = Words(
    en='who is calling? Send a signed note from marcel-agent or a personal token',
    nl='wie vraagt dit? Stuur een ondertekend briefje van marcel-agent of een persoonlijk token',
)
NOT_AN_OBJECT = Words(en='the body must be a JSON object', nl='de inhoud moet een JSON-object zijn')
NO_FORGET = Words(en='forget must be true or false', nl='forget moet true of false zijn')
THE_KEY_CHANGED = in_both('The service {changed}', 'De dienst {changed}', changed=KEY_CHANGED)
ACCEPT_LANGUAGE = 'accept-language'
AUTHORIZATION = 'authorization'
BEARER = re.compile(r'bearer (\S+)', re.IGNORECASE)
POST = ['POST']


def routes(service: Service, door: Door, keep: Keep | None) -> list[Route]:
    connectors = {connector.id: connector for connector in service.connectors}

    def connector_of(request: Request) -> Connector:
        asked = request.path_params['id']
        if asked not in connectors:
            none = in_both('there is no connection {id!r}', 'er is geen verbinding {id!r}', id=asked)
            raise NotAccepted(404, none)
        return connectors[asked]

    async def listing(request: Request, caller: Caller) -> dict[str, Any]:
        languages = _languages(request)
        return {'connections': [shown(connector, caller, keep, languages) for connector in service.connectors]}

    async def signing_in(request: Request, caller: Caller) -> dict[str, Any]:
        connector = connector_of(request)
        await sign_in(connector, caller, keep, (await _body(request)).get('values'))
        return {'connection': shown(connector, caller, keep, _languages(request))}

    async def switching_off(request: Request, caller: Caller) -> dict[str, Any]:
        connector = connector_of(request)
        forget = (await _body(request)).get('forget', False)
        if not isinstance(forget, bool):
            raise NotAccepted(400, NO_FORGET)
        await switch_off(connector, caller, keep, forget)
        return {'connection': shown(connector, caller, keep, _languages(request))}

    async def adding(request: Request, caller: Caller) -> dict[str, Any]:
        connector = connector_of(request)
        await add_entry(connector, caller, keep, request.path_params['list'], await _body(request))
        return {'connection': shown(connector, caller, keep, _languages(request))}

    async def renaming(request: Request, caller: Caller) -> dict[str, Any]:
        connector, params = connector_of(request), request.path_params
        rename_entry(connector, caller, keep, params['list'], params['entry'], (await _body(request)).get('name'))
        return {'connection': shown(connector, caller, keep, _languages(request))}

    async def removing(request: Request, caller: Caller) -> dict[str, Any]:
        connector, params = connector_of(request), request.path_params
        remove_entry(connector, caller, keep, params['list'], params['entry'])
        return {'connection': shown(connector, caller, keep, _languages(request))}

    entries = '/connections/{id}/lists/{list}/entries'
    return [
        Route('/connections', _answered(listing, door, keep)),  # GET, as for every route not told otherwise
        Route('/connections/{id}/sign-in', _answered(signing_in, door, keep), methods=POST),
        Route('/connections/{id}/switch-off', _answered(switching_off, door, keep), methods=POST),
        Route(entries, _answered(adding, door, keep), methods=POST),
        Route(entries + '/{entry}/rename', _answered(renaming, door, keep), methods=POST),
        Route(entries + '/{entry}/remove', _answered(removing, door, keep), methods=POST),
    ]


def _answered(handle: Handler, door: Door, keep: Keep | None) -> Callable[[Request], Awaitable[JSONResponse]]:
    """Let in only a caller the door accepts, write down that the service met them, and answer in JSON."""

    async def endpoint(request: Request) -> JSONResponse:
        languages = _languages(request)
        tokens = [found[1] for header in request.headers.getlist(AUTHORIZATION) if (found := BEARER.fullmatch(header))]
        access = await door.verify_token(tokens[0]) if tokens else None
        if access is None:
            return JSONResponse({'error': WHO.pick(languages)}, status_code=401)
        caller = Caller(access.claims['sub'], access.claims['role'])
        try:
            meet(caller, keep)
            return JSONResponse(await handle(request, caller))
        except NotAccepted as no:
            return JSONResponse({'error': no.said.pick(languages)}, status_code=no.status)
        except SignInRefused as refused:
            return JSONResponse({'refused': str(refused)}, status_code=422)
        except KeyChangedError as error:
            key_changed(error)
            return JSONResponse({'error': THE_KEY_CHANGED.pick(languages)}, status_code=500)

    return endpoint


def _languages(request: Request) -> list[str]:
    """The languages the member reads, as the request says, the one wanted most first."""
    return wanted(','.join(request.headers.getlist(ACCEPT_LANGUAGE)))


async def _body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        raise NotAccepted(400, NOT_AN_OBJECT) from None
    if not isinstance(body, dict):
        raise NotAccepted(400, NOT_AN_OBJECT)
    return body


def shown(connector: Connector, caller: Caller, keep: Keep | None, languages: Sequence[str]) -> dict[str, Any]:
    """One connection as the app shows it to this member, in their language.

    Never a sign-in's values, nor a secret list's."""
    seen = look(connector, caller, keep)

    def tools(kind: str) -> list[dict[str, str]]:
        return [
            {'tool': tool.name, 'summary': in_language(tool.summary, languages)}
            for tool in connector.tools
            if tool.kind == kind
        ]

    return {
        'id': connector.id,
        'name': in_language(connector.name, languages),
        'description': in_language(connector.description, languages),
        'for': connector.for_,
        'icon': connector.icon,
        'state': seen.state,
        'stopped': seen.stopped,
        'reads': tools('reads'),
        'writes': tools('writes'),
        'signIn': _sign_in(connector, caller, languages),
        'lists': [_list(listed, seen, languages) for listed in connector.lists],
    }


def _list(listed: Entries, seen: Look, languages: Sequence[str]) -> dict[str, Any]:
    """One list as the app shows it: what it is for, and its entries, a secret value never."""
    value = {
        'label': in_language(listed.value, languages),
        'help': in_language(listed.value_help, languages),
        'example': in_language(listed.example, languages),
        'link': listed.link,
        'secret': listed.secret,
    }
    entries = [
        {'id': entry.id, 'name': entry.name, 'value': None if listed.secret else entry.value}
        for entry in seen.lists.get(listed.id, ())
    ]
    return {
        'id': listed.id,
        'label': in_language(listed.label, languages),
        'help': in_language(listed.help, languages),
        'value': value,
        'entries': entries,
    }


def _sign_in(connector: Connector, caller: Caller, languages: Sequence[str]) -> dict[str, Any]:
    form = connector.sign_in
    if not isinstance(form, Form):
        return {'kind': 'none' if form is None else 'oauth'}
    fields = [
        {
            'name': entry.name,
            'label': in_language(entry.label, languages),
            'help': in_language(entry.help, languages),
            'example': in_language(entry.example, languages),
            'link': entry.link,
            'secret': entry.secret,
            'per': entry.per,
        }
        for entry in fields_for(form, caller)
    ]
    return {'kind': 'form', 'fields': fields}
