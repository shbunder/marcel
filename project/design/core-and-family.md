# What every family gets, and what each family makes its own

Written 2026-12-13, revised the same day with the owner's answers (ADR-016). Nothing here is
built unless it says **(built)**.

## The idea in five lines

- **The core is the same in every home**: the AI, the conversation, memory, asking first, the
  family and its phones, each member's files and the code workspace. It lives in this
  repository and runs as marcel-agent.
- **Connections run in the family's own connection service**, a separate program built from
  the family's own repository, with whatever Python libraries the family needs.
- **This repository defines the kit for building that service**: how a tool is declared, what
  it must say about itself, how it learns who is calling, how sign-ins are kept, how it is
  tested and run. Like Rasa's action server, but with open standards: MCP between the two.
- **A library of ready connections ships with the kit.** A family switches on the ones it
  wants inside its own service, and writes its own next to them.
- **The kit's promise is versioned.** A family's service says which version it was built for;
  Marcel says plainly when it no longer speaks that version.

## The parts

| Part | What it is | Whose | Where |
|---|---|---|---|
| **marcel-agent** | The core: the AI, conversation, memory, asking first, family and pairing, each member's files, the code workspace, and finding and loading the tools of the connection services | Marcel's | This repository, `src/agent` |
| **The connection kit** | A Python package to build a connection service: tool declarations, groups, who may use what, the caller's identity, per-user sign-ins, checks on every answer, a test kit, a template | Marcel's | This repository, `src/kit` (grown from the older Harry's engine) |
| **The library** | Ready connections built with the kit: weather, news feeds, web search and fetch, calendars, mail, Slack, reMarkable, Plex and Overseerr, the owner's Claude | Marcel's; families may offer theirs | This repository, part of the kit |
| **The family's connection service** | A small program: the kit, the library connections the family switched on with its settings, and the family's own connections and jobs | The family's | The family's own private git repository, run as its own container on the home server |

A family runs one connection service, or more if it wants (one per hobby, say). marcel-agent
is told their addresses. Each member's sign-ins are kept by the service that needs them.

## What stays the same in every home

- **The AI and its fixed instructions** (ADR-002). A family changes what Marcel can reach, not
  how Marcel thinks.
- **Asking first** (ADR-009). marcel-agent decides whether a tool call waits for the member,
  from what the tool declares. A service cannot make a changing tool skip the question: a
  "writes" tool always carries its question (below), and marcel-agent asks.
- **Who may use what**: roles, children, owner-only, daily limits (ADR-014). marcel-agent
  tells the service who is calling; the service's kit refuses what that member may not have,
  and marcel-agent does not offer it in the first place.
- **Files and code**: each member's folder and the offline sandbox (see below).

## Open to Claude too: standard first

The owner wants the family's connections usable from Claude as well (claude.ai, Claude Desktop,
Claude Code), not only from Marcel. So the family's service is an ordinary MCP server first,
and Marcel's own needs are additions that other clients ignore.

- **Plain MCP over streamable HTTP**, which Claude's apps and Claude Code all speak.
- **The standard wherever it exists**: a tool's `title`; the read-only, destructive, idempotent
  and open-world hints; a typed answer (`outputSchema`, structured content); the address's
  `instructions`, saying what each connector there is for; big results and
  files as resource links; sign-in by the MCP authorization standard (OAuth 2.1).
- **Marcel's additions in `_meta`** under `marcel/`: the question and button for a writing
  tool, the group, the one-line summary, who may have it. Claude ignores them; Marcel needs them.
- **One service, one MCP address per group, and one for everything.** `…/mcp/media`,
  `…/mcp/calendar`, and `…/mcp`. In Claude a member adds only the groups they want, so Claude
  sees a small set of tools; Marcel loads groups one by one either way.
- **Who is calling, from Claude.** Claude Code and Claude Desktop send a personal token per
  member as a header (how the owner's Claude reaches Harry today). claude.ai's custom
  connectors need the full OAuth sign-in; that is a later step (KIT-7).
- **Asking first, from Claude.** Claude applies its own approval rules to the standard hints.
  Marcel uses the declared question. The same declaration serves both.

## The kit: how a connection is declared

Ideas taken from the tactical_euda project (an MCP gateway with labelled tools and step-by-step
loading), adapted for services that families build and release on their own.

**Two ways to declare a tool, and only two.** A tool either reads or writes:

```python
service = Service('our-family', kit=1)
media = service.group('media', 'Films and series: ask for one, see what is coming',
                      for_='everyone', main=True)

@media.reads(summary='I look up what films and series are on Plex or on their way')
def media_search(title: str) -> Found: ...

@media.writes(summary='I ask Overseerr for a film or series',
              asks='Request {title} for the family?', button='Request',
              may_stand=False)
def media_request(title: str, kind: Literal['film', 'series']) -> Requested: ...
```

- A **reads** tool runs without asking. A **writes** tool must carry the question the member
  sees, with `{argument}` blanks, and the words on the yes button. Leaving either out is an
  error when the service starts, so a changing tool can never slip through unasked.
- `may_stand` says whether "yes, and don't ask again" may be offered. Never for sending,
  deleting, paying or reaching outside the family.
- `summary` is one sentence for the member, in Marcel's voice, shown in the app's list of what
  Marcel can do. The function's own text is for the AI: when to use it, what to call next.
- Every tool says the shape of its answer (a typed result). The kit checks each answer against
  that shape before it leaves, and names only the place that is wrong, never the value.

**Groups.** Tools belong to a group, at most ten per group. A group has a one-line description
the AI sees before it is loaded, says who may have it (`everyone`, `adults`, `owner`,
`children-with-permission`), and may be the service's `main` group or an `opt_in` one (a
member switches it on: personal data, money). The AI sees one line per group and loads a
group when it needs it. At most one reading tool per service is offered from the start.

**What travels in MCP.** Ordinary MCP tools, with the standard read-only hint, and the rest in
the tool's `_meta` under a `marcel/` prefix: `summary`, `group`, `startsLoaded`, `asks`,
`button`, `mayStand`, `for`. The service's own description (in MCP's `experimental` capability, under `marcel/kit`,
which reaches clients of the old and the new protocol alike) carries `marcel/kit` (the version of this promise), its groups with their descriptions, and
its sign-ins. marcel-agent reads all of it cautiously: anything missing or oddly written counts
as "changes something, asks first".

**Answers that suit the AI.** The kit's guide, and checks where they can be checked: a search
returns enough to choose, and a second tool opens one; lists sit under a named key; a long
list ends with a `more` handle; a big result is a file (see below); an error says, in a
sentence, whether anything happened and whether trying again helps.

## Who is calling, and their sign-ins

- marcel-agent gives each service a short-lived signed note for every call: which member,
  their role, child or not. The service checks the signature; nothing else lets a call in.
  No shared password between marcel-agent and a service.
- A connection declares the sign-in it needs: `none`, `form` (fields such as a username and an
  app password, which the app shows and sends past the AI) or `oauth` (the phone's sign-in
  sheet). Settings are marked per member or per family.
- The kit keeps each member's sign-ins in the service's own data, encrypted, and hands a tool
  the calling member's. One member's sign-in is never used for another.
- The owner's own Claude is a user too (ADR-013), with its own note.

### What the app's connection screens need from the kit (for KIT-4)

From the app design session's wireframes of 2026-12-13 (not yet reviewed by the owner):

- Per connection: a name, one line of what it is for, its group's audience, and its state:
  on, can be switched on, needs you (a sign-in that stopped), or only for the owner.
- What Marcel will be able to do, in plain words, split into what it sees without asking and
  what it changes after asking. The kit has this already: the `summary` of each reading and
  each writing tool. A member may switch on the reading part and leave the writing part off.
- The sign-in kind and, for a form, its fields with a short help line and a "how do I make
  one" link. The form goes from the app to marcel-agent to the service, past the AI.
- A refused sign-in comes back with a reason the app can show ("iCloud did not accept that
  password"); a sign-in that stopped later with the date and, if known, why.
- Switching off removes the sign-in, and can also forget what Marcel learned from it.
- For a child (ADR-014): on, ask a parent first (with the request's state), and not for
  children (shown, greyed, with the reason).

## How marcel-agent finds and loads tools

- At start, and every so often, marcel-agent asks each service for its tools and keeps a copy.
  A service that is down keeps its last copy; the member is told that part is unavailable.
- The AI's first view is one line per group the member may have, plus the few tools marked to
  start loaded. Above about fifteen groups, only names, and a tool to search them.
- When the AI loads a group, marcel-agent opens the service on first use and offers that
  group's tools. The question and button for a writing tool come from the copy, so the app
  can show them as a card.
- What marcel-agent sends to Claude stays the same from turn to turn (one line per group, in a
  fixed order), so the prompt cache holds.

## Files and the code workspace (core)

The same in every home, as the research of 2026-12-12 recommends
(`project/research/sandbox-files-connectors-research.md`):

- Each member has a folder: `inbox/` (what arrived; read-only to code), `work/` and `outputs/`.
- The AI has file tools on that folder only, chosen by sign-in. **(being built: WS-1)**
- Python runs in an offline sandbox, one per member, that member's folder only.
- **Connections and files meet only through marcel-agent.** A tool that produces a file returns
  it; marcel-agent puts it in the member's `inbox/`. To send a file out, the AI names a path;
  marcel-agent passes the bytes to the tool, after asking. A connection service never sees a
  member's folder, and the sandbox never sees a connection.

## The family's repository

```
our-family/                   the family's own private git repository
  service.py                  the service: which library connections are on, and the family's own
  connections/                the family's own connections, written with the kit
  jobs/                       the family's jobs (a morning page at 06:30)
  tests/                      the kit's checks run on every tool, plus the family's own tests
  pyproject.toml              the kit, the library, and any other libraries the family needs
  Dockerfile                  from the kit's template
  compose.yml                 joins Marcel's network on the home server
```

The kit's template makes this in one command. Its checks list the service's own tools and test
every rule above, so a new tool is checked without anyone writing a test for it.

## What moves where, from today

The older Harry is one service with every connection inside it, built once at start with one
person's sign-ins. Its engine becomes the kit; its connections become the library or the
owner's own.

| Today | Goes to |
|---|---|
| The loader, the MCP server, the scheduler, alerts, the import guard | The kit |
| weather, news, iCloud, Slack, reMarkable | The library |
| claude-code (runs the owner's Claude on the server) | The library, owner-only |
| tijd (one newspaper's login), the morning page and its tools | The owner's own repository |

## Steps, smallest first

1. **WS-1** Each member's folder and file tools in marcel-agent. **(being built)**
2. **KIT-1** The kit's tool declarations (`reads`, `writes`, groups, `_meta`, answer shapes) and
   its checks, on a tiny example service; marcel-agent reads the copy of a service's tools and
   asks first from the declared question.
3. **KIT-2** Who is calling: marcel-agent's signed note per call; the kit checks it.
4. **KIT-3** Groups and step-by-step loading in marcel-agent.
5. **KIT-4** Sign-ins per member in the kit (form first, OAuth later), and the app's form.
6. **KIT-5** The template and the guide: "Make your family's connection service".
   Includes a personal token per member, for Claude Code and Claude Desktop.
7. **KIT-6** The library rebuilt with the kit; the owner's own repository made from the
   template with the newspaper and the morning page; Harry switched off.
8. **WS-2, WS-3** The offline sandbox, and files in and out through connections.
9. **KIT-7** Sign-in by the MCP authorization standard (OAuth 2.1), so a member can add the
   family's service to claude.ai as a custom connector.

## Open points

1. **Folders or code.** Harry declared a connection in a Markdown file beside its Python;
   the kit proposed here declares it in Python (`@group.reads(...)`). One place is easier to
   keep right, and the tactical_euda project shows it works. The library would be rewritten
   once. Recommended: Python.
2. **The library's place.** Part of the kit package (one install), or a package of its own
   (released separately). Recommended: part of the kit until it grows.
