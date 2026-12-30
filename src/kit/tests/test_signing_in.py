"""Marcel signs in at a site with the password kept at home, and only looks there (MAR-359, ADR-031 ticket 2).

A real Chromium behind the real gate, on a shop of this computer with made-up passwords (a_shop.py). Where the password
went is read from the shop's own log, never from what the browser or the gate says.
"""

import base64
import contextlib
import dataclasses
from collections.abc import AsyncGenerator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastmcp.client.client import CallToolResult
from jwt.algorithms import OKPAlgorithm

from marcel_kit import Caller, Door, Keep, serve
from marcel_kit.browser import Browsers, browser
from marcel_kit.declare import Service
from marcel_kit.screens import ADULTS_ONLY, APP_ONLY
from marcel_kit.sites import Sites
from marcel_kit.testing import connect
from tests.a_browser import a_browser_server, browsers_on
from tests.a_shop import PASSWORD, USER, Shop

pytestmark = pytest.mark.anyio

KEY = Fernet.generate_key()
MARCEL = Ed25519PrivateKey.generate()
ANNA, BEN, CAS = Caller('anna', 'member'), Caller('ben', 'member'), Caller('cas', 'child')
SERVICE = 'shopping-family'


@pytest.fixture(scope='module')
def server() -> Iterator[str]:
    with a_browser_server() as address:
        yield address


def note(caller: Caller) -> str:
    """A note as marcel-agent writes it for the app's screens, signed by the test."""
    now = datetime.now(UTC)
    claims = {'iss': 'marcel-agent', 'sub': caller.member, 'role': caller.role, 'aud': SERVICE}
    return jwt.encode(
        {**claims, 'iat': now, 'exp': now + timedelta(minutes=1)}, MARCEL, algorithm='EdDSA', headers={'kid': 'k'}
    )


def door() -> Door:
    jwk = OKPAlgorithm.to_jwk(MARCEL.public_key(), as_dict=True)
    keys = {'keys': [{**jwk, 'kid': 'k', 'alg': 'EdDSA', 'use': 'sig'}]}
    return Door(SERVICE, agent_keys=keys, personal_tokens={'annas-own-token': ANNA})


@dataclasses.dataclass
class World:
    shop: Shop
    browsers: Browsers
    sites: Sites
    service: Service
    app: httpx2.AsyncClient
    data: Path

    async def screen(self, path: str, body: Any = None, *, caller: Caller = ANNA, token: str | None = None) -> Any:
        """What the app's screen answers, with its status, for this member."""
        headers = {'Authorization': f'Bearer {token or note(caller)}'}
        answer = await (
            self.app.get(path, headers=headers) if body is None else self.app.post(path, json=body, headers=headers)
        )
        return answer.status_code, answer.json()

    async def add(self, page: str = 'https://shop.test/', *, password: str = PASSWORD, code: str | None = None) -> Any:
        """Add the shop as a member does in the app: look, say yes to each name, type, and say yes to the picture."""
        status, looked = await self.screen('/sites/look', {'address': page})
        assert status == 200, looked
        set_up = looked['setUp']
        status, said = await self.screen(
            f'/sites/set-ups/{set_up}/sign-in', {'name': looked['name'], 'userName': USER, 'password': password}
        )
        while status == 200 and said['next'] != 'signed-in?':
            if said['next'] == 'name':
                status, said = await self.screen(f'/sites/set-ups/{set_up}/name', {'name': said['name']})
            else:
                assert code is not None, said
                status, said = await self.screen(f'/sites/set-ups/{set_up}/code', {'code': code})
        if status != 200:
            return status, said
        return await self.screen(f'/sites/set-ups/{set_up}/done', {'signedIn': True})

    async def call(self, tool: str, caller: Caller = ANNA, **arguments: Any) -> CallToolResult:
        async with connect(self.service, caller=caller) as client:
            return await client.call_tool(tool, arguments, raise_on_error=False)


def text(result: CallToolResult) -> str:
    return ' '.join(getattr(part, 'text', '') for part in result.content)


@contextlib.asynccontextmanager
async def a_world(server: str, tmp_path: Path, shop: Shop | None = None) -> AsyncGenerator[World]:
    shop = shop or Shop()
    async with browsers_on(server, {}, site=shop) as (_, browsers):
        sites = Sites(tmp_path / 'data', KEY)
        service = serve(SERVICE, browser(browsers, sites=sites), kit=1)
        served = service.app(door=door(), keep=Keep(tmp_path / 'data', KEY))
        transport = httpx2.ASGITransport(app=served)
        async with (
            served.router.lifespan_context(served),
            httpx2.AsyncClient(transport=transport, base_url='http://service.test', timeout=60) as app,
        ):
            yield World(shop, browsers, sites, service, app, tmp_path / 'data')


@pytest.fixture
async def world(server: str, tmp_path: Path) -> AsyncGenerator[World]:
    async with a_world(server, tmp_path) as made:
        yield made


# Adding a site.


async def test_a_member_adds_a_site_and_marcel_signs_in_there_and_reads_the_parcel(world: World) -> None:
    status, added = await world.add()

    assert status == 200, added
    assert [(site['name'], site['userName'], site['state']) for site in added['sites']] == [
        ('shop.test', USER, 'ready')
    ]
    assert world.shop.where_the_password_went() == [('shop.test', '/session')]
    world.shop.end_sessions()

    started = await world.call('browser_start', site='shop.test')
    opened = await world.call('browser_open', address='https://shop.test/account')

    assert not started.is_error, text(started)
    assert '3SABC123' in text(opened)
    assert world.shop.where_the_password_went() == [('shop.test', '/session')] * 2


async def test_the_exact_name_is_shown_with_a_picture_before_anything_is_typed(world: World) -> None:
    status, looked = await world.screen('/sites/look', {'address': 'https://shop.test/'})

    assert status == 200
    assert (looked['name'], looked['shownName'], looked['foreign']) == ('shop.test', 'shop.test', False)
    assert base64.b64decode(looked['picture']).startswith(b'\x89PNG')
    assert world.shop.sign_ins() == []


async def test_nothing_is_kept_before_the_yes_to_the_last_picture(world: World) -> None:
    _, looked = await world.screen('/sites/look', {'address': 'https://shop.test/'})
    status, said = await world.screen(
        f'/sites/set-ups/{looked["setUp"]}/sign-in', {'name': 'shop.test', 'userName': USER, 'password': PASSWORD}
    )

    assert (status, said['next']) == (200, 'signed-in?')
    assert (await world.screen('/sites'))[1] == {'sites': []}
    await world.screen(f'/sites/set-ups/{looked["setUp"]}/done', {'signedIn': False})
    assert (await world.screen('/sites'))[1] == {'sites': []}
    assert not list((world.data / 'sites').glob('[0-9a-f]*'))


async def test_a_personal_token_and_a_child_cannot_use_the_screen(world: World) -> None:
    assert await world.screen('/sites', token='annas-own-token') == (403, {'error': APP_ONLY, 'why': 'app-only'})
    assert await world.screen('/sites', caller=CAS) == (403, {'error': ADULTS_ONLY, 'why': 'adults-only'})
