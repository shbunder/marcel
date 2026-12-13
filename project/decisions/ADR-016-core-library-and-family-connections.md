# ADR-016: One core for every family; each family runs its own connection service, built with Marcel's kit

Date: 2026-12-13 · Status: decided by the owner (the shape); the kit's details are proposed in `project/design/core-and-family.md`

## Decision
**The core** (the AI, conversation, memory, asking first, the family and phones, each member's
files and code workspace) is the same in every home and lives in this repository as
marcel-agent.

**Connections run in the family's own connection service**: a separate program, built from the
family's own private git repository, with whatever Python libraries the family needs.
marcel-agent talks to it over MCP.

**This repository defines the kit to build that service**, like Rasa's action server but on
open standards: how a tool is declared (it reads, or it writes and carries the question the
member is asked), its groups and who may have them, the caller's identity, each member's
sign-ins, checks on every answer, a test kit and a template. **A library of ready connections
ships with the kit**; a family switches them on in its own service and writes its own beside
them. The kit's promise carries a version.

**The family's service is an ordinary MCP server first**, usable from Claude as well as from
Marcel (owner, 2026-12-13): standard MCP features wherever they exist, Marcel's own needs in
`_meta`, and one MCP address per group plus one for all, so a Claude user adds only the groups
they want.

## Why
- The owner, 2026-12-13: the agent, files and Python workspace are generic; the connectors are
  what every family owner will adapt; and "I would run the connections in a different service
  on a different repo, but in the marcel repo the SDK is defined to create that connection
  service and run it". Family connections in a private repository was the owner's choice.
- A separate service lets a family use any library without touching Marcel, and keeps a
  family's logins out of Marcel's public repository.
- The tactical_euda project shows the declaration shape works: a tool that writes cannot be
  declared without its question, groups load step by step, and checks run on every tool a
  service lists.

## What we gave up
- **Connections as folders inside one marcel-conn** (the first version of this decision, the
  same day): simpler to run, but a family could only use the libraries Marcel ships, and its
  code would live inside Marcel's service.
- **Plain MCP servers with nothing on top**: any MCP server would work, but Marcel could not
  rely on a server saying which tools change things or who may use them. A plain outside
  server can still be added later, with a list written by the owner of which tools write.

## What follows
- marcel-conn (Harry's engine) becomes the kit; its connections become the library or the
  owner's own repository. Harry is switched off when the owner's service does what it does.
- Stories WS-1, KIT-1 to KIT-6, WS-2 and WS-3, in the order the design lists.
- ADR-013 (each user separately) holds; the sign-ins live in the service that needs them.
- Open: Python declarations instead of Harry's Markdown files (recommended), and the library as
  part of the kit (recommended).
