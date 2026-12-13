# What every family gets, and what each family makes its own

Written 2026-12-13. A proposal: the owner decides (ADR-016). Nothing here is built unless it
says **(built)**.

## The idea in five lines

- Marcel is two things. **The core** is the same in every home. **The connections** are what
  makes it one family's Marcel.
- The core is the AI, the conversation, memory, the asking-first rules, the family and its
  phones, the member's files and the code workspace, and the engine that runs connections.
- A connection is a folder: a short description and a small Python file. Marcel ships a
  library of ready ones. A family switches on the ones it wants, and writes its own.
- A family's own folder lives outside Marcel's code, in its own place. Updating Marcel never
  touches it, and it never needs Marcel's code changed.
- Between the two sits one small, written promise: what a connection may use, and what it
  must say about itself. That promise changes rarely, and never without warning.

## Three layers

| Layer | What is in it | Who changes it | Where it lives |
|---|---|---|---|
| **The core** | marcel-agent (the AI, conversation, memory, asking first, family and pairing, files and code workspace) and marcel-conn's engine (finding and loading connections, serving their tools, sign-ins per user, the clock for jobs, alerts) | Marcel's developers | This repository |
| **The library** | Connections any family could use: weather, news feeds, web search and fetch, calendars (iCloud, Google), mail, Slack, reMarkable, Plex and Overseerr | Marcel's developers; families may offer theirs | This repository, `src/conn/library/` |
| **The family's own** | Which library connections are on and their settings; connections written for this family alone (a newspaper login, a school portal); a family's own versions of library ones; jobs such as a morning page | The family's owner | A folder on the home server, best kept in the family's own private git repository |

Each member's sign-ins are none of these. They are data, kept per user in marcel-conn's data
volume, and backed up with the rest of Marcel's data.

## What stays the same in every home, and why

The core is everything where a mistake hurts the whole family, or where one design is
plainly right. A family should not have to think about it, and should not be able to break it.

- **The AI and its fixed instructions.** One agent; the text it is given never changes per
  family (ADR-002, and the prompt cache depends on it).
- **Asking first.** A tool that changes something waits for the member, unless it is marked
  read-only (ADR-009). A family's connection cannot switch this off; it can only mark a tool
  read-only, and a test checks the mark is there.
- **Who may use what.** Roles, children, owner-only connections, daily limits (ADR-014).
- **Files and code.** Each member's folder, and the offline sandbox that runs Python in it
  (see below). The same for every family, because its safety rules are the point.
- **The engine.** How connections are found, loaded, checked, served and given their sign-ins.

## What a family makes its own

- **Switching on.** A library connection is off until the family's folder switches it on and
  gives it its settings (a place for the weather, the feeds for the news).
- **Writing one.** A folder in the family's folder, made from a template. It may use only the
  connection kit (below). Everything else is refused when it loads.
- **Replacing one.** A family's folder may hold a connection with the same name as a library
  one; the family's wins. This is how a family fixes or changes a library connection without
  waiting for a new Marcel. **(built in marcel-conn: later folders win on name)**
- **Jobs.** A job runs on a schedule (a morning page at 06:30). It belongs to one member, and
  runs as that member: with their sign-ins and their limits.

What a family cannot change: the AI's instructions, the asking-first rule, the roles, the
files and code rules, and anything in the core's code. If a family needs one of those changed,
that is a change to Marcel for everyone.

## The promise between them: the connection kit

A connection depends on two things, and on nothing else:

1. **What it may import** — `marcel_conn.sdk`, and the Python libraries Marcel ships with.
   Reaching past the kit is refused when the connection loads. **(built)**
2. **What it must say about itself** — the description at the top of its `CONNECTOR.md`,
   `TOOL.md` or `JOB.md`. **(built, in part)** Today it says: its name, what it provides, its
   settings and which of them are secrets, whether its sign-in expires, and for each tool
   whether it is read-only. The proposal adds:
   - `kit: 1` — which version of the promise it was written for. A connection written for a
     version Marcel no longer offers is skipped, and the reason is said plainly.
   - `for:` — who may have it: `everyone`, `adults`, `owner`, or `children-with-permission`
     (ADR-014). Missing means `adults`.
   - for each setting, `per: user` or `per: family`. A calendar password is per user; the
     feeds of a newspaper are per family. This is what lets one connection serve every member
     with their own sign-in (ADR-013).
   - `sign-in:` — how a member connects it: `none`, `form` (fields typed into the app), or
     later `oauth`. The app draws the form from the declared fields; the AI never sees them.

**How the promise is kept:** the kit's version is written down; a breaking change means a new
version, the old one keeps working for at least one release, and the load report says which
connections still use the old one. A family's connections come with their own tests, which a
test kit lets them write without a running Marcel.

## Sign-ins per user

Today marcel-conn serves one person: each connection is built once, at start, with one set of
sign-ins. The proposal (the steps of ADR-013):

- marcel-conn knows its users by token: each family member's Marcel, and the owner's own
  Claude as a user of its own.
- A tool is told who is calling. A connection is built for that user when first needed, from
  that user's settings, and kept for a while. One user's connection is never handed to another.
- Settings marked `per: user` come from that user's sign-ins; `per: family` from the family's
  folder. A secret is never in the family's folder.
- A member sees only the tools of connections they have connected and may have.

## Files and the code workspace (core)

The same in every home, as the research of 2026-12-12 recommends
(`project/research/sandbox-files-connectors-research.md`):

- **Each member has a folder** with `inbox/` (what arrived; read-only to code), `work/` and
  `outputs/` (what may leave, after asking).
- **marcel-agent gives the AI file tools** on that folder only, chosen by sign-in. Big tool
  results become files; the AI sees a preview.
- **Python runs in a sandbox**, one per member: no network, that member's folder only, limits
  on time and memory, a fresh process per run. marcel-agent sends it code and gets results;
  it starts no process itself.
- **Connections and files meet only through marcel-agent.** A connection that produces a file
  (a downloaded page, a mail attachment) returns it; marcel-agent puts it in the member's
  `inbox/`. To send a file out, the AI names a path; marcel-agent passes the bytes and asks
  the member first. marcel-conn never sees a member's folder; the sandbox never sees a
  connection.

This is why the workspace is core and not a connection: its rules are what keep a family's
files safe, whatever connections a family adds.

## The folders, on the server

```
marcel/                       this repository, updated with git pull
  src/agent/                  core
  src/conn/marcel_conn/       core: the engine and the connection kit
  src/conn/library/           the library of connections
~/marcel-family/              the family's own, best kept as a private git repository
  family.toml                 which library connections are on, and their family settings
  connections/<name>/         the family's own connections, and replacements of library ones
  jobs/<name>/                the family's jobs
  tests/                      tests of the family's own connections
docker volumes                data: conversations, memory, sign-ins per user, members' files
```

`docker compose` mounts `~/marcel-family` into marcel-conn, read-only. Starting Marcel on a
folder with a connection that does not load says which one and why, and everything else runs.

## What moves where, from today

Today all of marcel-conn's connections sit in `src/conn/.harry/`, the owner's own among them.
Proposed:

| Today | Goes to |
|---|---|
| weather, news, icloud, slack, remarkable | the library |
| tijd (one newspaper's login) | the owner's family folder |
| claude-code (runs the owner's Claude on the server) | the library, owner-only |
| morning-page job, digest tools | the owner's family folder (the morning page is the owner's) |

## Steps, smallest first

Each is a story for the board once the owner agrees.

1. **EXT-1** A family folder outside the repository, mounted into marcel-conn, and the split of
   today's connections into library and the owner's folder. Nothing else changes.
2. **EXT-2** The description gains `kit:`, `for:`, `per:` and `sign-in:`, checked when loading.
3. **EXT-3** Sign-ins per user and a token per user in marcel-conn (ADR-013 steps 1 to 3).
4. **EXT-4** A template and a test kit for a family's own connection, and a page for owners:
   "Make a connection for your family".
5. **WS-1** The member's folder and file tools in marcel-agent.
6. **WS-2** The offline sandbox per member, with the document libraries.
7. **WS-3** Files in and out through connections, with the asking card.

## Open points for the owner

1. **Where the owner's own folder lives.** A private git repository of its own is the
   recommendation; the alternative is a folder on the server that is only backed up.
2. **The library's bar.** Library connections get the core's tests and gates; a family's own
   get only what the family wants. Agreed?
3. **Python libraries for connections.** A family connection may only use libraries Marcel's
   image ships. Adding one means a request to Marcel, not a change in the family folder. The
   alternative (a family adds its own) makes updates fragile.
