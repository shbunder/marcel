# ADR-017: Side chats, kept, behind a swipe; the main conversation stays one

Date: 2026-12-13 · Status: decided by the owner (the shape); details open · Amends ADR-002

## Decision
Next to the one continuous conversation, a member can open **side chats**: pull up past the end
of the conversation. A side chat is kept: pulling up again continues the last one; the member
can start a new one, switch between them, and delete one. Side chats have the same tools, files
and memory as the main conversation and may write memories; nothing in them lands in the main
conversation. Their model is a setting the owner controls on the server (`MARCEL_SIDE_CHAT_MODEL`):
by default the same model as the main conversation; the owner's own family uses a lighter one
(Sonnet or Haiku, owner, 2026-12-13).

The main conversation stays as ADR-002 says: one per member, never ending, chosen by the server.
The list of side chats exists only behind the swipe.

## Why
- The owner, 2026-12-13, after the Claude app's side chat: "When you do this swipe again you can
  even continue a side chat, start a new one, and manage the side chats (like delete). This is
  powerful to merge the one session approach with a more classical short term interaction setup
  (which with the swipe is hidden for pro users)."
- A side question then does not fill the main conversation, and it costs less.

## What we gave up
- **Side chats that vanish when closed** (the first version of the idea, the same day): simpler,
  nothing to store, but a useful side thread is lost.
- **No side chats at all** (ADR-002 and product.md): the cleanest model, but every quick question
  lands in the one conversation.

## What follows
- The backend keeps, per member, a small list of side chats: a short title made from the first
  question, a date, and their messages; with create, continue, list and delete. Each is stored
  like the main conversation, under the member's own scope.
- ADR-002 and `design/product.md` say "no side chats"; they now point here.
- Settled by the owner on 2026-12-13 (with the app design session):
  - A side chat sees the member's memory, the latest summary of the main conversation if there
    is one, and the last two messages of the main conversation. Not the rest.
  - A side chat can send something to the main conversation, the way Claude does: a button
    under an answer, "Send this to the conversation". It arrives as its own kind of entry (from
    a side chat, with its id and name), with a short sentence the side chat writes, and the
    main Marcel sees it as context from then on. Tapping it opens the side chat.
  - Old side chats stay until the member deletes them.
  - Side chats count against the member's daily limit.
