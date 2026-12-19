---
name: finish-story
description: Hand a built story over for landing - fast checks, an independent review, docs updated, branch ready. Use when a story's code is written.
---
# Hand a story over

The builder proves its own story. The full checks, and planted bugs in the files the group
changed, run once for a whole group when the coordinator lands it (`/coordinate`).

1. Run the fast checks of what you changed (`make check-agent`, `make check-kit`, `make -C src/ios check`),
   and plant bugs in the files you changed only, for example:
   `make -C src/agent mutation-changed PLANT_IN="marcel_agent/jobs.py"` (the same in `src/kit`).
   For a planted bug that survives, write the test that catches it. Do not exempt it.
2. Ask the `reviewer` agent (give it the story and the changed files: `git diff origin/main --stat`) and
   the `test-critic` agent (the changed source files and their tests). Run both at once.
3. Fix what is a real problem. Say which findings you did not act on and why.
4. Update what the change made out of date: `docs/`, `project/design/`, a decision with `/adr`.
5. Commit on your branch, files by name, the message starting with the story id. Do not push to main.
6. Report it **built**: the branch, what now works, how it was proven, and what the functional testers
   should try. Then stop: the next story gets a new session.

If landing finds that your branch fails or clashes, you get it back: take in `origin/main`, fix, hand over again.
