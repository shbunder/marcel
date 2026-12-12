---
name: finish-story
description: Close a story properly - all gates, an independent review, docs and board updated. Use when a story's code is written and the owner wants it finished or committed.
---
# Finish a story

1. Run `make check-all`. Every gate must pass, mutation testing included. For a planted bug
   that survives, write the test that catches it. Do not exempt it.
2. Ask the `reviewer` agent to review: give it the story id and the changed files
   (`git status --short`). Ask the `test-critic` agent to judge the tests: give it the changed
   source files and their test files. Run both at once.
3. Fix what they found that is a real problem. Say which findings you did not act on and why.
   Run `make check-all` again if anything changed.
4. Update what the change made out of date: `docs/` if a developer would now do something
   differently, `project/design/` if the design moved, a new file in `project/decisions/` if a
   decision was made (`/adr`).
5. Move the story to "Done" on the board with today's date and one line on how it was proven.
6. Tell the owner, in plain words: what now works, how it was proven, and anything unfinished.
7. Commit only if the owner asks. Stage files by name. The message starts with the story id.
