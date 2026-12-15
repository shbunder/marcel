# ADR-004: Every connection lives in Harry; the agent knows none

Date: 2026-12-12 · Status: decided (by the owner); amended by ADR-016: connections live in the family's own connection service, built with Marcel's kit (the owner's is called Harry). What still holds: the agent knows no connection

## Decision
Marcel contains no code for any outside service. Mail, calendar, files and the rest are
offered by Harry, a separate project, over MCP. Each turn opens Harry with the member's own
token. Members sign in to their connections from the app; Harry holds the sign-ins.

## Why
- One place for sign-ins and permissions, usable by Marcel and by other tools.
- Each member's access is decided by Harry from their token, so one member cannot act as another.
- Marcel stays small, and a new connection needs no change to Marcel.

## What we gave up
Ready-made connectors inside the agent library (Google, Slack, Notion). Faster to start, but
sign-ins would live in two places.

## What follows
- Harry must become multi-user. Today it serves one person. The list of what it needs is in
  `project/design/architecture.md`.
- A rule checked by `make check` forbids service libraries anywhere in Marcel, and forbids the
  agent module from importing the gateway module.
- Tools are found by search, not listed up front, so the list sent to the model stays the same
  whatever a member has connected.
