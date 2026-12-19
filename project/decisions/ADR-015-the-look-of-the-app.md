# ADR-015: The app is one clean conversation, coloured by the member's own avatar

Date: 2026-12-13 · Status: decided by the owner, on wireframes. Partly replaced by
[ADR-022](ADR-022-a-bar-for-what-is-active-settings-behind-the-avatar.md) (2026-12-17): there is now a bar under the
chat, the avatar opens a page instead of a sheet, and the colours are a guideline a member may break on request. Changed the same
day: buttons take the avatar's second colour, where the first version gave them the main colour.

This answers the two open points of [ADR-007](ADR-007-native-app-chat-first.md): navigation and colours.

## Decision
- **The avatar is the one button.** It sits centred at the top of the conversation, with no line
  under it, no name beside it and no backdrop. Older messages scroll up behind it and go blurry
  there, as under the top bar of the Claude app; they do not fade away. Tapping it slides up a sheet with "Needs
  you" and the places (Today, Activity, Memory, Files, Connections, Family, Settings). There is
  no tab bar. A small status word shows under the avatar only when Marcel is not simply there:
  answering, out of reach, ran into a problem.
- **Colours follow the avatar, and one of them pops.** Every avatar has a main colour and an
  opposite second colour. The member's own words (the message bubble) are a soft tint of the main
  colour: half way to the background in light mode with dark text, 70% of the way to the
  background in dark mode with light text. What the member taps to act (send, "Try again", "Do
  it") takes the second colour, with dark text. One thing pops per screen; everything else
  stays neutral.
- **Marcel's work is one small grey line at the foot of a reply** ("Worked 6 s · 2 steps"),
  shown only when a tool was used. Tapping it lists the steps. It never sits between the
  question and the answer.
- **In dark mode the avatar's outline is lighter:** 30% of the way from its near-black outline
  to its main colour.
- **A message that failed is kept on the phone** until it is sent again or dismissed. It is kept from before the first
  try, so closing the app meanwhile does not lose it (MAR-98, 2026-12-18).

## Why
- The owner asked for a very clean screen and preferred the avatar on top, as in Meta's Muse.
- The owner wanted two colours that fit together to set the mood, and a third that draws the eye
  to what can be tapped. The avatar already carries both: its main colour and its second colour.
- An avatar can have 22 main colours and 23 second colours. Dark text on the soft tint measures
  9.3:1 or better on all of them, and 6.8:1 or better on every second colour. White text on a
  full colour never passes (2.7:1 at best), and white text on the brand rose is 3.9:1, under
  the 4.5:1 needed for text.
- On a dark background the avatar's outline disappeared and the animal fell apart. The lighter
  outline keeps it whole without a backdrop tile.
- The research (`project/research/notes/assistant_ux_sota.md`) names "summary first, detail on
  demand" as common practice, and both hiding the steps and flooding the chat with them as
  mistakes. No published test compares the variants.
- The backend keeps nothing of a failed turn, so "Try again" only works if the phone keeps the message.

## What we gave up
A tab bar with Chat, Today and Activity: one tap closer to those two places, but always on
screen and taking room from the conversation. And one fixed brand colour for every member:
simpler to build, but the owner wants the app to feel like each member's own Marcel.

## Changed on 2026-12-17
The owner stepped away from the pink giraffe and approved the two square eyes for both the app icon and anyone who
has no avatar yet, and left the colour open to us. It is **gold** (`#ebc141`, dark outline `#372108`), with blue
buttons (`#8faffc`).
- Gold is warm, belongs to no animal in particular, and the eyes stand out on it more than on the five other colours
  compared (8.8:1; today's pink 5.8:1). Dark text on the blue button measures 7.1:1.
- Teal and turquoise were set aside because their buttons turn pink again.
- **One icon for every member.** It no longer follows the avatar's colour, so the 22 built-in icons below are not made.
- Built: the icon. Not built: the two eyes as stand-in (AVATAR-RECIPE). Until then the pink giraffe below stands in.

## What follows
- The design kit needs two colours per member: the main colour, with a soft tint derived from
  it for the bubble, and the second colour for buttons. Until a member picks an
  avatar, they have the pink giraffe (main `#e57fab`, second `#49d1ae`).
- Every animal must show its second colour, or a member's buttons have a colour that is nowhere
  on their avatar. The frog now shows it on its feet, the crocodile on its toes, and the bat
  only on the edge of its wings.
- Once a member has chosen an avatar, its colours are used throughout the app (the owner, on
  2026-12-13). Before that, on the welcome and pairing screens, the default pink giraffe's
  colours stand in. The brand rose in `project/design/palette.json` cannot carry a button (it
  fails 4.5:1 with dark and with white text), so it stays for the app icon only. The neutral
  colours come from that palette.
- A member may give their assistant its own name, and that name is then used everywhere the app
  speaks of it (the owner, 2026-12-14). "Marcel" stays the name of the app and of the family's
  home server. How the assistant learns its name is board item ARCH-3.
- The app icon is not an avatar. It is two square eyes, "like the real avatar" (the owner,
  2026-12-14): the avatar's own eye, two pixels wide and three tall with a white light at the
  top right, drawn twice as large on a 20 by 20 pixel grid (across 3, 4, 6, 4, 3; down 7, 6, 7).
  Twenty, because an iPhone draws the icon at 60, 120 and 180 pixels and 20 divides all three.
  The ground is the member's main colour, the eyes are that avatar's dark outline colour, the
  light stays white. Cheeks in the second colour were drawn and set aside: the owner leans to
  the eyes alone. It keeps the name Marcel for everyone. One built-in icon per main colour: 22.
- Every avatar has that same eye, so the icon is true for all of them (the owner: "make sure
  all avatars have those eyes"). Six of the nine already had it. In the avatar prototype the
  frog's eye lost a pixel of height, the axolotl's small eye became the full one, and the
  crocodile lost its coloured eyelid.
- The icon is the same in dark mode as in light mode. A separate dark version was drawn and the
  owner found it creepy. The app gives the iPhone the same picture for both, so the iPhone does
  not make a dark one of its own.
  An iPhone lets an app switch only between icons built into it, and shows a notice when it
  does, so the icons are made by a script and built in. The name under the icon cannot change.
- A home-screen widget shows the member's avatar and the name they gave it. An app cannot place
  a widget itself, so the app shows how to add it.
- The Swift avatar needs a dark-mode drawing, and a test that its outline stays visible on the
  dark background.
- In version 1 the sheet holds only "This phone" and "Disconnect this phone". Places appear as
  they are built.
- The wireframes are a private page outside this repository; ask the owner for the link.
