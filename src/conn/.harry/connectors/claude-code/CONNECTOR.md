---
name: claude-code
description: Runs a job's brief through the Claude Code CLI installed on this machine
expires: manual
enabled: true
config:
  oauth_token:
    description: "A token from `claude setup-token`, run once on any machine with a browser. It lasts a year and spends your Claude subscription. Leave it empty when Harry runs natively on a machine where you are already logged in to Claude Code — the CLI then uses that login."
    secret: true
  binary:
    description: "The Claude Code CLI to run. In the container the real stack mounts the host's at /usr/local/bin/claude, so the default finds it on PATH."
    default: claude
  timeout_minutes:
    description: "How long one session may take before it is stopped. Far longer than a page takes: it is there to stop a session that hung, not to hurry one."
    default: "20"
---

Harry's way of running a job's brief. A job that says `runner: claude-code` has no Python:
at its time Harry hands its body, word for word, to this connector, which starts Claude Code
headless and waits for the session to end. **The session does the choosing. Harry only
starts it.**

**What the session can reach.** Harry's own MCP server and nothing else. It gets no shell,
no files and no other MCP server. It reads no settings and no `CLAUDE.md`, and it runs in
an empty folder that is deleted afterwards. It can call every Harry tool, including the ones
that write to the tablet — so the brief is what decides what it does.

**What it exposes.** No tools. Nobody would ask Claude to start another Claude.

**What it holds.** One token that can spend your Claude subscription, and nothing that can
change your account. It also carries Harry's own bearer token into the session's
environment, never onto its command line.

## Setting it up

1. **Make a token.** On any machine where you can open a browser:

   ```bash
   claude setup-token
   ```

   It prints a token starting `sk-ant-oat01-`. It lasts one year.

2. **Put it beside this file**, on the NUC. Run this — never type a token into a file git
   tracks:

   ```bash
   cat > .harry/connectors/claude-code/.env.local <<'EOF'
   OAUTH_TOKEN=paste-the-sk-ant-oat01-token-here
   EOF
   ```

3. **Restart Harry** (`make deploy`, or `make up`), then run a job by hand to see it work:

   ```bash
   make job-run JOB=morning-page
   ```

Natively (`make serve`), step 1 and 2 are optional: with no token the CLI uses the login you
already have.

**In the container** the binary is the host's `~/.local/bin/claude`, mounted read-only. It
is not installed in the image. Docker follows that link again every time the container
starts, so an update of Claude Code on the host reaches Harry at its next restart. If Claude
Code is removed from the host, the real stack will not start until the mount is removed from
`docker-compose.yml` too.

## When it stops working

Every failure reaches Slack as one line naming the job. The watchdog also says the job did
not run once its deadline passes.

| Slack says | What happened | What to do |
|---|---|---|
| `… Not logged in · Please run /login — run claude setup-token …` | No token here, and no login in the container | Steps 1–3 above |
| `… Failed to authenticate. API Error: 401 OAuth access token is invalid. — run claude setup-token …` | The token expired (a year), was revoked, or was pasted wrong | Steps 1–3 above |
| `… was stopped after 20 minutes` | The session hung, or the model was slow for a long time | Run it by hand to see; raise `TIMEOUT_MINUTES` only if it keeps finishing just late |
| `Harry started without the claude-code connector: …` | The CLI is not at `BINARY`, or is not executable | Check `ls -l ~/.local/bin/claude` on the host |
| `morning-page: the session ended without marking the job done. It said: …` | The session finished without calling `harry_mark_done` — it quotes the session's own reason, usually a Harry tool that failed | Fix what it names, then `make job-run JOB=morning-page` |

**`expires: manual`** because the token lasts a year and nothing counts down. A lapsed token
fails at the first run after it lapses, loudly, and costs that morning's page.
