# Marcel: how it fits together

Written 2026-12-12, updated 2026-12-13. Parts marked **(built)** exist in `src/agent/` or
`src/conn/` and are covered by tests. Everything else is the plan.

## The picture

```
 iPhone app (one per member)            Home server (one per family)                  Outside
┌────────────────────────┐   HTTPS    ┌───────────────────────────────┐
│ SwiftUI                │   tunnel   │ marcel-agent  (Docker)        │   HTTPS   ┌──────────────┐
│ conversation, cards,   │◀──────────▶│  the door: /agent, /health    │──────────▶│ Claude API   │
│ approvals, sign-in     │   AG-UI    │  the agent (one, shared code) │           └──────────────┘
│ sheet                  │   events   │  conversations + memory       │
└────────────────────────┘            │   (one set per member)        │
                                      └──────────────┬────────────────┘
                                                     │ MCP, with the member's own token
                                      ┌──────────────▼────────────────┐   each member's   ┌──────────────┐
                                      │ marcel-conn  (Docker)         │   own sign-ins    │ mail,        │
                                      │  every connection lives here  │──────────────────▶│ calendar,    │
                                      │  sign-ins, permissions        │                   │ files, ...   │
                                      └───────────────────────────────┘                   └──────────────┘
                                      ┌───────────────────────────────┐
                                      │ sandbox (planned)             │  no network, no server files
                                      │  where Marcel runs code       │
                                      └───────────────────────────────┘
```

## The parts

### The iPhone app (`src/ios/`; a first shell, not yet connected)
Native SwiftUI. It shows the conversation, draws cards, collects approvals and opens the
sign-in sheet. It holds no history and no secrets beyond its own app token. At first start it
is given the address of the family's home server; that is the only configuration.

### marcel-agent, the AI service **(built: the skeleton)**
One Python service in `src/agent/`, Docker service name `marcel-agent`, port 7420. One agent,
one conversation per member. It knows no connection.

| File | What it does | State |
|---|---|---|
| `marcel_agent/api.py` | The door. `POST /agent` runs one turn for the member the app token belongs to and streams events back. `GET /agent` gives that member's latest turn again, for an app that lost its connection. `GET /conversation` gives the newest part of the conversation so far, with the member's assistant's current name and tone. `POST /pair` pairs a new phone and says who it belongs to and what their assistant is called. `GET /.well-known/jwks.json` gives the public key connection services check notes with. `GET /health`. The app's connection screens, relayed to the family's connection service for the member: `GET /connections`, `POST /connections/<id>/sign-in`, `POST /connections/<id>/switch-off` (below). | built |
| `marcel_agent/turns.py` | Keeps a turn going on the server when the app's connection drops, and keeps each member's latest turn so the app can ask for it again. One turn per member at a time. | built; kept in memory only |
| `marcel_agent/family.py` | Who belongs to the family, their role, their daily limit, and their assistant's name (1 to 30 characters, Marcel unless given) and tone (plain, warm or playful). Keeps `family.json`. Pairs a new phone: a one-time code is traded for an app token. Codes and app tokens are stored only as a hash. | built |
| `marcel_agent/members.py` | The owner's command for the family: add a member (prints the pairing link), list them, change a role or daily limit, give one a new link (cutting their old phone off), remove one. | built |
| `marcel_agent/agent.py` | The one agent: fixed instructions, memory per member, spending limits, summarising of old history, a fallback model. After the fixed instructions come two short blocks: the name and tone the member gave their assistant (ADR-018), and the day and hour in the family's time zone. When either changes mid-conversation, the change is added to the conversation as a line; what was already sent is never rewritten. | built |
| `marcel_agent/connections.py` | The only place that knows a connection service exists. Opens it per turn as the member: marcel-conn with the member's own token, a kit service with a signed note per request. Reads a kit service's declarations cautiously: a tool runs without asking only if it is marked read-only and its declaration is whole; a writing tool asks with its own question (blanks filled from the call) and button; a group for the owner is offered to the owner only, `adults` and `children-with-permission` to adults (every role today). A server that does not describe itself as a kit service: asks unless read-only, offered to everyone. A kit service (`KitService`) is offered one group at a time: its groups and tools are read once when marcel-agent starts (and again at each message while it has not answered, and when a load finds a group's tools changed); the AI sees one line per group the member may have (`<service>/<group>: <description>`, in the service's order) and the tool marked to start loaded; it loads a group with the model library's own deferred capabilities (`load_capability`), and each group's tools are called at the group's own address (`/mcp/<group>`). Above 15 groups only names, with a `find_groups` tool. A service that does not answer is said to be unavailable in the answer to the load or call. marcel-conn, which has no groups, is still found by the library's tool search. One service today; several would each be one `KitService` in `main.py`. Also relays the app's connection screens to a kit service (`KitService.screens`), as plain web requests, never as tools. | built; proven against a real marcel-conn and a real kit service by tests |
| `marcel_agent/notes.py` | The signed note for a kit service: a standard JWT signed with Ed25519, naming the member, their role and the service, valid one minute. The key is made at the first start and kept in the data folder (`caller-key.pem`, owner-only); its public half is published at `/.well-known/jwks.json`. | built |
| `marcel_agent/errors.py` | What the app is told in words the member reads: a failed turn as one plain sentence and a code; a question in its tool's own words (the AG-UI interrupt's `message`, with the button in its `metadata`). | built |
| `marcel_agent/files.py` | Each member's own folder (`members/<member id>/` in the data folder, with `inbox/`, `work/`, `outputs/`) and the AI's file tools on it: read, list, find, search everywhere in it; write, edit and make folders in `work/` and `outputs/` only. The folder is picked by who the turn runs for. The tools are the model library's own; they start no program on the server and none of them deletes. | built |
| `marcel_agent/main.py` | Puts the pieces together from settings. | built |
| `marcel_agent/config.py` | Settings from `MARCEL_*` environment variables. | built |
| `marcel_agent/backup.py` | A command that copies the data folder (databases, family file, signing key, members' files) into a dated folder and keeps the newest 14. Run nightly on the server. | built |

#### The app's connection screens

The app builds every connection screen from what the family's connection service says
(experience.md). marcel-agent passes the three requests on; it decides nothing about them.

| The app asks marcel-agent | marcel-agent asks the service | What the app gets |
|---|---|---|
| `GET /connections` | `GET <origin>/connections` | the service's answer |
| `POST /connections/<id>/sign-in`, body `{"values": {...}}` | `POST <origin>/connections/<id>/sign-in`, same body | the service's answer |
| `POST /connections/<id>/switch-off`, body `{"forget": true}` | `POST <origin>/connections/<id>/switch-off`, same body | the service's answer |

- **Who is asking.** The member's app token, checked like `/conversation`: without a valid one,
  401 and nothing is sent. The service gets a new signed note for that member and their role,
  never the app token.
- **Where.** `<origin>` is the scheme, host and port of `MARCEL_CONNECTIONS_URL`: for
  `http://family-kit:7430/mcp` it is `http://family-kit:7430`. The kit serves `/mcp` and
  `/connections` from the same place. A service behind a path prefix would not be found.
- **Passed on unchanged.** Bodies and answers, byte for byte, with the status, when the status is
  one the kit promises: 200, 400, 403, 404, 422.
- **Refused before sending.** An `<id>` the kit could never give a connection (lowercase letters,
  digits and `_`, starting with a letter, at most 32 characters): 404 `{"error": ...}`.
- **No kit service set up** (`MARCEL_CONNECTIONS_SERVICE` empty): the list is
  `{"connections": []}`; sign in and switch off answer 404 `{"error": ...}`.
- **The service does not answer** within 20 seconds, or cannot be reached: 503
  `{"error": "The connection service is not answering right now. ..."}`. Any other status from
  the service, its own 401 included: 503 with a sentence saying the answer could not be used. Both
  are logged, without the body.
- **Out of the model's sight.** These are plain web requests, not tools. Nothing of them goes into
  the conversation or memory.

What the tests prove today, through the same endpoint the app will use:

- A member gets a streamed answer. Someone without a valid token is refused.
- The conversation continues from one message to the next, past 50 turns, and across a restart.
- Each member has their own conversation; the app cannot pick or fork one.
- With a real marcel-conn started beside it: the member's own connections token arrives (a
  member whose token marcel-conn does not know gets nothing), a tool marked read-only runs
  without asking, and a tool that changes something pauses the turn.
- With the connection kit's example service started beside it (`tests/pair/test_with_a_kit_service.py`):
  a reading tool runs without asking; a writing tool pauses the turn and the app receives its
  declared question, blanks filled and an unfilled optional part left out, with its button;
  a group for the owner is not offered to a member and is to the owner; the service sees the
  member marcel-agent's signed note names; a note signed for another service's name is refused;
  the note never appears in anything the model is sent. Before any load the model sees one line
  per group the member may have and only the tool marked to start loaded; loading a group adds
  exactly that group's tools; the call goes to the group's own address; what the model sees first
  is identical from one message to the next and needs no call to the service; a stopped service,
  or one down when marcel-agent starts, leaves Marcel answering with one plain sentence.
- The app's connection screens, against the same example service: the list shows each
  connection's state for the member asking; signing in to the vault with its test password
  turns it on, switching off turns it off, and no answer holds the password; a password the
  vault refuses gives 422 with the vault's reason; the service's own 400 and 404 pass through;
  a stopped service gives 503 with one plain sentence; nothing of a sign-in reaches the model.
  The service's "not connected" sentence reaches the model whole, as the tool's failed answer.
- A tool that needs approval pauses the turn instead of running. It runs once the member
  says yes and not when they say no. A yes for something Marcel never asked, a yes after a
  no, and one member's yes for another member's question are all refused.
- A connection cut in the middle of a reply does not lose the turn: Marcel finishes and saves
  it, and the app gets the whole reply when it asks again. A second message while Marcel is
  still answering is refused.
- The app can load the conversation so far: what was said, in order, with the time of each
  message, and without Marcel's instructions or its notes about the member.
- A turn that takes longer than its time limit (15 minutes unless set otherwise) is ended, and
  the app is told so.
- A member with no budget left is stopped before the model is called.
- One member's memory is stored apart from another's.
- Each member's file tools work in their own folder only, picked by who signed in. A path with
  `..`, an absolute path, a link inside the folder, or another member's id all fail to reach
  another member's files, for reading and for writing. `inbox/` can be read and not changed.
  Writing a file does not ask first. The file tools add nothing to what the model is told
  before each turn, and start no program on the server. A conversation carries on if the data
  folder is moved.

### marcel-conn, the connection service (in `src/conn/`; arrived as Harry on 2026-12-13)
The plan: it holds every connection and every sign-in, for every member. It never thinks: it
makes no model calls of its own. marcel-agent reaches it over MCP (the open standard for
giving an AI tools) and sends the member's own connections token with every turn, so
marcel-conn decides what that member may see and do.

**Built today:** the service for one person behind one token, with its connections, its
tools, its morning-page job and its alerts. Serving each member with their own token is not
built; see "What marcel-conn must grow" below.

It began as Harry, a separate project that serves one person. Its code is now in `src/conn`
(Python package `marcel_conn`, Docker service `marcel-conn`), with its own tests and its own,
lighter gates, and is grown into a service for the whole family there (ADR-011). Inside it
still goes by Harry: its settings start with `HARRY_` and its capabilities live in `.harry/`.

`docker compose up` starts it next to marcel-agent, together with a locked-down browser
container it reads one newspaper with. As it arrives it holds no credentials, its clock is
off, and marcel-agent does not use it yet: on the home server the agent still talks to the
older Harry, which stays until marcel-conn does everything it does. How it works inside is in
`docs/conn/`.

### The sandbox (planned)
Where Marcel runs code it writes: a sealed container with no network and no view of the home
server's files, one work folder per member. Anything outside goes through a connection.

## How they talk: open standards

| Between | Standard | Why |
|---|---|---|
| App and marcel-agent, the conversation | **AG-UI** over HTTPS with server-sent events | Streams text, tool steps and approval requests. Built into the model library. **(built)** |
| App and marcel-agent, cards | **A2UI** 1.0, carried inside AG-UI | Cards are described as data and drawn natively in SwiftUI from a fixed catalogue |
| marcel-agent and marcel-conn | **MCP** over HTTP | The agent needs no code per service |
| Signing in to a service | **OAuth**, in the iPhone's system sign-in sheet | Marcel and the app never see a password |
| Tracing what happened | **OpenTelemetry** | Any viewer works, and traces can stay at home |

## Who you are: family, members, tokens

- One home server is one family (ADR-001). Roles: owner, parent, member.
- Each app holds one **app token**. marcel-agent stores only its hash **(built)**.
- A phone gets its app token by **pairing (built)**: the owner adds the member with a command,
  which prints a link holding a one-time code, good for 24 hours. The app sends the code to
  `POST /pair` and gets the token back, once.
- For each member marcel-agent holds that member's **connections token** and passes it on. The model
  never sees either token.
- Each member's assistant has its own name and tone **(built)**, set today by the owner's
  command. "Marcel" stays the name of the app and of the home server (ADR-015, ADR-018).
- Planned for M2: joining with a one-time invite, creating your Marcel (picking the name, avatar and tone in the app),
  and parents managing members and limits by asking their own Marcel. Those management
  actions are ordinary tools, offered only to parents and the owner, and each asks first.

## Where things are kept

Everything lives in one data folder on the home server (a Docker volume):

- `family.json`: members, roles, limits, each member's assistant name and tone.
- `conversations.sqlite`: every member's conversation, in full. When a conversation grows
  large, Claude sees a summary of the older part; the full text stays here for search.
- `memory.sqlite`: each member's notes, in separate spaces.
- `members/<member id>/`: each member's own files, in `inbox/`, `work/` and `outputs/`.
  Readable by the service user only.

Back up this folder and Marcel is backed up. A backup command does that every night into a
folder on the same server (see `docs/running-on-a-home-server.md`). A copy on another machine
is not arranged yet.

## What marcel-conn must grow

marcel-conn today serves one person behind one token, and connections are set up by editing
files on the server. The owner decided on 2026-12-13 that it serves each user separately, and
that the owner's own Claude is one of those users, apart from Marcel (ADR-013). For that it
needs, smallest first:

1. **One token per member**, each tied to an identity.
2. **Connections built per member** at the time of a call, not once for the whole server.
3. **A small interface for the app, outside the AI's reach:** list my connections with their
   status, start a sign-in, finish it, disconnect.
4. **The tool list filtered per member.**
5. **"Owner only" as a property of a connection**, for the home-server files and Claude sessions.
6. **A read-only mark on tools that change nothing.** Marcel's asking rule depends on it:
   without the mark, Marcel asks before every call.
7. **Stored sign-ins encrypted.**

Decided by the owner on 2026-12-12:

- **One marcel-conn for the whole family**, not one per member (ADR-011).
- **Claude sessions are a connection** in marcel-conn, for the owner only, paid for with an
  API key (ADR-012). Harry's rule against calling the `claude` program becomes: never for its
  own thinking; allowed in this one connection.

## Signing in to a connection, step by step (planned, M3)

1. Marcel calls a tool; marcel-conn answers "this member has not connected their calendar".
2. Marcel shows a "connect" card.
3. The app asks marcel-agent, which asks marcel-conn to start a sign-in for this member, and
   marcel-conn returns a sign-in address.
4. The app opens that address in the iPhone's system sign-in sheet. The member signs in with
   the service itself.
5. The service sends the result to marcel-conn, which stores it for this member only.
6. The app tells Marcel "connected", and Marcel carries on with what it was doing.

## Limits and safety

- **Ask first** unless a tool is marked read-only (ADR-009) **(built)**. The file tools are the
  exception: working on files inside the member's own folder never asks, because no file leaves
  the folder. Sending a file out will ask (WS-3).
- **A daily spending limit per member** and a cap on any single turn **(built)**. The daily
  count is kept in memory only, so it starts again after a restart (story BE-4).
- **Approval is checked on the server.** The history is kept on the server, so an app cannot
  approve a call the model never made.
- **marcel-agent publishes no description of itself** and answers nothing without an app
  token, except `/health` and `/pair`, which needs a pairing code that has not been used **(built)**.
- **If Claude refuses or is down,** an older Claude model answers instead **(built, configurable)**.

## Known gaps

- **A restart of marcel-agent ends a turn that is still running, and forgets the latest
  turn.** What was already saved is kept; a reply cut off by the restart is lost (BE-7).
- **The app can load the newest 200 messages at most.** Going further back, searching and
  jumping to a date are not built (milestone M4).
- **Two layers of finding tools.** marcel-conn lists only the tools marked "always load" and
  keeps the rest behind its own `harry_find_tools`; marcel-agent then hides everything behind
  its own search. So most of marcel-conn's tools take Marcel two searches to reach. Simplify
  when marcel-conn becomes per-user (ADR-013).
- **If marcel-conn is down, Marcel cannot answer at all.** It should still chat and say that
  connections are unavailable (BE-5).
- **The file tools check paths; they are not a wall.** Each path is checked, links included,
  before the file is touched. A link swapped in between the check and the use is not caught.
  The wall around a member's files comes with the sandbox (WS-2).
- **Big tool results do not become files yet.** A long result still goes to the model whole.
- **Two refused file paths in a row end the turn.** The model library allows one retry per tool
  by default, so a model that asks for a forbidden path twice in a row ends the turn with
  "failed".
- **One phone per member.** Pairing a new one cuts the old one off.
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
