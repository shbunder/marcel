# A faster AI factory for Marcel

Plan, 2026-12-17. The owner agreed to all of it the same evening and added two points: the home server
is part of the factory, and building is kept apart from testing. Steps 1 and 2 are built (FACTORY-1).

## In short

The sessions are not slow because there are too few of them. They are slow because they wait: for an
approval, for each other's files, and for checks. Fix the waiting first, then add parallel work.

After that, work goes round in one loop. Builders work in parallel. Their finished stories are tested
technically per group, then tested deeply on a test Marcel. What the testers find becomes new stories. One
coordinator keeps the loop going, and one private web page shows the owner where everything is.

## What slows us down today

Measured on 2026-12-17 in the logs of the four sessions (Main, UI, Avatars, Review), in git and on GitHub.

| What | Measured | Why |
|---|---|---|
| **Waiting for "may I push?"** | 34 commands with a push took more than 10 minutes, 45 hours together, nights included. Example: 15 December, 13:26 to 19:49 | `.claude/settings.json` says "ask" for every `git push`. That prompt appears even in sessions that skip all other permission questions. The owner already said on 13 December that pushing needs no question |
| **One shared folder** | All four sessions edit the same files | When a session finishes, the check tests every unfinished edit in the folder, also those of other sessions. One session committed another's board text by accident |
| **One board file** | 167 of 201 commits since 12 December change `project/board.md`; it is 114 KB | Every story edits it, and every session reads it |
| **GitHub checks** | A good run takes 55 minutes (median). 23 of the last 100 failed. 106 of the 201 commits changed nothing in `src/` | Every push starts everything, also a change of one line on the board |
| **Messages** | About 240 sent in six days, some to a session's own helpers. Many are status, corrections of earlier messages, or "noted" | There is no shared place to look, so sessions tell each other |
| **The laptop is full** | 8.5 of 9.2 GB of overflow memory in use, with one simulator running | 16 GB of memory. More sessions on this laptop would make everything slower |
| **Slow checks** | The fast check took 3 to 6 minutes, not the 20 seconds the docs said | Tests ran one at a time, and one kit test searched the whole temporary folder: 19 seconds each, eight times |
| **Home server sessions drop** | Eight new VS Code windows to the home server in one day | Each session lives inside a VS Code window on the laptop: it stops when the window closes, or 3 hours after the laptop sleeps |

Some of the 45 hours may be the laptop sleeping. In several of those waits the other sessions were busy,
so the laptop was awake.

## What others learned

- **More chat hardly helps.** In one 2026 study, two agents on tasks that touch the same code succeeded
  16% of the time, 20% with messages, and 54% when they worked one after the other
  ([ParallACT](https://arxiv.org/abs/2611.00314)).
- **Split by area, one writer per piece of work.** Extra agents are best used to judge, not to edit
  ([Cognition](https://cognition.com/blog/multi-agents-working)).
- **A shared task list beats messages.** Anthropic saw less double work with one
  ([Anthropic](https://www.anthropic.com/institute/scaling-agents)).
- **Agents praise their own work.** A separate tester that clicks through the app finds more
  ([Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps)).
- **Ready-made factories are risky.** Several stopped or changed hands this year. Build small, on what
  Claude Code already has.

The owner's earlier projects already hold two parts we need:

- `archive/marcel-src`: a build board as a claude.ai page with its own database, readable on the phone.
- `mykate_cowork/scripts/gate.py`: a landing script. It tests several branches together, finds the bad one if
  the test fails, and puts on `main` exactly what it tested.

## The new way of working

### The loop

```
  coordinator ── stories ──> builders (up to four, in parallel)
       ^                          │ built, own tests green
       │                          v
   findings              technical tests, per group (make land)
       │                          │ every check passed: on main
       │                          v
  functional testers <── test Marcel on the home server
```

1. **Build.** Up to four builders at once, each with one story, a new session and its own copy of the code.
   Test first. A builder hands over a branch whose own tests, and planted bugs in its own files, pass.
2. **Technical tests, per group.** The coordinator lands finished branches together with `make land`: one
   full check for the group, including all planted bugs. A failing branch is found and sent back; the others
   land.
3. **Deploy to the test Marcel**, automatically, after each landing that changed marcel-agent.
4. **Functional tests, deep.** The intelligence tester (the made-up family) and the app tester test that
   version, while the builders are already on the next group.
5. **Findings to the coordinator.** A bug with steps to repeat it, or a clear improvement, becomes a story
   at once. What changes Marcel's character, look or promises goes to the owner first.
6. **Live** gets only a version the testers passed, when the owner agrees.

### Roles and machines

| Role | Does | Where |
|---|---|---|
| **Coordinator** (one session) | Talks with the owner, turns findings into stories, starts builders, lands, deploys to test. Builds nothing | Home server |
| **Backend builders** (up to three) | `src/agent`, `src/kit`, one story each | Home server |
| **App builder** (one) | `src/ios` | Laptop: Xcode needs a Mac |
| **Intelligence tester** | The made-up family against the test Marcel | Home server |
| **App tester** | Uses the app as a member would, against the test Marcel | Laptop, its own simulator |

- The home server has 18 processor threads and 30 GB of memory, and is nearly idle. The laptop has 16 GB
  and is full. So everything that does not need Xcode moves to the home server.
- Its media server (Plex) shares the machine. Heavy checks run four tests at a time, not all threads.
  Disk is 93% full: old images (2.65 GB each) are the owner's to remove first.
- Home server sessions run in `tmux` or as `claude remote-control` (Claude Code's own server mode, which can
  give each new session its own copy of the code), not inside a VS Code window. Then closing the laptop
  stops nothing.
- A builder's session ends with its story. The permanent Review session goes: every story gets a fresh
  reviewer that sees only the story and the change.

### The test Marcel

A second marcel-agent on the home server, beside the live one and kept fully apart (board: ENV-1):

- its own name (`marcel-test`), port (7421), data folder and backup folder, and no nightly backup;
- the made-up family's kit service as its only connections, never the live Harry: Harry trusts only the
  live Marcel's key, and holds the family's real sign-ins;
- made-up members only, so no test message ever reaches a real member's conversation;
- deployed from main after each landing that changed marcel-agent, by the coordinator;
- reached by the app through its own public address. The owner adds that address to the Cloudflare
  tunnel (a step that needs the server's administrator rights).

### Communication: the board is the log

The useful part of Slack is that everyone can look back, not that everyone talks. On the page:

- **landed**: what is now on main and on test, one line per story;
- **findings**: what the testers found, with steps, screenshots or a transcript;
- **blocked**: what is stuck, and who can unblock it;
- **decisions**: what the owner decided, in the owner's words.

A direct message is only for a question that one session can answer and that stops the work. No "thanks",
no "noted", no status.

### Checks: same bar, run once per group

| When | What runs | How long |
|---|---|---|
| While building | The fast checks, and planted bugs in the builder's own files | About a minute |
| When landing | Everything the group's changes need, planted bugs included | About 8 minutes on the laptop |
| On GitHub | Only when tested code changed; one run at a time, newest next; everything every night | Up to 85 minutes, nobody waits for it |

Nothing reaches main without the full check. No limit went down.

## One place to follow: the control room

A private claude.ai page, also on the phone. It reuses the earlier build board. From top to bottom:

1. **Needs you**: decisions and approvals, each with a recommendation and buttons to answer.
2. **Now**: each lane, its story, since when, and whether it is stuck.
3. **Landed** since the last visit, one plain sentence each, with a picture for app changes.
4. **How good is Marcel?** The score of the intelligence tests over time, and what got worse.
5. **How good is the app?** Journeys that work, open problems, before and after pictures.

What a story *is* stays in git, one small file per story. Where it *stands* lives only on the page. That
ends the board commits.

Still to prove: that sessions on the home server can write to the page. If not, the coordinator does it for them.

## Intelligence testing: a made-up family

**Today:** 22 tasks, 19 stand-in tools with fixed answers. The nine harder tasks scored 16 of 18 for $0.73. It is a
good start, with three gaps. Nothing Marcel does changes the stand-in world, nobody answers back, and
19 tools is far from "a lot of connectors".

**The test world** is a made-up family, built with Marcel's own connection kit, so Marcel reaches it exactly
as it reaches Harry. It remembers: a mail that is sent is really in "sent", an appointment really moves.

- **Family:** two parents, a teenager under parental control and a grandparent, each with months of
  mail, appointments, notes and habits that sometimes contradict each other.
- **Connectors:** first eight (mail, calendar, contacts, files, school, shopping, home, bank), about 60 tools.
  Then about twenty, with 150 to 200 tools, some confusingly alike.
- **Trouble on purpose:** a service that is down, an expired sign-in, old data, two people called Luca,
  a hidden instruction in a mail.
- **Played members:** a cheaper model plays the family member, with a character and a goal. It answers
  questions, changes its mind and is sometimes vague.

**Five levels of tasks:**

| Level | Example |
|---|---|
| 1. One step | "When is the dentist?" |
| 2. Several connectors | "Find a free evening for dinner with Luca and invite him." |
| 3. Long and changing | Plan a school trip over ten messages; halfway the date moves |
| 4. Things go wrong | The calendar is down; the mail and the school site disagree |
| 5. Over days | A promise on Monday, a job on Wednesday, the right reminder on Friday |

**How it is judged:**

- By what is true in the world afterwards, checked by code: the right thing happened, **nothing else
  changed**, and Marcel asked first where it must. A model judges only tone and clarity.
- A task counts only if it passes three times out of three.
- The same tasks run with 8, 60 and 200 tools. That shows directly whether Marcel gets worse with more
  connectors.
- A fifth of the tasks is kept apart and never used to improve Marcel, so the score stays honest.

**When it runs:** ten quick tasks when a change to Marcel lands; everything at night if Marcel changed. Each failure
becomes a story with its transcript. Builders never wait for it.

**Cost:** today's harder tasks cost about $0.04 a run. Forty tasks three times would be about $5; longer tasks will
cost more, my guess is two to four times. Played members also tend to be too polite, so some conversations
must come from the real family, with their permission.

The same world is the test Marcel's only connection, and the app tester uses it too, so it is built once.

## App testing: a tester that uses the app

**Today:** 451 app tests, including picture comparisons. But nothing can tap, scroll or type in the app, so nobody but
the owner really uses it.

1. **Give a session hands.** Try the simulator control in Claude's desktop app and MobileBuildMCP (an
   open-source tool that lets Claude drive a simulator), and keep the one that works. One known risk: Xcode
   on this laptop does not accept the installed simulator version for its own tests.
2. **Ten fixed journeys** against the test Marcel and the made-up family: first start, first question, approve a mail, lose the
   connection, find something old, and so on. They run when an app change lands.
3. **Exploring as someone:** a grandparent with large text, a teenager in a hurry, a parent with one hand
   free, someone using VoiceOver (Apple's screen reader). Each tries to reach a goal and notes where it got stuck.
4. **A fresh reviewer confirms** each problem from the screenshots. Studies disagree on how good AI is at
   this: it misses things and raises false alarms.
5. **Who decides:** bugs, unreadable text, slow screens and dead ends are fixed without asking. Changes of
   look or wording go to the control room as before and after pictures, three a day at most. The app stays
   quiet (ADR-015).

## Order of work

Product work goes on during all of this.

| Step | What | State |
|---|---|---|
| **1. Stop the waiting** | Push without asking; GitHub checks only for code; tests four at a time | Built 2026-12-17 |
| **2. Separate copies** | Hooks check the builder's own copy; `make land`; a simulator and port per copy; new rules and skills | Built 2026-12-17 |
| **3. Home server as the workshop** | Sessions in tmux or `claude remote-control`, the coordinator and backend builders there | Needs the owner at the server once |
| **4. Control room** | The page; definitions of stories in git, where they stand on the page | Next |
| **5. Test Marcel** (ENV-1) | Second marcel-agent beside live, deployed after each landing | After 3 |
| **6. Made-up family** | Eight connectors, 20 tasks, two played members; nightly score | Together with 5 |
| **7. Hands for the app** | Tapping, ten journeys, exploring | Together with 5 |

**Guard against growth.** Both earlier Marcels stalled on side projects. So the factory gets only these
steps, and M1-ACCEPT (a real chat that continues the next day, on the owner's phone) stays first in line.

**Is it working?** Compare after one week: hours waiting for approval (45 in six days before), time from
start to main, stories landed a day, findings found and fixed, and messages sent.

## What the owner decided

On 2026-12-17, yes to all five: pushing without asking; GitHub checks only for code; hooks that check the
builder's own copy; one story per builder with four at most; at most $50 a week for the intelligence tests.
Then two additions: the home server takes part, with a test deployment for live tests; and building is
kept apart from testing, in the loop above.
On 2026-12-18: the page moves to the home server once the home server is the workshop (FACTORY-2), so
sessions everywhere can post to it and read it. Everything of the factory that needs an address, the page
and the test Marcel included, goes on a domain of its own; the domains of the live Marcel and Harry carry
only those two. The repository does not name either domain: it is public.
