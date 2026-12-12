# ADR-012: Claude sessions are a connection; marcel-conn relays and never thinks

Date: 2026-12-12 · Status: direction and payment decided by the owner; the mechanics are proposed

## Decision
The owner's Marcel can see the owner's open Claude Code sessions, send one a message and get
the answer back. This is an ordinary connection in marcel-conn, offered to the owner only.
marcel-conn treats Claude as an outside service, like Slack: it passes messages along. It
still makes no model calls for its own work.

Proposed tools:

| Tool | What it does | Asks first? |
|---|---|---|
| List sessions | Name, folder, state (working, waiting for input, done) | No, read-only |
| Read a session's last reply | The latest answer of one session | No, read-only |
| Send a message to a session | Continues that session with the text and returns its reply | Yes |

## What Claude Code offers for this (checked against its documentation, December 2026)
- **Listing works, per machine.** `claude agents --json` lists that machine's sessions with
  their state and whether one is waiting for input.
- **Messaging works for a session that is not busy.** `claude -p --resume <id>` continues it
  and returns the reply. A session that is working refuses. A session sitting idle in an open
  terminal is not documented either way.
- **"It finished" and "it needs you" can be pushed out.** A hook in Claude Code can post those
  events, with the session id and its last answer, to an address we choose.
- **Not available to an outside program:** the session-to-session messaging Claude sessions
  use among themselves, a list of cloud sessions, and Remote Control. A message can be queued
  to a known cloud session, but its reply does not come back in the same call.

## How it would be built
- Sessions live where Claude Code runs: on the laptop and on the home server, outside Docker.
  marcel-conn runs inside Docker and must not reach into the server's files (ADR-006).
- So each machine that has sessions runs a small **session bridge**: a helper that answers
  three questions for marcel-conn (list, read, send) and forwards the "finished" and "needs
  input" events. The laptop's bridge only works while the laptop is on.
- Text coming back from a session is shown to Marcel as data, never as instructions.

## What we gave up
Making Marcel itself a Claude Code session, which could use the built-in session messaging.
That is how the October 2026 attempt worked, and an overnight update of Claude Code broke it.

## Open points
1. **Short experiment first** (story CLAUDE-1): on the home server, try the three operations
   by hand. In particular: can an idle session in an open terminal be messaged?
2. **Whose account pays: decided, an API key.** Messages Marcel sends to a session are paid
   for with an Anthropic API key, not the owner's subscription login. Anthropic's terms say a
   service that drives Claude Code should use an API key. To check in CLAUDE-1: whether a
   session started under the subscription login can be continued with an API key.
3. **Harry's rule: decided.** Harry forbids calling the `claude` program and has a test that enforces
   it. The rule becomes: never for marcel-conn's own thinking; allowed in this one connection.
4. Replies that arrive later (a session finishing an hour on) need Marcel to be able to speak
   first, which is milestone M5.
