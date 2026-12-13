# Talking to Harry from Claude

Harry serves the Model Context Protocol — the way Claude calls an outside service — at
`/mcp`, behind a bearer token. Everything a capability registered is published there; core
knows the name of none of it.

## Registering it

```bash
claude mcp add --transport http harry http://localhost:7430/mcp \
  --header "Authorization: Bearer $(grep '^HARRY_API_TOKEN=' .env.local | cut -d= -f2)"
claude mcp list
```

Off the machine, Harry is reached through its own Cloudflare tunnel — see
[Reaching it from outside the house](#reaching-it-from-outside-the-house). Not through
`HARRY_PUBLIC_URL`: nothing reads that setting.

**A `.mcp.json` file is not a shortcut past that.** (Harry's repository had one; it did not
come along.) Such a file expands `${HARRY_API_TOKEN}` from the **shell environment** — and
nothing here exports `.env.local`, by design: `config.py` is the only reader, which is what
keeps its precedence true. So a session started that way sends no real token and gets a 401,
correctly. Either export the real token in your shell before starting the session, or use
the `claude mcp add` recipe above, which reads the file.

Port 7430 is also where `make probe` serves. If `/health` there returns 404, what is
answering is the probe and not Harry.

**The morning page's session needs none of this.** The `claude-code` connector starts it on
the NUC and gives it Harry's address and token on its own command line:
`http://localhost:7430/mcp`, with `HARRY_API_TOKEN` read from Harry's settings. That session
never goes through the tunnel or the claude.ai connector. See [jobs.md](jobs.md#a-job-harry-runs-through-a-runner).

## Settings

| Key | Default | What it does |
|---|---|---|
| `HARRY_API_TOKEN` | empty | The bearer token. **Empty authorises nobody, including you** — an unconfigured Harry behind the tunnel would otherwise serve the internet. Generate one with `openssl rand -hex 32` and put it in `.env.local` |
| `HARRY_PORT` | `7430` | Where Harry listens |
| `HARRY_PUBLIC_URL` | empty | **Read by nothing.** It was meant to hold the tunnel hostname; the address a remote client uses lives in its own MCP configuration instead. Setting it changes nothing |

## Reaching it from outside the house

**Harry is reachable at `https://conn.example.org/mcp`**, through its own Cloudflare
tunnel, behind the same bearer token as on localhost. Strangers get 401 — measured with no
token and with a wrong one. `/mcp` and `/mcp/` are both answered directly.

### From claude.ai and Claude Desktop

Add it as a **custom connector**: the URL above, and a request header named `authorization`
with the value `Bearer <token>` — the word, one space, then `HARRY_API_TOKEN` from the NUC's
`.env.local`. The connector sends that header from Anthropic's servers, so it works whether
or not your own computer is on.

**The morning page does not come from a claude.ai routine.** A routine's scheduled run
holds only the routine's own connectors, and at 06:30 it reported the Harry connector as not
connected, every morning. Nothing in this repository can change that. Harry's own scheduler
starts the morning page's session on the NUC instead. If a routine for the morning page
still exists on your account, switch it off — see
[operating.md](operating.md#running-a-brief-through-claude-code).

**If it says "Couldn't reach harry"**, Harry's own log says why faster than the message does:

```bash
docker logs --since 10m harry 2>&1 | grep -E '"(POST|GET) /(mcp|\.well-known)'
```

A `401` on `/mcp` followed by `GET /.well-known/oauth-…` 404s means the header was missing
or wrong, and the connector went looking for OAuth that Harry does not have. Harry parses
`bearer ` case-insensitively but takes everything after that one space as the token,
**without trimming** — a trailing space or a newline from the copy is a wrong token.

**Rotating the token** is three steps, in one sitting, because the token lives in two
places: the NUC's `.env.local`, and the claude.ai connector's `authorization` header. The
morning page's session holds no copy of its own — Harry hands it the current one at every
run.

1. `openssl rand -hex 32`, and put it in `.env.local` as `HARRY_API_TOKEN`.
2. `make deploy` or restart the stack, so Harry reads it. From here the connector is refused.
3. Paste `Bearer <the new token>` into the connector's header on claude.ai. Re-run the
   `claude mcp add` recipe above on any machine that registered Harry with it.

Stop after step 2 and the morning page still arrives, but every claude.ai and Claude Desktop
chat gets 401 from Harry. `make probe ARGS="call --ping --url https://conn.example.org/mcp"`
from the NUC shows the new token's fingerprint and whether Harry accepts it.

**`/health` is public too.** It shows which capabilities loaded, which were skipped and why,
and the job deadlines — never a setting's value — but it is readable by anyone with the
hostname.

It is a **second** tunnel on the account marcel's already uses, and it deliberately runs the
same way marcel's does: `--url` on the command line and **no config file**. `cloudflared`
searches `~/.cloudflared/`, `~/.cloudflare-warp/`, `~/cloudflare-warp/`, `/etc/cloudflared/`
and `/usr/local/etc/cloudflared/` for `config.yml` or `config.yaml`, marcel's process would
read one on its next start, and `cloudflared` refuses `--url` alongside ingress rules — so a
config file for Harry's tunnel would break marcel's the next time it restarted. **Never put
one in any of those directories.**

How it was made, once, on the NUC:

```bash
cloudflared tunnel create harry                               # writes ~/.cloudflared/<id>.json, mode 400
cloudflared tunnel route dns harry conn.example.org       # adds a proxied CNAME to the zone
```

What runs it, as a systemd service so it comes back after a reboot with nobody logged in:

```bash
sudo install -m 644 deploy/cloudflared-harry.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cloudflared-harry
systemctl status cloudflared-harry --no-pager      # active (running), and the tunnel's four connections
```

The unit is [`deploy/cloudflared-harry.service`](../deploy/cloudflared-harry.service) in this
repository, so the file on the NUC has a reviewable source. It runs
`cloudflared tunnel --no-autoupdate run --url http://localhost:7430 harry` as `shbunder`,
because the tunnel's credentials live in that user's `~/.cloudflared` and root would find
nothing there. `--no-autoupdate` is deliberate: `cloudflared` otherwise replaces its own
binary and restarts on its own schedule, which is an unannounced outage of the route
claude.ai and Claude Desktop reach Harry by, on a day nobody chose.

**The port appears twice** — here and in `docker-compose.yml` — so a test in the gate reads
both and fails if they drift. A tunnel pointing at a port Harry no longer publishes answers
502 for a hostname nothing local checks, and the first sign would be a chat that cannot
reach Harry.

Checking it from the NUC with the real token, which `make probe` reads from `.env.local` and
shows only as a fingerprint:

```bash
make probe ARGS="call --ping --url https://conn.example.org/mcp/"
# connected — tools: digest_build, digest_list_candidates, harry_find_tools, harry_mark_done
```

That line is the pass. The `ping` that follows fails, because `ping` is the probe's tool and
not Harry's.

With nothing running behind it, the hostname answers **530** — Cloudflare's "no origin".

**Deleting it** is three steps, in this order. `tunnel delete` refuses a tunnel that still has
connections, and `cloudflared` has no command that removes a DNS route it created:

1. Stop what runs `cloudflared tunnel run … harry`.
2. `cloudflared tunnel delete harry`
3. Remove the `harry` CNAME from the `example.org` zone in the Cloudflare dashboard.

**Checking marcel is unaffected**, before and after anything here:

```bash
systemctl show cloudflared-marcel -p ActiveEnterTimestamp -p MainPID    # unchanged
curl -s -o /dev/null -w '%{http_code}\n' https://example.org/health    # 200, through its own tunnel
```

## What gets published

**A tool** — one folder under `.harry/tools/`, one verb, one function:

| Part of the tool | Comes from |
|---|---|
| Name | The folder, which the declaration must agree with |
| Description | The `TOOL.md` **body**, verbatim |
| Annotations | The `annotations:` block — `readOnlyHint` and the rest |
| Input schema | The typed Python signature, and nowhere else |

The description is the part that matters. It is what Claude reads to decide whether to call
this tool, and small changes to it move selection accuracy more than almost anything else
you can edit. Harry serves it exactly as written — it never summarises, templates or
re-words it.

**A job's brief** — every job with a brief becomes an MCP prompt named for the job,
rendered verbatim, and appears in any client's prompt picker for nothing. Two kinds of job
have one: a job Harry runs through a `runner:`, like `morning-page`, and a job fired from
outside with `trigger: claude`. So the morning page can also be run by hand from a chat, with
the same brief the 06:30 session gets. A Python job's body is documentation; nothing serves
it.

**A prompt only reaches a client that has a picker** — Claude Desktop and Claude Code show
them as slash-commands. **claude.ai does not.** Measured on 2026-09-18: asked to open the
`morning-page` prompt, a claude.ai chat on this connector answered "in this chat I can only
call Harry's tools — MCP prompts like morning-page aren't something I can fetch", having
first searched `harry_find_tools` for `prompt`, `morning` and `page`. The connector's
settings page lists tool permissions and has no prompts section at all. From claude.ai, paste
the brief into the chat instead. On the NUC, `make job-run JOB=morning-page` runs it the way
the schedule does.

**Nothing that did not load.** A tool whose connector has no credential is skipped by the
loader and never reaches the roster. A tool that appeared anyway would be one Claude picks,
and the failure would read as a broken tool rather than a missing password. `/health` still
says what was skipped and why — see [capabilities.md](capabilities.md).

A tool folder with a `TOOL.md` and no `tool.py` is refused for the same reason: there is
nothing behind it to call.

## Most tools are not in the list

The tool list is sent to the model on **every** request, so a tool sitting in it unused is
rent, paid forever. Only tools declaring `always_load: true` start in the list. Everything
else is found on demand:

```
harry_find_tools("note")
→ { "found": [{"name": "notes_search", "description": "Find a note by a word in its title or its text"}],
    "note": "Added 1 tool(s) to your list. They stay there until Harry restarts." }
```

**The rule, in one sentence:** a tool matches when the query, lowercased, appears anywhere in
its name, its namespace or its body. Substring, case-insensitive, no stemming and no
ranking. Results come back in name order, capped at `limit` — 10 by default, 50 at most —
and a capped answer says to search more narrowly.

That is deliberately a rule and not a relevance score. A score is an opinion, and opinions
belong on Claude's side of the boundary.

Harry has two tools of its own and both are always in the list. The other is
`harry_mark_done`, which a job's brief asks you to call when the work is done — Harry has no
other way of knowing it happened, and without it the deadline watchdog reports a miss about
work you actually did. See [jobs.md](jobs.md).

`harry_find_tools` is always in the list too. Because those two are never deferred, every
tool under `.harry/` may defer — the list is never empty. A list with nothing in it is
rejected outright by the API, so the one tool that can never be deferred is not one anybody
can delete.

**A reveal is server-wide and lasts until Harry restarts.** Not per conversation: FastMCP
4.0.3 hands out a fresh session id on every request, on every transport, so there is nothing
to key a per-conversation list on. This is a disclosure change rather than a permission one
— everyone who can reach Harry is already allowed every tool — so what one person's search
costs everybody is a few hundred tokens of list, not access. Per-person permissions will
need a stable session, and this is the paragraph to come back to.

## When something goes wrong

| What happened | What the caller gets |
|---|---|
| No `Authorization` header | 401. Nothing is listed and nothing runs |
| A token that is not the configured one | 401. A wrong token is not a quieter version of the right one |
| `HARRY_API_TOKEN` unset | 401 for everybody, owner included |
| A tool raises | An error carrying the tool's name and the exception's own message. No traceback, no file path, no line number. Every other tool still works |

**Steering text is the tool's job.** `ValueError('no articles since 05:00, try
since=yesterday')` reaches Claude as exactly that sentence. The only thing that knows what to
try instead is the tool that failed, so Harry carries the sentence through and adds nothing.

**A tool that blocks** is not handled here. A client aborts a silent call at 300 seconds;
progress notifications reset that clock, and `scripts/mcp_probe.py` has the pattern
(`sleep_reporting` — 660 seconds, reporting every 30, returns). It belongs to the first tool
that blocks rather than to the transport.

**From claude.ai, the longest silent call measured is 90 seconds**: `digest_build` on
2026-09-19, sent at 08:38:16 and answered at 08:39:46. Through the tunnel from the NUC a
300-second silent call returned, so Cloudflare is not the limit below that. Whether claude.ai
waits longer than 90 seconds is not measured. A full day's `digest_build` took about a minute
and a half there, so a page built from a claude.ai chat has no margin known beyond that. The
morning page's own session calls Harry at localhost, where a 53-page build took 21 seconds
on the NUC.

**Nothing here reaches Slack.** A refused token and a failing tool are both answered inside
the call, to the caller. Alerting is its own feature.

### A chat that cannot reach Harry

Check in this order — cheapest first, and each one rules out the ones below it:

```bash
# 1. Is Harry up at all?
docker compose ps                      # marcel-conn and marcel-conn-browser, both healthy
curl -s localhost:7430/health | head   # what loaded, what was skipped, and why

# 2. Is the tunnel connected? Harry can be fine and unreachable from outside.
systemctl status cloudflared-harry --no-pager
curl -s -o /dev/null -w '%{http_code}\n' https://conn.example.org/mcp   # 401 is correct here
```

A **530** on that last line means the tunnel is down and the hostname has no origin; **401**
means it is up and Harry answered. Either way you have not proved the token works — only that
something is listening. Harry's own log says whether the chat's request arrived — the command
is under *If it says "Couldn't reach harry"* above.

A morning with no page is a different path: the tunnel and the connector play no part in it.
See [operating.md § When no page arrives at all](operating.md#when-no-page-arrives-at-all).

## A tool that knows who is asking

A tool function may declare a `principal` parameter:

```python
def register(registry: Registry, context: Context) -> None:
    @registry.tool
    def account_whoami(principal: Principal) -> dict:
        return {'id': principal.id, 'name': principal.name}
```

Harry fills it in from the bearer token the request carried, and **removes it from the
schema** so the caller never sees a field it could get wrong. A principal the caller could
pass would be a caller claiming to be somebody, which is worth nothing.

One token and one person today. The parameter exists so that a second is a token rather than
a change to every tool signature.

## Checking it from the outside

```bash
make probe ARGS="call --ping"     # can a client reach Harry at all
curl -s localhost:7430/health | jq # what loaded, and what did not
```

`make probe` answers reachability without needing any of Harry's own tools to work — see
[operating.md](operating.md).
