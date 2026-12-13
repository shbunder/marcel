# ADR-016: One core for every family; connections come from a library or the family's own folder

Date: 2026-12-13 · Status: proposed (the direction is the owner's ask; the shape is for the owner to accept)

## Decision
Marcel has three layers. **The core** (the AI, conversation, memory, asking first, the family
and phones, each member's files and code workspace, and the engine that runs connections) is
the same in every home and lives in this repository. **The library** is a set of ready
connections in this repository that any family can switch on. **The family's own folder** sits
outside this repository, on the server: which connections are on and their settings, the
family's own connections and jobs, and its own versions of library ones.

A connection depends only on the connection kit (`marcel_conn.sdk`) and on what it declares
about itself, which gains a kit version, who may have it, which settings are per user, and how
a member signs in. The full design is in `project/design/core-and-family.md`.

## Why
- The owner, 2026-12-13: the agent, files and Python workspace are generic; the connectors are
  what every family owner will want to adapt, and the design has to be clean for that.
- Updating Marcel must never break a family's connections, and a family must never need to
  change Marcel's code. One written promise between the two is how that holds.
- marcel-conn already has most of it: connections are folders, they may import only the kit
  (checked on load), and a later folder replaces an earlier one with the same name.
- Files and code stay core because their safety rules are the point (research of 2026-12-12).

## What we gave up
- **Everything in one repository**, the family's own connections included. Simplest to start,
  but every family would carry a fork, and the owner's newspaper login would sit in a public
  repository's history.
- **Connections as installable packages.** Cleaner versioning, but heavier for a family owner
  than a folder; can be added later as another place to load from.

## What follows
- Stories EXT-1 to EXT-4 and WS-1 to WS-3, in the order the design lists.
- Today's connections split: weather, news, iCloud, Slack, reMarkable and claude-code
  (owner-only) to the library; the newspaper login, the morning page and its tools to the
  owner's own folder.
- The three open points in the design are the owner's to settle before EXT-1.
