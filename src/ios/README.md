# The iPhone app

The app builds, runs in the iOS simulator and talks to a real marcel-agent: it pairs with a pairing link,
loads the conversation so far, and shows Marcel's replies as they are written. It has the welcome screen, "Create your
Marcel", the conversation, and the connection screens and Settings behind the avatar.

It is written in Swift 6 and SwiftUI for iOS 18 or later. To build it you only need a Mac with Xcode.

## What is here

```
Marcel.xcodeproj    the app project: one target, `Marcel`
Marcel/App/         the app itself: start-up, and which screen shows
Marcel/Chat/        the conversation, the connection screens, "Create your Marcel" and Settings (package MarcelChat)
Marcel/Welcome/     the welcome screen and the Face ID lock (package MarcelWelcome)
MarcelCore/         what the app knows about its backend (package MarcelCore)
PixelKit/           the design kit: colours, fonts, components (see PixelKit/README.md)
AvatarKit/          the avatars, drawn and moved by code (see AvatarKit/README.md)
Config/             the app's Info.plist additions (the app icon)
Tools/SimTestRunner/  a small program that runs the tests inside the simulator
scripts/simulator.py  finds the simulator to use, or makes it
scripts/hands.py      taps, types and reads the screen in the simulator (docs/testing-the-app.md)
scripts/strings.py    checks that every text the app shows has Dutch ("Languages")
scripts/journeys.py   the seventeen fixed journeys through the app, on top of hands.py (docs/testing-the-app.md)
```

Each folder with a `Package.swift` is a Swift package with its own tests. The app target has no tests of its
own, so put code that needs tests in a package.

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
| `make -C src/ios test-scripts` | The tests of `scripts/hands.py` and `scripts/journeys.py`, no simulator needed |
| `make -C src/ios journeys` | The seventeen fixed journeys through the app, against stand-in backends (docs/testing-the-app.md) |
| `make -C src/ios strings` | Fails for any text the app shows without Dutch (see "Languages") |
| `make -C src/ios test-dutch` | The tests that read the screens in Dutch, as on a phone set to Dutch |
| `make -C src/ios check` | `app`, `strings`, `test-scripts`, `test`, then `test-dutch` |
| `make -C src/ios stop` | Shuts the simulator down |
| `make -C src/ios clean` | Deletes everything that was built |

Everything that is built goes into `src/ios/.build/`. Git ignores it (`src/ios/.gitignore`).

### The simulator

The first command that needs a simulator makes one called **Marcel Dev**: an iPhone 17 on the newest iOS version
that is installed. `make run` uses it, and so do `make screenshot`, `make reset` and `make stop` when you have not
chosen one. It may be paired with the live Marcel, so the tests never use it:

- `scripts/hands.py` and the journeys refuse to run unless you chose one.
- `make test`, `make test-<package>`, `make boot` and `make check` stop with a message unless you chose one. They
  start no simulator and build nothing first.

To choose, do one of these:

- `make -C src/ios test SIM=<its id>`, or `export SIM=<its id>` first. The id is the simulator's UDID.
- `export MARCEL_SIMULATOR="Marcel App Test"`, or a name of your own, given in the shell or on the command line. The
  simulator must already exist under that exact name; a name that does not exist stops the command, and nothing is made.

Either form works for every command here, `test` included. A choice you make wins over "Marcel Dev".

`make land` runs `make -C src/ios check` on the Mac that lands the work. That Mac must choose a simulator first, for
example with `export MARCEL_SIMULATOR="Marcel App Test"`, or the check stops with the message above.

`make run` also tries to open the Simulator app so you can see and tap the phone. On a Mac whose Xcode has no
Simulator app, the app still runs but there is no window. Use `make screenshot` to see it.

### Why the build does not use Xcode's test command

On the owner's Mac the installed simulator is older than Xcode's iOS version, and Xcode then offers no simulator to
build for. The Makefile works around that:

1. The app is built for "any simulator" (`xcodebuild -target Marcel -sdk iphonesimulator`), then installed
   with `xcrun simctl`.
2. The tests of each package are built with the Swift package tool for the simulator.
3. `Tools/SimTestRunner` runs the tests inside the simulator. Apple's own test runner has no access to the Keychain
   there and this one does, so the Keychain test uses the real Keychain.

Tried on 2026-12-22 (MAR-148), on the branch after merging origin/main at 8a9fd3e8 (MAR-211), on a Mac with Xcode
27.3 (27C47) and the iOS 27.2 simulator runtime (`iOS-27-2`) installed. Apple's own `xcodebuild test` was run inside
each package folder with `-scheme <package>` (`xcodebuild` takes no package path), on the simulator "Marcel MAR-148
Test" (iPhone 17, iOS 27.2):

- **AvatarKit**: 66 tests, all passed.
- **PixelKit**: 53 tests, all passed. On 2026-12-21, before MAR-211, six picture tests failed against the iOS 26.4.1
  references. MAR-211 re-recorded them on iOS 27.2.
- **MarcelCore**: 221 tests, 2 failed, both `KeychainTokenTests.testTheKeychainStoreRoundTripsReplacesAndDeletes`,
  with `KeychainError(status: -34018)` (`MarcelCore/Tests/MarcelCoreTests/KeychainTokenTests.swift:29` and
  `MarcelCore/Sources/MarcelCore/TokenStore.swift:66`). This test must use the real Keychain, and under `xcodebuild
  test` it cannot: -34018 is `errSecMissingEntitlement`. This is the reason `Tools/SimTestRunner` exists.
- **MarcelChat**: 326 tests, all passed.
- **MarcelWelcome**: 21 tests, all passed.

So the standard command does not replace the workaround yet, because of the Keychain test. Nothing was removed:
`Tools/SimTestRunner`, the Makefile and the rest of this README are as they were.

Opening `Marcel.xcodeproj` in Xcode and pressing Run has not been tried in this repository.

## The screens

**Welcome.** The first start shows two buttons, "Scan the code" and "Paste the link". The first opens the camera, and
the second shows a field with a "Connect" button. "Back" returns to the two buttons. If pairing fails, the reason
appears on the same step and a pasted link stays in the field. A link looks like
`https://<backend address>/pair#<one-time code>`. Plain `http` is accepted only for a backend on the same
machine (`127.0.0.1` or `localhost`). For any other link the app explains why it can't use it. The simulator has no
camera, so paste the link there. VoiceOver calls the field "Link to your family's Marcel".

**Create your Marcel (AVATAR-3).** Shows once, straight after pairing, to a member who never picked an avatar. Three
steps. The avatar: "Shuffle" draws another animal in other colours, "Keep this animal" or "Keep these colours" holds one
of the two, and three others can be taken instead. The name, at most 30 letters. The tone (plain, warm or playful), each
with the same answer said its way; VoiceOver reads each as one button ("Plain. Short and to the point. For example: …"),
and says "Selected" only for the chosen one. Each step is saved on the backend as it is left (`PATCH /assistant`), so an app
closed halfway loses nothing. When a step cannot be saved, the reason shows and "Do this later" goes on to the
conversation. A second phone, or a backend that does not name the assistant, goes straight to the conversation.

**Settings.** A row in the sheet behind the avatar. It lists your Marcel's avatar, name and tone; each opens the same
choice as above, with "Back" to leave it as it was. Notifications and Face ID (in the wireframe) are not there yet.

**The member's avatar is everywhere:** the conversation, the sheet, the lock, and the cover in the app switcher. Its two
colours are the app's colours. `.memberAvatar(_:)` in `RootView` sets both, once. Until one is picked, and for an animal this
version cannot draw, it is the pink giraffe.

**The conversation.** A plain background, and the avatar centred at the top. Your messages on the right, in a
soft tint of your Marcel's main colour (the pink giraffe's is `#e57fab`); the send
button and "Try again" take its second colour (the giraffe's is `#49d1ae`). Marcel's
replies as plain text on the left, appearing word by word. When Marcel used a tool, one small grey line at the
foot of the reply says so: "Working · 5 s · 1 step" while it lasts, "Worked 6 s · 1 step" after; tap it to see the
steps. A small grey status under the avatar appears only for "answering", "out of reach" and "ran into a problem". It stands on a plate in the screen's background colour, so it reads over a line of text (MAR-108). "Today", "Yesterday" or the date stands small and grey above the first message of each
day. Both are in the pixel font (Silkscreen), in capitals; VoiceOver reads them as normal words. Older messages scroll
up behind the avatar and go blurry there: a band over the top 112 points (counted from below the status bar, and on
behind it) blurs what is behind it and fades out over its last 48 points. The avatar and its word stay sharp. The band
is the system's blur with its tint taken out (`BlurBand.swift`), so with nothing behind it the screen looks plain. While a reply is arriving you can type the next message but not send it.

The member's assistant has the name they gave it (ADR-018): "Message Juno…" in the empty field, "Juno" for
VoiceOver on the avatar, "Juno is out of reach" when a message was not answered. Until the backend says otherwise
it is Marcel. "Marcel" stays the name of the app and of the family's home server: the welcome and lock screens,
"the person who runs Marcel at home", "Marcel's server".

Tapping the avatar opens a sheet, only as tall as what is in it: at the top the avatar and the assistant's name with
a close button, then one card with four rows, each with a small sign and a grey second line. "Connections" (see
below), "Settings", "This phone" (the backend's address, and since when it is paired) and "Disconnect this phone" ("You need a
new link to connect again"). The rows that open something have a chevron. Disconnecting asks first, then forgets the
token and the address and goes back to the welcome screen. The app
also goes back there by itself when the backend no longer knows the phone's token.

**Where the phone is (LOC-1).** Marcel can ask the phone where it is, when a question needs it ("the weather
here"). The turn ends with that question; the app asks iOS (the first time, iOS asks the member's permission), and
sends the answer as the next turn, so the member sees one reply. The answer is the town, the position to about a
kilometre and the time zone. It does not include the street. The app does not store the position or follow it in the
background. Without permission, or without a position within 10 seconds, the answer says so. `PhoneLocator` asks iOS;
`BackendTransport` answers and carries the reply on. When the answer does not reach the backend, "Try again" asks the
phone afresh (see "When the phone's answer does not arrive" below).

**The calendar on the phone (PHONE-1).** The same way, Marcel can ask for the member's calendar and reminders:
from a day (today when left out), for 1 to 31 days, optionally only what contains some words. The phone reads every
account it holds, so iCloud, Google and work calendars come together. The answer has each event's title, start, end,
calendar and place, and the reminders not yet done that are due by the last day or have no date, with times in the
phone's time zone. Notes are searched but never sent. The first time, iOS asks permission for the calendar and for
reminders separately; with neither, the answer says so. `PhoneCalendar` asks iOS, `CalendarPage` makes the answer,
and `ThePhone` sends each question to the part of iOS that knows.

**Notifications (PUSH-1).** Once paired, the app asks iOS once whether it may show notifications, and at every
start gives marcel-agent the address Apple reaches the phone at (`BackendPush`, `PUT /push`). marcel-agent then
announces a reply the app did not show, with the assistant's name and "Answered your message." but without the reply
itself. The app says when it has shown a reply's end (`seen`, `POST /agent/seen` with the turn's run id, PUSH-3); a reply not confirmed
within 10 seconds of its end is announced. The word is sent without waiting for it, so the member can write again at
once. A reply the app let go of when it went to the background is not confirmed; nor is one a phone lost mid-way. A new
message counts as having seen the reply before it, so the turn that asked the phone a question is seen once the
phone's answer is posted. While the app is open nothing is shown, and opening it clears what was announced. A build from Xcode is
reached at Apple's test address, one from TestFlight or the App Store at the main one. `Notifications` does the iOS
side; the entitlement is in `Marcel/Marcel.entitlements`.

**Connections.** The top row of the sheet: a link sign, "Connections", and under it "Your sign-ins", or "1 needs
signing in again" when a sign-in stopped. Tapping it closes the sheet and opens Connections as a full screen. The app
has no code for any one connection: every screen is drawn from the backend's `GET /connections` answer, so a
connection added on the home server shows up without an app update. The screens follow Kairos's design page `design/experience`,
"Building the connection screens (KIT-4b)", word for word:

- **The list**, grouped: Needs you, On, Switch on, Waiting for the owner, Only for the owner, Not for children. Each
  group shows only when it has a connection; rows keep the answer's order. Each row has the connection's icon (an Apple
  SF Symbol; a plain plug when there is none or the phone does not have it). The last two groups are greyed and cannot
  be tapped. The list loads each time it opens and on pull down. While loading: a small spinner. None: "No connections
  yet. The person who runs Marcel at home adds them." Out of reach: an amber box and "Try again".
- **One connection**, per state: off (what it does, how you sign in, "Switch on and sign in"), on (what was given,
  never the values; "Sign in again" and "Switch off"), stopped (when and why, "Sign in again"), waiting for the owner.
  An OAuth connection shows its button greyed: the home server cannot do OAuth yet.
- **The form**, from the connection's fields: each field's label, the example as greyed text, dots for a secret, the
  help line, and "Where do I get the …?" for a field with a link, opened in Safari inside the app. The owner sees the
  family's fields first. A refusal shows the service's sentence in the amber box, empties the secret fields and
  outlines them. After a sign-in that works: the avatar, "<name> is on", and "Back to the conversation".
- **Switch off** asks first, in a sheet: "Keep it on", "Switch off", or "Switch off and forget what Marcel learned".
  The owner of a family connection gets "Switch off for everyone" instead.
- A state or sign-in kind this version does not know shows greyed, last in the list, and its screen says "This version
  of the app cannot switch it on yet." It never stops the list from loading.

What a member types to sign in is sent once. The app does not log or store it, and it clears the fields after a
successful sign-in. After a refusal it clears only the secret fields. If the home server is out of reach, the form
keeps everything so you can try again. Where the design says "Marcel" for the assistant ("Marcel can use it
from now on"), the member's own name for it is used.

Not yet: asking a parent for a connection, "On since <date>", read-only versus read-and-write, and a badge on the avatar
for a stopped connection (the design's "Not now" list).

After pairing, the app asks for Face ID or the phone's passcode when it opens, and again after five minutes
away. A phone without a passcode is never locked.

## Languages

The app speaks English and Dutch, following the phone's language (Settings → General → Language & Region). A phone in
any other language gets English. Each package, and the app target, has a String Catalog, `Localizable.xcstrings`, next
to its Swift files; the reasons iOS shows when it asks a permission are in `Marcel/App/InfoPlist.xcstrings`. The app
tells marcel-agent its language with every request (`Accept-Language`), so the server's sentences come in it too.

How a text gets its Dutch:

- The English in the code is the key, unchanged. A Dutch entry is added for it in the catalog.
- In a package, every text names its bundle, or iOS looks in the app's catalog and shows the English:
  `String(localized: "Try again", bundle: .module)` for a `String`, `Text("Try again", bundle: .module)` for a `Text`.
  Where SwiftUI takes a text without a bundle (`Button("…")`, `.accessibilityLabel("…")`, `Label`, `TextField`), give
  it `String(localized: …, bundle: .module)`. The app target's own texts need no bundle.
- A value inside a text is an interpolation: `String(localized: "Message \(name)…", bundle: .module)` has the key
  `Message %@…`. A number that changes the words (1 step, 2 steps) is a plural in the catalog.
- Dates and numbers are formatted with the phone's locale (`.formatted()`), never a fixed one, except what goes to
  the server.
- Text that is not shown to the member (a log line, a header, words for the model) has `// not shown: <why>` on its
  line, or on the line above a literal over several lines.

`make -C src/ios strings`, part of `make check`, fails for any text without Dutch: an entry in a catalog without it, a
text the compiler marked for translation that is not in its catalog or names no bundle, and English in the code that
is not marked at all. It reads what the last `make app` wrote, so build first. After changing texts:

```
make -C src/ios app
python3 src/ios/scripts/strings.py --sync     # adds the new keys to the catalogs and lists what lacks Dutch
python3 src/ios/scripts/strings.py --fill src/ios/MarcelCore/Sources/MarcelCore/Localizable.xcstrings dutch.json
```

where `dutch.json` is `{"English key": "Dutch"}`; a plural is `{"one": "…", "other": "…"}`, and `null` marks a text that
is the same in every language. Opening a catalog in Xcode works as well.

The Dutch is plain and informal (`je`), as the English is, and reads well in Flanders as in the Netherlands. It runs
about a fifth longer than the English: `make -C src/ios test-dutch`, part of `make check`, runs each package's
`InDutchTests` as on a phone set to Dutch, among them the large-text checks. Every other test runs in English whatever
the simulator's language (`Tools/SimTestRunner` sets it; `MARCEL_LANGUAGE=nl` changes it).

## How the app talks to the backend

All of it is in `MarcelCore`, with URLSession only.

- **Pairing.** `POST <backend>/pair` with the code after the `#`. The token that comes back goes to the Keychain;
  the backend's address, the time of pairing and the member's assistant (`assistant: {name, tone, avatar}`) go to the app's
  settings. A backend that does not send `assistant` means Marcel. A used or old link shows "This link no
  longer works. Ask for a new one."
- **One token, one home server.** Every request takes its token from its own pairing (`Pairing` makes everything that
  sends one). Once the phone is disconnected or paired again, what was made for the earlier pairing gets no token and
  sends nothing, so a token never reaches another home server than its own.
- **The conversation so far.** `GET /conversation?limit=50` when the app starts and whenever it comes back from the
  background, with the icon, a notification or Face ID. A look at the notification centre loads nothing. A load that
  brings nothing new leaves the member where they were reading; something new scrolls into view. What it loads
  replaces what is shown, because the backend's message ids differ from the ones used while a reply streamed in.
  Scrolled to the top, the app asks for the messages before the ones shown, `GET /conversation?limit=50&before=<older>`,
  a page at a time, until the very first message is shown (MAR-107). The member's place does not move when they come
  in above; a page that fails shows a line that asks again. A reload shows the newest messages again, and the older ones
  are asked for again when the member scrolls up. It
  also brings the assistant's current name, tone and avatar (`assistant`); a change shows
  at once and is kept with the pairing for the next start. A load that was overtaken by a change saved on this phone
  does not undo it.
- **When that load fails**, the app tries again by itself: after 1, 2, 4, 8 and 15 seconds, then every 15 seconds.
  Only while it is in front; coming back from the background loads at once and starts the waits over. It also loads
  after the next message Marcel answered, so the earlier conversation is never left out. It tries at the same pace after
  a message that found the home server out of reach, so "out of reach" goes away by itself; the message waits for "Try
  again". What is on screen stays,
  with "out of reach" under the avatar, or "ran into a problem" when a server did answer but with an error. A phone the
  backend no longer knows (401) is not tried again. No copy of the conversation is kept on the phone, so an app opened
  while the home server is out of reach shows an empty conversation until a try works.
- **A message.** `POST /agent`, read as AG-UI events (`AGUI.swift`). The reader is a plain function over the
  event lines and is tested on streams recorded from a real marcel-agent (`MarcelCore/Tests/MarcelCoreTests/Fixtures`).
- **A dropped connection.** When the stream stops before the turn is over, the app asks `GET /agent`, which replays
  the turn from its first event, and the replay replaces the half reply. It tries five times over about half a
  minute. If the latest turn on the backend is an earlier one, the message never arrived.
- **A message Marcel did not answer** (the turn failed, the backend was out of reach, Marcel was still busy with an
  earlier message) leaves the conversation and is kept on the phone, in the app's settings. Under it, on Marcel's
  side: "That didn't work. Your message is kept on this phone, so you can try again.", a "What happened" that shows
  the backend's own sentence, "Try again" and "Dismiss". At the daily spending limit (code `daily_limit`) the
  backend's sentence shows instead, without "Try again". It survives a restart. Disconnecting the phone forgets it,
  and pairing starts with none.
- **Closing the app while a message is being sent.** The message is kept on the phone from before the first try. When
  the app opens again, it shows as above until the backend says otherwise. Each message goes out under an id of its
  own, also used as the turn's run id, and the backend keeps it in the conversation under that id. So the phone lets
  go of it once its turn has ended, or once the backend's newest 200 stored messages hold that id. While Marcel is still answering
  it, it shows in the conversation with the reply.
- **"Try again" never sends twice.** It first looks for the earlier tries in the newest 200 stored messages
  (`GET /conversation?limit=200`), and sends only when none is there and Marcel is not answering. Each try gets a new id:
  the backend takes an id it already holds for a message to answer again, and cuts everything said after it.
- **When the phone's answer does not arrive** (MAR-113): Marcel asked the phone something, and the home server went out
  of reach or the app closed before the answer was posted. The backend then holds the message with an open question
  after it. The app shows the message as not answered, with "Try again", and not in the conversation as well. "Try
  again" does not send the message. It asks the phone afresh and posts only that answer, so Marcel goes on where it
  was and repeats no step. Nothing the phone looked up is kept. If the member says something else first, Marcel
  no longer waits for the phone, and the message stays in the conversation as it is.
  "Dismiss" only lets go of the phone's copy: the backend has the message, so it shows in the conversation at the next
  load.
- **A reply still being written** when the app starts or comes back (the backend says `"running": true`) is
  followed with `GET /agent` as it arrives; the conversation is loaded again once it is complete. The backend adds the
  question to the conversation only then, so until then the app shows its own kept copy above the reply. For a question
  sent from another phone it shows the one the reply's first event carries (`input` of `RUN_STARTED`). The reply Marcel
  was busy with when a new message was refused is followed the same way. Going to the background lets go of it, as of any other reply,
  and coming back loads it.
- **After disconnecting**, an answer that was still under way changes nothing: not the next member's assistant, not
  their messages. Nothing more is asked or sent for the member before.
- **A long silence.** While a tool runs, the backend sends `: still working` every 15 seconds, which the app skips.
  After 45 seconds without any line, the app treats the connection as dropped.
- **Connections.** `GET /connections`, `POST /connections/<id>/sign-in` with `{"values": {...}}` (every field shown,
  nothing else) and `POST /connections/<id>/switch-off` with `{}` or `{"forget": true}`, all with the app token
  (`ConnectionsClient.swift`, `Connection.swift`). marcel-agent passes them on to the family's connection service. 422
  is a refused sign-in with the service's sentence; 400, 403 and 404 show the answer's `error` sentence; 503 or no
  network is "out of reach"; 401 sends the phone back to the welcome screen. The answer is read tolerantly: a missing
  optional part gets a default, an entry without an id is left out, and a secret flag that cannot be read counts as
  secret. These requests use a session that writes nothing to disk.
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
| `-MarcelCreate` | Starts with "Create your Marcel". Meant with `-MarcelDemo`: on a real backend it changes the member's own |
| `-MarcelNoLock` | No Face ID or passcode, for a simulator nobody can type into |

To try the app against marcel-agent on the laptop: add a member with `MARCEL_PUBLIC_URL=http://127.0.0.1:7420`
(see `docs/getting-started.md`), start it, then
`make -C src/ios run ARGS="-MarcelNoLock -MarcelPairingLink http://127.0.0.1:7420/pair#<code>"`. Plain `http` is
accepted only for a backend on the same machine.

## Tests

`make -C src/ios test` runs 687 tests in five packages:

| Package | Tests | What they cover |
|---|---|---|
| PixelKit | 53 | Every component's look, contrast, fonts, Markdown, accessibility, the member's colours |
| AvatarKit | 66 | The nine animals against the prototype's recording, colours, the shuffle, an avatar in words, the live avatar on a screen; for the bundled giraffe: animation timing, states, sharp pixels |
| MarcelCore | 221 | The pairing link, pairing against a pretend backend, where the token goes, reading recorded event streams, the conversation so far and its older pages (`before`), reconnecting, unsent messages, the assistant's name and avatar and changing them, reading the connections answer (the kit's example service, unknown states and kinds, missing parts) and the three connection requests |
| MarcelChat | 326 | Sending, where the conversation stands as it grows (follows new words at the bottom, stays put further up), scrolling long and many answers, plain or with headings, lists and tables, without freezing (a screen that stands still for 20 s ends the run), scrolling up to the very first message page by page, the reader staying in place, a failed page tried again, coming back from the background, the reply growing, tool steps, one reply at a time, reconnecting, reloading, loading again by itself after a load that failed, a failed message kept and tried again, signed out, day lines, the failure line, the assistant's name; the connection list's groups and rows, each connection's screen, the form, signing in through the real screens, refusals, out of reach, switching off, no sign-in value left behind, and the look of the list and the form; the sheet's rows, the blur band's size and fade, and the look of the sheet, the day line and the status word, the sheet and a connection's page at every text size; "Create your Marcel" and Settings: shuffling, keeping, saving each step, out of reach, a slow connection, and their look; pairing, disconnecting, and a change reaching every screen (`PhoneModel`); what VoiceOver reads for the tones and the avatar, and a VoiceOver double tap on them; a reply as VoiceOver reads it (each table row once, a heading only the heading, each link an action of its own sentence) |
| MarcelWelcome | 21 | The lock, the member's avatar on it, the welcome steps (choose, camera, paste, back, a refused link), what VoiceOver reads for the link field, the "No camera here" note at every text size, and the look of each welcome step and the lock screen |

Some tests compare a drawn picture with a saved PNG (in `__Snapshots__` folders). The PNGs match one simulator
version, iOS 27.2. On another version those tests stop and say so. The PNGs were recorded on the iOS 27.2 build
24B8117; the other iOS 27.2 build, 24B91016s, draws the same pictures (its tests pass unchanged). A simulator keeps
the iOS version it was made with, so make a new one for the tests:

    xcrun simctl create "Marcel App Test" com.apple.CoreSimulator.SimDeviceType.iPhone-17 \
      com.apple.CoreSimulator.SimRuntime.iOS-27-2

After a deliberate change to how something
looks, record new pictures with `make -C src/ios record-PixelKit` (or `record-AvatarKit`,
`record-MarcelWelcome`), look at them, and commit them. MarcelChat's pictures (the connection list and form, the sheet, the day line and status word) have no
`record-` command yet: use `SIMCTL_CHILD_MARCELCHAT_RECORD=1 make -C src/ios test-MarcelChat`, then run the tests again.

There is no picture test of the whole conversation screen yet (the blur cannot be drawn outside a real screen).
Tapping through the app is not part of `make check`: seventeen fixed journeys do it on a simulator with `make journeys`,
and a session can tap through it by hand from the terminal. See
[Using the app from the command line](../../docs/testing-the-app.md).

## Where it came from

The October 2026 app (its code is in git history, about 42,000 lines) was the source.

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
  your Marcel's main colour, and what you tap to act ("Scan the code", "Connect", "Unlock", send, "Try again") in its second colour
  with dark text. Every screen reads these from one setting (`memberLook`, set in `Marcel/App/RootView.swift`). Links in Marcel's replies are
  underlined in the text colour. The app icon is the same for every
  member: the two square eyes on gold.
- The avatar thinks, works on its laptop while a tool runs, and talks while the words arrive. The giraffe's old bundled
  picture sheet (`AvatarKit/Sources/AvatarKit/Resources/marcel-giraffe*.png`) is no longer shown by any screen.
- The first conversation does not greet the new member or offer to connect a calendar (wireframe "Create: first").
- The home-screen icon is a set of loose PNGs, so there is no dark or tinted icon.
