# Marcel: the experience on the iPhone

Written 2026-12-12. This is the design to build towards, not a description of what exists.
The backend parts that exist today are marked **(works today)**. Sources for each pattern are
in [`../research/notes/assistant_ux_sota.md`](../research/notes/assistant_ux_sota.md).

## The idea in five lines

- Opening the app opens **the conversation**. There is no chat list. A bar under the chat holds what is
  active: the conversation, the side chats, and Marcel's work: what it is doing now (its browser
  too) and what it made (decided, ADR-022; not built).
- Marcel's work shows as **one quiet line** you can open, not as a flood of steps.
- Anything that needs you arrives as **a card** in the conversation and waits in one "Needs you" list.
- Setting Marcel up lives behind **the avatar**: its name, look and tone, then Skills, Jobs, Soul, Memory and
  Connections (ADR-022). Family and Settings sit there too.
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
token. Tapped in Messages, the link opens a plain page in the browser that says to paste it in the app. The first member added is the owner. "Create your Marcel" follows pairing, in three
steps: avatar, name, tone. Invites from inside the app, and the first win, are not built.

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

Decided on 2026-12-17 (ADR-022, replacing ADR-015's sheet; not built): the avatar opens a page,
"Your Marcel", for setting it up: the name, look and tone, then Skills, Jobs, Soul, Memory and
Connections. What is active (the conversation, the side chats, Marcel's work and its browser) is in a bar under
the chat. Today the app still has the sheet: the avatar and the assistant's name, then Connections,
This phone and Disconnect. The places below are what the page and the bar will hold. Name, look and tone
are set on "Your Marcel" only; Settings keeps notifications, quiet hours and This phone.

### Soul (decided 2026-12-17, not built)
Who the member's Marcel is, in plain words they can read and change: who it is, how it talks, what
it cares about. Marcel may suggest a change ("use the 24-hour clock: you corrected me twice this
week"); the member adds it or not, and earlier versions are kept. Asking before Marcel sends, buys
or deletes is kept by the home server, whatever the soul says.

### Skills (decided 2026-12-17, not built)
What Marcel can do beyond talking, each in one line, such as drawing a new avatar on request.
Marcel has no skills mechanism yet. On hold until there is a skill a member can switch on or off; until
then there is no Skills row on the page.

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
connections there are and draws every screen from that answer with one template, so a
connection added on the home server shows up without an app update. Never write code for one
connection id. Wireframes: page "M3 Connections" (screen 0 shows the answer they are drawn from).

#### Building the connection screens (KIT-4b)

**Where the data comes from.** `GET /connections`, `POST /connections/<id>/sign-in` and
`POST /connections/<id>/switch-off` on marcel-agent, with the member's app token. The shapes are
in `src/kit/README.md`, "The connection screens". Use the answer's words as they are: `name`,
`description`, each tool's `summary`, each field's `label`, `help`, `example`, and the
`refused` sentence. A state or a sign-in kind the app does not know: show the row greyed with
its description, and on its screen "This version of the app cannot switch it on yet."

**How to get there.** The sheet behind the avatar gets a row above "This phone": a link sign,
"Connections", and under it in grey "Your sign-ins", or, when any connection is stopped,
"1 needs signing in again" (the number counts). Tapping it closes the sheet and opens
Connections as a full screen. Every screen below has a round back button top left; from
Connections it goes back to the conversation.

**Every screen, the same frame.** Plain background. Back button, then the title (large, bold),
then a grey line under it. Group labels are small, grey, in the pixel font (Silkscreen), in
capitals. Rows sit in rounded cards with a thin line between rows. Buttons that matter stand at
the bottom, full width.

**Colours.** The avatar's second colour fills the one button that matters on each screen, with
dark text `#262425` in light and dark mode: "Switch on and sign in", "Connect", "Try again",
"Set up for the family", "Sign in" in a stopped row, "Sign in again" on a stopped connection,
"Back to the conversation", and "Keep it on" in the switch-off sheet. Every other button is
the neutral surface colour with normal text. The main colour is not used on these screens.
Warnings use a soft amber box: background `#fdf0d5`, text `#7d5200` (dark mode `#3f3210`,
`#f8c55a`). The "Needs you" label has a small amber square `#f6aa1c` before it.

**Connections (the list).** Title "Connections", grey line "Only your Marcel uses your
sign-ins." Then groups, in this order, each only when it has a connection, rows in the order the
answer gives:

| Group label | State | Second line of the row | Right side |
|---|---|---|---|
| Needs you | `stopped` | "Stopped on 12 December" (the date of `stopped.at`) | small "Sign in" button |
| On | `on` | the description; "No sign-in needed" when `signIn.kind` is `none` | chevron |
| Switch on | `off` | the description | chevron |
| Waiting for the owner | `waiting-for-owner` | "The owner sets it up for the family first" | chevron |
| Only for the owner | `owner-only` | "For the person who runs Marcel at home" | nothing |
| Not for children | `not-for-children` | "For the adults in the family" | nothing |

A row: the icon (the SF Symbol named by `icon`; `powerplug` when it is null or the phone does
not have it), the name in semibold, the second line in grey. The last two groups are shown at
60% strength and cannot be tapped; VoiceOver says "not available". While loading: the title and
a small spinner. No connections: "No connections yet. The person who runs Marcel at home adds
them." Out of reach (503 or no network): the amber box "Your family's Marcel at home is out of
reach. Try again in a moment." and a "Try again" button. The list loads each time it opens and
on pull down.

**A connection, off.** Title: the name. Grey line: the description. Label "What it does", then
a card with one row per tool: the summary on the left, on the right "Without asking" for each
of `reads` and "Asks you first" for each of `writes` (no card when both are empty). Label
"Signing in", then one row:
- a form: "You fill in", and under it in grey the labels of the fields the member fills in,
  joined "Apple ID and App password" ("A, B and C" for three or more);
- OAuth: "At <name> itself", under it "In a secure window. Marcel never sees your password".

Under the card, with a small lock: "Your sign-in goes straight to your family's Marcel at home
and is kept locked there. The AI never sees it." At the bottom: "Switch on and sign in", which
opens the form. For the owner, when the form has family fields: "Set up for the family". For
OAuth the button reads "Switch on and continue to <name>" but is greyed and cannot be tapped,
with the grey line "Signing in at <name> comes in a later version." above it: the home server
cannot do OAuth yet.

**The form.** Title "Sign in to <name>", grey line: the description. For the owner with family
fields, title "Set up <name>", grey line "Once, for the whole family". When the owner fills in
both kinds, family fields come first under the label "For the whole family", then the member's
own under "Just for you". Each field, top to bottom: its `label` (small, grey), the input
(52 points tall, rounded, surface colour, the `example` as greyed text when empty, dots when
`secret`, no autocorrect, no capitals), then the `help` line (small, grey) when it is not empty.
When the field has a `link`: an underlined text button "Where do I get the <label in lower
case>?", which opens the page in Safari inside the app. Under the fields, with the lock: the
sentence above, or for family fields "You give this once, for everyone. It is kept locked at
your family's Marcel at home. The AI never sees it." At the bottom: "Connect" (family: "Set up
for the family"), greyed until every field has text. While it is sending: a spinner on the
button, fields locked. Only the fields shown are sent, all of them.

**Refused** (422). The same form, with at the top the amber box: the `refused` sentence in bold
with a full stop, then "Check what you filled in and try again." Secret fields are emptied and
get a 2-point amber outline (`#7d5200`, dark `#f8c55a`); other fields keep what was typed. The
button reads "Try again". Any other refusal (400, 403, 404): the amber box with the answer's
`error` sentence. Out of reach: the out-of-reach box above; nothing is cleared.

**Switched on.** The avatar large (126 points) in its hello animation, centred, then "<name> is
on" (bold), then in grey "Marcel can use it from now on." At the bottom: "Back to the
conversation".

**A connection, on.** Title: the name, grey line: the description. "What it does" as above.
Then label "Signed in with": one row per field the member filled in, the label on the left and
on the right "Given" or, for a secret, "Kept locked". The owner also sees label "Set up by you,
for everyone" with the family fields the same way. The values themselves never come back, so
they are never shown. Then two neutral buttons side by side: "Sign in again" ("Change" when the
form has only family fields), which opens the form, and "Switch off". A connection without a
sign-in has no buttons: it is always on.

**Stopped.** Title: the name. Grey line "Stopped on 12 December". The amber box: in bold "<name>
stopped working: <stopped.reason>." then "That happens when a password was changed or
withdrawn." Under it: "Until you sign in again, Marcel cannot use <name>. Nothing was lost." At
the bottom: "Sign in again" (opens the form), and under it a neutral "Switch off".

**Switch off** (a sheet over the dimmed screen, with a close button). Title "Switch off
<name>?". Text: "Marcel stops using <name>, and your sign-in is removed from your family's
Marcel." Buttons: "Keep it on" (closes the sheet), "Switch off" (sends `{}`), "Switch off and
forget what Marcel learned" (sends `{"forget": true}`). For the owner on a connection with
family fields, the text is "You set this up for the whole family. Switching it off switches it
off for everyone, and removes what you filled in from your family's Marcel." and the buttons
are "Keep it on" and "Switch off for everyone" (sends `{}`). After switching off, the screen
shows the connection as the answer now has it.

**Waiting for the owner.** Title: the name, grey line "Not set up yet". Text: "<name> is not set
up for your family yet. The owner does that once, for everyone. After that you can switch it on
here." Then "What it does", then with the lock: "There is nothing for you to fill in." No button.

**Not now.** Asking a parent for a connection (a child sees "Not for children" for now). "On
since <date>" (the answer has no date). Marcel asking to switch a connection on from inside the
conversation (wireframe 9: needs a card from the agent). Signing in with OAuth. Switching a
connection between read-only and read-and-write, "don't ask again" rules, and "this week"
counts. A badge on the avatar for a stopped connection.

### Family (parents and the owner only)
Members, their role, today's and this month's cost per person, and each person's daily limit.
Invites are created here. No conversations, no memory, no content, except for a member under
parental control, read-only by a parent the owner gave that right (ADR-019, not built).

### Settings
Your Marcel's name, avatar and tone **(built)**. Notifications and quiet hours. Face ID. Which backend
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

Marcel is calm (owner, 2026-12-17, ADR-022): it works in the background only on what the member asked
for, and every such piece of work is a job they can see and cancel. No feed, no stream of suggestions.

- One brief a day. Scheduled tasks you asked for. A notification only for: something needs
  your approval, something you asked for is finished, or something time-critical changed.
- A hard daily cap on unprompted notifications, and quiet hours. People drop assistants that
  interrupt often.
- Long-running work shows as a Live Activity with a plain status.

## Family and parental controls, through Marcel

Parents do not get an admin console. They ask their own Marcel:

Open (review of 2026-12-15, the owner's to decide): a pairing link is a key to the family. Made
in the conversation, it passes through Claude and stays in the history, where an instruction
hidden in a fetched page or mail could send it on. The review proposes that invites, parental
control and role changes are made only on the Family page or with the owner's command; Marcel
may propose a limit, which the server shows as a card to confirm; and a child's Marcel is never
offered these tools.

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
  the eye. The second colour is normally the main colour's opposite; that is a guideline, and a
  member who explicitly asks for another colour gets it (ADR-022). Everything else is neutral, from the brand set in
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
