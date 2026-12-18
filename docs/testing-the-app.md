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

It is made on first use. `hands.py` stops with a message when none is set, or when it is "Marcel Dev": that is the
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

Never pair the app with the live Marcel or use the owner's link or token for testing.

**3. Drive the app** with `hands.py`:

| Command | What it does |
|---|---|
| `python3 src/ios/scripts/hands.py launch --fresh -- -MarcelNoLock` | Builds the app, starts the simulator, installs and opens it. `--fresh` removes it first, so it starts at the welcome screen. After `--` come the app's own switches (`src/ios/README.md`, "Development switches"); `-MarcelNoLock` skips Face ID |
| `… hands.py screen` | What is on screen, one element a line, with the point to tap it: `Button "Connect" (201, 386)`. The keyboard shows as one line. `--json` gives everything AXe sees |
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
hands tap "Paste the link"
hands tap "https://…/pair#…"          # the link field has no label, only its grey example
hands type "http://127.0.0.1:7466/pair#<code>"
hands tap "Connect"
hands tap "This is my Marcel"         # "Create your Marcel", step 1 of 3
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

## Why AXe

- **AXe** works step by step from the command line, reads the screen as VoiceOver does, and needs nothing added to
  the app. Kept.
- **`xcrun simctl`**, Apple's own simulator command, installs and opens the app and takes pictures, and
  `hands.py` uses it for that. It cannot tap, type or read the screen.
- **XCUITest**, Apple's UI test framework, needs a UI test target in the Xcode project and a compiled test for every
  step, so a session cannot look and decide what to do next. Not used. (Xcode 27.2 on the owner's Mac now does list
  the iOS 26.4 simulators, so it could run if a later step wants fixed journeys in Swift.)

## Good to know

- A system question, such as notifications or location, belongs to iOS, not to the app. `screen` shows it, and
  `tap` answers it like any button.
- The stand-in model never uses a tool, so the app is never asked where the phone is or for the calendar. The
  model library's own stand-in (`MARCEL_MODEL=test`) calls every tool; tried here, it set off three iOS questions
  and the turn failed. Do not use it for this.
- `src/ios/scripts/test_hands.py` tests `hands.py` without a simulator. `make -C src/ios check` runs it
  (`make -C src/ios test-scripts` on its own).
