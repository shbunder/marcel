# The iPhone app

A first shell of the app. It builds, runs in the iOS simulator and shows two screens: the welcome screen
and the conversation. It does not talk to a backend yet. Pairing and Marcel's replies are stand-ins
(see "What is a stand-in").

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
| `make -C src/ios run-demo` | The same, but starts in the conversation with one message sent (see "The demo switch") |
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

**The conversation.** Your messages on the right in rose. Marcel's replies as plain text on the left. The reply
appears word by word. The giraffe at the top shows what Marcel is doing: thinking, writing, or nothing. While a
reply is arriving you can type the next message but not send it.

After pairing, the app asks for Face ID or the phone's passcode when it opens, and again after five minutes
away. A phone without a passcode is never locked.

## What is a stand-in

Two things are fake until later stories. Both sit behind a small interface in `MarcelCore`, so the real thing
replaces one type and the screens do not change.

- **Marcel's replies** (until story APP-2). `CannedTransport` answers every message with the same text, one word
  at a time, and says in that text that it is not connected. The real one will implement `ChatTransport` and
  speak AG-UI to the backend.
- **Pairing** (until story APP-3). `StandInPairingService` accepts any well-formed link without calling the
  backend. The app then stores a made-up token in the Keychain and the backend's address in the app's settings,
  exactly where the real ones will go. The real one will implement `PairingService` and call `POST /pair`.

### The demo switch

For development and screenshots only. `make run-demo` starts the app with the launch argument `-MarcelDemo`.
The app then starts as if paired, skips the lock, and sends one message by itself, so the conversation shows
without tapping. It stores nothing: the next normal start is unaffected.

It cannot be on in a normal start. The app looks only at its launch arguments, which a person opening the app
cannot set. The code is left out of release builds entirely (`Marcel/App/AppStart.swift`).

## Tests

`make -C src/ios test` runs 106 tests in five packages:

| Package | Tests | What they cover |
|---|---|---|
| PixelKit | 39 | Every component's look, contrast, fonts, Markdown, accessibility |
| AvatarKit | 26 | Animation timing, states, sharp pixels, the avatar's look |
| MarcelCore | 21 | The pairing link, pairing and where the token goes, the canned replies arriving in pieces |
| MarcelChat | 11 | Sending, the reply growing, one reply at a time, an empty message, a reply that breaks off |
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

- `MarcelCore`: the message type, `ChatTransport`, the pairing link reader, pairing, the two stand-ins.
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

- Colours are the October app's (rose `#f08aa0` for your bubble), not yet the brand set in
  `project/design/palette.json` (rose `#cc5e76`).
- The giraffe has no "talking" animation. It types on its laptop while a reply is written.
- The home-screen icon is a set of loose PNGs, so there is no dark or tinted icon.
