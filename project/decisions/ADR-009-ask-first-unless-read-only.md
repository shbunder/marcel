# ADR-009: Marcel asks first unless a tool is marked read-only

Date: 2026-12-12 · Status: decided

## Decision
A tool from the gateway runs without asking only if the gateway marks it read-only. Anything
else pauses the turn until the member approves, changes or refuses it. Members can later
allow a kind of action without asking; children only as far as a parent permits.

## Why
- The safe failure: a tool nobody marked is treated as one that changes things.
- The decision is made by code from a fact the gateway states, not from the model's own guess
  about risk.
- Approval tiredness is real, so the rule can be loosened per kind of action, never globally.

## What we gave up
A model-judged risk score (fewer prompts, but a judgement that can be talked round), and
approve-everything (unusable).

## What follows
- Harry must mark its read-only tools, or Marcel asks before every call.
- The app needs an approval card and a "Needs you" list (milestone M3).
