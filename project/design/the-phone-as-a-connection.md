# The phone as a connection

What Marcel can reach through the member's own iPhone, and in what order to build it.
Owner, 2026-12-14: "think about the other things we can connect to through the phone, like
contacts, calendar, etc."

## How it works today

`phone_location` (LOC-1) set the pattern. marcel-agent declares a tool it cannot run itself. The
model calls it, the turn pauses, the app answers it and sends the answer back, and the member
sees one reply. iOS asks the member's permission the first time. The answer goes into the
conversation like any tool result, so it is kept and it is sent to the model.

Every phone tool below works the same way. Nothing here needs a password on the home server: the
phone already holds the member's accounts.

## What the phone gives that the home server cannot

- **Every account on the phone at once.** The phone's calendar shows iCloud, Google and work
  calendars together, and the phone's contacts too. The server would need a sign-in for each.
- **Things only the phone knows.** Where it is, the member's steps and sleep, what is on the
  screen right now.
- **Actions the member finishes.** iOS's own message, mail and call screens: Marcel fills them in,
  the member presses send. Marcel never sends on its own.
- **One member's data stays with that member.** Each phone answers only for its own member.

## The limit

A phone tool works only while the member's app is open and the turn is running. A scheduled job
(a morning summary at 07:00) cannot ask the phone. For those, the server's own connections stay
needed: the family calendar through Harry, for example. The two are complementary, not rivals.

## Few, broad tools

Anthropic's advice is a few broad tools, not many narrow ones. So: one tool for each area of the
phone, never one tool for each action.

| Tool | What it does | Changes anything? |
|---|---|---|
| `phone_location` | Town, position to about a kilometre, time zone. Built | No |
| `phone_calendar` | Events and reminders in a date range, or found by a word, from every calendar on the phone | No |
| `phone_contacts` | People found by name: numbers, mail addresses, birthdays, addresses | No |
| `phone_calendar_change` | Add or move an event; add a reminder or mark it done | Yes: the phone shows it and the member confirms |
| `phone_hand_off` | Open a filled-in message, mail or call, or a route in Maps, for the member to send or start | No (the member finishes it) |
| `phone_alarm` | Set an alarm or a timer (iOS 26's own alarms: they ring through Silent mode) | Yes: iOS asks permission once; the member can cancel it |
| `phone_health` | Steps, sleep, workouts and heart rate, as daily totals | No |
| `phone_home` | Lights, plugs and scenes in Apple Home | Yes: the member confirms |

Changes are confirmed **on the phone, by the phone** (ADR-009, "ask first"). The app shows what
will happen ("Add 'Dentist' Tuesday 14:00 to Family?") and answers the tool only after the member
taps yes. That needs no separate approval screen on the server.

The other direction, from the phone to Marcel, is just as useful:

- **"Ask Marcel"** from Siri, the Action button and the share sheet (share a web page, a screenshot,
  a PDF into the conversation).
- **A photo or a scanned document** added to a message (the photo picker needs no permission).
- **A reminder from Marcel** as a notification. A notification the app sets on the phone itself
  needs nothing from the server. One the home server sends goes through Apple's push service,
  which the family's paid developer membership allows.

## Privacy

- What a phone tool returns is kept in that member's conversation and sent to Claude, like
  everything else in it. The tool returns only what the question needs: today's events, not the
  whole year; the contact asked for, not the address book.
- Health data is the most private. It is read only when the member asks about it, never kept in
  memory unless the member says so, and never shown to a parent. Open since ADR-019: answers
  are kept in the conversation, which a parent may read for a member under parental control.
  Either they are left out of what the parent sees, or the member is told plainly that they show.
- A child's phone offers only the tools a parent allows (ADR-014).

## Recommended order

1. `phone_calendar`: "what do I have tomorrow?" is the most asked thing of an assistant.
2. `phone_contacts` with `phone_hand_off`: "text Anna I'm late" (Marcel finds Anna and fills in
   the message; the member sends it).
3. `phone_calendar_change`: the first tool that changes something, and so the first on-phone
   confirmation.
4. "Ask Marcel" from the share sheet, and photos in a message.
5. `phone_alarm`.
6. `phone_health`, `phone_home`.

## Signing note

The app is signed with a paid developer membership (owner, 2026-12-14). Calendar, Contacts,
HealthKit, Apple Home, alarms, push notifications and TestFlight are all available to it.
