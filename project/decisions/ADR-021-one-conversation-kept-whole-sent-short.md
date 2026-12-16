# ADR-021: The one conversation is kept whole and sent short, by Marcel's own summaries

Date: 2026-12-17 · Status: decided (by the owner); not built (MODEL-1b)

## Decision
Every message stays stored: the app shows them all and the conversation search finds them. The
model is sent the latest summary and the messages after it. Marcel writes the summaries itself,
with the conversation's own model, the same way for every provider (Claude included):

- **When the conversation goes quiet**: after about 50 minutes without a message, once about
  25,000 tokens have come since the last summary. Nothing is in progress then, and the summary
  is written while the prompt cache is still warm. The quiet time is a setting per provider
  (about 20 minutes where the cache lives 30).
- **While Marcel is working**: no summary at a low fixed number. The limit is a share of the
  chosen model's context window, a setting per model, starting at 60 to 70%. Before any
  summary, old tool results are left out of what is sent (they are kept as files, WS-1c, and can
  be read again). Never in the middle of a step: not between a tool call and its result.
- **The hard limit** is the model's window, less room for its reply.
- **Kept word for word**: the last 5 exchanges (a member's message and Marcel's whole reply), up
  to about 8,000 tokens; the cut always falls just before a member's message.
- **The summary** has fixed sections, each filled or "none": people, promises, open tasks (with
  what is done, what is next and why), decisions, preferences, the current topic. Each line has
  its date in full and where it came from. A new summary updates the last one section by
  section; it is never a summary of a summary.
- **Beside the summary**, sent as today: the member's memory notes, the day and hour, the
  assistant's name. A summary must not stop any of them being sent.
- **Safety**: the summary is labelled as Marcel's notes, never counts as the member's say-so, and
  every "the member said" line is checked against the stored messages. Text from mail or the
  web cannot come back as the member's words.
- For Claude, the reasoning it stored inside the kept messages is not sent again: it is tied to
  the exact conversation before it, which the summary replaces.

## Why
- The research in `project/research/reports/Forever conversation context management.md`:
  nearly every serious system keeps every message and sends a summary plus the latest ones;
  only Claude Code also summarises when quiet (about an hour, while its cache is warm).
- A summary keeps the gist but loses facts (35% recall from a summary against 93% with search
  over the full history, in one test): names, dates and promises must come from search and
  memory, so search is part of the design, not an extra.
- Marcel must stay as capable as Muse (`design/product.md`), not only cheap. A complex task
  needs room, and summarising too early makes the model redo work, which costs more than it
  saves. Answers also get worse as the text grows (all 18 models in one study), so the window's
  share is the setting that balances the two.
- Updating a summary with fixed sections measured better than rewriting it from scratch.
- Writing the summary while the cache is warm costs about $0.07 on Opus against about $0.25 cold.

## What we gave up
Anthropic's own compaction for Claude, which keeps Claude's earlier reasoning valid and needs no
summary prompt of ours. It stays available if the tests show Claude answers worse without it.
And one fixed number for every model, which is simpler but either cramps a large model or
overfills a small one.

## What follows
- MODEL-1b builds it. Before it replaces today's compaction: three long test conversations with
  planted facts, promises and one booby-trapped mail, each summarised 20 times or more,
  compared with today's on Claude and on another provider; one long complex task on a
  1-million-token model at 30, 60 and 85% of the window, counting redone work, cost and the
  quality of the answer; then a week where summaries are written but not yet used.
- The conversation search shows each message's date.
- Nobody has measured 20 or more summaries in a row; our own tests are the evidence.
