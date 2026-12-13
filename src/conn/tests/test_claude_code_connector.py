"""The claude-code connector, loaded the way Harry loads it and run through a real process.

The real `.harry/connectors/claude-code/` is copied into a temporary root and loaded. Its
`BINARY` points at a stand-in `claude` — a small script that writes down its arguments, its
environment, its working directory and what arrived on standard input, then prints one of the
CLI's real answers from `tests/fixtures/claude_code/`. So the subprocess, the time limit and
the parsing are the production ones, and no model is reached.

The three answers were recorded from Claude Code 2.1.276 on 2026-09-27: a session that
succeeded, one with no login, and one with a token the service refused.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import stat
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import SecretStr

import marcel_conn.config
from marcel_conn.alerts import Alerts
from marcel_conn.loader import load
from marcel_conn.scheduler import Jobs
from marcel_conn.store import Store

from .capability_copy import copy_capability

REPO = Path(__file__).parent.parent
ANSWERS = Path(__file__).parent / 'fixtures' / 'claude_code'
OAUTH = 'sk-ant-oat01-not-a-real-token-0123456789abcdef'
BEARER = 'harry-bearer-token-0123456789abcdef'
URL = 'http://localhost:7430/mcp'

STAND_IN = f"""#!{sys.executable}
import json, os, pathlib, sys, time
here = pathlib.Path(__file__).parent
(here / 'seen.json').write_text(json.dumps({{
    'argv': sys.argv[1:],
    'env': dict(os.environ),
    'cwd': os.getcwd(),
    'listing': os.listdir('.'),
    'stdin': sys.stdin.read(),
}}))
if (here / 'sleep').exists():
    time.sleep(float((here / 'sleep').read_text()))
sys.stdout.write((here / 'answer.json').read_text())
sys.stderr.write((here / 'stderr.txt').read_text() if (here / 'stderr.txt').exists() else '')
sys.exit(int((here / 'status').read_text()) if (here / 'status').exists() else 0)
"""


class Stand:
    """The stand-in CLI's folder: what it will answer, and what it saw."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.binary = folder / 'claude'
        self.binary.write_text(STAND_IN, encoding='utf-8')
        self.binary.chmod(self.binary.stat().st_mode | stat.S_IXUSR)
        self.answer('success')

    def answer(self, recorded: str, status: int = 0) -> None:
        (self.folder / 'answer.json').write_text((ANSWERS / f'{recorded}.json').read_text(encoding='utf-8'))
        (self.folder / 'status').write_text(str(status))

    def says(self, stdout: str, stderr: str, status: int) -> None:
        (self.folder / 'answer.json').write_text(stdout)
        (self.folder / 'stderr.txt').write_text(stderr)
        (self.folder / 'status').write_text(str(status))

    def hangs(self, seconds: float) -> None:
        (self.folder / 'sleep').write_text(str(seconds))

    @property
    def seen(self) -> dict:
        return json.loads((self.folder / 'seen.json').read_text(encoding='utf-8'))


@pytest.fixture
def stand(tmp_path) -> Stand:
    folder = tmp_path / 'bin'
    folder.mkdir()
    return Stand(folder)


@pytest.fixture
def claude_code(tmp_path, monkeypatch, stand):
    """The real connector folder, loaded with whatever settings the test gives it."""
    for name in ('OAUTH_TOKEN', 'BINARY', 'TIMEOUT_MINUTES'):
        monkeypatch.delenv(f'HARRY_CLAUDE_CODE_{name}', raising=False)

    def build(**settings: str):
        root = tmp_path / 'root'
        folder = copy_capability(REPO / '.harry' / 'connectors' / 'claude-code', root / 'connectors' / 'claude-code')
        chosen = {'BINARY': str(stand.binary), **settings}
        (folder / '.env.local').write_text(''.join(f'{key}={value}\n' for key, value in chosen.items()))
        catalogue = load([root])
        return catalogue.get('connector', 'claude-code')

    return build


def run(capability, **overrides):
    brief = {
        'job': 'morning-page',
        'prompt': 'Choose six stories.',
        'model': 'sonnet',
        'mcp_url': URL,
        'mcp_token': BEARER,
    }
    capability.runner(**{**brief, **overrides})


# ---------------------------------------------------------------------------
# What the session is started with
# ---------------------------------------------------------------------------


def test_it_loads_and_offers_to_run_briefs(claude_code):
    capability = claude_code()

    assert capability is not None and capability.status == 'loaded', capability.reason if capability else None
    assert capability.runner is not None


def test_the_session_reaches_harry_and_nothing_else(claude_code, stand):
    run(claude_code())

    argv = stand.seen['argv']
    assert argv[:3] == ['--print', '--output-format', 'json']
    for flag in ('--strict-mcp-config', '--no-session-persistence'):
        assert flag in argv
    assert argv[argv.index('--setting-sources') + 1] == ''
    assert argv[argv.index('--tools') + 1] == ''
    assert argv[argv.index('--allowedTools') + 1] == 'mcp__harry'
    assert argv[argv.index('--model') + 1] == 'sonnet'

    servers = json.loads(argv[argv.index('--mcp-config') + 1])['mcpServers']
    assert servers == {'harry': {'type': 'http', 'url': URL, 'headers': {'Authorization': 'Bearer ${HARRY_MCP_TOKEN}'}}}


def test_the_brief_arrives_on_standard_input_word_for_word(claude_code, stand):
    brief = 'Choose six stories.\n\nThen call harry_mark_done("morning-page").'

    run(claude_code(), prompt=brief)

    assert stand.seen['stdin'] == brief
    assert brief not in stand.seen['argv']


def test_no_model_means_the_cli_chooses(claude_code, stand):
    run(claude_code(), model=None)

    assert '--model' not in stand.seen['argv']


def test_harry_s_token_is_in_the_environment_and_never_on_the_command_line(claude_code, stand):
    """Anyone on the machine can read a process's arguments with `ps`."""
    run(claude_code())

    assert stand.seen['env']['HARRY_MCP_TOKEN'] == BEARER
    assert not any(BEARER in argument for argument in stand.seen['argv'])


def test_the_session_inherits_nothing_of_harry_s_but_the_kept_few(claude_code, stand, monkeypatch):
    """Harry's own environment holds every root-level secret compose handed it."""
    monkeypatch.setenv('HARRY_API_TOKEN', 'root-level-secret-0123456789')
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'sk-ant-api-should-never-travel')
    monkeypatch.setenv('HARRY_REMARKABLE_DEVICE_TOKEN', 'a-token-for-the-whole-tablet')

    run(claude_code(OAUTH_TOKEN=OAUTH))

    # Python may set LC_CTYPE itself, and macOS gives every program __CF_USER_TEXT_ENCODING;
    # neither comes from Harry's environment.
    inherited = set(stand.seen['env']) - {'LC_CTYPE', '__CF_USER_TEXT_ENCODING'}
    expected = {name for name in ('PATH', 'HOME', 'LANG', 'LC_ALL', 'TZ') if name in os.environ}
    assert inherited == expected | {'HARRY_MCP_TOKEN', 'DISABLE_AUTOUPDATER', 'CLAUDE_CODE_OAUTH_TOKEN'}
    assert stand.seen['env']['CLAUDE_CODE_OAUTH_TOKEN'] == OAUTH
    assert stand.seen['env']['DISABLE_AUTOUPDATER'] == '1'


def test_with_no_token_the_cli_is_left_to_its_own_login(claude_code, stand):
    run(claude_code())

    assert 'CLAUDE_CODE_OAUTH_TOKEN' not in stand.seen['env']


def test_the_session_runs_in_an_empty_folder_that_is_gone_afterwards(claude_code, stand):
    """So no CLAUDE.md, no .mcp.json and no settings file is found beside it."""
    run(claude_code())

    assert stand.seen['listing'] == []
    assert not Path(stand.seen['cwd']).exists()


# ---------------------------------------------------------------------------
# When it cannot run the brief
# ---------------------------------------------------------------------------


def test_no_login_says_so_and_says_how_to_fix_it(claude_code, stand):
    stand.answer('not-logged-in', status=1)

    with pytest.raises(RuntimeError) as failed:
        run(claude_code())

    assert str(failed.value) == (
        'Claude Code could not run morning-page: Not logged in · Please run /login — run `claude setup-token`, '
        'put the token in .harry/connectors/claude-code/.env.local as OAUTH_TOKEN, and restart Harry'
    )


def test_a_refused_token_says_so_and_never_repeats_the_token(claude_code, stand):
    stand.answer('bad-token', status=1)
    answer = json.loads((stand.folder / 'answer.json').read_text())
    answer['result'] += f' (sent {OAUTH}, bearer {BEARER})'  # the worst case: the CLI echoing both back
    (stand.folder / 'answer.json').write_text(json.dumps(answer))

    with pytest.raises(RuntimeError) as failed:
        run(claude_code(OAUTH_TOKEN=OAUTH))

    said = str(failed.value)
    assert said.startswith('Claude Code could not run morning-page: Failed to authenticate. API Error: 401')
    assert 'claude setup-token' in said
    assert OAUTH not in said
    assert BEARER not in said


def test_an_error_the_cli_reports_with_a_clean_exit_still_fails(claude_code, stand):
    """`is_error` is the CLI's own verdict, and it has said so with status 0 before."""
    stand.answer('not-logged-in', status=0)

    with pytest.raises(RuntimeError, match='Not logged in'):
        run(claude_code())


def test_a_crash_with_no_answer_quotes_its_last_words(claude_code, stand):
    stand.says('', 'Loading...\nError: something the CLI could not survive\n', 3)

    with pytest.raises(RuntimeError) as failed:
        run(claude_code())

    assert str(failed.value) == 'Claude Code could not run morning-page: Error: something the CLI could not survive'


def test_a_crash_with_nothing_to_say_gives_its_status(claude_code, stand):
    stand.says('', '', 9)

    with pytest.raises(RuntimeError) as failed:
        run(claude_code())

    assert str(failed.value) == 'Claude Code could not run morning-page: it exited with status 9 and said nothing'


def test_a_session_that_hangs_is_stopped(claude_code, stand):
    stand.hangs(30)

    with pytest.raises(RuntimeError) as failed:
        run(claude_code(TIMEOUT_MINUTES='0.02'))

    assert str(failed.value) == 'Claude Code was stopped after 0.02 minutes running morning-page'


# ---------------------------------------------------------------------------
# When there is no CLI to run
# ---------------------------------------------------------------------------


def test_no_cli_skips_the_connector_in_words(claude_code, tmp_path):
    capability = claude_code(BINARY=str(tmp_path / 'nowhere' / 'claude'))

    assert capability is not None and capability.status == 'skipped'
    assert capability.reason == f'FileNotFoundError: the Claude Code CLI was not found at {tmp_path}/nowhere/claude'


def test_an_empty_mount_point_is_not_a_cli(claude_code, tmp_path):
    """What Docker leaves when a bind source is missing and it makes a directory instead."""
    (tmp_path / 'mounted').mkdir()

    capability = claude_code(BINARY=str(tmp_path / 'mounted'))

    assert capability is not None and capability.status == 'skipped'
    assert 'was not found' in capability.reason


def test_a_timeout_that_is_not_a_number_skips_the_connector(claude_code):
    capability = claude_code(TIMEOUT_MINUTES='twenty')

    assert capability is not None and capability.status == 'skipped'
    assert capability.reason == 'ValueError: TIMEOUT_MINUTES must be a number of minutes, like 20'


# ---------------------------------------------------------------------------
# The way production reaches it: a job's schedule, through the scheduler
# ---------------------------------------------------------------------------


def test_a_job_naming_claude_code_hands_its_brief_to_the_cli_when_its_time_comes(
    claude_code, stand, tmp_path, monkeypatch
):
    settings = marcel_conn.config.Settings(data_dir=tmp_path / 'data', api_token=SecretStr(BEARER))
    monkeypatch.setattr(marcel_conn.config, 'get_settings', lambda: settings)
    claude_code()
    root = tmp_path / 'root'
    job = root / 'jobs' / 'morning-page'
    job.mkdir(parents=True)
    brief = 'Choose six stories and build the page.\n\nThen call harry_mark_done("morning-page").'
    (job / 'JOB.md').write_text(
        '---\nname: morning-page\ndescription: The page\ntrigger: schedule\nschedule: "30 6 * * *"\n'
        'timezone: Europe/Brussels\nrunner: claude-code\nmodel: opus\ndeadline: "07:00"\nenabled: true\n---\n\n'
        + brief
        + '\n'
    )
    heard: list[str] = []
    early = dt.datetime(2026, 9, 13, 6, 0, tzinfo=ZoneInfo('Europe/Brussels'))  # before the 07:00 deadline
    jobs = Jobs(load([root]), Alerts([heard.append]), Store(tmp_path / 'jobs.json'), now=lambda: early)
    jobs.start()
    try:
        jobs.scheduler.modify_job('job:morning-page', next_run_time=dt.datetime.now(dt.UTC))
        seen = stand.folder / 'seen.json'
        for _ in range(500):
            if seen.exists():
                break
            time.sleep(0.02)
        time.sleep(0.3)  # the session has answered; give a failure, if any, time to be said
    finally:
        jobs.stop()

    assert stand.seen['stdin'] == brief
    assert stand.seen['argv'][stand.seen['argv'].index('--model') + 1] == 'opus'
    assert (
        json.loads(stand.seen['argv'][stand.seen['argv'].index('--mcp-config') + 1])['mcpServers']['harry']['url']
        == settings.mcp_url
    )
    assert stand.seen['env']['HARRY_MCP_TOKEN'] == BEARER
    # The stand-in answers "ok" and never calls harry_mark_done, so this is a session that ended
    # without doing the job — and the recorded answer is what Slack is told it said.
    assert heard == ['morning-page: the session ended without marking the job done. It said: ok']
