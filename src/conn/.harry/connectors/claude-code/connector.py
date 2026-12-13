"""Claude Code, headless: a job's brief handed to the CLI already installed on this machine.

One call, `run()`, which the scheduler makes at the job's time. It starts `claude --print`
with the brief on standard input, waits for the session to end, and reads the one JSON result
the CLI prints. Everything the session may do is decided here, on the command line, before it
starts: Harry's MCP server and nothing else.

Not the Claude Agent SDK, and not the API. The CLI is what the operator already has, logged
in, on their own subscription — and a model client in Harry's dependencies is still refused.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from typing import Any

from marcel_conn.sdk import Context, Registry

SERVER = 'harry'
"""What the session calls Harry. Its tools arrive as `mcp__harry__<tool>`."""

TOKEN_VARIABLE = 'HARRY_MCP_TOKEN'
"""Where the session finds Harry's bearer token. The MCP config names the variable, and the
CLI expands it — so the token is in the child's environment and never in its arguments, which
anyone on the machine can read with `ps`."""

KEPT = ('PATH', 'HOME', 'LANG', 'LC_ALL', 'TZ')
"""The only parts of Harry's own environment the session gets.

Compose hands Harry both env files as variables, so its environment holds every root-level
secret. A session that inherited it could read them; this one cannot. `HOME` is kept because
that is where a native CLI finds the login it already has.
"""

RENEW = (
    'run `claude setup-token`, put the token in .harry/connectors/claude-code/.env.local '
    'as OAUTH_TOKEN, and restart Harry'
)
"""The fix for a login the CLI refused, which has exactly one answer."""


class ClaudeCode:
    """A binary, an optional token, a time limit, and one verb."""

    def __init__(self, binary: str, token: str, minutes: float, context: Context) -> None:
        self._binary = binary
        self._token = token
        self._minutes = minutes
        self._context = context

    def run(self, *, job: str, prompt: str, model: str | None, mcp_url: str, mcp_token: str) -> str:
        """Run one brief to the end and return its last words, or raise saying why it could not.

        A clean return means the session ended, not that the work was done. The brief's
        `harry_mark_done` call is what says that; when it never came, Harry quotes these words.
        """
        with tempfile.TemporaryDirectory(prefix='harry-claude-code-') as empty:
            try:
                done = subprocess.run(
                    self.command(model, mcp_url),
                    input=prompt,
                    cwd=empty,
                    env=self.environment(mcp_token),
                    capture_output=True,
                    text=True,
                    timeout=self._minutes * 60,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                # `subprocess.run` has already killed it. Said in minutes, because that is the
                # unit the setting is written in.
                raise RuntimeError(f'Claude Code was stopped after {self._minutes:g} minutes running {job}') from None

        answered = _result(done.stdout)
        if done.returncode != 0 or answered.get('is_error'):
            raise RuntimeError(self._scrub(_why(job, done, answered), mcp_token))

        said = self._scrub(str(answered.get('result', '')), mcp_token)
        self._context.log.info('%s: the session ended after %s turn(s): %s', job, answered.get('num_turns', '?'), said)
        return said

    def command(self, model: str | None, mcp_url: str) -> list[str]:
        """The CLI, told to reach Harry and nothing else. The brief goes on standard input."""
        servers = {
            'mcpServers': {
                SERVER: {
                    'type': 'http',
                    'url': mcp_url,
                    'headers': {'Authorization': f'Bearer ${{{TOKEN_VARIABLE}}}'},
                }
            }
        }
        command = [
            self._binary,
            '--print',
            '--output-format',
            'json',
            # Harry's server alone: none from a settings file or a project's .mcp.json.
            '--mcp-config',
            json.dumps(servers),
            '--strict-mcp-config',
            # No user, project or local settings — their hooks and plugins are not this job's.
            '--setting-sources',
            '',
            # No built-in tools: no shell, no files, no web. Harry's tools are the whole world.
            '--tools',
            '',
            # Allowed without asking, because there is nobody there to ask.
            '--allowedTools',
            f'mcp__{SERVER}',
            '--no-session-persistence',
        ]
        if model:
            command += ['--model', model]
        return command

    def environment(self, mcp_token: str) -> dict[str, str]:
        """What the session inherits: the kept few, Harry's token, and the login if there is one."""
        environment = {name: os.environ[name] for name in KEPT if name in os.environ}
        environment[TOKEN_VARIABLE] = mcp_token
        # The CLI would otherwise try to update itself — into a read-only mount in the
        # container, and behind the operator's back on the host.
        environment['DISABLE_AUTOUPDATER'] = '1'
        if self._token:
            environment['CLAUDE_CODE_OAUTH_TOKEN'] = self._token
        return environment

    def _scrub(self, text: str, mcp_token: str) -> str:
        """This connector's own secret, and Harry's token, out of anything about to be said."""
        text = self._context.redact(text)
        return text.replace(mcp_token, '[redacted]') if mcp_token else text


def _result(stdout: str) -> dict[str, Any]:
    """The CLI's one JSON result — its last line of output — or nothing, if there was none."""
    for line in reversed(stdout.strip().splitlines()):
        try:
            answered = json.loads(line)
        except ValueError:
            continue
        if isinstance(answered, dict):
            return answered
    return {}


def _why(job: str, done: subprocess.CompletedProcess[str], answered: dict[str, Any]) -> str:
    """One sentence for Slack: the CLI's own words, and the fix when there is only one."""
    said = str(answered.get('result') or '').strip()
    if not said:
        errors = [line for line in done.stderr.strip().splitlines() if line.strip()]
        said = errors[-1].strip() if errors else f'it exited with status {done.returncode} and said nothing'
    message = f'Claude Code could not run {job}: {said}'
    # Two measured answers, recorded in tests/fixtures/claude_code/: no login at all, and a
    # token the service refused.
    if said.startswith('Not logged in') or answered.get('api_error_status') == 401:
        message += f' — {RENEW}'
    return message


def register(registry: Registry, context: Context) -> None:
    binary = str(context.config['binary'])
    found = shutil.which(binary)
    if found is None:
        # `which` also refuses a directory and a file that is not executable, which is what an
        # empty mount point looks like.
        raise FileNotFoundError(f'the Claude Code CLI was not found at {binary}')

    try:
        minutes = float(context.config['timeout_minutes'])
    except ValueError:
        raise ValueError('TIMEOUT_MINUTES must be a number of minutes, like 20') from None

    client = ClaudeCode(found, str(context.config.get('oauth_token') or ''), minutes, context)
    registry.connector(client)
    registry.runner(client.run)
    context.log.info('%s will run briefs', found)
