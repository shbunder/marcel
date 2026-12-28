# AvatarKit

Draws a member's avatar: a small pixel animal that sits, hops and talks. Each avatar is a **recipe**, a JSON file
that says how the animal is drawn. The app reads the recipe; it does not hold any picture of the animal.

## What is here

- There are fifteen ready-made animals, one recipe each, in `Sources/AvatarKit/Resources/recipes/`:
  giraffe, elephant, rhino, lion, tiger, duck, frog, axolotl, crocodile, narwhal, hedgehog, raccoon, owl, bat, unicorn.
- The short code of an avatar is its animal's name, for example `giraffe`. `AvatarLook(code:)` gives an avatar for
  one of the fifteen and nothing for any other code.
- A code the app does not know, an old code, or a recipe that breaks a rule gives the **stand-in**: a gold canvas with
  two square eyes and two blue buttons. It is never saved, so a member without an avatar is offered one of the fifteen.

## The recipe

- `"version": 1` is the only version read. Any other version is refused.
- The body is pixel parts (`group` head, body or shadow; `tag` ear, tail or wing) that movement uses.
- `"accessory"` is one object: `kind` is one of `scarf`, `bandana`, `bow`, `hairbow`, `flower`, `beanie`, with a
  width `w` (4 to 16) and a place `x`, `y`.
- A piece with `"hair": true` is hair. An eye may run over hair (owner, 2026-12-21); nothing else may.
- `"words"` is what VoiceOver reads for the avatar.

## Rules every avatar keeps

The reader refuses a recipe that breaks one of these. Each has a test in `AvatarRuleTests`:

- Nothing is cut off, standing or hopping.
- The animal is one piece, with no loose bits.
- The eye sits on one surface and stands out from it (contrast at least 3). Hair may lie under the eye as well
  (owner, 2026-12-21, decision a369969c2a40); nothing else, and never the outline, the shadow or empty space.
- The main colour stands out on the dark background `#262425` (contrast at least 3).
- At least 10 pixels of accessory show.

## Files

| File | What it holds |
|---|---|
| `AvatarLook` | The avatar: its code, its recipe, its colours, the fifteen, the stand-in |
| `AvatarRecipe` | Reads and checks a recipe file |
| `AvatarAnimals` | The parts every avatar is built from: face, mouth, paws, twitches |
| `AvatarArtist` | Draws a look as a picture, from its recipe or as the stand-in |
| `AvatarColours` | The colour maths and the palette |
| `AvatarBrain` | The temperament and the moves, from the code (same code, same avatar on every phone) |
| `AvatarWords` | An avatar in words, for VoiceOver |
| `LivingAvatarView` / `AvatarStillView` | The moving and the still avatar on a screen |

## Tests

- `AvatarRecipeTests`: every bundled recipe reads; broken recipes give the stand-in; an old or unknown code gives the stand-in.
- `AvatarRuleTests`: the rules above, over all fifteen.
- `SnapshotTests`: pinned pictures of each animal, light and dark, standing and hopping, and two contact sheets
  (`ready-made-15-light.png`, `ready-made-15-dark.png`). To record new pictures, run with `AVATARKIT_RECORD=1`, look at
  them, and commit them.

Run from `src/ios/AvatarKit`: `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer swift test`.
