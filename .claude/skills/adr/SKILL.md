---
name: adr
description: Record one decision as a Kairos document under decisions/. Use when a choice was made that someone will later ask "why did we do it this way?" about.
---
# Record a decision

A decision is a Kairos document, not a file here. Find the next free number with the Kairos `documents`
tool (the `decisions/ADR-NNN-...` paths), then write `decisions/ADR-NNN-short-name` with `write_document`
(version 0 for a new one). Its body:

```markdown
# ADR-NNN: The decision, as a plain sentence

Date: YYYY-MM-DD · Status: decided | proposed | replaced by ADR-MMM

## Decision
What we do. Two or three sentences.

## Why
The reasons that mattered, as short bullets. Name the evidence.

## What we gave up
The best alternative and what it would have given us.

## What follows
What this now requires or rules out.
```

Keep it under a page, in plain words. A decision that changes an earlier one gets a new document;
mark the old one "replaced by". Also list the new one on the decisions index page (`decisions/README`).
