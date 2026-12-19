# ADR-008: Six quality gates decide whether work is done

Date: 2026-12-12 · Status: decided

## Decision
Almost all code here is written by AI coding agents. Work is done when six checks pass, not
when an agent says so:

| Gate | Bar |
|---|---|
| Lint and format (Ruff) | No findings; no function more complex than 10 |
| Types (Pyrefly) | No errors |
| Tests with branch coverage | All pass; at least 95% |
| CRAP score, per function | At most 10 |
| Layering rules (import-linter) | None broken |
| Mutation testing (mutmut) | Every planted bug caught, or exempt with a written reason |

Three more things belong to the owner and are locked against agents: the acceptance tests,
the numbers above, and the hooks and CI that run them.

## Why
- People who run such "AI factories" agree: rules in a prompt get ignored, checks do not
  (Robert C. Martin, Boris Cherny, Birgitta Böckeler, OpenAI's and Anthropic's own write-ups).
- Coverage alone proves little. On day one this repo had 100% coverage and 50 planted bugs
  the tests did not notice, among them: the daily spending limit could be deleted unseen.
- CRAP score catches the worst combination: complicated and untested.
- The agent that wrote the code must not be its only judge, so the acceptance tests are the
  owner's and a separate read-only reviewer checks each story.

## What we gave up
A longer list (dead-code scan, duplicate detection, secret scanning, changed-lines coverage).
Each is worth adding when a real failure shows the need. A gate nobody understands gets worked around.

## What follows
- `make check` is the fast gate (about 20 seconds). `make check-all` adds mutation testing.
- Since 2026-12-18 (owner, MAR-79) a landing plants bugs only in the files the group changed, because
  planting in every file held up all other work for over an hour. The full run on every file is each
  night. The bar is unchanged. Given up: a test weakened for an unchanged file is noticed the next morning.
- A hook runs the fast gate whenever an agent wants to finish with changed code.
- Hooks can be bypassed; CI runs the same commands and is the real gate. Not yet so in practice
  (2026-12-16): `main` is not protected on GitHub, so a failing check stops nothing (GATE-2,
  the owner's).
- Still missing: real-model checks for the agent's behaviour, and the same gates for the iPhone app.
