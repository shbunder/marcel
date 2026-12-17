# The fifteen ready-made avatars

Chosen by the owner on 2026-12-17, after five rounds of trials in chat. `ready-made-15.png` shows them as
the start screen would group them, each with its chat bubble and button colour and a small night picture.

| Row | Animals |
|---|---|
| Savanna | giraffe, elephant, rhino, lion, tiger |
| Water | duck, frog, axolotl, crocodile, narwhal |
| Night and stories | hedgehog, raccoon, owl, bat, unicorn |

`recipes/` holds one trial recipe per animal. They are the starting point for AVATAR-RECIPE, not its final
format: the app's recipe format is decided in that row. What each one holds:

- `colours.main` and `colours.extra`: the animal's own, natural colours (at most three extra letters, each
  with a darker shade).
- `colours.app`: the app colour, as a wheel angle and one of AvatarPalette's three shifts. The bubble takes
  that hue; the buttons and the accessory take its opposite. The accessory is the button colour about 0.12
  darker and a quarter less intense (OKLCH).
- `face`, `parts`: the drawing, on the shared 32 by 32 grid, with the shared eye. The accessory is already
  placed as parts drawn with the letters `a` and `A`.
- `words`: what VoiceOver says.

The accessory comes from one fixed set, drawn once: scarf (a knot and two fringed ends), bandana, bow,
flower (round, yellow centre), woolly hat and a bow for the head. Neck pieces hang from under the chin.

Lessons from the trials:
- A softened warm button colour (yellow, peach, gold) turns brownish. The elephant's hat went olive and the
  duck's bow brown, so those animals were given other app colours.
- A freehand accessory looks pasted on; one fixed set in one style does not.
- Horns, ears, spots and paws are the animal's own colours; only what it wears takes the button colour.

The trial renderer and its rule checks were scratch scripts and are not kept; AVATAR-RECIPE builds the
real ones in AvatarKit. All fifteen passed the trial's rules: hop, nothing cut off, the eye's contrast,
the animal against the dark background.
