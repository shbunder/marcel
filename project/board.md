# Board

What is being built, in order. One story is in progress at a time. A story is done when
`make check-all` passes and the line under it says how it was proven.

Milestones are described in [design/product.md](design/product.md).

## In progress

| Id | Story | Done when |
|---|---|---|
| **CONN-0** | Harry moves in as `src/conn` | Harry's newest code (the copy on the home server, not the September one on the laptop) is in `src/conn` as `marcel-conn`, its own tests pass here, and `docker compose up` starts both services (ADR-011). |

Where CONN-0 stands (2026-12-13):

- **Done:** Harry's code from GitHub (commit `7967e54`, 2026-09-19) is in `src/conn` as
  `marcel-conn`. Its own gate passes here (`make check-conn`: 967 tests pass, coverage 94%
  against a floor of 85%), and the same 967 pass in a clean Linux container. On the laptop `docker compose up` started
  marcel-agent, marcel-conn and its browser container, all healthy; marcel-conn refused calls
  without its token, and marcel-agent could reach it by name. What changed, what kept the
  Harry name and what stayed behind is in `src/conn/README.md`.
- **Still open:** comparing with the copy on the home server. That Harry reports 17
  capabilities and this code has 16, so it is probably newer. The session on the home server
  was offline. The story is not done until that copy is compared and any difference brought in.
- **Not seen yet:** the new CI job for marcel-conn (`conn-fast`) has not run, because nothing
  is pushed.

## Next: milestone M1, one real chat on a real iPhone

| Id | Story | Done when |
|---|---|---|
| **CONN-1** | The two services proven together | A test starts marcel-agent and marcel-conn and proves: each member's own token arrives, a read-only tool runs without asking, any other tool pauses the turn. The two `# pragma: no mutate` lines in `marcel_agent/connections.py` and `marcel_agent/main.py` are removed. |
| **BE-2** | A turn survives a dropped connection | The app's connection is cut mid-reply in a test; the turn finishes on the server; reconnecting shows the full reply. |
| **BE-3** | The owner adds a member with one command | A command creates a member, prints a one-time pairing link, and no one edits `family.json` by hand. |
| **APP-1** | Bring the iPhone app shell into `src/ios/` | The design kit, avatar, and the Chat and Welcome screens from `refs/marcel-src/ios` build and run in the simulator from this repo; the Quests, Map and Items screens are not brought over. |
| **APP-2** | The app speaks AG-UI | Typing a message in the simulator shows Marcel's reply appearing as it is written, from a backend running on the laptop. |
| **APP-3** | Pairing | A fresh install asks for the backend link (QR or paste), stores its token in the Keychain, and reaches the conversation. |
| **M1-ACCEPT** | The owner chats on his own iPhone | On the real phone, at home and on mobile data: a conversation that continues the next day. Needs an Apple signing team. |

## Later

Not to be started until M1 is accepted. Order within a milestone is not fixed yet.

**M1 follow-ups**
- BE-4 Daily spending counts survive a restart (they are kept in memory today).
- BE-5 Marcel still answers when marcel-conn is down, and says connections are unavailable.
- EVAL-1 A small set of checks against the real Claude model, run on demand.
- OPS-2 Tracing with OpenTelemetry, kept on the home server.
- OPS-3 A copy of the backups on another machine. Needs the owner to name the place.
- OPS-4 The owner is told when a night's backup fails (fits with M5, Marcel speaks first).
- IOS-GATES The same quality gates for the Swift code (lint, tests, coverage, CRAP, mutation).

**marcel-conn, after the move**
- CONN-SWITCH The home server switches from the old Harry to marcel-conn: credentials copied
  over, clock turned on, the owner's Claude pointed at it, the old one turned off. After CONN-1.
- CONN-GATES Raise marcel-conn's bar towards marcel-agent's: CRAP score, layering rules,
  mutation testing, coverage of the capabilities in `.harry/`. And make its gate faster: it
  takes about 8 minutes on a laptop, against 20 seconds for marcel-agent.
- NAME-2 The names that still say Harry inside marcel-conn: `HARRY_` settings, the `.harry/`
  folder, the MCP server and its two built-in tools, its messages. Changes what the server's
  settings files and the owner's scheduled Claude task must say, so it goes with or after CONN-SWITCH.
- CONN-DOCS Rewrite `docs/conn/` in this repository's plain style, and bring over or rewrite
  the decisions and rules of Harry's that its comments still cite.
- OPS-5 Named versions and going back one (`make deploy`, `make rollback` in Harry) for the
  whole of Marcel. Left behind in the move.
- CONN-ENV Five of marcel-conn's tests skip themselves when `src/conn/.env` (the committed
  settings template) is missing. They should fail instead: without that file the whole
  `docker compose up` fails.

**M2 A family**
- Invites and joining; the first person to join becomes the owner.
- "Create your Marcel": name, avatar, tone.
- Family management tools for parents: members, daily limits, cost report.
- A member who hits their limit can ask a parent for more.

**M3 Connections** (needs marcel-conn to serve every member; see `design/architecture.md`)
- Connect an account from a card in the conversation.
- Connections screen with status and plain-word permissions.
- Approval cards: do it, change it, don't; "don't ask again for this kind".
- "Needs you" list.

**M4 Trust and finding things**
- Search and jump to a date. "Catch me up".
- Activity log with undo where the service allows it.
- Memory screen; "remembered" chip.

**M5 Marcel speaks first**
- Morning brief. Scheduled tasks. Push notifications with a daily cap and quiet hours.
- Live Activities and widgets.

**M6 Hands**
- Sandbox for running code.
- Owner-only connections: files on the home server, Claude sessions.
- CLAUDE-1 A short experiment: list sessions, message one, read the reply, by hand on the home server, paid for with an API key (ADR-012).

**Ideas, not planned**
- Voice (hold to talk). Sub-agents for reading-heavy work. Android or web.

## Done

| Id | Story | Proven by | Date |
|---|---|---|---|
| **BE-1** | Backend skeleton with the quality gates | 84 tests, the acceptance ones through the app's own endpoint; 100% branch coverage; worst CRAP score 7; 3 layering rules kept; every planted bug caught or exempt (2 lines exempt until CONN-1); Docker image builds and answers its health check | 2026-12-12 |
| **NAME-1** | Two clear names: marcel-agent and marcel-conn | The AI service is `src/agent`, Python package `marcel_agent`, Docker service `marcel-agent`. Same 84 tests pass, 100% branch coverage, 361 of 361 planted bugs caught or exempt; the Docker image builds under the new name and answers its health check; the file-protection hook guards the new paths | 2026-12-12 |
| **OPS-1** | Marcel runs on the home server | `marcel-agent` runs in Docker on the home server behind the tunnel. From the laptop, sent the way the app will send it: Marcel answered, remembered the conversation across a rebuild, and ran a tool from Harry. A backup runs every night at 03:40 into a folder on the server; the first copy was checked there (both databases whole, the conversation in it), and putting a copy back was drilled in Docker on the laptop. 99 tests, 100% branch coverage, mutation testing passed in CI. `marcel-conn` joins with CONN-0. | 2026-12-12 |
| **GATE-1** | The slow gate no longer fails by accident | `make mutation` runs a "suspicious" result (the tool's own helper failed) once more on its own before judging; twice suspicious still fails. Approved by the owner. The name filter was tried on sample output, and a full run passed with 441 of 441 | 2026-12-12 |
