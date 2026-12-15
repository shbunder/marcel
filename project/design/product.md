# Marcel: the product

Written 2026-12-12. Based on the research in [`../research/`](../research/marcel-personal-agent-research.md).

## In one paragraph

Marcel is a personal AI assistant that a family runs for itself. A technical family member
installs the backend once on a home server. Everyone else just installs the iPhone app and
points it at that backend. Each person then creates their own Marcel: their own name and
avatar, one continuous conversation, their own memory, and their own sign-ins to mail,
calendar and the rest. Nothing lives in someone else's cloud except the calls to the AI model.

## Who is in a family

One backend is one family. Every app that connects to it belongs to that family.

| Role | Who | Can do |
|---|---|---|
| **Owner** | The person who installed the backend | Everything a parent can, plus manage the server and owner-only connections (files on the home server, their Claude sessions) |
| **Parent** | Declared by the owner | Manage the family through their own Marcel: who is a member, daily spending limits, which connections a child may use, usage and cost reports |
| **Member** | Everyone else, children included | Their own Marcel, conversation, memory and connections, within the limits set |

Parents manage **limits, not content**. A parent can see that a child used €0.80 today and
has a calendar connected. A parent cannot read the child's conversation or memory. Decided, not
built yet (ADR-019): a member invited with parental control is the exception; a parent can read
their conversation, memory and files in the parent's own app, and the member sees in their
settings that parental control is on. The owner chooses who may read, and only the owner turns
parental control on or off.

**What "private" means, plainly.** Marcel offers no way for one member to read another's
conversation or memory, and that includes parents. The one exception, decided and not built
(ADR-019): a member the owner put under parental control, read by a parent the owner gave that
right. It is not secrecy from whoever runs the server:

- **The owner can read everything.** Conversations, memory and the family file are ordinary
  files on the home server, and in its nightly backups. Whoever can log in to that server can
  open them. Nothing is encrypted against the owner.
- **Claude sees every conversation**, because that is what answers. Anthropic's terms for
  the API apply to it.
- **Whoever runs the tunnel in front of the server** carries every message between the phone
  and the server and could read them. A tunnel is needed because home internet connections
  cannot be reached from outside.

A family that needs more than that (a member whose conversation the owner must not be able to
read) is not served by Marcel as it is built.

## What Marcel does, next to Muse, dots and Duet

Muse is Meta's agent (September 2026), dots is OpenAI's (September 2026), Duet is Anthropic's
(October 2026; not available in Belgium). "M1" to "M6" are the milestones below.

| Capability | Muse | dots | Duet | Marcel |
|---|---|---|---|---|
| One continuous conversation | Yes, plus side chats | No, one chat per task | Yes, plus topic channels | **M1.** One thread. Side chats behind a swipe later (ADR-017) |
| Search and "catch me up" in that thread | Partly | Search was missing at launch | Yes | **M4** |
| Memory the user can read and correct | Yes, as text files | Hidden notes | Reset and delete only | Stored per member from **M1**; a screen to read and edit it in **M4** |
| Connections to mail, calendar, files | Dozens | 10,000+ | 15,000+ | **M3**, through Harry. Few, but signed in by each member and kept at home |
| Ask before acting | Guard agent plus approval cards | User-written rules | Approval cards | Backend rule since the first scaffold: ask unless a tool is read-only. Cards in the app in **M3** |
| Activity log | Yes | Partly | Yes | **M4** |
| Undo | No | No | No | **M4**, where the service allows it. A place to be better |
| Morning brief, scheduled work | Schedules and triggers | Schedules and checks | Brief and checks | **M5** |
| Run code | Own cloud computer | Own cloud computer | Own cloud computer | **M6**, in a sealed sandbox at home |
| Browse the web as the user | Yes | Yes | Yes | Not planned. Web search only |
| Buy things | Yes, one-time cards | No | Never moves money | Not planned |
| Voice | Live voice | Calls and texting | Recorded messages | Later. Dictation works from day one through the keyboard |
| Own name, look and personality | Yes | Avatar | No | **M2.** "Create your Marcel" |
| Family or household | No | No | No | **M2.** Built in from the start |
| Parental limits on use and cost | No | No | No | **M2** |
| Start and follow coding sessions | No | Hands off to Codex | Starts Claude Code sessions | **M6**, owner only, as a connection |
| Runs on your own server | No | No | No | Yes. This is the point |

**Where Marcel can be better:** privacy (nothing kept by a vendor), a real family model, undo,
and memory you can read. **Where it will not compete:** number of connections, polish, voice,
a browser of its own, and price per message, since the family pays the model directly.

## Milestones

Each one ends with something a family member can do that they could not do before.

1. **M1 One real chat on a real iPhone.** The owner talks to Marcel on his own phone, at home
   and away. The conversation continues across days and restarts. Neither earlier attempt got here.
2. **M2 A family.** A second person joins with an invite, creates their own Marcel with a name
   and avatar, and has a separate conversation. A parent sets that person's daily limit by
   asking their own Marcel.
3. **M3 Connections.** A member connects their calendar from inside the conversation and asks
   about tomorrow. Anything that changes something asks first, with a card.
4. **M4 Trust and finding things.** Search, jump to a date, "catch me up", an activity log with
   undo, and a memory screen.
5. **M5 Marcel speaks first.** One morning brief, scheduled tasks, and a few well-chosen notifications.
6. **M6 Hands.** Code in a sandbox, and for the owner: files on the home server and Claude sessions.

## What we are not building

Stated so it stays out: a chat list on the main screen (side chats live only behind a swipe, ADR-017); a browser Marcel drives; purchases; a
public service or accounts for strangers; Android or web apps; a plugin system; Marcel
rewriting its own code. Any of these can be reopened after M3 with a decision record.

## Lessons carried over from the two earlier attempts

- **Scope grew faster than proof.** The October 2026 attempt added a 30-story "install anywhere"
  project before version 1 was accepted. Now: nothing is built that is not on the board.
- **The user model changed three times in two weeks.** Now: it is written down above and in ADR-001.
- **It leaned on Claude Code's insides,** and an overnight update broke it. Now: Marcel calls
  the Claude API through a pinned library.
- **Never on a real phone.** Now: that is milestone 1, before anything else.
