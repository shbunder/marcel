"""The app's screens for the sites a member keeps a password for (MAR-359). Plain web requests, not tools: the AI
cannot reach them. Only the app can, with marcel-agent's signed note; a personal token cannot, nor a child.

    GET  /sites                                    -> 200 {"sites": [<site>, ...]}
    POST /sites/look        {"address": "https://shop.be"}
                            -> 200 {"setUp": "<id>", "name": "login.shop.be", "shownName": "login.shop.be",
                                    "foreign": false, "picture": "<base64 PNG>"}
    POST /sites/set-ups/<id>/sign-in  {"name": "<the name shown>", "userName": "...", "password": "..."}
    POST /sites/set-ups/<id>/name     {"name": "<another name the sign-in goes to, shown>"}
    POST /sites/set-ups/<id>/code     {"code": "123456"}
                            -> 200 {"next": "signed-in?", "picture": "<base64 PNG>"} | {"next": "code"}
                                 | {"next": "name", "name": ..., "shownName": ..., "foreign": ...}
    POST /sites/set-ups/<id>/done     {"signedIn": true}   -> 200 {"sites": [...]}  (only true keeps the site)
    POST /sites/set-ups/<id>/cancel   {}                   -> 200 {"sites": [...]}
    POST /sites/<id>/password         {"password": "..."}  -> 200 {"site": <site>}
    POST /sites/<id>/code             {"code": "..."}      -> 200 {"site": <site>}
    POST /sites/<id>/forget           {}                   -> 200 {"sites": [...]}

    <site> = {"id", "name", "signInNames", "userName", "state", "waitUntil"}

A refusal is 422 {"refused": "<sentence>", "why": "<its name>"}; the app says each in the member's language. No answer
ever holds a password, not even the member's own.
"""

import base64
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request

from marcel_kit import password as kept_password
from marcel_kit.caller import Caller
from marcel_kit.connections import NotAccepted
from marcel_kit.declare import Screen
from marcel_kit.screens import body_of
from marcel_kit.signing import SAID, WEAK_PASSWORD, WRONG_CODE, NotGoingOnError, SetUp, Signer
from marcel_kit.signins import SignInRefused
from marcel_kit.sites import WAITS, NotTakenError, Site

NOT_KEPT = 'not-kept'

Handle = Callable[[Request, Caller], Any]


def _text(body: dict[str, Any], name: str) -> str:
    value = body.get(name)
    if not isinstance(value, str):
        raise NotAccepted(400, f'{name} must be text')
    return value


def _named(name: str) -> dict[str, Any]:
    """A name as the member is asked about it: in its technical form, and whether it has letters outside the plain
    alphabet, which can make it look like another."""
    return {'name': name, 'shownName': name, 'foreign': any(part.startswith('xn--') for part in name.split('.'))}


class _Screens:
    """Each screen, for the member calling."""

    def __init__(self, signer: Signer, closes: Callable[[str, str], Awaitable[None]]) -> None:
        self.signer = signer
        self.closes = closes

    def listed(self, caller: Caller) -> dict[str, Any]:
        now = self.signer.sites.now()
        return {'sites': [site.shown(now) for site in self.signer.sites.all_of(caller.member)]}

    def site_of(self, request: Request, caller: Caller) -> Site:
        found = self.signer.sites.get(caller.member, request.path_params['site'])
        if found is None:
            raise NotAccepted(404, 'there is no such site')
        return found

    def set_up_of(self, request: Request, caller: Caller) -> SetUp:
        return self.signer.set_up(caller.member, request.path_params['set_up'])

    async def listing(self, _: Request, caller: Caller) -> dict[str, Any]:
        return self.listed(caller)

    async def looking(self, request: Request, caller: Caller) -> dict[str, Any]:
        address = _text(await body_of(request), 'address').strip()
        made = await self.signer.look(caller.member, address)
        return {'setUp': made.id, **_named(made.asked), 'picture': await self.picture(made)}

    async def signing_in(self, request: Request, caller: Caller) -> dict[str, Any]:
        body = await body_of(request)
        made = self.set_up_of(request, caller)
        name, user, password = _text(body, 'name'), _text(body, 'userName'), _text(body, 'password')
        return await self.next(made, await self.signer.sign_in(made, name, user, password))

    async def naming(self, request: Request, caller: Caller) -> dict[str, Any]:
        made = self.set_up_of(request, caller)
        return await self.next(made, await self.signer.name(made, _text(await body_of(request), 'name')))

    async def coding(self, request: Request, caller: Caller) -> dict[str, Any]:
        made = self.set_up_of(request, caller)
        return await self.next(made, await self.signer.code(made, _text(await body_of(request), 'code')))

    async def finishing(self, request: Request, caller: Caller) -> dict[str, Any]:
        signed_in = (await body_of(request)).get('signedIn')
        if not isinstance(signed_in, bool):
            raise NotAccepted(400, 'signedIn must be true or false')
        await self.signer.done(self.set_up_of(request, caller), signed_in=signed_in)
        return self.listed(caller)

    async def cancelling(self, _: Request, caller: Caller) -> dict[str, Any]:
        await self.signer.cancel(caller.member)
        return self.listed(caller)

    async def typing_again(self, request: Request, caller: Caller) -> dict[str, Any]:
        site = self.site_of(request, caller)
        password = _text(await body_of(request), 'password')
        if kept_password.too_weak(password):
            raise NotGoingOnError(WEAK_PASSWORD, site.name)
        try:
            site = self.signer.sites.new_password(caller.member, site.name, password)
        except NotTakenError:
            raise SignInRefused(_WAIT.format(site=site.name), WAITS) from None
        return {'site': site.shown(self.signer.sites.now())}

    async def typing_code(self, request: Request, caller: Caller) -> dict[str, Any]:
        site = self.site_of(request, caller)
        site = await self.signer.typed_code(caller.member, site, _text(await body_of(request), 'code'))
        return {'site': site.shown(self.signer.sites.now())}

    async def forgetting(self, request: Request, caller: Caller) -> dict[str, Any]:
        site = self.site_of(request, caller)
        await self.closes(caller.member, site.name)
        await self.signer.forget(caller.member, site.name)
        return self.listed(caller)

    async def next(self, made: SetUp, said: dict[str, Any]) -> dict[str, Any]:
        if said['next'] == 'name':
            return {'next': 'name', **_named(said['name'])}
        if said['next'] == 'signed-in?':
            return {'next': 'signed-in?', 'picture': await self.picture(made)}
        return said

    async def picture(self, made: SetUp) -> str:
        return base64.b64encode(await self.signer.picture(made)).decode()


_WAIT = '{site} refused the password twice. Try it on your phone first; Marcel takes a new one in an hour.'


def screens(signer: Signer, *, closes: Callable[[str, str], Awaitable[None]]) -> list[Screen]:
    """The screens, for `serve` through the browser's connector. `closes`: closes the member's running task at a site,
    as Forget does."""
    made = _Screens(signer, closes)
    handles = {
        '/sites': (made.listing, 'GET'),
        '/sites/look': (made.looking, 'POST'),
        '/sites/set-ups/{set_up}/sign-in': (made.signing_in, 'POST'),
        '/sites/set-ups/{set_up}/name': (made.naming, 'POST'),
        '/sites/set-ups/{set_up}/code': (made.coding, 'POST'),
        '/sites/set-ups/{set_up}/done': (made.finishing, 'POST'),
        '/sites/set-ups/{set_up}/cancel': (made.cancelling, 'POST'),
        '/sites/{site}/password': (made.typing_again, 'POST'),
        '/sites/{site}/code': (made.typing_code, 'POST'),
        '/sites/{site}/forget': (made.forgetting, 'POST'),
    }
    return [
        Screen(path, _refusing(handle, signer, ends='set_up' in path), method)
        for path, (handle, method) in handles.items()
    ]


def _refusing(handle: Handle, signer: Signer, *, ends: bool) -> Handle:
    """A set-up or sign-in that does not go on is a refusal, with its name, for the app. `ends`: a set-up that does
    not go on is closed, with nothing kept, unless the member can just type the password again."""

    async def handled(request: Request, caller: Caller) -> dict[str, Any]:
        try:
            return await handle(request, caller)
        except NotGoingOnError as stops:
            if ends and stops.why not in (WEAK_PASSWORD, WRONG_CODE):
                await signer.cancel(caller.member)
            raise SignInRefused(str(stops), stops.why) from None

    return handled


__all__ = ['NOT_KEPT', 'SAID', 'screens']
