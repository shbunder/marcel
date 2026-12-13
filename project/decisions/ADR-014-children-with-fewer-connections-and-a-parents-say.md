# ADR-014: Children may have a Marcel, with fewer connections and a parent's say over some

Date: 2026-12-13 · Status: direction decided by the owner; how it works is open

## Decision
A child in the family may have their own Marcel. Not every connection is offered to a child,
and some connections can only be used by a child after a parent has given permission.

## Why
- The owner decided it on 2026-12-13: "I will allow children, but not all connectors will be
  available, some connectors will require asking permission somehow".
- The product already counts children as members (`design/product.md`), and parents already
  manage limits, not content (the "private by default" principle).
- What a child's Marcel can reach is decided by which connections it has, so that is where
  the limit belongs.

## What we gave up
- **Adults only.** Simplest and safest, but a family assistant the children cannot use is not
  what the owner wants.
- **The same connections for everyone, with spending limits only.** No extra work, and a
  child with mail and a browser.

## What follows
- A connection needs to say who may have it: everyone, adults only, or a child with a
  parent's permission. This is a property of a connection in marcel-conn, next to "owner
  only" (ADR-013, step 6).
- A parent needs a way to give that permission. How is open: a card in the parent's own
  conversation is the obvious candidate, like the approval cards (ADR-009).
- A member record needs to say that a member is a child. Today it holds only a role
  (owner, parent, member).
- Still the owner's to decide before a child is added:
  - from what age;
  - which safeguards Anthropic's rules for products used by under-18s ask of us, including
    telling the child they are talking to an AI;
  - whether the fallback model should answer when the main model's safety filter stopped a
    reply. Today it does.
- Until those are settled and built, the family holds adults only.
