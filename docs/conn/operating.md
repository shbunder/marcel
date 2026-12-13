# Operating marcel-conn

marcel-conn is the connection service. It arrived as "Harry" (ADR-011), and inside it still
goes by that name: its settings start with `HARRY_`, its capabilities live in `.harry/`, and
its messages say "Harry". Read "Harry" on this page as "marcel-conn".

It runs in Docker next to marcel-agent. Inside its container it listens on port 7430. On the
server it is published on `127.0.0.1:7432` only. **marcel-agent does not use it yet**: until
the two are proven together (story CONN-1) the agent still talks to the older Harry. Run
these from the top of the repository:

```bash
docker compose up -d --build marcel-conn     # build and start it (and its browser container)
curl -s localhost:7432/health                # what loaded, what did not, and why
docker compose logs -f marcel-conn           # follow
docker compose stop marcel-conn marcel-conn-browser   # stop
```

Stopping leaves the `marcel-conn-data` volume alone: the store, the rendered pages and the
De Tijd session all survive it, and come back on the next start. Only
`docker compose down -v` deletes them.

It restarts itself. `restart: unless-stopped` brings the container back when the process
crashes, but **not** after you stopped it on purpose.

**Two things are different from the Harry it came from, on purpose, until the switch-over:**

- **The clock is off.** The Harry it replaces still runs on the owner's server and still
  builds the morning page. Two clocks would report misses for each other. Turn this one on
  with `MARCEL_CONN_SCHEDULER_ENABLED=true` in the top-level `.env`, on the day the old one
  is turned off.
- **The port on the server is 7432**, because the old one holds 7430. Change it with
  `MARCEL_CONN_HOST_PORT` in the top-level `.env`. Before the first start on a server that
  runs the old Harry, check nothing else holds 7432 (`ss -ltn | grep 7432`): Harry's own
  `make worktree` hands out 7431, 7432 and up.
- **It is published on the server itself only** (`127.0.0.1`). marcel-agent therefore cannot
  reach it through the server's address. When the agent is switched over to it (story
  CONN-1), it will reach it by name, at `http://marcel-conn:7430/mcp` (`MARCEL_CONNECTIONS_URL`).

**Not brought over from Harry:** named versions with `make deploy` and `make rollback`.
Updating is `git pull` and `docker compose up -d --build`, as for marcel-agent.

## What the NUC needs installed

Docker, and **Claude Code at `~/.local/bin/claude`** — the morning page runs through it. The
real stack mounts that file into the container, and `make up` refuses to start without it,
naming the path. See [Running a brief through Claude Code](#running-a-brief-through-claude-code).

**To run the gate on this machine**, three system libraries that WeasyPrint renders the page
through:

```bash
sudo apt-get install -y libpango-1.0-0 libpangoft2-1.0-0 libcairo2
```

**Without them `make -C src/conn check` fails 31 tests**, all of them on
`OSError: cannot load library 'libpango-1.0-0'`, in `test_digest_build.py` and
`test_remarkable_connector.py`. Nothing is wrong with the code when that happens; the
renderer has no backend. The container is unaffected either way — the `Dockerfile` installs
the same three, which is why Harry can serve a page on a host that cannot run its own tests.

CI installs the same three before it runs the gate (`.github/workflows/check.yml`). On a
Mac: `brew install pango`.

## A first boot with nothing configured

**A bare Harry is not an empty Harry**, and this is the state every credential arrives into
one at a time. Start it on a machine with no `.env.local` anywhere and `/health`
answers **9 loaded, 8 skipped** (measured 2026-09-27):

| | |
|---|---|
| **loaded** | `weather`, `news`, and the tools over them — `weather_forecast`, `news_search`, `news_article`, plus `digest_list_candidates` and `digest_build` |
| | `claude-code` — it needs only the CLI the real stack mounts. Its token is not checked until the first run |
| | `morning-page` — the job, and with it the watchdog. **It loads on a bare machine**, so a missed 07:00 is noticed from the first boot, before any source is configured |
| **skipped** | `icloud` — *required settings app_password and username are not set* |
| | `remarkable` — *required setting device_token is not set* |
| | `slack` — *required settings bot_token and channel are not set* |
| | `tijd` — *required settings email and password are not set* |
| | `icloud_list_events`, `remarkable_push_document`, `remarkable_list_documents`, `slack_post` — each *needs <connector>, which did not load* |

Weather and news declare no required setting, so both work with nothing configured at all.
The first page you build on a fresh machine therefore has a weather panel and headlines and
no agenda. Nothing crashes: a capability whose configuration is absent disables itself and
says which setting is missing, which is the sentence that tells you where to go next.

The two digest tools name all four connectors under `optional:` rather than `requires:`, so
they load with none of them — a lapsed calendar password costs the agenda column, not the
page.

## Two stacks on one machine

The real one delivers the morning page. The dev one is where a change is tried, and it is
the same image — code is identical, everything else is configuration.

```bash
docker compose up -d marcel-conn                        # the real one. Never starts dev; the profile sees to that
docker compose --profile dev up -d marcel-conn-dev      # the dev one
docker compose --profile dev stop marcel-conn-dev       # stop dev, leaving the real one running
curl -s localhost:7432/health    curl -s localhost:7433/health    # what loaded, and whether the clock is on
```

**Dev runs no briefs.** It has no Claude Code mounted and its clock is off, so it starts
without `claude-code` and `morning-page`, and says so once at start-up. That is on purpose: a
second stack must never build a second page.

**Three containers, two stacks.** `marcel-conn` and `marcel-conn-dev` are the stacks; `marcel-conn-browser` is the
browser the real stack reads De Tijd through, and it belongs to neither — see
[The browser container](#the-browser-container) below.

| | Real | Dev |
|---|---|---|
| Port inside the container | 7430 | 7431 |
| Port on the server | 7432 | 7433 |
| Container | `marcel-conn` | `marcel-conn-dev` |
| Volume | `marcel-conn-data` | `marcel-conn-dev-data` |
| Credentials | each connector's own `.env.local`, through a read-only mount | `.env.dev.local`, prefixed names |
| Clock | **off until you turn it on** (see the top of this page) | **off, always** |

**How to tell them apart from outside**, with no access to either one's settings: ask
`/health` and read `jobs.enabled`. A stack with its clock on answers `true` and lists what it
is watching; one with it off answers `false` with empty lists.

Ask over the published port from the host rather than from inside the
container, and that is deliberate: reading `/health` by exec-ing in follows `$HARRY_PORT`,
which is exactly what the image's healthcheck does — and there is a misconfiguration where
both follow it to the same wrong place and report healthy while nothing outside can reach
Harry. A check that shares the broken assumption cannot find it.

**The clock is the one real asymmetry, and it is the reason there are two stacks rather
than two ports.** Both would otherwise watch the morning page's 07:00 deadline, and dev
would report a miss for a page the real stack had delivered. A Slack channel that carries
one wrong "no page today" a day stops being read, and then the real one goes unread with
it. So dev schedules nothing, registers no watchdog, and never starts its scheduler —
`HARRY_SCHEDULER_ENABLED=false`, set on the service in `src/conn/docker-compose.yml`.

Dev has its own volume, so `docker compose down -v` on dev cannot take the real store with
it, and its own credentials file, so a token pasted in to try something is never the token
the morning page is using.

### The browser container

`marcel-conn-browser` runs the browser De Tijd is read with, and **holds nothing**: no connector's
`.env.local`, no root `.env.local`, no data volume, no published port. It renders a commercial
news site, advertising scripts and all, which is why it is kept empty and why it is the one
container here allowed to run with Docker's syscall filtering relaxed — that is what lets
Chromium's own sandbox start. Against that it runs as an unprivileged user, drops every Linux
capability, may gain no privileges, caps its processes, and has a **read-only filesystem** with
a tmpfs for the browser's scratch: it keeps nothing between restarts, because there is nowhere
to keep it.

**Two things have to hold for the sandbox to actually be on, and neither announces itself.**
Harry asks for it on every connect, and the browser server honours the request only when it was
started with `--unsafe` — without that flag it drops the request without a word and Chromium's
renderers run with `--no-sandbox`. So the flag is part of `command:` in `docker-compose.yml`, and
editing that line is how the sandbox would silently come off. What proves it is on is a live test
that opens a page and reads the browser container's own `/proc`:

```bash
cd src/conn
make test-live ARGS="tests/test_tijd_connector.py -k sandboxed_browser"
```

**Name the test, as above.** A plain `make test-live` runs every live test. On a machine that
holds the credentials, those push a page to the real tablet and post to the real Slack channel.

To check it by hand, look while a page is actually open — Chromium only runs when Harry is
reading something, and a container with no browser in it reports no `--no-sandbox` for the
boring reason:

```bash
docker exec marcel-conn-browser sh -c \
  'for p in /proc/[0-9]*; do tr "\0" " " < $p/cmdline; echo; done' \
  | grep -i chrome | grep -c -- --no-sandbox   # how many renderers lost the sandbox
```

Run that during an article and read both numbers together: `grep -i chrome` has to find
processes at all, and none of them may carry `--no-sandbox`. Zero matches out of zero Chromium
processes proves nothing.

```bash
docker compose logs -f marcel-conn-browser     # what the browser server is doing
docker compose restart marcel-conn-browser     # when De Tijd says the browser could not start
```

**It comes from the same image as marcel-conn**, so a rebuild replaces both. In the seconds between,
Harry may reach a browser of the other version and report that the browser could not start; the
next article is fine. De Tijd's stories print their summaries meanwhile.

The dev stack has no browser: it has no De Tijd credentials, so it never opens one.

### Why the port is set on the service and not left to a file

Both services pin `HARRY_PORT` and `HARRY_DATA_DIR` under `environment:`, which outranks
`env_file:`. Without that, a stray `HARRY_PORT` in somebody's `.env.local` moves the port
Harry listens on while compose still publishes the old one — and **that failure reports
itself as healthy**, because the image's healthcheck reads the same variable and follows it
to the right place while the outside world knocks on the wrong one. It was measured before
being fixed: `/data` empty, the store written to a path that dies with the container, and
the container reported healthy on the console.

## Putting a credential on the NUC

**A credential goes in its connector's own folder**, on the NUC exactly as on a laptop.
Paths on this page are from `src/conn/`:

```
.harry/connectors/icloud/.env.local       USERNAME, APP_PASSWORD
.harry/connectors/remarkable/.env.local   DEVICE_TOKEN
.harry/connectors/slack/.env.local        BOT_TOKEN, CHANNEL
```

Keys are bare, because the folder is the namespace. Each folder's committed `.env` lists
every key that connector reads, with a comment saying where to get it.

```bash
install -m 600 /dev/null .harry/connectors/icloud/.env.local   # 600, before anything goes in it
$EDITOR .harry/connectors/icloud/.env.local
```

```ini
# .harry/connectors/icloud/.env.local — gitignored, mode 600, never leaves this machine.
USERNAME=you@example.com
APP_PASSWORD=abcd-efgh-ijkl-mnop
```

**How the container sees it.** The image carries no `.env.local` — `.dockerignore` keeps
every one out. So the real stack mounts the checkout's `.harry/` read-only at `/settings`,
and `HARRY_CAPABILITY_SETTINGS_DIR=/settings` tells Harry to read each capability's
`.env.local` from there. Only `.env.local` is read from the mount. The code, and the
committed `.env` beside it, are still the image's.

**Mode 600, every one.** The mount makes these files the credential route, and a file mode
of 664 — what an editor usually leaves — lets every user on the NUC read them. Check with:

```bash
find .harry -name .env.local -printf '%m %p\n'    # every line should start with 600
chmod 600 .harry/*/*/.env.local
```

Then restart. **No rebuild** — the image carries no configuration, and settings are read once,
at start-up, so a changed file reaches Harry on the next start:

```bash
docker compose restart marcel-conn
curl -s localhost:7432/health | grep -A1 icloud     # skipped → loaded
```

`docker compose up -d` alone does not restart a running container whose compose file did not change.

**Use an editor, not `echo >>`.** A secret typed on a command line is in `~/.bash_history`
and in the process list while it runs, and neither is somewhere you can take it back from.

**One at a time, weather first.** Weather and news need nothing, so they are already working
— start there, then iCloud, then the tablet, checking `/health` after each. A credential
that does not work is much easier to find when it is the only one that changed.

**An environment variable still wins.** `HARRY_ICLOUD_APP_PASSWORD` in the root `.env.local`
overrules the connector's own file, so a stale one left there from before this mount existed
is the value Harry uses. Remove it rather than keeping two.

**The dev stack is different, on purpose.** It mounts nothing, because every `.env.local`
under `.harry/` is the real one — the tablet token, which has no read-only variant, among
them. Dev reads `src/conn/.env.dev.local`, under the prefixed names:

```ini
# .env.dev.local — the dev stack only. Throwaway values wherever you can get them.
HARRY_SLACK_BOT_TOKEN=xoxb-…
HARRY_SLACK_CHANNEL=#marcel-conn-dev
```

| Setting | Where to get it | Expires |
|---|---|---|
| icloud `USERNAME` | The Apple ID itself | no |
| icloud `APP_PASSWORD` | account.apple.com → Sign-In and Security → App-Specific Passwords. Shown once | when the Apple ID password changes |
| remarkable `DEVICE_TOKEN` | `make -C src/conn remarkable-pair CODE=…`, code from my.remarkable.com/device/desktop/connect | no — but revoking the device kills it |
| slack `BOT_TOKEN` | api.slack.com/apps → OAuth & Permissions. Needs `chat:write`, and the bot invited to the channel | no |
| slack `CHANNEL` | A channel id like `C0123456789`, or `#harry` | — |
| tijd `EMAIL`, `PASSWORD` | The De Tijd account, if it signs in with an email and a password — not Google or Apple | when you change the password at De Tijd |

De Tijd's login goes in its connector's `.env.local` like every other credential. The session
Harry keeps with it is a file on the data volume, `/data/tijd/storage-state.json`, mode 600,
and Harry renews it by itself — see [The De Tijd login](#the-de-tijd-login) below.

### Building a page by hand, before anything is scheduled

The whole product, minus the clock. **`make` is not in the image** — the `Dockerfile` copies
`scripts/` but no `Makefile` — so this goes through `scripts/call_tool.py`, which is what
the make targets shell out to anyway:

```bash
docker compose exec marcel-conn uv run python scripts/call_tool.py digest_list_candidates
# choose from what it returns, write the picks, then:
docker compose exec -T marcel-conn sh -c 'cat > /data/picks.json' < picks.json
docker compose exec marcel-conn uv run python scripts/call_tool.py digest_build --args @/data/picks.json
```

Put `"deliver": false` in the picks and nothing is pushed — the PDF is written to
`/data/digest/<date>.pdf` and stays there. `OUT_DIR` already defaults to `/data/digest`, so
the page lands on the volume without being told to; `out/` is in `.dockerignore` and would
not have survived the container.

**Measured on this NUC:** forty headlines back in under a second, and a 53-page paper with
twenty articles built in **21 seconds**. Worth knowing because a silent MCP call is aborted
after 300s of no progress, and on a laptop this took about ninety.

## Configuration

Two files in `src/conn/`, and `.env.local` wins. (The top-level `.env` is a different file:
it holds marcel-agent's key and the two switches at the top of this page.)

| File | Committed? | On the NUC it holds |
|---|---|---|
| `.env` | Yes — it arrives with the checkout | Every key with its working default, secrets empty |
| `.env.local` | No | Core's settings that differ on this machine. Credentials are in each connector's own folder |

A capability's own settings live in its own folder, beside a committed `.env` that
`make -C src/conn env-template` generates — `.harry/connectors/slack/.env.local` holds the Slack bot
token. **That is the route on the NUC too.** The real stack mounts `.harry/` read-only and
reads each `.env.local` through `HARRY_CAPABILITY_SETTINGS_DIR` — see
[Putting a credential on the NUC](#putting-a-credential-on-the-nuc) above. The root
`.env.local` holds core's settings only.
See also [alerting.md](alerting.md) and [capabilities.md](capabilities.md).

You never copy `.env`. You create `.env.local` beside it with only what differs, so a key
added to `.env` later reaches this machine without anyone editing it twice.

Every key is declared once and typed in `marcel_conn/config.py`; nothing reads the environment
outside it, and the Makefile reads neither file — that is what keeps the order above
true.

## Is Harry reachable?

`make probe`, run in `src/conn/`, is a standing answer to that, and it needs nothing of Harry to be built. It
serves two tools — `ping`, which returns immediately, and `sleep`, which blocks — so
"can this client reach Harry" and "does a long call survive the trip" are separate
questions with separate answers.

```bash
make probe                                   # serve, on the port .env resolves to
make probe ARGS="call --ping"                # reach it
make probe ARGS="call --sleep-reporting 660 --every 30"
make probe ARGS="calls"                      # what has reached it, and when
```

**`calls` is the one worth knowing about.** Every call is logged to
`~/.harry-probe/calls.jsonl`, so a question like *"did the 06:30 task actually reach us"*
has an answer afterwards rather than needing somebody awake at 06:30.

Three exit states, and the third matters: `PASS`, `FAIL`, and `UNKNOWN` for a server that
could not be reached at all. A refused connection is not a finding — reporting it as one
is how "the tunnel was down" becomes "blocking calls do not work".

**The probe takes its token from Harry's settings, so on a machine with a real
`HARRY_API_TOKEN` it serves the real one.** That is right for checking Harry's own setup on
localhost, and wrong for putting the probe anywhere public — it would guard a throwaway
server with the token that guards the tablet, and `call` would send that token over the
internet by default. To expose the probe, pass a throwaway in the environment, which
outranks `.env.local`:

```bash
export HARRY_API_TOKEN=$(openssl rand -hex 32)      # export, or the probe never sees it
make probe ARGS="serve --port 7440"
printf %s "$HARRY_API_TOKEN" | sha256sum | cut -c1-12
```

`serve` prints `bearer token: sha256:<twelve hex digits> (from …)` — a fingerprint, never
the token. **Compare it with the last line before exposing anything.** If they differ, the
probe is serving some other token, most likely the real one from `.env.local`. With no
token set anywhere it says it has fallen back to the committed default, which guards
nothing.

### What it has already settled

A tool call held open for 300s returns; 660s silent is aborted with *"no response or
progress for 300s"*. That ceiling is an **idle** timer, and a progress notification resets
it — 660s reporting every 30s returns fine. So a long-running tool holds open as long as
it reports progress, with nothing configured on the client. The settings that also move it,
if you ever need them: a per-server `timeout` in `.mcp.json`, or
`CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT`.

## The credentials that expire quietly

This is the part worth reading before you need it. These degrade Harry without breaking it,
which is exactly why they need an alert rather than a health check.

They fail in different ways:

| Credential | How it dies | What you see | Can you rotate it? | Where the steps are |
|---|---|---|---|---|
| The De Tijd session | On its own, after an unmeasured number of weeks | Nothing: Harry logs in again by itself, and the log says how long the old one lasted | Nothing to rotate | Below |
| The De Tijd password | The day you change it at De Tijd | De Tijd stories print their summary, and `De Tijd: Harry could not log in: De Tijd refused the email or password…` in Slack | Yes — put the new one in `.env.local` and restart | Below |
| The iCloud app-specific password | The day you change your Apple ID password, which revokes every one at once | `Agenda unavailable`, and `Calendar: the password was refused` in Slack | Yes — generate a new one | [sources.md § The calendar](sources.md) |
| A published calendar link | When the calendar is republished, or the sharer withdraws it | `Agenda unavailable`, and the link's name in Slack | **Only if the calendar is yours.** Otherwise it is theirs to reissue | [sources.md § A calendar your work publishes](sources.md) |
| The reMarkable device token | Only if you revoke the device at my.remarkable.com | A failed push, and `reMarkable: the tablet refused the token` in Slack | Yes — remove the device and pair again | [sources.md § The tablet](sources.md) |
| The Claude Code token | One year after `claude setup-token` made it, or when you revoke it | No page, `morning-page failed: … 401 OAuth access token is invalid. — run claude setup-token …` at 06:30, and `morning-page has not run today` at 07:00 | Yes — make a new one | [Running a brief through Claude Code](#running-a-brief-through-claude-code) |
| Harry's own bearer token | Never on its own — only when you rotate it, or it leaks | If the claude.ai connector is not changed with it: claude.ai and Claude Desktop chats get 401. The morning page is unaffected | Yes — `.env.local`, restart, then the claude.ai connector's header, in one sitting | [mcp.md § Rotating the token](mcp.md) |

Two of these are worth knowing before you need them.

Changing your Apple password is a thing you do for unrelated reasons, and it stops Harry's
agenda the same morning.

And **the last row is the only credential here you may not be able to rotate.** A calendar
link published by somebody else — an employer, a shared team calendar — is revoked by
republishing it, which only its owner can do. If such a link leaks, it stays leaked until
they reissue it, and they may never need to. Every other credential in Harry has an
owner-side revocation; this one does not.

### The De Tijd login

**Harry logs in to De Tijd by itself.** A De Tijd article whose page shows the paywall makes
Harry log in with the email and password in `.harry/connectors/tijd/.env.local`, save the new
session to `/data/tijd`, and read the article again — in the same call. A lapsed session costs
nothing anybody sees.

**When Harry cannot log in**, De Tijd's stories print the feed's summary, the page still
renders, and one line reaches Slack naming what happened. **It does not try again for 6
hours** after anything that might have been a refusal: a refused password, a captcha, a step
after the password Harry does not recognise, a browser lost between sending the password and
coming back to De Tijd, or a paywall that is still there after a login. De Tijd blocks an
account after repeated failures, and one refused attempt a morning is safe where one per
article is not. A login that stopped before the password was sent — slow, unreachable, or a
browser that gave out — is tried again after 15 minutes.

**Fix a refused password:**

```bash
$EDITOR .harry/connectors/tijd/.env.local      # the new PASSWORD
docker compose restart marcel-conn                    # clears the 6-hour wait, and reads the new one
```

**A 403 is not the login.** `De Tijd refused the browser (403)` means De Tijd's bot filter
turned the browser away. Logging in again will not help, and the password is fine.

Every line Slack can get, and what to do about each, is in
[the tijd connector's page](../../src/conn/.harry/connectors/tijd/CONNECTOR.md). How long a session lasts
is not known yet: each login logs `the previous session lasted N days`, so the answer builds
up in `docker compose logs marcel-conn`.

This is personal use of a subscription you pay for, on your own device. The password and the
saved session are never shared and never committed.

## Running a brief through Claude Code

**At 06:30 Harry starts Claude Code on the NUC and hands it the morning page's brief.** The
`claude-code` connector runs the CLI headless: Harry's MCP server is its only server, it has
no shell and no file access, and it reads no settings and no `CLAUDE.md`. The session does
the choosing and Harry does the rest. What that job looks like is in
[jobs.md](jobs.md#a-job-harry-runs-through-a-runner); how the session is locked down is in
[the connector's page](../.harry/connectors/claude-code/CONNECTOR.md).

It needs two things on the NUC: Claude Code installed for your user, and a token.

**The CLI is the host's own.** The real stack mounts `~/.local/bin/claude` read-only at
`/usr/local/bin/claude`. Nothing else of Claude's is mounted — no `~/.claude`, no login.
`~/.local/bin/claude` is a link to the current version, and Docker follows it again on every
container start (measured 2026-09-27). So a Claude Code update on the host reaches Harry at
its next restart, and nothing needs rebuilding.

**The token** comes from `claude setup-token`. It spends your Claude subscription, lasts one
year, and can be revoked on its own without touching your login.

### Setting it up

1. On any machine where you can open a browser:

   ```bash
   claude setup-token
   ```

   It prints a token starting `sk-ant-oat01-`.

2. On the NUC, put it beside the connector. A heredoc keeps it out of a file git tracks:

   ```bash
   install -m 600 /dev/null .harry/connectors/claude-code/.env.local
   cat > .harry/connectors/claude-code/.env.local <<'EOF'
   OAUTH_TOKEN=paste-the-sk-ant-oat01-token-here
   EOF
   ```

3. Restart Harry, so it reads the file:

   ```bash
   docker compose restart harry
   ```

4. Run the morning page now, rather than waiting for 06:30:

   ```bash
   make job-run JOB=morning-page
   # morning-page: the session ended. harry_mark_done is what says the work was done — see /health.
   ```

   A page on the tablet and a fresh `last_finished` for `morning-page` in `make health` is
   the pass. The line above only says the session ended.

When Harry runs natively (`make serve`) on a machine where you are logged in to Claude Code,
steps 1 to 3 are optional: with no token, the CLI uses that login.

**The other two settings** rarely change. `BINARY` is the CLI to run, `claude` by default,
which the mount puts on the container's `PATH`. `TIMEOUT_MINUTES` stops a hung session, 20 by
default — far longer than a page takes.

### Renewing it, once a year

The token lapses one year after you made it, and nothing counts down to that day. The first
06:30 after it lapses fails, and Slack says so. Renewing is steps 1 to 4 again: a new token
replaces the old one in `.env.local`. Put a reminder in your calendar for a week before the
year is up.

### What Slack says

Every failure is one line naming the job, once per job per day. The same failure the next
morning is a second message.

| Slack says | What it means | What to do |
|---|---|---|
| `morning-page failed: RuntimeError: Claude Code could not run morning-page: Not logged in · Please run /login — run claude setup-token, …` | No token in the connector's `.env.local` | Setting it up, steps 1 to 4 |
| `morning-page failed: RuntimeError: Claude Code could not run morning-page: Failed to authenticate. API Error: 401 OAuth access token is invalid. — run claude setup-token, …` | The token expired, was revoked, or was pasted wrong | Steps 1 to 4 |
| `morning-page failed: RuntimeError: Claude Code was stopped after 20 minutes running morning-page` | The session hung | `make job-run JOB=morning-page` to watch it. Raise `TIMEOUT_MINUTES` only if it keeps finishing just late |
| `morning-page failed: RuntimeError: HARRY_API_TOKEN is not set, so a Claude session could not reach any of Harry's tools` | The root `.env.local` has no `HARRY_API_TOKEN`, so Harry would refuse its own session | Set one — [mcp.md § Settings](mcp.md#settings) |
| `Harry started without the claude-code connector: …` | The CLI is not at `BINARY`, or is not executable | `ls -l ~/.local/bin/claude` on the host |
| `Harry started without the morning-page job: it runs through claude-code, which did not load` | Follows the line above. The job was skipped, so nothing runs at 06:30 | Fix `claude-code` and restart |
| `morning-page: the session ended without marking the job done. It said: …` | The session finished without calling `harry_mark_done`; the line quotes its reason | Fix what it names, then `make job-run JOB=morning-page` |
| `morning-page has not run today. It was due by 07:00.` on its own | No session started: Harry was off at 06:30, or the job was skipped at start-up | `make health` |

### Switching off the claude.ai routine

Once this is deployed and one morning page has arrived by it, **switch off the claude.ai
routine set up for the morning page**, in claude.ai's routine settings. Its scheduled
runs cannot reach Harry, so it does nothing useful. The claude.ai connector itself stays: it
is how claude.ai and Claude Desktop chats reach Harry, through the tunnel.

### Removing Claude Code from the host

**Remove the mount from `docker-compose.yml` in the same sitting.** The mount is declared with
`create_host_path: false`, so a missing `~/.local/bin/claude` stops the real stack from
starting at all, the next time the container starts — `make up`, `make deploy`, or a reboot
nobody is watching. Removing the mount lets it
start; `claude-code` and `morning-page` are then skipped, and Slack says so at start-up.

## When no page arrives at all

**Symptom.** Nothing on the tablet at 07:00.

**What tells you.** Slack, with one of two messages or both:

- `morning-page failed: …` at 06:30 means the session could not run. The line says why, and
  [What Slack says](#what-slack-says) says what to do.
- `morning-page has not run today. It was due by 07:00.` means no session called
  `harry_mark_done("morning-page")` by 07:00. The watchdog checks every five minutes and once
  when Harry starts. It compares a timestamp, so it cannot say why.

**Check in this order**, cheapest first:

```bash
# 1. Is Harry up at all?
docker compose ps                      # marcel-conn and marcel-conn-browser, both healthy
make health                            # what loaded, what was skipped, and why

# 2. Is the job scheduled, and did it finish?
curl -s localhost:7430/health | jq .jobs     # morning-page in "scheduled" with a next_run, and its last_finished

# 3. What did the session say?
docker logs --since 12h harry 2>&1 | grep morning-page

# 4. Run it now, and watch.
make job-run JOB=morning-page
```

If `morning-page` is missing from `scheduled`, it was skipped at start-up and `/health`
says why. If the log shows the session ending without a `digest_build`, read its last words:
the brief's steps are in [`.harry/jobs/morning-page/JOB.md`](../../src/conn/.harry/jobs/morning-page/JOB.md).

If you got no page *and* no Slack message, **check it is up first** (`docker compose logs marcel-conn`) — a watchdog inside
Harry cannot report Harry being switched off. See [jobs.md](jobs.md).

## When the tablet stops accepting writes

The reMarkable protocol is reverse-engineered and it does break. All writes failed in
August 2026 and needed a patched client. `remarkapy` is pinned exactly in `pyproject.toml`;
expect to move that pin a few times a year.

If a push fails twice, Harry alerts. That alert is the feature — a fire-and-forget job on a
protocol like this fails silently and you notice in three weeks.

## The 50-day rule

On reMarkable's free tier a document untouched for 50 days stops syncing. Irrelevant for a
daily page, relevant if the tablet becomes an archive. Connect is €3.99/month if it starts
to bite.
