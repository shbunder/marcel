# The backend for the app: the addresses marcel-agent answers

For a developer who writes an app (or a script) that talks to marcel-agent. The iPhone app's own
behaviour is in [`src/ios/README.md`](../src/ios/README.md); the connection kit's answers are in
[`src/kit/README.md`](../src/kit/README.md). This page says what marcel-agent answers on main today.
The code is the authority: `src/agent/marcel_agent/api.py` and the tests in `src/agent/tests/`.

## Who is asking

Every address below except the four under "Without a token" needs the member's app token. A missing or
unknown token gets `401`, before anything of the request's body is read. An app token is
given once, by pairing, and is kept only as a hash on the server. Each phone or iPad of a member pairs on its own
and has its own token; they are all signed in at the same time, and all reach the same conversation.

marcel-agent answers each member from their own conversation, memory and files. The token decides
whose data is read: a request cannot name another member. The token is sent as `Authorization: Bearer <token>`.

## The member's language

The app sends the phone's language with every request, as `Accept-Language` (MAR-250). What marcel-agent writes
for the member is then in Dutch when Dutch is wanted before English (`nl`, `nl-BE`, weights counted), and in English
otherwise, also without the header: a failed turn's sentence, the `detail` or `error` of a refusal, a job's line in
the conversation, the assistant's introduction, the pairing page. A job's line keeps the language of the turn that
added it, and the line about a reply a restart cut off the language of the message it answered. Notifications are
sent in the language each phone gave with `PUT /push`. The connection screens pass the language on to the connection
service, as `Accept-Language` too. Marcel's own answers follow the member, not this header.

## Without a token

| Address | What it gives |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `GET /.well-known/jwks.json` | The public key that connection services check marcel-agent's signed proofs with |
| `GET /pair` | A plain web page for someone who opened the pairing link in a browser. It says to paste the link into the app, in the browser's language, and gives the one line `MARCEL_GET_THE_APP` sets on how to get the app |
| `POST /pair` | Body `{"code": "<the one-time code>"}`. Answers with `token` (shown once), `member` (`id`, `name`, `role`) and `assistant` (`name`, `tone`, `avatar`). An unknown, used or expired code gets `404` |

A pairing code is good for 24 hours and works once. It is made by the owner's command (see
[running on a home server](running-on-a-home-server.md)).

## The conversation

One continuous conversation per member, kept on the server. The phone is shown a copy of it.

| Request | Answer |
|---|---|
| `GET /conversation?limit=50` | The newest part of the conversation (`limit`: 1 to 200 stored messages). Nothing is asked of the model |
| `GET /conversation?limit=50&before=<older>` | The part just before the one that `older` names. Pass the `older` of an earlier answer to go back to the very first message |
| `GET /conversation?after=<number>&after_entry=<entry>` | Only the changes after `number` (`after` 0 or more; `after_entry` is the entry that number put in the app's copy). `limit` and `before` are not used. See below |
| `GET /conversation/changes` | A stream of server-sent events that stays open while the app is open. Sends `changed` with `{"number": <the newest change>}` at once, and again each time that number moves. Nothing else is sent: the app then asks `GET /conversation?after=` for what it has not shown. Ends when the app's token is taken back or the server stops |
| `POST /agent` | One turn. The body is an AG-UI run request; the answer is a stream of AG-UI events (server-sent events). The member's message is in the request |
| `GET /agent` | The member's latest turn again, from its first event. `204` when there is none. Used by an app whose stream was cut |
| `POST /agent/seen` | Body `{"runId": "<the turn's id>"}`. The app says it has shown the end of that turn, so it is not announced on this phone. The member's other phones that did not say so are told. `204` |
| `POST /agent/stop` | Stops the member's running turn, and answers `204` once it is over. What Marcel wrote so far is kept, marked as stopped, and the model is asked for nothing more. When no turn runs, nothing happens. Only the member's own turn |

`GET /conversation` answers with:

- `messages`: AG-UI messages, oldest first;
- `times`: when each message was said, by message id, with its time zone;
- `running`: `true` while Marcel is still answering. The app then follows the reply with `GET /agent`;
- `assistant`: the member's assistant as it is now (`name`, `tone`, `avatar`);
- `older`: where the next older part begins, or `null` when this is the very first message;
- `questions`: the card of each question Marcel asked among these messages (see "Marcel asks first" below), with
  its `id` and `answer`: `null` while it is open, `"yes"`, `"no"` (also when the member typed something else instead)
  or `"not_known"` (a yes whose result nobody knows). On an older page nothing is open;
- `latest`: the number of the newest change to the conversation and the entry it put in (`{"number": 0,
  "entry": null}` when there has been no change yet).

### Photos and files

A member's message can carry photos and files (MAR-242). In the `POST /agent` request, its `content` is then a list of
AG-UI parts instead of a string: the words as a `text` part, first, and each photo as an `image` part or each file as
a `document` part, with its bytes in the source:

```json
{"type": "image", "source": {"type": "data", "mimeType": "image/jpeg", "value": "<base64>"}}
```

- Marcel takes JPEG, PNG, GIF and WebP photos and PDF files, at most 5 MB each and 5 in one message. The kind is
  checked by the file's first bytes, not only by `mimeType`. A source by `url` is refused.
- One it does not take is refused before the turn begins, with one plain sentence in `detail`: `413` for a file over
  5 MB or more than 5 in a message, `415` for another kind, `422` for bytes that cannot be read. Nothing is kept then.
- Each one taken is kept in the member's `inbox/`, named by a checksum of its bytes (the same photo sent twice is kept
  once), and goes to the model with the message. It is kept as long as the conversation, and goes into the nightly
  backup with the member's folder.

`GET /conversation` (also with `before` or `after`) gives such a part by its address, without its bytes:

```json
{"type": "image", "source": {"type": "url", "mimeType": "image/jpeg", "value": "/files/inbox/<checksum>.jpg"}}
```

| Request | Answer |
|---|---|
| `GET /files/inbox/<name>` | The bytes of one photo or file of the member's own inbox, with its media type. It never changes, so the phone may keep it (`Cache-Control: private, immutable`). `404` for a name that is not in this member's inbox, also when it is in another member's |

### Marcel asks first

A turn that needs the member's yes ends with AG-UI's interrupt (`RUN_FINISHED` with `outcome.type` `"interrupt"`).
Each interrupt's `message` is the question as one sentence; its `metadata.card` is what the app draws (MAR-10):

```json
{"says": [{"words": "Send "}, {"value": "Dinner"}, {"words": " to "}, {"value": "ann@example.com"}, {"words": "?"}],
 "button": "Send",
 "details": [{"name": "to", "value": "ann@example.com"}, {"name": "subject", "value": "Dinner"},
             {"name": "text", "value": "Hi Ann,\n\nFriday?"}]}
```

`says` is the connection's own words, with each value the AI chose apart from them, on one line and cut at 200
characters, so the app can draw it as a value and a cleverly worded one cannot pass for the question. `details` holds
every value whole (lines kept, cut at 4000 characters). `button` is the connection's word for the yes button, or
`null`. A question no connection put in words (Marcel's own tools after a mail or a page, SAFE-1) gets Marcel's own
words. The app answers with `POST /agent` without messages and with `"resume": [{"interruptId": "<id>", "status":
"resolved", "payload": {"approved": true}}]`. A yes is carried out once: the same yes again gets that turn again,
replayed, and an answer to a question answered otherwise before is refused (`409`, or an error event).

The changes are numbered in order. An app keeps the number of the last change it has shown, and asks with
`after` (and `after_entry`, the entry that number put in its copy) for what came after it. That answer is:

- `fits`: `false` when the app's copy is not the server's (for instance after a restore from an older
  backup). Then `changes` is empty, and the app drops its copy and fills it again from the newest page;
- `latest`: as above;
- `changes`: each change in order, with `number`, `op` and `entry`. An `add` carries the entry's `messages`
  and `times`; a `remove` carries only the ids of the messages it showed.

The stream `GET /conversation/changes` is the live half: a phone that has it open is told of a change to the
conversation within about a second, whichever phone made it. It carries only the number, and nothing is kept for a
phone that is away: on the next start it asks with `after` as above. A stop of the server does not wait for open
phones; the image ends their connections after five seconds (`--timeout-graceful-shutdown`).

A message that arrives twice (the same ids) is not answered twice. A second `POST /agent` while the
previous turn is still running is refused.

A turn that a restart of marcel-agent cuts off is gone, with the member's message. From the next start the
conversation ends with one line that says so: an `activity` message of type `job_note` whose `content` has only
`text` (a job's own note also has `instruction`). While the conversation waits for the member's answer to a
question, the line is only in the newest page (`GET /conversation` without `after`), and gets its place in the
conversation later, under another id. The phone is told when the app loads neither within half a minute.

A turn the member stopped (`POST /agent/stop`) ends its stream with `RUN_FINISHED` whose `outcome` is AG-UI's own
`{"type": "cancelled"}`, also for an app that does not say it speaks AG-UI 1.0. The member's message and what Marcel
wrote of the answer stay in the conversation; in `GET /conversation` Marcel's words in that answer carry
`"stopped": true`. The model goes on from it after the next message. A stopped reply is not announced on the phone.

A turn that runs past its time limit (15 minutes unless the owner set another) is ended, and the stream
says so. A member at the daily spending limit is stopped before the model is called. A turn that fails
is reported in the stream with one plain sentence the member reads. The error codes the app reads are
listed in [`src/ios/README.md`](../src/ios/README.md).

## The member's assistant

`PATCH /assistant` changes any of `name`, `tone` (`plain`, `warm` or `playful`) and `avatar`. Anything
left out stays as it was. It answers with the assistant as it is now. A name that is empty, too long,
or has `<` or `>` in it gets `422`.

`POST /assistant/introduction`, with no body, starts the member's conversation with their assistant's introduction
(MAR-6): two lines in fixed words, in the assistant's name, written by the server with no model call. The second line
offers one thing: the first of the member's connections that is on, or, with none (or no connection service), a
pointer to Connections. It answers `201` with the message as `GET /conversation` shows it from then on (an
`assistant` message). A conversation that holds anything already, or is being answered, gets nothing: `204`. So it
is written once. The app asks for it when "Create your Marcel" is done. The model reads it as its own introduction.

## Side chats

A member's side chats (ADR-017). Each is shown as `{"id", "title", "updated"}`; `title` is `null` until
its first message.

| Request | Answer |
|---|---|
| `GET /side-chats` | `{"side_chats": [...]}`, the one changed last first |
| `POST /side-chats` | `201` with the new side chat. Its model is told where the main conversation stands |
| `GET /side-chats/<id>?limit=50` | The side chat with `messages`, `times`, `running`, as `GET /conversation` gives them |
| `DELETE /side-chats/<id>` | `204`. `409` while it is still answering |
| `POST /side-chats/<id>/agent` | One turn, as `POST /agent`. `409` while its previous turn runs |
| `GET /side-chats/<id>/agent` | Its latest turn again, as `GET /agent`. `204` when there is none |
| `POST /side-chats/<id>/to-conversation` | Body `{"text": "..."}`, 1 to 4000 characters. Adds a note to the end of the main conversation. `201`. `409` while the main conversation is answering or waits for an answer |

A side chat that is not the member's own, another member's included, gets `404` with
`{"detail": "There is no side chat with that id."}`.

A turn in a side chat that a restart of marcel-agent cuts off is told in that side chat only, never in the
conversation or on the phone. The member's message is kept there, under the id the app gave it and without any
pictures or files, and after it comes the same line as in [the conversation](#the-conversation). While the side
chat waits for the member's answer to a question, both are at the end of `GET /side-chats/<id>`, and get their
place later.

## Connections

The member's sign-ins to outside services. marcel-agent passes these requests on to the family's
connection service, as plain web requests (nothing of them reaches the AI). The member's app token is
checked first; the service gets a new signed proof for that member, never the app token.

| Request | Passed on to the service as |
|---|---|
| `GET /connections` | `GET <origin>/connections` |
| `POST /connections/<id>/sign-in`, body `{"values": {...}}` | the same path, same body |
| `POST /connections/<id>/switch-off`, body `{}` or `{"forget": true}` | the same path, same body |
| `POST /connections/<id>/lists/<list>/entries`, body `{"name", "value"}` | the same path, same body |
| `POST /connections/<id>/lists/<list>/entries/<entry>/rename` or `.../remove` | the same path, same body |

`<origin>` is the scheme, host and port of the service's MCP address (`MARCEL_CONNECTIONS_URL`).

- The service's answer is passed on unchanged, with its status, when the status is 200, 400, 403,
  404 or 422, or 500 with an `{"error": "<sentence>"}`: the service cannot read its kept sign-ins
  because its key changed.
- An `<id>` the kit could never give a connection, or a `<list>` or `<entry>` name that could never
  exist, gets `404` before anything is sent.
- The service does not answer within 20 seconds, or cannot be reached: `503` with
  `{"error": "The connection service is not answering right now. ..."}`.
- Any other status from the service, its own `401` included: `503` with a sentence saying the answer
  could not be used. Both are logged, without the body.

### Marcel offers a connection

Where the family has a connection service, Marcel has the tool `offer_connection` (MAR-8). It asks the service's
`GET /connections` for the member, and offers the connection only when it is listed there as `on`, `off`, `stopped` or
`waiting-for-owner`. Any other connection, one that is `owner-only` or `not-for-children`, one in a state this
version does not know, or no answer, is refused: the AI is told so and no card is shown. A job running on its own
does not have the tool.

An offer comes to the app with the tool's result, as an AG-UI activity, and stays in the conversation the same way
(an `activity` message in `GET /conversation`):

```json
{"type": "ACTIVITY_SNAPSHOT", "messageId": "<call id>-offer", "activityType": "connection_offer",
 "content": {"connection": "mail", "name": "Mail", "text": "Offered to connect Mail."}}
```

The app draws it as a card that names the connection. Its Connect button opens the app's own sign-in for it (the
connection screens above), so the card never asks for a password; once the member's list says the connection is
`on`, the card says so. `text` is for readers that do not know the card, such as the export.

### Marcel shows a card

Marcel has the tool `show` (MAR-227): it puts a card under its words, described in A2UI version 1.0 (the current one;
0.8 is deprecated): the components of an `updateComponents` message, the one with the id `root` at the top.
marcel-agent takes only A2UI's basic parts, Text, Image (from an `https://` address), Row, Column, List and Button,
with plain values only (no `@path` binding, no function call, no template children: a card has no data model). Every
component is used once and under the root, at most 60 components, 8 deep and 4,000 characters of words. A card never
asks for a password or a code, and no button says yes, no, approve or the like, so a card never looks like a question
that asks the member's yes. Anything else is refused with the reason, the AI is told it, no card is shown, and the turn
goes on. A job running on its own does not have the tool.

A card comes to the app with the tool's result, as an AG-UI activity, and stays in the conversation the same way:

```json
{"type": "ACTIVITY_SNAPSHOT", "messageId": "<call id>-card", "activityType": "a2ui_card",
 "content": {"version": "1.0", "components": [{"id": "root", "component": "Text", "text": "Trains to Ghent"}],
             "text": "Trains to Ghent"}}
```

A button's action is an event, `{"event": {"name": "...", "userMessage": "..."}}`, never a function call: the app
puts `userMessage`, or else the button's own words, in the message field. It never sends anything by itself. `text`
is the card's words in reading order, for readers that cannot draw the card, such as the export and an app that does
not know the version.

## Memory

What the member's Marcel remembers (MAR-240): the notes in their own `members/<id>/memory/`, one file each. Every
request is the member's own, and only ever finds their own notes.

| Request | Answer |
|---|---|
| `GET /memory` | `{"groups": [{"title": "People", "notes": [{"name": "ben.md", "line": "Ben is her brother."}]}]}`. Empty when there are none |
| `GET /memory/<name>` | `{"name", "line", "text", "learned", "side_chat_id"}`: the note whole, and where it was last written |
| `DELETE /memory/<name>` | "Forget this". `204`. The note's file is deleted, and the lines of `MEMORY.md` that name it with it |

A note's `line` is its first line with words, without Markdown's marks such as `#` or `-`, at most 200 characters; its
name when it has none. The groups are the `##` headings of `MEMORY.md`, the index Marcel keeps: a note named in a line
under one stands in that group, in the index's order. The index itself, and a note it names under no heading or not at
all, stand first, by name, in a group with `"title": null`.

`learned` is `{"message_id", "at"}`: the id of the newest "remembered" mark of that note (see below) and its time, in
the conversation, or in the side chat `side_chat_id` names. `null` when the note was written before the marks were
kept, or its marks are gone with a deleted side chat.

A name that is no note of the member's, another member's included, gets `404` with `{"detail": "There is no note of
that name in your memory."}`. A note's name has no slash and no `..`.

**The "remembered" mark.** Each time Marcel writes a note with text, the server keeps a mark with the tool's result.
It comes to the app at once, as an AG-UI activity, and stays in the conversation (or the side chat) the same way. It
is never sent to the model. `note` is the note's name, `text` the first line of what was written:

```json
{"type": "ACTIVITY_SNAPSHOT", "messageId": "<call id>-remembered", "activityType": "memory_saved",
 "content": {"note": "drinks.md", "text": "Ann likes tea (2026-12-30)."}}
```

## Push

`PUT /push` (body `{"address": "...", "sandbox": true|false}`) gives this phone's address for
Apple's push service. `204`. The address is kept with the phone it came from, by its token, and with the request's
`Accept-Language`: that phone's notifications are in that language. Each phone of a member has its own, and a reply
is announced on each phone that did not show it.

## Disconnecting a phone

`DELETE /phone` is the app's "Disconnect this phone" (MAR-261). `204`. The token it is sent with is let in no longer,
and the push address that phone gave is forgotten, so nothing more goes to it. The member's other phones, and every
other member, are untouched. A token the backend does not know gets `401`, as everywhere.

## Errors

- `401`: no token, or an unknown one. The app returns to pairing.
- `413`: the request's body is over 40 MiB (41,943,040 bytes), on any address. It is refused without being read
  whole. That is the words of the longest message the largest model window holds (about 4 MiB), with the five
  largest photos or files a message may carry, written as base64. Also a photo or file over 5 MB, or more than five in
  one message (see "Photos and files").
- `415`: a photo or file of a kind Marcel does not take.
- `404`, `409`, `422`: a missing thing, a request in the wrong state, or a body that does not fit. The
  `detail` (or `error`) is one sentence, in the member's language.
- `503`: the connection service is out of reach or gave an answer that could not be used.

A failed turn is reported in the stream, not as a status code: the member gets one plain sentence and
a code.

## What is not on main yet

These are decided and planned, not built, so do not write an app against them yet:

- a stream of changes per member, so a phone sees a new message at once (ADR-026, MAR-164);
- side chats in the app.

The design of each is in Kairos (`design/data`, `decisions/ADR-026`).
