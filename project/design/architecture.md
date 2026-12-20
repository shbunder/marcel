# Marcel: how it fits together

Written 2026-12-12, updated 2026-12-14. Parts marked **(built)** exist in `src/agent/` or
`src/kit/` and are covered by tests. Everything else is the plan.

## The picture

```
 iPhone app (one per member)            Home server (one per family)                  Outside
┌────────────────────────┐   HTTPS    ┌───────────────────────────────┐
│ SwiftUI                │   tunnel   │ marcel-agent  (Docker)        │   HTTPS   ┌──────────────┐
│ conversation, cards,   │◀──────────▶│  the door: /agent, /health    │──────────▶│ AI provider  │
│ approvals, sign-in     │   AG-UI    │  the agent (one, shared code) │           └──────────────┘
│ sheet                  │   events   │  conversations + memory       │
└────────────────────────┘            │   (one set per member)        │
                                      └──────────────┬────────────────┘
                                                     │ MCP, a signed note per member
                                      ┌──────────────▼────────────────┐   each member's   ┌──────────────┐
                                      │ the family's connection       │   own sign-ins    │ mail,        │
                                      │  service (built with the kit) │──────────────────▶│ calendar,    │
                                      │  every connection, sign-ins   │                   │ files, ...   │
                                      └───────────────────────────────┘                   └──────────────┘
                                      ┌───────────────────────────────┐
                                      │ sandbox (planned)             │  no network, no server files
                                      │  where Marcel runs code       │
                                      └───────────────────────────────┘
```

## The parts

### The iPhone app (`src/ios/`; a first shell, not yet connected)
Native SwiftUI. It shows the conversation, draws cards, collects approvals and opens the
sign-in sheet. It holds no history and no secrets beyond its own app token. At first start it
is given the address of the family's home server; that is the only configuration.

### marcel-agent, the AI service **(built: the skeleton)**
One Python service in `src/agent/`, Docker service name `marcel-agent`, port 7420. One agent,
one conversation per member. It knows no connection.

| File | What it does | State |
|---|---|---|
| `marcel_agent/api.py` | The door. `POST /agent` runs one turn for the member the app token belongs to and streams events back. `GET /agent` gives that member's latest turn again, for an app that lost its connection. `POST /agent/seen` is the app saying it has shown the end of the turn by this run id, so the phone is not told of it (PUSH-3). `GET /conversation` gives the newest part of the conversation so far, with the member's assistant's current name, tone and avatar. `PATCH /assistant` changes any of the three for the member, and nothing else of theirs (AVATAR-2). `POST /pair` pairs a new phone and says who it belongs to and what their assistant is called. `GET /pair` is a plain page for a member who taps the pairing link and lands in a browser; its text is in `marcel_agent/pairing_page.py` (BE-13). `GET /.well-known/jwks.json` gives the public key connection services check notes with. `GET /health`. The app's connection screens, relayed to the family's connection service for the member: `GET /connections`, `POST /connections/<id>/sign-in`, `POST /connections/<id>/switch-off` (below). The member's side chats under `/side-chats` (below). | built |
| `marcel_agent/side_chats.py` | Side chats (ADR-017): starting one, listing, finding and deleting a member's own, titling one after its first message, what a new side chat is told of the main conversation, and adding a note from a side chat to the end of the main conversation. | built |
| `marcel_agent/turns.py` | Keeps a turn going on the server when the app's connection drops, and keeps each member's latest turn so the app can ask for it again. One turn per member at a time, and one per side chat. A member's turn the app has not said it showed within 10 seconds of its end is announced on the phone (PUSH-3): the connection alone cannot tell, as a phone that vanishes without closing seems to read to the end. A new message counts as having seen the turn before it. | built; kept in memory only |
| `marcel_agent/sent_before.py` | Knows which requests Marcel has had before, by the ids the client gave the turn and its messages, so one that arrives twice does not run twice (MAR-110). The model library would answer the message again and drop everything said after it. Looks in the stored conversation, and in `members/<id>/.turns-begun`, where a fingerprint is kept before a turn begins: a turn that failed or was cut off by a restart leaves nothing in the conversation, but may have done something outside. | built |
| `marcel_agent/family.py` | Who belongs to the family, their role, their daily limit, and their assistant's name (1 to 30 characters on one line, no `<` or `>`, Marcel unless given), tone (plain, warm or playful) and avatar (the app's short code, such as `giraffe-00k8-0jeq`; none until picked, and the model is never told it). Keeps `family.json`. Pairs a new phone: a one-time code is traded for an app token. Codes and app tokens are stored only as a hash. | built |
| `marcel_agent/members.py` | The owner's command for the family: add a member (prints the pairing link), list them, change a role or daily limit, give one a new link (cutting their old phone off), remove one. | built |
| `marcel_agent/agent.py` | The one agent: fixed instructions, memory per member, spending limits, summarising of old history, a fallback model for when the main one cannot answer. After the fixed instructions come two short blocks: the name and tone the member gave their assistant (ADR-018) with the member's own name (MAR-88), and the day and hour in the family's time zone. The member's name is told as one quoted line of at most 40 characters, with only letters, digits, spaces and the marks names are written with; whatever else the family file holds is left out there, so a name cannot pass for an instruction. Side chats and jobs are told it too. When either changes mid-conversation, the change is added to the conversation as a line; what was already sent is never rewritten. A search of the member's own stored conversation (CTX-2, the model library's ready-made one): it finds exact words from earlier messages, also those the summary dropped; it reads only the conversation of the member who signed in, and a side chat finds nothing. | built |
| `marcel_agent/summaries.py` | Marcel's own summary of a long conversation (MODEL-1b, ADR-021), used for every provider but Claude, which keeps Anthropic's own until the real-model checks (MODEL-1e). Once a message would send more than 65% of the answering model's window (128,000 tokens when the price list gives none for the main model), the results of old tool calls are left out first: every result but those of the last five exchanges is replaced by a short placeholder, with a note that the tool can be called again, kept only in the model's copy (MODEL-1f). Only when that does not bring it under half the window does the conversation's own model write a summary, with fixed sections (people, promises, open tasks, decisions, preferences, current topic; each line dated and sourced), updating the previous one. The latest 8,000 tokens or so are kept as they were. Every message stays stored. Beside the whole conversation, which the app, the search and the export read, the member's store keeps a second copy: the latest summary, the messages it kept and what followed (`conversations.TwoCopies`). The next turn, a job's outcome, a side chat's note and a side chat's own turns continue from that copy; a message is stored once whichever copy holds it. The model library itself sends a stored conversation whole again, leaving out older messages only before a provider's own summary. A copy that missed messages, because saving it failed, catches up with them; without a copy the whole conversation is sent. The app is never handed a summary or a left-out result, and a side chat is not told that results were left out. | built |
| `marcel_agent/connections.py` | The only place that knows a connection service exists. Opens it per turn as the member: a kit service with a signed note per request, an older gateway with the member's own token. Reads a kit service's declarations cautiously: a tool runs without asking only if it is marked read-only and its declaration is whole; a writing tool asks with its own question (blanks filled from the call) and button; a group for the owner is offered to the owner only, `adults` and `children-with-permission` to adults (every role today). A server that does not describe itself as a kit service: asks unless read-only, offered to everyone. A kit service (`KitService`) is offered one group at a time: its groups and tools are read once when marcel-agent starts (and again at each message while it has not answered, and when a load finds a group's tools changed); the AI sees one line per group the member may have (`<service>/<group>: <description>`, in the service's order) and the tool marked to start loaded; it loads a group with the model library's own deferred capabilities (`load_capability`), and each group's tools are called at the group's own address (`/mcp/<group>`). Above 15 groups only names, with a `find_groups` tool. A service that does not answer, or does not list its tools within 5 seconds, or goes wrong at either in any other way, is said to be unavailable in the answer to the load or call; the list is asked for before a turn's first call to a group, so nothing was done then. A tool call itself keeps the model library's own limit (MAR-59). A tool call that goes wrong once it may have reached the service, a kit service or a gateway (the connection breaks, a status 500 or any other error, an answer that is not what was asked for), leaves the turn going: the AI is told that it is not known whether it was done, and to leave trying again to the person. Marcel never sends a call again by itself; a writing tool the AI asks for again is a new question to the member. After a break, later calls to that service in the same turn are not sent, and the AI is told so (MAR-91). A gateway, which has no groups, is still found by the library's tool search. Several services at once (KIT-8): any number of kit services and at most one gateway (a service without a name, such as the older Harry), all offered together. Two kit services' groups never clash (`<service>/<group>`). A tool name two services share is offered once: a kit service's wins over the gateway's, and between kit services the one listed first wins; each clash is logged once. A gateway that cannot be reached, or does not open a session within 5 seconds (MAR-58) or then list its tools within 5 (MAR-59), or goes wrong at either in any other way (an error, an answer that is not what was asked for, a connection that breaks; MAR-71), leaves the turn going without its tools, and the AI is told so in one sentence, added under the gateway's own key so what was sent before stays the same. A token the gateway refuses (401 or 403, when it opens or at its list) still ends the turn, and so does a fault in Marcel's own code. A connection that broke is reported again when the session closes; that is only logged. Also relays the app's connection screens to the kit services (`ConnectionScreens`), as plain web requests, never as tools. | built; proven against a stand-in gateway and real kit services by tests |
| `marcel_agent/notes.py` | The signed note for a kit service: a standard JWT signed with Ed25519, naming the member, their role and the service, valid one minute. The key is made at the first start and kept in the data folder (`caller-key.pem`, owner-only); its public half is published at `/.well-known/jwks.json`. | built |
| `marcel_agent/spending.py` | Keeps the model library's spending counts in `spending.sqlite` (BE-4): each count with the moment its window ends, and each reply counted once even if the library presents it again. Read and written under one lock, all of a reply's counts in one write. | built |
| `marcel_agent/errors.py` | What the app is told in words the member reads: a failed turn as one plain sentence and a code; a question in its tool's own words (the AG-UI interrupt's `message`, with the button in its `metadata`).. It leaves out the result of the model's own tool search when the stream did not see that search start: Claude can send it only in the reply after the phone's answer or the member's yes, and the library's stream fails on it (LIB-1). | built |
| `marcel_agent/jobs.py` | Each member's jobs (JOB-1): what to do, when, and whether it repeats (once, daily or weekly), kept in `members/<id>/jobs.json` so a restart forgets none. At most 20 jobs per member and 1000 characters per instruction; a time that has passed is refused. Times are in the family's time zone, so a daily 08:00 stays 08:00 across summer time. The same file keeps what each started job did until it is in the member's conversation (JOB-2), so neither a restart nor an open question loses it, and what the member's phone is still to be told of it until it is told (MAR-73). A file that does not read or open is refused by name. Changes to the file are made one at a time: Marcel's job tools run on a worker thread while the job loop writes the same file. When Marcel adds or cancels a job, the server writes its own line for it ("Job added: every Monday at 08:00, first on Monday 21 December 2026. Put the bins out.", "Job cancelled: ..."): the app shows it small and grey under the reply, as it arrives and when the conversation is loaded again. The line is kept with the job tool's result and is never sent to the model, so whatever Marcel says, the member sees each job change. A turn that fails is not kept, and its job changes are taken back with it (JOB-3). | built |
| `marcel_agent/job_runs.py` | Runs due jobs: a loop in marcel-agent looks every minute. A job runs on its own, apart from the conversation, with the member's tools and limits (daily budget, per-turn cap, time limit), minus those a run nobody watches must not have: writing or forgetting memory, adding or cancelling jobs, and the phone's location and calendar. It is told when it was due and what time it is. The phone is told once per round of a member's jobs, after their notes are in the conversation where they can be, in fixed words only (the most pressing of): "Did something you asked for.", "Something you asked for needs you." when the job reached a tool that asks first, "Something you asked for could not be done.", or "Something you asked for may not have been done." when the server stopped before a job's answer was kept. The job's answer is added to the end of the member's conversation as another model's text, so Marcel treats it as information, never as an instruction; it waits for a round when no turn of the member runs and no question of Marcel's is open; meanwhile the app is shown it at the end of the conversation, and the model is not sent it. A note is kept with the id of its run, so the app is shown it once while it moves from the job list into the conversation (JOB-2b), and a server that stops in the middle of that move neither loses it nor adds it twice at the next start (MAR-39). The phone is told once too: what it is to be told is kept in the job file until it was told, so a file that cannot be written, or a restart, puts the notification off and does not lose it. Only when the server stops after telling the phone and before writing that down is the phone told a second time (MAR-73). Each member's jobs run one after the other, apart from other members'; one member's unreadable job file skips that member only. A job cancelled while an earlier one ran does not run. A job more than 3 hours late (the server was down, or a backup was put back) is noted as missed, not run. An answer that cannot be written in the job file (a full disk) is kept in memory and written in a later round; the job is not run again. When the server stops before an answer is written, the job is not run again either, and its note says that it was started, that its answer could not be kept, and that it may or may not have been done (MAR-74). | built |
| `marcel_agent/files.py` | Each member's own folder (`members/<member id>/` in the data folder, with `inbox/`, `work/`, `outputs/`) and the AI's file tools on it: read, list, find, search everywhere in it; write, edit and make folders in `work/` and `outputs/` only. The folder is picked by who the turn runs for. The tools are the model library's own; they start no program on the server and none of them deletes. A path outside the folder is refused with the path as the model wrote it, never the server's own folders. A tool result of 10,000 characters or more is kept as a file in the member's folder (`.pydantic-ai-harness/tool-output/`), and Marcel gets a short note with its path inside the folder; it reads the result back with its file tools, which cannot change it. | built |
| `marcel_agent/main.py` | Puts the pieces together from settings. At the start it checks each model it is set to use, of any provider the model library knows (ADR-020): it refuses to start, in one sentence, when that provider's key is missing or the price list does not know the model. Amazon Bedrock is the exception: its credentials are first checked at the first message. | built |
| `marcel_agent/config.py` | Settings from `MARCEL_*` environment variables, among them the model side chats use (`MARCEL_SIDE_CHAT_MODEL`, the main model unless set), and the connection services: the one in `MARCEL_CONNECTIONS_URL` and `MARCEL_CONNECTIONS_SERVICE` first, then those listed in `MARCEL_CONNECTIONS`. A list it cannot use stops the start with one sentence. | built |
| `marcel_agent/backup.py` | A command that copies the data folder (databases, family file, signing key, members' files) into a dated folder and keeps the newest 14. Run nightly on the server. First it removes the members' long tool results kept longer than a week. | built |
| `marcel_agent/backup_watch.py` | Looks at the backups folder when the server starts and every hour after: marcel-agent's own day folders, and the empty stamp `<name>.last-backup` each other backup on the server touches there when it made a copy (it keeps its copies elsewhere: marcel-agent never sees a kit service's data). A backup whose newest copy is more than 26 hours old has stopped: the owner's phone is told once, and once more when a new copy appears. The notification names the backup and the day of its last copy only, never an error. What was told is kept in `backups-told.json`, so a restart does not tell it again. | built |
| `marcel_agent/task_watch.py` | Reads the `/health` of each kit service when the server starts and every 5 minutes after (KIT-13b). A task whose last 3 runs failed, or with no success for 24 hours while a run failed or got stuck, keeps failing. Only the owner is told, once, and once more when it works again: the phone in a fixed sentence with the task and the service, never the error or which member; the conversation in a `task_note` with the error and the member, which reaches the model as data, never as an instruction. The note waits while Marcel answers the owner or waits for their answer. A service that gives no answer (none, or an error status) for an hour is down (MAR-45): the owner's phone is told once, with the service's name only, and once more when it answers again; nothing is added to the conversation, and its tasks tell nothing meanwhile. Any answer starts the hour again, also one that cannot be read. The first look after a start never tells it: the service may still be starting too. Each silence is logged once. What was told, and what still has to be, is kept in `tasks-told.json`. The app shows a `task_note` as it shows a job's note: a message of Marcel's, at its time | built |
| `marcel_agent/export.py` | A command that writes one member's data into a new folder to take along (DATA-4): the conversation and each side chat as Markdown, as the app shows them, and a copy of their notes, files and jobs. Made on request only; writes nothing into the data folder. | built |

#### The app's connection screens

The app builds every connection screen from what the family's connection service says
(experience.md). marcel-agent passes the requests on; it decides nothing about them.

| The app asks marcel-agent | marcel-agent asks the service | What the app gets |
|---|---|---|
| `GET /connections` | `GET <origin>/connections` | the service's answer |
| `POST /connections/<id>/sign-in`, body `{"values": {...}}` | `POST <origin>/connections/<id>/sign-in`, same body | the service's answer |
| `POST /connections/<id>/switch-off`, body `{"forget": true}` | `POST <origin>/connections/<id>/switch-off`, same body | the service's answer |
| `POST /connections/<id>/lists/<list>/entries`, body `{"name": ..., "value": ...}` | the same path at `<origin>`, same body | the service's answer |
| `POST /connections/<id>/lists/<list>/entries/<entry>/rename`, body `{"name": ...}`, or `.../remove` | the same path at `<origin>`, same body | the service's answer |

- **Who is asking.** The member's app token, checked like `/conversation`: without a valid one,
  401 and nothing is sent. The service gets a new signed note for that member and their role,
  never the app token.
- **Where.** `<origin>` is the scheme, host and port of the service's MCP address: for
  `http://family-kit:7430/mcp` it is `http://family-kit:7430`. The kit serves `/mcp` and
  `/connections` from the same place. A service behind a path prefix would not be found.
- **Several kit services.** With one, everything below holds as written. With more than one:
  - The list asks every service at once and merges their lists in the order the services are
    listed. Each connection gets one more field, `"service"`, the name of the service it belongs
    to. A connection id two services both list is the first one's; the clash is logged.
  - A service that does not answer, or answers with something that is not a list, is left out
    and named in `"notAnswering": ["<service>"]`; the others are still listed (200). If none
    answers: 503 as below.
  - A sign-in, switch-off or list change first asks every service's list for the member, then goes to the
    service that lists that id. None lists it: 404 `{"error": ...}`. None lists it but one did
    not answer: 503, as the connection may be that one's.
- **Passed on unchanged.** Bodies and answers, byte for byte, with the status, when the status is
  one the kit promises: 200, 400, 403, 404, 422.
- **Refused before sending.** An `<id>` the kit could never give a connection (lowercase letters,
  digits and `_`, starting with a letter, at most 32 characters): 404 `{"error": ...}`. The same
  for a `<list>` by the same rule, or an `<entry>` that is not 1 to 64 lowercase letters and
  digits: 404 `{"error": "There is no list or entry with that name."}`.
- **No kit service set up** (no service with a name, in `MARCEL_CONNECTIONS_SERVICE` or `MARCEL_CONNECTIONS`): the list is
  `{"connections": []}`; every change answers 404 `{"error": ...}`.
- **The service does not answer** within 20 seconds, or cannot be reached: 503
  `{"error": "The connection service is not answering right now. ..."}`. Any other status from
  the service, its own 401 included: 503 with a sentence saying the answer could not be used. Both
  are logged, without the body.
- **Out of the model's sight.** These are plain web requests, not tools. Nothing of them goes into
  the conversation or memory.

What the tests prove today, through the same endpoint the app will use:

- A member gets a streamed answer. Someone without a valid token is refused.
- The conversation continues from one message to the next, past 50 turns, and across a restart.
- Each member has their own conversation; the app cannot pick or fork one.
- With a small stand-in gateway started beside it (`tests/pair/gateway.py`, reached like the
  older Harry): the member's own connections token arrives (a member whose token the gateway
  does not know gets nothing), a tool marked read-only runs
  without asking, and a tool that changes something pauses the turn.
- With the connection kit's example service started beside it (`tests/pair/test_with_a_kit_service.py`):
  a reading tool runs without asking; a writing tool pauses the turn and the app receives its
  declared question, blanks filled and an unfilled optional part left out, with its button;
  a group for the owner is not offered to a member and is to the owner; the service sees the
  member marcel-agent's signed note names; a note signed for another service's name is refused;
  the note never appears in anything the model is sent. Before any load the model sees one line
  per group the member may have and only the tool marked to start loaded; loading a group adds
  exactly that group's tools; the call goes to the group's own address; what the model sees first
  is identical from one message to the next and needs no call to the service; a stopped service,
  or one down when marcel-agent starts, leaves Marcel answering with one plain sentence.
- The app's connection screens, against the same example service: the list shows each
  connection's state for the member asking; signing in to the vault with its test password
  turns it on, switching off turns it off, and no answer holds the password; a password the
  vault refuses gives 422 with the vault's reason; the service's own 400 and 404 pass through;
  a stopped service gives 503 with one plain sentence; nothing of a sign-in reaches the model.
  The service's "not connected" sentence reaches the model whole, as the tool's failed answer.
- With two kit services started beside it (`tests/pair/test_with_two_kit_services.py`: the example
  and the example again under another name with a diary of its own): both are read at the start
  and the model sees both services' groups in their order; what it sees first is the same from
  one message to the next; a tool only the second has is called there, with a note for that
  service; a tool both have is called at the first; a stopped second service leaves the first
  answering and the AI says which one is not; the app gets one merged list, a sign-in and
  switch-off reach the service the connection belongs to, and with one service stopped the app
  still gets the other's connections.
- With the stand-in gateway beside the example kit service
  (`tests/pair/test_with_a_gateway_and_a_kit_service.py`): the gateway's tools are found by search
  beside the kit's groups; `notes_add`, which both offer, is the kit service's (its own question
  reaches the app); a gateway that is down leaves the kit service answering and the AI is told.
  A gateway that goes down keeps offering the tools it gave when it last answered, so a call to one is
  answered in words; a tool call not answered within 60 seconds is told as "not known whether it was
  done", and the turn goes on (`tests/pair/test_when_a_gateway_cannot_answer.py`, MAR-170). A gateway
  never reached this process has no tools to offer, and a model that calls a name it cannot see still
  ends the turn (open, see MAR-170).
- A tool that needs approval pauses the turn instead of running. It runs once the member
  says yes and not when they say no. A yes for something Marcel never asked, a yes after a
  no, and one member's yes for another member's question are all refused.
- A connection cut in the middle of a reply does not lose the turn: Marcel finishes and saves
  it, and the app gets the whole reply when it asks again. A second message while Marcel is
  still answering is refused.
- The app can load the conversation so far: what was said, in order, with the time of each
  message, and without Marcel's instructions or its notes about the member.
- A turn that takes longer than its time limit (15 minutes unless set otherwise) is ended, and
  the app is told so.
- A member with no budget left is stopped before the model is called.
- One member's memory is stored apart from another's.
- Side chats (`tests/unit/test_side_chats.py`): a member can start several, continue, list,
  read and delete them; each is titled after its first message, without asking the model. A
  side chat is answered by the side chat model with the same instructions, tools and memory, and
  what it writes to memory the main conversation sees. It counts on the same daily counter, and a
  member at their limit is stopped there too. It sees the main conversation's latest summary and
  last two messages, and what it was sent stays byte for byte the same whatever happens in the
  main conversation afterwards. It never changes the main conversation. A note sent from it shows
  in `/conversation` as its own kind of entry, the main conversation's model sees it from then on,
  and everything the main conversation sent before it stays byte for byte the same. Another
  member's token cannot list, read, send in, send from or delete a side chat.
- Each member's file tools work in their own folder only, picked by who signed in. A path with
  `..`, an absolute path, a link inside the folder, or another member's id all fail to reach
  another member's files, for reading and for writing. `inbox/` can be read and not changed.
  Writing a file does not ask first. The file tools add nothing to what the model is told
  before each turn, and start no program on the server. A conversation carries on if the data
  folder is moved.

#### Side chats: the API for the app

A member's side chats (ADR-017). Every request needs the member's app token, checked like
`/conversation`: without a valid one, 401. A side chat id that is not the member's own, another
member's included, gets 404 `{"detail": "There is no side chat with that id."}`, so nothing is
given away. A side chat is shown as:

```json
{"id": "6f1c…", "title": "Can you help me plan…", "updated": "2026-12-14T10:41:07.123456+00:00"}
```

`title` is `null` until the first message; then it is that message's first words (at most five
words and 40 characters, with `…` when cut), never changed after. `updated` is when it last
changed (a new message), with its time zone.

| Request | Answer |
|---|---|
| `GET /side-chats` | `{"side_chats": [<side chat>, …]}`, the one changed last first |
| `POST /side-chats` (no body) | 201, the new `<side chat>`. It is told where the main conversation stands now |
| `GET /side-chats/<id>?limit=50` | `<side chat>` plus `messages`, `times`, `running`, exactly as `/conversation` gives them. `limit` is 1 to 200 |
| `DELETE /side-chats/<id>` | 204. 409 while it is still answering |
| `POST /side-chats/<id>/agent` | One turn, as `POST /agent`: same AG-UI request and event stream, same errors (`daily_limit`, `took_too_long`, `failed`). 409 `{"detail": "Marcel is still answering your last message in this side chat"}` while its previous turn runs. A request that arrives twice is treated as in `POST /agent` (MAR-110). The main conversation and other side chats are not held up |
| `GET /side-chats/<id>/agent` | The side chat's latest turn again, as `GET /agent`; 204 if there is none |
| `POST /side-chats/<id>/to-conversation`, body `{"text": "…"}` | 201, the note as `/conversation` shows it from now on (below). `text`: 1 to 4000 characters after trimming, else 422 |

"Send this to the conversation" adds a note to the end of the main conversation. In
`GET /conversation` it is a standard AG-UI activity message:

```json
{"id": "01a2….0", "role": "activity", "activityType": "side_chat_note",
 "content": {"side_chat_id": "6f1c…", "title": "Can you help me plan…", "text": "…"}}
```

with its time in `times` like any message. `title` is the side chat's title when the note was
sent (it can be `null`); `side_chat_id` opens the side chat, which can since have been deleted
(then 404). Sending is refused with 409 while the main conversation is still answering, and
while it waits for the member's answer to a question (approve or not): that answer has to come
right after the question. The app sends the text to carry over, for example the answer the
button sits under.

What the model sees, and why the prompt caches hold:

- **A side chat** runs on the same agent as the main conversation, with the model set by
  `MARCEL_SIDE_CHAT_MODEL`: the same fixed instructions, the member's assistant block, the hour,
  memory, tools and files, and the same daily spending counter. When it starts, the main
  conversation's latest summary (if there is one) and its last two messages are written once as
  the first entry of the side chat's own history, framed as data in a `<main_conversation>` tag
  with a note saying this is a side chat. It is never rewritten, so everything the side chat
  sends stays the same from turn to turn and its cache holds.
- **A note** is a new entry at the end of the main conversation, framed as data in a
  `<side_chat_note title="…">` tag. Nothing already stored or already sent changes, so the
  main conversation's cache holds and Claude accepts its history. The model first sees the note
  on the member's next message there.

### The family's connection service (built with the kit)
It holds every connection and every sign-in, for every member. It never thinks: it makes no
model calls of its own. marcel-agent reaches it over MCP (the open standard for giving an AI
tools) and sends a signed note naming the member with every call, so the service decides what
that member may see and do.

The family builds it with the connection kit (`src/kit`, package `marcel_kit`) in its own
private repository, and runs it beside marcel-agent (ADR-016). How:
`docs/make-your-family-service.md`.

marcel-agent can also use an older "gateway" service, one that takes each member's own
connections token. The owner's older Harry still runs that way.

### The sandbox (planned)
Where Marcel runs code it writes: a sealed container with no network and no view of the home
server's files, one work folder per member. Anything outside goes through a connection.

## How they talk: open standards

| Between | Standard | Why |
|---|---|---|
| App and marcel-agent, the conversation | **AG-UI** over HTTPS with server-sent events | Streams text, tool steps and approval requests. Built into the model library. **(built)** |
| App and marcel-agent, cards | **A2UI** 1.0, carried inside AG-UI | Cards are described as data and drawn natively in SwiftUI from a fixed catalogue |
| marcel-agent and the connection service | **MCP** over HTTP | The agent needs no code per service |
| Signing in to a service | **OAuth**, in the iPhone's system sign-in sheet | Marcel and the app never see a password |
| Tracing what happened | **OpenTelemetry** | Any viewer works, and traces can stay at home |

## Who you are: family, members, tokens

- One home server is one family (ADR-001). Roles: owner, parent, member.
- Each app holds one **app token**. marcel-agent stores only its hash **(built)**.
- A phone gets its app token by **pairing (built)**: the owner adds the member with a command,
  which prints a link holding a one-time code, good for 24 hours. The app sends the code to
  `POST /pair` and gets the token back, once. The code comes after the `#` in the link, which a browser
  never sends: whoever opens the link in a browser gets the same plain page, with no script in it and
  nothing loaded, that says to paste the link in the app.
- For each member marcel-agent holds that member's **connections token** and passes it on to
  an older gateway service; a kit service gets a signed note instead. The model never sees
  either token.
- Each member's assistant has its own name, tone and avatar **(built)**. The owner's command sets
  the name and tone; the member chooses all three in the app after pairing, and can change each
  later in Settings. "Marcel" stays the name of the app and of the home server (ADR-015, ADR-018).
- Planned for M2: joining with a one-time invite, and parents managing members and limits by asking their own Marcel. Those management
  actions are ordinary tools, offered only to parents and the owner, and each asks first.

## Where things are kept

Everything lives in one data folder on the home server, `~/.marcel` unless the owner chose
another, so the owner can open it without Docker or root:

- `family.json`: members, roles, limits, each member's assistant name, tone and avatar.
- `members/<id>/conversation.sqlite`: the member's conversation, in full, in a database of
  their own (DATA-2; until then one database held every member's). When a conversation grows
  large, the model sees a summary of the older part; the full text stays here for the app and the search. The
  member's side chats are kept here too, until they delete them.
- `spending.sqlite`: what each member spent, counted by the model library against the daily
  limit and the per-turn cap (BE-4), so a restart does not give a member a fresh day. A count is
  dropped once its window has ended.
- `members/<id>/memory/`: each member's notes, as plain Markdown files (MEM-1). Written only by
  Marcel's memory tools, through a folder that, like the members' own, can write files but
  start no program on the server; each note is written beside the old one and then takes its
  place, so it is never half written. The library's record of its last changes,
  `members/.memory-operations.json`, sits beside the member folders.
- `members/<id>/jobs.json`: each member's jobs (JOB-1), written whole each time, like a note.
- `members/<id>/.turns-begun`: fingerprints of the newest 1000 message and turn ids (MAR-110), so a
  request that arrives twice is not carried out twice. No words, and not in what a member takes along.
  When a write of a note or of the jobs fails, as on a full disk, the half-made file is removed at
  once. One left by a server that stopped halfway is removed at the next start (MAR-95). Files in
  `inbox/`, `work/` and `outputs/` are never touched by that, whatever their name.
- `members/<member id>/`: each member's own files, in `inbox/`, `work/` and `outputs/`.
  Readable by the service user only.

Back up this folder and Marcel is backed up. A backup command does that every night into a
folder on the same server (see `docs/running-on-a-home-server.md`). A copy on another machine
is not arranged yet.

## What the connection service must do

The owner decided on 2026-12-13 that the connection service serves each user separately, and
that the owner's own Claude is one of those users, apart from Marcel (ADR-013). For that it
needs, smallest first:

1. **One token per member**, each tied to an identity.
2. **Connections built per member** at the time of a call, not once for the whole server.
3. **A small interface for the app, outside the AI's reach:** list my connections with their
   status, start a sign-in, finish it, disconnect.
4. **The tool list filtered per member.**
5. **"Owner only" as a property of a connection**, for the home-server files and Claude sessions.
6. **A read-only mark on tools that change nothing.** Marcel's asking rule depends on it:
   without the mark, Marcel asks before every call.
7. **Stored sign-ins encrypted.**

Decided by the owner on 2026-12-12:

- **One connection service for the whole family**, not one per member (ADR-011).
- **Claude sessions are a connection** in the family's connection service, for the owner only, paid for with an
  API key (ADR-012). Harry's rule against calling the `claude` program becomes: never for its
  own thinking; allowed in this one connection.

## Signing in to a connection, step by step (planned, M3)

1. Marcel calls a tool; the connection service answers "this member has not connected their calendar".
2. Marcel shows a "connect" card.
3. The app asks marcel-agent, which asks the connection service to start a sign-in for this
   member, and the service returns a sign-in address.
4. The app opens that address in the iPhone's system sign-in sheet. The member signs in with
   the service itself.
5. The service sends the result to the connection service, which stores it for this member only.
6. The app tells Marcel "connected", and Marcel carries on with what it was doing.

## Limits and safety

- **Ask first** unless a tool is marked read-only (ADR-009) **(built)**. The file tools are the
  exception: working on files inside the member's own folder never asks, because no file leaves
  the folder. Sending a file out will ask (WS-3).
- **A daily spending limit per member** and a cap on any single turn **(built)**. The daily
  count is kept in memory only, so it starts again after a restart (story BE-4).
- **Approval is checked on the server.** The history is kept on the server, so an app cannot
  approve a call the model never made.
- **marcel-agent publishes no description of itself** and answers nothing without an app
  token, except `/health`, the public key for connection services, the plain page at the pairing link, and
  `POST /pair`, which needs a pairing code that has not been used **(built)**.
- **If Claude refuses or is down,** an older Claude model answers instead **(built, configurable)**.

## Known gaps

- **A restart of marcel-agent ends a turn that is still running, and forgets the latest
  turn.** What was already saved is kept; a reply cut off by the restart is lost (BE-7).
- **The app can load the newest 200 messages at most.** Going further back, searching and
  jumping to a date are not built (milestone M4).
- **Two layers of finding tools in the older Harry.** It lists only the tools marked "always
  load" and keeps the rest behind its own `harry_find_tools`; marcel-agent then hides
  everything behind its own search. So most of its tools take Marcel two searches to reach. A
  kit service is offered one group at a time instead.
- **The file tools check paths; they are not a wall.** Each path is checked, links included,
  before the file is touched. A link swapped in between the check and the use is not caught.
  The wall around a member's files comes with the sandbox (WS-2).
- **A long tool result is kept for a week.** After that the nightly backup removes it, and the
  note in the conversation points to a file that is gone. Marcel then has to fetch it again.
- **Four refused file paths in a row end the turn.** Each file tool allows three retries in a
  row (WS-1b); the fourth refusal ends the turn with "failed".
- **A reply that ends in the last 10 seconds before marcel-agent stops is not announced.** The
  phone is told 10 seconds after a reply's end when the app has not said it showed it (PUSH-3);
  stopping the server ends that wait.
- **One phone per member.** Pairing a new one cuts the old one off.
- **No real-model checks yet.** All tests use a scripted stand-in; a small set of checks
  against Claude itself comes with EVAL-1.
- **Push notifications** need a relay to Apple's service; the October 2026 attempt has one to bring over.

## What to reuse from the earlier attempts

From `refs/marcel-src` (October 2026): the iPhone design kit and avatar, the Chat, Welcome,
Settings and Notebook screens, the pairing and Keychain code, the push relay, and the tunnel
and backup scripts.

From `refs/marcel-v1` (spring 2026), as reference only: how it used the same model library
with one conversation per user, and its per-user OAuth code.

Left behind: the October 2026 attempt's runner, plugin and hub (they drove the Claude Code program
instead of calling the API), and its Quests, Map and Items screens.
