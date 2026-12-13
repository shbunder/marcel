# AvatarKit: the avatar

Plays the pixel giraffe from a sprite sheet (one picture holding every frame). Brought from the October 2026 app.
The giraffe is a stand-in: avatars will be drawn by code in a later story.

- **Use.** `AvatarView(state:size:)`, or `AvatarView(state:box:)` for a box of any size.
- **States.** `AvatarState`: `idle`, `thinking`, `working(n)`, `needsYou`, `done`, `reading`, `error`, and
  `mood(name)` for any other loop in the sheet. A loop the sheet lacks plays `idle`. The sheet has no talking
  loop; the chat plays `working(1)` (typing on a laptop) while a reply is written.
- **VoiceOver** says the state with the name: "Marcel is thinking".
- **Timing.** `AvatarPlayer` picks the frame for a moment in time. A state change waits for the current frame to
  end, then the new loop starts on its first frame.
- **Sharp pixels.** `AvatarSize` is 24, 32, 44 or 120 points. The sprite is drawn at the largest whole number of
  screen pixels per sprite pixel that fits, so every sprite pixel stays a crisp square.
- **Quiet when unseen.** The animation pauses off screen and in the background. With Reduce Motion the avatar
  shows each state's first frame and does not move.

## The sheet

`Sources/AvatarKit/Resources/giraffe-rose-professional.{png,json}`: 107 frames of 32 by 32 pixels, and the loops
that name them. It was drawn by a tool of the October app that is not in this repository, so it cannot be redrawn
here.

## Tests

Run with `make test-AvatarKit` from `src/ios`. `SnapshotTests` draws each state's first frame at every size and
compares it with `Tests/AvatarKitTests/__Snapshots__/`; it also checks that every drawn pixel is exactly one
sprite pixel. Record again with `make record-AvatarKit`. The timing tests use a fixed table
(`Fixtures/timing-sheet.json`), and one test uses a second sheet (`Fixtures/fox-tangerine-cheerful.*`) that has
fewer loops.
