# `.harry/` — what Harry can do

> A **connector** is somewhere Harry can reach.
> A **tool** is something Claude can ask for.
> A **job** is something Harry does on its own.

Decided in
[ADR-260912-399f07](https://github.com/shbunder/harry/blob/main/project/decisions/ADR-260912-399f07-capabilities-are-folders-under-harry-connectors-tools-and-jo.md).
Laid out like `.claude/skills/`, so if you have used Claude Code you already read this.

```
.harry/
├── connectors/<name>/CONNECTOR.md   + .env, .env.local, and the code that reaches it
├── tools/<name>/TOOL.md             + the function it calls
└── jobs/<name>/JOB.md               + the scripts it runs
```

**A capability carries its own settings.** `.env` beside the declaration is committed and
**generated** — `make env-template` writes it from the `config:` block, so the description
beside each key cannot drift from the schema. `.env.local` beside it is yours and is
gitignored. You never edit `.env`.

**Keys are bare.** `APP_PASSWORD`, not `HARRY_ICLOUD_APP_PASSWORD` — the folder is the
namespace, so two connectors cannot collide. The prefixed spelling survives as the
*environment override*, which is how a container injects one; the generated file names it
beside every key.

Each of those is one **implementation** of a capability. Core defines the kinds; a fourth
kind is a core change, deliberately, because a kind is a contract.

## The two rules that make this work

**Frontmatter is what Harry does.** Machine-readable and executed: the trigger, the
schedule, the deadline, the connectors required.

**The body is what Claude is told.** Harry stores it and serves it verbatim. It never
parses it, templates it, or branches on it — that would be reasoning, and Harry does not
reason. A job with no mind in the loop has a body that is documentation and nothing serves
it; `trigger:` and `runner:` say which kind it is.

Everything here is validated by `scripts/check_capabilities.py`, which `make lint` runs. A
malformed header fails at the gate rather than at 06:30.

## The code beside it

One file, named after the kind — `connector.py`, `tool.py`, `job.py` — with one function:

```python
from marcel_conn.sdk import Context, Registry


def register(registry: Registry, context: Context) -> None:
    registry.connector(Forecast(context.config['place']))
```

`registry` has three methods, `connector()`, `tool()` and `job()`, and **none of them takes
a name**: the name, the description and the annotations are in the declaration Harry has
already read. Each returns what you passed, so `@registry.tool` over the function works.

Two more give a connector a **role** beside its client: `alerts()` makes it somewhere Harry
reports a fault, and `runner()` makes it something that can run a job's brief in a Claude
session. See [docs/capabilities.md](../docs/capabilities.md).

`context` carries `name`, `kind`, `folder`, `declaration`, `body`, `config`,
`config_for(principal)`, `log` — and `connectors`, which is what your `requires:` and
`optional:` named, as
the objects those connectors registered. **That is how you use another capability: you
declare it and it is handed to you.** You never import one.

**Only `marcel_conn.sdk` may be imported.** Reaching for `marcel_conn.scheduler`, `marcel_conn.store`,
`marcel_conn.mcp`, `marcel_conn.main` — or bare `marcel_conn` — is refused before your module runs. Files
beside the entry module are read by that check too, and relative imports between them are
fine: a capability is a folder, and the client usually lives in a second file.

**A folder with no Python is a whole capability.** That is how a job with a brief is one
markdown file.

Every capability loads inside its own try/except, so a half-written one is logged, skipped,
and listed in `/health` with the reason. The rest come up. See
[docs/capabilities.md](../docs/capabilities.md).

## A job

`.harry/jobs/morning-page/JOB.md`, shortened:

```markdown
---
name: morning-page
description: Build The Bundervoet Daily and put it on the tablet before 07:00
trigger: schedule               # schedule | claude
schedule: "30 6 * * *"          # Harry fires it at 06:30
timezone: Europe/Brussels
runner: claude-code             # …by handing this body to the claude-code connector
model: opus                     # optional — the model the runner starts
deadline: "07:00"               # the watchdog alerts if it has not finished by then
requires: []
enabled: true
---

You are the editor of a one-person newspaper. Call `digest_list_candidates(limit=60)`, read
every headline, and choose the six that matter most to this reader. …

When the page is on the tablet, call `harry_mark_done("morning-page")`.
```

**`runner:` names a connector that can start a Claude session.** At the schedule, Harry's
scheduler hands the body to it, word for word, and the session does the choosing through
Harry's tools. There is no `job.py`; a job with both is refused. `claude-code` is the runner
today: it runs the Claude Code CLI on the host, with Harry's MCP server and nothing else.
Harry supplies the text, the tools and the clock; the session supplies the judgement. That
boundary is
[ADR-260927-de674b](https://github.com/shbunder/harry/blob/main/project/decisions/ADR-260927-de674b-harry-may-start-a-claude-code-session-to-run-a-job-s-brief-a.md).

**`model:`** is passed to the runner as the model to start, like `opus` or `sonnet`. Leave it
out and the runner uses its own default. It only means something beside a `runner:`.

**The brief ends by asking for `harry_mark_done`, and the job has a `deadline:`.** A session
that exits cleanly has only said it ended. The call is what says the work was done, and the
watchdog reports a job that did not get it by the deadline. `make lint` refuses a runner job
missing either.

**`trigger: claude`** is the other way to run a brief: Harry does not fire it. Something
outside Harry does — a Claude scheduled task, a chat — and asks Harry for the brief. It
takes a `deadline:`, read in its `timezone:` or Harry's, and never a `schedule:` or a
`runner:`. Its brief ends the same way.

**Every job with a brief is published as an MCP prompt** named for the job — a runner job and
a `trigger: claude` job alike. A client with a prompt picker shows it for free, so the
morning page can be run by hand from Claude Desktop with the same brief the 06:30 session
gets. That is what prompts are for in the protocol, so Harry does not build a second
mechanism for it.

A heuristic job looks like this instead — `trigger: schedule` with a `job.py` beside it and
no `runner:`, and nothing reads the body:

```markdown
---
name: refresh-feeds
description: Re-fetch every configured feed, so the morning ask is instant
trigger: schedule
schedule: "0 5 * * *"
timezone: Europe/Brussels
requires: [news]
enabled: true
---

Runs an hour before the page is built. Failures are not alerted on their own — a stale
cache shows up as a feed marked unavailable on the page, which is already reported.
```

## A tool

`.harry/tools/digest_list_candidates/TOOL.md`

```markdown
---
name: digest_list_candidates          # <namespace>_<verb>, underscores only
namespace: digest
description: Today's weather, agenda and headlines, as a menu to choose from
requires: [news, icloud]
always_load: true                     # the exception — most tools defer
annotations:
  readOnlyHint: true                  # required: it is how a client knows what to gate
  idempotentHint: true
enabled: true
---

Returns everything today could contain: the weather, the day's agenda, and up to 40
headlines with their summaries and ids. Nothing is chosen for you — pick the six to eight
that matter and pass their ids to `digest_build`. Reach for this first, every morning.
```

**The body is the MCP description** — the text Claude reads to decide whether to call this
tool. Small refinements to it move selection accuracy more than almost anything else you
can change, which makes it the highest-leverage prose in the repo.

**The input schema is not declared.** It comes from the typed Python signature, the way
FastMCP already does it. Declaring it here too would be a second copy of what the code
knows, and the two would drift.

Why `digest_list_candidates` and `digest_build` are two tools rather than one with a mode
argument — and the rule for when to merge instead —
is [.claude/rules/tool-design.md](../.claude/rules/tool-design.md).

## A connector

`.harry/connectors/tijd/CONNECTOR.md`

```markdown
---
name: tijd
description: De Tijd's articles, read the way a subscriber reads them — in a logged-in browser
provides: []                    # nobody asks for "log in to De Tijd"; news_article returns the text
expires: session                # never | manual | session
enabled: true
config:
  email:
    description: The email address the De Tijd subscription signs in with.
    required: true
    secret: true
  password:
    description: That account's De Tijd password.
    required: true
    secret: true
  session_dir:
    description: Where the logged-in session is saved. On the data volume and nowhere else.
    default: /data/tijd
---

De Tijd's articles, in full … **Harry logs in by itself** whenever the saved session has
lapsed …

## When it goes wrong

| What reaches Slack | What happened | What to do |
…
```

The renewal procedure lives here, beside the code it is about, rather than in a
documentation page somebody has to remember exists. `expires:` is what tells Harry to watch
the credential at all.

**`provides:` is where the choice to expose something is written down**, and `make lint`
checks it both ways: a name in the list must be a tool that exists, and a tool namespaced
after a connector must appear in that connector's list. A tool composed from several
connectors is namespaced after none of them and is nobody's to offer.

Precedence for one setting, highest first:

1. `HARRY_<NAME>_<KEY>` in the environment — a container injecting
2. `.env.local` in this folder — your machine
3. `.env` in this folder — committed, generated
4. the `default:` in the declaration

An empty value in a file means *unset*, not *empty* — otherwise the generated file, which
leaves every secret blank, would wipe out the defaults it was generated from.

## Adding one

```
/new-job <what it does>              # a markdown file, no Python needed
/new-tool <the verb Claude can ask for>
/new-connector <what it reaches>     # a folder, its credential, and its runbook
```
