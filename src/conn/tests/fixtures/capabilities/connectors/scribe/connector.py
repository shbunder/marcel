"""A runner that records its calls, and fails on request."""

import json
from datetime import UTC, datetime
from pathlib import Path

from marcel_conn.sdk import Context, Registry

CALLS = 'calls.jsonl'
FAIL = 'fail.txt'
MARKS = 'marks.txt'
"""Names a store file. When present, the run marks the job done there — what a session's
`harry_mark_done` call does to the serving Harry's store."""
SAYS = 'says.txt'


def register(registry: Registry, context: Context) -> None:
    def run(*, job: str, prompt: str, model: str | None, mcp_url: str, mcp_token: str) -> str:
        with (context.folder / CALLS).open('a', encoding='utf-8') as handle:
            handle.write(
                json.dumps({'job': job, 'prompt': prompt, 'model': model, 'mcp_url': mcp_url, 'mcp_token': mcp_token})
                + '\n'
            )
        if (context.folder / FAIL).is_file():
            raise RuntimeError((context.folder / FAIL).read_text(encoding='utf-8').strip())
        if (context.folder / MARKS).is_file():
            store = Path((context.folder / MARKS).read_text(encoding='utf-8').strip())
            store.parent.mkdir(parents=True, exist_ok=True)
            finished = datetime.now(UTC).isoformat()
            store.write_text(json.dumps({'jobs': {job: {'finished': finished}}}), encoding='utf-8')
        said = context.folder / SAYS
        return said.read_text(encoding='utf-8') if said.is_file() else 'The page is on the tablet.'

    registry.connector(object())
    registry.runner(run)
