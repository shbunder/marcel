# Board

What is being built, in order. One story is in progress at a time. A story is done when
`make check-all` passes and the line under it says how it was proven.

Milestones are described in [design/product.md](design/product.md).

## In progress

Nothing. Pick the top story under "Next".

## Next: milestone M1, one real chat on a real iPhone

| Id | Story | Done when |
|---|---|---|
| **CONN-1** | A stand-in gateway for tests | A test starts a fake Harry and proves: each member's own token arrives, a read-only tool runs without asking, any other tool pauses the turn. The two `# pragma: no mutate` lines in `marcel/connections.py` and `marcel/main.py` are removed. |
| **BE-2** | A turn survives a dropped connection | The app's connection is cut mid-reply in a test; the turn finishes on the server; reconnecting shows the full reply. |
| **BE-3** | The owner adds a member with one command | A command creates a member, prints a one-time pairing link, and no one edits `family.json` by hand. |
| **APP-1** | Bring the iPhone app shell into `src/ios/` | The design kit, avatar, and the Chat and Welcome screens from `refs/marcel-src/ios` build and run in the simulator from this repo; the Quests, Map and Items screens are not brought over. |
| **APP-2** | The app speaks AG-UI | Typing a message in the simulator shows Marcel's reply appearing as it is written, from a backend running on the laptop. |
| **APP-3** | Pairing | A fresh install asks for the backend link (QR or paste), stores its token in the Keychain, and reaches the conversation. |
| **OPS-1** | The backend runs on the home server | `docker compose up -d` starts `marcel-backend`; its health check is reachable through the tunnel; the data volume is in the backup. |
| **M1-ACCEPT** | The owner chats on his own iPhone | On the real phone, at home and on mobile data: a conversation that continues the next day. Needs an Apple signing team. |

## Later

Not to be started until M1 is accepted. Order within a milestone is not fixed yet.

**M1 follow-ups**
- BE-4 Daily spending counts survive a restart (they are kept in memory today).
- BE-5 Marcel still answers when Harry is down, and says connections are unavailable.
- EVAL-1 A small set of checks against the real Claude model, run on demand.
- OPS-2 Tracing with OpenTelemetry, kept on the home server.
- IOS-GATES The same quality gates for the Swift code (lint, tests, coverage, CRAP, mutation).

**M2 A family**
- Invites and joining; the first person to join becomes the owner.
- "Create your Marcel": name, avatar, tone.
- Family management tools for parents: members, daily limits, cost report.
- A member who hits their limit can ask a parent for more.

**M3 Connections** (needs Harry to become multi-user; see `design/architecture.md`)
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

**Ideas, not planned**
- Voice (hold to talk). Sub-agents for reading-heavy work. Android or web.

## Done

| Id | Story | Proven by | Date |
|---|---|---|---|
| **BE-1** | Backend skeleton with the quality gates | 84 tests, the acceptance ones through the app's own endpoint; 100% branch coverage; worst CRAP score 7; 3 layering rules kept; every planted bug caught or exempt (2 lines exempt until CONN-1); Docker image builds and answers its health check | 2026-12-12 |
