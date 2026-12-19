# Marcel

A personal AI assistant a family runs for itself. The iPhone app is the screen; the backend
runs on the family's own home server. One backend is one family. Each member has their own
Marcel: one continuous conversation, their own memory, their own connections.

The backend is `marcel-agent` (the AI). Connections run in the family's own connection service,
built with Marcel's connection kit from the family's own repository (ADR-016).

Where things are decided: `project/design/` (what and why), `project/decisions/` (one file
per decision), `project/board.md` (what is being built now). Read the board before starting.

## Principles

- **One Marcel per person.** One agent, one continuous conversation. No chat list.
- **The agent knows no connection.** Mail, calendar, files, Claude sessions: all of it arrives
  as tools from the family's connection service (the owner's is called Harry).
  `marcel-agent` never imports a service library.
- **Sandbox, then connections.** Marcel runs code only in a sandbox. Anything outside it,
  including files on the home server, is reached through a named connection.
- **Open standards first.** AG-UI to the app, A2UI for cards, MCP for connections, OAuth for
  sign-in, OpenTelemetry for tracing. Do not invent a protocol where one exists.
- **Private by default.** A member's conversation, memory and connections are theirs.
  Parents manage limits, not content, except for a member under parental control (ADR-019).
- **Small steps.** One story per builder, at most four at once, each finished and proven. Version 1 is
  one real chat on a real iPhone; nothing outside the board gets built.

## Where things go

- `src/` — all code. `src/agent/` is the AI service (Python package `marcel_agent`, Docker
  service `marcel-agent`). `src/kit/` is the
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
| `make check` | Fast gates of marcel-agent and the kit |
| `make check-agent` | marcel-agent only, about a minute: lint, types, tests with coverage, CRAP score, layering rules |
| `make check-all` | Everything, including mutation testing and the tests as another provider |
| `make land BRANCHES="story/a story/b"` | Checks finished branches together, everything their changes need, and puts what passed on main. Bugs are planted only in the files they changed; the full run is at night |
| `make image COMMIT=1a2b3c4d` | Builds marcel-agent's image from a commit on main (without: the newest). `make land` does it by itself on the home server |
| `make test-marcel-start` | Starts the test Marcel beside the live one; `-update` and `-stop` too |
| `make fmt` | Format and auto-fix |
| `cd src/agent && uv run pytest tests/unit/test_family.py -q` | One test file |
| `make -C src/agent mutation-changed PLANT_IN="marcel_agent/jobs.py"` | Plants bugs in the files you name, as a landing does (`src/kit` too) |
| `cd src/agent && uv run mutmut results` | List planted bugs the tests missed |
| `cd src/agent && uv add <library>` | Add a library (do not edit `pyproject.toml` by hand) |
| `make check-kit` | The connection kit only, seconds |

## How work is done here

Building and testing are separate, and go on side by side:

1. **Build**, up to four stories in parallel. Each builder has one story, a new session and its own copy of
   the code in `.claude/worktrees/`. Test first. `/story` walks through the start, `/finish-story` through
   handing over.
2. **Technical tests**, per group. The coordinator lands built stories together with `make land`. Nothing
   a builder made reaches main without every check its changes need. Bugs are planted only in the files the
   group changed; every file is done at night.
3. **Functional tests**, deep, on what landed: is Marcel clever enough, and does the app work for a member?
   On a test Marcel, never on the family's live one.
4. **Findings** go to the coordinator, who turns them into stories and starts builders again (`/coordinate`).

Docs change in the same branch as the code.

The gates decide whether work is done, not this file: whenever you try to finish with changed
code, a hook runs the fast gate of each service you changed, and blocks edits to protected files.

## Protected files

`.claude/hooks/`, `.claude/settings.json`, `.githooks/` and `.github/workflows/` belong to the
owner. A hook blocks edits to them. If one needs to change, stop and say what and why. Never work
around the block.

The acceptance tests in `src/agent/tests/acceptance/`, both `pyproject.toml` files and the three
Makefiles are open to edit (owner, 2026-12-17). The bar does not move: never lower a gate number,
never loosen or delete an acceptance test, and name any change to them in the commit and to the owner.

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
