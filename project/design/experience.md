# Marcel: the experience on the iPhone

Written 2026-12-12. This is the design to build towards, not a description of what exists.
The backend parts that exist today are marked **(works today)**. Sources for each pattern are
in [`../research/notes/assistant_ux_sota.md`](../research/notes/assistant_ux_sota.md).

## The idea in five lines

- Opening the app opens **the conversation**. There is no chat list and no tab bar.
- Marcel's work shows as **one quiet line** you can open, not as a flood of steps.
- Anything that needs you arrives as **a card** in the conversation and waits in one "Needs you" list.
- Everything else lives behind **one button**: Today, Activity, Memory, Connections, Family, Settings.
- Marcel **asks before it changes anything**, and you can loosen that per kind of action.

## What we already have

The October 2026 attempt built a native iPhone app: about 42,000 lines of Swift that
have only ever run in the simulator. It is linked at `refs/marcel-src/ios`.

- **Keep:** the design kit (`PixelKit`: colours, fonts, spacing, components), the animated
  giraffe (`AvatarKit`), the Chat screen, the Welcome screen with QR pairing, Settings, and
  the Notebook screen (it becomes Memory).
- **Leave behind:** the Quests, Map and Items tabs and the "buddies" idea. They belong to a
  game-like direction that was dropped in favour of a plain chat look (its ADR-007).
- **Change:** it talks to the old backend over its own REST and WebSocket format and shows
  replies only when complete. The new app speaks AG-UI and shows text as it streams.

## First start

1. **"Where is your family's Marcel?"** Scan a QR code or paste a link. The owner gets this
   from the backend. The app checks it can reach the backend and stores nothing else yet.
2. **Join.** A new person enters a one-time invite from the owner or a parent. Their role
   (member or parent) comes with the invite. The first person to join a new backend is the owner.
3. **"Create your Marcel."** Pick a name, an avatar and a tone (plain, warm, playful). This is
   theirs alone. It can be changed later in Settings.
4. **First win, inside the conversation.** Marcel introduces itself in two lines and offers one
   useful thing right away: "Connect your calendar and I'll tell you what tomorrow looks like."
   No tour, no feature list.

**Works today in the backend:** the owner adds a member with a command, which prints a
pairing link that works once and for 24 hours; the app trades the code in the link for its app
token. The first member added is the owner. Invites from inside the app, and "Create your
Marcel", are not built.

The app token is kept in the iPhone's Keychain. Face ID to open the app is a setting, on by default.

## The conversation

One endless thread **(works today in the backend: one conversation per member, kept on the
server, surviving restarts; the app can load the newest part of it with the time of each
message)**.

- **Your messages** in bubbles on the right, in a soft tint of your avatar's main colour.
  **Marcel's replies** as plain text on the left. Text appears as it is written.
- **The avatar** sits centred at the top, with no line under it and no backdrop. Older
  messages scroll up behind it and go blurry there, soft at the top and sharp again just below
  the avatar; they do not fade away. A small word shows under it only when something is going on:
  answering, out of reach, ran into a problem.
- **Day separators** and a small "new since you were here" marker.
- **Marcel's work as one line:** "Worked 40 s · 4 steps". Small and grey, at the foot of the
  reply, and only when Marcel used a tool; it never sits between your question and the answer.
  Tap to see each step: which tool, on what, with what result. Raw reasoning is never shown.
  Duet's most common complaint is that tool steps flood the chat; this avoids it.
- **When an answer fails**, a plain sentence says so, with "Try again". Your message is kept on
  the phone until you send it again or dismiss it, because the backend keeps nothing of a failed turn.
- **Cards** for anything richer than text: an approval, a "connect this" prompt, a list of
  options, a calendar day, a draft mail. Cards come from a fixed catalogue drawn natively.
- **Results that are things** (a document, a list, a file) get a small card in the thread and
  live in Files, so the thread stays readable.
- **Search** across the whole history, and **jump to a date**. dots launched without search in
  its single thread and reviewers called that its main flaw.
- **"Catch me up"** when you have been away: a short summary where every point links back to
  the message it came from.
- **Input:** text, the system keyboard's dictation, photos and files from the share sheet.
  A hold-to-talk button comes later.
- **A dropped connection does not lose the turn.** Marcel keeps working on the server; the app
  reconnects and shows what happened. **(works today in the backend: the app asks for the
  latest turn again and gets the whole reply; while Marcel is still answering, a second
  message is refused)**

## Behind the one button

A single button (your Marcel's avatar, top centre) slides up a sheet: "Needs you" on top, then
the places below, with Files added between Memory and Connections. A badge on the button shows
how many things need you. There is no tab bar (decided, ADR-015). In version 1 the sheet holds
only "This phone" and "Disconnect this phone"; places appear as they are built.

### Today
One finite daily brief, written once in the morning: what is on, what changed, what Marcel
suggests. Each item has "more like this" and "less like this". Above it, the **Needs you**
list: every open approval and every connection that needs signing in again.

### Activity
Everything Marcel did, newest first. Each line says what, when, **why** (which request of
yours led to it), and whether it can still be undone and for how long. None of Muse, dots or
Duet offers undo; where a service allows it (a calendar event, a draft, a label), Marcel will.

### Memory
What Marcel remembers about you, as a plain list of notes you can read, correct and delete
**(stored per member today; no screen yet)**. When Marcel saves something during a
conversation, a small "remembered" chip appears under the message; tap it to see or remove it.

### Connections
Your sign-ins, each with a status: connected, needs attention, not connected. Tap one to see
in plain words what Marcel may do with it ("read your calendar", "create and change events"),
to switch it between read-only and read-and-write, or to disconnect. Disconnecting offers to
forget what Marcel learned from it.

The app has no screen for any one connection (owner, 2026-12-14). It asks the home server which
connections there are (`GET /connections`, see `src/kit/README.md`) and draws every screen from
that answer with one template: the name, the description, the state, what each tool does in
its own words, and the sign-in form field by field (label, help line, link, hidden or not, the
member's own or one for the whole family). A connection added on the home server shows up in
the app without an app update. Wireframes: page "M3 Connections", screen 0 shows the answer
the screens are drawn from. Proposed additions to that answer, not built: an `icon` (the name of
an Apple symbol, which every iPhone has; without one, or one the phone does not know, a plain
plug) and an `example` per field, shown greyed in the empty field.

### Family (parents and the owner only)
Members, their role, today's and this month's cost per person, and each person's daily limit.
Invites are created here. No conversations, no memory, no content.

### Settings
Your Marcel's name, avatar and tone. Notifications and quiet hours. Face ID. Which backend
this app is connected to.

## Asking first

**(The rule works today in the backend: a tool runs without asking only if the gateway marks
it read-only. Everything else pauses the turn.)**

- The card says what Marcel wants to do, in your words, and shows the real thing: the mail
  text, the event, the file name. Three buttons: **Do it**, **Change it**, **Don't**.
- "Change it" lets you edit the details before it runs.
- A fourth, quieter option: **"Don't ask again for this kind of action."** This is how asking
  becomes less tiring over time. Rules are listed under Connections and can be withdrawn.
- A waiting approval shows as a Live Activity on the lock screen and sends one notification.
- Children's Marcels cannot loosen rules beyond what a parent allows.

## Connecting an account

- **At the moment of need.** When Marcel needs something that is not connected, a card
  appears in the conversation: "To check your calendar I need access to it. [Connect]".
- The sign-in itself happens in the iPhone's own secure sign-in sheet. Marcel never sees the password.
- Before the sheet opens, one screen says in plain words what access is being asked for.
- When a sign-in expires, it shows up under Needs you, not as an error in the middle of a reply.

Signing in is handled by Harry, not by Marcel. What Harry needs for this is listed in
[architecture.md](architecture.md).

## Marcel speaks first, carefully

- One brief a day. Scheduled tasks you asked for. A notification only for: something needs
  your approval, something you asked for is finished, or something time-critical changed.
- A hard daily cap on unprompted notifications, and quiet hours. People drop assistants that
  interrupt often.
- Long-running work shows as a Live Activity with a plain status.

## Family and parental controls, through Marcel

Parents do not get an admin console. They ask their own Marcel:

- "Invite Noor as a member."
- "Set Ben's limit to one euro a day."
- "What did we spend this week?"
- "Ben may use the calendar but not mail."

Each change shows a card first. When a member hits their limit **(the daily limit is enforced
in the backend today)**, their Marcel says so plainly and offers to ask a parent for more.

## On the iPhone itself

- **Live Activities** for running work and waiting approvals.
- **Widgets** for the brief and for Needs you.
- **Action button and share sheet** to start a message from anywhere.
- **App Intents**, so Shortcuts can send Marcel a request. The new Siri is not available to
  consumers in the EU, so the Action button and widgets carry more weight here.
- **Notifications** need a small relay to Apple's push service; the October 2026 attempt has one to reuse.

## Look

- Reads like a calm, very clean messaging app. The pixel avatar is the accent, not the theme.
- Colours follow the member's avatar (decided, [ADR-015](../decisions/ADR-015-the-look-of-the-app.md)):
  your bubble is a soft tint of the avatar's main colour; the send button and the main button
  of a card take the avatar's second colour with dark text, so one thing on the screen draws
  the eye. Everything else is neutral, from the brand set in
  [`palette.json`](palette.json). Before a member has chosen an avatar (welcome,
  pairing), the default pink giraffe's colours stand in. The brand rose stays for the app icon.
- The name a member gives their assistant is used everywhere the app speaks of it. "Marcel"
  stays the name of the app and of the family's home server.
- The app icon is two square eyes, the avatar's own, on the member's main colour. It is not an
  avatar, it keeps the name Marcel for everyone, and it is the same in dark mode as in light mode. A home-screen widget shows the member's own avatar and the name they
  gave it.
- In dark mode the avatar's outline is a shade lighter, so the animal stays whole without a backdrop.
- Answers that are more than text (a day, a place on a map, a small chart, an approval that
  slides up from the bottom) are cards. Wireframes exist; none of it is in version 1.
- Fonts: the system font for everything you read; the pixel font (Silkscreen) only for small labels.
- Spacing and tap targets from the existing kit (grid of 2, 44-point targets).
- Light and dark from the start. Dynamic Type and VoiceOver labels on every control.

## Open questions for the owner

1. ~~Navigation~~ Answered on 2026-12-13: one button and a sheet (ADR-015).
2. ~~Colours~~ Answered on 2026-12-13: colours follow the member's avatar (ADR-015).
3. **Tone presets:** are three (plain, warm, playful) the right ones for your family?
4. **Children:** from what age, and should a child's Marcel start with stricter asking rules?
