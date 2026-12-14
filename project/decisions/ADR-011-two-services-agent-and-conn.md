# ADR-011: Two services, marcel-agent and marcel-conn; Harry moves here and becomes marcel-conn

Date: 2026-12-12 · Status: superseded by ADR-016; `src/conn` was removed on 2026-12-14. Before that: decided by the owner; the rename was done; the move (story CONN-0) was made on 2026-12-13 from Harry's commit `3c1cc0a`, the copy on the owner's server

## Decision
Marcel is two services with two clear names:

- **marcel-agent**: the AI backend. One agent, one conversation per member. Knows no connection.
- **marcel-conn**: the connection service. Holds every connection and every sign-in, for every
  member. Never thinks: it makes no model calls of its own.

marcel-conn is not written from scratch. Harry's code moves into this repository as
`src/conn` and is grown into a multi-user service there, story by story. The agent lives in
`src/agent`.

## Why move Harry instead of rewriting it
- Its core is small (about 2,400 lines) and every connection is a plug-in folder. There is
  little to throw away.
- It was built for this step. It already has a tested "who is asking" record, tools that can
  ask who is calling, and a per-person settings folder. Its own decision record says: "Build
  the seams, not the feature." The feature is what is missing: a second token, accounts,
  sign-in from a phone.
- The spring 2026 attempt rebuilt its engine three times and never shipped. A rewrite is the
  failure this project has already had.

## Why in this repository and not next door
- The two services are one product with one contract between them. In one repository a single
  test can start both and prove that each member's own token arrives and that a read-only tool
  runs without asking (story CONN-1 becomes a test of the real pair, not of a stand-in).
- One set of quality gates, one board, one `docker compose up`.
- A change to the contract changes both sides in one commit.

## What we gave up
- **Leaving Harry where it is and changing it there.** Fewer moving parts today, but two
  repositories with different rules, and the contract tested on one side only.
- **One Harry per family member.** Almost no change to Harry, but a container per person and
  no place for family-wide rules such as "owner only".
- **A fresh connection service.** Cleanest code, highest risk, and it discards 948 working tests.

## What follows
- Done (story NAME-1): the agent is `src/agent`, Python package `marcel_agent`, Docker service
  `marcel-agent`. To come (story CONN-0): Harry arrives as `src/conn`, package `marcel_conn`,
  service `marcel-conn`.
- Harry's gates are lighter than this repository's (85% coverage, no mutation testing, no CRAP
  score). It comes in at its own bar, which is then raised step by step. It is not held to
  95% and zero surviving planted bugs on the day it arrives.
- The running Harry on the home server stays as it is until marcel-conn does everything it
  does, including serving the owner's own Claude. Then it is switched off.
- Harry also runs scheduled jobs (the morning page). Those keep working unchanged at first.
  Whether scheduling belongs in marcel-conn or in marcel-agent is decided with milestone M5.
- The work marcel-conn needs for families is listed in `project/design/architecture.md` under
  "What marcel-conn must grow". Smallest first: one token per member.

## What the move changed and what it left (2026-12-13)
- Changed: the folder, the Python package (`marcel_conn`), the Docker service, container and
  image (`marcel-conn`). Its compose file is included by the top-level one.
- Not changed: the names the running service shows to the outside. Settings still start with
  `HARRY_`, capabilities live in `.harry/`, the MCP server and its two built-in tools carry
  the name. The home server's settings files and the owner's scheduled Claude task depend on them.
- Left in Harry's repository: its board, decision records, Claude rules and skills, and its
  `make deploy` / `make rollback` tooling, with the tests of those.
- Different on purpose until the switch-over: the clock is off unless turned on, and the port
  on the server is 7432, because the older Harry still runs there on 7430.

## How the newest copy came over
The move was first made from commit `7967e54` (2026-09-19), what GitHub and the laptop held.
The server's copy was 41 changes newer (`3c1cc0a`, 2026-09-28) and none of them was on GitHub.
They came straight into this repository as one patch, checked on the server for secrets and
addresses first, and were merged into the move. Harry's own GitHub was left as it was (ADR-013).
