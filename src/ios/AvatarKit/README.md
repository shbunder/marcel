# AvatarKit: the avatar

Three ways to show an avatar:

- `LivingAvatarView` draws any avatar from its short code, alive. The app shows this one.
- `AvatarStillView` is the same avatar as one still picture: in a list, on a button, in the app switcher.
- `AvatarView` plays the pink giraffe from a sprite sheet (one picture holding every frame). No screen uses it any more.

## Avatars drawn by code

`AvatarLook(code: "giraffe-00k8-0jeq")` is an avatar: one of nine animals, a temperament and two opposite colours.
The same code is the same avatar on every phone. `AvatarLook.shuffled()` makes a new one; `shuffled(keeping:)` keeps
the animal or the colours. `look.main` and `look.second` are the two colours the app takes from it (ADR-015).

`LivingAvatarView(look:state:box:)` shows it. The avatar does not repeat a fixed loop. It breathes, blinks, glances
around and dozes off when left alone, and its temperament decides how often. It reacts to a tap when the screen counts one up in `taps`.

`look.inWords` says it in words, "A pink giraffe with teal spots", and `look.shortName` "pink giraffe". Screens find the
member's own avatar in the environment (`\.memberAvatar`); until one is picked it is `AvatarLook.pinkGiraffe`.

| File | Contents |
|---|---|
| `AvatarLook` | The code, the shuffle |
| `AvatarColours` | The two colours and the shades made from them, light and dark |
| `AvatarAnimals` | How each of the nine animals is drawn |
| `AvatarFaces` | Eyes, brows, mouths and the marks beside the head |
| `PixelCanvas`, `AvatarArtist` | Drawing one pose |
| `AvatarBrain` | Which pose, moment by moment |
| `AvatarWords` | An avatar in words, and the pink giraffe |

Rules every avatar keeps, each with a test in `AvatarRuleTests`:

- Nothing is ever cut off. An animal is designed in a 32 by 32 box on a 42 by 42 canvas; a pixel that would fall
  outside is counted, and the test fails on one.
- Every movement lands on one 120 ms beat.
- Every animal has the app icon's eye at rest: 2 wide, 3 tall, a white pixel at the top right.
- An eye is never covered, and a floating mark never touches the animal. Only the drop of sweat does: it sits on the
  temple.

The drawings come from a web prototype the owner approved, kept outside this repository. `Fixtures/prototype.json`
holds its answers: colours, temperaments, and checksums of drawings and movements. `PrototypeTests` fails if the
Swift avatars differ from them. After a deliberate change to a drawing, replace the numbers that changed with the
ones the test reports, once the new drawing has been looked at.

## The bundled giraffe

- **Use.** `AvatarView(state:size:)`, or `AvatarView(state:box:)` for a box of any size.
- **States.** `AvatarState`: `idle`, `thinking`, `working(n)`, `needsYou`, `done`, `reading`, `error`,
  `talking`, and `mood(name)` for any other loop in the sheet. A loop the sheet lacks plays `idle`. The chat plays
  `working(1)` (typing on a laptop) while a tool runs, and `talking` while the words arrive.
- **VoiceOver** says the state with the name: "Marcel is thinking".
- **Timing.** `AvatarPlayer` picks the frame for a moment in time. A state change waits for the current frame to
  end, then the new loop starts on its first frame.
- **Sharp pixels.** `AvatarSize` is 24, 32, 44 or 120 points. The sprite is drawn at the largest whole number of
  screen pixels per sprite pixel that fits, so every sprite pixel stays a crisp square.
- **Pausing.** The animation pauses off screen and in the background. With Reduce Motion the avatar
  shows each state's first frame and does not move.

### The sheet

`Sources/AvatarKit/Resources/marcel-giraffe.{png,json}`, and `marcel-giraffe-dark` with a lighter outline: 48 frames
of 42 by 42 pixels, and the loops that name them. The web prototype drew them from the code `giraffe-00k8-0jeq`; a
test checks that `AvatarArtist` draws the same giraffe.

## Tests

Run with `make test-AvatarKit` from `src/ios`. `SnapshotTests` draws each state's first frame at every size and
compares it with `Tests/AvatarKitTests/__Snapshots__/`; it also checks that every drawn pixel is exactly one
sprite pixel. Record again with `make record-AvatarKit`. The timing tests use a fixed table
(`Fixtures/timing-sheet.json`), and one test uses a second sheet (`Fixtures/fox-tangerine-cheerful.*`) that has
fewer loops.
