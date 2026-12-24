"""The stand-in backend joined to the kit's example service, for trying connections in the app (MAR-185)."""

import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest

from tests.support.app_driver import reply_text, turn_body
from tests.support.example_service import PASSWORD
from tests.support.held_port import hold_a_port
from tests.support.stand_in_backend import main

AGENT = Path(__file__).parents[2]


@pytest.mark.parametrize('how', [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])
def test_one_command_starts_both_a_member_signs_in_and_off_and_both_stop(tmp_path: Path, how: signal.Signals) -> None:
    with hold_a_port() as free:
        port = free.getsockname()[1]
    log = tmp_path / 'log'
    temporary = tmp_path / 'temporary'
    temporary.mkdir()
    with log.open('w') as out:
        backend = subprocess.Popen(
            [sys.executable, '-m', 'tests.support.stand_in_backend', '--connections', '--port', str(port)],
            cwd=AGENT,
            env={**os.environ, 'TMPDIR': str(temporary)},
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        _wait_for(lambda: 'Uvicorn running' in log.read_text() or backend.poll() is not None, 90)
        said = log.read_text()
        [(address, code)] = re.findall(r'^Pair the app with: (\S+)/pair#(\S+)$', said, re.MULTILINE)
        [service] = re.findall(r'^The example service is at (\S+)/mcp\.', said, re.MULTILINE)
        [data] = [Path(found) for found in re.findall(r'^Its data is in (\S+)$', said, re.MULTILINE)]
        # Not the whole folder: `uv`, which starts the service, leaves empty lock files of its own in it.
        assert data.parent == temporary
        assert list(data.glob('kit-data-*')), 'the service keeps its sign-ins there too'
        with httpx2.Client(base_url=address, timeout=30) as phone:
            phone.headers['Authorization'] = f'Bearer {phone.post("/pair", json={"code": code}).json()["token"]}'
            assert _vault(phone) == 'off'
            login = {'values': {'username': 'tess', 'password': PASSWORD}}
            assert phone.post('/connections/vault/sign-in', json=login).status_code == 200
            assert _vault(phone) == 'on'
            assert phone.post('/connections/vault/switch-off', json={}).status_code == 200
            assert _vault(phone) == 'off'
            assert reply_text(phone.post('/agent', json=turn_body('Hello')).text) == 'Heard 1. Last: Hello'
        os.killpg(backend.pid, how)
        backend.wait(timeout=20)
        _wait_for(lambda: not _answers(service), 20)
        _wait_for(lambda: not data.exists(), 20)
    finally:
        backend.kill()
        backend.wait()


def test_it_starts_no_service_beside_a_folder_that_holds_a_family(tmp_path: Path) -> None:
    (tmp_path / 'family.json').write_text('[]')
    with pytest.raises(FileExistsError):
        main(['--connections', '--folder', str(tmp_path)], serve=lambda *_, **__: None)
    assert [file.name for file in tmp_path.iterdir()] == ['family.json']


def _vault(phone: httpx2.Client) -> str:
    [vault] = [shown for shown in phone.get('/connections').json()['connections'] if shown['id'] == 'vault']
    return vault['state']


def _answers(service: str) -> bool:
    try:
        return httpx2.get(f'{service}/health', timeout=1).status_code == 200
    except httpx2.TransportError:
        return False


def _wait_for(happened: Callable[[], bool], seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while not happened():
        assert time.monotonic() < deadline, 'it did not happen in time'
        time.sleep(0.05)
