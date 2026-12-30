# Getting started

## What you need

- macOS or Linux
- [uv](https://docs.astral.sh/uv/) (it installs the right Python, 3.12, by itself)
- `make`, `git` and `jq`
- An Anthropic API key if you want to talk to the real model. The checks run without one.

## Install and check

```sh
make install     # installs the pinned libraries
make check       # the fast gates of marcel-agent and the connection kit
make check-all   # the above plus mutation testing
```

`make check` is two parts you can run on their own: `make check-agent` (lint, types, tests
with coverage, CRAP score, layering rules; about 20 seconds) and `make check-kit` (the same
gates for the connection kit in `src/kit`).

If `make check` passes, your setup works. The checks never call a real model, so they cost nothing.

## Start marcel-agent on your machine

1. Add yourself as the first family member.

   ```sh
   cd src/agent
   MARCEL_PUBLIC_URL=http://127.0.0.1:7420 uv run python -m marcel_agent.members add "Ann"
   ```

   It asks for this member's token for the connection service (what you type stays hidden)
   and prints a pairing link. The first member you add is the owner. The command writes the member
   to `src/agent/data/family.json`; don't edit that file by hand. Git ignores the `data/` folder.

2. Start it.

   ```sh
   export ANTHROPIC_API_KEY=...   # your key
   make run                       # http://127.0.0.1:7420
   ```

   marcel-agent looks for the family's connection service at `http://localhost:7430/mcp`. If yours is
   somewhere else, set `MARCEL_CONNECTIONS_URL`. It also needs `MARCEL_CONNECTIONS_SERVICE`, the name the
   service was built with; without it marcel-agent does not start. The service may be down: marcel-agent
   then answers without its tools and says so.

   [A service built with the kit](#a-service-built-with-the-kit) explains how to try the kit's
   example service.

3. Pair, as a new phone would. The code is the part of the link after the `#`.

   ```sh
   curl -s http://127.0.0.1:7420/pair -H "Content-Type: application/json" -d '{"code":"<the code>"}'
   ```

   The response contains the app token. Save it, because the backend stores only a hash and cannot
   show it again. A pairing link can be used once and expires after 24 hours. The response also has
   the member and the name, tone and avatar of their assistant:
   `{"token": "...", "member": {"id": "ann", "name": "Ann", "role": "owner"}, "assistant": {"name": "Marcel", "tone": "plain", "avatar": null}}`.

4. Send a message, as the app would.

   ```sh
   curl -N http://127.0.0.1:7420/agent \
     -H "Authorization: Bearer <the app token>" \
     -H "Content-Type: application/json" \
     -d '{"threadId":"t","runId":"r1","messages":[{"id":"m1","role":"user","content":"Hello Marcel"}],"tools":[],"context":[]}'
   ```

   The reply arrives as a stream of events (the AG-UI format). Send another message with a new
   `runId` and message `id` and Marcel remembers the first.

5. Drop the connection, as a phone sometimes does.

   Press Ctrl-C while a reply is arriving. The server still finishes the turn. This request then
   replays the whole reply from its first event:

   ```sh
   curl -N http://127.0.0.1:7420/agent -H "Authorization: Bearer <the app token>"
   ```

   - If Marcel is still answering, the request stays open until the reply is complete. While a slow
     tool runs, the server sends the comment line `: still working` every 15 seconds so that clients
     don't assume the connection is dead. Readers of server-sent events ignore such lines.
   - Before the member's first message, the response is an empty `204`.
   - A new message while Marcel is still answering is refused with `409`.
   - A request that arrives twice, with the same message id or the same `runId`, is not carried out
     twice, whatever became of the first. If it is the latest turn, the second gets that turn's reply
     from its first event. Otherwise it is refused with `409`: load the conversation to see the
     message, or send it under a new id to have it answered. When Marcel cannot read or write the
     file it knows this by, a message is refused with `503` and nothing is done; it can be sent again
     as it is.
   - A phone's answer to a question Marcel no longer waits for, as when another phone of the member
     answered it first, is refused with `409`. The first answer stays: load the conversation to see it.
   - A turn that is still not finished after 15 minutes is ended, and nothing from that turn
     is kept.
   - A turn that ends in an error ends with a `RUN_ERROR` event holding one plain sentence for
     the member (`message`) and a code the app can act on (`code`): `took_too_long`,
     `daily_limit` or `failed`. The technical cause is only in the server's log. With
     `daily_limit` it also says when the limit starts over (`tryAgainAt`, in UTC, such as
     `2026-12-28T23:00:00Z`): the member's spending day ends at midnight in the family's time zone
     (`MARCEL_TIMEZONE`).
   - Only the latest turn can be replayed. It is kept in memory, so restarting marcel-agent clears it.
   - A restart ends a turn that is still running, and nothing of it is kept. At the next start the
     member's conversation gets one line saying the reply was cut off and that what was asked may or may
     not have been done. The phone is told if the app does not load the conversation within half a minute.
     A side chat gets the same line, after the member's message, and the phone is not told.

6. Load the conversation so far, as the app does when it starts.

   ```sh
   curl -s "http://127.0.0.1:7420/conversation?limit=50" -H "Authorization: Bearer <the app token>"
   ```

   - The answer is `{"messages": [...], "times": {...}, "running": false, "assistant": {...}}`.
     `assistant` is the member's own assistant as it is now,
     `{"name": "Marcel", "tone": "plain", "avatar": null}` until someone changes it; the app shows
     that name. `messages` are AG-UI
     messages, oldest first: what the member typed, Marcel's replies, and its tool steps. `times`
     gives the time each was said, by message id. `running` says whether Marcel is still
     answering; if so, follow the reply with `GET /agent`. A reply still being written is not
     in `messages` yet, nor is the message it answers. That message is in the first event
     `GET /agent` gives: `RUN_STARTED`, under `input.messages`.
   - `latest` gives the number of the newest change to the conversation and its `entry`, and
     `older` pages back: `?limit=50&before=<older>` gives the part before it, down to the very
     first message. To ask only for what changed after a number, send `after=<number>` with
     `after_entry=<entry>` (the entry that number gave): the answer is `{"fits": true, "latest": ..., "changes": [...]}`,
     each change an `add` with its messages or a `remove` with the ids of its messages. When the
     copy does not fit (a restore from an older backup), `fits` is `false`, and the copy is filled again.
   - A paired phone can change its own member's assistant, name, tone or avatar, with
     `PATCH /assistant`. The app does this from "Create your Marcel" and from "Your Marcel".

     ```sh
     curl -s -X PATCH http://127.0.0.1:7420/assistant \
       -H "Authorization: Bearer <the app token>" -H "Content-Type: application/json" \
       -d '{"name":"Juno","tone":"warm","avatar":"giraffe"}'
     ```

     Leave out what stays as it was. The answer is the assistant as it is now; a value that is
     not allowed gives 422 with the reason, and changes nothing. The avatar is the app's own
     short code for the picture it draws.
   - `limit` is how many stored messages, newest last: 1 to 200, 50 if left out. Going further
     back is not built.
   - What the member typed keeps the id the app sent. Every other message keeps the same id
     from one load to the next. Those ids are not the ones used while a reply was streaming,
     so after a reconnect the app replaces what it shows with what it loads.
   - This request does not call the model. The response leaves out Marcel's instructions and its notes
     about the member.

## Settings

All settings are environment variables. Defaults in brackets. On the home server, Docker Compose
takes them from `.env` and `.env.local` at the top of the repository (see
[Running on a home server](running-on-a-home-server.md#settings)). `make run` on your own machine
reads neither file, so export the settings you need in your shell, at least `ANTHROPIC_API_KEY`. Don't
load `.env` there, because its connection address, `host.docker.internal`, only works inside Docker.

| Variable | Meaning |
|---|---|
| `ANTHROPIC_API_KEY` | Your key for the Claude API. Another provider has its own: `OPENAI_API_KEY`, `GOOGLE_API_KEY`, `MISTRAL_API_KEY`, `GROQ_API_KEY`, `CO_API_KEY` (Cohere), `XAI_API_KEY`, and so on; Amazon Bedrock takes the usual AWS credentials and `AWS_DEFAULT_REGION`. Only the key of a provider in use is needed |
| `MARCEL_MODEL` | The model, as provider and model name: `anthropic:claude-opus-5-5`, `openai:gpt-6.1-sol`, `google:gemini-3.8-flash`, `mistral:mistral-large-latest` [`anthropic:claude-opus-5-5`] |
| `MARCEL_FALLBACK_MODEL` | Answers when the main model cannot: it is down, overloaded, rate limited, too slow or no longer exists. Not tried when the request itself is refused, for example as too long. After a refused key or an empty account, tried only when it is at another provider. Empty: `anthropic:claude-opus-4-8` when the main model is a Claude model, none for any other provider. `none` turns it off. The repository's `.env` sets `anthropic:claude-opus-4-8`: on another provider, set this to `none` or to a model of that provider |
| `MARCEL_JOB_MODEL` | The model jobs run on: what a member asked Marcel to do later or on a schedule. Empty: `anthropic:claude-sonnet-5-5` when the main model is a Claude model, the main model for any other provider |
| `MARCEL_HELPER_MODEL` | The model a helper uses that does a task in the browser. Empty: the model of the conversation, or of the job, that asked for it |
| `MARCEL_DATA_DIR` | Where the family file, conversations, memory and each member's files live. Each member's files are in `members/<member id>/` inside it, with `inbox/`, `work/` and `outputs/` [`data`]. On the home server the image sets it to `/data`, which is `~/.marcel` on the server (`MARCEL_DATA_FOLDER`; see [The data folder](running-on-a-home-server.md#the-data-folder)) |
| `MARCEL_PUBLIC_URL` | The address phones reach this backend at. Needed to add a member, because the pairing link is built from it [none] |
| `MARCEL_GET_THE_APP` | The one line the pairing page shows a member who taps the link in Messages, on how to get the app, for example where to install it. Plain text; the page escapes it. Empty: no such line [none] |
| `MARCEL_TIMEZONE` | Where the family lives, as a time zone name such as `Europe/Brussels`. Marcel is told the day and the hour in this zone, and can look up the minute with its `current_time` tool [`UTC`] |
| `MARCEL_MAX_SECONDS_PER_TURN` | How long one message may take. When its next step would end later, Marcel stops before it, keeps what it did, and asks the member whether to go on; a step that hangs is broken off at this time and named as not finished. A job stops and says so [`900`] |
| `MARCEL_BACKUP_DIR` | Where `python -m marcel_agent.backup` puts its dated copies [`backups`] |
| `MARCEL_BACKUPS_TO_KEEP` | How many days of copies are kept [14] |
| `MARCEL_CONNECTIONS_URL` | The family's connection service's address: a service built with the connection kit (`src/kit`) [`http://localhost:7430/mcp`] |
| `MARCEL_CONNECTIONS_SERVICE` | The service's name, as written in `Service('<name>', ...)`. Every call carries a proof signed by marcel-agent naming the member and that name. Required: marcel-agent does not start without it [empty] |
| `MARCEL_COMPACTION_TOKEN_THRESHOLD` | Size at which old history is summarised [150000] |
| `MARCEL_MAX_USD_PER_TURN` | Stops one runaway message: the most, in US dollars, that one message may cost in model calls, at the model library's prices. Each call costs what its input, cached input and output cost, so a long conversation whose history is read from the prompt cache costs about a tenth of what it would unread. At it, Marcel finishes the step it is in, keeps what it did, and asks the member whether to go on; a yes gives the same amount again. A member without a daily limit may say yes three times per message. Not the daily limit, which is per member and per day, and which a yes never gets past. Must be more than 0, or Marcel does not start [5] |
| `MARCEL_MAX_USD_PER_JOB` | The same for one run of a job. A job that reaches it stops, and its message in the conversation says so. What a job spends also counts in the daily limit of the member who asked for it. Must be more than 0, or Marcel does not start [0.50] |
| `MARCEL_MAX_USD_PER_TASK` | The most, in US dollars, that one task in the browser may cost before Marcel asks the member whether to go on. A yes gives the same amount again. It counts in the member's daily limit, not in the limit of the message that asked for it. A task in a job is held to the job's limit. Must be more than 0, or Marcel does not start [5] |
| `MARCEL_MAX_SECONDS_PER_TASK` | The same in time. The message's own time stands still while the task runs, and the task's while the member is asked something [`1200`] |

`MARCEL_CONNECTIONS` is no longer read: marcel-agent has one connection service. A settings file
that still has it stops the start with one sentence saying what to change. Remove the line and start again.

Marcel checks every model in `MARCEL_MODEL`, `MARCEL_FALLBACK_MODEL`, `MARCEL_SIDE_CHAT_MODEL`,
`MARCEL_JOB_MODEL` and `MARCEL_HELPER_MODEL` when it starts. If the provider's key is missing, Marcel does not start and the log names the key, for
example `OPENAI_API_KEY is empty, and MARCEL_MODEL ('openai:gpt-6.1-sol') needs it`. Every such model must
also be in the model library's price list. If one is missing, Marcel does not start and the log names
the setting, because the daily dollar limits would count that model's replies as free. Updating
marcel-agent also updates the list.

## A service built with the kit

A family's own connection service is built with the kit in `src/kit` (see its README). To try
it with the kit's example service:

1. Start marcel-agent once, so it makes its signing key (`caller-key.pem` in the data folder,
   readable by the service user only; the nightly backup copies it). Its public half is
   published at `http://127.0.0.1:7420/.well-known/jwks.json`.
2. Give that public key set to the service and start it:

   ```sh
   cd src/kit
   export MARCEL_KIT_AGENT_KEYS="$(curl -s http://127.0.0.1:7420/.well-known/jwks.json)"
   make run-example               # http://127.0.0.1:7430/mcp
   ```

3. Point marcel-agent at it by address and name, and start it again:
   `MARCEL_CONNECTIONS_URL=http://127.0.0.1:7430/mcp MARCEL_CONNECTIONS_SERVICE=example-family`.

marcel-agent signs a proof for every call with the member, their role and the service's name. The proof
is valid for one minute, and the service rejects calls without one (or without a personal token, if
you set those up). When a tool changes something, its question and button are sent to the app with
the approval request. Connectors meant for the owner are only offered to the owner.

### What the AI sees of a kit service

marcel-agent reads the service's connectors and tools from `/mcp` when it starts and keeps a copy in
memory. In this part of the code a connector is called a group.

At the start of a conversation the AI sees one line for each group the member may use, written as
`<service>/<group>: <description>` and in the service's own order. It also gets the one tool that is
marked to start loaded (`media_search` in the example). The list stays the same between messages, which
keeps Claude's prompt cache valid. With more than 15 groups the lines only show names, and the AI gets
a `find_groups` tool.

To use a group, the AI loads it with the model library's `load_capability` tool, and from then on it
has that group's tools. Loading also checks the tools at the group's own address, `/mcp/<group>`. If
they have changed, marcel-agent reads them again and offers the new ones from the next message. Tool
calls go to the group's own address as well.

Marcel keeps answering when a service is down. A service that takes more than five seconds to open a
session, or opens it and then takes more than five seconds to list its tools, counts as down too, so a
message can take that much longer while one hangs. So does one that answers with an error when asked for
its tools. A tool call itself may take longer.

If a kit service was already down when marcel-agent started, the AI sees the line "Not answering right
now" for it, and marcel-agent tries again at every message. If the AI loads a group or calls a tool while the service is down, it is told that the service
is not answering, that nothing was done, and to try again later.

## Where the code is

```
src/agent/
  marcel_agent/    the product
    api.py           the endpoints the app uses
    turns.py         keeps a turn going when the app's connection drops, and keeps the latest one
    cut_off.py       tells the member of a reply that a restart cut off
    history.py       the conversation so far, in the form the app is handed it
    family.py        members, roles, limits, app tokens, pairing a phone; keeps family.json
    members.py       the owner's command for adding a member
    agent.py         the one agent
    connections.py   all code for connection services: reads what a kit service declares and offers its groups to the AI
    proofs.py        the signed proof that tells a kit service who is calling, and the key it is signed with
    errors.py        a failed turn in plain words; a question in its tool's own words; a built-in tool's
                     result left out when its call started in an earlier reply
    files.py         each member's own folder, and Marcel's file tools on it
    main.py          puts the pieces together
    backup.py        copies the data folder, signing key and members' files included, into a dated folder; run nightly
    config.py        settings
  factory/         tools that guard quality (CRAP score, mutation gate, planting bugs in changed files), land branches and run the test Marcel;
                   not part of the product
  tests/
    acceptance/      what Marcel must do, seen from the phone. Owned by the project owner.
    pair/            marcel-agent beside the kit's example service, started as its own program
    unit/            everything else
    support/         the scripted stand-in model and the app driver used by tests
```

## Changing the code

- Write the failing test first. Run one file with
  `cd src/agent && uv run pytest tests/unit/test_family.py -q`.
- Add a library with `cd src/agent && uv add <name>`. Don't edit `pyproject.toml` by hand.
- Before you finish, `make check` must pass. Committing starts no check by itself; the Stop hook
  of Claude Code runs the gate of each part you changed, and `make land` checks again before
  anything goes to `next`. Main moves only by `make promote`, after `make prove`.
- The model library changes often, so its two packages are pinned to exact versions. Upgrade both
  together and run `make check-all` afterwards. The tests open a conversation and a memory note that
  were saved with an older version (`tests/support/kept/`). They fail if an upgrade can no longer read
  data that families already have. Don't regenerate those files to make the tests pass, because you
  can't regenerate a family's own data either.
