"""The job that owns the morning, and the watchdog that notices when it did not happen.

Harry fires the morning page at 06:30 and hands its brief to the Claude Code CLI. **A session
that ends cleanly has only said it ended**, so the watchdog still decides whether the page
happened — and the question this file answers is not "does the folder exist" but "does
anything actually fire it, and watch it".

The real `.harry/` is loaded here, so the claude-code connector's `BINARY` is pointed at this
Python — an executable every machine running the suite has. Left to the machine, the job would
load where Claude Code is installed and be skipped where it is not, and the suite would answer
differently on each.
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from marcel_conn.loader import load
from marcel_conn.mcp import MARK_DONE
from marcel_conn.scheduler import Jobs
from marcel_conn.store import Store

REPO = Path(__file__).parent.parent
JOB = REPO / '.harry' / 'jobs' / 'morning-page' / 'JOB.md'


@pytest.fixture(autouse=True)
def a_cli_on_every_machine(monkeypatch):
    monkeypatch.setenv('HARRY_CLAUDE_CODE_BINARY', sys.executable)


def declaration() -> str:
    return JOB.read_text(encoding='utf-8')


def test_the_job_is_one_markdown_file_with_no_python_beside_it():
    """A job is a brief, not a program. The moment it grows a `job.py` somebody has written
    the choosing into Harry, which is the one thing this design exists to prevent."""
    assert JOB.is_file()
    assert sorted(p.name for p in JOB.parent.iterdir()) == ['JOB.md']


def test_harry_fires_it_at_half_past_six_and_watches_for_it_at_seven():
    """Harry's clock, through the runner that starts Claude Code, and a deadline — because a
    session that ended cleanly is not a page on the tablet."""
    front = declaration().split('---')[1]

    assert 'trigger: schedule' in front
    assert 'schedule: "30 6 * * *"' in front
    assert 'timezone: Europe/Brussels' in front
    assert 'runner: claude-code' in front
    assert 'deadline: "07:00"' in front, 'nothing can notice a miss without one'


def test_the_scheduler_actually_puts_it_on_the_clock(tmp_path, monkeypatch):
    """The declaration is right and the gate agrees — and none of that is the scheduler
    having the job on its list, at 06:30 in Brussels."""
    import marcel_conn.config
    from marcel_conn.alerts import Alerts

    settings = marcel_conn.config.Settings(data_dir=tmp_path / 'data')
    monkeypatch.setattr(marcel_conn.config, 'get_settings', lambda: settings)
    jobs = Jobs(load(), Alerts(), Store(tmp_path / 'jobs.json'))
    jobs.start()
    try:
        scheduled = jobs.scheduler.get_job('job:morning-page')
        assert scheduled is not None, 'the morning page is not on the clock'
        when = scheduled.next_run_time.astimezone(ZoneInfo('Europe/Brussels'))
        assert (when.hour, when.minute) == (6, 30)
    finally:
        jobs.stop()


def test_the_watchdog_actually_watches_this_job(tmp_path):
    """The deciding question. The declaration is right, the rule requires it, the gate
    enforces it — and none of that is the scheduler having the job on its list."""
    from marcel_conn.alerts import Alerts

    jobs = Jobs(load(), Alerts(), Store(tmp_path / 'jobs.json'))

    watched = [c.name for c in jobs._watched()]  # noqa: SLF001 — nothing else exposes the list

    assert 'morning-page' in watched, 'the job nobody would notice missing'


def test_a_morning_that_never_happened_reaches_slack(tmp_path):
    """The failure this job is arranged against: the task did not fire, so there is no error
    anywhere — only a tablet with yesterday's paper on it."""

    from marcel_conn.alerts import Alerts

    heard: list[str] = []
    alerts = Alerts()
    alerts._sinks = [heard.append]  # noqa: SLF001 — no Slack connector loads on this machine

    # Eight in the morning in Brussels: an hour past the deadline, and nothing marked done.
    jobs = Jobs(
        load(),
        alerts,
        Store(tmp_path / 'jobs.json'),
        now=lambda: dt.datetime(2026, 9, 16, 6, 0, tzinfo=dt.UTC),
    )

    jobs.check_deadlines()

    assert any('morning-page has not run today' in said for said in heard), heard
    assert any('07:00' in said for said in heard)


def test_the_brief_tells_claude_to_close_the_job_with_the_tool_that_exists(tmp_path):
    """The watchdog only goes quiet because something marked the job done. A brief that named
    a tool which does not exist would leave the alert firing every morning of a working
    Harry, which is how a channel gets muted."""
    body = declaration()

    assert MARK_DONE in body, f'the brief does not tell Claude to call {MARK_DONE}'


def test_the_brief_asks_for_the_two_tools_by_name():
    """A brief is served to Claude as a prompt and nothing parses it, so the only thing
    keeping it honest is that the names in it are names that exist."""
    body = declaration()
    known = {c.name for c in load().loaded if c.kind == 'tool'}

    for named in ('digest_list_candidates', 'digest_build'):
        assert named in body, f'the brief never asks for {named}'
        assert named in known, f'{named} is named in the brief and does not load'
