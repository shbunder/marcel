# marcel-conn, the connection service

It holds every connection (calendar, news, weather, the tablet, Slack) and every sign-in, and
does what the agent decides. It never thinks: it makes no model calls of its own.
`marcel-agent` reaches it over MCP.

It arrived on 2026-12-13 as a separate project called **Harry** (ADR-011), from commit
`3c1cc0a` (2026-09-28): the copy that runs on the owner's server, 41 changes newer than what
is on Harry's GitHub. Those 41 came over as one patch and were merged into the move. How it works is in
[docs/conn/](../../docs/conn/index.md).

## Commands

Run here, or `make check-conn` from the top of the repository.

| Command | What it does |
|---|---|
| `make install` | Install the pinned libraries |
| `make check` | The gate: format, lint, types, tests with a coverage floor of 85% |
| `make test ARGS=tests/test_store.py` | One test file |
| `make run` | Start it on this machine |
| `make help` | Everything else |

On a Mac the tests that draw a page need `brew install pango`.

## Where things are

| Folder | What it holds |
|---|---|
| `marcel_conn/` | The core: loading capabilities, the MCP server, the scheduler, the store, alerts |
| `.harry/` | The capabilities themselves: `connectors/`, `tools/`, `jobs/`. Each is a folder |
| `scripts/` | Small commands: call a tool by hand, pair the tablet, write the settings templates |
| `tests/` | Its tests. They read the compose file, the image recipe and `docs/conn/` too |
| `docker-compose.yml` | Its containers. The top-level compose file includes it |

## Still called Harry

Only the names a developer and Docker see changed: the folder, the Python package
(`marcel_conn`), the Docker service, container and image (`marcel-conn`).

What the running service shows to the outside is unchanged, because the home server's
settings files and the owner's scheduled Claude task depend on those names:

- settings start with `HARRY_`, and capabilities live in `.harry/`
- the MCP server is named `harry`, with the tools `harry_find_tools` and `harry_mark_done`
- its messages and its docs say "Harry"

## What did not come along

Harry's own project tooling stayed in Harry's repository:

- its board, its feature and story files, its decision records, and the Claude rules and
  skills written for it. Comments here that cite `.claude/rules/…` or `ADR-2609…` mean those.
- `make deploy`, `make rollback` and `make versions` (named versions on the server), and
  `make worktree`.
- the tests of those tools: `test_board.py`, `test_scripts.py`, `test_deploy.py`, one test in
  `test_config.py` (about `make worktree`), one in `test_scaffolding.py` (about board ids),
  and one page out of three in a `test_loader.py` test (a Claude skill).
- with the server's newer copy (2026-12-13): four tests of the tunnel's systemd unit
  (`deploy/cloudflared-harry.service`), which stayed in Harry's repository with the rest of `deploy/`.

## Different from Harry on purpose

- **Under Docker the clock is off** unless `MARCEL_CONN_SCHEDULER_ENABLED=true` is in the
  top-level `.env`. The Harry this replaces still runs on the owner's server and keeps the
  clock there. Started on your own machine with `make run`, the clock follows `src/conn/.env`,
  where it is on.
- **The page tests draw with the server's own fonts.** `tests/fonts/` holds the fonts of the
  server's image and nothing else, and the Makefile points the tests at them, so a page layout
  that fits on the server fits in the tests on a Mac too.
- **Published on the server itself only**, at `127.0.0.1:7432`. Harry was published on every
  address at 7430.
- **One test's scenario changed.** The test of a day too long for its column
  (`test_digest_build.py`) now starts the day at 05:00, not 06:00. With a Mac's fonts the
  18-hour day fitted, so the test failed there even in Harry's own copy; 19 hours fit nowhere.
- **Four compose tests were tightened or added** for the new port line and the shared
  project name (`test_deployment.py`).
- **The settings templates named `.env` are committed** here too: every setting with its
  default, every secret empty. Real values go in the `.env.local` beside each, never committed.
