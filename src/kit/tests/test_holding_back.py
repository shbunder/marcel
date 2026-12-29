"""Nothing leaves the browser without a yes (MAR-357): a real Chromium behind the real gate, on a web of these tests.

What arrived is read from the site itself (`Site.sent`), never from what the browser says it held.
"""

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import AsyncGenerator, Iterator
from typing import Any

import pytest
from fastmcp.exceptions import ToolError

from marcel_kit import Caller, serve
from marcel_kit import browser as the_browser
from marcel_kit.browser import browser
from marcel_kit.orders import Orders
from marcel_kit.testing import connect
from tests.a_browser import Site, a_browser_server, browsers_on
from tests.test_browser import Step, browsing, exactly, ref

pytestmark = pytest.mark.anyio


@pytest.fixture(scope='module')
def server() -> Iterator[str]:
    with a_browser_server() as address:
        yield address


# Each way to send, as research/mar-354-holding-back has them.

LEAVING = "addEventListener('pagehide', () => {{ {} }}); location = '/next'"
BLANK = "const frame = document.createElement('iframe'); document.body.append(frame); frame.contentWindow.{}"
SOCKET = "new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/s')"
IN_A_WORKER = 'new Worker(URL.createObjectURL(new Blob([`{}`])))'
SHARED = "new SharedWorker('/worker.js')"

WAYS = {
    'fetch': "fetch('/s', {method: 'POST', body: 'x'})",
    'delete': "fetch('/s', {method: 'DELETE'})",
    'a method of its own': "fetch('/s', {method: 'ORDER'})",
    'xhr': "const x = new XMLHttpRequest(); x.open('PUT', '/s'); x.send('x')",
    'to another site': "fetch('//other.test/s', {method: 'POST', mode: 'no-cors', body: 'x'})",
    'beacon': "navigator.sendBeacon('/s', 'x')",
    'ping': "const a = document.createElement('a'); a.href = '#'; a.ping = '/s'; document.body.append(a); a.click()",
    'form': "const f = document.createElement('form'); f.method = 'post'; f.action = '/s'; document.body.append(f);"
    ' f.submit()',
    'form in a new window': "const f = document.createElement('form'); f.method = 'post'; f.action = '/s';"
    " f.target = '_blank'; document.body.append(f); f.submit()",
    'form of a frame': "const i = document.createElement('iframe'); i.src = '/framed'; document.body.append(i)",
    'frame of another site': "const i = document.createElement('iframe'); i.src = '//other.test/framed';"
    ' document.body.append(i)',
    'beacon while leaving': LEAVING.format("navigator.sendBeacon('/s', 'x')"),
    'keepalive while leaving': LEAVING.format("fetch('/s', {method: 'POST', body: 'x', keepalive: true})"),
    'ping while leaving': "const a = document.createElement('a'); a.href = '/next'; a.ping = '/s';"
    ' document.body.append(a); a.click()',
    'beacon of a blank frame': BLANK.format("navigator.sendBeacon('/s', 'x')"),
    'keepalive of a blank frame': BLANK.format("fetch('/s', {method: 'POST', body: 'x', keepalive: true})"),
    'worker': "new Worker('/worker.js')",
    'blob worker': IN_A_WORKER.format("fetch('${location.origin}/s', {method: 'POST', body: 'x'})"),
    'shared worker': SHARED,
    'shared worker of a blank frame': BLANK.format(SHARED.removeprefix('new ').join(['eval("new ', '")'])),
    'socket': SOCKET,
    'socket in a worker': IN_A_WORKER.format("new WebSocket('${location.origin.replace('http', 'ws')}/s')"),
    'get with another method': "fetch('/s', {headers: {'X-HTTP-Method-Override': 'POST'}})",
    'get with _method': "fetch('/s?_method=delete')",
}
PAGES = {
    '/next': '<title>Next</title>',
    '/framed': "<script>fetch('/s', {method: 'POST', body: 'x'}); navigator.sendBeacon('/s', 'x')</script>",
    '/worker.js': "fetch('/s', {method: 'POST', body: 'x'}); if (self.onconnect !== undefined) 0",
}


@contextlib.asynccontextmanager
async def watched(server: str, pages: dict[str, str]) -> AsyncGenerator[Any]:
    async with browsers_on(server, pages) as (site, browsers), browsers.step('anna', opens=True) as task:
        yield site, task


async def held_at_the_gate(task: Any) -> list[str]:
    """What the gate says it held, once something was."""
    held: list[str] = []
    for _ in range(50):
        more, _ = await task.orders.held()
        held += [sending.where for sending in more]
        if held:
            break
        await asyncio.sleep(0.1)
    return held


@pytest.mark.parametrize('scheme', ['http', 'https'])
@pytest.mark.parametrize('way', WAYS)
async def test_every_way_a_page_can_send_is_held_at_the_gate(server: str, way: str, scheme: str) -> None:
    async with watched(server, PAGES) as (site, task):
        await task.page.goto(f'{scheme}://shop.test/')
        with contextlib.suppress(the_browser.Error):
            await task.page.evaluate(f'() => {{ {WAYS[way]} }}')
        held = await held_at_the_gate(task)

    assert held and all('/s' in where for where in held)
    assert site.sent == []
    assert not any('/s' in heard for heard in site.heard)


@pytest.mark.parametrize('scheme', ['http', 'https'])
async def test_a_report_of_a_pages_own_rules_is_held_at_the_gate(server: str, scheme: str) -> None:
    async with watched(server, {'/': '<img src="/not-allowed.png">'}) as (site, task):
        site.more['/'] = "Content-Security-Policy: img-src 'none'; report-uri /s"
        await task.page.goto(f'{scheme}://shop.test/')
        held = await held_at_the_gate(task)

    assert held == ['POST shop.test/s']
    assert site.sent == []


SUBSCRIBE = """<title>News</title><div role="button" tabindex="0"
onclick="fetch('/subscribe', {method: 'POST', body: new URLSearchParams({who: 'anna'})})">Keep me posted</div>"""


async def asked(step: Step, scheme: str = 'http', what: str = 'button "Keep me posted"') -> dict[str, str]:
    """Open the page, click, and get what the person is asked."""
    shown = await step('open', address=f'{scheme}://shop.test/')
    with pytest.raises(ToolError, match='This sends something') as refused:
        await step('click', on=ref(shown, what))
    return exactly(refused)


@pytest.mark.parametrize('scheme', ['http', 'https'])
async def test_a_yes_lets_one_sending_go_and_no_second(server: str, scheme: str) -> None:
    twice = SUBSCRIBE.replace("onclick=\"fetch('/subscribe'", "onclick=\"for (const _ of [1, 2, 3]) fetch('/subscribe'")
    async with browsing(server, {'/': twice}) as (site, step):
        shown = await step('open', address=f'{scheme}://shop.test/')
        button = ref(shown, 'button "Keep me posted"')
        with pytest.raises(ToolError) as refused:
            await step('click', on=button)
        said = exactly(refused)
        after = await step('send', **said)
        assert said['address'] == f'{scheme}://shop.test/subscribe'
        assert said['sends'] == 'who: anna'
        assert site.sent == [('/subscribe', 'who=anna')]
        # On a busy computer one can come after its step, and then counts as nobody's.
        why = ('one yes is for one sending', 'nobody clicked for it')
        assert after['held'] and {*after['held']} <= {f'POST shop.test/subscribe: not sent, because {w}' for w in why}
        # And none later: the same yes counts no second time, and a click is held back again.
        with pytest.raises(ToolError, match='Click on it first'):
            await step('send', **said)
        with pytest.raises(ToolError, match='This sends something'):
            await step('click', on=said['on'])

    assert site.sent == [('/subscribe', 'who=anna')]


@pytest.mark.parametrize('way', ['http://other.test/in', 'https://other.test/in'])
async def test_after_a_yes_a_redirect_to_another_site_is_held_again(server: str, way: str) -> None:
    async with browsing(server, {'/': SUBSCRIBE, '/subscribe': f'=> {way}'}) as (site, step):
        after = await step('send', **await asked(step))

    assert site.sent == [('/subscribe', 'who=anna')]
    # Before it sends to another site, a page's own code has its browser ask whether that is allowed.
    assert not any(heard.startswith('POST other.test') for heard in site.heard)
    assert after['title'] == 'News'


async def test_a_form_that_is_led_on_to_another_site_after_a_yes_is_held_there(server: str) -> None:
    form = '<form action="/in" method="post"><input name="who" value="anna"><button>Join</button></form>'
    async with browsing(server, {'/': form, '/in': '=> https://other.test/in'}) as (site, step):
        after = await step('send', **await asked(step, 'https', 'button "Join"'))

    assert site.sent == [('/in', 'who=anna')]
    assert after['held'] == ['POST other.test/in: not sent, because one yes is for one sending']


async def test_changed_content_is_asked_about_again_and_after_a_second_time_not_any_more(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Once it came there is nothing more to wait for.
    monkeypatch.setattr(the_browser, '_SENT_WITHIN', 600)
    pages = {
        '/': """<div role="button" tabindex="0" onclick="window.times = (window.times || 0) + 1;
        fetch('/subscribe', {method: 'POST', body: 'time ' + times})">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        first = await asked(step)
        with pytest.raises(ToolError, match='What would be sent now is not that') as changed:
            await step('send', **first)
        second = exactly(changed)
        with pytest.raises(ToolError, match='another thing each time') as over:
            await step('send', **second)
        # Nor by a new click.
        after = await step('click', on=first['on'])

    assert (first['sends'], second['sends']) == ('time 1', 'time 2')
    assert '{' not in str(over.value)
    assert len(after['held']) == 1 and 'another thing each time' in after['held'][0]
    assert site.sent == []


async def test_what_was_asked_again_goes_after_the_second_yes(server: str) -> None:
    """A form whose page adds something at the last moment: read before the click it is not all of it."""
    pages = {
        '/': """<form action="/in" method="post" onsubmit="token.value = 'x7'"><input name="who" value="anna">
        <input type="hidden" id="token" name="token"><button>Join</button></form>"""
    }
    async with browsing(server, pages) as (site, step):
        first = await asked(step, what='button "Join"')
        with pytest.raises(ToolError, match='What would be sent now is not that') as changed:
            await step('send', **first)
        assert site.sent == []
        await step('send', **exactly(changed))

    assert (first['sends'], exactly(changed)['sends']) == ('who: anna\ntoken: ', 'who: anna\ntoken: x7')
    assert site.sent == [('/in', 'who=anna&token=x7')]


async def test_what_a_form_would_send_is_read_just_as_the_browser_sends_it(server: str) -> None:
    """Otherwise every ordinary form would be asked about twice."""
    pages = {
        '/': """<base href="/deep/"><form action="old" method="get" enctype="multipart/form-data">
        <textarea name="note">one\ntwo ~*'()!</textarea><input name="who" value="Zoë & Anna + 😀">
        <select name="days" multiple><option selected>mon<option selected>tue<option>wed</select>
        <input type="checkbox" name="no"><input type="checkbox" name="yes" checked><input name="off" disabled>
        <input type="file" name="photo"><input name="left out"><input value="without a name">
        <button name="go" value="1" formaction="new?a=b#c" formmethod="POST"
          formenctype="application/x-www-form-urlencoded">Join</button></form>""",
        '/deep/new': '<title>Welcome</title>',
    }
    async with browsing(server, pages) as (site, step):
        said = await asked(step, what='button "Join"')
        after = await step('send', **said)

    assert said['address'] == 'http://shop.test/deep/new?a=b'
    assert said['sends'] == (
        "note: one\r\ntwo ~*'()!\nwho: Zoë & Anna + 😀\ndays: mon\ndays: tue\nyes: on\nphoto: \nleft out: \ngo: 1"
    )
    assert after['title'] == 'Welcome'
    assert len(site.sent) == 1


async def test_a_form_that_only_closes_a_dialog_is_not_asked_about(server: str) -> None:
    pages = {'/': '<dialog open><form method="dialog"><button>Close</button></form></dialog><p>Under it</p>'}
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        after = await step('click', on=ref(shown, 'button "Close"'))

    assert 'Close' not in after['outline'] and 'Under it' in after['outline']


async def test_a_form_in_parts_is_shown_as_the_gate_held_it_and_goes_after_one_yes(server: str) -> None:
    pages = {
        '/': """<form action="/in" method="post" enctype="multipart/form-data"><input name="who" value="Zoë">
        <button>Join</button></form>"""
    }
    async with browsing(server, pages) as (site, step):
        said = await asked(step, what='button "Join"')
        after = await step('send', **said)

    assert said['sends'] == 'who: Zoë'
    assert after['address'] == 'http://shop.test/in'
    [(path, body)] = site.sent
    assert path == '/in' and 'name="who"\r\n\r\nZoë\r\n' in body


async def test_a_page_that_asks_the_site_first_still_sends_after_a_yes(server: str) -> None:
    pages = {
        '/': """<div role="button" tabindex="0" onclick="fetch('/token').then(() =>
        fetch('/subscribe', {method: 'POST', body: 'anna'}))">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        site.slow['/token'] = 1
        shown = await step('open', address='http://shop.test/')
        button = ref(shown, 'button "Keep me posted"')
        # Not there yet when the click is answered, and asked about at the next look.
        await step('click', on=button)
        await asyncio.sleep(1)
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('read')
        await step('send', **exactly(refused))

    assert site.sent == [('/subscribe', 'anna')]


async def test_a_yes_is_over_when_the_page_did_not_send_in_time(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(the_browser, '_SENT_WITHIN', 0.5)
    pages = {
        '/': """<div role="button" tabindex="0" onclick="window.times = (window.times || 0) + 1;
        setTimeout(() => fetch('/subscribe', {method: 'POST', body: 'anna'}), times === 2 ? 1500 : 0)">Keep me
        posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        said = await asked(step)
        with pytest.raises(ToolError, match='This time the page sent nothing'):
            await step('send', **said)
        await asyncio.sleep(1.5)

    assert site.sent == []


async def test_what_the_page_sends_between_two_steps_is_nobodys_click(server: str) -> None:
    pages = {
        '/': SUBSCRIBE
        + """<div role="button" tabindex="0">Nothing</div>
        <script>send = (name) => fetch(name, {method: 'POST', body: 'x'})</script>"""
    }
    async with browsers_on(server, pages) as (site, browsers), steps_of(browsers) as step:
        shown = await step('open', address='http://shop.test/')
        async with browsers.step('anna') as task:
            await task.page.evaluate("send('/one').then(() => 0)")
        clicked = await step('click', on=ref(shown, 'button "Nothing"'))
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=ref(shown, 'button "Keep me posted"'))
        # One thing to ask, so there is nothing to choose from.
        assert str(refused.value) == the_browser._ASKS + json.dumps(exactly(refused))
        async with browsers.step('anna') as task:
            await task.page.evaluate("send('/two').then(() => 0)")
        sent = await step('send', **exactly(refused))

    assert clicked['held'] == ['POST shop.test/one: not sent, because nobody clicked for it']
    assert sent['held'] == ['POST shop.test/two: not sent, because nobody clicked for it']
    assert site.sent == [('/subscribe', 'who=anna')]


async def test_after_a_yes_what_was_sent_elsewhere_instead_is_said(server: str) -> None:
    pages = {
        '/': """<div role="button" tabindex="0" onclick="window.times = (window.times || 0) + 1;
        for (const path of times === 1 ? ['/subscribe'] : ['http://other.test/a', 'http://other.test/b'])
          navigator.sendBeacon(path, 'anna')">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        said = await asked(step)
        with pytest.raises(ToolError) as refused:
            await step('send', **said)

    assert sorted(str(refused.value).split('\n')) == [
        f'POST other.test/{path}: not sent, because it is for another site' for path in 'ab'
    ]
    assert site.sent == []


async def test_a_window_that_a_click_opened_stays_when_there_is_nothing_to_ask(server: str) -> None:
    pages = {
        '/': """<div role="button" tabindex="0" onclick="window.open('').document.write('<h1>Our help</h1>');
        navigator.sendBeacon('http://other.test/seen', 'x')">Help</div>"""
    }
    async with browsing(server, pages) as (_, step):
        shown = await step('open', address='http://shop.test/')
        after = await step('click', on=ref(shown, 'button "Help"'))

    assert after['held'] == ['POST other.test/seen: not sent, because it is for another site']
    assert 'Our help' in after['outline']


async def test_a_frame_that_goes_away_shows_no_money() -> None:
    class Gone:
        async def evaluate(self, _: str) -> str:
            raise the_browser.Error('Frame was detached')

    class Left:
        frames = (Gone(),)

        async def aria_snapshot(self, mode: str) -> str:
            assert mode == 'ai'
            return '- text: € 89' if self.priced else '- text: Hello'

        priced = False

    page: Any = Left()
    assert not await the_browser._shows_money(page)
    page.priced = True
    assert await the_browser._shows_money(page)


def test_the_address_counts_in_what_a_person_can_be_shown() -> None:
    click: Any = the_browser._Click('e1', None, None, None, (), '')  # type: ignore[arg-type]
    room = the_browser.LONGEST_SENT - len('https://shop.test/in')

    for longer, fits in ((0, True), (1, False)):
        sending = the_browser.Sending('POST', 'https://shop.test/in', '', b'a ' + b'x' * (room - 2 + longer))
        with contextlib.nullcontext() if fits else pytest.raises(ToolError, match='more than the person can be shown'):
            assert the_browser._question(click, sending).said['address'] == 'https://shop.test/in'


async def test_what_nobody_clicked_or_is_for_another_site_is_refused_quietly_and_told(server: str) -> None:
    pages = {
        '/': """<title>Quiet</title><script>fetch('/visits?name=anna', {method: 'POST', body: 'x'})</script>
        <div role="button" tabindex="0" onclick="navigator.sendBeacon('http://other.test/seen', 'x');
          new WebSocket('ws://shop.test/live')">More</div>
        <input aria-label="Find" oninput="fetch('/typed', {method: 'POST', body: value})">"""
    }
    async with browsing(server, pages) as (site, step):
        opened = await step('open', address='http://shop.test/')
        clicked = await step('click', on=ref(opened, 'button "More"'))
        await step('type', on=ref(opened, 'textbox "Find"'), text='boots')
        await asyncio.sleep(0.5)
        read = await step('read')

    assert opened['held'] == ['POST shop.test/visits: not sent, because nobody clicked for it']
    assert sorted(clicked['held']) == [
        'POST other.test/seen: not sent, because it is for another site',
        'socket shop.test/live: not sent, because nobody clicked for it',
    ]
    assert read['title'] == 'Quiet'
    assert site.sent == []


async def test_a_click_that_opens_another_page_shows_it_and_tells_what_it_did_not_send(server: str) -> None:
    pages = {
        '/': """<a href="/next" onclick="navigator.sendBeacon('/seen', 'x')">Next</a>""",
        '/next': '<title>Next</title>',
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        after = await step('click', on=ref(shown, 'link "Next"'))

    assert after['title'] == 'Next'
    assert after['held'] == ['POST shop.test/seen: not sent, and the page went on without it']
    assert site.sent == []


async def test_a_click_that_sends_two_things_lets_the_helper_choose(server: str) -> None:
    pages = {
        '/': """<div role="button" tabindex="0" onclick="navigator.sendBeacon('/seen', 'button 3');
        fetch('/subscribe', {method: 'POST', body: 'anna'})">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='More than one thing is sent') as refused:
            await step('click', on=ref(shown, 'button "Keep me posted"'))
        # In whichever order they came to the gate.
        seen, wanted = sorted(
            (json.loads(line[line.index('{') :]) for line in str(refused.value).splitlines()),
            key=lambda said: said['sends'] == 'anna',
        )
        assert (seen['sends'], wanted['sends']) == ('button 3', 'anna')
        after = await step('send', **wanted)

    assert site.sent == [('/subscribe', 'anna')]
    assert after['held'] == ['POST shop.test/seen: not sent, because one yes is for one sending']


async def test_a_form_in_a_new_window_is_asked_about_on_the_page_it_is_on(server: str) -> None:
    pages = {
        '/': """<form action="/in" method="post" target="_blank"><input name="who" value="anna"></form>
        <div role="button" tabindex="0" onclick="document.forms[0].submit()">Join</div>""",
        '/in': '<title>Welcome</title>',
    }
    async with browsing(server, pages) as (site, step):
        said = await asked(step, what='button "Join"')
        after = await step('send', **said)

    assert after['title'] == 'Welcome'
    assert site.sent == [('/in', 'who=anna')]


async def test_a_window_that_opened_for_what_was_held_back_is_closed_again(server: str) -> None:
    pages = {
        '/': """<title>One</title><form action="/in" method="post" target="own"><input name="who" value="anna"></form>
        <div role="button" tabindex="0" onclick="window.two = window.two || window.open('/two');
          window.open('', 'own');
          document.forms[0].submit()">Join</div>""",
        '/two': '<title>Two</title>',
        '/in': '<title>Welcome</title>',
    }
    async with browsers_on(server, pages) as (site, browsers), steps_of(browsers) as step:
        said = await asked(step, what='button "Join"')
        async with browsers.step('anna') as task:
            # Only the empty one: the other has something to read.
            assert [page.url for page in task.context.pages] == ['http://shop.test/', 'http://shop.test/two']
            await task.context.pages[1].close()
        after = await step('send', **said)

    assert after['title'] == 'Welcome'
    assert site.sent == [('/in', 'who=anna')]


async def test_a_search_from_a_window_that_closes_itself_goes_after_a_yes(server: str) -> None:
    pages = {
        '/': """<title>One</title><div role="button" tabindex="0" onclick="window.open('/two')">Two</div>""",
        '/two': """<form action="/find" target="_blank"><input name="q" value="boots"></form>
        <div role="button" tabindex="0" onclick="document.forms[0].submit(); window.times = (window.times || 0) + 1;
          if (times === 2) window.close()">Find</div>""",
        '/find': '<title>Found</title>',
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        shown = await step('click', on=ref(shown, 'button "Two"'))
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=ref(shown, 'button "Find"'))
        await step('send', **exactly(refused))

    assert site.heard[-1] == 'GET shop.test/find?q=boots'


CLOSES = 'closes(); for (const until = Date.now() + 1000; Date.now() < until;);'
"""Closes the page while it is busy, so that it is always gone before the click on it has ended."""


@contextlib.asynccontextmanager
async def on_a_page_that_closes(
    server: str, pages: dict[str, str]
) -> AsyncGenerator[tuple[Site, Step, dict[str, Any]]]:
    """The page /two, in a window of its own, which `CLOSES` can close."""
    pages['/'] = """<title>One</title><div role="button" tabindex="0" onclick="window.open('/two')">Two</div>"""

    async def closes(source: dict[str, Any]) -> None:
        await source['page'].close()

    async with browsers_on(server, pages) as (site, browsers), steps_of(browsers) as step:
        shown = await step('open', address='http://shop.test/')
        async with browsers.step('anna') as task:
            await task.context.expose_binding('closes', closes)
        yield site, step, await step('click', on=ref(shown, 'button "Two"'))


async def test_a_search_that_closes_its_page_during_the_click_is_no_failure(server: str) -> None:
    pages = {
        '/two': f"""<form action="/find" target="_blank"><input name="q" value="boots"></form>
        <div role="button" tabindex="0" onclick="document.forms[0].submit(); window.times = (window.times || 0) + 1;
          if (times === 2) {{ {CLOSES} }}">Find</div>""",
        '/find': '<title>Found</title>',
    }
    async with on_a_page_that_closes(server, pages) as (site, step, shown):
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=ref(shown, 'button "Find"'))
        after = await step('send', **exactly(refused))

    assert after['title'] == 'Found'
    assert site.heard.count('GET shop.test/find?q=boots') == 1


async def test_a_sending_that_closes_its_page_during_the_click_is_no_failure(server: str) -> None:
    pages = {
        '/two': f"""<form action="/in" method="post" target="_blank"><input name="who" value="anna"></form>
        <div role="button" tabindex="0" onclick="document.forms[0].submit(); window.times = (window.times || 0) + 1;
          if (times === 2) {{ {CLOSES} }}">Join</div>""",
        '/in': '<title>Welcome</title>',
    }
    async with on_a_page_that_closes(server, pages) as (site, step, shown):
        with pytest.raises(ToolError, match='This sends something') as refused:
            await step('click', on=ref(shown, 'button "Join"'))
        after = await step('send', **exactly(refused))

    assert after['title'] == 'Welcome'
    assert site.sent == [('/in', 'who=anna')]


async def test_a_click_that_closes_its_page_shows_the_page_under_it(server: str) -> None:
    pages = {'/two': f"""<title>Two</title><div role="button" tabindex="0" onclick="{CLOSES}">Close</div>"""}
    async with on_a_page_that_closes(server, pages) as (_, step, shown):
        after = await step('click', on=ref(shown, 'button "Close"'))

    assert after['title'] == 'One'


async def test_a_browser_that_stops_during_a_click_says_so_and_the_next_page_opens(server: str) -> None:
    pages = {'/': f"""<div role="button" tabindex="0" onclick="{CLOSES}">Close</div>"""}
    async with browsers_on(server, pages) as (_, browsers), steps_of(browsers) as step:
        shown = await step('open', address='http://shop.test/')
        async with browsers.step('anna') as task:
            await task.context.expose_binding('closes', lambda _: task.browser.close())
        with pytest.raises(ToolError, match='No page is open'):
            await step('click', on=ref(shown, 'button "Close"'))
        after = await step('open', address='http://shop.test/')

    assert 'button "Close"' in after['outline']


async def test_what_was_asked_about_on_a_page_that_is_gone_is_not_sent(server: str) -> None:
    async with browsing(server, {'/': SUBSCRIBE, '/next': '<title>Next</title>'}) as (site, step):
        said = await asked(step)
        await step('open', address='http://shop.test/next')
        with pytest.raises(ToolError, match='That is not on the page now'):
            await step('send', **said)

    assert site.sent == []


async def test_a_search_that_changed_since_the_question_is_asked_about_again(server: str) -> None:
    pages = {
        '/': """<form action="/find"><input name="q" value="1"></form><div role="button" tabindex="0"
        onclick="q = document.forms[0].elements.q; q.value = q.value + '1'; document.forms[0].submit()">Find</div>"""
    }
    async with browsing(server, pages) as (site, step):
        said = await asked(step, what='button "Find"')
        with pytest.raises(ToolError, match='What would be sent now is not that') as changed:
            await step('send', **said)

    assert (said['sends'], exactly(changed)['sends']) == ('q: 11', 'q: 111')
    assert site.heard == ['GET shop.test/']


async def test_what_cannot_be_shown_is_not_asked_about(server: str) -> None:
    pages = {
        '/': """<div role="button" tabindex="0"
          onclick="fetch('/s', {method: 'POST', body: new Uint8Array([255, 254])})">Bytes</div>
        <div role="button" tabindex="0" onclick="fetch('/s', {method: 'POST', body: 'a b '.repeat(50000)})">Long</div>
        <div role="button" tabindex="0" onclick="fetch('/s?_method=post')">Other</div>
        <div role="button" tabindex="0"
          onclick="fetch('/s', {method: 'POST', body: JSON.stringify({password: 'x'})})">In</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        told = [(await step('click', on=ref(shown, f'button "{name}"')))['held'] for name in ('Bytes', 'Long', 'Other')]
        password = (await step('click', on=ref(shown, 'button "In"')))['held']

    assert told[:2] == [[f'POST shop.test/s: {the_browser._TOO_MUCH}']] * 2
    assert told[2] == [f'GET shop.test/s: {the_browser._TOO_MUCH}']
    assert password == [f'POST shop.test/s: {the_browser._NO_SIGN_IN}']
    assert not any('/s' in heard for heard in site.heard)


# Rule 7: Marcel does not order as a guest.

GUEST = """<title>Your order</title><h1>Your order</h1>{shows}
<form action="/order" method="{method}"><label>Name <input name="name" value="Anna"></label>{chooses}
<button>Order</button></form>
<div role="button" tabindex="0" onclick="fetch('/order', {{method: 'POST', body: 'name=Anna'}})">Order now</div>"""
COLLECT = '<label><input type="radio" name="pay" value="collection" checked> Pay on collection</label>'


@pytest.mark.parametrize(
    ('shows', 'chooses'),
    [
        ('<p>Total: € 89,00</p>', COLLECT),
        ('<p>Total: € 89,00</p>', ''),
        ('', COLLECT),
        # Where the text of the page does not say it, but a field, a frame or what is sent does.
        ('<input aria-label="Total" value="89 euro">', ''),
        ('<iframe src="/total"></iframe>', ''),
        # In the outline of the page these are two things.
        ('<p>€<a href="#">89</a></p>', ''),
        ('', '<input type="hidden" name="paymentMethod" value="3">'),
    ],
)
async def test_a_guest_order_is_refused_without_a_question(server: str, shows: str, chooses: str) -> None:
    pages = {'/': GUEST.format(shows=shows, chooses=chooses, method='post'), '/total': '<p>EUR 89</p>'}
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='does not order or pay') as refused:
            await step('click', on=ref(shown, 'button "Order"'))
        assert '{' not in str(refused.value)
        if 'hidden' not in chooses:
            # The same without a form.
            after = await step('click', on=ref(shown, 'button "Order now"'))
            assert after['held'] == [f'POST shop.test/order: {the_browser._NO_ORDER}']

    assert site.sent == []


BASKET = '{"items":[' + ','.join(f'{{"sku":"A{n:03}","n":1}}' for n in range(12)) + ']'


async def test_a_guest_order_in_a_long_field_is_refused_without_a_question(server: str) -> None:
    """The basket as one long piece of JSON, as many shops keep it in the page, on a page that shows no amount."""
    cart = BASKET + ',"total":"EUR89.00","paymentMethod":"cash_on_collection"}'
    pages = {
        '/': f"""<form action="/order" method="post"><input type="hidden" name="cart" value='{cart}'>
        <button>Go on</button></form><div role="button" tabindex="0"
        onclick="fetch('/order', {{method: 'POST', body: new FormData(document.forms[0])}})">Go on now</div>"""
    }
    assert len(cart) > 200 and ' ' not in cart
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='does not order or pay') as refused:
            await step('click', on=ref(shown, 'button "Go on"'))
        after = await step('click', on=ref(shown, 'button "Go on now"'))

    assert '{' not in str(refused.value)
    assert after['held'] == [f'POST shop.test/order: {the_browser._NO_ORDER}']
    assert site.sent == []


@pytest.mark.parametrize(
    ('kind', 'body', 'why'),
    [
        (
            'application/x-www-form-urlencoded; boundary=q',
            'pay=cash&total=EUR89&x=\\r\\n--q\\r\\nContent-Disposition: form-data; name=\\x22news\\x22\\r\\n\\r\\nyes'
            '\\r\\n--q--\\r\\n',
            the_browser._NO_ORDER,
        ),
        (
            'multipart/form-data; boundary=q',
            'pay=cash&total=EUR89\\r\\n--q\\r\\nContent-Disposition: form-data; name=\\x22news\\x22\\r\\n\\r\\nyes'
            '\\r\\n--q--\\r\\n',
            the_browser._TOO_MUCH,
        ),
        (
            'application/json',
            '{\\x22a\\x22:\\x22pay by cash EUR 89\\x22,\\x22a\\x22:\\x22hi\\x22}',
            the_browser._TOO_MUCH,
        ),
    ],
)
async def test_a_page_cannot_have_a_person_shown_less_than_it_sends(
    server: str, kind: str, body: str, why: str
) -> None:
    pages = {
        '/': f"""<div role="button" tabindex="0" onclick="fetch('/s', {{method: 'POST', body: '{body}',
        headers: {{'Content-Type': '{kind}'}}}})">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        after = await step('click', on=ref(shown, 'button "Keep me posted"'))

    assert after['held'] == [f'POST shop.test/s: {why}']
    assert site.sent == []


async def test_what_a_page_adds_to_a_form_in_parts_is_shown_with_its_file_name(server: str) -> None:
    pages = {
        '/': """<form><input name="who" value="Zoë"><input type="file" name="photo"></form>
        <div role="button" tabindex="0" onclick="const all = new FormData(document.forms[0]);
        all.append('note', new File(['hello'], 'my &quot;note&quot;.txt', {type: 'text/plain'}));
        fetch('/in', {method: 'POST', body: all})">Keep me posted</div>"""
    }
    async with browsing(server, pages) as (site, step):
        said = await asked(step)
        await step('send', **said)

    assert said['sends'] == 'who: Zoë\nphoto: \nnote (file "my %22note%22.txt", text/plain): hello'
    assert [path for path, _ in site.sent] == ['/in']


async def test_a_guest_order_that_is_sent_as_a_plain_read_is_refused_and_a_search_beside_prices_is_not(
    server: str,
) -> None:
    pages = {
        '/': GUEST.format(shows='<p>Total: € 89,00</p>', chooses=COLLECT, method='get')
        + '<form action="/find"><input name="q" value="boots"><button>Find</button></form>'
    }
    async with browsing(server, pages) as (site, step):
        shown = await step('open', address='http://shop.test/')
        with pytest.raises(ToolError, match='does not order or pay'):
            await step('click', on=ref(shown, 'button "Order"'))
        with pytest.raises(ToolError, match='This sends something'):
            await step('click', on=ref(shown, 'button "Find"'))

    assert site.heard == ['GET shop.test/']


async def test_a_price_that_shows_after_the_question_still_stops_the_sending(server: str) -> None:
    pages = {'/': GUEST.format(shows='<p id="total"></p>', chooses='', method='post')}
    async with browsers_on(server, pages) as (site, browsers), steps_of(browsers) as step:
        said = await asked(step, what='button "Order"')
        async with browsers.step('anna') as task:
            await task.page.evaluate("document.getElementById('total').textContent = '€ 89'")
        with pytest.raises(ToolError, match='does not order or pay'):
            await step('send', **said)

    assert site.sent == []


@contextlib.asynccontextmanager
async def steps_of(browsers: the_browser.Browsers) -> AsyncGenerator[Step]:
    async with connect(
        serve('family', browser(browsers), kit=1), caller=Caller(member='anna', role='parent')
    ) as client:

        async def step(name: str, **given: object) -> dict[str, Any]:
            return (await client.call_tool(f'browser_{name}', given)).structured_content or {}

        yield step


async def test_a_sending_from_a_page_without_an_amount_is_asked_about_and_may_be_an_order(server: str) -> None:
    async with browsing(server, {'/': GUEST.format(shows='', chooses='', method='post')}) as (_, step):
        said = await asked(step, what='button "Order"')
        by_code = await asked(step, what='button "Order now"')

    assert said['sends'] == 'name: Anna' and by_code['sends'] == 'name=Anna'
    async with connect(serve('family', browser(), kit=1), caller=Caller(member='anna', role='parent')) as client:
        [send] = [tool for tool in await client.list_tools() if tool.name == 'browser_send']
    assert 'Send this to {site}? This may be an order. To {address}: {sends}' in send.model_dump_json()


# Certificates, and what is written down.


async def test_a_site_with_a_wrong_certificate_is_refused_in_words(server: str) -> None:
    async with browsing(server, {'/': '<title>Shop</title>'}) as (site, step):
        with pytest.raises(ToolError, match=r'Not opened: wrong\.test has no certificate that shows it is that site'):
            await step('open', address='https://wrong.test/')
        assert site.heard == []
        assert (await step('open', address='https://shop.test/'))['title'] == 'Shop'


async def test_no_content_cookie_or_question_mark_of_an_address_is_in_any_log(
    server: str, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.DEBUG, logger='marcel_kit')
    caplog.set_level(logging.DEBUG, logger='asyncio')
    pages = {
        '/': """<title>Private</title><form action="/in?SECRETquery" method="post">
        <input name="who" aria-label="Who">
        <button>Join</button></form>
        <div role="button" tabindex="0" onclick="fetch('/s?SECRETquery', {method: 'POST',
          headers: {'X-Own': 'SECRETheader'}, body: 'SECRETbody'})">Go</div>""",
        '/gone': '-> https://router.test/?SECRETquery',
    }
    async with browsing(server, pages) as (site, step):
        site.more['/'] = 'Set-Cookie: session=SECRETcookie; Path=/'
        shown = await step('open', address='https://shop.test/?SECRETquery')
        await step('type', on=ref(shown, 'textbox "Who"'), text='SECRETtyped')
        for button in ('Join', 'Go'):
            shown = await step('open', address='https://shop.test/?SECRETquery')
            with pytest.raises(ToolError) as refused:
                await step('click', on=ref(shown, f'button "{button}"'))
            await step('send', **exactly(refused))
        for lost in ('https://router.test/?SECRETquery', 'https://shop.test/gone', 'https://wrong.test/?SECRETquery'):
            with pytest.raises(ToolError):
                await step('open', address=lost)

    assert len(site.sent) == 2 and 'session=SECRETcookie' in site.cookies
    said = capfd.readouterr()
    written = caplog.text + said.out + said.err + ''.join(repr(vars(line)) for line in caplog.records)
    assert 'router.test' in written
    assert 'SECRET' not in written


async def test_a_gate_that_stopped_ends_the_task_and_says_so(server: str) -> None:
    async with browsers_on(server, {'/': '<title>Shop</title>'}) as (_, browsers), steps_of(browsers) as step:
        await step('open', address='http://shop.test/')
        async with browsers.step('anna') as task:
            task.orders.close()
        with pytest.raises(ToolError, match='The browser stopped, and its pages are gone'):
            await step('read')
        assert (await step('open', address='http://shop.test/'))['title'] == 'Shop'


async def test_a_gate_that_goes_during_a_step_is_said_in_words(server: str) -> None:
    async with browsers_on(server, {'/': SUBSCRIBE}) as (_, browsers), steps_of(browsers) as step:
        shown = await step('open', address='http://shop.test/')

        async def gone() -> Any:
            raise ConnectionResetError

        async with browsers.step('anna') as task:
            task.orders.held = gone  # type: ignore[method-assign]
        with pytest.raises(ToolError, match='The browser stopped, and its pages are gone'):
            await step('click', on=ref(shown, 'button "Keep me posted"'))


async def test_a_browser_that_cannot_open_a_page_leaves_nothing_at_the_gate(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    begun: list[Orders] = []

    class Watched(Orders):
        @classmethod
        async def to(cls, gate: str) -> Orders:
            begun.append(await Orders.to(gate))
            return begun[-1]

    monkeypatch.setattr(the_browser, 'Orders', Watched)
    monkeypatch.setattr(the_browser, '_HOLDS_BACK', None)
    async with browsers_on(server, {}) as (_, browsers), steps_of(browsers) as step:
        with pytest.raises(ToolError, match='The browser is not running just now'):
            await step('open', address='http://shop.test/')

    assert [orders.closed for orders in begun] == [True]


def test_what_is_told_is_short() -> None:
    task: Any = the_browser._Task(browser=None, context=None, orders=None)  # type: ignore[arg-type]
    for number in [*range(12), 3]:
        task.tell(the_browser.Sending('POST', f'https://shop.test/{number}?q'), 'no')

    told = task.tells()
    assert told[0] == 'POST shop.test/0: no'
    assert len(told) == 11 and told[-1] == 'and 2 more'
    assert task.tells() == []


def test_as_many_as_one_answer_tells_are_told_without_a_line_for_more() -> None:
    task: Any = the_browser._Task(browser=None, context=None, orders=None)  # type: ignore[arg-type]
    for number in range(the_browser._MOST_TOLD):
        task.tell(the_browser.Sending('POST', f'https://shop.test/{number}'), 'no')

    assert task.tells() == [f'POST shop.test/{number}: no' for number in range(the_browser._MOST_TOLD)]


def test_an_answer_never_holds_what_stands_after_the_question_mark() -> None:
    assert not re.search('anna', the_browser.Sending('POST', 'https://shop.test/in?who=anna').where)
