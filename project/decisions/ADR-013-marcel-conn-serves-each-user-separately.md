# ADR-013: marcel-conn serves each user separately, and the owner's own Claude is one of its users

Date: 2026-12-13 · Status: partly replaced by ADR-016: marcel-conn redone in this repository (CONN-0) is overtaken by the kit and each family's own service. What still holds: each user signs in separately, and the owner's own Claude is one of the users

## Decision
Harry is redone in this repository as marcel-conn, and adapted for more than one user.
A **user** of marcel-conn is whoever calls it with their own token: each family member's
Marcel, and also the owner's own Claude (the Claude subscription that builds the morning page
and that the owner talks to directly). The owner's Claude is a separate user from Marcel.

Each user signs in to each connection themselves. One user's calendar, mail or tablet is
never used for another, and that includes the owner's Claude and the owner's Marcel: they
are two users with two sets of sign-ins, even though one person is behind both.

## Why
- The owner asked for it on 2026-12-13: "adapt it for multi user use, my Claude subscription
  should log into it, each connector, as if that is a separate user from Marcel".
- It is what the product promises: each person's own connections (`design/product.md`).
- The architecture review of 2026-12-13 found that marcel-conn serves one person at its core:
  every connection is built once at start-up with one set of sign-ins. A second token would
  only hand a second person the owner's calendar.
- Treating the owner's Claude as an ordinary user removes a special case. Today it is the
  only caller, with the one token; tomorrow it is one caller among several.

## What we gave up
- **One marcel-conn per person.** No change inside marcel-conn, but a container per user and
  no place for family rules. Already turned down in ADR-011.
- **Keeping the owner's Claude outside the user model**, as the one caller with full access.
  Less work now, and a permanent back door past every per-user rule.

## What follows
- Harry's own repository is no longer where this code grows. The 41 changes that exist only
  on the home server come into this repository directly (story CONN-0), not by way of
  Harry's GitHub.
- The work is larger than "a token per member". In order, smallest first:
  1. A token per user, each tied to a name. The owner's Claude gets its own.
  2. Sign-ins kept per user and per connection, not one set for the server.
  3. Connections built for the user who is calling, at the time of the call. This touches
     all connections and all tools.
  4. The tool list a user sees depends on what that user has connected.
  5. A way for the app to start and finish a sign-in for its member (story in M3), and a way
     for the owner's Claude to do the same without the app.
  6. Owner-only connections, and sign-ins stored encrypted.
- Until step 2 is done, a second family member cannot have connections of their own. What
  milestone M2 does about that is still to be decided: join without connections, or wait.
- **The `claude-code` connection** that the home server's Harry already has (it starts a
  Claude Code session, signed in with the owner's subscription, to build the morning page on
  the server's clock) comes along as it is. Under this decision that session is the owner's
  Claude: it should call marcel-conn with the owner's Claude's own token, not the server's.
  It also means ADR-011's "marcel-conn never thinks" reads as Harry's own later rule did:
  marcel-conn's own code never reasons, but one connection may start a Claude session.
  ADR-012 said Claude sessions are paid with an API key; this one uses the subscription.
  Which of the two holds for which use is the owner's to settle before step 1.
- Scheduled jobs (the morning page) belong to a user. Today there is one, the owner's.
