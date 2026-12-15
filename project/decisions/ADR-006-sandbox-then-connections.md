# ADR-006: Code runs in a sandbox; the home server is reached only through connections

Date: 2026-12-12 · Status: decided (by the owner); amended by ADR-016: the connections are offered by the family's own connection service, not by Harry as such. What still holds: code only in a sandbox, the home server only through a named connection

## Decision
When Marcel needs to run code, it does so in a sealed sandbox: no network of its own and no
view of the home server's files. Everything outside the sandbox is reached through a named
connection. "Files on the home server" and "Claude on the home server" are two such
connections, offered by Harry to the owner only. Marcel never touches the server directly.

## Why
- One rule for everything outside: it is a connection, with a sign-in, a permission and a log.
- A mistake or a planted instruction in a mail cannot reach the server's files.
- Muse had security incidents in its first three months, including a takeover from one web page.

## What we gave up
Letting the agent work straight on the server. Much less to build, far too much trust.

## What follows
- The sandbox is its own story (milestone M6), built on one of the sandboxes the agent library offers.
- Harry's rules today forbid running Claude on the server; the owner has to change that for
  one owner-only connection.
- A rule checked by `make check` forbids Marcel from starting programs (`subprocess`).
