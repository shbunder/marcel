# ADR-018: Each member names their own assistant; the fixed instructions no longer say "Marcel"

Date: 2026-12-14 · Status: decided by the owner · Changes ADR-002's rule that the instructions never change per member

## Decision
Each member gives their own assistant a name (and, later, a tone). The assistant knows its own
name, and the app uses it wherever it speaks of the member's own assistant. "Marcel" stays the
name of the app and of the family's home server.

The fixed instructions no longer say "You are Marcel". The member's name and tone are sent in a
short block of their own after the fixed text. That block is the same for that member on every
turn, so each member's prompt cache holds. When a member renames their assistant, the new name
is announced as a line in the conversation, the way the hour is; what was already sent is
never rewritten.

## Why
- The owner, 2026-12-13: "I would also allow to rename your agent (so not Marcel for all),
  really make it yours. Of course the name has to change everywhere and the agent should know
  its own name." And on 2026-12-14: yes to this way of doing it.
- A name in the fixed text would make every member's assistant "Marcel"; changing the fixed text
  per member would throw away the cache on every turn. A stable block per member keeps both.

## What we gave up
- **One name for everyone**: simplest, and the cache shared across members, but not "yours".
- **Rewriting the instructions on a rename**: the model library and Claude refuse or mistrust a
  stored conversation whose earlier instructions changed.

## What follows
- Story NAME-3 (board): the member record gets the assistant's name (default "Marcel") and tone;
  the agent sends them in their own block; a rename is announced in the conversation; the app
  shows the name. "Create your Marcel" (M2) is where a member first picks it.
- `INSTRUCTIONS` in `agent.py` changes once, to drop "You are Marcel"; after that it stays fixed
  as before. CLAUDE.md's note on it is updated with that change.
