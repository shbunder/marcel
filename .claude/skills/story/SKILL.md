---
name: story
description: Build one ticket in your own copy of the code, test first. Use when the owner or the coordinator says to start, pick up or build a ticket.
---
# Build a ticket here

Marcel's own steps. The way of working is Kairos's `how-we-work`; the ticket and the design pages
it names are in Kairos.

1. Work in your own copy, never in the main folder:
   `git worktree add .claude/worktrees/<ticket> -b story/<ticket> origin/main`, go there, then
   `make install`. Building app screens: set `MARCEL_SIMULATOR` to a name of your own if another
   session uses the simulator.
2. If the ticket changes what a member can see or do, add the acceptance test in
   `src/agent/tests/acceptance/` that describes it, and name it when you hand over. Never loosen one.
3. Hand over with `/finish-story`.

Never stop or kill a process you did not start yourself: other sessions run checks on the same machine.
