---
name: story
description: Start work on one story from the board, test first. Use when the owner says to start, pick up or build a story.
---
# Start a story

1. Read `project/board.md`. If a story is already "In progress", continue that one. Otherwise
   take the story the owner named, or the top one under "Next". Never take one from "Later".
2. Read what the story points to in `project/design/` and `project/decisions/`.
3. Say back, in three or four plain lines: what will be true when the story is done, and how
   that will be shown. If you cannot say how it will be shown, ask before going on.
4. Move the story to "In progress" on the board.
5. If the story changes what a member can see or do, the owner's acceptance tests in
   `src/backend/tests/acceptance/` should describe it. Those are protected: propose the new
   test in your reply and wait for the owner to add it or lift the lock.
6. Write the first failing unit test. Run it. Show that it fails for the right reason.
7. Write the least code that makes it pass. Tidy. Repeat from 6 until the story holds.
8. Finish with `/finish-story`.

Anything you notice that is outside the story goes under "Later" on the board, not into the code.
