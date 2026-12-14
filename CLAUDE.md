# Marcel

A personal AI assistant a family runs for itself. The iPhone app is the screen; the backend
runs on the family's own home server. One backend is one family. Each member has their own
Marcel: one continuous conversation, their own memory, their own connections.

The backend is two services: `marcel-agent` (the AI) and `marcel-conn` (the connections).

Where things are decided: `project/design/` (what and why), `project/decisions/` (one file
per decision), `project/board.md` (what is being built now). Read the board before starting.

## Principles

- **One Marcel per person.** One agent, one continuous conversation. No chat list.
- **The agent knows no connection.** Mail, calendar, files, Claude sessions: all of it arrives
  as tools from `marcel-conn` (which arrived as "Harry" and still uses that name inside).
  `marcel-agent` never imports a service library.
- **Sandbox, then connections.** Marcel runs code only in a sandbox. Anything outside it,
  including files on the home server, is reached through a named connection.
- **Open standards first.** AG-UI to the app, A2UI for cards, MCP for connections, OAuth for
  sign-in, OpenTelemetry for tracing. Do not invent a protocol where one exists.
- **Private by default.** A member's conversation, memory and connections are theirs.
  Parents manage limits, not content.
- **Small steps.** One story at a time, finished and proven, before the next. Version 1 is
  one real chat on a real iPhone; nothing outside the board gets built.

## Where things go

- `src/` — all code. `src/agent/` is the AI service (Python package `marcel_agent`, Docker
  service `marcel-agent`). `src/conn/` is the connection service (Python package `marcel_conn`,
  Docker service `marcel-conn`), which becomes the connection kit over time. `src/kit/` is the
  connection kit (package `marcel_kit`): what a family builds its own connection service with
  (ADR-016). `src/ios/` is the iPhone app (SwiftUI; `make -C src/ios check` builds it and runs its tests in the simulator).
- `docs/` — for a developer who wants to install, run or change Marcel.
- `project/` — working material: research, design, decisions, the board.
- `refs/` — read-only links to other projects. Look things up there; never edit.

Nothing else at the top level. If a new file does not fit one of these, ask before adding it.

## Commands

Run from the repo root.

| Command | What it does |
|---|---|
| `make check` | Fast gates of both services |
| `make check-agent` | marcel-agent only, about 20 seconds: lint, types, tests with coverage, CRAP score, layering rules |
| `make check-conn` | marcel-conn only, about 8 minutes: lint, types, tests with coverage |
| `make check-all` | Everything, including mutation testing. Required before a story is done |
| `make fmt` | Format and auto-fix |
| `cd src/agent && uv run pytest tests/unit/test_family.py -q` | One test file |
| `cd src/agent && uv run mutmut results` | List planted bugs the tests missed |
| `cd src/agent && uv add <library>` | Add a library (do not edit `pyproject.toml` by hand) |
| `cd src/conn && make test ARGS=tests/test_store.py` | One test file of marcel-conn |

## How work is done here

1. Pick the story from `project/board.md`. `/story` walks through the start.
2. Write the failing test first and watch it fail. Then the code. Then tidy.
3. `make check-all` must pass. `/finish-story` walks through the end.
4. Docs and the board change in the same commit as the code.

The gates decide whether work is done, not this file: whenever you try to finish with changed
code, a hook runs the fast gate of each service you changed, and blocks edits to protected files.

## Protected files

The acceptance tests in `src/agent/tests/acceptance/`, the gate numbers in
`src/agent/pyproject.toml` and `src/conn/pyproject.toml`, the three Makefiles (top level,
`src/agent`, `src/conn`), `.claude/hooks/`, `.claude/settings.json`,
`.githooks/` and `.github/workflows/` belong to the owner. A hook blocks edits to them.
If one needs to change, stop and say what and why. Never work around the block.

## Things that are easy to get wrong

- A test that calls a real model costs money and gives a different answer each run. Tests use
  the scripted stand-in in `tests/support/app_driver.py`. Real-model checks are a separate,
  later step.
- The text in `marcel_agent/agent.py: INSTRUCTIONS` must stay fixed. Changing it per member or per
  day throws away the prompt cache and can make Claude reject the stored conversation.
  What is a member's own (their assistant's name and tone) goes in its own block after it
  (`AnnounceAssistant`), never into it.
- The model library releases every few days and renames things. Versions are pinned. Check the
  installed code or the current docs before using an API from memory.
- Commit with files named one by one. `git add -A` and `--no-verify` are blocked.
