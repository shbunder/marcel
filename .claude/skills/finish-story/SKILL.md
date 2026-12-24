---
name: finish-story
description: Hand a built ticket over for landing - the fast checks of what you changed, planted bugs caught, docs updated. Use when the ticket's code is written.
---
# Hand a ticket over

The full checks, and planted bugs in the files the group changed, run once for a whole group when the
coordinator lands it. Before that, prove your own change:

1. Run the fast checks of what you changed (`make check-agent`, `make check-kit`, `make -C src/ios check`),
   and plant bugs in the files you changed only, for example:
   `make -C src/agent mutation-changed PLANT_IN="marcel_agent/jobs.py"` (the same in `src/kit`).
   For a planted bug that survives, write the test that catches it. Do not exempt it.
2. Update what the change made out of date: `docs/`, in this branch. A Kairos design page that no
   longer says what holds: name it in your report.
3. Commit on your branch, files named one by one, the message starting with the ticket's key. Do not
   push to main.
4. Report it **built** as `how-we-work` says.
