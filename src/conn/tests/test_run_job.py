"""`python -m marcel_conn run <job>` — one job now, the way its schedule would run it.

The command is for the person at a terminal at 06:45 whose page did not arrive. It has to
make the scheduler's own call, reach the Harry that is already serving, and say plainly when
it cannot. Each test runs the real entry point from a working directory holding a `.harry/`
of stand-ins, and — where the command needs a running Harry — a real socket answering
`/health` on a free port.
"""

from __future__ import annotations

import json
import shutil
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import marcel_conn.__main__ as entry
from marcel_conn.config import get_settings

FIXTURES = Path(__file__).parent / 'fixtures' / 'capabilities'
TOKEN = 'harry-bearer-token-for-a-run-by-hand'


class Healthy(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 — the name http.server calls
        self.send_response(200 if self.path == '/health' else 404)
        self.end_headers()
        self.wfile.write(b'{"status": "ok"}')

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 — the name the base class uses
        pass


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


@pytest.fixture
def here(tmp_path, monkeypatch) -> Iterator[Path]:
    """A working directory with a `.harry/` of stand-ins and settings naming a free port."""
    for name in ('HARRY_PORT', 'HARRY_API_TOKEN', 'HARRY_DATA_DIR', 'HARRY_CAPABILITIES_DIR'):
        monkeypatch.delenv(name, raising=False)
    for capability in ('connectors/scribe', 'jobs/briefed', 'jobs/nocode'):
        shutil.copytree(FIXTURES / capability, tmp_path / '.harry' / capability)
    port = free_port()
    (tmp_path / '.env.local').write_text(
        f'HARRY_PORT={port}\nHARRY_API_TOKEN={TOKEN}\nHARRY_DATA_DIR={tmp_path / "data"}\nHARRY_LOG_LEVEL=WARNING\n'
    )
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def serving(here) -> Iterator[int]:
    """A Harry answering `/health` on the configured port."""
    port = get_settings().port
    server = HTTPServer(('127.0.0.1', port), Healthy)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield port
    server.shutdown()
    server.server_close()


def calls(here: Path) -> list[dict]:
    written = here / '.harry' / 'connectors' / 'scribe' / 'calls.jsonl'
    return [json.loads(line) for line in written.read_text().splitlines()] if written.is_file() else []


def test_a_job_is_run_now_through_the_runner_the_schedule_uses(here, serving, capsys):
    assert entry.main(['run', 'briefed']) == 0

    (call,) = calls(here)
    assert call['job'] == 'briefed'
    assert call['model'] == 'sonnet'
    assert call['mcp_url'] == f'http://localhost:{serving}/mcp', 'the session must reach the Harry already serving'
    assert call['mcp_token'] == TOKEN
    assert 'briefed: the session ended' in capsys.readouterr().out


def test_a_run_that_failed_prints_what_slack_would_have_said(here, serving, capsys):
    (here / '.harry' / 'connectors' / 'scribe' / 'fail.txt').write_text(
        'Claude Code could not run briefed: Not logged in'
    )

    assert entry.main(['run', 'briefed']) == 1

    assert 'briefed failed: RuntimeError: Claude Code could not run briefed: Not logged in' in capsys.readouterr().err


def test_no_harry_running_is_said_before_any_session_starts(here, capsys):
    assert entry.main(['run', 'briefed']) == 1

    assert calls(here) == []
    said = capsys.readouterr().err
    assert f'Harry is not running at http://localhost:{get_settings().port}' in said
    assert 'make up, or make serve' in said


@pytest.mark.parametrize(
    'job, says',
    [
        ('nonesuch', "'nonesuch' is not a job Harry has loaded"),
        ('nocode', 'nocode has nothing Harry runs'),
    ],
)
def test_a_job_that_cannot_be_run_is_named(here, serving, capsys, job, says):
    assert entry.main(['run', job]) == 2

    assert says in capsys.readouterr().err
