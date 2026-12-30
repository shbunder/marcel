"""Signing in at a kept site, by code, with no AI there (MAR-359, ADR-031 point 1).

**Adding a site** (`SetUp`), from the app's screens only: code opens the address the member typed in an empty browser,
follows the site's own sign-in link, and shows the member a picture and the exact name the password will be used at.
After their yes it types the user name and a **stand-in** (password.py), never the password, and presses. The gate
holds that press, and says what each sending holds: so code learns where the sign-in goes, how, with which fields,
and which field holds the stand-in. Then it types a new stand-in and presses again, and the gate puts the password in
its place. If more than one sending carries the stand-in or the code, or it stands anywhere else, nothing is learned.
Only the member's yes to the last picture keeps anything.

**Signing in for a task** (`renew`), before the helper starts: code opens the kept sign-in page in an empty browser
with the kept session. When it shows no password field, the session works. Otherwise code types only where the page
is as it was: secure, at a kept name exactly, one password field and its user name field, in frames that are all at
kept names. "Tried" is written before the gate may let the password go; nothing that left counts as no try.

What the member sees, and the AI hears, are fixed sentences, never the site's own words.
"""

import asyncio
import contextlib
import dataclasses
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Error, Frame, Page

from marcel_kit.gate import REFUSED as BY_THE_GATE
from marcel_kit.orders import Orders, Report
from marcel_kit.password import Learned, Seen, stand_in, too_weak
from marcel_kit.sending import FORM
from marcel_kit.sites import CODE, ON_A_PAGE, WAITS, Site, Sites

SIGN_IN_WITHIN = 30.0
"""Seconds the way through for a sign-in stays open."""
CODE_WITHIN = 600.0
"""Seconds a code is waited for, and a set-up stays open."""
_CODES = 2
"""How many codes may be tried at one sign-in."""
_SETTLES = 0.5
_LOADS_WITHIN = 8_000
_OPENS_WITHIN = 25_000
_HOPS = 2
"""How many links code follows to find the sign-in page."""
_IN_PARTS = 'multipart/form-data'

# Why a set-up or a sign-in did not go on, as the app's screens name it. The app has its own words for each.
NOT_HTTPS = 'not-https'
NO_SIGN_IN_PAGE = 'no-sign-in-page'
NOT_OPENED = 'not-opened'
PASSKEY_ONLY = 'passkey-only'
ROBOT_CHECK = 'robot-check'
REFUSES_BROWSER = 'refuses-browser'
NOT_AS_EXPECTED = 'not-as-expected'
CANNOT_SIGN_IN = 'cannot-sign-in'
WEAK_PASSWORD = 'weak-password'
NAME_CHANGED = 'name-changed'
WRONG_CODE = 'wrong-code'
TOO_LATE = 'too-late'
CANNOT_TELL = 'cannot-tell'

SAID = {
    NOT_HTTPS: 'Only a secure address is taken: one that starts with https://.',
    NO_SIGN_IN_PAGE: 'No sign-in page was found there. Give the address of the sign-in page itself.',
    NOT_OPENED: 'That page could not be opened.',
    PASSKEY_ONLY: '{site} only takes a passkey. Marcel cannot use that. It can look around there without signing in.',
    ROBOT_CHECK: '{site} wants to know that you are a person. Marcel stops here.',
    REFUSES_BROWSER: "{site} does not let Marcel's browser in.",
    NOT_AS_EXPECTED: 'The sign-in page of {site} is not as Marcel expected, so nothing was kept.',
    CANNOT_SIGN_IN: '{site} changes the password in the page before sending it. Marcel cannot sign in there.',
    WEAK_PASSWORD: 'This password is too short or much used. Change it at {site} first.',
    NAME_CHANGED: 'The name changed meanwhile. Start again.',
    WRONG_CODE: 'The code was not taken.',
    TOO_LATE: 'This was open too long, and was closed. Start again.',
    CANNOT_TELL: '{site} shows its sign-in page also when you are signed in, so Marcel cannot tell. Nothing was kept.',
}

# What the AI hears when a task at a kept site does not get signed in.
NOT_KEPT = 'There is no kept sign-in for {site}. The person can add the site in the app, under Connections, Browser.'
NOT_AS_IT_WAS = 'I could not sign in at {site}. The page is not as it was when you added it.'
REFUSED = (
    '{site} did not take the password. Marcel does not use it again until the person types it again in the app, '
    'under Connections, Browser.'
)
STOPPED = (
    'The password for {site} did not work last time. Marcel does not use it until the person types it again in the '
    'app, under Connections, Browser.'
)
ON_A_PAGE_SAID = 'Your password stands on a page of {site}. If the site shows it, change it there.'
THREE_TODAY = 'Marcel signed in at {site} three times today already, so it does not try again today.'
WANTS_A_CODE = (
    '{site} asks for a code. The person types it in the app, under Connections, Browser, {site}; then ask again.'
)
CODE_AT_NIGHT = '{site} wants a code. Ask me again when you are there.'
CODE_NOT_SEEN = (
    '{site} asks for a code in a way I did not see when you added it. Add the site again, so I can learn it.'
)
SIGNED_IN = 'Signed in at {site}.'

_FIND = """(mark) => {
  const visible = (e) => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && !e.disabled;
  };
  const named = (e) => e.name || e.id || '';
  const said = (e) => [e.name, e.id, e.autocomplete, e.getAttribute('aria-label'), e.placeholder].join(' ');
  const inputs = [...document.querySelectorAll('input')].filter(visible);
  const passwords = inputs.filter((e) => e.type === 'password');
  const typed = (e) => ['text', 'email', 'tel'].includes(e.type);
  const userWords = /user|mail|login|account|gebruiker|identifier|name/i;
  const userLike = (e) => typed(e) && (e.type === 'email' || userWords.test(said(e)));
  const codeLike = (e) => typed(e) || e.type === 'number'
    ? e.autocomplete === 'one-time-code' || /code|otp|2fa|totp|verif|pin/i.test(said(e)) : false;
  for (const e of document.querySelectorAll('[' + mark + ']')) e.removeAttribute(mark);
  const press = (field) => {
    const form = field.form;
    const buttons = form ? [...form.querySelectorAll('button, input[type=submit], input[type=image]')] : [];
    const by = buttons.filter(visible).find((b) => b.type === 'submit' || b.type === 'image');
    if (by) by.setAttribute(mark, 'press');
    return !!by;
  };
  const found = {passwords: passwords.length, user: false, code: false, press: false, field: '', userField: ''};
  if (passwords.length === 1) {
    const field = passwords[0];
    field.setAttribute(mark, 'password');
    found.field = named(field);
    const follows = (e) => e.compareDocumentPosition(field) & Node.DOCUMENT_POSITION_FOLLOWING;
    const before = inputs.filter((e) => typed(e) && follows(e));
    const user = before.filter((e) => !field.form || e.form === field.form).pop();
    if (user) { user.setAttribute(mark, 'user'); found.user = true; found.userField = named(user); }
    found.press = press(field);
  } else if (passwords.length === 0) {
    const codes = inputs.filter(codeLike), users = inputs.filter(userLike);
    const only = codes.length === 1 ? codes[0] : users.length === 1 ? users[0] : null;
    if (only) {
      only.setAttribute(mark, codes.length === 1 ? 'code' : 'user');
      if (codes.length === 1) { found.code = true; found.field = named(only); }
      else { found.user = true; found.userField = named(only); }
      found.press = press(only);
    }
  }
  return found;
}"""
"""What a frame holds of a sign-in, with each field marked by an attribute only code knows the name of."""

_SIGN_IN_LINKS = r"""() => {
  const words = /sign[ -]?in|log[ -]?in|inloggen|aanmelden|mijn account|my account|connexion|anmelden|se connecter/i;
  return [...document.querySelectorAll('a[href]')]
    .filter((a) => words.test([a.innerText, a.getAttribute('aria-label'), a.getAttribute('href')].join(' ')))
    .map((a) => a.href).slice(0, 5);
}"""
_WORDS = "() => document.body?.innerText ?? ''"
_ROBOT_FRAMES = ('recaptcha', 'hcaptcha', 'challenges.cloudflare.com', 'turnstile', 'captcha')
_ROBOT_WORDS = ('are you a robot', 'not a robot', 'verify you are human', 'ben je een robot', 'geen robot')
_PASSKEY_WORDS = ('passkey', 'security key', 'toegangssleutel', 'webauthn')
_REFUSED_WORDS = ('access denied', 'unusual traffic', 'browser is not supported', 'toegang geweigerd')
_REFUSED_STATUS = (401, 403, 429, 451, 503)


class NotGoingOnError(Exception):
    """A set-up or a sign-in that does not go on. `why`: as the screens name it; the text is for the member."""

    def __init__(self, why: str, site: str = '') -> None:
        super().__init__(SAID[why].format(site=site or 'the site'))
        self.why = why


@dataclasses.dataclass
class Window:
    """A browser of its own for code, with its own door at the gate: no helper, no AI."""

    context: BrowserContext
    orders: Orders
    close: Callable[[], Awaitable[None]]

    @property
    def page(self) -> Page:
        return self.context.pages[-1]


type Opens = Callable[[dict[str, Any] | None], Awaitable[Window]]
"""Opens a window, with a kept session or none."""


@dataclasses.dataclass(frozen=True)
class _Form:
    """What a page holds of a sign-in, in the one frame that holds it."""

    frame: Frame
    mark: str
    passwords: int
    user: bool
    code: bool
    press: bool
    field: str
    user_field: str

    def at(self, what: str) -> Any:
        return self.frame.locator(f'[{self.mark}="{what}"]')


def host_of(address: str) -> str:
    return urlsplit(address).hostname or ''


def without_question(address: str) -> str:
    url = urlsplit(address)
    return f'{url.scheme}://{url.netloc}{url.path or "/"}'


async def _settled(page: Page) -> None:
    await asyncio.sleep(_SETTLES)
    with contextlib.suppress(Error):
        await page.wait_for_load_state(timeout=_LOADS_WITHIN)


async def _words(page: Page) -> str:
    said: list[str] = []
    for frame in page.frames:
        with contextlib.suppress(Error):
            said.append(await frame.evaluate(_WORDS))
    return '\n'.join(said).lower()


async def _stops(page: Page, site: str, status: int | None = None) -> None:
    """Raise the sentence of a page that asks whether you are a person, or does not let the browser in."""
    words = await _words(page)
    if any(word in frame.url for frame in page.frames for word in _ROBOT_FRAMES) or any(
        word in words for word in _ROBOT_WORDS
    ):
        raise NotGoingOnError(ROBOT_CHECK, site)
    if status in _REFUSED_STATUS or any(word in words for word in _REFUSED_WORDS):
        raise NotGoingOnError(REFUSES_BROWSER, site)


async def _form(page: Page) -> _Form | None:
    """The sign-in of this page, in the one frame that has one, or None. Two password fields are a sign-in too, where
    code types nothing: a new account, or a changed password."""
    mark = f'data-marcel-{secrets.token_hex(6)}'
    found: list[_Form] = []
    for frame in page.frames:
        try:
            seen = await frame.evaluate(_FIND, mark)
        except Error:
            continue
        if seen['passwords'] or seen['user'] or seen['code']:
            found.append(
                _Form(
                    frame,
                    mark,
                    seen['passwords'],
                    seen['user'],
                    seen['code'],
                    seen['press'],
                    seen['field'],
                    seen['userField'],
                )
            )
    return found[0] if len(found) == 1 else None


def _frames_at(form: _Form, names: Sequence[str]) -> bool:
    """Whether the frame that holds the fields, and every page around it, is secure and at a kept name exactly."""
    frame: Frame | None = form.frame
    while frame is not None:
        url = urlsplit(frame.url)
        if url.scheme != 'https' or url.hostname not in names:
            return False
        frame = frame.parent_frame
    return True


async def _press(form: _Form, on: str) -> None:
    if form.press:
        await form.at('press').click()
    else:
        await form.at(on).press('Enter')


async def _opened(page: Page, address: str, site: str) -> None:
    try:
        answer = await page.goto(address, wait_until='domcontentloaded', timeout=_OPENS_WITHIN)
    except Error:
        raise NotGoingOnError(NOT_OPENED, site) from None
    if answer is not None and BY_THE_GATE.lower() in answer.headers:
        # The gate's own: a page this task may not open, as one of another site.
        raise NotGoingOnError(NOT_AS_EXPECTED, site)
    await _settled(page)
    await _stops(page, site, answer.status if answer is not None else None)


@dataclasses.dataclass
class SetUp:
    """One site being added, by one member, from the app: open for ten minutes at most."""

    id: str
    member: str
    window: Window
    name: str
    """The host the member typed."""
    page: str
    """The sign-in page, without what follows a question mark."""
    asked: str
    """The name the member is asked about now."""
    names: list[str] = dataclasses.field(default_factory=list[str])
    """The names the member said yes to."""
    user: str = ''
    password: str = dataclasses.field(default='', repr=False)
    learned: list[Learned] = dataclasses.field(default_factory=list[Learned])
    waiting: Seen | None = None
    """A sending learned to go to a name the member is asked about first."""
    until: float = 0.0
    codes: int = 0


def _learned(step: str, seen: Seen, field: str) -> Learned:
    user = seen.holds.get('user') if step == 'password' else None
    return Learned(step, seen.method, seen.where, seen.kind, seen.names, field, user)


def _carrying(report: Report, secret: str, typed_in: str) -> Seen:
    """The one sending that carries this secret as the whole value of the field code typed it in. Raises when more do,
    when it stands anywhere else, or when none does."""
    carriers = [seen for seen in report.learned if seen.carries]
    if any(seen.stray or not seen.readable for seen in carriers):
        raise NotGoingOnError(NOT_AS_EXPECTED)
    holding = [seen for seen in carriers if secret in seen.holds]
    if len(holding) != 1 or len(carriers) != 1:
        others = [seen for seen in report.learned if seen.method != 'GET']
        if secret == 'stand_in' and not holding and others:
            raise NotGoingOnError(CANNOT_SIGN_IN)
        raise NotGoingOnError(NOT_AS_EXPECTED)
    found = holding[0]
    if typed_in and found.kind in (FORM, _IN_PARTS) and found.holds[secret] != typed_in:
        raise NotGoingOnError(NOT_AS_EXPECTED)
    return found


class Signer:
    """Adds sites and signs in at them, in windows of its own. `opens`: how a window is opened."""

    def __init__(self, sites: Sites, opens: Opens) -> None:
        self.sites = sites
        self._opens = opens
        self._set_ups: dict[str, SetUp] = {}
        self._codes: dict[tuple[str, str], tuple[Window, float, int]] = {}
        """Windows that wait for a code the member types, by member and site."""

    # Adding a site.

    async def look(self, member: str, address: str) -> SetUp:
        """Open the address, find its sign-in page, and ask the member about its name."""
        if urlsplit(address).scheme != 'https' or not host_of(address):
            raise NotGoingOnError(NOT_HTTPS)
        await self.cancel(member)
        window = await self._opens(None)
        try:
            name = host_of(address)
            page = await self._sign_in_page(window.page, address, name)
            form = await _form(window.page)
            assert form is not None
            frame = form.frame.url
            asked = host_of(frame)
            made = SetUp(uuid.uuid4().hex, member, window, name, without_question(page), asked, until=time.monotonic())
        except BaseException:
            await window.close()
            raise
        made.until += CODE_WITHIN
        self._set_ups[made.id] = made
        return made

    async def _sign_in_page(self, page: Page, address: str, site: str) -> str:
        """The address of the page with the sign-in, following the site's own links to it."""
        await _opened(page, address, site)
        for _ in range(_HOPS):
            if await _form(page) is not None:
                return page.url
            links = [link for link in await page.evaluate(_SIGN_IN_LINKS) if self._own(link, site)]
            if not links:
                break
            await _opened(page, links[0], site)
        if await _form(page) is not None:
            return page.url
        words = await _words(page)
        if any(word in words for word in _PASSKEY_WORDS):
            raise NotGoingOnError(PASSKEY_ONLY, site)
        raise NotGoingOnError(NO_SIGN_IN_PAGE, site)

    @staticmethod
    def _own(link: str, site: str) -> bool:
        host = host_of(link)
        own = site.removeprefix('www.')
        return urlsplit(link).scheme == 'https' and (host == own or host.endswith('.' + own))

    def set_up(self, member: str, set_up: str) -> SetUp:
        """The member's set-up of this id. Raises when it is not there, or was open too long."""
        found = self._set_ups.get(set_up)
        if found is None or found.member != member or time.monotonic() > found.until:
            raise NotGoingOnError(TOO_LATE)
        return found

    async def picture(self, made: SetUp) -> bytes:
        return await made.window.page.screenshot()

    async def sign_in(self, made: SetUp, name: str, user: str, password: str) -> dict[str, Any]:
        """The member said yes to the name, and typed the user name and the password."""
        if name != made.asked:
            raise NotGoingOnError(NAME_CHANGED, made.name)
        if too_weak(password) or not user:
            raise NotGoingOnError(WEAK_PASSWORD, made.name)
        made.names.append(name)
        top = host_of(made.window.page.url)
        made.user, made.password = user, password
        made.window.orders.for_site({made.name, *made.names}, user, password)
        if top not in made.names:
            made.asked = top
            return self._ask_name(made)
        return await self._go_on(made)

    async def name(self, made: SetUp, name: str) -> dict[str, Any]:
        """The member said yes to another name the sign-in goes to."""
        if name != made.asked or not made.password:
            raise NotGoingOnError(NAME_CHANGED, made.name)
        made.names.append(name)
        made.window.orders.for_site({made.name, *made.names}, made.user, made.password)
        waiting, made.waiting = made.waiting, None
        if waiting is not None:
            await self._let_go(made, waiting)
        return await self._go_on(made)

    def _ask_name(self, made: SetUp) -> dict[str, Any]:
        return {'next': 'name', 'name': made.asked}

    async def _go_on(self, made: SetUp) -> dict[str, Any]:
        """Learn the steps of the sign-in, one page at a time, until it is done or asks for a code."""
        for _ in range(3):
            page = made.window.page
            form = await _form(page)
            if form is None or form.code or any(learned.step == 'password' for learned in made.learned):
                break
            if form.passwords > 1 or not _frames_at(form, made.names):
                raise NotGoingOnError(NOT_AS_EXPECTED, made.name)
            step = 'password' if form.passwords else 'user'
            secret = stand_in()
            orders = made.window.orders
            orders.learn(stand_in=secret if step == 'password' else '')
            await self._type(form, made.user, secret)
            report = await orders.report()
            orders.stop_learning()
            found = _carrying(report, 'stand_in' if step == 'password' else 'user', form.field or form.user_field)
            if host_of(found.where) not in made.names:
                made.waiting, made.asked = found, host_of(found.where)
                return self._ask_name(made)
            await self._let_go(made, found)
            if step == 'password':
                break
        form = await _form(made.window.page)
        if form is not None and form.code:
            return {'next': 'code'}
        return {'next': 'signed-in?'}

    async def _let_go(self, made: SetUp, found: Seen) -> None:
        """Type again on the same page, and let the learned sending go, with the password in it."""
        step = 'password' if 'stand_in' in found.holds else 'user'
        learned = _learned(step, found, found.holds['stand_in' if step == 'password' else 'user'])
        form = await _form(made.window.page)
        if form is None:
            raise NotGoingOnError(NOT_AS_EXPECTED, made.name)
        secret = stand_in()
        made.window.orders.open_way([learned], secret, SIGN_IN_WITHIN)
        await self._type(form, made.user, secret)
        report = await made.window.orders.report()
        made.window.orders.close_way()
        if report.armed or report.spoiled or (step == 'password' and not report.sent):
            raise NotGoingOnError(NOT_AS_EXPECTED, made.name)
        made.learned.append(learned)

    @staticmethod
    async def _type(form: _Form, user: str, secret: str) -> None:
        if form.user:
            await form.at('user').fill(user)
        if form.passwords:
            await form.at('password').fill(secret)
        await _press(form, 'password' if form.passwords else 'user')
        await _settled(form.frame.page)

    async def code(self, made: SetUp, code: str) -> dict[str, Any]:
        """The code the site asks for at set-up, typed by the member: learned, and let go."""
        form = await _form(made.window.page)
        if form is None or not form.code or not code:
            raise NotGoingOnError(NOT_AS_EXPECTED, made.name)
        orders = made.window.orders
        orders.learn(code=code)
        await form.at('code').fill(code)
        await _press(form, 'code')
        await _settled(made.window.page)
        report = await orders.report()
        orders.stop_learning()
        found = _carrying(report, 'code', form.field)
        if host_of(found.where) not in made.names:
            raise NotGoingOnError(NOT_AS_EXPECTED, made.name)
        learned = _learned('code', found, found.holds['code'])
        form = await _form(made.window.page)
        assert form is not None
        orders.open_way([learned], '', SIGN_IN_WITHIN, code)
        await form.at('code').fill(code)
        await _press(form, 'code')
        await _settled(made.window.page)
        report = await orders.report()
        orders.close_way()
        if report.armed:
            raise NotGoingOnError(NOT_AS_EXPECTED, made.name)
        made.learned.append(learned)
        return {'next': 'signed-in?'}

    async def done(self, made: SetUp, *, signed_in: bool) -> Site | None:
        """The member's answer to "Are you signed in here?". Only a yes keeps anything, and only when code can tell
        that it is signed in: the sign-in page then shows no password field any more."""
        try:
            if not signed_in or not made.learned:
                return None
            page = made.window.page
            await _opened(page, made.page, made.name)
            if (form := await _form(page)) is not None and not form.code:
                raise NotGoingOnError(CANNOT_TELL, made.name)
            report = await made.window.orders.report()
            if report.seen:
                raise NotGoingOnError(NOT_AS_EXPECTED, made.name)
            session = await made.window.context.storage_state(indexed_db=True)
            site = Site(
                name=made.name,
                page=made.page,
                names=sorted(set(made.names)),
                user=made.user,
                password=made.password,
                sendings=[learned.told() for learned in made.learned],
                session=dict(session),
            )
            self.sites.keep(made.member, site)
            return site
        finally:
            await self._close(made)

    async def cancel(self, member: str) -> None:
        """Close every set-up of this member: one runs at a time."""
        for made in [made for made in self._set_ups.values() if made.member == member]:
            await self._close(made)

    async def _close(self, made: SetUp) -> None:
        self._set_ups.pop(made.id, None)
        made.password = ''
        await made.window.close()

    async def close_old(self) -> None:
        now = time.monotonic()
        for made in [made for made in self._set_ups.values() if now > made.until]:
            await self._close(made)
        for key, (window, until, _) in list(self._codes.items()):
            if now > until:
                del self._codes[key]
                await window.close()

    # Signing in for a task.

    async def renew(self, member: str, site: Site, *, alone: bool) -> str | None:
        """Sign in at a kept site, if its session no longer works. None when signed in; else what the AI is told."""
        await self.close_old()
        await self._drop_code(member, site.name)
        now = self.sites.now()
        if site.trying is not None:
            # A sign-in was under way when the service stopped: its outcome is not known, so it counts as wrong.
            site.went(signed_in=False, now=now)
            self.sites.keep(member, site)
        if site.stopped is not None:
            return (ON_A_PAGE_SAID if site.stopped == ON_A_PAGE else STOPPED).format(site=site.name)
        window = await self._opens(site.session)
        keeps_open = False
        try:
            window.orders.for_site({site.name, *site.names}, site.user, site.password)
            said, keeps_open = await self._signed_in(member, site, window, alone=alone)
            return said
        except NotGoingOnError as stops:
            return NOT_AS_IT_WAS.format(site=site.name) if stops.why == NOT_AS_EXPECTED else str(stops)
        finally:
            if not keeps_open:
                await window.close()

    async def _signed_in(self, member: str, site: Site, window: Window, *, alone: bool) -> tuple[str | None, bool]:
        page = window.page
        await _opened(page, site.page, site.name)
        form = await _form(page)
        if form is None:
            await self._keep_session(member, site, window)
            return None, False
        if not site.may_sign_in(self.sites.now()):
            return THREE_TODAY.format(site=site.name), False
        learned = [Learned.heard(told) for told in site.sendings]
        typing = [step for step in learned if step.step != 'code']
        if not await self._may_type(form, typing, site):
            return NOT_AS_IT_WAS.format(site=site.name), False
        site.tried(self.sites.now())
        self.sites.keep(member, site)
        secret = stand_in()
        window.orders.open_way(typing, secret, SIGN_IN_WITHIN)
        for step in typing:
            form = await _form(page)
            if form is None or not await self._may_type(form, [step], site):
                break
            await self._type(form, site.user, secret)
        report = await window.orders.report()
        window.orders.close_way()
        if not report.sent:
            site.nothing_went()
            self.sites.keep(member, site)
            return NOT_AS_IT_WAS.format(site=site.name), False
        return await self._after(member, site, window, learned, report, alone=alone)

    async def _may_type(self, form: _Form, steps: Sequence[Learned], site: Site) -> bool:
        """Whether this page is as it was for the first of these steps: code types nothing where it is not."""
        if not steps or not _frames_at(form, site.names):
            return False
        first = steps[0]
        if first.step == 'password':
            fits = form.passwords == 1 and (
                not form.field or first.kind not in (FORM, _IN_PARTS) or first.field == form.field
            )
            return fits and (first.user_field is None or form.user)
        return form.passwords == 0 and form.user

    async def _after(
        self, member: str, site: Site, window: Window, learned: Sequence[Learned], report: Report, *, alone: bool
    ) -> tuple[str | None, bool]:
        """How a sign-in went, once the password left."""
        page = window.page
        if report.seen:
            return self._on_a_page(member, site), False
        form = await _form(page)
        if form is not None and form.code:
            if not any(step.step == 'code' for step in learned):
                site.went(signed_in=False, now=self.sites.now())
                self.sites.keep(member, site)
                return CODE_NOT_SEEN.format(site=site.name), False
            site.trying, site.code = None, True
            self.sites.keep(member, site)
            if alone:
                return CODE_AT_NIGHT.format(site=site.name), False
            self._codes[member, site.name] = (window, time.monotonic() + CODE_WITHIN, 0)
            return WANTS_A_CODE.format(site=site.name), True
        return await self._checked(member, site, window), False

    async def _checked(self, member: str, site: Site, window: Window) -> str | None:
        """Whether it is signed in now: the sign-in page shows no password field any more."""
        await _opened(window.page, site.page, site.name)
        if (await window.orders.report()).seen:
            return self._on_a_page(member, site)
        if await _form(window.page) is None:
            site.went(signed_in=True, now=self.sites.now())
            await self._keep_session(member, site, window)
            return None
        site.went(signed_in=False, now=self.sites.now())
        self.sites.keep(member, site)
        return REFUSED.format(site=site.name)

    def _on_a_page(self, member: str, site: Site) -> str:
        site.stopped, site.trying, site.session = ON_A_PAGE, None, None
        self.sites.keep(member, site)
        return ON_A_PAGE_SAID.format(site=site.name)

    async def _keep_session(self, member: str, site: Site, window: Window) -> None:
        site.session = dict(await window.context.storage_state(indexed_db=True))
        site.used = self.sites.now()
        self.sites.keep(member, site)

    async def typed_code(self, member: str, site: Site, code: str) -> Site:
        """A code the member typed in the app, for a sign-in that waits for one."""
        waiting = self._codes.get((member, site.name))
        if waiting is None or site.state(self.sites.now()) != CODE:
            raise NotGoingOnError(TOO_LATE, site.name)
        window, until, tries = waiting
        learned = next(Learned.heard(told) for told in site.sendings if told['step'] == 'code')
        form = await _form(window.page)
        if form is None or not form.code or not _frames_at(form, site.names):
            await self._drop_code(member, site.name)
            raise NotGoingOnError(NOT_AS_EXPECTED, site.name)
        window.orders.open_way([learned], '', SIGN_IN_WITHIN, code)
        await form.at('code').fill(code)
        await _press(form, 'code')
        await _settled(window.page)
        report = await window.orders.report()
        window.orders.close_way()
        form = await _form(window.page)
        if not report.seen and form is not None and form.code and tries + 1 < _CODES:
            self._codes[member, site.name] = (window, until, tries + 1)
            raise NotGoingOnError(WRONG_CODE, site.name)
        await self._drop_code(member, site.name, close=False)
        try:
            if report.seen:
                self._on_a_page(member, site)
            elif form is not None and form.code:
                site.went(signed_in=False, now=self.sites.now())
                self.sites.keep(member, site)
            else:
                await self._checked(member, site, window)
        finally:
            await window.close()
        return site

    async def _drop_code(self, member: str, site: str, *, close: bool = True) -> None:
        waiting = self._codes.pop((member, site), None)
        if waiting is not None and close:
            await waiting[0].close()

    async def forget(self, member: str, site: str) -> bool:
        await self._drop_code(member, site)
        return self.sites.forget(member, site)


__all__ = ['CODE', 'WAITS', 'NotGoingOnError', 'Signer', 'Window']
