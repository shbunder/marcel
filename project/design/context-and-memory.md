# Context and memory: power at the lowest cost

How Marcel keeps one endless conversation sharp and cheap. Owner, 2026-12-14: compact just before
the cache goes cold; maybe with a smaller model; a way to search what was compacted away; keep
the last messages in view after compacting; research the whole of memory, context and tools.

## What happens today

- One conversation per member, sent to Claude in full on every message.
- The prompt cache (Claude keeps what it has already read, so re-reading it is cheap) lives
  5 minutes.
- Compaction (Claude summarises the older part of the conversation) happens only when a message
  would send more than 150,000 tokens. That holds for Claude only. On any other provider, once a message would send more than 65% of
  the model's window, Marcel first leaves the results of old tool calls out of what is sent, and
  writes its own summary only when that does not bring it under half the window (MODEL-1b,
  MODEL-1f, ADR-021, which decides where this goes next).
- Memory: Marcel's own notes per member, with tools to read, write, delete and search them.

So a conversation grows to about 150,000 tokens and stays there. Every pause longer than
5 minutes means the next message pays to read the whole conversation in again.

## What things cost (Claude Opus 5.5, per million tokens)

| | Price |
|---|---|
| Reading new text | $4 |
| Writing it to the cache: kept 5 minutes / kept 1 hour | $5 / $8 |
| Reading from the cache | $0.20 |
| Writing an answer | $20 |
| For comparison, Claude Haiku 5.5: reading / writing (prompts up to 100,000 tokens) | $0.10 / $0.50 |
| Claude Sonnet 5.5: reading / writing | $2 / $10 |

## The numbers for one pause, with a 100,000-token conversation

| | Cost |
|---|---|
| Today: the member comes back after the cache went cold; the whole conversation is read in again | $0.50 (5-minute cache), $0.80 (1-hour cache) |
| Compacting just before the cache goes cold, with Opus: reads the conversation from the cache ($0.02) and writes a summary of about 3,000 tokens ($0.06) | $0.08 |
| ...then the member comes back: only the fixed text and tools (about 19,000 tokens, measured on the home server), the summary and the last messages are read in, about 30,000 tokens | $0.24 |
| **Compacting first, in total** | **$0.32, against $0.80** |
| Compacting with Haiku instead of Opus | about $0.01 instead of $0.08 |

Every later message is cheaper too: reading 30,000 tokens from the cache instead of 100,000.
The fixed text and tools are about 19,000 tokens of every conversation and cannot be compacted, so
compacting is skipped when the conversation part is small: below about 25,000 tokens it saves less
than it costs.

## Recommendations

**1. Compact when the conversation goes quiet, just before the cache goes cold.** Use the
1-hour cache (AUDIT-3): a family chat pauses for minutes, not seconds. With a 5-minute cache,
Marcel would summarise after every coffee break and forget detail for nothing. After about
50 minutes without a message, and only above about 25,000 tokens, Marcel compacts once. The
150,000-token trigger stays as a safety net for one very long session.

**2. Compact with Opus, the conversation's own model, at first.** The owner's hunch is right
that the hot cache makes Opus cheap here, but Haiku is cheaper still: about $0.01 against
$0.08. Still, start with Opus, for two reasons:
- Claude's on-demand compaction works only on the conversation's own model, and it is the only
  way to keep the last messages word for word without breaking Claude's stored reasoning.
  Claude ties its reasoning to the exact conversation it was made in, so a summary spliced in by
  hand makes it reject or drop that reasoning. The model library already supports this kind of
  compaction.
- The summary is what Marcel remembers of a member's life, so its quality matters more than
  7 cents.

Try Haiku or Sonnet later, once the real-model checks exist (EVAL-1), as a fresh start from a
summary. That works with any model; it loses only the reasoning of the kept messages.

**3. Keep the last messages word for word.** About the last six exchanges, or about 8,000 tokens,
whichever is less. That is how a person remembers a conversation: the gist of last week, the
exact words of a minute ago. On-demand compaction allows it: Claude summarises everything up to
a few messages back, and the messages after that stay as they were.

**4. Let Marcel search the whole conversation, not only its notes.** The full conversation is
still kept on the home server, because the app shows all of it. A tool that searches it ("what
was the name of that restaurant in March?") brings back exact words that the summary only
paraphrases. The model library has one ready-made: it ranks earlier messages by the search words
and returns the best passages. Built (CTX-2): Marcel has this search, over the member's own
conversation only; a side chat does not search the main conversation. Memory search already exists for Marcel's own notes; the notes are
in a small database today, and the search tool covers them. Moving them into plain files is
planned in [memory-files-and-jobs.md](memory-files-and-jobs.md).

**5. Make the summary keep what matters to a family assistant.** The compaction is given a fixed
focus, the same every time: what the member asked and decided, promises Marcel made that are not
done yet, people, dates and preferences not yet in memory. The text is fixed, so the cache holds.

**6. Keep tool answers small at the source.** A calendar month or a news page stays in the
conversation until the next compaction, and is re-read on every message. Tools return only what
the question needs (the phone tools already do). Idle compaction then clears what is left. Clearing
old tool results between compactions would also break the cache from that point on, so Marcel
does it only at the point it would otherwise write a summary (MODEL-1f).

**7. Measure first, on the home server.** The usage log line added today (tokens per answer: new,
written to the cache, read from the cache, written as an answer) shows what each member's
conversation really costs, how long the pauses are, and how often the cache is cold. A small
report from it comes first. It sets the 50 minutes, the 25,000 tokens and the six exchanges
above, instead of guesses.

## What this does not change

- The fixed instructions stay fixed; each member's own block stays after them.
- One conversation per member. Compaction is invisible in the app: the member still scrolls the
  whole conversation.
- Memory stays Marcel's own notes. The conversation search reads only the member's own
  conversation, never another member's.
