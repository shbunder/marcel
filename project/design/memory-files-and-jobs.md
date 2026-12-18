# Memory as files, jobs, and dreaming

Owner, 2026-12-14: is the Interoperable Context letter useful for us? Shouldn't memory simply be
files, so Marcel can manage it easily? Start thinking about scheduled jobs, with a hidden job
"dreaming" that cleans up memory. Use what the model library offers instead of building our own.

Read with [context-and-memory.md](context-and-memory.md), which covers the conversation itself
(compaction, the cache). This page covers Marcel's notes and work that runs on a schedule.

## The Interoperable Context letter

[interoperable-context.org/letter](https://interoperable-context.org/letter), last updated
2026-12-07. A public statement by OpenAI, Notion, Microsoft and NVIDIA: people should be able to
take their context (instructions, skills, documents, a knowledge base) from one AI tool to
another, through common formats.

- It is a promise, not a format. There is no specification and no repository yet.
- It names the standards that exist today: MCP (Marcel already uses it for connections),
  AGENTS.md, Agent Skills and Agent Plugins.
- It says plainly that memories and conversation histories may stay inside each assistant.

**For Marcel:** nothing to build today. It supports the choices already made: open standards
first, and memory in plain files a person can read and take with them. Watch for a real format.

## Memory as files

**Until MEM-1** each member's notes were in one small database (`memory.sqlite`), through the model
library's memory tools: read, write, delete and search notes, with the main note, `MEMORY.md`,
shown to Marcel at the start of each message.

**The model library already offers the same memory in plain files** (`FileMemoryStore`): a
folder of Markdown files per member, with `MEMORY.md` as the short main page and other files for
longer notes. Same four tools, same behaviour. Two things get better:

- **Marcel can manage it with the file tools it already has.** Put the folder inside the member's
  own folder (`members/<id>/memory/`). Marcel then reads notes with its normal file tool, and
  can tidy, split and link them like any other file. Each member's file tools only see their own
  folder, so one member's Marcel still cannot see another's notes.
- **People can read it.** A member's memory is ordinary files: it can be backed up, read by the
  member, or taken along. The nightly backup already copies the folder.

The change costs one cold cache per member, once: the tool list changes (the separate
`read_memory` tool steps aside for the file tool). The notes now in the database are copied into
files once, at the first start.

**Traps to handle** (review, 2026-12-15):
- The member's file tools are allowed only `inbox`, `work` and `outputs` today. If the memory folder is
  left out of that list, the library hands reading to the file tool, which then cannot open it.
- The member's folder refuses deletions, so `delete_memory` would fail, and dreaming must delete.
- Memory should be readable by the file tools but written only through the memory tools, which
  protect the main page and refuse two writes colliding. So: memory read-only to the file tools.
- The path includes the namespace: avoid `members/ann/memory/ann/main/MEMORY.md`.
- Keep `memory.sqlite` after the copy, and make the copy safe to run twice.
- Side chats and scheduled turns need the workspace too.
- Privacy: the member can read their own memory. The owner technically can on the server, as with
  conversations; the app does not show it to anyone else.

**Recommendation: switch to files (MEM-1).** It is the library's own piece, so this is a swap,
not something new to maintain.

## Jobs on a schedule

Two kinds:

1. **Jobs a member asks for**: "remind me every Monday at 8 to put the bins out", "check
   tomorrow morning whether my parcel shipped". At the set time Marcel runs a turn on its own and
   the result arrives as a notification (PUSH-1 already does this for a turn nobody watches).
2. **Hidden jobs Marcel runs for itself**: dreaming (below), the cost report (CTX-0), the
   nightly backup.

**What the model library offers:** `Timers` lets Marcel set a wake-up for itself, and a
long-lived timer list (`TimerRegistry`) can start a turn when one fires, even between messages.
But its timers live only in memory: a restart of the server forgets them, and none can be more
than a day away. It has no calendar-style repeat ("every Monday").

**Run a job in its own small context, not in the member's conversation** (review). A job inside the
one conversation would block the member while it runs, grow the conversation, and pay for the whole
conversation on a cold cache every time it fires at night. Like a side chat, it runs on its own
and only its result is added to the conversation. Also needed: what the notification says when a
job reaches an ask-first tool; the shortest repeat, the most jobs per member, what a job may
spend, what happens to jobs missed while the server was down, and summer time.

**Recommendation (JOB-1):** a small job list of Marcel's own, kept in each member's folder as a
file, so it survives a restart: when, how often, and the instruction to run. One loop in
marcel-agent checks it every minute and starts a turn the same way a message does, so limits,
spending and notifications all work as they do for a message. Marcel gets tools to add, list and
cancel a member's jobs; hidden jobs are not on the member's list. Use the library's timer pieces
where they fit (the "a timer fired" message Marcel sees), and build only the part that must
survive a restart.

Two limits from MEM-1's review. The file store has one writer: jobs and dreaming run inside
marcel-agent's one process, never in a second process or worker that also writes memory. And a
job turn runs with nobody watching: until SAFE-1 is decided it writes no memory, and a turn that
reaches a tool that asks first stops and notifies "needs you". A shortest interval, a cap on jobs
per member and a spending cap per job come with it.

**Built (JOB-1, 2026-12-15).** Not the library's timers: they live in memory and reach at most a
day ahead. A job list per member in `members/<id>/jobs.json`, three tools (`schedule_job`,
`list_jobs`, `cancel_job`) and a loop that looks every minute. The choices:

- Repeats: once, daily or weekly. At most 20 jobs per member, 1000 characters per instruction.
- Times are in the family's time zone (`MARCEL_TIMEZONE`), to the minute.
- A job runs on its own, not in the conversation; its answer is added to the end of the
  conversation as a note, and the phone is told in fixed words, because what is in a notification
  passes through Apple. So a reminder's notification says "Did something you asked for.", not the
  reminder. The owner may want to revisit that.
- The same limits as a message: the daily budget, the per-turn cap and the time limit.
- Without memory writes, job changes, or the phone's location and calendar, until SAFE-1. A job
  that reaches a tool that asks first stops and notifies "Something you asked for needs you."
- A job runs even while Marcel answers the member or a question waits for their answer; its note
  waits, in the member's job file, for a round when the conversation is free (JOB-2).
- Each member's jobs run one after the other, apart from other members': one member's long job
  holds up no one else's reminder. One member's unreadable job file skips that member only.
- A job's answer is added as another model's text, so Marcel treats it as information, never as
  an instruction: it may repeat a mail or page the job read.
- A job is moved on before it runs and kept as started, in one write: one that fails is not
  retried at once, and one cut off by a restart is never run twice. Its note says that it was started
  and that its answer could not be kept, so it may or may not have been done (MAR-74).
- A job missed while the server was down runs once, late, and is told when it was due; more than
  3 hours late, it is noted as missed instead (also after a backup is put back).

Hidden jobs (dreaming, the cost report) are not built yet; they come with DREAM-1.

## Dreaming: cleaning up memory while nobody talks

**What it is.** A job that runs while the member is not talking to Marcel. It rereads Marcel's
notes next to what was actually said, and rewrites the notes: duplicates merged, notes that turned
out wrong corrected, stale notes removed, and the short main page kept short.

**What others do.**
- Anthropic has it as "Dreams" for its hosted agents (research preview since May 2026). A dream
  reads the memory and 1 to 100 past sessions, and writes a new, reorganised memory without
  changing the old one, so the result can be checked and thrown away. Its five jobs: fix
  mistakes, build linked pages, promote a few notes to the always-shown page, focus memory on
  one goal, and fill gaps no single session could see.
  ([explainer](https://www.systemdesign.academy/explained/anthropic-agent-memory))
- Anthropic's own findings from building it:
  - only the always-shown page costs tokens every time, so it must stay small (Claude Code shows
    the first 200 lines);
  - strong models do better when told what memory is for than when given strict rules about it;
  - one page per subject keeps facts better than one big shared table (57 of 57 facts against
    41 of 57).
- Research in 2026 (MemDream and others) reports the biggest gains on questions about time
  ("when did I last...") and on linking things said in different conversations.

**Marcel cannot use Anthropic's Dreams directly.** It works only on Anthropic's hosted agents
and their memory stores, and Marcel runs its own agent on the home server. The idea is simple to
do ourselves once memory is files.

**Recommendation (DREAM-1):**
- **When:** once a night, as a hidden job, only for members who talked to Marcel that day.
- **What it reads:** the member's memory folder and what the member and Marcel said that day,
  only that member's. Not tool results: a hidden instruction in a mail or a page must not be merged
  into the always-shown page.
- **What it does:** a separate run of Marcel with fixed dreaming instructions and only the
  memory files as tools. It merges, corrects against what was said, removes what is stale,
  keeps `MEMORY.md` an index of at most about 200 lines, and moves detail into one file per
  subject (a person, a project, the house).
- **Safety:** the old memory is kept as yesterday's copy, so one dream can be undone, and each
  dream writes a short list of what it changed. Dreaming never writes outside the member's
  memory folder and never sends anything.
- **Cost:** a day's conversation of 30,000 to 100,000 tokens, read once: about $0.15 to $0.45 on
  Opus 5.5 per active member per night, or about half that on Sonnet 5.5. The cost report
  (CTX-0) shows the real sizes first.
- **Prompt cache:** the dreaming instructions are fixed text. Changed memory reaches the next
  conversation as a new memory block added at the end, which keeps the cache.

## Order

1. MEM-1 memory as files (small, unlocks the rest).
2. JOB-1 jobs on a schedule (member reminders, and the place hidden jobs run).
3. DREAM-1 dreaming, after CTX-0 shows what a day's conversation costs, and after EVAL-1: its
   quality can only be judged against the real model.
