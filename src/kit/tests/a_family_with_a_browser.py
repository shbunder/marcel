"""A family's service with the browser, run as its own program for marcel-agent's tests of both together (MAR-278).

    python -m tests.a_family_with_a_browser <file descriptor of the socket to listen on>

A real Chromium behind the real gate, on a shop of this program: nothing leaves the computer.
"""

import asyncio
import sys

import uvicorn

from marcel_kit import serve
from marcel_kit.browser import browser
from tests.a_browser import a_browser_server, browsers_on

NAME = 'browsing-family'

SHOP = {
    '/': '<title>Shop</title><h1>Boots</h1><a href="/sizes">Sizes</a>'
    '<form action="/order" method="post"><label>Name <input name="name"></label><button>Order</button></form>',
    '/sizes': '<title>Sizes</title><p>From 36 to 46</p>',
    '/order': '<title>Thanks</title><p>Thank you for your order</p>',
    '/basket': '<title>Basket</title><p>You came with: {cookie}</p>',
    '/away': '-> http://192.168.1.1/admin',
}


async def run(fd: int, server: str) -> None:
    async with browsers_on(server, SHOP) as (_, browsers):
        app = serve(NAME, browser(browsers), kit=1).app()
        await uvicorn.Server(uvicorn.Config(app, fd=fd, log_level='warning')).serve()


if __name__ == '__main__':
    with a_browser_server() as address:
        asyncio.run(run(int(sys.argv[1]), address))
