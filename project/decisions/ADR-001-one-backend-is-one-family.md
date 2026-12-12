# ADR-001: One backend is one family; every member has their own Marcel

Date: 2026-12-12 · Status: decided (by the owner)

## Decision
A technical family member installs the backend once. The app is only a client: at first start
it is given the address of a backend. Every app connected to the same backend is, by
definition, part of one family. Each person creates their own Marcel (name, avatar, tone) with
their own conversation, memory and connections. Roles are owner, parent and member. Parents
manage the family (members, limits on use and cost) by asking their own Marcel.

## Why
- It matches how the thing will be used: one home server, a handful of people who trust each other.
- None of Muse, dots or Duet has a household mode. This is where a self-hosted assistant can be better.
- The earlier attempt changed its user model three times in two weeks. Writing it down stops that.

## What we gave up
A hosted service with sign-up, and one shared family assistant. Both are simpler to explain
but give up either privacy or each person's own space.

## What follows
- Every stored thing is kept per member: conversation, memory, spending, connections.
- Parents see limits and cost, never content.
- Joining needs an invite from the owner or a parent. The first person to join is the owner.
- Family management is a set of tools offered only to parents and the owner.
