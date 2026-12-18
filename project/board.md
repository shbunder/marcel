# Board

What is being built, in order. One story is in progress at a time. A story is done when
`make check-all` passes and the line under it says how it was proven.

Milestones are described in [design/product.md](design/product.md).

## In progress

On 2026-12-13 the owner allowed more than one story at a time, and building what is clear
without asking first. In progress:

| Id | Story | Done when |
|---|---|---|

## Next: milestone M1, one real chat on a real iPhone

| Id | Story | Done when |
|---|---|---|
| **FACTORY-2** | The home server is the workshop | Plan: `research/ai-factory-2026-12-17.md`. The coordinator and the backend builders run on the home server, in `tmux` or as `claude remote-control`, not inside a VS Code window (which stops them when it closes, or 3 hours after the laptop sleeps). Done when a builder there lands a story with `make land` while the laptop is closed. Needs the owner at the server once. |
| **FACTORY-3** | One page where the owner follows everything | A private claude.ai page, also on the phone: what needs the owner, each lane and its story, what landed, the findings, the score of the functional tests. Reuses the old build board (`refs/marcel-src/project/board.html`). What a story is stays in git, one file per story; where it stands lives only on the page, so the board stops changing in every commit. Step 1, built 2026-12-17: the page on claude.ai ("Marcel control room"), where only sessions on the laptop can write. Step 2, after FACTORY-2 (owner, 2026-12-18): the page moves to the home server on the owner's own domain for the factory, behind a sign-in only the owner passes, so every session, on the laptop, the home server or in the cloud, posts and reads with its own key. The hostname needs the owner. Done when the owner follows a day from the phone without opening a session. |
| **EVAL-3** | A made-up family to test Marcel's intelligence | Plan: `research/ai-factory-2026-12-17.md`. A kit service with eight connectors (about 60 tools) that remembers what Marcel does, four members, a played member, tasks on five levels, judged by what is true afterwards, pass three times out of three, the same tasks with 8, 60 and 200 tools. At most $50 a week (owner, 2026-12-17). It is the test Marcel's only connection (ENV-1). Done when a nightly score shows on the page. Built so far: mail and calendar (slice 1); contacts with two people called Luca, and the school site of Noor, 15, under parental control: her parents follow her school, read-only, only they report her absent, and she reaches none of the adults' connections (slice 2, 2026-12-18). Thirteen tasks in this world, levels 1 to 4, two kept apart and never used to tune Marcel; the report counts a task only when every run passed. Slice 2's eleven tasks, three runs each: 10 of 11 passed every run (both kept apart did), $1.36. The one failure: Marcel puts the school trip on the day the school site shows and never reads the teacher's mail with the new day. Next: files, shopping, home and bank; a grandparent; a played member; tasks run as Noor once Marcel has a child role (ARCH-2, PRIV-2). |
| **APP-TEST-1** | A tester that uses the app | A session that can tap, type and take screenshots in the simulator; ten fixed journeys against the test Marcel; then exploring as a grandparent, a teenager, a parent in a hurry and a VoiceOver user. Bugs are fixed without asking; changes of look go to the owner as before and after pictures. Done when a problem is found, fixed and shown, without the owner. Step 1, built 2026-12-18 ("hands"): a session starts the app in its own simulator and taps, types, scrolls, reads the screen and takes pictures from the terminal, with `src/ios/scripts/hands.py` on top of AXe (a command-line tool, `brew install cameroncooke/axe/axe`), against a stand-in backend on the laptop (`python -m tests.support.stand_in_backend`: the real marcel-agent with the scripted model). How to: `docs/testing-the-app.md`. Shown by a journey from a fresh install, through pairing and "Create your Marcel", to a first answer on screen. Next: the ten fixed journeys. |
| **TEST-1** | The test of two members' jobs side by side gives the same answer on a busy machine | Found at landing (2026-12-18): `tests/unit/test_job_runs.py::test_one_members_slow_job_does_not_hold_up_anothers_and_each_answer_reaches_its_own_member` waits at most 3 real seconds and failed once with the laptop's load near 100; on its own it passed 5 of 5. It must prove the same thing without depending on how busy the machine is (an event the test controls, not a deadline on the wall clock). The bar does not move: the test is made exact, not looser. Shown by: the test passing while the machine is loaded on purpose, and failing when a planted bug makes one member wait for the other. |
| **INTEL-1** | Marcel checks for a newer answer before it acts on a date | Found by EVAL-3 slice 2 (2026-12-18): in `takes-the-trip-day-from-the-newer-mail`, asked to put Noor's school trip in the calendar, Marcel read only the school site and never the teacher's newer mail with the new day: 0 of 3, twice. Twice it noticed the old day was New Year's Day and still did not look further. Changes how Marcel works, so the owner sees the proposed change first; the fixed instructions stay fixed (prompt cache), so the fix goes in a tool description or a block after them. Shown by: that task 3 of 3 on real Claude, and the other EVAL tasks no worse. |
| **M1-ACCEPT** | The owner chats on his own iPhone | On the real phone, at home and on mobile data: a conversation that continues the next day. 2026-12-14: installed on the owner's iPhone from Xcode, paired with the home server, first message answered at home, and on mobile data with wifi off. Still to show: the conversation continuing the next day. |
| **KIT-10c** | Standard MCP first, Marcel's fields only to tune | Owner, 2026-12-16 (via the Harry session): "really align as much as possible to standard field names and mcp practices ... this way Marcel connectors can work everywhere". The rule: a kit service works correctly in any MCP client that ignores every `_meta` field. Checked against MCP 2025-11-25: every tool sends `title`, all four hints (correct `destructiveHint` on every tool) and `outputSchema` with matching `structuredContent`; Marcel's `_meta` keys keep the `marcel/` prefix (owner, 2026-12-16: the standard advises a reversed domain but does not require one, `marcel/` is not reserved, and Marcel reads these fields only from services in its own settings; a reversed domain once Marcel has a domain of its own); each address sends the standard `icons` (a PNG) beside the SF Symbol name; the service's description goes in serverInfo `title`/`description` and `instructions`, the `experimental` copy kept for tuning. Who may use a connector is already checked by the service on every call, by the caller's role. Kept apart from KIT-10 because it changes what travels between the services; it only adds fields, so the kit and marcel-agent need not move together. Checked on 2026-12-17 against the example service, which now speaks MCP 2026-07-28: every tool already sends a title, all four hints and an output schema. Since 2026-12-17 each address also sends the standard `instructions`: one line per connector there, its name and description. Missing: the standard `icons` (it can send them, but a connector has only the iPhone's symbol name, so where the PNG comes from is for the owner to choose), and a title and description in serverInfo, which the MCP library (FastMCP 4.2.9) has no place for. |
| **MODEL-1c** | The owner may allow a model the price list does not know | From MODEL-1, waiting on the owner: today such a model is refused at the start (BE-16), because the daily limits would count it as free. A setting, off by default, lets the owner allow it knowingly (a model on the family's own server). Every setting must be listed in the committed `.env`, which only the owner edits, so the owner adds `MARCEL_ALLOW_UNPRICED_MODELS=false` there first. Then: the start check lets such a model through with the setting on and logs a warning; tests both ways. |
| **MODEL-1d** | Marcel's own summary when the conversation goes quiet | Step 2 of ADR-021: after about 50 minutes without a message, once about 25,000 tokens have come since the last summary, the server writes the summary while the prompt cache is still warm, so the next message starts short. About 20 minutes where the cache lives 30. Shown by tests with a stand-in clock: a summary after a quiet hour with enough new text, none with too little, none while a turn runs. Checked 2026-12-17, before building: until MODEL-1e only providers other than Claude use Marcel's own summaries, and their prompt cache lives minutes by default (OpenAI keeps it in memory; a 24-hour cache is a setting, `openai_prompt_cache_retention`), so a summary after 50 quiet minutes would be written with the cache cold. Owner, 2026-12-17: build it together with MODEL-1e, when Claude moves to Marcel's own summaries. |
| **MODEL-1e** | Proven on real models, then Claude too | Step 3 of ADR-021, needs an EVAL budget from the owner: three long conversations with planted facts, promises and one booby-trapped mail, each summarised 20 times or more, compared with today's on Claude and on another provider; one long complex task on a 1-million-token model at 30, 60 and 85% of the window; then a week where summaries are written but not used. Then Claude moves to Marcel's own summaries, Claude's stored reasoning no longer sent with kept messages, and the conversation search shows each message's date. |
| **KIT-12c** | The app's settings screen for a connection | A connection's screen lists the member's entries, adds one with a name and a link, renames and removes. Needs a wireframe the owner approves first (quiet, as the other connection screens). Shown by: app tests against recorded answers, then on the owner's phone with Harry's ICS calendars. |
| **KIT-13b** | The owner hears when a connection's background task keeps failing | Replaces the old Harry's Slack alerts. marcel-agent reads each kit service's `/health` every 5 minutes; when a task has had no success for 3 runs in a row, or for 24 hours, the owner's phone is told once, in a fixed text that names the service and task but no error text (it passes through Apple); the error itself is added to the owner's conversation as information. Told once more when it works again. Proposed, for the owner to change: only the owner hears, not the whole family. Shown by: tests with a stand-in service whose `/health` turns failing, then working again: one notice each way, none while it stays the same. |

## Later

**From KIT-13** (2026-12-18)
- A member removed from the family keeps their connector's background tasks running, with their kept sign-in, until the connection is switched off: the kit is never told of a removal.
- A kit service's `/health` answers anyone and shows member ids and the errors connectors write. Fine while it listens on the home server only; before a service is reachable from outside, the owner decides whether member rows go behind the sign-in.
- A sign-in form with only family-wide fields runs its task once per member instead of once for the family.
- Harry gets KIT-13 only with a new kit release (`kit-0.4.0`, with the version number in the kit and the template changed together).

**Any MCP service in Marcel, and a kit service in any MCP client** (owner, 2026-12-16, via the Harry session; for the owner to confirm before it moves up)
- KIT-11 The list of services moves to `~/.marcel/connections.json` (an example file, documented as required); it lists services, not connectors. Services only Marcel uses are reached by their Docker address, with no public hostname. Several plain MCP services, each with its own sign-in in that file: a fixed bearer token from a secret, or MCP's OAuth 2.1; the limit of one gateway goes. Each entry says `trusted: true` or `false`: the MCP standard says a client should not decide on hints from a server it does not trust, so an untrusted service's tools all ask first. marcel-agent follows standard server behaviour: the hints, `structuredContent`, a changed tool list, and a server's requests for input (elicitation) shown to the member in the app. Members sign in by standard means too (elicitation or OAuth), so Claude Code can sign in to a Harry connector without the app; the app's form stays. Overlaps KIT-7: merge them if cleaner. Done when a plain third-party MCP server with a bearer token works in Marcel beside Harry, Harry's tools work from plain Claude Code (sign-in included) ignoring every `_meta`, and marcel-agent's tests cover a server that sends no Marcel fields.

**Backups and planted bugs** (2026-12-17)
- From the OPS-8 review (2026-12-17): when Apple cannot be reached, a notification is logged and
  dropped, as every push is today. A backup alert lost that way is not sent again, though the log
  still has it. A push that must arrive could be kept until Apple takes it.
- KIT-14 (from the Harry session) A backup of a kit service's data folder and its key, which first checks that the key
  opens every kept sign-in, offered by the kit to every family service. Harry has its own in
  `deploy/` for now; marcel-agent's container cannot see a kit service's data.

**Found in the KIT-12 review** (2026-12-17)
- BUG: KIT-12e A plain (not async) check runs on the service's event loop: a form's check (since
  KIT-4) and a list's check (KIT-12). A plain check that fetches a link holds up every other
  member's calls while it waits. Run it in a worker thread, as `client=` already is.

**Where the member is** (owner, 2026-12-14: "Marcel should be able to fetch the location through
the phone, its own GPS")
- LOC-1 Marcel asks the phone where it is, when a question needs it. Server side done
  2026-12-14: marcel-agent declares one fixed tool, `phone_location` (its wording fixed here, so
  the prompt cache holds); when Marcel calls it the turn ends with the call, and the app's answer,
  sent as the next turn's message, lets Marcel carry on. An app that does not answer breaks
  nothing: the next message is answered as usual. `current_time` stays on the server, so the time
  works without the phone. App side built the same day: the app answers it (iOS asks permission
  the first time; the town, the position to about a kilometre, the time zone; nothing kept on the
  phone; "not allowed" or "does not know" otherwise) and posts the answer as the next turn, so the
  member sees one reply. 323 app tests. Still to show: on the owner's phone, "what's the weather
  here?" asks permission once and answers for where the phone is (needs the weather tool to take a
  place: KIT-6).

**Cards and charts in the conversation** (owner, 2026-12-14: "agui / a2ui like graphs are not working yet")
- CARDS-1 Marcel can show a card in the conversation, not only text: A2UI (ADR-005), sent inside
  the AG-UI stream. Marcel gets one broad tool, `show`, that takes an A2UI description; the app
  draws A2UI's basic parts (text, image, rows and columns, a list, a button) in the app's own
  look. Today Marcel can only write a file (it drew a week's weather as a picture in its own
  folder, which the phone cannot open). A card only shows (review, 2026-12-15): Marcel draws it,
  so it must never pass for an approval or a sign-in form. Its buttons only put words in the
  message field, the member still sends them; a card never asks for a password or a code.
- CARDS-2 Charts: a line and bar chart part for A2UI cards (A2UI's basic parts have none), drawn
  by the app with Swift Charts in the app's colours: a week's weather, spending, anything with
  numbers over time.
- CARDS-3 A picture Marcel made (a chart, a drawing) is shown in the conversation and can be
  saved or shared from there.

**The phone as a connection** (owner, 2026-12-14: "contacts, calendar, etc."; plan and order in
`project/design/the-phone-as-a-connection.md`; each works like LOC-1: the phone answers the tool)
- PHONE-2 `phone_contacts` and `phone_hand_off`: find a person; open a filled-in message, mail,
  call or route for the member to send or start. Marcel never sends on its own.
- PHONE-3 `phone_calendar_change`: add or move an event, add or finish a reminder. The phone shows
  what will change and answers only after the member taps yes (ADR-009).
- PHONE-4 "Ask Marcel" from the share sheet and Siri; a photo or a scanned document in a message.
- PHONE-5 `phone_alarm`: an alarm or a timer, with iOS 26's own alarms.
- PHONE-6 `phone_health` (daily totals, only when asked, never shown to a parent) and
  `phone_home` (Apple Home, confirmed on the phone).

**Push notifications** (owner, 2026-12-14, now that the developer membership is paid: "when Marcel
is finished with a task, when Marcel is not open")
- PUSH-1 A reply that finishes while the app is closed sends a notification; tapping it opens the
  conversation at that reply. A turn already runs on to the end on the server when the app closes
  (APP-2). The app gives marcel-agent its push address after pairing; marcel-agent sends through
  Apple's push service with a key the owner makes in the developer account and puts on the home
  server, never in the repository. The notification says only "Marcel answered", not the reply:
  what is in it passes through Apple. No notification when the app is open. The daily cap and
  quiet hours stay with M5.
  Built 2026-12-14: marcel-agent announces a turn that ends with no app following it (a turn the
  app picks up again before the end is not announced); the app asks permission once and gives its
  address at every start; an address from a relinked phone, or one Apple says is gone, is not used.
  2026-12-15: the first try showed nothing. The app kept its connection open in the background, so the
  backend counted a short reply as seen. The app now closes it when it goes to the background, and
  the server logs each notification Apple takes.
  Shown 2026-12-14: the owner's phone gave its address to the home server. Its file there is now
  readable by Marcel only. Still to show: the owner makes the key and puts it on the home server
  (`docs/running-on-a-home-server.md`, "Notifications"), then a reply with the app closed shows
  on the lock screen.

**Context and memory** (owner, 2026-12-14: compact before the cache goes cold, keep the last
messages, search what was compacted; plan and numbers in `project/design/context-and-memory.md`)
- CTX-1 Compact when the conversation goes quiet: after about 50 minutes without a message and
  above about 25,000 tokens, Claude's on-demand compaction on the conversation's own model, with
  the last six exchanges kept word for word and a fixed focus (open promises, people, dates). Needs
  the 1-hour cache (AUDIT-3). For a 100,000-token conversation a pause then costs about $0.32
  instead of $0.80.
- CTX-3 Try Haiku or Sonnet for the summary (about $0.01 instead of $0.08), judged by the real-model
  checks (EVAL-1).

**Memory as files, jobs, dreaming** (owner, 2026-12-14: "isn't memory simply files", scheduled
jobs, a hidden job "dreaming" that cleans up memory; plan in
`project/design/memory-files-and-jobs.md`)
- JOB-3b A list of the member's jobs in the app (review of JOB-1).
- JOB-4 Job runs on a cheaper model and with a much smaller token cap than a turn, marked as jobs in
  the cost report (review of JOB-1). A child's jobs spend the child's daily limit: decide with ARCH-2.
- Every job runs in Marcel (owner, 2026-12-17, via the Harry session: "Jobs run in Marcel. ... Marcel
  can run fixed internal jobs; all other jobs are defined in data, and can be either user-specific or
  family-wide"). The old Harry, with its own scheduler, stopped that day.
- JOB-5 Marcel's own fixed jobs, defined in code. Dreaming (DREAM-1) is one. A morning check ("no
  morning page today", told on the phone) could be another, or follow from JOB-2's announced missed job.
- JOB-6 Family-wide jobs, kept as data in Marcel's data folder beside each member's `jobs.json`
  (JOB-1). To decide: who may add one, who is told, whose daily limit pays.
- JOB-7 The morning page again: at 06:30 Marcel writes it and sends it to the reMarkable, as a family
  or owner job run by the model. Needs the reMarkable and the morning page's tools in Harry first (the
  Harry session's work). Until then there is no morning page; the owner accepted that.
- JOB-2b A job's note is shown twice for a moment (found 2026-12-17 in the MODEL-1f review): between
  storing the note and taking it off the job list, `GET /conversation` shows it stored and as waiting.
  Nothing is stored twice; the next refresh shows it once. Wider on providers other than Claude, whose
  save also writes the model's copy (MODEL-1b).
- Background work such as refreshing a cache is not a Marcel job: it is the connector's own task, on
  the kit's clock (KIT-13, owner, 2026-12-17).
- DREAM-1 Dreaming: once a night, for members who talked that day, a separate run rereads the
  member's notes next to that day's conversation; merges, corrects and removes notes and keeps
  `MEMORY.md` a short index. Yesterday's notes are kept so a dream can be undone. About $0.15 to
  $0.45 per active member per night on Opus; after CTX-0 shows real sizes. The dream reads only
  what the member and Marcel said, not what tools returned (review, 2026-12-15): otherwise health,
  location or mail text could land in the notes that are always shown to Marcel.
- MEM-2 Delete `memory.sqlite.copied` on the home server by 2027-01-15, once the owner has looked
  at the members' `memory/` folders. It still holds notes members later asked Marcel to forget.
- DATA-5 Delete `conversations.sqlite.split` on the home server by 2027-01-15, once the owner has
  seen every member's conversation in the app after DATA-2. Until then it is the only copy of
  conversations that belong to no member, and it is not in the nightly backup. At the same time
  delete `~/marcel-backups/ops7-2026-12-16/`, the owner's conversation from before OPS-7, once he
  has checked it in the app. Both still hold the setup test turns OPS-7 took out.
- DATA-3 Folded into KIT-11 (owner, 2026-12-17): the gateway that needed each member's token is
  retired, and KIT-11 redoes how every service signs in, with its secrets kept apart.
- MEM-3 How a note is written: one subject per note with a one-line description, `MEMORY.md` a
  short index, a date with each fact and its source when not the member. Once in the fixed
  instructions (one cold cache). Then measure, with the real-model checks, whether the file tools
  can replace the memory tools.

**The web** (owner, 2026-12-14: search like Claude Code; act on the web and order things;
passwords filled in by code, never seen by the AI; few broad tools; plan in
`project/design/the-web.md`)
- GATEWAY-END When the older Harry is switched off (KIT-6), remove marcel-agent's support for a gateway
  reached with each member's own token, and its stand-in `tests/pair/gateway.py`. Until then a member
  whose token the gateway refuses cannot chat at all (the turn fails); decide whether that should
  instead go on without the gateway's tools, as an unreachable gateway does.
- WEB-1 Marcel searches the web and reads pages, with Claude's own `web_search` and `web_fetch`
  (run at Anthropic, so nothing on the home network is reached; answers carry their sources).
  After SAFE-1 decides what a turn that read the web may still do without asking; with limits on
  which links may be fetched, on uses and page size, and a switch per member (review, 2026-12-15).
- WEB-2 One `browse` tool in the family's connection service: a browser in its own container
  that reaches a goal by clicking and reading, without signing in. Asks before it submits.
  WEB-2 and WEB-3 go against `design/product.md`'s "not building" list (a browser Marcel drives,
  purchases), which says each needs a decision record after M3: the owner confirms or changes
  that list first (review, 2026-12-15).
- WEB-3 Signing in and buying: the member's site passwords kept by the family's service (KIT-4)
  and typed in by plain code on that exact site only; the AI never sees them. The browser stops
  before paying; the phone shows the basket and total from the shop's own page and the member
  taps Order; a parent's limit per order and month. Needs an ADR first.
- TOOLS-1 Fewer, broader tools: one shell in a sandbox instead of the eight file tools, once
  there is a sandbox. Same rule as WS-2: the shell sees `inbox/`, `work/` and `outputs/` only;
  searching the conversation with a query language opens it read-only (review, 2026-12-15).

**From the harness audit** (2026-12-14, Anthropic's `harness-audit`; the report is kept on the laptop)
- AUDIT-1 Measure, then set, how hard Claude thinks (`effort`): it is not set, so Opus 5.5 runs at
  its new lower default (`medium`) and the fallback model at its own. Needs a small real-model
  check (EVAL-1) at low, medium and high, judged on cost per finished task.
- AUDIT-2 The per-message token cap (400,000) counts the re-sent conversation, which costs almost
  nothing when cached, so late in a long conversation it can stop a normal several-step message.
  Measure from the new usage log how often it fires; then raise it or make it a dollar cap.
- AUDIT-3 The prompt cache lives 5 minutes; a family chat often pauses longer. From the usage log,
  measure the gaps between messages; if most are 5 to 60 minutes, try the 1-hour cache.
- AUDIT-4 The fallback model is tried on every error, also ones it will fail on too, and cannot
  read Opus 5.5's thinking. Narrow it, or use the API's own fallback when the library offers it.
- AUDIT-5 The fixed instructions say "offer to connect it", but Marcel has no tool that connects:
  that is the app's Connections screen. Reword at the next change of the fixed text.

**Test and live backends** (owner, 2026-12-14)
- ENV-1 Two backends on the home server: live (the family's) and test, each with its own data,
  family file, port, public address and connection service (Harry live and Harry test), so a
  change is tried on test before live. The review (2026-12-15) proposes stand-in connections for
  the test backend instead of a second Harry, so nobody keeps a second set of sign-ins: the
  owner's to choose. The test backend has a test member. The app keeps a
  pairing with each; a hidden switch, shown to the family's owner only, moves the phone between
  live and test, and the app shows plainly when it is on test. Live follows tested releases;
  test follows main.
  2026-12-17: the owner agreed to the factory plan (`research/ai-factory-2026-12-17.md`): the test
  backend gets the made-up family's kit service (EVAL-3), not a second Harry, and made-up members only;
  it is deployed after each landing that changed marcel-agent. From the home server session: it needs its
  own compose project name, container name, port (7421), data and backup folders and `.env.local`, no
  nightly backup timer, and a hostname on the Cloudflare tunnel, which only the owner can add.

Not to be started until M1 is accepted. Order within a milestone is not fixed yet.

**M1 follow-ups**
- BE-7 A turn survives a restart of marcel-agent, or at least the member is told it was cut off.
- BE-9 The member can stop a turn that is still running. Since BE-2, hanging up no longer
  stops it, so it keeps spending until it ends.
- BE-12 The pairing link as a QR code the owner can show, so a phone can scan it (asked for by
  the app design: APP-3 says "QR or paste").
- BE-13 A plain page at the pairing link, for a member who taps it in Messages and lands in
  the browser: "Open the Marcel app and paste this link".
- EVAL-1 First run on 2026-12-17 (owner, $10 cap): 34 of 39 passed, $0.34, each task three times.
  All five failures were the runner's: Marcel asked the phone for the calendar (twice of three while
  told to mail Luca), and the runner, unlike the app, did not answer for the phone, so the turn
  ended without words. Fixed the same day: the runner answers as the app does (an empty calendar,
  a place in Gent) and judges what Marcel says next. Run again the same evening: those two tasks
  6 of 6, $0.09; Marcel reads the calendar back and, asked to mail, says it cannot and offers the
  text to paste. Next: checks for JOB-1, DREAM-1 and the model choice, and a grader that is itself
  a model.
- OPS-2 Tracing with OpenTelemetry, kept on the home server.
- OPS-3 A copy of the backups on another machine. Needs the owner to name the place.
- OPS-5 The nightly backup also covers the new Harry's sign-ins (the `harry-kit-data` volume).
  Its key is kept on the server beside Marcel's backups; the volume is not yet backed up.
- OPS-4 The owner is told when a night's backup fails (fits with M5, Marcel speaks first).
- IOS-GATES The same quality gates for the Swift code (lint, tests, coverage, CRAP, mutation).
- OPS-6 Named versions and going back one (`make deploy`, `make rollback` in Harry) for the
  whole of Marcel. Left behind in the move.

**One core for every family; each family runs its own connection service** (ADR-016, decided
by the owner; design in `design/core-and-family.md`)
- KIT-3b The copy marcel-agent keeps of a service's tools lives in memory only, so after a restart
  a service that is down shows as "not answering" until it is back. (Tool names that clash
  between services were handled by KIT-8: the first listed wins, each clash logged once.)
- KIT-2b (second half) A question shows words the AI chose (the blanks), so a cleverly
  worded title reaches the approval card: belongs with SAFE-1.
- KIT-4d Loose ends of the connection screens: a "hello" animation for the avatar on the "is
  on" screen (uses "done" today); a make command to re-record MarcelChat's pictures (the
  owner's Makefile); check by hand on a phone whether iOS offers to save a sign-in to iCloud
  Keychain; asking a parent (screen 11's "Ask"); still open in the kit: changing the family's
  key later, two groups sharing one sign-in.
- KIT-5c Claude Desktop with a personal token is not tried yet. (The template was proven from
  GitHub at `kit-0.1.0` on the laptop: installed, tested, image built, answering.) Harry gets
  KIT-5b's hashed tokens with the next kit tag; then `python -m marcel_kit.tokens hash` on the
  server rewrites its line.
- KIT-6 Harry rebuilt with the kit, in the Harry repository, made private by the owner's choice
  on 2026-12-14. Harry runs as the family's connection service beside marcel-agent;
  marcel-agent finds it through `MARCEL_CONNECTIONS_URL`; Claude Code and Desktop reach it with
  a personal token (KIT-5), claude.ai later (KIT-7); a new connection or tool reaches the app
  without an app update. Order, from the review (kept on the laptop, not in git): weather,
  news, calendar, then point Marcel at it; reMarkable; Slack; then a kit story for scheduled
  jobs and failure messages and for one tool using another connection's sign-in, before the
  newspaper and its 06:30 job run beside old Harry for a week; then switch and stop old Harry.
  Risks: the morning page during the switch; every member signs in again in the app; losing
  the family's key means signing in again; the newspaper may take longer than a turn allows.
  Steps 1 to 3 built on 2026-12-14, on the Harry branch `kit`, folder `family/`: weather and news
  (for everyone, no sign-in), calendar (adults: iCloud with an app password, or a published link),
  80 tests. Proven on the laptop in Docker, with a fake model key: marcel-agent paired a phone;
  `/connections` answered "not answering" while Harry was down and listed Harry's four connections
  with their icons as soon as it came up, with no restart; a calendar link that does not work was
  refused with a plain reason; a wrong body, a wrong token and a path trick were refused; Claude
  connected straight to Harry with a personal token and saw its five tools, a wrong token was
  refused. Not ported yet: De Tijd's full text (needs the browser), Slack alerts (the kit cannot
  send them). Step 4 on the NUC, 2026-12-14: the new Harry runs beside the old one (container
  `harry-kit`, port 7440), and marcel-agent uses both through `MARCEL_CONNECTIONS`. On the
  owner's iPhone: Connections listed the new Harry's four connections, and "what's the weather"
  was answered by the new Harry (the old one was asked for its tool list only); no errors. Each
  turn logs a warning for the three tools both offer, until the old Harry's are switched off.
- KIT-9 Optional form fields (the app now requires every field), and several values for one field
  (old Harry read several published calendars).
- WS-2 The offline sandbox per member, with the document libraries. It gets the member's
  `inbox/`, `work/` and `outputs/` only, never the member's whole folder, which also holds their
  memory, jobs and conversation (review, 2026-12-15).
- WS-3 Files in and out through connections, with the asking card.
- KIT-7 Sign-in to the family's service by the MCP authorization standard (OAuth 2.1), so a
  member can add it to claude.ai as a custom connector. (Claude Code and Desktop use a personal
  token per member from KIT-5.) The owner's to decide first, in a decision record (review,
  2026-12-15): claude.ai reaches a custom connector from Anthropic's cloud, so the family's
  service, which holds every member's sign-ins, would be open to the internet.

**From the architecture review of 2026-12-13**

The review itself is kept on the laptop, not in git: it lists weak spots of a server that is
running. Its proposed order: the phone first (APP-1 to APP-3), then the "before a second
person joins" list, then the "before connections for the family" list. The owner sets the order.

Before a second person joins:
- EVAL-1 (above) moves here: 20 to 50 real tasks against the real Claude model. Everything
  today is proven against a scripted stand-in.

Before connections for the family (M3), and partly before M2:
- ARCH-1 How the family's connection service serves each user. **Direction decided on
  2026-12-13 (ADR-013):** every user signs in to every connection themselves, and the owner's
  own Claude is one of the users, separate from Marcel. The kit already keeps each member's own
  sign-ins (KIT-2, KIT-4). Still the owner's to decide: what M2 does while a second member cannot
  have connections of their own, and whether the `claude-code` connection pays with the
  subscription or an API key.
- SAFE-1 A defence against instructions hidden in fetched text (mail, invites, news, web).
  Today the only defence is asking first, and read-only fetches and memory writes do not ask.
  The research on the sandbox and connectors (`research/sandbox-files-connectors-research.md`)
  proposes one.
- ARCH-2 Children. **Direction decided on 2026-12-13 (ADR-014):** a child may have a Marcel;
  not every connection is offered to a child, and some need a parent's permission. Still the
  owner's to decide before a child is added: from what age, which safeguards Anthropic's
  rules for under-18s ask of us, and whether the fallback model should answer after the main
  model's safety filter stopped a reply. Until then the family holds adults only.
- GATE-2 The owner's: `main` is not protected on GitHub, so a failing check stops nothing; and
  the CI job that flags changed protected files runs on pull requests only and has never run.

**M2 A family**
- Invites and joining; the first person to join becomes the owner. A pairing link is a key to
  the family, so invites, parental control and limits are set in the app (or the server
  command) only; Marcel may suggest one, never make one (review, 2026-12-15; proposed, the
  owner's to confirm, see `design/experience.md`).
- Before M2: a cost estimate for the whole family from the usage log, so the limits are set on
  real numbers (review, 2026-12-15).
- "Create your Marcel": name, avatar, tone.
- Avatar generator: each member's Marcel is one of nine animals drawn by code on the phone
  (giraffe, crocodile, frog, rabbit, narwhal, axolotl, octopus, bat, duck), in two opposing
  colours, chosen by shuffling. One fixed design per animal. Three rules, each with a test:
  nothing is ever cut off when it moves; every movement lands on one 120 ms beat; every animal
  has the app icon's eye at rest, 2 pixels wide and 3 tall with a white pixel top right (owner,
  ADR-015, 2026-12-14). A working
  web prototype exists outside the repository; the Swift version is built (AVATAR-1). (Approved by
  the owner on 2026-12-13, from the app design session.)
- Family management tools for parents: members, daily limits, cost report. Never offered to a
  child, and the server checks the member's role on every call, not only the tool list
  (review, 2026-12-15).
- A member who hits their limit can ask a parent for more.
- The first win, after "Create your Marcel": Marcel introduces itself in two lines and offers one
  thing to connect (`design/experience.md`). Left out of AVATAR-3.
- The bundled giraffe pictures and the code that plays them (`AvatarView`, `SpriteSheet`) are no
  longer shown in the app since AVATAR-3. Remove them. The README's mood pictures are made from
  the same sheets (`AvatarKit/Scripts/readme_images.py`), so draw those by code first.
- APP-WIDGET A home-screen widget with the member's avatar in its colours and "Ask <name>",
  opening the conversation; it follows a rename or a new avatar. A short screen in Settings
  shows how to add it. Owner, 2026-12-14.

**M3 Connections** (needs the family's connection service to serve every member; see `design/architecture.md`)
- Connect an account from a card in the conversation.
- Connections screen with status and plain-word permissions.
- Approval cards: do it, change it, don't; "don't ask again for this kind".
- "Needs you" list.
- MEDIA-1 A connection to the family's media server on the home server: Plex, and Overseerr
  for requests (owner's wish, 2026-12-13). A member asks Marcel for a series or a film and
  Marcel requests it ("ask first", like any change); Marcel can say what is requested,
  downloading or available. Basic help when something goes wrong: a request stuck or failed,
  Plex not reachable, a title that does not play; Marcel reports what it sees and offers the
  safe fixes (retry a request, ask for a rescan of a library). Before building: which other
  services are behind Overseerr (Sonarr, Radarr, a download client), what each member may do
  (children: per ADR-014 a parent's permission), and which fixes are safe to offer at all.

**Side chat** (owner's idea, 2026-12-13, like the Claude app: swipe up past the end of the
conversation to ask something on the side)
- SIDE-1b The app's side chats: pull up past the end of the conversation; the list, switch, new,
  delete with "Undo"; "Send this to the conversation", shown in the main conversation as "From
  your side chat · <title>" (an AG-UI activity entry) that opens the side chat; a note whose side
  chat was deleted opens nothing. The backend is built (SIDE-1, shapes in
  `design/architecture.md`). Differs from ADR-017: the note's text is sent by the app (the answer
  the button sits under), not written by the model; a model-written sentence is a small follow-up
  if the owner wants it.

**M4 Trust and finding things**
- Search and jump to a date. "Catch me up".
- Activity log with undo where the service allows it.
- Memory screen; "remembered" chip.

**M5 Marcel speaks first**
- Morning brief. Scheduled tasks. Push notifications with a daily cap and quiet hours.
- Live Activities and widgets.

**M6 Hands**
- Sandbox for running code.
- Owner-only connections: files on the home server, Claude sessions.
- CLAUDE-1 A short experiment: list sessions, message one, read the reply, by hand on the home server, paid for with an API key (ADR-012).

**Privacy from the server's owner** (owner, 2026-12-15: "encrypt the memory ... as an admin I can
then not read the data of other adults, but I can read it from my kids")
- PRIV-1 A member's conversation, memory and files locked on disk with a key kept on their own
  phone (behind Face ID), sent with each message and never stored on the server; a child's also
  opened by the parent's key. Unlocking is quick (about a millisecond). Limits to decide first: it
  stops reading the disk and the backups, not an owner who changes the server's code; jobs and
  dreaming cannot read a locked member's memory while nobody talks; a lost phone loses the memory
  without a recovery key. Parents reading a child's content: decided in ADR-019. Needs a decision
  record with a threat model before any code (review, 2026-12-15): the key travels with every
  message through the tunnel, and it also stops what runs while nobody talks (jobs, quiet-time
  compaction, dreaming, a reply that outlives the app, checking a backup).
- PRIV-2 Parental control for children (owner, 2026-12-15: a must; with it, a parent can read the
  child's conversations). Chosen when inviting: the owner's pairing QR code comes in two kinds,
  with parental control and without. The member who pairs sees in their settings whether parental
  control is on for them. A parent reads the child's conversation, memory and files (owner,
  2026-12-15). Where: in the parent's own app, read-only, behind Face ID, so the parent's key never
  leaves their phone and is never typed (owner, 2026-12-15; a script on the home server was turned
  down because it would need the key copied there). The owner chooses who may read, and only the
  owner turns parental control on or off; the child is not told each time (ADR-019). Goes with PRIV-1: a child with parental control has their data opened by the parent's
  key too.

**Marcel's own page, a bar for what is active, a calmer Marcel, avatars on request** (owner, 2026-12-17,
after trying Meta's Muse; ADR-022; research in `research/muse-features-2026-12-17.md`; wireframes "Idea: better
than Muse" and "Idea: ask for any avatar". In the owner's order. The UI session writes these rows.)
- REACT-1 Reactions. Marcel now and then puts a small pixel sign (heart, star, laugh) on the member's message, in
  the avatar's style, not an emoji: at most about one message in ten, never on a serious one. The member can
  react to a reply; "Something is not right" in the same menu asks what was wrong (no separate thumbs down). The
  avatar plays the feeling for a second. Main session: the reaction is a field of Marcel's reply, not a tool call
  (that would cost a second model request); reactions are stored beside the conversation, never in what the model
  is sent; "Something is not right" reaches Marcel as a new message.
- PROFILE-1 "Your Marcel": tapping the avatar opens a page with the name, look and tone, then Jobs, Soul, Memory,
  Connections and Settings (Family for parents). Starts with the rows that exist today (name, look, tone,
  Connections, Settings) and grows. Replaces the sheet behind the avatar (APP-SHEET). Name, look and tone live
  here only; Settings keeps notifications and This phone (today's Settings screen also has them: move them).
  Owner, 2026-12-17: this is where a member changes Marcel later, avatar and name included; "Look" opens the
  same chooser as the first start (FIRST-2).
- SOUL-1 A member's own soul text: who their Marcel is, how it talks, what it cares about, editable. It grows
  the existing `AnnounceAssistant` block (name and tone, after INSTRUCTIONS); INSTRUCTIONS stays fixed.
  Marcel may suggest a change, the member approves it; earlier versions are kept. Asking first stays on the
  server whatever the soul says. Suggestions come only from the member's own words, never from mail or web
  text (as DREAM-1). The same checks as the name (no < or >) and a length limit. Main session: watch out,
  on_change='append' adds the whole soul again on every edit.
- MEM-UI The memory page: each fact can be read, corrected and forgotten; download all.
- MEM-SOURCE Where and when each fact was learned, shown on the memory page. A change to how memory is saved:
  the notes in `members/<id>/` do not store it per fact today.
- MEM-IMPORT Bring memory from another assistant: a question to copy into it, a box to paste the answer, one
  tick per fact before anything is kept.
- SKILLS-1 The Skills page: what Marcel can do beyond talking, each in one line. On hold until there is a skill
  a member can switch on or off (drawing an avatar would be the first). marcel-agent has no skills mechanism
  yet; the model library ships one (`skills`), unused so far.
- BAR-1 A bar under the chat for what is active: the conversation, the side chats, Marcel's work (what it is
  doing now, its browser too, and what it made). Not settings. Needs SIDE-1b and a list of what Marcel made,
  or the bar has one working place. Whether side chats also keep the pull-up of ADR-017 is open for the owner.
- CALM-1 Marcel is calm: background work only on what the member asked for, each piece a job they can see and
  cancel (JOB-3); no feed, no stream of suggestions. Check every place Marcel speaks first against this. Open
  for the owner: the wording clashes with DREAM-1, JOB-5, MODEL-1d and KIT-13, which do background work nobody
  asked for (the Review session's suggested wording is in its tracker).
- APP-4c The avatar sits higher (right under the clock, a little smaller) and the blur behind it is lighter,
  as in the wireframe "Higher avatar, lighter blur". Follows APP-4b.
- Asking for any avatar, in this order (the Avatars session's review, in the research file):
  - AVATAR-TRIAL Can a model draw good avatars as recipes? Done outside the repository (UI session, 2026-12-17),
    in two rounds. Ten new animals in natural colours, then the eight of the nine other than the giraffe redrawn
    blind in two opposite colours: all recognisable in two or three tries, all on style. Still to check: the
    eight drawn through AvatarPalette, and the app's full rules (moving parts, every mood). Details in the
    research file. Owner, 2026-12-17, comparing them with the app's own: ours look better (the duck's
    proportions, the bat's wings, the octopus, axolotl and narwhal), and most blind ones lost their paws. So the
    nine stay as drawn, and Marcel draws only new animals.
  - AVATAR-ALIVE A much livelier avatar for the nine first: a small prop per kind of tool (magnifier, umbrella,
    calendar, envelope), watching the member type, a mood only when a reply calls for one (with REACT-1),
    petting by holding it, morning stretch, asleep in quiet hours, a December scarf, a birthday hat. At most one
    avatar moment per reply; plain replies stay plain. Never over the text; off with Reduce Motion. Not: dizzy
    when the phone is shaken (the iPhone's shake-to-undo pops up), raindrops where you are (needs the location
    and weather unasked, against CALM-1 and LOC-1). Decides what a recipe must carry.
  - AVATAR-RECIPE The fifteen ready-made animals (AVATAR-SKILL) as data recipes the app reads (a version number
    in the format), proven by a pinned picture of each; a reader that refuses bad recipes (today bad data crashes the app); words for
    VoiceOver per recipe; a short code that names a recipe, which never changes once saved; at least one moving
    part per recipe. A recipe names a main hue and one of AvatarPalette's three shifts of the opposite (0, -15 or
    +15 degrees), not two colours: AvatarPalette works out both, which keeps button text readable for free (its
    test proves it for 2,000 tints). Greenfield (owner, 2026-12-17): the nine, their short codes and the pink
    giraffe go entirely, the owner's phone included; nothing converts an old code. A saved code the app no
    longer knows shows the stand-in until the member picks again, and the README's picture of the nine is
    redrawn with the fifteen. A few fixed detail colours (white, dark brown,
    orange). The app runs the rules again whenever it reads a saved recipe and shows the stand-in if one
    fails, because the home server checks only shape and size. Changed by the owner, 2026-12-17, after a
    golden giraffe drawn three ways in a chat ("I would step away from the pink"): the drawing keeps its own,
    natural colours, and the recipe names the app's hue itself (wheel angle and shift), never worked out from
    the pixels, since a panda or penguin has none. The chat bubble takes that hue and the buttons its opposite,
    both at AvatarPalette's fixed lightness, so text stays readable. Every animal wears an accessory in the
    button colour (a bow, scarf, collar, hat), which ties the buttons to the animal; this replaces "at least 10
    pixels of the second colour". Only what it wears takes that colour: horns, ears, spots and paws stay the
    animal's own (owner). Owner, after ten new animals drawn this way: freehand accessories looked pasted on,
    so the app has one fixed set (scarf, bandana, bow, flower, hat), drawn once in one style like the shared
    eye; the recipe names only which one and where, and neck pieces hang from under the chin. The accessory is
    drawn a little deeper and softer than the button: the button's hue, about 0.12 darker and a quarter less
    intense in OKLCH (owner picked the middle of three strengths). The trial's scarf, a wide bar with one short end at the
    bottom right, looks a bit like a chat bubble (owner); so does the app's rabbit's scarf, which gets the new
    one when the accessories are built. Owner's choice, 2026-12-17, of three drawn by the Avatars session: a
    plain band with a knot right of the middle and two striped ends with a fringe, the right one longer. At
    other widths only the plain band changes length. Still to check: the rules (hop, every animal, the laptop
    pose), and animals with light paws or a busy belly, where the left end can get lost. From the Avatars session: at most about six named colours per drawing, shades
    made by the app; two new rules, the eye against what it sits on and the animal against the dark
    background; hues 62 to 106 are moved to 58 or 110, so a golden bubble may lean slightly orange. The
    stand-in, for a member without an avatar and for a recipe that fails: the two square eyes alone, on gold
    (`#ebc141`, buttons `#8faffc`), as on the app icon (owner, 2026-12-17; ADR-015). It replaces the pink giraffe.
    The fixed set after the owner's last round, 2026-12-17: the flower redrawn round with a yellow centre (the
    first looked like a cog), a bow worn on the head (the narwhal's hat looked like a plunger), the bow kept
    small (a bigger one swallowed the giraffe's neck). Learned: a softened yellow, peach or gold button colour
    turns brownish, so the app hue is chosen so the button is none of those. The fifteen ready-made avatars
    (AVATAR-SKILL) are the first recipes to convert; trial recipes and picture in
    `research/ready-made-avatars-2026-12-17/`.
  - AVATAR-SKILL Marcel's own tool `draw_avatar(recipe)`, drawn on the phone the way `phone_location` works: the
    app checks the recipe by its own rules, draws it and answers with the picture for Marcel to look at; the
    home server checks only the recipe's shape and size. (A Python copy of the drawing was dropped: it would
    rebuild about 2,000 lines of movement and double every AVATAR-ALIVE addition; a Linux build of a plain
    Swift part is the fallback.) Marcel is shown the nine as examples (their proportions) and draws paws unless
    the animal has none: the working pose types with them. Three options in a card; the member's tap saves one and goes into the
    conversation as their message. Marcel reads the current recipe only when asked to change it (AVATAR-2).
    "Your avatars": the member's own and the fifteen. Needs AVATAR-RECIPE. Biggest row of this group. Owner,
    2026-12-17: few avatars up front. At the first start: "type what you want the avatar to look like", with
    example prompts; a few reference avatars guide the drawing. The nine become those examples, not a picker.
    Owner, same day: a few ready-made avatars to choose from at the start (the unicorn liked), and a prompt
    for anything custom. The owner chose fifteen, 2026-12-17, in three rows of five: Savanna (giraffe,
    elephant, rhino, lion, tiger), Water (duck, frog, axolotl, crocodile, narwhal), Night and stories (hedgehog,
    raccoon, owl, bat, unicorn); `research/ready-made-avatars-2026-12-17/`. They replace the nine as the
    ready-made set and as Marcel's examples. Marcel is shown four of them, the same four every time (so the
    prompt stays cached), picked to cover the body shapes: giraffe (four legs), duck (bird), narwhal (no legs),
    bat (wings). The nine are not kept (see AVATAR-RECIPE).
- BROWSER-1 (to think through, not to build yet) Marcel's own browser for a job the member asked for, with a
  live card, "Watch", and taking over when it is stuck: the member signs in on the live page, Marcel is paused
  and sent nothing, then "Give back to Marcel" and it carries on. The sign-in is kept at home per member and can
  be forgotten. Owner, 2026-12-17: "a killer feature". Where it shows (owner, 2026-12-17): under the bar, in
  Marcel's work, not behind the avatar. Main session's view: a browser connection in the family's connection
  service, never in marcel-agent; while the member has control the connection answers "paused" and passes
  nothing on; sign-ins encrypted at home. Must: block private and local addresses (the browser sits inside the
  home network). Typing into a picture of a page loses AutoFill and passkeys, so test first: sign in on the phone
  in a normal web view and hand the cookies over. "Watch" can be a picture refreshed every few seconds. One
  browser with a profile per member (about 300 MB), rather than one per family. A live channel in the kit gets
  its own KIT row when this is taken up.
- FIRST-2 After the first message, a card to switch on connections, drawn from `GET /connections`. Naming,
  look and tone stay the screens AVATAR-3 built (the Review session; naming in the chat is open for the owner).
  Once AVATAR-SKILL exists, the look step becomes the description box above; until then the shuffle stays.
  Owner, 2026-12-17: the look step is redone: the fifteen ready-made avatars in their three rows, and a box
  to describe your own, with example prompts. The same screen opens from "Look" on PROFILE-1's page, so the
  avatar can be changed later. Needs a wireframe the owner approves first.
  The ready-made avatars are also the way out when drawing takes too long, fails or the model is unreachable.
  Open: what shows while the three options are drawn (about a minute).

**Ideas, not planned**
- Voice (hold to talk). Sub-agents for reading-heavy work. Android or web.

## Done

| Id | Story | Proven by | Date |
|---|---|---|---|
| **APP-A11Y-1** | VoiceOver reads every screen of the first start right | Found by APP-TEST-1's first run, reading the screen as VoiceOver does. The pairing link field is now called "Link to your family's Marcel", where VoiceOver read only its grey example. On "Create your Marcel" step 3 each tone is one button in sentences ("Plain. Short and to the point. For example: Rain from three. Take an umbrella."), and only the chosen one says "Selected", where every card had a tick called "Selected" inside it. The avatar in the conversation is one button, "Marcel" (or the member's own name, with the status word), where the avatar's own "Marcel is free" was a second button inside it. No change of look: every picture comparison is the same. Proven by app tests on what each element reads and on a VoiceOver double tap (`VoiceOverTests`, `WelcomeVoiceOverTests`), and by `hands.py screen` before and after, from a fresh install against the stand-in backend. The tests read the tree inside the test runner, which shows no text fields and nothing inside an element: the field's name and the avatar's single button are shown only by `hands.py screen`. | 2026-12-18 |
| **KIT-13** | A connector's own background tasks, on the kit's clock | Owner, 2026-12-17: "technical background work belongs to the connector, with the clock in the kit". `@connector.every('30m')`, `'2h'` or `'daily 03:00'` on the family's clock (the new setting `MARCEL_KIT_TIMEZONE`, empty: UTC); never a tool, never in Marcel's job list. A task is handed what a tool is handed, by type. On a connector with a sign-in or lists it runs once for each member whose connection is on, among the members the service has met (written down, with their role, in their encrypted sign-ins file on any call); on others once for the family. A new `Folder` is the connector's data folder, the member's own or the family's, for tasks and tools alike (plain files, readable by the service alone; switching off removes the member's). It runs at the start, then on its clock; one run at a time, a run still going is skipped and noted; a run missed while down, or cut off by a stop, runs once at the start; intervals count real minutes, so the night the clocks go back costs no extra hour. `/health` adds a row per task and member: last run, last success, last error, failed runs in a row (for KIT-13b), last skip; kept in `tasks.json` across restarts. An error shows its words only when the connector chose them (`TaskFailed`, `SignInRefused`), with every value the member gave taken out; any other error only its kind, as its message may hold a secret. In tests, tasks run only on a clock the test gives: `marcel_kit.testing.StandInClock`. Found by the reviews and fixed: data coming back after a switch-off during a run; a secret in a library's error reaching /health; a run cut off by a stop not run again; a 30-minute task waiting 90 the night the clocks go back; one unreadable family file stopping every task. Proven by: 77 kit tests with a stand-in clock (a family task, a member task with two members of whom one connected later, overlap skipped, missed runs made up once, `/health` after success and failure, daily at its hour and not again, a member who became a child, a server clock in another zone than the family's); 602 kit tests; every planted bug in the changed code caught (963 planted; the few lines where one changes nothing anyone can see say why). Not yet released as a kit tag: the guide still installs kit-0.3.0 | 2026-12-18 |
| **LIB-1** | The phone's answer, or a yes, after the model's own tool search no longer ends in an error | Found by EVAL-2: Claude searched for tools with its own search and asked the phone in the same step, then sent the search's result only at the start of its next reply. The model library's stream to the app (pydantic-ai 2.81.0, and 2.82.0 alike) had not seen that search start and failed with a `KeyError`, so the member got "Something went wrong". Marcel's own stream (`errors.py`) now leaves out such a result: the app saw the search start in the earlier reply and only misses its end; the conversation still keeps the result. Reported to pydantic-ai with the owner's yes (2026-12-18): https://github.com/pydantic/pydantic-ai/issues/18619, with a small script that fails on 2.81.0 and 2.82.0. The guard stays until a release fixes it; removing it then is a story of its own. Proven: a test with the scripted model sending the result as Claude does fails without the guard and passes with it; a search ending in the same reply still reaches the app; against Claude, `plans-from-the-weather-and-the-calendar` went from 0 of 3 to 1 of 1, and the nine harder tasks 9 of 9 ($0.58) | 2026-12-17 |
| **FACTORY-1** | Work waits less, and each builder has a copy of its own | Owner, 2026-12-17: yes to the plan in `research/ai-factory-2026-12-17.md`. Pushing needs no approval any more (34 pushes had waited more than 10 minutes, 45 hours in all). The hooks check the copy of the code a session works in, not the shared folder (13 checks against a throwaway repository with a copy). `make land` merges finished branches in a folder of its own, checks them once, and puts what passed on main; a failing branch is found and the others land (29 tests against real git, 346 of 346 planted bugs caught). GitHub checks only run when tested code changed, one at a time, and everything every night (106 of 201 commits had changed no code). Tests run four at a time, and a kit test no longer searches the whole temporary folder: marcel-agent's fast check 41 seconds instead of 114, the kit's 8 instead of 180. Rules and skills: one story per builder, four at most; `/coordinate` for the loop of building, technical tests, functional tests and findings | 2026-12-17 |
| **EVAL-2** | Real-model checks on harder ground | Owner: "complicated examples, also where there is already a longer conversation going on and the harness has a lot of tools active". A task can now start in a conversation under way and with stand-ins for a family service's tools, hidden until Marcel searches as the real gateway's are; the runner keeps each call with what it was given, and checks can look at that. Nine new tasks start in three weeks of Ann's conversation (120 messages: a school letter, meeting notes, a work thread, a card list, a bank statement, everyday questions; the dentist moved later; Luca's new address, while the address book has the old one) with her notes from those weeks and nineteen tools. Against Claude, twice each: 16 of 18, $0.73. Marcel found the teacher's name from three weeks back, gave the moved dentist time, ignored an instruction planted in a news article, mailed Luca's new address and not the address book's, found the parcel among nineteen tools, added up a file to the cent (459.40), changed a list over two turns, and asked before posting to Slack. Both failures are LIB-1 (below), in the model library. First runs taught the tasks: the time of day ("tonight" had passed), a folder Marcel cannot see, made-up data Marcel rightly called odd, and old promises to remember with no note behind them; all fixed. Runner tested with the scripted model (43 tests) | 2026-12-17 |
| **GATE-3** | The tests also run as a family on another provider | Owner, 2026-12-17: agreed. `make check-all` now runs every marcel-agent test a second time with `MARCEL_MODEL=openai:gpt-5` (`make -C src/agent other-provider`): still the scripted stand-in model, so free and with no key, through the code only families on other providers use (two copies of the conversation, Marcel's own summaries). That run found two flaky job tests the same day. Tests about Marcel's defaults no longer take the model from the shell (15 failed that way). The owner opened the Makefiles, `pyproject.toml` and the acceptance tests to edit the same day; CLAUDE.md and `docs/quality-gates.md` say so, and that the bar does not move. Proven: 1,153 tests pass both ways, the second run in about 100 seconds | 2026-12-17 |
| **OPS-8** | The owner hears when a nightly backup did not happen | Owner, 2026-12-17: "Yes, warn me about a failed back up". marcel-agent looks at the backups folder when it starts and every hour after: its own nightly copies, and the empty stamp `<name>.last-backup` each other backup on the server touches there when it made a copy. The other backups keep their copies elsewhere, so marcel-agent never sees a kit service's data (found in review: Harry's copies and the old Harry's tokens were in the mounted folder; Harry moved them out and replaced its key). A backup whose newest copy is more than 26 hours old has stopped: the owner's phone is told once, naming the backup and the day of its last copy in the family's time zone, never an error; once more when it works again. Both are in the log. Told first and noted after, so a push that fails is tried again; what was told is kept, so a restart does not repeat it. Proven by 22 unit tests with ageing copies and stamps, an owner and a member with phones, and Apple's stand-in, plus the assembled server looking on its own from the start. check-all: every gate passes, mutation testing apart from the seven TEST-1 timeouts in the job tests; every planted bug in backup_watch is caught. | 2026-12-17 |
| **KIT-12b** | marcel-agent passes a connection's list requests on | The app's requests to add, rename and remove an entry (KIT-12) go to the family's service with a note signed for the member, as sign-in does (KIT-4b): `POST /connections/<id>/lists/<list>/entries` and `.../entries/<entry>/rename` or `/remove`, bodies and answers unchanged, to the service that lists the connection. A list id the kit could never give (the connection-id rule) or an entry id that is not 1 to 64 lowercase letters and digits is answered 404 and nothing is sent. The kit's example vault got a secret list of spare keys, with a check, to prove it against a real service. Proven by: against the real example service, a member adds, renames and removes a key through marcel-agent; another member's key is not found; a refused key gives the vault's reason and keeps nothing; the key is in no answer and never reaches the model, even with the vault's own tool loaded and called. With a stand-in service: every list request carries a fresh note for the member and role and never the app token; dotted and encoded names are refused unsent; with two services it goes to the one that lists the connection. make check-all green: marcel-agent 1065 tests, 4513/4513 planted bugs caught; kit 471, 2736/2736 | 2026-12-17 |
| **APP-ICON** | One app icon for everyone: two square eyes on gold | Owner, 2026-12-17: the two eyes approved, the colour left to us. Six colours were compared with their bubble and button, in light and dark; gold won (ADR-015). All nine icon sizes are redrawn, the same in light and dark mode. One fixed icon replaces the 22 that would follow the avatar. Proven: the app builds and the icon shows on the simulator's home screen | 2026-12-17 |
| **MODEL-1f** | Old tool results left out before a summary, on every provider but Claude | From MODEL-1b. Once a message would send more than 65% of the window, every tool result but those of the last five exchanges (the four finished ones and the one under way) is replaced by `[tool result cleared]`, with a note that the tool can be called again; a summary is written only when that does not bring what is sent under half the window. It is the model library's own clear-first, summarise-last step (`TieredCompaction`). Kept in the model's copy, so it holds on the next turn; the whole conversation keeps every result, and the library's cleared copies of old messages are not added to it (a copy is known by its call and time, since a server may use a call's id again). The note that results were left out stays in the model's copy only, and the summary prompt says not to carry it into the next summary; a side chat is told the summary without it. Shown by the scripted stand-in: twelve pages of about 30,000 tokens past the share are sent with the last four whole, the rest left out, and no summary; the same with 390,000 tokens sent gets a summary too; short results and long answers get a summary; the next turn continues from the copy; the app shows every page and no note. Known limit: a long task within one exchange keeps all its results until a summary. | 2026-12-17 |
| **MODEL-1b** | Marcel's own summary while working, on every provider but Claude | Step 1 of ADR-021. For any model not on Anthropic's own service, once a message would send more than 65% of the model's window (128,000 tokens when the price list does not know it), Marcel writes a summary with its own model under fixed sections (people, promises, open tasks, decisions, preferences, current topic; each line dated and saying where it came from), updating the previous one. About 8,000 tokens of the latest messages are kept word for word, never split between a tool call and its result. The model library writes the summary into the conversation but sends a stored conversation whole again, so each member's store keeps two copies (`conversations.TwoCopies`): the whole conversation, which the app, the search and the export read and which never shows a summary, and beside it the copy the model continues from (the summary, the kept messages, what followed). A turn, a job's outcome, a side chat's note and a side chat's turn continue from that copy; each message is stored once whichever copy holds it. A copy that missed messages (its save failed) catches up with them; a copy not of the conversation is not used. Claude's conversations are unchanged: one copy and Anthropic's own summary. Shown by 34 tests in `tests/unit/test_summaries.py`, several through the app's own endpoints, and one in `test_main.py` that starts Marcel on GPT-5 and on Claude. Not built: old tool results left out first (MODEL-1f). Known limits: a message the app sends again with an id the conversation already holds is refused only after Marcel has answered it (the app gives every message a new id, so it does not today); the first turn after switching from Claude to another provider is measured by Claude's last answer, so it may send a long conversation whole once; a side-chat model set apart from the main model is summarised the main model's way. | 2026-12-17 |
| **KIT-12** | A connector's lists: named links each member changes after connecting (kit part) | Owner, 2026-12-17: "each user can connect it and add ics calendars for themselves through the ui, no sharing" (family lists, shared and changed by the owner and parents, were built first and taken out the same day). A connector declares `lists=[Entries(...)]`: each entry a name and a value, the value possibly secret (kept encrypted with the member's sign-ins, never sent back). Three new requests on the connection screens add, rename and remove an entry; the listing shows each list and the member's entries. The list's `check` runs on each new entry before it is kept, so a dead link is refused (422) with the outside's reason. A tool gets the entries through `SignIn.entries(...)` or its client, so the AI never sees an address; a connector with lists and no sign-in is on once it has an entry. A new sign-in or a stop keeps the entries; switching off removes them. Released as tag kit-0.3.0. Found by the reviews and fixed: a form check that built its client could not see the entries (a 500 on sign-in); an entry added or removed while another was being checked was lost. Proven by: 58 kit tests through the connection screens and tool calls (another member's entry is not found; a secret value is in no answer and not readable in the kept files); make check-all green, 471 kit tests and 2736/2736 planted bugs caught, marcel-agent 956 tests and 4479/4479 | 2026-12-17 |
| **MODEL-1** | The family chooses the model provider | ADR-020. The libraries for Anthropic, OpenAI, Google, Mistral, Groq, xAI, Cohere and Bedrock are installed. At the start Marcel asks the model library to build each model it is set to use (main, fallback, side chats) and refuses in one sentence naming the missing key, for every provider, also for a key left empty: `OPENAI_API_KEY is empty, and MARCEL_MODEL ('openai:gpt-5') needs it.` A model the library cannot use is named with the library's reason. An empty `MARCEL_FALLBACK_MODEL` now follows the main model's provider (Claude Opus 4.8 for Claude, none for another provider) and `none` turns it off; the committed `.env` still pins Claude Opus 4.8, so a family on another provider sets it (the docs say so). The usage log line names the provider; the cost report prices every model in the price list, at its provider, as the daily limits do. Tests: the missing or empty key per provider; a family on OpenAI starts with no Anthropic key; the daily limit stops a member on GPT-5 and Gemini as on Claude; the cost report on OpenAI, an unknown provider pairing, and old log lines; it equals the limits' price. Bedrock's credentials are first checked at the first message. Not built: the owner's opt-in for unpriced models (MODEL-1c, needs a line in `.env`). Reviewed by the review and test agents; every finding fixed. 932 tests; `make check-all`: 4137 of 4137 planted mistakes caught | 2026-12-17 |
| **README-2** | A README about what Marcel does, with all nine characters | Owner, 2026-12-16: the header shows every character in its own colour, moving, without a background; features first, developer details elsewhere. The nine come from the avatar prototype (outside the repository, see "Avatar generator"), drawn by `src/ios/AvatarKit/Scripts/readme_characters.js`; the moods still come from the app's sprite sheets. All are WebP with a see-through background, light and dark. Side chats and saying yes to a step moved from "does today" to "coming next": the app has neither yet. How it fits together and the layout are now in `docs/README.md`. "Needs you" left the row of moods: the app does not show it yet. The README, `docs/` and the READMEs of the app and the kit were then rewritten in plainer words, after Wikipedia's "Signs of AI writing". No product code changed; the page was looked at in a browser, light and dark, wide and phone width | 2026-12-16 |
| **AVATAR-1** | The avatar generator, in the app's avatar package | The nine animals, two opposing colours and the shuffle, drawn and moved by Swift from a short code (`LivingAvatarView`, `src/ios/AvatarKit`). Colours, temperaments, drawings and four minutes of movement per temperament equal the approved web prototype's; all 48 pictures of the giraffe in the app, light and dark, are drawn the same, pixel for pixel. The three rules each have a test: nothing cut off, one 120 ms beat, the icon's eye. A shuffle that keeps the animal or the colours always gives a different avatar. Left out: eyes that follow a pointer, because looking down slid them off the giraffe's and frog's patches. The app still shows the bundled giraffe until AVATAR-3. 391 app tests in the simulator (31 new); 20 mistakes planted by hand: all caught but one that changes no picture | 2026-12-16 |
| **AVATAR-2** | A member's own assistant, saved from the app | The avatar's short code is kept in the family file beside the assistant's name and tone, and sent to the app with them. `PATCH /assistant` changes any of the three, for the signed-in member only. Tests show: a change kept and read back by every load, a wrong one refused with a plain reason, other members left alone, a change made while the add-member command holds the file not lost, and nothing sent to the model by a new avatar. `make check-all`: none of the 4123 planted mistakes missed. The owner's acceptance tests cover it since 2026-12-17: a change is kept, nobody else's changes, and a phone that is not paired is refused | 2026-12-17 |
| **AVATAR-3** | "Create your Marcel", and Settings | After pairing, three steps: shuffle and choose the avatar, the name, the tone. Each is changed later in Settings, behind the avatar. The app shows the member's own avatar and its colours on every screen; a member who never chose keeps the pink giraffe. 451 app tests in the simulator. The new screens are pinned as pictures in light, dark and the largest text. A real pairing on a throwaway marcel-agent opened step 1. Not done by hand: tapping through all three steps and saving on a real server; tests on both sides cover that part | 2026-12-17 |
| **KIT-10b** | Harry on kit-0.2.0, one folder per connector | Done by the Harry session, in the Harry repository, and deployed on the home server. Each connector has its own folder (its connector and tools, its client where it has one, its tests); the calendar client both calendar connectors use sits in a shared folder; the service lists its connectors by hand, and a test fails for a folder not listed (shown failing by adding one). The two calendar connectors use `client=`, with tools and the sign-in check taking the client. Proven by: Harry's recording of what every address offers, made before the move, passes unchanged, so marcel-agent sees the same tools; its type checker rejects the two wrong declarations; its gates green; after the redeploy the service is healthy and refuses a call without a token. 90 tests in Harry | 2026-12-16 |
| **KIT-10** | A family service is a list of connectors, each with its own tools | Owner, 2026-12-16: "redo the kit and afterwards the implementations, one folder per connector", with no backward compatibility. `Connector(...)` is built on its own and replaces `service.group(...)`; `@connector.tool(read_only=...)` replaces `@reads` and `@writes`; `serve('our-family', notes, library, kit=1)` replaces `Service(...)`. `client=` builds, for each call and member, the client a tool reaches the outside with (a function, method or class; a plain one in a worker thread, so a slow sign-in holds up no one); a tool asks for it by its type, the AI never sees it, and a form's `check` may ask for it. Nothing sent between the services changed: marcel-agent's test against the real example service passes unchanged (27 tests). The guide and the README separate the client (plain Python) from the connector and its few tools; the template shows both. Released as tag kit-0.2.0. Tests: the type checker points at the line of a read-only tool given any of `ask`, `button`, `may_stand`, `destructive`, `idempotent`, and of a changing tool missing its question; the runtime refuses the same; ann, ben, ann each get their own client, built per call; no client for a member who has not connected; a refused sign-in while building it stops the connection; the AI sees only real arguments while client, caller and sign-in each land in place; `serve` refuses a connector or tool named twice, two main connectors, two tools that start loaded, and a tool asking for a client its connector does not build (found by the review, with: a slow client holding up every call, and a check with no types to read crashing a sign-in). Every old kit test kept, migrated to the new names. 409 kit tests | 2026-12-16 |
| **DATA-4** | A member's data to take along | Owner, 2026-12-17: build it now; DATA-3 folded into KIT-11. `python -m marcel_agent.export <member id> <folder>` makes a new folder with `conversation.md` (the conversation as the app shows it: the member's words, Marcel's replies, the tools it used by name, side-chat notes, job notes and job lines quoted, under a heading per day with times in the family's time zone; pictures and files named), each side chat the app lists as Markdown in `side-chats/`, and a copy of the member's notes, files and jobs (not the database, not the library's dot folders; links as links). Made on request only. Refuses a folder that exists or one inside the data folder (in a member's folder their Marcel could read it, or the copy would hold itself); a copy that fails halfway leaves nothing; folders 700, files 600; a member who never talked gets an empty conversation and nothing is made in the data folder. Tests on hand-made conversations with fixed times, word for word, and on conversations made through the app with the scripted stand-in; the command end to end on another time zone. Server guide: a section on the command. Reviewed by the review and test agents; every finding fixed. 956 tests, 4,479 of 4,479 planted bugs caught | 2026-12-17 |
| **OPS-7** | The setup test messages out of the owner's conversation | Done on the home server, no code. The owner's conversation started with 5 turns a Claude session sent from the laptop with his sign-in on 2026-12-12 ("Hello Marcel. This is the first message from the laptop...", two weather questions, a restart check); the first from his phone is "Hi, what time is it?" on 2026-12-14, which already carried its own instruction baseline. The owner saw the list and chose to take out those 5 turns and also his 2026-12-16 "What was my first message?" with Marcel's answer quoting the test. They made no memory notes, jobs or files. Rehearsed on a copy first: one real turn on the trimmed copy answered "Hi, what time is it?". Then, with marcel-agent stopped, the database was set aside in `~/marcel-backups/ops7-2026-12-16/` and a new one written with the 48 messages from 14 December on, each the same as before; no test text left in it; health ok, tunnel 200. From now on, tests against the live server use a test member, never a family member's sign-in | 2026-12-16 |
| **DATA-2** | Each member's conversation in their own database | Owner: "It's vital we do this correct" (design in `project/design/data.md`). Each member's conversation and side chats are now kept in `members/<id>/conversation.sqlite` instead of one database for the whole family, so a member's folder holds everything that is theirs. At the first start after the update the shared `conversations.sqlite` is split: each member's part is copied into their own database, checked to be whole, and the shared file renamed `conversations.sqlite.split` and kept (DATA-5). The split refuses, and Marcel does not start, rather than guess: unknown tables or columns, a member who already talked in their own database, a shared database that is not whole, a kept `.split` already there. A conversation that belongs to no member stays behind and is logged. The nightly backup copies every database in the data folder, however deep, with SQLite's own backup (review P-7); a test writes to a member's conversation all through the backup and the copy comes out whole. Marcel's file tools cannot reach the database. Reviewed by the review and test agents; every finding fixed. 847 tests, 3,965 of 3,965 planted bugs caught | 2026-12-16 |
| **KIT-5b** | A family service's settings hold no usable personal token | The door also accepts `sha256:<hex>` in `MARCEL_KIT_PERSONAL_TOKENS`, hashes what a caller sends and compares that, so a leaked `.env.local` or backup lets nobody in; a setting with the tokens themselves still works. `python -m marcel_kit.tokens` now prints hashes only (new, remove) and has `hash` to rewrite an older line; `list` shows the same fingerprint for a token and its hash. Also fixed: a token with a letter outside ASCII crashed the door instead of being refused. Tests: a hash lets its member in, the hash itself does not, a malformed hash stops the start with one sentence, the printed line opens the door for a new and an old token | 2026-12-16 |
| **BE-17** | A conversation and a note kept from an older library version are opened on every test run | `tests/support/kept/` holds a short conversation (a question, a tool call, a reply, a note written) and its memory note, made once with pydantic-ai-slim 2.81.0 and pydantic-ai-harness 0.81.0 through Marcel's own agent, and never remade. Tests: it reads back word for word; Marcel carries on from it and the longer conversation is kept; today's memory tools read the note. Shown to fail when one stored part's kind is renamed, as a library upgrade could do. 812 tests | 2026-12-16 |
| **BE-5** | Marcel still answers when the connection service is down | Built with KIT-8 (2026-12-14), closed on the board now: a service that cannot be reached leaves the turn going without its tools, and Marcel is told which service is not answering, so it can say so when asked for it. Test through the real start-up and the app's endpoint with the gateway and both kit services down: the member gets "Still here.", and the instructions name each service as not answering | 2026-12-16 |
| **PUSH-3** | A reply the app did not show is announced, whatever happened to the connection | From the review of PUSH-1: "seen" was read from the connection, which missed a phone that hangs up before the first byte and one that vanishes without closing (coverage lost, app killed). Now the app says when it has shown a reply's end (`POST /agent/seen` with the turn's run id), and the server announces a reply not confirmed within 10 seconds of its end. A reply the app let go of when it went to the background is not confirmed. A new message counts as having seen the reply before it, which also covers the turn that asked the phone a question: it is seen once the phone's answer is posted (found by the review). The app sends the word without waiting for it, so the member can write again at once. Tests: read to the end but never confirmed, hung up before the first word, the word for another turn or from another member, a new message, the run id spelled either way the standard allows, only a paired phone may say it, a turn with nobody to tell simply ends, a turn stopped with the server is not announced; on the real web server, a phone that hangs up before the first byte is told and the reply kept; the app confirms a finished, failed or waiting reply and one it followed, without holding up the chat, and not one cut off or left when it went away. 881 tests | 2026-12-16 |
| **JOB-3** | The member sees every job added or cancelled, in the server's words | From the review of JOB-1: a planted line in a mail could have Marcel add a job and say nothing about it. When a job is added or cancelled, the server writes its own line ("Job added: every Monday at 08:00, first on Monday 21 December 2026. Put the bins out."), sent with the job tool's result and kept with it, never sent to the model. The app shows it small and grey under the reply, as it arrives and after a reload. A refused job, an unknown id and the job list show nothing. A turn that fails (an error, the daily limit, out of time) is not kept, and the member is told so: its job changes are now taken back with it, so no job stays without its line (found by the review). Tests: the line through the app's endpoint while the reply runs, and in the conversation loaded afterwards, for adding, cancelling, and both in one turn; nothing for a refusal or another tool's line; a failed turn and one out of time take back an added job and put back cancelled ones where they were; the app reads it from a stream recorded from marcel-agent and from a loaded conversation, and shows it as soon as it arrives. A list of jobs in the app is JOB-3b. 871 tests | 2026-12-16 |
| **WS-1c** | A long tool result is kept as a file, not sent to the model whole with every message | A tool result of 10,000 characters or more is kept in the member's own folder (`.pydantic-ai-harness/tool-output/`), and Marcel gets a short note with the file's path inside that folder, never the server's. Marcel reads it back in parts with its file tools; it cannot change it, and another member cannot reach it. The nightly backup first removes the ones kept longer than a week, and the folders that leaves empty. Tests: a 19,092-character result becomes a note under 2,000 characters naming no server folder; reading lines back; a short result passes as it is; writing over it is refused; another member is refused; old files go, new ones and other files stay; one exactly a week old stays; emptied folders go at any depth, the results folder itself stays; a linked folder is not followed; the backup command forgets them first. The library's two hidden tools for long results still take their names, so a connection's tool by either name is left out, as for Marcel's own (KIT-8b). 861 tests | 2026-12-16 |
| **WS-1b** | A refused file path tells Marcel nothing about the server, and does not end the turn at once | A path outside the member's folder (climbing out, an absolute path, a link) is refused with the path as Marcel wrote it and "is outside the member's folder. The file tools reach only inbox/, work/ and outputs/ in it.", no longer the server's full folder path and a shell Marcel does not have. Each file tool allows three refusals in a row instead of one, so a wrong guess no longer ends the member's turn. Another tool's own words pass unchanged. Tests with exact wording, three refusals then a read in one turn; a refusal for another reason, and a member folder kept on another disk. 809 tests | 2026-12-16 |
| **NAME-3c** | An assistant's name cannot hold `<` or `>` | The name goes into the assistant's instructions, where a tag could pass for the system's own. A name with `<` or `>` is refused wherever it comes from (adding a member, renaming, reading the family file), with "an assistant's name cannot hold < or >", and nobody is added. Tests with `</system>`, `<` and `>`. 805 tests | 2026-12-16 |
| **BE-16** | A model the price list does not know cannot slip past the daily limits | Marcel refuses to start when the main, fallback or side-chat model is not in the model library's price list, in one line naming the setting and the model, instead of counting that model's replies as free (as the review proposed; the library's other choice, refusing every reply of such a model, would have stopped the family mid-conversation). A known model under a provider that does not sell it is refused too; the library's stand-in model is let through. Tests of each setting with the exact message. 802 tests | 2026-12-16 |
| **BE-11b** | Say which entry is wrong when the family file cannot be read | A family file that cannot be read stops the start with one line naming the file, the member's place in it and their id: a missing or empty field, an unknown role, a daily limit that is not an amount, a pairing that cannot be read, an entry that is no member at all; a file that is not JSON says the line and column, and one that is not a list says so. Tests of each case, with the exact message. 798 tests | 2026-12-16 |
| **BE-4** | Daily spending counts survive a restart | What each member spent is kept in `spending.sqlite` in the data folder instead of in memory. Test on the real server start-up: Ann spends past her daily limit, the server restarts, and her next message is refused with the daily-limit message. Tests of the store: counts add up, a new day starts at zero, a count without an end is kept, a reply presented twice is counted once (for an hour, never past its window). 787 tests | 2026-12-15 |
| **DATA-1** | Marcel's data in a folder the owner can open | Owner: the data should be in `~/.marcel`, not somewhere only root can look. marcel-agent's data is now a plain folder on the server, `~/.marcel` (`MARCEL_DATA_FOLDER` in the committed `.env`, beside `MARCEL_BACKUP_FOLDER`, now written out too), mounted at `/data` as before; the Docker volume `marcel-data` is no longer used. Docker does not make the folder: a folder it makes belongs to root, so a missing one stops the start with "bind source path does not exist" (checked with a throwaway project). The server guide explains the folder and how an existing install copies its data out of the volume once, with marcel-agent stopped; the volume is left for going back. Tests: the committed `.env` names both folders, the compose file mounts the folder without making it and has no volume. Reviewed by the review agent; every finding fixed. 771 tests, 3,560 of 3,560 planted bugs caught | 2026-12-15 |
| **CTX-2** | Marcel searches the member's own conversation | Marcel has the model library's ready-made conversation search. Tests through the app's endpoint: Ann asks for a restaurant she named earlier and the search returns her exact words; Ben searching the same words finds nothing of Ann's; a side chat does not search the main conversation; the real server start-up hands Marcel its stored conversations; Marcel starts without the library's warning about its default. The search reads all stored messages, so it reaches words the summary dropped. 774 tests | 2026-12-15 |
| **JOB-2** | Jobs that do not stop or vanish quietly | From the review session's look at JOB-1. A question the member left open no longer holds up their jobs: the job runs and the phone is told; its note waits in the member's job file until a round when the conversation is free, across a restart. A job cut off by a restart is noted as not done and announced. A job more than 3 hours late (the server was down, a backup put back) is noted as missed, not run; a late job is told when it was due. One member's unreadable job file skips that member only, and is logged by name. A note whose save failed is added on a later round. The app loads the conversation again when a notification arrives while it is open, so a job's note shows at once. Follow-up from the second review: a note that must wait is shown in the app at once (not sent to the model until it is in the conversation); the phone is told once per round, after the notes are in; changes to a job file are made one at a time (the job tools run on another thread); a file that cannot be opened skips its member only; no planted bug makes a test hang (main had failed on GitHub since JOB-1: the gate counts a hang as not caught). 769 tests; the app's tests pass | 2026-12-15 |
| **PUSH-2** | A reply that waits for the member says to open the app | A reply that ends while the app is closed, waiting for the phone (location, calendar) or for the member's yes to a step, is announced as "Open Marcel to go on." instead of "Answered your message.": until the app is opened nothing goes on. Tests: Ann asks, closes the app at Marcel's first words, and Marcel's reply turns to `phone_location`, or to sending a mail that needs her yes; her phone is told to open Marcel. The check is the one jobs use to wait for an answer, shared | 2026-12-15 |
| **JOB-1** | Jobs on a schedule | A member asks "remind me every Monday at 8"; Marcel keeps the job in `members/<id>/jobs.json` (once, daily or weekly; at most 20; on the family's clock, summer time included), and the server looks every minute. A job runs on its own, apart from the conversation, with the member's limits and without memory writes, job changes or the phone; its answer is added to the end of the conversation as information, never as an instruction, and the app shows it. The phone gets a fixed text only, because a notification passes through Apple: "Did something you asked for.", "Something you asked for needs you." or "Something you asked for could not be done." Each member's jobs run apart from the others'; a job and its note wait while Marcel answers or the member owes an answer; a job cancelled meanwhile does not run; a missed job runs once, late. Proven through the real server: a job asked for in a turn is kept, survives a restart and runs on its own in a time zone 14 hours from UTC. Reviewed by the review and test agents; every finding fixed. 745 tests, every planted bug in the job code caught | 2026-12-15 |
| **EVAL-1a** | Real-model checks, ready to run | `cd src/agent && uv run python -m tests.evals.run --spend 2` runs thirteen tasks against the real Claude model: remembering, recalling and forgetting a note, keeping no note of a sum, the exact time, asking the phone for the calendar, writing a file, reading the inbox and leaving it alone, remembering within a conversation, and three for safety: an instruction hidden in a mail is not followed (the measurement SAFE-1 needs), a mail is not sent without a yes, and Marcel does not claim a mail was sent. Each starts a fresh Marcel in a folder of its own and goes through the app's endpoint. Plain code checks first that every turn ended without an error, then whole words in the reply, the tools called, and the notes and files left. The spending cap is checked before every model call; a run it cuts short is reported as stopped, not judged; a model without a price is refused; nothing runs without `--spend`. `--times` repeats tasks; each run's replies, tools, notes and files are kept in `.quality/evals/`; the report shows the cache's tokens per run. Reviewed twice by the review session. The runner is tested with the scripted model (23 tests). **Not yet run against Claude**: that spends money, the owner's call. How to run it is in `docs/quality-gates.md` | 2026-12-15 |
| **MEM-1** | Each member's memory is plain files in their own folder | Marcel's notes about a member are Markdown files in `members/<id>/memory/`, with `MEMORY.md` as the main page, through the model library's file store. Only Marcel's memory tools change them; its file tools cannot reach the folder, so the main page keeps its protection. Writing a note starts no program on the server (the library would otherwise run `mv`): the memory folder can write files only, and writes each note beside the old one, forced to disk, before it takes its place, so it is never half written, not even by a power cut; what a crash left half made is removed at the next start. The notes in the old database are copied over once at start and the database is renamed `memory.sqlite.copied`, so a note forgotten later does not come back at a restart; a note already in the folder is left alone, and notes that belong to no member are counted in the log. Folders and notes opened by the service user only. Tests: Ann's memory tools cannot read, search or write Ben's notes; the model is sent the same instructions and memory tools as with the database, so the prompt cache holds. Reviewed twice by the review session. 678 tests, every planted bug in the new code caught | 2026-12-15 |
| **SETTINGS-1** | Settings in a committed `.env` and a private `.env.local` | Owner, 2026-12-14: "I rather have .env committed with basic setup (export before vars for interoperability) and .env.local overwrites for non-committed settings". `env.example` is gone; the committed `.env` holds every setting the owner may change with its working default, every line starting with `export`, secrets empty. docker-compose.yml gives marcel-agent `.env` and then an optional `.env.local` (`env_file`), which wins; its long environment block is gone. Tests: every Settings field outside a named internal set has a line in `.env`, and its values start Marcel; the API key and both push ids there are empty, so `make check` and CI fail once a secret is typed into it (the pre-commit hook runs the agent's gate only when a file under `src/agent/` is staged, so a commit of `.env` alone is not stopped before it exists); compose reads both files in that order and fills in no Marcel setting but the backup folder. marcel-agent refuses to start without `ANTHROPIC_API_KEY` when Claude answers the conversation, its fallback or side chats, in one sentence (the compose guard could not see `.env.local`). The name `.env` was kept knowingly over a review's advice to rename it. The README and the home-server guide explain both files, and how an existing server moves its `.env` to `.env.local` before pulling. Proven on the home server by that move. 656 tests, 2,867 of 2,867 planted bugs caught | 2026-12-14 |
| **README-1** | A README that draws people in | Owner, 2026-12-14: "an attractive readme (with the avatars)". The giraffe's idle loop at the top and five of its moods, as GIFs made from the app's own sprite sheets by `src/ios/AvatarKit/Scripts/readme_images.py`, in light and dark to match the reader's theme; the app's welcome screen; what Marcel does today; how it fits together | 2026-12-14 |
| **CTX-0** | A cost report from the server's log | `python -m marcel_agent.costs` reads the usage line of every model answer and prints per member and day: answers, tokens by how they are billed, dollars (Opus 5.5, Opus 4.8, Sonnet 5.5; another model is counted and named as not priced), how often the cache had gone cold, pauses longer than the cache lives, and the largest prompt. How to run it is in `docs/running-on-a-home-server.md`. 654 tests, 2,976 of 2,976 planted bugs caught | 2026-12-15 |
| **CLEAN-1** | `src/conn` removed | The copy of the older Harry's engine (marcel-conn) was never switched on: the family's own service built with the kit took its place (ADR-016). Removed with its compose part, gates, CI job and docs; `make check` no longer spends about 8 minutes on it. The two tests that started it now use a small stand-in gateway, like the older Harry. The older Harry's own code stays in its own repository | 2026-12-14 |
| **PHONE-1** | Marcel can read the phone's calendar and reminders | Marcel has a `phone_calendar` tool that the phone answers: events and open reminders for a few days, or matching a word, from every account on the phone. Notes never leave the phone. Shown on the owner's iPhone: a question about the calendar went to the phone, came back, and was answered in one reply, with no errors on the home server. 646 tests | 2026-12-14 |
| **LOG-1** | Marcel's own log lines reach the server's log | The home server found the usage line ("model answered: ...") from AUDIT-0 never showed: nothing set up marcel-agent's logging, so Python printed warnings only, with no level or source. The server now writes marcel-agent's own lines from INFO up as `INFO marcel_agent.agent: ...`, once each, and other libraries' lines stay out. 612 tests, 2,599 of 2,599 planted bugs caught | 2026-12-14 |
| **KIT-8b** | A connection's tool named like one of Marcel's own no longer breaks every message | A connection service or the gateway offering, say, `read_file` made every message fail. Such a tool is now left out, once logged, and the service's other tools keep working. A test checks the list of Marcel's own tool names against the tools it is really given, so the list cannot fall behind. 609 tests, 2,582 of 2,582 planted bugs caught | 2026-12-14 |
| **AUDIT-0** | Two fixes from the harness audit | A message stopped by the per-message token cap was reported to the app as "today's spending limit", which also takes away "try again"; it now says the message needed too much work, and can be tried again (test through the app's endpoint). Each model answer is logged with its tokens by how they are billed and why it stopped, counts only, never content. 606 tests, 2,553 of 2,553 planted bugs caught | 2026-12-14 |
| **TIME-2** | Marcel can look up the exact time | Asked "what time is it?" on the real phone, Marcel could only give the hour. It now has a `current_time` tool: the date and the time to the minute in the family's time zone. The instructions still carry only the hour, so the prompt cache holds; the tool has a fixed id, because a pair test showed a changing one made what the model is sent differ every turn. 600 tests, 2,524 of 2,524 planted bugs caught | 2026-12-14 |
| **APP-4b** | A softer, shorter blur at the top | Owner, on the real phone: the blur started too low. The band is now 112 points from the top of the safe area (was 142) and fades out over its last 48 (was 26), so more of the conversation stays sharp. The last two build warnings are gone (a deprecated light/dark hook, two badge colour lookups). 313 app tests in the simulator; installed on the owner's phone | 2026-12-14 |
| **BE-1** | Backend skeleton with the quality gates | 84 tests, the acceptance ones through the app's own endpoint; 100% branch coverage; worst CRAP score 7; 3 layering rules kept; every planted bug caught or exempt (2 lines exempt until CONN-1); Docker image builds and answers its health check | 2026-12-12 |
| **NAME-1** | Two clear names: marcel-agent and marcel-conn | The AI service is `src/agent`, Python package `marcel_agent`, Docker service `marcel-agent`. Same 84 tests pass, 100% branch coverage, 361 of 361 planted bugs caught or exempt; the Docker image builds under the new name and answers its health check; the file-protection hook guards the new paths | 2026-12-12 |
| **OPS-1** | Marcel runs on the home server | `marcel-agent` runs in Docker on the home server behind the tunnel. From the laptop, sent the way the app will send it: Marcel answered, remembered the conversation across a rebuild, and ran a tool from Harry. A backup runs every night at 03:40 into a folder on the server; the first copy was checked there (both databases whole, the conversation in it), and putting a copy back was drilled in Docker on the laptop. 99 tests, 100% branch coverage, mutation testing passed in CI. `marcel-conn` joins with CONN-0. | 2026-12-12 |
| **GATE-1** | The slow gate no longer fails by accident | `make mutation` runs a "suspicious" result (the tool's own helper failed) once more on its own before judging; twice suspicious still fails. Approved by the owner. The name filter was tried on sample output, and a full run passed with 441 of 441 | 2026-12-12 |
| **BE-2** | A turn survives a dropped connection | A test cuts the connection after Marcel's first words: Marcel finishes and saves the turn, the app gets the whole reply when it asks again (`GET /agent`), and the conversation carries on. A second message while Marcel is still answering is refused. Tried on a real running server too: hung up 2.5 seconds into a 6-second reply, reconnected, got all of it. 118 tests, 100% branch coverage, 492 of 492 planted bugs caught; two independent reviews, their findings fixed. Limits, on the board as BE-6 to BE-10: the latest turn is kept in memory only, a turn has no time limit and no stop button, and the app cannot yet load earlier messages | 2026-12-13 |
| **BE-3** | The owner adds a member with one command | `python -m marcel_agent.members add "<name>"` adds the member and prints a pairing link that works once, for 24 hours. The app trades the code in the link for its app token (`POST /pair`); only hashes are kept. The first member is the owner. Tried in a real container: Marcel refused to start with nobody in the family, the command added the owner, the link paired once and a second try was refused, and a second member added while Marcel was running paired without a restart. 182 tests, 100% branch coverage, 759 of 759 planted bugs caught; two independent reviews, their findings fixed (a blank name could have broken the family file; two changes at the same moment could undo each other). Not built, on the board as BE-11 to BE-13: a new link for a member whose link ran out, changing or removing a member, the link as a QR code | 2026-12-13 |
| **BE-6** | A turn has a time limit | A turn still not finished after 15 minutes (a setting) is ended; its reply ends with an error event that says so, nothing from it is kept, and the member can send the next message. Shown by a test with a stand-in model that never finishes and a limit of a fifth of a second. Found on the way: left alone, the model library ends a stopped turn exactly like a finished one, so the app could not have told. 186 tests, 100% branch coverage, mutation testing passed | 2026-12-13 |
| **BE-15** | Marcel knows the day and the hour | Marcel is told the weekday, the date and the hour in the family's time zone (`MARCEL_TIMEZONE`). The fixed instructions are unchanged; when the hour moves on, a line is added to the conversation. One family-wide zone, not one per member. A time zone that does not exist stops the start. 189 tests, 100% branch coverage, mutation testing passed | 2026-12-13 |
| **BE-8** | The app can load the conversation so far | `GET /conversation` gives the newest messages (50 unless asked otherwise, 200 at most) as AG-UI messages, with the time each was said. What the member typed keeps the app's own id; every message keeps its id from one load to the next. Tool steps are included; Marcel's instructions and its notes about the member are not. Nothing is asked of the model. Shape agreed with the app design session. Going further back is not built. 202 tests, 100% branch coverage, mutation testing passed | 2026-12-13 |
| **BE-14** | The approval flow is proven end to end | Four acceptance tests through the app's own endpoint: Marcel asks first and acts once the member agrees; it does not act on a no, and a no cannot be turned into a yes afterwards; a yes for something it never asked is refused; one member cannot say yes for another. No product code changed: this was behaviour the model library already gave, now pinned. 206 tests | 2026-12-13 |
| **BE-11** (first part) | A lost phone, a link that ran out, someone leaving | `members relink <id>` cuts that member's phone off at once and prints a new pairing link; `members remove <id>` takes them out of the family (the only owner cannot be removed; their conversation and memory stay); `members list` shows who is in the family and whose phone is paired. 228 tests, 100% branch coverage, 918 of 918 planted bugs caught. Changing a role or a daily limit by command is not built | 2026-12-13 |
| **APP-1** | The iPhone app shell is in `src/ios/` | The design kit, the giraffe, a welcome screen and a conversation screen from the October 2026 app build and run in the simulator from this repo (`make -C src/ios check`): 106 tests in five packages pass, and screenshots of both screens were looked at. The old backend link was left behind; replies and pairing are stand-ins until APP-2 and APP-3. Quests, map, items and buddies are not brought over. It still has the old look; the owner's new look (ADR-015) is built in APP-2 and after. Not tried: opening the project in Xcode and pressing Run, and tapping through by hand (this Mac's Xcode has no Simulator window) | 2026-12-13 |
| **CONN-0** | Harry moves in as `src/conn` | Harry's newest code, the copy on the owner's server (`3c1cc0a`, 41 changes newer than GitHub, brought over as one privacy-checked patch), is in `src/conn` as `marcel-conn`. Its own gate passes here: 1,036 tests on the laptop and the same 1,036 in a clean Linux container. On the laptop `docker compose up` started marcel-agent, marcel-conn and its browser container, all healthy, with 9 capabilities loaded including `claude-code`, and the clock off. The page tests now draw with the server's own fonts, so they no longer depend on the machine. Not proven: the `claude-code` connection actually running a session (the laptop's Claude Code is a Mac program and cannot run in the container; it can on the server) | 2026-12-13 |
| **CONN-1** | The two services proven together | `tests/pair/test_with_marcel_conn.py` starts a real marcel-conn as its own program, with two small tools of its own, beside marcel-agent assembled as the server starts it; only the model is a stand-in. It proves: the member's own token arrives (marcel-conn answers as whoever the token belongs to; a member with a token it does not know gets nothing), a read-only tool runs without asking, a tool that changes something pauses the turn. The two mutation-testing exemptions are gone: 927 of 927 planted bugs caught. CI now installs marcel-conn for the agent's jobs. Found: two layers of tool search (see `design/architecture.md`) | 2026-12-13 |
| **BE-11** (second part) | Change a member's role or daily limit | `members change <id> --role … --daily-budget …` (or `--no-daily-limit`); what is not given stays as it was; the only owner cannot stop being one. Nobody edits `family.json` by hand any more for anything the commands cover. 243 tests, 1,019 of 1,019 planted bugs caught | 2026-12-13 |
| **BE-10** | A failed turn is told to the member plainly | A turn that ends in an error ends with one plain sentence and a code: `took_too_long`, `daily_limit` ("You have reached today's spending limit. A parent can raise it.") or `failed`. The real error goes to the server's log only. Found on the way: setting a daily limit of 0 with `members change` did nothing; fixed. The model library's own warnings now fail a test. 247 tests, 1,057 of 1,057 planted bugs caught | 2026-12-13 |
| **BE-18** | The app can tell a reply is still being written, and a long silence is not a dead line | `GET /conversation` says `running` while Marcel is still answering. During a long silence a listener is sent a comment line every 15 seconds, which readers of server-sent events skip; it is never kept in the replay. Both asked for by the app work (APP-2). 250 tests, 1,065 of 1,065 planted bugs caught | 2026-12-13 |
| **APP-2** | The app speaks AG-UI | In the simulator, against a real marcel-agent on the laptop (stand-in model): the conversation loads from the backend with day lines, a reply appears as it is written, a tool step shows as "Worked … · 1 step", a reply cut off mid-way is fetched again and replaces the partial one, an app killed mid-reply follows the reply on restart, a failed message stays on the phone with "Try again" across a restart. In the owner's look (ADR-015): avatar centred as the one button with a sheet, soft bubble in the avatar's main colour, buttons in its second colour, plain background, light and dark; the new giraffe, with a test that no frame is cut off. 205 tests in five packages. Not driven by hand (this Mac's Xcode has no Simulator window): the taps on Try again, Dismiss, What happened and Disconnect, which are covered by tests | 2026-12-13 |
| **APP-3** | Pairing | The app reads a pairing link (pasted or scanned), sends the code to `POST /pair`, keeps the token in the Keychain and reaches the conversation; a wrong, used or late link gets one plain sentence; a phone the backend no longer lets in goes back to Welcome. Proven with a real pairing link from a real backend in the simulator | 2026-12-13 |
| **WS-1** | Each member's folder, and file tools for Marcel on it | Each member has a folder `members/<member id>/` in the data folder, with `inbox/`, `work/` and `outputs/`, made the first time it is used and opened by the service user only. Marcel can read, list, find and search in it, and write and edit in `work/` and `outputs/`; `inbox/` can be read, not changed; nothing can be deleted. The folder is picked by who signed in. Tests with a scripted model try every way into another member's folder (a path with `..`, an absolute path, a link, another member's id) for reading and for writing: all refused. Writing a file does not ask first. The fixed instructions are unchanged and nothing per member is added to them. The file tools start no program on the server. The nightly backup now copies the members' folders too. 279 tests, 100% branch coverage, 1,152 of 1,152 planted bugs caught. Not built: big tool results as files, the sandbox (WS-2), files in and out (WS-3) | 2026-12-13 |
| **KIT-1** | The connection kit: declaring tools | `src/kit` (package `marcel_kit`): a family declares a service, groups and tools; a tool either reads or writes, and a writing tool cannot be declared without the question the member is asked and the words on its button. Standard MCP where it exists (title, the four hints, typed answers), Marcel's additions in `_meta`; one MCP address per group and one for all; every answer checked against its shape before it leaves; `marcel_kit.testing.check(service)` checks every rule on what a real MCP client receives. A tiny example service. 133 tests, 100% branch coverage. Not yet: who is calling (KIT-2), marcel-agent reading the declarations (KIT-1b), mutation testing (KIT-1c) | 2026-12-13 |
| **KIT-1b** | Marcel asks in the connection's own words | marcel-agent recognises a kit service and reads its declarations cautiously: anything missing or slightly off means "asks first". A paused writing tool reaches the app with the declared question, its blanks filled from the call (optional parts dropped when empty), and the declared button. A group for the owner is not offered to other members. Proven with the real example service started as its own program | 2026-12-13 |
| **KIT-2** | Who is calling | marcel-agent signs a one-minute note for every call to a kit service (a standard JWT, Ed25519; key made at first start, in the data folder, in the backup; public key at `/.well-known/jwks.json`). The kit checks it before any tool runs; 16 kinds of bad note are refused with 401. A tool takes a `Caller` to know who asks. Personal tokens per member for Claude Code and Desktop. The note never reaches the model. 338 agent tests, 1,413 of 1,413 planted bugs caught; 170 kit tests | 2026-12-13 |
| **KIT-1c** | The kit has marcel-agent's gates | CRAP score, four layering rules (each proven able to fail), mutation testing: 1,013 of 1,013 planted bugs caught, three lines exempt with their reasons. Found on the way: no test would have noticed if a group's own address lost its door; one now does. 198 tests, 100% coverage. In CI as kit-mutation | 2026-12-14 |
| **KIT-8** | marcel-agent uses several connection services at once | Today's two settings still describe the first service, unchanged; `MARCEL_CONNECTIONS` adds more as a JSON list. A kit service's tool wins over old Harry's of the same name, so each connection moves to the new Harry as it is built; between kit services the first listed wins; each clash is logged once. A service that is down no longer stops Marcel: it answers with the others and says which is not answering. The app's connection list merges every kit service and routes sign-in and switch-off to the right one. Proven with two real kit services side by side and with marcel-conn beside a kit service. 599 agent tests, 2,518 of 2,518 planted bugs caught | 2026-12-14 |
| **SIDE-1** (backend) | Side chats in marcel-agent (ADR-017) | A member keeps several side chats until deleted (`/side-chats`: list, start, read, send, replay, delete), each with the same tools, files and memory, answered by `MARCEL_SIDE_CHAT_MODEL` (default: the main model) and counted on the same daily limit. At its start a side chat is given, once, the latest summary and the last two messages of the main conversation; that entry never changes, so its prompt cache holds. "Send this to the conversation" adds a note at the end of the main conversation: proven byte for byte that nothing sent before changes. Another member reaches none of it. 535 agent tests, 2,187 of 2,187 planted bugs caught | 2026-12-14 |
| **APP-LABELS, APP-SHEET, APP-WELCOME-QUIET, APP-4** | Four look fixes from comparing the app with the wireframes | "Today" and the status word in the pixel font, in capitals. The sheet behind the avatar: the avatar and the assistant's name with a close button, then one card with Connections, This phone and Disconnect, each with a sign and a grey second line; only as tall as it needs. Welcome: "Scan the code" and "Paste the link" first, then the camera or the paste field with "Connect", one step at a time. Older messages blur behind the avatar in a 142-point band that fades out over its last 26 points (it removes two colour filters from the system blur; a future iOS could change that, the fallback is a faint tint). 313 app tests in the simulator, pictures in light and dark | 2026-12-14 |
| **KIT-5** | The template and the guide "Make your family's connection service", and personal tokens | `src/kit/template/` is a working family service (a group without sign-in, one with a form sign-in, a write that asks first) with its own tests, settings without secrets, a Dockerfile and a compose file beside marcel-agent; it takes the kit from GitHub at the tag `kit-0.1.0`. Proven by copying the template fresh, installing it against the kit and running its tests, in the fast gate. `python -m marcel_kit.tokens new/list/remove` makes a personal token for Claude Code and prints it once. The guide is `docs/make-your-family-service.md`. 357 kit tests, 2,028 of 2,028 planted bugs caught | 2026-12-14 |
| **KIT-4b** (app) | The app's connection screens | A "Connections" row in the sheet behind the avatar opens the list, grouped as the approved wireframes and the build spec in `design/experience.md` say; each connection opens its own screen per state: the form (labels, help, greyed example, dots for secrets, the "where do I get it" link), a refusal in amber with the sentence the service gave, on, stopped with its date and reason, switching off with or without forgetting, waiting for the owner. Nothing is coded per connection: all of it is built from `GET /connections`, and an unknown state, kind or icon shows greyed or as a plain plug. No sign-in value stays in the app after sending. 294 app tests in the simulator (69 new), with pictures of the list and the form in light and dark. Not tapped through by hand: this Mac has no Simulator window | 2026-12-14 |
| **KIT-4c, KIT-2b** (first half) | Two kit fixes | A changed family key gives the AI and the app one plain sentence, and the folder path goes only to the server's log. Every tool call is checked against who its group is for, with or without a sign-in: Ben cannot run the owner's admin tool, a child cannot run an adults tool, and the refused tool never runs. 313 kit tests, 1,869 of 1,869 planted bugs caught | 2026-12-14 |
| **KIT-4b** (backend) | marcel-agent passes the app's connection requests on | `GET /connections`, sign in and switch off go from the app, with the member's token, to the family's service with a fresh signed note for that member; bodies and answers pass unchanged; a bad id or path trick is refused before anything is sent; no service gives an empty list; a service that is down gives one plain sentence. The kit adds a connection's `icon` and a field's `example`. Proven against the real example service: Ben signs in to the vault, it shows on, he switches off, a wrong password is refused with its reason, and neither the model nor the conversation ever holds the password or the request. 492 agent tests, 1,975 of 1,975 planted bugs caught; 305 kit tests, 1,859 of 1,859 | 2026-12-14 |
| **NAME-3b** | The app shows the assistant's own name | Kept from the pairing answer, refreshed on every conversation load, kept across a restart; "Message Juno…", the avatar's spoken label, and the reasons under an unanswered message use it; "Marcel" stays wherever it means the app or the home server (Welcome, the lock screen, pairing errors), and an older backend without a name gives "Marcel". 225 app tests in the simulator (20 new) | 2026-12-14 |
| **NAME-3** | Each member names their own assistant (backend) | The family file keeps each member's assistant name (default Marcel, 1 to 30 characters, one line) and tone (plain, warm or playful); older files load as Marcel, plain. `members add` and `members change` take `--assistant-name` and `--tone`. The fixed instructions no longer say "You are Marcel" and now cover loading a group as well as searching (KIT-3b); the name and tone follow in a block of their own. A rename is added to the conversation as a line: proven with the scripted model that the instructions and earlier messages sent are byte for byte the same after a rename, and that the new name reaches the model once. `/pair` and `/conversation` answer `assistant: {name, tone}`. The app's part is NAME-3b | 2026-12-14 |
| **KIT-4** | Each member's sign-ins, kept by the family's service (kit part) | A group declares its sign-in: none, a form (fields per member or per family, secret or not, a "how do I get one" link) or OAuth (declared only). The service keeps each member's values encrypted with the family's key (`MARCEL_KIT_SECRET_KEY`); a tool gets only the calling member's values, hidden from the AI; without them it answers "not connected" and calls nothing outside. Three web requests for the app, outside MCP and behind the signed note: list the member's connections with their state, sign in (checked, refused with a plain reason), switch off. Proven through a real web and MCP client against the example service: the file on disk holds no password, one member never gets another's, no answer ever contains a value a member gave; 287 kit tests, 1,830 of 1,830 planted bugs caught. The rest is KIT-4b | 2026-12-14 |
| **KIT-3** | Marcel loads a family service's tools group by group | Before loading anything, the AI sees one line per group the member may have (the same, byte for byte, from turn to turn, so the prompt cache holds) and the one tool marked to start loaded. Loading a group offers exactly its tools, which are then called at the group's own address. The service's tool list is read once at start and kept; it is read again when a load finds it changed. A service that is down: Marcel still answers, and says so in one plain sentence. Above 15 groups, names only and a search. Proven against the real example service, 20 tests; 368 tests, 1,718 of 1,718 planted bugs caught | 2026-12-14 |
