# Jobs: what Harry does on a clock, and what it watches

A job is something Harry does on a trigger. There are three kinds, and they differ in who
does the work and who fires it.

| Kind | Who does the work | Who fires it | Declared as |
|---|---|---|---|
| **A heuristic job** | Python beside the declaration | Harry's scheduler | `trigger: schedule` and a `job.py` |
| **A brief Harry runs** | A Claude session, reading the job's brief | Harry's scheduler, through a runner | `trigger: schedule` and `runner:` |
| **A brief fired from outside** | A Claude session, reading the job's brief | Something outside Harry | `trigger: claude` |

A **brief** is the job file's body: instructions addressed to Claude, in plain words. A
**runner** is a connector that can start a Claude session and hand it a brief. Today there is
one, [`claude-code`](../.harry/connectors/claude-code/CONNECTOR.md).

**Harry's own code never reasons.** A rule that can be written down in advance is Python in
Harry: refresh a cache at 05:00, retry a failed push, check a credential. A choice is a brief,
and a Claude session makes it. Harry may start that session, but it never reads the brief.
See [ADR-260927-de674b](https://github.com/shbunder/harry/blob/main/project/decisions/ADR-260927-de674b-harry-may-start-a-claude-code-session-to-run-a-job-s-brief-a.md).

**Both briefed kinds end the same way: the session calls `harry_mark_done`.** A session that
exits cleanly has only said it ended. It has not said the page is on the tablet. So both
kinds carry a deadline, and the watchdog reports a job that did not finish by it.

## A job Harry runs

```yaml
---
name: refresh-feeds
description: Re-fetch every configured feed, so the morning ask is instant
trigger: schedule
schedule: "0 5 * * *"          # five cron fields
timezone: Europe/Brussels      # required — 05:00 is a local time
enabled: true
---
```

With a `job.py` beside it registering what to run. Harry schedules it and:

- **One at a time.** If a run is still going when the next fire time arrives, the second
  does not start and Harry logs `skipped <job>: the previous run has not finished`. A cache
  refresh that has stopped answering wants one copy of itself, not a hundred.
- **A failure costs only that job.** The exception is logged, one Slack message names the
  job and what it raised, and everything else keeps its schedule. The message is keyed on
  the job and the day, so a job failing every five minutes reports once a day, and a job
  failing two mornings running reports both mornings.
- **A missed window is not made up.** A machine asleep through three fire times runs the job
  once on waking. If Harry was off, the job did not run — and if that mattered, it had a
  deadline.
- **A `trigger: schedule` job with no `job.py` and no `runner:`** would sit in `/health`
  looking installed and never do anything. Harry says so in Slack instead.

## A job Harry runs through a runner

The morning page is one. Its whole declaration:

```yaml
---
name: morning-page
description: Build The Bundervoet Daily and put it on the tablet before 07:00
trigger: schedule
schedule: "30 6 * * *"         # 06:30
timezone: Europe/Brussels
runner: claude-code            # the connector that starts the session
model: opus                    # optional; the CLI's own default when left out
deadline: "07:00"              # required — what the watchdog checks
requires: []
enabled: true
---
```

The body below it is the brief. There is no `job.py`, and a job with both is refused.

At 06:30 Harry's scheduler hands the body, word for word, to the `claude-code` connector.
The connector starts Claude Code headless on this machine and waits for the session to end.
The session reaches Harry's tools over MCP at `http://localhost:7430/mcp`, and nothing else:
no shell, no files, no other server. It chooses, calls `digest_build`, and calls
`harry_mark_done("morning-page")`. How the connector is locked down, and how to give it its
token, is in [the connector's page](../.harry/connectors/claude-code/CONNECTOR.md) and in
[operating.md](operating.md#running-a-brief-through-claude-code).

**The brief must end by asking for `harry_mark_done`**, exactly as a `trigger: claude`
brief does. `make lint` refuses a runner job without that sentence, and one without a
`deadline:`.

**Run it now, rather than waiting for 06:30:**

```bash
make job-run JOB=morning-page
```

That runs `python -m marcel_conn run morning-page` inside the real container. It makes the same
call the schedule makes, against the Harry already running, and prints one line:

| It prints | Exit | Meaning |
|---|---|---|
| `morning-page: the session ended. harry_mark_done is what says the work was done — see /health.` | 0 | The session ran to its end. Check `last_finished` in `/health` to see whether it did the work |
| `morning-page failed: RuntimeError: Claude Code could not run morning-page: …` | 1 | The session could not run. The rest of the line is the same sentence Slack gets |
| `Harry is not running at http://localhost:7430, so a session would find none of its tools. Start it first — make up, or make serve.` | 1 | Nothing is serving the tools the session needs |
| `'morning-pag' is not a job Harry has loaded. Jobs it has: …` | 2 | No such job, or it was skipped at start-up |
| `refresh-feeds has nothing Harry runs — no job.py and no runner` | 2 | Nothing to run |

A run by hand does not post to Slack. It prints to the terminal instead.

### When it fails

Every failure is one Slack line naming the job, once per job per day:

```
morning-page failed: RuntimeError: Claude Code could not run morning-page: Failed to authenticate. API Error: 401 OAuth access token is invalid. — run `claude setup-token`, put the token in .harry/connectors/claude-code/.env.local as OAUTH_TOKEN, and restart Harry
```

| Slack says | What happened |
|---|---|
| `… could not run morning-page: Not logged in · Please run /login — run claude setup-token …` | The connector has no token, and the container has no login |
| `… could not run morning-page: Failed to authenticate. API Error: 401 … — run claude setup-token …` | The token expired after its year, was revoked, or was pasted wrong |
| `… could not run morning-page: <anything else>` | The CLI's own last sentence, word for word |
| `morning-page failed: RuntimeError: Claude Code was stopped after 20 minutes running morning-page` | The session hung. `TIMEOUT_MINUTES` sets the limit |
| `morning-page failed: RuntimeError: HARRY_API_TOKEN is not set, so a Claude session could not reach any of Harry's tools` | Harry has no bearer token, so it would refuse its own session |
| `Harry started without the morning-page job: it runs through claude-code, which did not load` | Sent at start-up. The runner is missing, so the job was skipped. A second start-up line says what went wrong with `claude-code` itself |
| `morning-page: the session ended without marking the job done. It said: …` | Sent as the session ends. It finished without calling `harry_mark_done`, and this quotes its last 300 characters — usually a tool that failed inside it. The deadline line follows at 07:00 |
| `morning-page has not run today. It was due by 07:00.` alone | Nothing started a session: Harry was off at 06:30, or the job was skipped at start-up |

The same failure a second morning is a second message. The failure alert is keyed on the job
and the day, so the renewal step reaches you again rather than being held back as a repeat.

## A job fired from outside

```yaml
---
name: evening-agenda
description: Tomorrow's agenda, and what to prepare for it, on the tablet by 21:00
trigger: claude
deadline: "21:00"              # what the watchdog checks, every day
timezone: Europe/Brussels
enabled: true
---
```

Harry never fires this. Something outside Harry does — a Claude scheduled task, a chat —
and asks Harry for the brief, which is served as an MCP prompt named for the job.

**The brief must end by telling Claude to call `harry_mark_done`:**

> When the page is on the tablet, call `harry_mark_done("evening-agenda")`. Harry has no other
> way of knowing you were here, and without it you will get a "has not run today" message
> about a page you are holding.

That sentence is the whole mechanism. Harry cannot infer that the work happened — inferring
is judgement, and judgement is Claude's half.

**An outside trigger cannot report its own absence.** A scheduled task that never fires
produces silence, and silence looks exactly like a morning you did not check. The watchdog
is the only thing that tells those two apart.

## What the watchdog checks

**Every five minutes, and once when Harry starts.** For each job with a brief and a
deadline — a runner job, or a `trigger: claude` job:

> Has the deadline passed today, in that job's own timezone, and has nothing finished it
> since midnight there?

If so, one message:

```
morning-page has not run today. It was due by 07:00.
```

**Once a day, even across a restart.** The date already reported is written down next to the
completion, under the data volume. The alert layer's own 24-hour suppression is in memory,
which is right for a fault repeating every five minutes and wrong for one reported once a
day — the second message would arrive on every deploy.

**Polling, not a check scheduled at the deadline.** A check set for exactly 07:00 does not
run if Harry was switched off at 07:00, which is precisely the morning worth hearing about.
Polling gets you the answer at most five minutes late instead of never, and a machine that
comes back at 07:20 reports the 07:00 miss when it starts.

**A failed alert does not count as reported.** If Slack was down, the date is not written
and the next check tries again. Marking it would mean the one morning it mattered went
unheard.

## What it cannot notice

- **Harry switched off all day.** Nothing reports it, and nothing inside Harry can. Same
  shape as the hole in [alerting.md](alerting.md): the thing that reports failures cannot
  report its own absence.
- **Work done without the call.** If Claude builds the page and never calls
  `harry_mark_done`, you get a "has not run today" message about a page you are holding.
  That is the deliberate direction to be wrong in — a false alarm gets noticed and fixed, a
  silent miss does not.
- **Why a runner's session did not call it.** The watchdog compares a timestamp. A session
  that failed to start is already in Slack as `<job> failed: …`; a session that ended
  without finishing leaves its last words in `make logs`.
- **A job with no `deadline:`.** There is nothing to notice. `.claude/rules/capability-shape.md`
  requires one on every briefed job for exactly this reason, and `make lint` enforces it.

## Is it actually watching?

```bash
curl -s localhost:7430/health | jq .jobs
```

```json
{
  "enabled": true,
  "scheduled": [
    {"name": "morning-page", "next_run": "2026-09-28T06:30:00+02:00"},
    {"name": "refresh-feeds", "next_run": "2026-09-28T05:00:00+02:00"}
  ],
  "watched": [{"name": "morning-page", "deadline": "07:00", "last_finished": "2026-09-27T06:41:08+02:00"}]
}
```

The morning page is in both lists. `scheduled` says when Harry will next start its session;
`watched` says when a session last called `harry_mark_done` for it. A `trigger: claude` job
is only ever in `watched`, because Harry does not fire it. A stack with its scheduler
switched off answers `"enabled": false` and two empty lists, rather than listing deadlines
nobody is checking.

"The watchdog has been quiet — is it even watching?" is a real question at 07:10, and a log
line from this morning is not an answer you can get to.

**One broken declaration costs only that job.** A timezone that is not a timezone, a cron
line that is not a cron line, a deadline written as "elevenish" — each is logged, alerted
keyed on the job, and stepped over. Without that a single bad folder would mean nothing is
scheduled, the watchdog is never registered, and `/health` never answers to tell you which
folder did it. `make lint` does not save you here: it validates `.harry/`, never a folder
that arrived through `$HARRY_CAPABILITIES_DIR`.

## What Harry remembers

One file, under the data volume:

```bash
cat /data/jobs.json
```

```json
{
  "jobs": {
    "morning-page": {
      "finished": "2026-09-13T06:45:12.481+02:00",
      "reported": "2026-09-12"
    }
  }
}
```

Two facts per job: when it last finished, and which deadline has already been reported. Not
SQLite — this is a handful of keys read once at start-up and written a few times a day, and
a file you can read while wondering why the watchdog is quiet is worth more than an index.

If the file cannot be read, Harry starts with an empty record and says so, and the next
check alerts for everything. A false alarm is the safe direction; refusing to start because
a cache file is unreadable is not. If it cannot be written, that is logged every time — a
read-only data volume is a real problem.
