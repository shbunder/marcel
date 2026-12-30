"""The wall around the browser, tried for real: the template's own compose.yml, in Docker (MAR-278).

Not part of `make check`: it needs Docker, builds images and opens https://example.com. Run it after a change to the
template's browser or gate, or when Docker itself moves up:  make -C src/kit check-browser
"""

import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[1]
PROJECT = 'marcel-kit-browser-check'

IMAGE = """
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends LIBRARIES
COPY kit /kit
RUN python -m venv /app/.venv && /app/.venv/bin/pip install --no-cache-dir '/kit[browser]'
USER 1000
CMD ["/app/.venv/bin/uvicorn", "--factory", "example.service:service.app", "--host", "0.0.0.0"]
"""
"""The family's image, with the kit as it is here instead of the one on GitHub."""

REACHES = """
import socket, sys
for host, port in ((sys.argv[at], int(sys.argv[at + 1])) for at in range(1, len(sys.argv), 2)):
    try:
        socket.create_connection((host, port), timeout=3).close()
        print(host, 'reached')
    except OSError as error:
        print(host, 'not reached')
"""

LOOKS = """
import asyncio, json, sys
from marcel_kit.browser import Browsers, _go, _shown
from fastmcp.exceptions import ToolError

async def main():
    browsers, said = Browsers(), []
    for address in sys.argv[1:]:
        try:
            async with browsers.step('anna', opens=True) as task:
                await _go(task.page, address)
                said.append((await _shown(task))['title'])
        except ToolError as error:
            said.append(str(error))
    await browsers.close_all()
    print(json.dumps(said))

asyncio.run(main())
"""

HAS_A_DOOR = """
import asyncio
from marcel_kit.orders import Orders

async def main():
    orders = await Orders.to('/gate/orders')
    print(orders.port, flush=True)
    await asyncio.sleep(600)

asyncio.run(main())
"""

Run = Callable[..., str]


@pytest.fixture(scope='module')
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Run]:
    """The template, started as a family would, but with a name, a network and an image of its own."""
    family = tmp_path_factory.mktemp('family')
    shutil.copytree(KIT / 'template', family, dirs_exist_ok=True)
    shutil.copytree(
        KIT, family / 'kit', ignore=shutil.ignore_patterns('.venv', '__pycache__', '*_cache', 'mutants', '.quality')
    )
    # The same system libraries as the family's own image, so one that is missing there shows here.
    libraries = re.search(r'--no-install-recommends ([^\\\n]+)', (family / 'Dockerfile').read_text())
    assert libraries is not None
    (family / 'Dockerfile').write_text(IMAGE.replace('LIBRARIES', libraries[1]))
    told = (family / 'compose.yml').read_text()
    changed = (
        told.replace('name: our-family', f'name: {PROJECT}')
        .replace('container_name: family-kit', f'container_name: {PROJECT}-kit')
        .replace('    name: marcel_default\n    external: true\n', '')
        .replace('name: family-kit-data', f'name: {PROJECT}-data')
        .replace('${FAMILY_KIT_HOST_PORT:-7440}', '0')
        .replace('"--factory"', '')
    )
    (family / 'compose.yml').write_text(changed)

    def compose(*asked: str) -> str:
        ran = subprocess.run(
            ['docker', 'compose', '--profile', 'browser', *asked], cwd=family, capture_output=True, text=True
        )
        assert ran.returncode == 0, ran.stderr
        return ran.stdout

    try:
        compose('up', '-d', '--build')
        for _ in range(30):
            if 'gives orders' in compose(
                'exec', '-T', 'gate', 'sh', '-c', '[ -S /gate/orders ] && echo gives orders || :'
            ):
                break
            time.sleep(1)
        yield compose
    finally:
        compose('down', '--volumes', '--rmi', 'local')


def address_of(container: str, network: str) -> str:
    told = subprocess.run(['docker', 'inspect', container], capture_output=True, text=True, check=True).stdout
    return json.loads(told)[0]['NetworkSettings']['Networks'][f'{PROJECT}_{network}']['IPAddress']


def test_the_browser_itself_reaches_only_the_service_and_the_gate(running: Run) -> None:
    host = subprocess.run(['hostname', '-I'], capture_output=True, text=True, check=True).stdout.split()
    home = [address for address in host if ':' not in address]
    router = json.loads(subprocess.run(['ip', '-j', 'route'], capture_output=True, text=True, check=True).stdout)
    routers = [route['gateway'] for route in router if route['dst'] == 'default']
    gate = address_of(f'{PROJECT}-gate-1', 'to-gate')
    out = address_of(f'{PROJECT}-gate-1', 'way-out')
    beside = [f'{gate.rsplit(".", 1)[0]}.1', f'{out.rsplit(".", 1)[0]}.1']
    # Port 22, which a home server answers on, and 443, on the internet and on the router.
    away = [part for address in (*home, *beside) for part in (address, '22')]
    away += [part for address in (*routers, '1.1.1.1', 'example.com', out) for part in (address, '443')]

    named = f'{PROJECT}-door'
    door = ('run', '--rm', '-d', '--no-deps', '--name', named, 'family-kit', '/app/.venv/bin/python', '-c', HAS_A_DOOR)
    running(*door)
    try:
        port = ''
        while not port:
            time.sleep(0.5)
            port = subprocess.run(['docker', 'logs', named], capture_output=True, text=True, check=True).stdout.strip()
        said = running('exec', '-T', 'browser', 'python3', '-c', REACHES, 'gate', port, *away).splitlines()
    finally:
        subprocess.run(['docker', 'rm', '-f', named], capture_output=True, check=True)

    assert said[0] == 'gate reached'
    assert len(said) == 1 + len(away) // 2
    assert [line for line in said[1:] if not line.endswith('not reached')] == []


def test_the_browser_cannot_say_yes_to_the_gate(running: Run) -> None:
    """The gate takes its orders over a socket that the browser's container does not have."""
    seen = 'ls -A /gate 2>/dev/null || echo nothing there'

    assert running('exec', '-T', 'browser', 'sh', '-c', seen).split() == ['nothing', 'there']
    assert running('exec', '-T', 'gate', 'sh', '-c', seen).split() == ['orders']


def test_the_service_reads_the_web_through_the_browser_and_nothing_at_home(running: Run) -> None:
    said = json.loads(
        running(
            *('run', '--rm', '-T', '--no-deps', 'family-kit', '/app/.venv/bin/python', '-c', LOOKS),
            *('https://example.com/', 'http://192.168.1.1/', 'http://localhost:80/', 'http://gate/'),
        )
    )

    assert said[0] == 'Example Domain'
    assert all(answer.startswith('Not opened: ') for answer in said[1:]), said
