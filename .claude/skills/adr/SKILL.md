---
name: adr
description: Record one decision in project/decisions/. Use when a choice was made that someone will later ask "why did we do it this way?" about.
---
# Record a decision

Write one file: `project/decisions/ADR-NNN-short-name.md`, with the next free number.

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

Keep it under a page, in plain words. A decision that changes an earlier one gets a new file;
mark the old one "replaced by". Add the new file to the list in `project/decisions/README.md`.
