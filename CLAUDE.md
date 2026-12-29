# Marcel

A personal AI assistant a family runs for itself. The iPhone app is the screen; the backend
runs on the family's own home server. One backend is one family. Each member has their own
Marcel: one continuous conversation, their own memory, their own connections.

The backend is `marcel-agent` (the AI). Connections run in the family's own connection service,
built with Marcel's connection kit from the family's own repository (ADR-016).

## Where the work lives

The board, the design pages, the decisions, the research and the tickets are in **Kairos**, not in
this repository. Read the ticket you build from, and the design pages and decisions it names, there.
The way of working (the round, building, handing over, landing) is Kairos's `how-we-work` page. The
Kairos plugin's skills `kairos:ticket` and `kairos:factory` are the way in; the Kairos tools reach the
same things. Design pages are named by their Kairos path, such as `design/data`.

## Principles

- **One Marcel per person.** One agent, one continuous conversation. No chat list.
- **The agent knows no connection.** Mail, calendar, files, Claude sessions: all of it arrives
  as tools from the family's connection service (the owner's is called Harry).
  `marcel-agent` never imports a service library.
- **Sandbox, then connections.** Marcel runs code only in a sandbox. Anything outside it,
  including files on the home server, is reached through a named connection.
- **Open standards first.** AG-UI to the app, A2UI for cards, MCP for connections, OAuth for
  sign-in, OpenTelemetry for tracing. Do not invent a protocol where one exists.
- **Private by default.** A member's conversation, memory and connections are theirs. Parents
  manage limits, not content, except for a member under parental control (ADR-019).
- **Small steps.** Version 1 is one real chat on a real iPhone; nothing outside a ticket gets built.

## Where things go

- `src/` — all code. `src/agent/` is the AI service (Python package `marcel_agent`, Docker
  service `marcel-agent`). `src/kit/` is the connection kit (package `marcel_kit`): what a family
  builds its own connection service with (ADR-016). `src/ios/` is the iPhone app (SwiftUI;
  `make -C src/ios check` builds it and runs its tests in the simulator).
- `docs/` — for a developer who wants to install, run or change Marcel. Docs change in the same
  branch as the code.

Nothing else at the top level. If a new file does not fit one of these, ask before adding it.

## Commands

Run from the repo root.

| Command | What it does |
|---|---|
| `make check` | Fast gates of marcel-agent and the kit |
| `make check-agent` | marcel-agent only, about a minute: lint, types, tests with coverage, CRAP score, layering rules |
| `make check-all` | Everything, including mutation testing and the tests as another provider |
| `make land BRANCHES="story/a story/b"` | Checks finished branches together, everything their changes need, and puts what passed on `next` (not main). A branch already on `next` is skipped. Started by Kairos: `KAIROS_BRANCHES` instead, fetched from GitHub first |
| `make prove` | Plants bugs in the product files that differ between main and `next`; names each one no test noticed, with its file and tickets. A pass records the commit of `next` |
| `make promote [COMMIT=1a2b3c4d]` | Moves main to the commit `make prove` passed, forward only, and to no other. Builds the live Marcel's image from main |
| `make image COMMIT=1a2b3c4d` | Builds marcel-agent's image from a commit on main (without: the newest). `make promote` does it on the home server |
| `make deploy-dev` | Puts the newest `next` on the test Marcel, or the version before back when it does not start. A step of the flow |
| `make deploy-prod`, `make rollback` | The owner's only, by hand: puts a proven commit of main on the family's live Marcel, or goes back one. Never run them |
| `make test-marcel-start` | Starts the test Marcel beside the live one; `-update` and `-stop` too |
| `make fmt` | Format and auto-fix |
| `cd src/agent && uv run pytest tests/unit/test_family.py -q` | One test file |
| `make -C src/agent mutation-changed PLANT_IN="marcel_agent/jobs.py"` | Plants bugs in the files you name, as a landing does (`src/kit` too) |
| `cd src/agent && uv run mutmut results` | List planted bugs the tests missed |
| `cd src/agent && uv add <library>` | Add a library (do not edit `pyproject.toml` by hand) |
| `make check-kit` | The connection kit only, seconds |

## Gates and protected files

- The gates decide whether work is done, not this file. A hook runs the fast gate of each service
  you changed whenever you try to finish, and blocks edits to protected files. `git add -A` and
  `--no-verify` are blocked too.
- `.claude/hooks/`, `.claude/settings.json`, `.githooks/` and `.github/workflows/` belong to the
  owner. If one needs to change, stop and say what and why. Never work around the block.
- The acceptance tests in `src/agent/tests/acceptance/`, both `pyproject.toml` files and the three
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
- A change after which an older version cannot read the data folder needs a line in `src/agent/data-changes.md`,
  in the same branch: going back over it is then the owner's decision.
- The model library releases every few days and renames things. Versions are pinned. Check the
  installed code or the current docs before using an API from memory.
