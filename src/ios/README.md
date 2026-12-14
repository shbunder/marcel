# The iPhone app

The app builds, runs in the iOS simulator and talks to a real marcel-agent: it pairs with a pairing link,
loads the conversation so far, and shows Marcel's replies as they are written. It has two screens: the
welcome screen and the conversation.

Swift 6, SwiftUI, iOS 18 or later. It needs a Mac with Xcode. Nothing else has to be installed.

## What is here

```
Marcel.xcodeproj    the app project: one target, `Marcel`
Marcel/App/         the app itself: start-up, and which screen shows (3 files)
Marcel/Chat/        the conversation screen (package MarcelChat)
Marcel/Welcome/     the welcome screen and the Face ID lock (package MarcelWelcome)
MarcelCore/         what the app knows about its backend (package MarcelCore)
PixelKit/           the design kit: colours, fonts, components (see PixelKit/README.md)
AvatarKit/          the animated giraffe (see AvatarKit/README.md)
Config/             the app's Info.plist additions (the app icon)
Tools/SimTestRunner/  a small program that runs the tests inside the simulator
scripts/simulator.py  finds the simulator to use, or makes it
```

Each folder with a `Package.swift` is a Swift package with its own tests. The app target has no tests of its
own, so everything worth testing lives in a package.

## Commands

Run them from the repo root.

| Command | What it does |
|---|---|
| `make -C src/ios app` | Builds the app for the simulator |
| `make -C src/ios run` | Builds, starts the simulator, installs the app and opens it |
| `make -C src/ios run-demo` | The same, but with stand-ins and no backend: starts in the conversation with one message sent (see "Development switches") |
| `make -C src/ios screenshot` | Saves a picture of what the simulator shows and prints where |
| `make -C src/ios reset` | Removes the app from the simulator, so the next run starts at the welcome screen |
| `make -C src/ios test` | Builds and runs the tests of every package, inside the simulator |
| `make -C src/ios test-MarcelCore` | One package's tests. Also `test-PixelKit`, `test-AvatarKit`, `test-MarcelChat`, `test-MarcelWelcome` |
| `make -C src/ios check` | `app`, then `test` |
| `make -C src/ios stop` | Shuts the simulator down |
| `make -C src/ios clean` | Deletes everything that was built |

Everything that is built goes into `src/ios/.build/`. Git ignores it (`src/ios/.gitignore`).

### The simulator

The first command that needs a simulator makes one called **Marcel Dev**: an iPhone 17 on the newest iOS version
that is installed. The app and all tests use it. To use another one: `SIM=<its id> make -C src/ios test`.

`make run` also tries to open the Simulator app so you can see and tap the phone. On a Mac whose Xcode has no
Simulator app, the app still runs but there is no window. Use `make screenshot` to see it.

### Why the build looks unusual

On the owner's Mac, Xcode's own "build and test on a simulator" does not work: the installed simulator is older
than Xcode's iOS version, and Xcode then offers no simulator to build for. The Makefile goes around that:

1. **The app** is built for "any simulator" (`xcodebuild -target Marcel -sdk iphonesimulator`), then installed
   with `xcrun simctl`.
2. **The tests** of each package are built with the Swift package tool for the simulator.
3. **Running the tests** is done by `Tools/SimTestRunner`, started inside the simulator. Apple's own test runner
   may not use the Keychain there; this one may, so the Keychain test is real.

Opening `Marcel.xcodeproj` in Xcode and pressing Run has not been tried in this repository.

## The two screens

**Welcome.** Shows on first start. Scan a QR code or paste a pairing link. A link looks like
`https://<backend address>/pair#<one-time code>`. Plain `http` is accepted only for a backend on the same
machine (`127.0.0.1` or `localhost`). Anything else is refused with a plain sentence. The simulator has no
camera, so paste the link there.

**The conversation.** A plain background, and the avatar centred at the top. Your messages on the right, in a
soft tint of your Marcel's main colour (the pink giraffe's `#e57fab` until "Create your Marcel" exists); the send
button and "Try again" take its second colour, `#49d1ae`. Marcel's
replies as plain text on the left, appearing word by word. When Marcel used a tool, one small grey line at the
foot of the reply says so: "Working · 5 s · 1 step" while it lasts, "Worked 6 s · 1 step" after; tap it to see the
steps. A small grey word under the avatar shows only when Marcel is not simply there: "answering", "out of reach",
"ran into a problem". "Today", "Yesterday" or the date stands small and grey above the first message of each
day. While a reply is arriving you can type the next message but not send it.

The member's assistant has the name they gave it (ADR-018): "Message Juno…" in the empty field, "Juno" for
VoiceOver on the avatar, "Juno is out of reach" when a message was not answered. Until the backend says otherwise
it is Marcel. "Marcel" stays the name of the app and of the family's home server: the welcome and lock screens,
"the person who runs Marcel at home", "Marcel's server".

Tapping the avatar opens a sheet with "This phone" (the backend's address, and since when it is paired) and
"Disconnect this phone", which forgets the token and the address and goes back to the welcome screen. The app
also goes back there by itself when the backend no longer knows the phone's token.

After pairing, the app asks for Face ID or the phone's passcode when it opens, and again after five minutes
away. A phone without a passcode is never locked.

## How the app talks to the backend

All of it is in `MarcelCore`, with URLSession only.

- **Pairing.** `POST <backend>/pair` with the code after the `#`. The token that comes back goes to the Keychain;
  the backend's address, the time of pairing and the member's assistant (`assistant: {name, tone}`) go to the app's
  settings. A backend that does not send `assistant` means Marcel. A used or old link shows "This link no
  longer works. Ask for a new one."
- **The conversation so far.** `GET /conversation?limit=50` when the app starts and whenever it comes back from the
  background. What it loads replaces what is shown, because the backend's message ids differ from the ones used
  while a reply streamed in. It also brings the assistant's current name and tone (`assistant`); a new name shows at
  once and is kept with the pairing for the next start. The app keeps the tone but does not use it yet.
- **A message.** `POST /agent`, read as AG-UI events (`AGUI.swift`). The reader is a plain function over the
  event lines and is tested on streams recorded from a real marcel-agent (`MarcelCore/Tests/MarcelCoreTests/Fixtures`).
- **A dropped connection.** When the stream stops before the turn is over, the app asks `GET /agent`, which replays
  the turn from its first event, and the replay replaces the half reply. It tries five times over about half a
  minute. If the latest turn on the backend is an earlier one, the message never arrived.
- **A message Marcel did not answer** (the turn failed, the backend was out of reach, Marcel was still busy with an
  earlier message) leaves the conversation and is kept on the phone, in the app's settings. Under it, on Marcel's
  side: "That didn't work. Your message is kept on this phone, so you can try again.", a "What happened" that shows
  the backend's own sentence, "Try again" and "Dismiss". At the daily spending limit (code `daily_limit`) the
  backend's sentence shows instead, without "Try again". It survives a restart. Disconnecting the phone forgets it.
- **A reply still being written** when the app starts or comes back (the backend says `"running": true`) is
  followed with `GET /agent` as it arrives; the conversation is loaded again once it is complete.
- **A long silence** while a tool runs is fine: the backend sends `: still working` every 15 seconds, which the
  app skips. 45 seconds without any line at all counts as a dropped connection.
- **An approval** (Marcel wants to do something that needs your say-so) shows as the sentence "Marcel wants to do
  something; approvals come later." Approvals are a later story.

## Development switches

For development and screenshots only. They are launch arguments, which a person opening the app cannot set, and
the code that reads them is left out of release builds (`Marcel/App/AppStart.swift`).

| Argument | What it does |
|---|---|
| `-MarcelDemo` | Stand-ins, no backend: already paired, not locked, a short conversation, one message sent by itself. Nothing is stored. `make run-demo` passes it |
| `-MarcelPairingLink <link>` | Pairs with this link at the welcome screen, as if it had been pasted. Real pairing |
| `-MarcelSay <text>` | Sends this message once the conversation has loaded |
| `-MarcelShowSheet` | Opens the sheet behind the avatar at once |
| `-MarcelNoLock` | No Face ID or passcode, for a simulator nobody can type into |

To try the app against marcel-agent on the laptop: add a member with `MARCEL_PUBLIC_URL=http://127.0.0.1:7420`
(see `docs/getting-started.md`), start it, then
`make -C src/ios run ARGS="-MarcelNoLock -MarcelPairingLink http://127.0.0.1:7420/pair#<code>"`. Plain `http` is
accepted only for a backend on the same machine.

## Tests

`make -C src/ios test` runs 225 tests in five packages:

| Package | Tests | What they cover |
|---|---|---|
| PixelKit | 49 | Every component's look, contrast, fonts, Markdown, accessibility, the member's colours |
| AvatarKit | 30 | Animation timing, states, sharp pixels, the avatar's look, no frame drawn to its edge |
| MarcelCore | 98 | The pairing link, pairing against a pretend backend, where the token goes, reading recorded event streams, the conversation so far, reconnecting, unsent messages, the assistant's name |
| MarcelChat | 39 | Sending, the reply growing, tool steps, one reply at a time, reconnecting, reloading, a failed message kept and tried again, signed out, day lines, the failure line, the assistant's name |
| MarcelWelcome | 9 | The lock, and the look of the welcome and lock screens |

Some tests compare a drawn picture with a saved PNG (in `__Snapshots__` folders). The PNGs match one simulator
version, iOS 26.4.1. On another version those tests stop and say so. After a deliberate change to how something
looks, record new pictures with `make -C src/ios record-PixelKit` (or `record-AvatarKit`,
`record-MarcelWelcome`), look at them, and commit them.

There is no picture test of the conversation screen yet, and no test that taps through the app.

## Where it came from

The October 2026 app (linked at `refs/marcel-src/ios`, about 42,000 lines) was the source.

**Brought over**

- `PixelKit`, as it was, minus three components (see below). Fonts and their licence texts included.
- `AvatarKit`: the view, the animation timing, the bundled giraffe.
- From the old welcome package: the welcome screen, the QR scanner, the Face ID lock.
- From the old chat package: only small view pieces (the bubble row, the reply row).
- The Keychain token store, the test runner, and the project file, trimmed to one target.

**Written new**

- `MarcelCore`: the message type, `ChatTransport` and its real and canned versions, the pairing link reader, pairing.
- The conversation's model and screen in `Marcel/Chat`, and `Marcel/App`.
- `Makefile` and `scripts/simulator.py`.

**Left behind**

- The link to the old backend (`MarcelKit`): its generated client, its local database, its live stream, push keys.
- The screens for quests, the map, items, the notebook and settings, the look picker, and "Meet your helper".
- From the old chat: cards, approvals, mentions, reply quotes, the side chat, projects and the helper picker.
- From `PixelKit`: `QuestCard`, `ArtifactCard` and `PixelTabBar`.
- From `AvatarKit`: fetching an avatar per helper from the old backend.
- The notification extension, the push entitlement and the push relay setting.

**Known differences from the design**

- All three screens follow ADR-015: the plain neutral background of the brand set, your bubble in a soft tint of
  your Marcel's main colour, and what you tap to act ("Sign in", "Unlock", send, "Try again") in its second colour
  with dark text. Every screen reads these from one setting (`memberLook`, set in `Marcel/App/RootView.swift`); until
  "Create your Marcel" exists it is the pink giraffe's `#e57fab` and `#49d1ae`. Links in Marcel's replies are
  underlined in the text colour. The brand rose is left for the app icon.
- The giraffe is a bundled picture sheet (`AvatarKit/Sources/AvatarKit/Resources/marcel-giraffe*.png`), with a
  dark version whose outline is lighter. It thinks, works on its laptop while a tool runs, and talks while the words
  arrive. Avatars drawn by code are a later story.
- The home-screen icon is a set of loose PNGs, so there is no dark or tinted icon.
