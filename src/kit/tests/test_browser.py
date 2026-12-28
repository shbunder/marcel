"""The browser: Marcel reads public web pages and clicks around in them, for one member at a time (MAR-278).

A real Chromium, through Playwright's server and the real gate, on a web site of these tests.
"""

import asyncio
import contextlib
import json
import re
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator, Mapping
from typing import Any

import pytest
from fastmcp.exceptions import ToolError
from mcp.types import ImageContent

from marcel_kit import Caller, serve
from marcel_kit import browser as the_browser
from marcel_kit.browser import Browsers, browser
from marcel_kit.testing import check, connect
from tests.a_browser import Site, a_browser_server, browsers_on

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
    return json.loads(said[said.index('{') :])


def test_the_browser_follows_the_kits_rules() -> None:
    check(serve('family', browser(), kit=1))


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


async def test_a_page_that_cannot_be_reached_says_so_and_the_next_one_opens(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (_, step):
        with pytest.raises(ToolError, match='This page could not be opened'):
            await step('open', address='https://router.test/')
        shown = await step('open', address='http://shop.test/')

    assert shown['title'] == 'Shop'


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
    async with browsing(server, {'/': ORDER}) as (site, step):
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
            'sends': 'Name: Anna Peeters\nSize: 42\n(and 1 filled in by the page itself)\nButton: Order now',
        }

        sent = await step('send', **held)

    assert sent['address'] == 'http://shop.test/order'
    assert site.sent == [('/order', 'name=Anna Peeters&size=2&token=x7&go=1')]


async def test_enter_in_a_field_sends_a_form_only_after_a_yes_too(server: str) -> None:
    pages = {'/': '<form action="/find"><input name="q" aria-label="Find"></form>', '/find': 'Found 3'}
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        field = ref(shown, 'textbox "Find"')
        with pytest.raises(ToolError, match='Nothing was sent') as refused:
            await step('type', on=field, text='boots', enter=True)
        assert not any('/find' in heard for heard in site.heard)
        found = await step('send', **exactly(refused))

    assert exactly(refused) == {'on': field, 'site': 'shop.test', 'sends': 'Find: boots'}
    assert (found['address'], found['outline']) == ('http://shop.test/find?q=boots', found['outline'])
    assert 'Found 3' in found['outline']


async def test_enter_in_a_field_without_a_form_is_only_a_key(server: str) -> None:
    pages = {
        '/': """<input aria-label="Filter" onkeydown="if (event.key === 'Enter') out.textContent = value">
        <p id="out"></p>"""
    }
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        done = await step('type', on=ref(shown, 'textbox "Filter"'), text='blue', enter=True)
        after = await step('read')

    assert done == {'address': 'http://shop.test/', 'done': 'Filled in.'}
    assert 'paragraph' in after['outline'] and 'blue' in after['outline']


async def test_typing_without_enter_leaves_the_form_alone(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (_, step):
        shown = await step('open', address='http://shop.test/')
        done = await step('type', on=ref(shown, 'textbox "Name"'), text='Anna')
        after = await step('read')

    assert done == {'address': 'http://shop.test/', 'done': 'Filled in.'}
    assert re.search(r'textbox "Name"[^\n]*: Anna', after['outline'])


async def test_a_yes_to_other_words_than_the_form_holds_sends_nothing(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (site, step):
        shown = await step('open', address='http://shop.test/')
        await step('type', on=ref(shown, 'textbox "Name"'), text='Anna')
        button = ref(shown, 'button "Order now"')
        with pytest.raises(ToolError, match='The form does not hold that') as refused:
            await step('send', on=button, site='shop.test', sends='Name: Bram')
        with pytest.raises(ToolError, match='The form does not hold that'):
            await step('send', **exactly(refused) | {'site': 'other.test'})

    assert exactly(refused)['sends'].startswith('Name: Anna\n')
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
        with pytest.raises(ToolError, match='This sends a form') as refused:
            await step('click', on=ref(shown, 'button "Go on"'))
        assert site.sent == []
        with pytest.raises(ToolError, match='The form does not hold that'):
            await step('send', **exactly(refused) | {'sends': 'Name: Bram'})
        assert site.sent == []
        await step('send', **exactly(refused))

    assert exactly(refused)['sends'] == 'Name: Anna'
    assert site.sent == [('/order', 'name=Anna')]


async def test_a_list_that_sends_its_form_is_held_back(server: str) -> None:
    pages = {
        '/': """<form action="/order" method="post"><select name="size" aria-label="Size"
        onchange="this.form.submit()"><option>41</option><option>42</option></select></form>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='This sends a form'):
            await step('choose', on=ref(shown, 'combobox "Size"'), option='42')

    assert site.sent == []


async def test_a_page_that_undoes_the_check_still_cannot_post_a_form(server: str) -> None:
    """The third place a form is held back: the browser itself, which the page's own code cannot reach."""
    pages = {
        '/': """<form action="/order" method="post"><input name="name" value="Anna"></form>
        <div role="button" tabindex="0" onclick="
          document.documentElement.getAttribute = () => JSON.stringify(['shop.test', 'name: Anna']);
          document.forms[0].submit()">Go on</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with contextlib.suppress(ToolError):
            await step('click', on=ref(shown, 'button "Go on"'))

    assert site.sent == []


async def test_what_a_page_sends_without_a_form_is_not_stopped(server: str) -> None:
    """The known gap (`design/the-web`): on any click, a page's own code can send something. Nothing tells it from a
    click that only opens a menu, so nobody is asked. WEB-3 settles this before Marcel signs in anywhere."""
    pages = {
        '/': """<div role="button" tabindex="0"
        onclick="fetch('/subscribe', {method: 'POST', body: 'anna'})">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        await step('click', on=ref(shown, 'button "Keep me posted"'))

    assert site.sent == [('/subscribe', 'anna')]


async def test_the_helper_can_ask_first_for_something_sent_without_a_form(server: str) -> None:
    pages = {
        '/': """<div role="button" tabindex="0"
        onclick="fetch('/subscribe', {method: 'POST', body: 'anna'})">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        button = ref(shown, 'button "Keep me posted"')
        with pytest.raises(ToolError, match=r'This page is on shop\.test, not on other\.test\. Nothing was sent\.'):
            await step('send', on=button, site='other.test', sends='Sign up')
        assert site.sent == []
        await step('send', on=button, site='shop.test', sends='Sign up')

    assert site.sent == [('/subscribe', 'anna')]


async def test_a_form_that_goes_to_another_site_says_so(server: str) -> None:
    pages = {'/': '<form action="http://other.test/in" method="post"><button aria-label="Join"></button></form>'}
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError) as refused:
            await step('click', on=ref(shown, 'button "Join"'))
        await step('send', **exactly(refused))

    assert exactly(refused)['site'] == 'other.test (from a page of shop.test)'
    assert exactly(refused)['sends'] == 'Button: Join'
    assert 'POST other.test/in' in site.heard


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
            await step('send', on=button, site='shop.test', sends='p: x\nButton: Sign in')

    assert site.sent == []


async def test_a_form_too_long_to_show_is_not_sent(server: str) -> None:
    async with browsing(server, {'/': ORDER}) as (site, step):
        shown = await step('open', address='http://shop.test/')
        await step('type', on=ref(shown, 'textbox "Name"'), text='x' * the_browser.LONGEST_SENT)
        with pytest.raises(ToolError, match='holds more than the person can be shown'):
            await step('click', on=ref(shown, 'button "Order now"'))

    assert site.sent == []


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


async def test_a_browser_that_is_not_there_says_so_and_takes_no_place() -> None:
    nowhere = Browsers('ws://127.0.0.1:9/', 'http://127.0.0.1:9')
    for _ in range(the_browser.AT_ONCE + 1):
        with pytest.raises(ToolError, match='The browser is not running just now'):
            async with nowhere.step('anna', opens=True):
                pass


async def test_a_browser_that_stopped_says_so_and_the_next_page_opens_in_a_new_one(server: str) -> None:
    async with browsers_on(server, {'/': ORDER}) as (_, browsers), steps(browsers) as step:
        await step('open', address='http://shop.test/')
        async with browsers.step('anna') as task:
            await task.browser.close()
        with pytest.raises(ToolError, match='The browser stopped, and its pages are gone'):
            await step('read')
        assert (await step('open', address='http://shop.test/'))['title'] == 'Shop'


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
    named = Browsers()

    assert (unset.server, unset.gate) == ('ws://browser:3000/', 'http://gate:3128')
    assert (named.server, named.gate) == ('ws://elsewhere:1/', 'http://elsewhere:2')
