# Marcel's data: what is kept where, and in which form

Owner, 2026-12-15: think carefully about which data is kept in plain files and which in databases
or other formats, with two principles in mind, the
[Interoperable Context letter](https://interoperable-context.org/letter) and broad tools
([Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/)), and with good
practice for managing memory. "It's vital we do this correct."

Read with [memory-files-and-jobs.md](memory-files-and-jobs.md) (memory as files, jobs, dreaming)
and [context-and-memory.md](context-and-memory.md) (the conversation, compaction, the cache).

## The rule

1. **What is a member's lives in that member's folder** (`members/<id>/`). What is the
   household's lives at the top of the data folder. Secrets live apart from both, where no tool
   of Marcel's reaches.
2. **Inside a member's folder, what a person or Marcel reads is in an open text format:**
   Markdown, JSON or ordinary files. These are the truth, not a copy of it.
3. **A database only where text files would be wrong:** an index that can be rebuilt from the
   files, or a record that must change in one safe step and that nobody reads as text. When a
   database holds a member's data, it is that member's own file, in their folder.

## Why

**The letter.** People should be able to take their context (instructions, skills, documents, a
knowledge base) from one AI tool to another through common formats, and keep it under their
control. It names MCP, AGENTS.md, Agent Skills and Agent Plugins. It also says conversation
histories and memories may stay inside each assistant. Marcel's own principle goes further: a
member's conversation, memory and connections are theirs. Two things follow: what is a member's
can be found in one place, and what they would want to take along is in a format other tools
read.

**Broad tools.** General tools with a simple interface, such as a shell or SQL, beat many
narrow tools that overlap, and do better as models get stronger. Keep a narrow tool only where it
enforces a boundary or where testing shows it helps. For data this means: when a member's notes,
files and history are files in one folder, Marcel's read, list, search and edit tools (and later
a shell in the sandbox, WS-2) do the work that separate read-note, search-note and
search-conversation tools do today. SQL counts as broad too, but only over a database that holds
one member's data and nothing else.

**Good practice for memory.**
- Files do well. Letta's agents answered 74% of LoCoMo's questions about long conversations with
  nothing but files and grep, against 68.5% for Mem0's best graph memory
  ([Letta](https://www.letta.com/blog/benchmarking-ai-agent-memory/)). The criticism: it says
  little about questions on time ("when did I last...") or about very large stores
  ([critique](https://medium.com/@nicoloboschi/file-based-agent-memory-great-demo-good-luck-in-prod-02316bf1611e)).
- The common advice: files are the truth, and any index is built from them. Plain files and
  search are enough up to about 2,000 notes; then a text index (SQLite full-text search); a vector
  index only when tests show a need
  ([overview](https://amirteymoori.com/ai-agent-memory-markdown-files-vs-vector-mem0-2026/)).
- One subject per note, with a one-line description at the top. The always-shown page stays
  short, because it costs tokens on every message
  ([field guide](https://rogerstringer.com/guides/agent-memory-field-guide)).
- What happened is a log that is only added to; facts are drawn out of it later (dreaming), not
  written in the moment and overwritten. Facts carry a date, because they go stale.
- Memory is read back into every turn, so whatever reaches it from a mail or a web page is an
  injection risk. Each user's memory is kept apart, and paths are checked
  ([Anthropic's memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool),
  which is itself a folder of files kept by the application).

## What is kept today, and the verdict

| What | Where today | Form | Verdict |
|---|---|---|---|
| The family: members, roles, limits, assistant names, tones and avatars | `family.json` | JSON | **Keep.** Household, managed by parents. But it also holds each member's gateway token as plain text: used only by a gateway, which the owner's own server no longer has (retired 2026-12-17). How a service signs in, and where its secrets go, is KIT-11's (DATA-3 folded into it) |
| Each member's conversation and side chats | `members/<id>/conversation.sqlite`, since DATA-2 (before: `conversations.sqlite`, one database for all members) | The model library's SQLite store | **Changed (DATA-2): one database per member, in their folder.** See below |
| Memory notes | `members/<id>/memory/*.md` | Markdown | **Keep.** Add the note conventions below (MEM-3) |
| Jobs | `members/<id>/jobs.json` | JSON | **Keep.** The job tools check every job before it is kept (at most 20, a valid time and repeat), a boundary worth a narrow tool |
| Which requests were had before (MAR-110) | `members/<id>/.turns-begun` | One checksum a line, at most 1000 | **Keep.** Machine state nobody reads; no words in it, small, written whole |
| Member files | `members/<id>/inbox/`, `work/`, `outputs/` | Ordinary files | **Keep** |
| Phone addresses for notifications | `push.json` | JSON | **Keep.** Machine state nobody reads; small, written whole |
| What the owner was told of the connections' background tasks | `tasks-told.json` | JSON | **Keep.** Machine state nobody reads; an error is in it only until it is in the owner's conversation |
| Keys | `caller-key.pem`, `apple-push-key.p8` | Key files | **Keep.** Mode 600, outside the member folders, never reachable by a tool |
| The memory library's record of recent writes | `members/.memory-operations.json` | JSON | **Keep.** The library's own; file names and checksums, no note text |
| Daily spending | `spending.sqlite` at the top (BE-4) | SQLite | **Keep.** The household's accounting against the limits, not a member's content, so at the top (rule 1). A database by rule 3: the model library counts every member's daily and per-turn windows through one store, and a reply's counts must change together in one safe step. Nobody reads it as text |
| Cost lines | Docker's log | Text | **Keep.** Not a member's data |
| The old memory database | `memory.sqlite.copied` | SQLite | Delete once the members' notes are checked |

## The conversation: one database per member

Until DATA-2 every member's conversation was in one shared database. That was the one place where
the rule was broken, and it matters more than it looks:

- **PRIV-1 needs it.** Locking a member's data with a key kept on their phone works on a folder,
  not on some rows of a shared database.
- **Taking along or removing a member is their folder**, with nothing to pick out of a shared file.
- **Broad tools become possible.** With the sandbox, Marcel can be given SQL over one member's
  own conversation and nothing else.

**Why still a database, and not files.** Claude's messages must be replayed exactly as they
were stored, including the signed reasoning that Claude checks. A save must also be refused when
someone else saved in between. The model library's store does both and is tested; the library
has no store in files. A store of our own in files is possible, but it is code to keep up with a
library that renames things every few days, to gain a format that is still the library's own and
that no other tool reads. Not worth it today.

**A readable copy, when wanted, is made on request** (DATA-4; owner, 2026-12-15: "on request,
no need to keep the data duplicate there for no reason"): a command writes a member's
conversation as Markdown beside their notes and files, for them to keep or take along. It is not
kept up to date in the folder: a second copy would have to follow every deletion, and a copy
that falls behind is worse than none.

Built (DATA-4, 2026-12-17): `python -m marcel_agent.export <member id> <folder>` makes a new
folder with `conversation.md` (the conversation as the app shows it, by day, in the family's time
zone), each side chat in `side-chats/`, and a copy of the member's notes, files and jobs. It
writes nothing into the data folder and never writes over a folder that exists.

**Built (DATA-2, 2026-12-15).** `members/<id>/conversation.sqlite`, the library's own store, one
per member. At the first start after the update the shared database is split: each member's
records, the entries their conversations reach, those entries' messages, branches and pictures
are copied into a new database beside its place, which takes its place only once SQLite finds
nothing missing in it. The shared database is then renamed `conversations.sqlite.split` and kept
until the owner has checked. The split refuses, and Marcel does not start, rather than guess:
for tables or columns this version does not know, for a member who already talked in their own
database, and for a shared database that is not whole. A start cut off halfway finishes the
split at the next start, and the kept file from an earlier split is never written over.
Marcel's file tools cannot reach the database. The nightly backup copies every database in the
data folder, however deep, with SQLite's own backup, so one Marcel is writing to is not torn.

## Memory: conventions for the notes (MEM-3)

The notes are already Markdown files. What is missing is how each note is written:

- One subject per note, with a one-line description at the top, so a list of notes says what is
  in each.
- `MEMORY.md` stays a short index: what is always shown, plus where the rest is.
- A date with each fact ("as of December 2026"), and where it came from when that was not the
  member (a mail, a web page). This is what dreaming (DREAM-1) uses to find stale and doubtful
  notes.

These go in the fixed instructions once. That costs one cold cache for every member, once.

**Memory tools or file tools?** Today only the memory tools reach the notes: they read, write,
delete and search them, and the file tools reach only `inbox/`, `work/` and `outputs/` (MEM-1).
Moving the notes to the file tools would follow the broad-tools rule. But the memory tools
enforce boundaries: the main page cannot be deleted, a note is never half written, and two
writes cannot collide. Keep them until the real-model checks (EVAL-1a) show the file tools, with
the same protections, do as well. Measure first, then decide.

## Later, in open formats

- **Procedures a member teaches Marcel** ("how I do the weekly shopping") as Agent Skills,
  `members/<id>/skills/<name>/SKILL.md`, the standard the letter names. The model library already
  reads them. An idea, not planned.
- **A text index or vector search over notes:** only when a real-model check shows the plain
  search failing.

## Not decided here

Locking data with a key (PRIV-1), and a copy of the backups on another machine. The layout above is
what makes the first one possible.
