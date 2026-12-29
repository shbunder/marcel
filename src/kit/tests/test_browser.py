"""The browser: Marcel reads public web pages and clicks around in them, for one member at a time (MAR-278).

A real Chromium, through Playwright's server and the real gate, on a web site of these tests.
"""

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator, Mapping
from typing import Any

import pytest
from fastmcp.exceptions import ToolError
from mcp.types import ImageContent
from playwright.async_api import Error, async_playwright

from marcel_kit import Caller, serve
from marcel_kit import browser as the_browser
from marcel_kit.browser import Browsers, browser
from marcel_kit.testing import check, connect
from tests.a_browser import Site, a_browser_server, a_web, browsers_on

pytestmark = pytest.mark.anyio

ANNA = Caller(member='anna', role='parent')
BRAM = Caller(member='bram', role='parent')

ORDER = """<title>Shop</title><h1>Boots</h1><p>89 euro</p><a href="/sizes">Sizes</a>
<form action="/order" method="post">
  <label>Name <input name="name"></label>
  <label>Size <select name="size"><option value="1">41</option><option value="2">42</option></select></label>
  <label><input type="checkbox" name="news"> News</label>
  <input type="hidden" name="token" value="x7">
  <button name="go" value="1">Order now</button>
</form>"""

BOOKING = ORDER.replace('Shop', 'Library').replace('Boots', 'A talk').replace('<p>89 euro</p>', '')
"""The same form on a page that shows no amount and no way to pay."""

Step = Callable[..., Awaitable[dict[str, Any]]]


@pytest.fixture(scope='module')
def server() -> Iterator[str]:
    with a_browser_server() as address:
        yield address


@contextlib.asynccontextmanager
async def steps(browsers: Browsers, caller: Caller = ANNA) -> AsyncGenerator[Step]:
    async with connect(serve('family', browser(browsers), kit=1), caller=caller) as client:

        async def step(name: str, **given: object) -> dict[str, Any]:
            return (await client.call_tool(f'browser_{name}', given)).structured_content or {}

        yield step


@contextlib.asynccontextmanager
async def browsing(server: str, pages: Mapping[str, str]) -> AsyncGenerator[tuple[Site, Step]]:
    async with browsers_on(server, pages) as (site, browsers), steps(browsers) as step:
        yield site, step


def ref(shown: dict[str, Any], what: str) -> str:
    """The ref of the element the outline names like this."""
    found = re.search(rf'{re.escape(what)}[^\n]*?\[ref=(\w+)\]', shown['outline'])
    assert found is not None, shown['outline']
    return found[1]


def exactly(refused: pytest.ExceptionInfo[ToolError]) -> dict[str, str]:
    """What the refusal says to call `browser_send` with."""
    said = str(refused.value)
    return json.JSONDecoder().raw_decode(said[said.index('{') :])[0]


def test_the_browser_follows_the_kits_rules() -> None:
    check(serve('family', browser(), kit=1))


def test_the_browser_is_shown_to_the_member_and_handed_to_a_helper() -> None:
    made = browser()

    assert made.description == 'A browser for public web pages, without signing in'
    assert (made.name, made.icon) == ('Browser', 'globe')
    assert made.helper is not None
    assert (made.helper.tool, made.helper.ends) == ('browse', 'browser_close')


async def test_a_public_page_is_read_and_a_link_followed(server: str) -> None:
    async with browsing(server, {'/': ORDER, '/sizes': '<title>Sizes</title>From 36 to 46'}) as (site, step):
        first = await step('open', address='http://shop.test/')
        second = await step('click', on=ref(first, 'link "Sizes"'))
        back = await step('back')

    assert (first['address'], first['title']) == ('http://shop.test/', 'Shop')
    assert 'heading "Boots"' in first['outline'] and '89 euro' in first['outline']
    assert (first['part'], first['parts']) == (1, 1)
    assert (second['address'], second['title']) == ('http://shop.test/sizes', 'Sizes')
    assert 'From 36 to 46' in second['outline']
    assert back['address'] == 'http://shop.test/'
    assert site.dialled and set(site.dialled) == {'93.184.215.14'}


@pytest.mark.parametrize(
    'address',
    [
        'http://localhost/',
        'http://printer/',
        'http://a.localhost./',
        'http://127.0.0.1/',
        'http://10.1.2.3/',
        'http://172.16.0.1/',
        'http://192.168.1.1/admin',
        'http://169.254.169.254/latest/meta-data',
        'https://[fe80::1]/',
    ],
)
async def test_an_address_at_home_is_refused_in_words(server: str, address: str) -> None:
    async with browsing(server, {}) as (site, step):
        with pytest.raises(ToolError, match=r'not on the public internet, so it is not opened\.'):
            await step('open', address=address)

    assert site.heard == []


@pytest.mark.parametrize(
    'address',
    [
        'file:///etc/passwd',
        'ftp://shop.test/',
        'javascript:alert(1)',
        'shop.test',
        'http://shop.test:8080/',
        'http://anna:secret@shop.test/',
        'http://[broken/',
        'http:///nothing',
    ],
)
async def test_only_plain_web_addresses_are_opened(server: str, address: str) -> None:
    async with browsing(server, {}) as (site, step):
        with pytest.raises(ToolError, match='Only web pages are opened'):
            await step('open', address=address)

    assert site.heard == []


@pytest.mark.parametrize('address', ['http://router.test/', 'http://us.test/', 'http://shop.test/away'])
async def test_a_name_or_a_redirect_that_leads_home_is_refused(server: str, address: str) -> None:
    async with browsing(server, {'/away': '-> http://192.168.1.1/admin'}) as (site, step):
        with pytest.raises(ToolError, match=r'Not opened: '):
            await step('open', address=address)

    assert [heard for heard in site.heard if 'shop.test/away' not in heard] == []


async def test_the_usual_ports_may_be_named(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (_, step):
        assert (await step('open', address='http://shop.test:80/'))['title'] == 'Shop'
        # Asked of the gate, which refuses this name.
        with pytest.raises(ToolError, match='This page could not be opened'):
            await step('open', address='https://router.test:443/')


async def test_a_page_reaches_nothing_on_the_browsers_own_computer(server: str) -> None:
    """Also not by itself, in a frame, a picture, a request or a socket: these too have to go by the gate."""
    reached: list[bytes] = []

    async def here(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        reached.append(await reader.read(100))
        writer.close()

    async with await asyncio.start_server(here, '127.0.0.1', 0) as listening:
        port = listening.sockets[0].getsockname()[1]
        tries = ''.join(
            f'<iframe src="http://{host}:{port}/frame"></iframe><img src="http://{host}:{port}/picture">'
            f"<script>fetch('http://{host}:{port}/asked', {{mode: 'no-cors'}}).catch(() => 0);"
            f"new WebSocket('ws://{host}:{port}/socket')</script>"
            for host in ('localhost', '127.0.0.1')
        )
        pages = {'/': f'{tries}<p>All tried</p>', '/away': f'-> http://127.0.0.1:{port}/'}
        async with browsing(server, pages) as (_, step):
            shown = await step('open', address='http://shop.test/')
            with pytest.raises(ToolError, match='Not opened: '):
                await step('open', address='http://shop.test/away')

    assert 'All tried' in shown['outline']
    assert reached == []


async def test_a_page_that_cannot_be_reached_says_so_and_the_next_one_opens(
    server: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger='marcel_kit.browser')
    async with browsing(server, {'/': ORDER}) as (_, step):
        with pytest.raises(ToolError, match='This page could not be opened'):
            await step('open', address='https://router.test/?name=Anna')
        shown = await step('open', address='http://shop.test/')

    assert shown['title'] == 'Shop'
    [logged] = [line.getMessage() for line in caplog.records if line.name == 'marcel_kit.browser']
    assert re.fullmatch(r'A page of router\.test was not opened: net::ERR_\w+', logged)


async def test_after_a_page_that_cannot_be_reached_chromiums_own_page_is_waited_for() -> None:
    # A page of this test: Chromium itself is at times so quick that nothing shows whether it was waited for (MAR-363).
    waited: list[tuple[str, float]] = []

    class Unreachable:
        async def goto(self, address: str, **_: object) -> None:
            raise Error(f'net::ERR_FAILED at {address}')

        async def wait_for_url(self, url: str, *, timeout: float, **_: object) -> None:
            waited.append((url, timeout))

    page: Any = Unreachable()
    with pytest.raises(ToolError, match='This page could not be opened'):
        await the_browser._go(page, 'http://shop.test/')

    assert waited == [('chrome-error:**', the_browser._ERROR_PAGE_WITHIN)]


async def test_a_page_that_never_answers_is_given_up_on(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    async with browsing(server, {}) as (site, step):
        await step('open', address='http://shop.test/')
        site.slow['/never'] = 60
        monkeypatch.setattr(the_browser, '_OPENS_WITHIN', 500)
        monkeypatch.setattr(the_browser, '_ERROR_PAGE_WITHIN', 500)
        # Less than Playwright's own patience.
        monkeypatch.setattr(the_browser, 'STEP_WITHIN', 5)
        with pytest.raises(ToolError, match='This page could not be opened'):
            await step('open', address='http://shop.test/never')


async def test_a_page_that_never_ends_loading_is_read_as_it_is(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(the_browser, '_LOADS_WITHIN', 500)
    async with browsing(server, {'/': ORDER, '/slow': '<p>Read this</p><img src="/never">'}) as (site, step):
        await step('open', address='http://shop.test/')
        site.slow['/never'] = 60
        monkeypatch.setattr(the_browser, 'STEP_WITHIN', 5)
        shown = await step('open', address='http://shop.test/slow')

    assert 'Read this' in shown['outline']


async def test_a_page_is_read_when_it_has_loaded(server: str) -> None:
    pages = {'/': '<p id="out">Wait</p><img src="/late"><script>onload = () => out.textContent = "Ready"</script>'}
    async with browsing(server, pages) as (site, step):
        site.slow['/late'] = 1.5
        shown = await step('open', address='http://shop.test/')

    assert 'Ready' in shown['outline']


async def test_what_the_browser_itself_says_is_given_in_one_line(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(the_browser, '_ACTS_WITHIN', 2000)
    pages = {'/': '<button>Under</button><div style="position: fixed; inset: 0">Over</div>'}
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        monkeypatch.setattr(the_browser, 'STEP_WITHIN', 5)
        with pytest.raises(ToolError) as said:
            await step('click', on=ref(shown, 'button "Under"'))

    assert str(said.value) == 'The browser said: Locator.click: Timeout 2000ms exceeded.'


async def test_a_link_to_the_home_is_refused_by_the_gate(server: str) -> None:
    pages = {'/': '<a href="http://192.168.1.1/">Plain</a> <a href="https://192.168.1.1/">Secure</a>'}
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        plain = await step('click', on=ref(shown, 'link "Plain"'))
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='This page could not be opened'):
            await step('click', on=ref(shown, 'link "Secure"'))

    assert 'Not opened' in plain['outline']
    assert {heard.split()[1].split('/')[0] for heard in site.heard} == {'shop.test'}


async def test_a_form_is_not_sent_by_a_click_and_says_what_it_holds(server: str) -> None:
    async with browsing(server, {'/': BOOKING}) as (site, step):
        shown = await step('open', address='http://shop.test/')
        await step('type', on=ref(shown, 'textbox "Name"'), text='Anna Peeters')
        await step('choose', on=ref(shown, 'combobox "Size"'), option='42')
        button = ref(shown, 'button "Order now"')
        with pytest.raises(ToolError, match='Nothing was sent') as refused:
            await step('click', on=button)
        held = exactly(refused)

        assert site.sent == []
        assert held == {
            'on': button,
            'site': 'shop.test',
            'address': 'http://shop.test/order',
            'sends': 'name: Anna Peeters\nsize: 2\ntoken: x7\ngo: 1',
        }

        sent = await step('send', **held)

    assert sent['address'] == 'http://shop.test/order'
    assert site.sent == [('/order', 'name=Anna Peeters&size=2&token=x7&go=1')]


async def test_a_click_or_enter_that_would_send_a_form_never_reaches_the_page(server: str) -> None:
    """What it holds is read before the click, so the page's own code hears nothing of it."""
    heard = "document.title = 'heard ' + event.type"
    pages = {
        '/': f"""<title>Quiet</title><form method="post"><input name="q" aria-label="Find" onkeydown="{heard}">
        <button onpointerdown="{heard}" onclick="{heard}">Go</button></form>"""
    }
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='This sends something'):
            await step('click', on=ref(shown, 'button "Go"'))
        with pytest.raises(ToolError, match='This sends something'):
            await step('type', on=ref(shown, 'textbox "Find"'), text='boots', enter=True)
        after = await step('read')

    assert after['title'] == 'Quiet'


async def test_enter_in_a_field_sends_a_form_only_after_a_yes_too(server: str) -> None:
    pages = {'/': '<form action="/find"><input name="q" aria-label="Find"></form>', '/find': 'Found 3'}
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        field = ref(shown, 'textbox "Find"')
        with pytest.raises(ToolError, match='Nothing was sent') as refused:
            await step('type', on=field, text='boots', enter=True)
        assert not any('/find' in heard for heard in site.heard)
        found = await step('send', **exactly(refused))

    assert exactly(refused) == {
        'on': field,
        'site': 'shop.test',
        'address': 'http://shop.test/find',
        'sends': 'q: boots',
    }
    assert (found['address'], found['outline']) == ('http://shop.test/find?q=boots', found['outline'])
    assert 'Found 3' in found['outline']


async def test_enter_in_a_field_without_a_form_is_only_a_key(server: str) -> None:
    pages = {
        '/': """<input aria-label="Filter" onkeydown="if (event.key === 'Enter') out.textContent = 'All ' + value">
        <p id="out"></p>"""
    }
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        done = await step('type', on=ref(shown, 'textbox "Filter"'), text='blue', enter=True)
        after = await step('read')

    assert done == {'address': 'http://shop.test/', 'done': 'Filled in.', 'held': []}
    assert 'All blue' in after['outline']


async def test_typing_without_enter_leaves_the_form_alone(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (_, step):
        shown = await step('open', address='http://shop.test/')
        done = await step('type', on=ref(shown, 'textbox "Name"'), text='Anna')
        after = await step('read')

    assert done == {'address': 'http://shop.test/', 'done': 'Filled in.', 'held': []}
    assert re.search(r'textbox "Name"[^\n]*: Anna', after['outline'])


async def test_a_yes_to_other_words_than_the_form_holds_sends_nothing(server: str) -> None:
    async with browsing(server, {'/': BOOKING}) as (site, step):
        shown = await step('open', address='http://shop.test/')
        await step('type', on=ref(shown, 'textbox "Name"'), text='Anna')
        said = {'on': ref(shown, 'button "Order now"'), 'site': 'shop.test', 'address': 'http://shop.test/order'}
        with pytest.raises(ToolError, match='Click on it first'):
            await step('send', **said, sends='name: Anna')
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=said['on'])
        for other in ({'sends': 'name: Bram'}, {'site': 'other.test'}, {'address': 'http://shop.test/'}, {'on': 'e1'}):
            with pytest.raises(ToolError, match='What would be sent now is not that') as again:
                await step('send', **exactly(refused) | other)
            assert exactly(again) == exactly(refused)

    assert exactly(refused)['sends'].startswith('name: Anna\n')
    assert site.sent == []


@pytest.mark.parametrize(
    'script',
    [
        'document.forms[0].submit()',
        'document.forms[0].requestSubmit()',
        'HTMLFormElement.prototype.submit.call(document.forms[0])',
    ],
)
async def test_a_form_the_pages_own_code_sends_is_held_back_until_a_yes(server: str, script: str) -> None:
    pages = {
        '/': f"""<form action="/order" method="post"><label>Name <input name="name" value="Anna"></label></form>
        <div role="button" tabindex="0" onclick="{script}">Go on</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=ref(shown, 'button "Go on"'))
        assert site.sent == []
        with pytest.raises(ToolError, match='What would be sent now is not that') as again:
            await step('send', **exactly(refused) | {'sends': 'name: Bram'})
        assert exactly(again) == exactly(refused)
        assert site.sent == []
        await step('send', **exactly(refused))

    assert exactly(refused)['sends'] == 'name: Anna'
    assert site.sent == [('/order', 'name=Anna')]


async def test_a_list_that_sends_its_form_is_held_back_and_chosen_from_again_after_a_yes(server: str) -> None:
    pages = {
        '/': """<form action="/order" method="post"><select name="size" aria-label="Size"
        onchange="this.form.submit()"><option>41</option><option>42</option></select></form>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('choose', on=ref(shown, 'combobox "Size"'), option='42')
        assert site.sent == []
        await step('send', **exactly(refused))

    assert site.sent == [('/order', 'size=42')]


async def test_choosing_from_a_list_that_sends_nothing_says_what_was_chosen(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (_, step):
        shown = await step('open', address='http://shop.test/')
        done = await step('choose', on=ref(shown, 'combobox "Size"'), option='42')

    assert done == {'address': 'http://shop.test/', 'done': 'Chose 42.', 'held': []}


UNDOES = """<form action="/order" method="post"><input name="name" value="Anna"></form>
<div role="button" tabindex="0" onclick="
  document.documentElement.getAttribute = () => JSON.stringify(['http://shop.test/order', 'name=Anna']);
  document.forms[0].submit()">Go on</div>"""
"""A page that undoes the check in it, and then sends its form."""


async def test_one_yes_does_not_let_a_later_form_go(server: str) -> None:
    async with browsing(server, {'/': BOOKING, '/undoes': UNDOES}) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError) as refused:
            await step('click', on=ref(shown, 'button "Order now"'))
        await step('send', **exactly(refused))
        assert [path for path, _ in site.sent] == ['/order']
        shown = await step('open', address='http://shop.test/undoes')
        with contextlib.suppress(ToolError):
            await step('click', on=ref(shown, 'button "Go on"'))

    assert [path for path, _ in site.sent] == ['/order']


async def test_a_yes_that_was_not_used_does_not_stay_on_the_page(server: str) -> None:
    pages = {
        '/': """<form action="/find"><input name="name" value="Anna"></form>
        <div role="button" tabindex="0" onclick="window.times = (window.times || 0) + 1;
          if (times !== 2) document.forms[0].submit()">Go on</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=ref(shown, 'button "Go on"'))
        # The person said yes, but this time the click sends no form.
        await step('send', **exactly(refused))
        with pytest.raises(ToolError, match='This sends something'):
            await step('click', on=ref(shown, 'button "Go on"'))

    assert not any('/find' in heard for heard in site.heard)


async def test_what_is_sent_from_a_page_that_closes_itself_is_told_with_the_page_under_it(server: str) -> None:
    pages = {
        '/': """<title>One</title><div role="button" tabindex="0" onclick="window.open('/two')">Two</div>""",
        '/two': """<title>Two</title><div role="button" tabindex="0"
        onclick="navigator.sendBeacon('/yes', 'anna'); window.close()">Yes</div>""",
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        shown = await step('click', on=ref(shown, 'button "Two"'))
        assert shown['title'] == 'Two'
        after = await step('click', on=ref(shown, 'button "Yes"'))

    assert after['title'] == 'One'
    assert after['held'] == ['POST shop.test/yes: not sent, and the page went on without it']
    assert site.sent == []


async def test_a_page_that_undoes_the_check_still_cannot_post_a_form(server: str) -> None:
    """The gate holds it, which the page's own code cannot reach."""
    async with browsing(server, {'/': UNDOES}) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with contextlib.suppress(ToolError):
            await step('click', on=ref(shown, 'button "Go on"'))

    assert site.sent == []


async def test_what_a_page_sends_without_a_form_is_held_back_until_a_yes(server: str) -> None:
    """The gap of MAR-278, closed by the gate: on any click, a page's own code could send something."""
    pages = {
        '/': """<div role="button" tabindex="0"
        onclick="fetch('/subscribe', {method: 'POST', body: 'anna'})">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        button = ref(shown, 'button "Keep me posted"')
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=button)
        assert site.sent == []
        assert exactly(refused) == {
            'on': button,
            'site': 'shop.test',
            'address': 'http://shop.test/subscribe',
            'sends': 'anna',
        }
        sent = await step('send', **exactly(refused))

    assert site.sent == [('/subscribe', 'anna')]
    assert sent['held'] == []


async def test_a_form_for_another_site_is_refused_without_a_question(server: str) -> None:
    pages = {'/': '<form action="http://other.test/in" method="post"><button aria-label="Join"></button></form>'}
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='for another site') as refused:
            await step('click', on=ref(shown, 'button "Join"'))

    assert '{' not in str(refused.value)
    assert site.heard == ['GET shop.test/']


async def test_a_search_on_another_site_says_which(server: str) -> None:
    pages = {'/': '<form action="http://other.test/find"><input name="q" value="boots"><button>Find</button></form>'}
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError) as refused:
            await step('click', on=ref(shown, 'button "Find"'))
        await step('send', **exactly(refused))

    assert exactly(refused)['site'] == 'other.test'
    assert site.heard[-1] == 'GET other.test/find?q=boots'


async def test_a_password_is_never_typed_nor_sent(server: str) -> None:
    pages = {
        '/': '<form method="post"><input type="password" aria-label="Password"><button>Sign in</button></form>',
        '/kept': '<form method="post"><input type="password" name="p" value="x"><button>Sign in</button></form>',
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='does not sign in'):
            await step('type', on=ref(shown, 'textbox "Password"'), text='secret')
        shown = await step('open', address='http://shop.test/kept')
        button = ref(shown, 'button "Sign in"')
        with pytest.raises(ToolError, match='does not sign in'):
            await step('click', on=button)
        with pytest.raises(ToolError, match='does not sign in'):
            await step('type', on=ref(shown, 'textbox'), text='x', enter=True)

    assert site.sent == []


async def test_a_form_too_long_to_show_is_not_sent(server: str) -> None:
    async with browsing(server, {'/': BOOKING}) as (site, step):
        shown = await step('open', address='http://shop.test/')
        await step('type', on=ref(shown, 'textbox "Name"'), text='x y ' * the_browser.LONGEST_SENT)
        with pytest.raises(ToolError, match='This holds more than the person can be shown'):
            await step('click', on=ref(shown, 'button "Order now"'))

    assert site.sent == []


async def test_what_a_form_holds_is_shown_as_typed_up_to_the_most_that_can_be_shown(server: str) -> None:
    pages = {'/': '<form><input name="q" aria-label="Q"></form>'}
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        typed = 'Zoë y'.ljust(the_browser.LONGEST_SENT - len('q: ') - len('http://shop.test/'), 'x')
        with pytest.raises(ToolError) as refused:
            await step('type', on=ref(shown, 'textbox "Q"'), text=typed, enter=True)

    assert f'q: {typed}' in str(refused.value)


async def test_nothing_is_downloaded(server: str) -> None:
    async with (
        browsers_on(server, {'/': '<a href="/file" download>Get</a>'}) as (_, browsers),
        browsers.step('anna', opens=True) as task,
    ):
        await task.page.goto('http://shop.test/')
        async with task.page.expect_download() as coming:
            await task.page.click('a')
        download = await coming.value
        # Refused, and not fetched and then thrown away.
        assert await download.failure() is not None


async def test_a_page_cannot_leave_a_program_behind_in_the_browser(server: str) -> None:
    """A service worker, whose requests would not pass the check on what a page asks for."""
    pages = {'/worker.js': "addEventListener('fetch', () => 0)"}
    async with browsers_on(server, pages) as (site, browsers), browsers.step('anna', opens=True) as task:
        # Only a secure page may start one, and this name counts as that.
        await task.page.goto('http://shop.localhost/')
        assert await task.page.evaluate("'serviceWorker' in navigator")
        await task.page.evaluate("navigator.serviceWorker.register('/worker.js').then(() => 0)")

    assert site.heard == ['GET shop.localhost/']


async def test_a_long_page_comes_in_parts(server: str) -> None:
    rows = ''.join(f'<p>row number {number}</p>' for number in range(900))
    async with browsing(server, {'/': rows}) as (_, step):
        first = await step('open', address='http://shop.test/')
        last = await step('read', part=first['parts'])
        beyond = await step('read', part=99)
        before = await step('read', part=0)

    assert first['parts'] > 1 and first['part'] == 1
    assert len(first['outline']) == the_browser.PART
    assert 'row number 0' in first['outline'] and 'row number 899' not in first['outline']
    assert 'row number 899' in last['outline'] and last['part'] == first['parts']
    assert (beyond['part'], before['part']) == (first['parts'], 1)


async def test_a_picture_shows_the_page(server: str) -> None:
    async with (
        browsers_on(server, {'/': ORDER}) as (_, browsers),
        connect(serve('family', browser(browsers), kit=1), caller=ANNA) as client,
    ):
        await client.call_tool('browser_open', {'address': 'http://shop.test/'})
        answer = await client.call_tool('browser_picture', {})

    assert isinstance(answer.content[0], ImageContent)
    assert answer.structured_content == {'address': 'http://shop.test/'}


async def test_a_page_that_opens_by_itself_is_the_one_shown_and_back_closes_it(server: str) -> None:
    pages = {'/': '<title>One</title><a href="/two" target="_blank">Two</a>', '/two': '<title>Two</title>Hello'}
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        new = await step('click', on=ref(shown, 'link "Two"'))
        back = await step('back')

    assert (new['title'], back['title']) == ('Two', 'One')


async def test_a_ref_that_is_not_there_is_refused_in_words(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (_, step):
        await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='is not a ref of the outline'):
            await step('click', on='e1 >> body')
        with pytest.raises(ToolError, match='That is not on the page now'):
            await step('click', on='e999')


async def test_every_step_but_opening_needs_an_open_page(server: str) -> None:
    async with browsing(server, {}) as (_, step):
        assert await step('close') == {'closed': False}
        with pytest.raises(ToolError, match='No page is open'):
            await step('read')
        assert await step('close') == {'closed': False}


async def test_two_members_never_share_a_profile(server: str) -> None:
    async with (
        browsers_on(server, {'/': ORDER}) as (site, browsers),
        steps(browsers, ANNA) as anna,
        steps(browsers, BRAM) as bram,
    ):
        await anna('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='No page is open'):
            await bram('read')
        site.cookies.clear()
        await bram('open', address='http://shop.test/sizes')
        assert set(site.cookies) == {''}
        assert (await anna('read'))['address'] == 'http://shop.test/'
        site.cookies.clear()
        await anna('open', address='http://shop.test/')
        assert 'basket=full' in site.cookies
        assert await bram('close') == {'closed': True}
        assert (await anna('read'))['title'] == 'Shop'


async def test_nothing_is_kept_between_two_tasks(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (site, step):
        await step('open', address='http://shop.test/')
        assert await step('close') == {'closed': True}
        with pytest.raises(ToolError, match='No page is open'):
            await step('read')
        site.cookies.clear()
        await step('open', address='http://shop.test/')

    assert set(site.cookies) == {''}


async def test_a_page_nobody_uses_is_closed(server: str) -> None:
    async with browsers_on(server, {'/': ORDER}, idle=0.2) as (_, browsers), steps(browsers) as step:
        await step('open', address='http://shop.test/')
        await asyncio.sleep(1.5)
        with pytest.raises(ToolError, match='No page is open'):
            await step('read')


async def test_a_third_browser_waits_for_a_place(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(the_browser, 'WAITS_FOR_A_PLACE', 0.2)
    async with browsers_on(server, {'/': ORDER}) as (_, browsers):
        async with browsers.step('anna', opens=True), browsers.step('bram', opens=True):
            with pytest.raises(ToolError, match='Every browser is in use'):
                async with browsers.step('carl', opens=True):
                    pass
        await browsers.close('anna')
        async with browsers.step('carl', opens=True) as task:
            assert task.page.url == 'about:blank'


async def test_closing_gives_back_the_place_and_forgets_the_clock_also_when_the_browser_breaks(server: str) -> None:
    async with browsers_on(server, {}) as (_, browsers):
        for _ in range(the_browser.AT_ONCE + 1):
            async with browsers.step('anna', opens=True) as task:
                closes = task.browser.close

            async def breaks(closes: Callable[[], Awaitable[None]] = closes) -> None:
                await closes()
                raise Error('it broke')

            task.browser.close = breaks  # type: ignore[method-assign]
            assert await browsers.close('anna')
            # Or it would close the next task's page.
            assert task.idle is not None and task.idle.cancelled()


async def test_when_the_service_stops_every_browser_is_closed_and_the_library_with_the_last(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    happened: list[str] = []

    class Watched:
        async def start(self) -> Any:
            library = await async_playwright().start()
            stops = library.stop
            happened.append('started')

            async def stop() -> None:
                happened.append('stopped')
                await stops()

            library.stop = stop  # type: ignore[method-assign]
            return library

    monkeypatch.setattr(the_browser, 'async_playwright', Watched)
    async with browsers_on(server, {}) as (_, browsers):
        for _ in range(2):
            async with browsers.step('anna', opens=True) as annas, browsers.step('bram', opens=True) as brams:
                pass
            await browsers.close('anna')
            happened.append('one left')
            async with browsers.step('anna', opens=True) as annas:
                pass
            await browsers.close_all()
            assert not annas.browser.is_connected() and not brams.browser.is_connected()

    assert happened == ['started', 'one left', 'stopped'] * 2


async def test_a_browser_that_does_not_answer_is_given_up_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(the_browser, '_OPENS_WITHIN', 300)
    monkeypatch.setattr(the_browser, 'STEP_WITHIN', 5)

    async def silent(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # Until who asked is gone, or the test has failed.
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(reader.read(), 10)
        writer.close()

    async with await asyncio.start_server(silent, '127.0.0.1', 0) as listening:
        address = f'ws://127.0.0.1:{listening.sockets[0].getsockname()[1]}/'
        with pytest.raises(ToolError, match='The browser is not running just now'):
            async with a_web({}) as web, Browsers(address, web.gate, web.orders).step('anna', opens=True):
                pass


async def test_a_browser_that_is_not_there_says_so_and_takes_no_place(caplog: pytest.LogCaptureFixture) -> None:
    nowhere = Browsers('ws://127.0.0.1:9/', 'http://127.0.0.1', '/nowhere/orders')
    for _ in range(the_browser.AT_ONCE + 1):
        with pytest.raises(ToolError, match='The browser is not running just now'):
            async with nowhere.step('anna', opens=True):
                pass
    warned = [line for line in caplog.records if line.name == 'marcel_kit.browser']
    assert {line.getMessage() for line in warned} == {
        'The browser could not be started at ws://127.0.0.1:9/, with its gate at /nowhere/orders'
    }
    assert all(line.exc_info and isinstance(line.exc_info[1], FileNotFoundError) for line in warned)


async def test_a_browser_that_stopped_says_so_and_the_next_page_opens_in_a_new_one(server: str) -> None:
    async with browsers_on(server, {'/': ORDER}) as (_, browsers), steps(browsers) as step:
        await step('open', address='http://shop.test/')
        async with browsers.step('anna') as task:
            await task.browser.close()
        with pytest.raises(ToolError, match='The browser stopped, and its pages are gone'):
            await step('read')
        assert (await step('open', address='http://shop.test/'))['title'] == 'Shop'


async def test_a_page_that_takes_too_long_is_said_to_in_the_log(
    server: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger='marcel_kit.browser')
    async with browsing(server, {'/': ORDER}) as (_, step):
        await step('open', address='http://shop.test/')
        monkeypatch.setattr(the_browser, '_OPENS_WITHIN', 1)
        with pytest.raises(ToolError, match='This page could not be opened'):
            await step('open', address='http://shop.test/?name=Anna')

    said = [line.getMessage() for line in caplog.records if line.name == 'marcel_kit.browser']
    assert said == ['A page of shop.test was not opened: it took too long']


async def test_a_step_that_takes_too_long_is_broken_off(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    async with browsers_on(server, {}) as (_, browsers):
        async with browsers.step('anna', opens=True):
            pass
        monkeypatch.setattr(the_browser, 'STEP_WITHIN', 0.1)
        with pytest.raises(ToolError, match='This took too long'):
            async with browsers.step('anna'):
                await asyncio.sleep(5)


def test_the_addresses_come_from_the_familys_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    unset = Browsers()
    monkeypatch.setenv('MARCEL_KIT_BROWSER', 'ws://elsewhere:1/')
    monkeypatch.setenv('MARCEL_KIT_GATE', 'http://elsewhere:2')
    monkeypatch.setenv('MARCEL_KIT_GATE_ORDERS', '/else/where')
    named = Browsers()

    assert (unset.server, unset.gate, unset.orders) == ('ws://browser:3000/', 'http://gate', '/gate/orders')
    assert (named.server, named.gate, named.orders) == ('ws://elsewhere:1/', 'http://elsewhere:2', '/else/where')
