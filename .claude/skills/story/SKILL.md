---
name: story
description: Build one story from the board in your own copy of the code, test first. Use when the owner or the coordinator says to start, pick up or build a story.
---
# Build a story

1. Take the story you were given, or the top one under "Next". Check that no other story in building
   changes the same files. If one does, take another.
2. Work in your own copy, never in the main folder:
   `git worktree add .claude/worktrees/<story> -b story/<story> origin/main`, go there, then
   `make install`. Building app screens: set `MARCEL_SIMULATOR` to a name of your own if another
   session uses the simulator.
3. Read the story, and what it points to in `project/design/` and `project/decisions/`.
4. Say in three or four plain lines what will be true when it is done, and how that will be shown.
   If you cannot say how, report it blocked with your question and stop.
5. If it changes what a member can see or do, add the acceptance test in
   `src/agent/tests/acceptance/` that describes it, and name it when you hand over. Never loosen one.
6. Write the first failing test. Run it. See it fail for the right reason. Write the least code that
   makes it pass. Tidy. Repeat until the story holds.
7. Hand over with `/finish-story`.

Never stop or kill a process you did not start yourself: other sessions run checks on the same machine.

Commit on your branch often. Anything you notice outside the story is a finding for the coordinator,
not a change in your code.
