---
name: coordinate
description: Run Marcel's AI factory as the coordinator - start builders, land finished groups, get them onto the test Marcel, hand them to the functional testers, and turn findings into new stories. Use in the one session the owner talks to.
---
# Coordinate

One session does this and builds nothing itself. The round never stops for one story:

    ready -> building -> built -> landed -> on test -> proven
      ^                                        |
      +------- findings from the testers ------+

1. **Findings first.** Read the new ones and drop doubles. A bug that comes with the steps to repeat it
   becomes a story at once, and so does a clear improvement. Anything that changes what Marcel is, how it
   looks, or what a member is promised goes to the owner first, with a recommendation.
2. **Keep the builders busy.** At most four stories in building, none on the same files. Each gets a new
   session or helper in its own copy, with the story and nothing else. Bugs go before new features.
   Backend and kit stories go to the home server; app stories need the Mac.
3. **Land in groups.** Take built stories that belong together, then
   `make land BRANCHES="story/a story/b"`. It checks them once, together, and puts what passed on main.
   A branch that fails or clashes goes back to its builder. Never fix it yourself. It sees only branches in
   this computer's copy of the repository: fetch a branch built elsewhere first. Bugs are planted only in
   the files the group changed; every file is done at night, so look at that run each morning. A group that
   changes the app lands only on a Mac: anywhere else nothing lands, and nobody is sent back for it.
4. **Put the group on the test Marcel**, never on the family's live one. Name the version.
5. **Hand it to the functional testers**: intelligence and the app. They test that version while the
   builders are already on the next group.
6. **Proven** means the testers found nothing that breaks the story. Only a proven version may go to live,
   and only when the owner agrees, and only from a commit on which a full run on every file has passed.
7. Keep the board up to date at each step. The owner reads only that.

Messages between sessions are for a question that one session can answer and that stops the work. Status
goes on the board, not into messages.
