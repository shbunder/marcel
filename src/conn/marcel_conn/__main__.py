"""Run Harry: `python -m marcel_conn [--reload]`. Run one job now: `python -m marcel_conn run <job>`.

The port lives in exactly one place — `config.py`, fed by `.env` and `.env.local`. The
Makefile does not pass `--port` and neither does the Dockerfile, so a worktree that sets
`HARRY_PORT=7431` in its own `.env.local` is served on 7431 by every way of starting it.

The alternative — make reading the dotenv files to build a `--port` flag — is how the
setting ends up with two owners that disagree. It also breaks on the first value
containing a `#`, which `SLACK_DEFAULT_CHANNEL=#harry` already is.
"""

from __future__ import annotations

import argparse
import sys
import urllib.request

from marcel_conn.config import get_settings

ASK_TIMEOUT = 5
"""Seconds to wait for the running Harry's /health. It answers in milliseconds when it is up, and
a person is waiting at the terminal when it is not."""


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ['run']:
        return run(arguments[1:])

    parser = argparse.ArgumentParser(prog='marcel_conn', description='Run Harry.')
    parser.add_argument('--reload', action='store_true', help='restart on a code change')
    args = parser.parse_args(arguments)

    settings = get_settings()

    # Imported here rather than at module scope so `--help` works without uvicorn, and so
    # a missing dependency names itself instead of failing at import of the package.
    import uvicorn

    # A factory, not a module attribute: the app cannot exist until the capabilities are
    # loaded, because the MCP server publishes them and routes cannot appear after the app
    # is serving. `--reload` re-imports and calls this again, which is what a restart is.
    uvicorn.run(
        'marcel_conn.main:build_app',
        factory=True,
        host=settings.host,
        port=settings.port,
        reload=args.reload,
        log_level=settings.log_level.lower(),
    )
    return 0


def run(argv: list[str]) -> int:
    """One job, now, the way its schedule would run it — against the Harry already serving.

    For a person at a terminal who does not want to wait for 06:30. This process loads the
    capabilities and makes the scheduler's own call, but the session it starts talks to the
    **running** service's `/mcp`: that is where the tools are, and where `harry_mark_done`
    lands in the store the watchdog reads. So a Harry that is not running is said first,
    rather than handed to a session that would find no tools and could still end cleanly.

    Exit 0: the session ended. 1: it could not run, or Harry is not running. 2: no such job.
    """
    parser = argparse.ArgumentParser(prog='harry run', description='Run one job now, the way its schedule would.')
    parser.add_argument('job', help='the job folder name, like morning-page')
    args = parser.parse_args(argv)

    from marcel_conn.alerts import Alerts
    from marcel_conn.loader import load
    from marcel_conn.main import configure_logging
    from marcel_conn.scheduler import Jobs
    from marcel_conn.store import Store

    configure_logging()
    settings = get_settings()
    health = settings.mcp_url.removesuffix('/mcp') + '/health'
    try:
        with urllib.request.urlopen(health, timeout=ASK_TIMEOUT):
            pass
    except OSError:
        print(
            f'Harry is not running at {health.removesuffix("/health")}, so a session would find none of its '
            'tools. Start it first — make up, or make serve.',
            file=sys.stderr,
        )
        return 1

    # No sinks: whatever a capability says while loading here goes to this terminal's log. The
    # running service has already said it to Slack, and saying it twice is how a channel is muted.
    jobs = Jobs(load(), Alerts(), Store(settings.data_dir / 'jobs.json'))
    try:
        jobs.run_now(args.job)
    except LookupError as unknown:
        print(unknown, file=sys.stderr)
        return 2
    except Exception as error:  # noqa: BLE001 — said the way Slack would have been told
        print(f'{args.job} failed: {type(error).__name__}: {error}', file=sys.stderr)
        return 1
    print(f'{args.job}: the session ended. harry_mark_done is what says the work was done — see /health.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
