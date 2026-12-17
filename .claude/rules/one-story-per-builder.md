# One story per builder

**Never** build something that is not on the board, however small or obviously useful.
**Never** have more than four stories in building at once, or two that change the same files.
**Never** build in the main folder. Each builder works in its own copy, `.claude/worktrees/<story>`.

**Always** give a new story a new session. Long sessions get slow and forget.
**Always** hand a story over proven by its own tests; the full checks run once per group, when it lands.
**Always** report something you notice outside your story as a finding, and carry on.

**Why:** until 2026-12-17 all sessions shared one folder and waited for each other's half-finished
work. The limit stays because both earlier attempts at Marcel stalled on growth, not on difficulty.
