# Using the app from the command line

A Claude session (or you) can start the iPhone app in the simulator, read what is on screen, tap, type, scroll and
take pictures, all from the terminal. This is how a session tries the app the way a person would. It works on a Mac
with Xcode, against a stand-in backend on the same Mac. It refuses the everyday simulator, which may be paired with
the live Marcel, so a session pairs a simulator of its own with the stand-in.

## Once: install AXe

```sh
brew install cameroncooke/axe/axe
```

AXe is a free command-line tool that reads the simulator's screen the way VoiceOver (Apple's screen reader) does,
and taps and types like a finger. `src/ios/scripts/hands.py` wraps it, so you rarely call it yourself.

## Each time

Run these from the repo root.

**1. Use a simulator of your own**, so you do not disturb another session's:

```sh
export MARCEL_SIMULATOR="Marcel App Test"
```

It must already exist: make it once in Xcode (Window > Devices and Simulators), under that exact name. A name that
does not exist is refused, and nothing is made for it. `hands.py` stops with a message when none is set, or when it is "Marcel Dev": that is the
simulator `make run` uses, and it may be paired with the live Marcel. Only one simulator at a time: the laptop is
short on memory.

**2. Start the stand-in backend** in a second terminal, or in the background:

```sh
cd src/agent && uv run python -m tests.support.stand_in_backend
```

It is the real marcel-agent with the tests' stand-in model: it costs nothing and always answers
`Heard <n>. Last: <what you typed>`. It makes a family of one, Tess, in a new empty folder, has no connections,
listens on `127.0.0.1:7466` (`--port` to change it), and prints the link that pairs the app:

```
Pair the app with: http://127.0.0.1:7466/pair#<code>
```

The folder goes when the backend stops. To keep its data, name an empty folder yourself with `--folder`.

Copy the whole link, `http://` included. If you opened it in Safari in the simulator, copy it with Share, then Copy
(Share is under the "More" button, the three dots). Safari's address bar leaves out `http://`, also in what you copy
from it, and the app then refuses the link with "That is not a Marcel pairing link." A family's real link starts with
`https://`, which Safari keeps. `hands.py` cannot read the Share sheet: take a screenshot to find Copy on it.

Never pair the app with the live Marcel or use the owner's link or token for testing.

To see what the app does with something that arrives while it is in the background, go to the home screen
(`axe button home --udid <the simulator's id>`) and add a job's note to the conversation of the running stand-in. Its
folder is in the second line it prints:

```sh
cd src/agent && uv run python -m tests.support.stand_in_backend --folder <its folder> --add-note "The bins go out tonight."
```

To try a member's several phones (MAR-306), pair a second simulator as Tess with the owner's command on the
stand-in's folder, and start each app with its own stand-in push address, since a simulator gets none from Apple:

```sh
cd src/agent && MARCEL_DATA_DIR=<its folder> MARCEL_PUBLIC_URL=http://127.0.0.1:7466 \
  uv run python -m marcel_agent.members another-phone tess
xcrun simctl launch <the simulator's id> com.shbunder.marcel -MarcelNoLock -MarcelPushAddress b2b2…b2
```

The stand-in has no key from Apple: each notification it would send is a line in `<its folder>/pushed`, with the
address of the phone it is for. Hand it to that simulator with `xcrun simctl push` to see it arrive.

To see the app while Marcel is still answering, hold the answers back: 0 lets nothing of an answer come, 1 only its first
words ("Heard 1."). Remove the file to let them go on.

```sh
echo 0 > <its folder>/held
```

To see Marcel ask the phone something, put "my calendar" in a message: the stand-in then asks the phone for the calendar,
and answers as always once it has heard. With "where I am" it asks for the place.
What the phone last answered is in `<its folder>/phone-said`.

**3. Drive the app** with `hands.py`:

| Command | What it does |
|---|---|
| `python3 src/ios/scripts/hands.py launch --fresh -- -MarcelNoLock` | Builds the app, starts the simulator, installs and opens it. `--fresh` removes it first, so it starts at the welcome screen. After `--` come the app's own switches (`src/ios/README.md`, "Development switches"); `-MarcelNoLock` skips Face ID |
| `… hands.py screen` | What VoiceOver reads on screen, one element a line, with the point to tap it: `Button "Connect" (201, 386)`. A table row is one line. A line with `[0 by 0 points: a tap cannot reach it]` is a control with no size. The keyboard shows as one line. `--json` gives everything AXe sees, including what VoiceOver does not read (a table's hidden cells) |
| `… hands.py tap "Connect"` | Taps the element with that label. A field without a label is found by its text, such as its grey example. Part of a label is enough when only one element has it. A straight `'` also finds a curly `’`. Waits up to 10 seconds for it to appear (`--timeout`); if it never does, it says so and prints the screen |
| `… hands.py type "Hello"` | Types into the field that has focus. Tap the field first |
| `… hands.py wait "Heard 1."` | Waits until the words are on screen, up to 10 seconds (`--timeout`) |
| `… hands.py scroll up` / `scroll down` | Moves the screen by about a quarter |
| `… hands.py screenshot <file.png>` | Saves a picture of the screen |
| `… hands.py stop` | Shuts the simulator down. Do this when you are done |

Every command exits with 0 when it worked and 1 when it did not, so a list of them stops at the first problem.

## An example: from a fresh install to a first answer

```sh
hands() { python3 src/ios/scripts/hands.py "$@"; }
hands launch --fresh -- -MarcelNoLock
hands tap "Type the link"
hands tap "Link to your family's Marcel"   # the link field
hands type "http://127.0.0.1:7466/pair#<code>"
hands tap "Connect"
hands tap "A golden giraffe with chestnut patches and a bow"   # "Create your Marcel", step 1 of 3: the look
hands tap "Continue"
hands tap "Continue"                  # step 2, the name
hands tap "Start talking"             # step 3, the tone
hands tap "Don't Allow"               # iOS asks about notifications
hands tap "Message to Marcel"
hands type "Hello from the tester"
hands tap "Send"
hands wait "Heard 1. Last: Hello from the tester"
hands screenshot first-answer.png
hands stop
```

A pairing link works once. For another run from a fresh install, start the stand-in backend again for a new link.

## The twenty-four fixed journeys

Twenty-four journeys through what a member does most, and what would hurt most when broken. A tester runs them after each
landing that changes the app. One command runs them all, from the repo root:

```sh
make -C src/ios journeys
```

Before you run it:

- **Install four things:** Xcode, AXe ("Once: install AXe" above), `uv`, the tool that runs the backend's Python
  (`brew install uv`), and `ffmpeg`, which the bounce journey uses to make its pictures of a spring back
  (`brew install ffmpeg`). In a fresh copy of the code, `uv` first downloads the backend's libraries by itself, so the
  first journey needs the internet and takes longer.
- **Skip the steps under "Each time".** The journeys choose their own simulator and start their own backends. If you
  did step 1 in this terminal, run `unset MARCEL_SIMULATOR` first, or they run in "Marcel App Test".
- **"Marcel Dev" may stay on.** The journeys do not touch it, and they pass next to it. Any other simulator that is on
  may belong to another session: do not shut it down, but wait until that session is done, because the laptop is short
  on memory.
- **Never two runs in one simulator.** Every copy of the code uses "Marcel Journeys", so two sessions that run the
  journeys at once get in each other's way. Tried: started together, the second stopped with "Unable to boot device in
  current state: Booted". Started a little later, the first failed because the app would not open, then shut the
  simulator down, and the second failed too, after three minutes. Wait for the other run to end. If you cannot wait, give yours a simulator of
  its own, which must already exist (see "Use a simulator of your own" above):

  ```sh
  MARCEL_SIMULATOR="Marcel MAR-57" make -C src/ios journeys
  ```

It builds the app, then plays each journey and says for each whether it passed:

```
PASS   1 first-answer         From a fresh install to a first answer (17 s)
FAIL   5 out-of-reach         A message the home server never got can be sent again (52 s)
      "Heard 1. Last: Are you there" is not on screen after 10 s.
      On screen:
      …
      Picture: src/ios/.build/journeys/05-out-of-reach.png
…
22 of 24 journeys passed.
```

A journey that fails says which step, prints what was on screen, and leaves a picture. It exits with 1 when any
journey failed. All twenty-four take about twenty minutes.

The last one, `in-dutch`, starts the app as on a phone set to Dutch (`-AppleLanguages (nl)`) and walks from pairing
to a first answer, "Your Marcel", Look and name, This phone, Connections and a message that could not be sent. On each
screen it fails on any English text from the app's catalogs, and keeps a picture of it in
`src/ios/.build/journeys/in-dutch/` for whoever reads the Dutch. iOS's own questions and the keyboard stay in the
simulator's language, and the stand-in model answers in English: neither is the app's text.

- **Its own backend for each journey.** Each one starts a new stand-in backend on a free port, in a new empty folder,
  and stops it afterwards. Its log is next to the pictures, in `src/ios/.build/journeys/`. Nothing touches the
  family's live Marcel, and no real model is used.
- **Its own simulator.** "Marcel Journeys", which must already exist (make it in Xcode once), unless `MARCEL_SIMULATOR` names another. It refuses
  "Marcel Dev". It shuts the simulator down at the end (`--keep` leaves it running).
- **Out of reach on purpose.** Between the app and the backend sits a small relay. Closed, nothing answers on its port,
  as when the home server is unreachable. The backend keeps its data, so the message can be sent once it opens again.
  The relay can also keep the answers back: the backend gets the message and the app does not know.
- **iOS asking about notifications** gets "Don't Allow" whenever it comes. No journey is about notifications.

| Command | What it does |
|---|---|
| `make -C src/ios journeys JOURNEYS="comes-back 9"` | Only these, by name or number |
| `python3 src/ios/scripts/journeys.py --list` | Where each starts, what it does and what must be on screen |
| `python3 src/ios/scripts/journeys.py --no-build` | Uses the app as it was last built |

| # | Journey | Starts | Does | Must be on screen |
|---|---|---|---|---|
| 1 | first-answer | The app never installed | Copy a message with the link, tap Paste once, "Create your Marcel" as offered, say "Hello from the tester" | First Marcel's two lines, "Hi, I'm Marcel, your own assistant. …" with a pointer to Connections, then "Heard 1. Last: Hello from the tester" |
| 2 | refused-links | The app never installed | Type a link with a made-up code, then a plain-http link to another machine | "This link no longer works. Ask for a new one." with the link still in the field, then "This link starts with http://, which is not safe. Ask the person who runs Marcel at home for a link that starts with https://." |
| 3 | your-own-marcel | Just paired | Take one of the three other animals, name it Juno, choose Playful, tap the avatar | "Message Juno…" in the field and "Hi, I'm Juno, …" as the first message; "Your Marcel" shows Juno, "Look and name" with that animal and "Behaviour, Playful" |
| 4 | comes-back | In the conversation | Say "Remember this", close and open the app, say "And this"; type "Not sent yet", go to the home screen, a job's note arrives, tap the icon | Both earlier lines, then "Heard 2. Last: And this"; after the icon the note "The bins go out tonight.", and "Not sent yet" still in the field |
| 5 | out-of-reach | In the conversation | The home server goes out of reach; say "Are you there"; it comes back; tap "Try again" | "That didn't work. Your message is kept on this phone…" and "Can't reach Marcel at home…", which goes away by itself while the message stays, then "Heard 1. Last: Are you there" |
| 6 | kept-after-restart | In the conversation | The home server goes out of reach; say "Do not lose me"; close and open the app | The message, "That didn't work…" and "Try again" |
| 7 | rename | In the conversation | Avatar, Look and name, Name: Pip, Save, Back; close and open the app; say something | "Your Marcel" under the name Pip, "Message Pip…" before and after, then an answer |
| 8 | connections | In the conversation | Avatar, Connections, Back, Back | "No connections yet. The person who runs Marcel at home adds them." (the stand-in has none); the first Back shows "Your Marcel" again, the second the conversation |
| 9 | disconnect | In the conversation | Avatar, This phone, check the home server, Disconnect this phone, Disconnect; close and open the app | The backend's address beside Home server, then the welcome screen, also after opening again; the backend lets the phone in no longer |
| 10 | find-old | In the conversation | Say "The very first note" and 9 more, scroll up, go to the home screen and back; close and open the app, scroll up | The first note is still in sight on coming back; after opening again it is out of sight, then it and its answer come into sight |
| 11 | closed-while-sending | In the conversation | The home server goes out of reach; say "Nora has swimming at five"; close and open the app before it gives up; the home server comes back; tap "Try again". Then say "And bring a towel" while no answer gets back to the app; close and open the app | The message, "That didn't work…" and "Try again", then "Heard 1. …". The second message once, with "Heard 2. …" and without "That didn't work" |
| 12 | opened-out-of-reach | In the conversation | Say "Nora has swimming at five"; the home server goes out of reach; close and open the app; the home server comes back. Once more, and say "Are you back" before it comes back; tap "Try again" | "Heard 1. …" with "Can't reach Marcel at home…", which goes away without touching anything. The second time "Heard 1. …" too, then "Heard 2. Last: Are you back" |
| 13 | left-during-an-answer | In the conversation | Say "Think about Saturday" while answers are held back; go to the home screen and tap the icon; close and open the app; half the answer comes; to the home screen and back; the rest comes | "answering" and the message, once, every time; then the message above its answer |
| 14 | stop-a-reply | In the conversation | Say "Tell me a long story" while the answer is held after its first words; tap "Stop"; say "A short one then"; close and open the app | Stop in place of Send while it answers; "Heard 1." with "You stopped this reply." under it, Send again, then "Heard 2. Last: A short one then"; after opening again the stopped reply is still there, and never its rest; each time the greeting and the message once |
| 15 | phone-answer-lost | In the conversation | Say "What is in my calendar"; the home server goes out of reach while iOS asks about the calendar and the reminders; refuse both; the home server comes back; tap "Try again". Then say "And in my calendar tomorrow"; close and open the app while iOS asks again; refuse it; tap "Try again"; close and open the app | Each message once, with "That didn't work…" and "Try again"; then, once, above "Heard 1. Last: What is in my calendar" and "Heard 2. Last: And in my calendar tomorrow" |
| 16 | where-you-are | In the conversation | Ask "Is it dry where I am" with the location refused; ask with it allowed, without a position; ask while iOS's location service does not respond; ask with a position while iOS's service for town names does not respond | The phone tells Marcel within 15 seconds: not allowed; no position, twice; the position with an unknown place. After each, Marcel's answer |
| 17 | find-then-hand-off | In the conversation | Anna, Hanna and Bob in the simulator's contacts. Say "Find Anna" with the contacts refused; then, allowed, "Text Anna I am late"; come back to the app from Messages | The phone tells Marcel it may not see the contacts; then Anna Aerts and her number, and nobody whose name is not Anna; then that it opened a message to her, not sent. Messages shows "I am late", unsent. After each, Marcel's answer |
| 18 | bounce-past-the-end | In the conversation | Say 14 notes; then, at slow, medium and fast speeds, drag the list 300 points past its end and let go, the last three after a scroll up first; the spring back is recorded each time | Each run rests where it rested before the drag, and its last frame is the list at rest again. Every frame of the spring back is kept under `src/ios/.build/journeys/bounce`, with a sheet of them |
| 19 | read-out-of-reach | In the conversation | Say "The very first note" and 9 more; the home server goes out of reach; close and open the app, scroll up; the note "The bins go out tonight." reaches the conversation; the home server comes back, goes out of reach; close and open the app | The newest messages with "Can't reach Marcel at home…"; the first note and its answer after scrolling up, still in sight once the home server is back; after opening again the new note, once |
| 20 | asked-first | In the conversation, with a backend whose connection asks first | Say "Mail Ann about Dinner on Friday"; close and open the app; tap Send twice; close and open the app. Mail Bob while no answer gets back to the app, close and open the app. Mail Cas and tap No. Mail Dee with a subject written to trick the question, tap No | "Needs your yes" with the whole mail, also after opening again; "Sent." and "You said yes." with one mail sent; Bob's mail sent once; "All right, I did not send it." with "You said no."; the tricky subject as one quoted value; two mails sent in all |
| 23 | in-dutch | The app never installed, on a phone set to Dutch | The link copied, then "Plak", "Create your Marcel" (the golden giraffe), say "Hallo van de tester", open "Your Marcel", Look and name, This phone, Connections, then say "Ben je daar" while the home server is out of reach | Each screen in Dutch, with no English text of the app's catalogs on it; a picture of each under `src/ios/.build/journeys/in-dutch` |
| 24 | memory | In the conversation | Say "Remember that Tess likes tea"; close and open the app; tap the "Remembered" mark, then "Show in the conversation"; avatar, Memory, the note, "Forget this", "Forget"; close and open the app, Memory again; back to the conversation and tap the mark | The mark under the answer, read as "Remembered: Tess likes tea", also after opening again; the note says it was learned "In the conversation"; "Show in the conversation" goes back there; after Forget "Nothing remembered yet.", also after opening again; the mark then opens "This note is no longer in your memory." |

"In the conversation" means: a fresh install, paired with a new stand-in backend through `-MarcelPairingLink`, through
"Create your Marcel" as offered. A problem a journey finds in the app becomes a ticket with the steps to repeat it.
The journeys are in `src/ios/scripts/journeys.py`; `test_journeys.py` tests the runner without a simulator.

## Why AXe

- **AXe** works step by step from the command line, reads the screen as VoiceOver does, and needs nothing added to
  the app. Kept.
- **`xcrun simctl`**, Apple's own simulator command, installs and opens the app and takes pictures, and
  `hands.py` uses it for that. It cannot tap, type or read the screen.
- **XCUITest**, Apple's UI test framework, needs a UI test target in the Xcode project and a compiled test for every
  step, so a session cannot look and decide what to do next. Not used. (Xcode 27.2 does list
  the simulators, so it could run if a later step wants fixed journeys in Swift.)

## Good to know

- A system question, such as notifications or location, belongs to iOS, not to the app. `screen` shows it, and
  `tap` answers it like any button.
- The stand-in model uses no tool, except when the words above make it ask the phone for the calendar or the place. The
  model library's own stand-in (`MARCEL_MODEL=test`) calls every tool; tried here, it set off three iOS questions
  and the turn failed. Do not use it for this.
- `src/ios/scripts/test_hands.py` and `test_journeys.py` test `hands.py` and the journeys' runner without a
  simulator. `make -C src/ios check` runs them (`make -C src/ios test-scripts` on its own). `check` also runs the
  tests inside the simulator, so it first needs a simulator chosen, for example `make -C src/ios check SIM=<udid>`
  (`src/ios/README.md`, "The simulator").
