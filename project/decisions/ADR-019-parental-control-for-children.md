# ADR-019: A child can be under parental control, and then a parent can read what is theirs

Date: 2026-12-15 · Status: decided by the owner; not built (PRIV-2 on the board)

## Decision
When the owner invites a member, the pairing QR code comes in two kinds: with parental control
and without. For a member under parental control, a parent can read their conversation, memory
and files, read-only, in the parent's own app, after Face ID. The member sees in their own
settings that parental control is on for them.

This changes "parents manage limits, not content" for members under parental control only. For
everyone else it still holds.

## Why
- The owner decided it on 2026-12-15: parental control for children is a must, and with it,
  being able to read their conversations.
- Choosing it at the invitation keeps it per child and visible from the first day, instead of a
  switch a parent turns on quietly later.
- Showing it in the child's own settings means the child is never misled about who can read.
- Reading in the parent's own app keeps the parent's key on their phone, behind Face ID. A script
  on the home server was turned down: the key would have to be copied there and typed in.

## What we gave up
- **Limits only, never content** (the rule until now, in `design/product.md`). More privacy for
  the child, but no way for a parent to see what their child talks about with an AI.
- **Reading on the home server with a script.** Less to build, but the key leaves the phone and
  reading is clumsy.

## What follows
- A member record needs to say that parental control is on, and the pairing link needs to carry it.
- The app needs a read-only page for a parent, and a line in the child's settings.
- If the data is locked on disk (PRIV-1), a child under parental control is also opened by a
  parent's key.
- Who may read: the owner chooses which members have that right (owner, 2026-12-15). Today's
  "parent" role alone does not give it.
- Only the owner can turn parental control on or off for a member later, for example when a child
  turns 18 (owner, 2026-12-15).
- The child is not told each time a parent reads; the line in their settings is what tells them.
  The owner tells their children themselves (owner, 2026-12-15).
- ADR-014's open questions about children still stand; until they are settled the family holds
  adults only.
