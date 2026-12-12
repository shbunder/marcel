# Marcel: how it fits together

Written 2026-12-12. Parts marked **(built)** exist in `src/backend/` and are covered by tests.
Everything else is the plan.

## The picture

```
 iPhone app (one per member)            Home server (one per family)                  Outside
┌────────────────────────┐   HTTPS    ┌───────────────────────────────┐
│ SwiftUI                │   tunnel   │ marcel-backend  (Docker)      │   HTTPS   ┌──────────────┐
│ conversation, cards,   │◀──────────▶│  the door: /agent, /health    │──────────▶│ Claude API   │
│ approvals, sign-in     │   AG-UI    │  the agent (one, shared code) │           └──────────────┘
│ sheet                  │   events   │  conversations + memory       │
└────────────────────────┘            │   (one set per member)        │
                                      └──────────────┬────────────────┘
                                                     │ MCP, with the member's own token
                                      ┌──────────────▼────────────────┐   each member's   ┌──────────────┐
                                      │ Harry (separate project)      │   own sign-ins    │ mail,        │
                                      │  every connection lives here  │──────────────────▶│ calendar,    │
                                      │  sign-ins, permissions        │                   │ files, ...   │
                                      └───────────────────────────────┘                   └──────────────┘
                                      ┌───────────────────────────────┐
                                      │ sandbox (planned)             │  no network, no server files
                                      │  where Marcel runs code       │
                                      └───────────────────────────────┘
```

## The parts

### The iPhone app (planned, `src/ios/`)
Native SwiftUI. It shows the conversation, draws cards, collects approvals and opens the
sign-in sheet. It holds no history and no secrets beyond its own app token. At first start it
is given the address of a backend; that is the only configuration.

### marcel-backend **(built: the skeleton)**
One Python service, Docker service name `marcel-backend`, port 7420.

| File | What it does | State |
|---|---|---|
| `marcel/api.py` | The door. `POST /agent` runs one turn for the member the app token belongs to and streams events back. `GET /health`. | built |
| `marcel/family.py` | Who belongs to the family, their role, their daily limit. App tokens are stored only as a hash. | built; members are still added by editing a file |
| `marcel/agent.py` | The one agent: fixed instructions, memory per member, spending limits, summarising of old history, a fallback model. | built |
| `marcel/connections.py` | The only place that knows a gateway exists. Opens it per turn with the member's own token. | built; not yet proven against a stand-in gateway (story CONN-1) |
| `marcel/main.py` | Puts the pieces together from settings. | built |
| `marcel/config.py` | Settings from `MARCEL_*` environment variables. | built |

What the tests prove today, through the same endpoint the app will use:

- A member gets a streamed answer. Someone without a valid token is refused.
- The conversation continues from one message to the next, past 50 turns, and across a restart.
- Each member has their own conversation; the app cannot pick or fork one.
- A tool that needs approval pauses the turn instead of running.
- A member with no budget left is stopped before the model is called.
- One member's memory is stored apart from another's.

### Harry (separate project, exists)
Holds every connection and every sign-in. Marcel reaches it over MCP (the open standard for
giving an AI tools). Marcel sends the member's own Harry token with every turn, so Harry
decides what that member may see and do.

### The sandbox (planned)
Where Marcel runs code it writes: a sealed container with no network and no view of the home
server's files, one work folder per member. Anything outside goes through a connection.

## How they talk: open standards

| Between | Standard | Why |
|---|---|---|
| App and backend, the conversation | **AG-UI** over HTTPS with server-sent events | Streams text, tool steps and approval requests. Built into the model library. **(built)** |
| App and backend, cards | **A2UI** 1.0, carried inside AG-UI | Cards are described as data and drawn natively in SwiftUI from a fixed catalogue |
| Backend and Harry | **MCP** over HTTP | Marcel needs no code per service |
| Signing in to a service | **OAuth**, in the iPhone's system sign-in sheet | Marcel and the app never see a password |
| Tracing what happened | **OpenTelemetry** | Any viewer works, and traces can stay at home |

## Who you are: family, members, tokens

- One backend is one family (ADR-001). Roles: owner, parent, member.
- Each app holds one **app token**. The backend stores only its hash **(built)**.
- For each member the backend holds that member's **Harry token** and passes it on. The model
  never sees either token.
- Planned for M2: joining with a one-time invite, creating your Marcel (name, avatar, tone),
  and parents managing members and limits by asking their own Marcel. Those management
  actions are ordinary tools, offered only to parents and the owner, and each asks first.

## Where things are kept

Everything lives in one data folder on the home server (a Docker volume):

- `family.json`: members, roles, limits.
- `conversations.sqlite`: every member's conversation, in full. When a conversation grows
  large, Claude sees a summary of the older part; the full text stays here for search.
- `memory.sqlite`: each member's notes, in separate spaces.

Back up this folder and Marcel is backed up.

## What Harry must provide

Harry today serves one person behind one token, and connections are set up by editing files
on the server. For Marcel's families it needs, smallest first:

1. **One token per member**, each tied to an identity.
2. **Connections built per member** at the time of a call, not once for the whole server.
3. **A small interface for the app, outside the AI's reach:** list my connections with their
   status, start a sign-in, finish it, disconnect.
4. **The tool list filtered per member.**
5. **"Owner only" as a property of a connection**, for the home-server files and Claude sessions.
6. **A read-only mark on tools that change nothing.** Marcel's asking rule depends on it:
   without the mark, Marcel asks before every call.
7. **Stored sign-ins encrypted.**

Two decisions here are the owner's:

- **Make Harry multi-user (the list above), or run one Harry per member?** The second needs
  almost no change to Harry but means one more container per person. Recommendation:
  multi-user; it matches "one backend is one family".
- **May Harry run Claude on the home server?** Its own rules forbid it today. The Claude
  sessions connection needs that rule changed for one owner-only connection.

## Signing in to a connection, step by step (planned, M3)

1. Marcel calls a tool; Harry answers "this member has not connected their calendar".
2. Marcel shows a "connect" card.
3. The app asks the backend, the backend asks Harry to start a sign-in for this member, and
   Harry returns a sign-in address.
4. The app opens that address in the iPhone's system sign-in sheet. The member signs in with
   the service itself.
5. The service sends the result to Harry, which stores it for this member only.
6. The app tells Marcel "connected", and Marcel carries on with what it was doing.

## Limits and safety

- **Ask first** unless a tool is marked read-only (ADR-009) **(built)**.
- **A daily spending limit per member** and a cap on any single turn **(built)**. The daily
  count is kept in memory only, so it starts again after a restart (story BE-4).
- **Approval is checked on the server.** The history is kept on the server, so an app cannot
  approve a call the model never made.
- **The backend publishes no description of itself** and answers nothing without a token
  except `/health` **(built)**.
- **If Claude refuses or is down,** an older Claude model answers instead **(built, configurable)**.

## Known gaps

- **A dropped phone connection loses the turn in progress.** The run must be detached from
  the request so the app can reconnect (BE-2). Needed before M1 is accepted.
- **The link to Harry is not proven end to end.** It is built and unit-tested; a stand-in
  gateway in the tests comes with CONN-1.
- **If Harry is down, Marcel cannot answer at all.** It should still chat and say that
  connections are unavailable (BE-5).
- **Members are added by editing `family.json`.** A command for the owner comes with BE-3.
- **No real-model checks yet.** All tests use a scripted stand-in; a small set of checks
  against Claude itself comes with EVAL-1.
- **Push notifications** need a relay to Apple's service; the October 2026 attempt has one to bring over.

## What to reuse from the earlier attempts

From `refs/marcel-src` (October 2026): the iPhone design kit and avatar, the Chat, Welcome,
Settings and Notebook screens, the pairing and Keychain code, the push relay, and the tunnel
and backup scripts.

From `refs/marcel-v1` (spring 2026), as reference only: how it used the same model library
with one conversation per user, and its per-user OAuth code.

Left behind: the October 2026 attempt's runner, plugin and hub (they drove the Claude Code program
instead of calling the API), and its Quests, Map and Items screens.
