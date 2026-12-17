# Running on a home server

One home server is one family. The family's technical member installs Marcel once; everyone
else only needs the app and the server's address. This page covers `marcel-agent`, the AI
service, and how it reaches the family's connection service.

## Start it

Marcel does not start with nobody in the family, so the order is: build, add yourself, start.

```sh
install -m 600 /dev/null .env.local   # this server's own settings; git keeps the file out
$EDITOR .env.local                    # ANTHROPIC_API_KEY and MARCEL_PUBLIC_URL; see "Settings" below
mkdir -p -m 700 ~/.marcel ~/marcel-backups   # Marcel's data and its nightly copies; see "The data folder"
docker compose build
docker compose run --rm marcel-agent /app/.venv/bin/python -m marcel_agent.members add "Ann"
docker compose up -d
docker compose ps            # marcel-agent should say "healthy"
```

## Settings

Two files beside `docker-compose.yml` hold marcel-agent's settings:

| File | In git | What it holds |
|---|---|---|
| `.env` | Yes | Every setting, with the value that works out of the box. Secrets are empty |
| `.env.local` | No | This server's own values and every secret. A line here wins over the same line in `.env` |

Copy a line from `.env` into `.env.local` and change it there; never change `.env` itself. Every
line starts with `export`, so both files also work in a shell. A server needs at least:

```sh
export ANTHROPIC_API_KEY=sk-ant-...
export MARCEL_PUBLIC_URL=https://marcel.example.org
```

After a change, run `docker compose up -d marcel-agent`: the running container only sees new
values after that. marcel-agent does not start without the key of its model's provider
(`ANTHROPIC_API_KEY` for Claude, `OPENAI_API_KEY` for OpenAI, and so on), and says so in one
line of its log. To use another provider, set `MARCEL_MODEL` to one of its models, put its key in
`.env.local`, and set `MARCEL_FALLBACK_MODEL` to `none` or to a model of that provider; see
[Settings](getting-started.md#settings).

**Installed before the settings moved to these two files?** Your own settings are in `.env`,
which is now part of the repository, so `git pull` stops with "untracked working tree files
would be overwritten". Rename yours first, then pull:

```sh
mv .env .env.local && chmod 600 .env.local
git pull
docker compose up -d marcel-agent
```

`MARCEL_DATA_FOLDER` and `MARCEL_BACKUP_FOLDER` have no effect in `.env.local`: Docker Compose
needs them before it reads that file. To use other folders than `~/.marcel` and
`~/marcel-backups`, set them in the shell that runs `docker compose`.

## Adding a family member

```sh
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members add "Ben"
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members add "Dee" --role parent --daily-budget 3.50
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members add "Cas" --assistant-name Juno --tone playful
```

- The command asks for that member's token for the connection service. What you type stays hidden.
- It prints a **pairing link**. Give it to the member: they open the Marcel app and scan or
  paste it. The link works once, and for 24 hours.
- The first member added is the owner. After that a new member is a plain member unless you
  say `--role parent` or `--role owner`.
- `--daily-budget` is what they may spend per day, in US dollars. Leave it out for no limit.
- Each member has their own assistant with its own name. `--assistant-name` sets it: 1 to 30
  characters, on one line, without `<` or `>`. Leave it out and it is called Marcel.
- `--tone` is how their assistant speaks to them: `plain` (clear and to the point, the
  default), `warm` (kind and encouraging) or `playful` (light, with a touch of humour).
- No restart is needed; the running backend knows the new member at once.
- `MARCEL_PUBLIC_URL` in `.env.local` must hold the address phones reach Marcel at, starting with
  `https://`, for example `https://marcel.example.org`. The link is built from it. After you
  put it in `.env.local` on a Marcel that is already running, run `docker compose up -d` once: the
  running container only sees the new value after that.

## Side chats and their model

Behind the conversation, each member can open side chats for a quick question on the side
(ADR-017). They are kept until the member deletes them, stored with the conversations in the
data folder, and they count against the same daily limit as the conversation.

Side chats can use a lighter, cheaper model than the conversation. Set it in `.env.local` and run
`docker compose up -d`:

```sh
MARCEL_SIDE_CHAT_MODEL=anthropic:claude-sonnet-5-5
```

Leave it out, or empty, and side chats use the same model as the conversation (`MARCEL_MODEL`).

## A lost phone, a link that ran out, someone leaving

```sh
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members list
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members relink ben
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members change ben --role parent --daily-budget 4.50
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members change ben --assistant-name Juno --tone warm
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members remove ben
```

- `list` shows every member: id, name, role, daily limit, whether their phone is paired, and
  their assistant's name and tone.
- `relink` cuts that member's phone off at once and prints a new pairing link. Use it for a
  lost or replaced phone, and for a link that ran out before it was used.
- `change` sets a member's role (`--role`), daily limit (`--daily-budget`), or takes the limit
  away (`--no-daily-limit`), and renames their assistant (`--assistant-name`) or changes its
  tone (`--tone`). What is not given stays as it was. The only owner cannot stop being one.
  A new name reaches the assistant with the member's next message, and the app shows it the
  next time it loads the conversation.
- `remove` takes the member out of the family; their phone is let in no longer. Their
  conversation and what Marcel remembers about them stay on the server. The only owner
  cannot be removed.

- **Service and container name:** `marcel-agent`
- **Port:** 7420, bound to the server itself only (`127.0.0.1`). Put your tunnel or reverse
  proxy in front of it; do not open the port to the internet directly.
- **Health check:** `GET /health` answers `{"status":"ok"}`.
- **Without an app token** only two addresses answer: `/health`, and `/pair`, which needs a
  pairing code that has not been used.

## The data folder

Everything Marcel keeps is in one folder on the server: `~/.marcel`, in the home folder of the
user who runs Marcel (`MARCEL_DATA_FOLDER` in `.env`; inside the container it is `/data`).

- **It is a plain folder.** Look in it with `ls`, read a member's notes with any editor, copy it
  like any other folder. Change a file only while marcel-agent is stopped
  (`docker compose stop marcel-agent`): Marcel does not expect files to change under it.
- **Create it yourself, before the first start:** `mkdir -p -m 700 ~/.marcel`. Docker does not
  create it: a folder Docker makes belongs to root, and Marcel could not write to it. Without the
  folder, `docker compose up` stops with "bind source path does not exist".
- **Marcel writes as user id 1000**, the first user on most Linux servers. If that is you, every
  file in it is yours. If not, give the folder to user 1000: `sudo chown 1000 ~/.marcel`.
- **Treat it as a secret.** It holds every conversation, `family.json` holds each member's
  gateway token, and the key files are here. Keep the folder open to you only (mode 700).

What is in it:

| File | What |
|---|---|
| `family.json` | Members, roles, daily limits, each member's assistant name, tone and avatar. Written by the add-member command, by pairing, and when a member changes their own assistant (`PATCH /assistant`; the app has no screen for it yet) |
| `family.json.lock` | Empty. Keeps two changes to the family file from happening at the same moment |
| `conversations.sqlite.split` | Every member's conversation and side chats as they were kept before 2026-12-15, in one database for all members, `conversations.sqlite`. At the first start after the update each member's part is moved into their own database (below), checked to be whole, and this file is renamed, so the move is done once. Not used after that, and not in the nightly backup. Delete it once the members' conversations are there in the app |
| `spending.sqlite` | What each member spent today, against their daily limit, so a restart does not reset it. A count is dropped when its day is over |
| `memory.sqlite.copied` | Each member's notes as they were kept before 2026-12-15, in `memory.sqlite`. At the first start after the update its notes are copied into each member's `memory/` folder and the file is renamed, so the copy is done once and a note forgotten later does not come back. Not used after that, and not in the nightly backup (it takes `*.sqlite`). It also still holds notes members later asked Marcel to forget: delete it once you have checked the members' `memory/` folders |
| `push.json` | Where Apple reaches each member's phone, for notifications, with the phone it came from |
| `apple-push-key.p8` | Only if you set up notifications (below): the key Apple's push service checks |
| `members/<member id>/` | Each member's own files, in three folders: `inbox/` (what arrived from outside; Marcel can read it but not change it), `work/` and `outputs/` (Marcel reads and writes here), and `memory/`: Marcel's notes about the member as plain Markdown, with `MEMORY.md` as the main page. Marcel's memory tools are the only ones that change `memory/`; its file tools cannot reach it. A tool result of 10,000 characters or more (a long web page, a big search) is kept in `.pydantic-ai-harness/tool-output/` there, so Marcel reads it in parts instead of sending it whole with every message; Marcel can read it but not change it, and the nightly backup removes the ones older than a week. Made the first time the member talks to Marcel, and opened by the service user only (mode 700). Marcel can never reach another member's folder |
| `members/<member id>/conversation.sqlite` | The member's conversation and side chats, in full, in a database of their own. Only marcel-agent reads and writes it; Marcel's file tools cannot reach it. A copy for the member to read is planned (DATA-4) |
| `members/<member id>/jobs.json` | The jobs a member asked Marcel for ("remind me every Monday at 8"): what to do, when, and whether it repeats, and what a job did until it is in the member's conversation. Changed only by Marcel's job tools and the job runs. marcel-agent looks every minute for a job whose time has come. After a backup is put back, a job more than 3 hours late is noted as missed rather than run |

marcel-agent will not start without `family.json`; adding the first member creates it. It also
will not start on a `family.json` it cannot read, and its log says what is wrong and where, for
example `family.json, member 2 ('ben'): 'name' is missing`. Marcel writes the file itself; change a member with the command rather than by hand.

### Moving from the Docker volume

An install from before 15 December 2026 keeps its data in the Docker volume `marcel-data`. After
`git pull`, marcel-agent looks in `~/.marcel` instead, so copy the data across once, with
marcel-agent stopped so nothing changes during the copy:

```sh
docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.backup   # a copy first
docker compose stop marcel-agent
mkdir -p -m 700 ~/.marcel                       # if you are not user 1000: sudo chown 1000 ~/.marcel
docker run --rm --user 1000:1000 -v marcel-data:/from:ro -v ~/.marcel:/to \
  marcel-marcel-agent cp -a /from/. /to/
chmod 700 ~/.marcel
git pull
docker compose up -d --build marcel-agent
```

The volume is left as it was, so going back is `git checkout` of the earlier commit and
`docker compose up -d marcel-agent`. Once Marcel runs from the folder and the members'
conversations are there, remove the volume: `docker volume rm marcel-data`.

## Backups

One command copies everything in the data folder into a folder named after the day:

```sh
docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.backup
# Backed up to /backup/2026-12-12, files: 3   (plus one for each file in the members' folders)
```

- **Where the copies go:** the folder `marcel-backups` in your home folder on the server (set
  `MARCEL_BACKUP_FOLDER` in your shell when you run `docker compose` for another place; Docker
  Compose needs it before it reads `.env.local`). It is a folder of its own, apart from the
  data folder, so a mistake with one does not take the other.
- **Create that folder yourself, before starting Marcel:** `mkdir -p -m 700 ~/marcel-backups`.
  If Docker has to create it, it belongs to root and the backup fails with "permission
  denied". It must be writable by user id 1000, which is the first user on most Linux servers.
- **What a copy is:** every database (a file ending in `.sqlite`), wherever it is in the
  folder, each member's conversation included, copied whole even while Marcel is answering and
  checked for damage, plus `family.json` and every member's folder of files (`members/`). A link
  inside a member's folder is copied as a link, never followed. A file in a member's folder that
  ends in `.sqlite` but is not a database fails the backup, and the error names it.
- **Before copying, it removes old long tool results:** files in a member's
  `.pydantic-ai-harness/tool-output/` kept longer than a week, and the folders that leaves empty. Nothing else is removed.
- **When something is wrong the command fails,** and the earlier copies stay as they were. A
  day's folder only appears once every file in it is good.
- **How many are kept:** the newest 14 days (`MARCEL_BACKUPS_TO_KEEP`). Running it twice on one
  day replaces that day's copy. Folders it did not make are left alone.
- **Treat the folder as a secret.** `family.json` holds each member's gateway token. What
  keeps other users of the server out is that the folder, and each day's folder in it, can be
  opened by you only (mode 700). Keep it that way.
- **The copies are on the same disk as the data.** They protect against a mistake or a bad
  update, not against a dead disk. Copy the folder to another machine yourself for that.

### Every night

Two small files in `~/.config/systemd/user/` run it at 03:40, by the server's own clock.
Change the folder in the first one to where your checkout is. Your user must be allowed to
run `docker` without `sudo` (on most servers: be in the `docker` group).

`marcel-agent-backup.service`:

```ini
[Unit]
Description=Copy Marcel's data into the backups folder

[Service]
Type=oneshot
WorkingDirectory=%h/projects/marcel
ExecStart=/usr/bin/docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.backup
```

`marcel-agent-backup.timer`:

```ini
[Unit]
Description=Back up Marcel every night

[Timer]
OnCalendar=*-*-* 03:40:00
Persistent=true

[Install]
WantedBy=timers.target
```

```sh
systemctl --user daemon-reload
systemctl --user enable --now marcel-agent-backup.timer
loginctl enable-linger "$USER"     # so it also runs when you are not logged in
systemctl --user start marcel-agent-backup.service && systemctl --user status marcel-agent-backup.service
```

Nobody is told when a night's backup fails; look at
`systemctl --user status marcel-agent-backup.service` now and then. Between runs it says
"inactive (dead)" with `status=0/SUCCESS`. That is the good state.

### Putting a copy back

This replaces what Marcel has now with the copy of one day.

```sh
docker compose stop marcel-agent
docker compose run --rm --no-deps -u root marcel-agent sh -c \
  'test -d /backup/2026-12-12 && rm -rf /data/members /data/*.sqlite-wal /data/*.sqlite-shm && cp -a /backup/2026-12-12/. /data/ && chown -R marcel:marcel /data'
docker compose start marcel-agent
```

A copy from before 15 December 2026 holds `conversations.sqlite`, all members' conversations in
one database. Marcel splits it into each member's own at the next start, but not while
`conversations.sqlite.split` from the earlier split is still in the data folder: it stops and
says so, rather than write over that file. Move the file somewhere else first.

## The connection service

Marcel reaches every outside service through a connection service. Each member's own token
for it goes in `family.json`.

`docker compose up` starts marcel-agent only. The connection service runs on its own, and
marcel-agent reaches it at `MARCEL_CONNECTIONS_URL`. By default that is port 7430 on the
server, which on the owner's server is the older Harry. To start or update only the agent:
`docker compose up -d --build marcel-agent`.

### A service built with the connection kit

A family can run its own connection service, built with the kit in `src/kit`. How to make one
and run it here: [Make your family's connection service](make-your-family-service.md).
Point marcel-agent at it with two settings in `.env.local`:

| Setting | What it holds |
|---|---|
| `MARCEL_CONNECTIONS_URL` | The service's MCP address, for example `http://family-kit:7430/mcp` |
| `MARCEL_CONNECTIONS_SERVICE` | The service's name, as written in `Service('<name>', ...)` |

The app's connection screens go through marcel-agent. It passes three requests on to the
service, for the member whose phone asks, with a signed note naming them:

| The app asks | What it does |
|---|---|
| `GET /connections` | Lists the member's connections, with the state of each |
| `POST /connections/<id>/sign-in` | Signs the member in, with the values they typed |
| `POST /connections/<id>/switch-off` | Switches the connection off for them, and can forget what they gave |

- marcel-agent sends them to the same host and port as the service's MCP address, at
  `/connections`. The service must serve both from there; the kit does.
- The service's answers reach the app unchanged. If the service does not answer within 20
  seconds, the app is told so in one sentence (status 503).
- With several kit services (next section), the app gets one list of all their connections,
  and a sign-in or switch-off goes to the service the connection belongs to.
- Without a kit service, the app shows no connections.
- The AI never sees any of it.

**The sign-ins are kept by the family's service, not by marcel-agent.** Its settings
`MARCEL_KIT_SECRET_KEY` (the family's key the sign-ins are encrypted with) and `MARCEL_KIT_DATA`
(the folder they are kept in) go in that service's own environment. marcel-agent never holds
them and never needs them. Keep a copy of the key: without it every member signs in again.

### Two connection services side by side

marcel-agent can use more than one connection service at once. This is for a move from one to
another, such as from the older Harry (reached with each member's own connections token) to a
Harry built with the connection kit: while the new one has weather, news and calendar, and the
old one still has reMarkable, Slack and the morning page, Marcel uses both.

Keep the old service where it is, and add the new one in `MARCEL_CONNECTIONS` in `.env.local`:

```bash
# The older Harry, as before: no name, so each member's own connections token goes with each call.
export MARCEL_CONNECTIONS_URL=http://host.docker.internal:7430/mcp
export MARCEL_CONNECTIONS_SERVICE=
# The new Harry, built with the kit: its MCP address, and its name as in Service('harry', ...).
export MARCEL_CONNECTIONS='[{"url": "http://host.docker.internal:7440/mcp", "service": "harry"}]'
```

Use the new Harry's real address and name. Keep the single quotes around the list. The new Harry
also needs marcel-agent's public key, as in [Make your family's connection service](make-your-family-service.md).
Then restart the agent: `docker compose up -d marcel-agent`.

- **Order.** The service in the two older settings comes first, then those in
  `MARCEL_CONNECTIONS`, in their order. Each entry is `{"url": ..., "service": ...}`; leave
  `"service"` out (or empty) for a service reached with each member's own token. At most one such
  service can be used.
- **Refused at the start**, with one sentence in the log saying why: a list that is not written
  as above, an address that does not start with `http://` or `https://`, the same address twice,
  two kit services with the same name, or two services without a name.
- **Two tools with the same name.** Both Harrys may have a tool by the same name, such as the
  weather. Only one is offered: a kit service's wins over the older kind, and between two kit
  services the one listed first wins. The log says once which one was left out. So as each
  connection moves to the new Harry, Marcel uses the new one for it without any change here.
- **One service down.** Marcel still answers, with the tools of the services that are up, and
  says plainly which one is not answering.
- **The app's connections.** The list holds the connections of every kit service, each saying
  which service it belongs to. If one kit service does not answer, the app still gets the
  others'. The older Harry has no connection screens, so it adds nothing to the list.

When the move is done, point the two older settings at the new Harry
(`MARCEL_CONNECTIONS_URL` its address, `MARCEL_CONNECTIONS_SERVICE=harry`) and remove
`MARCEL_CONNECTIONS`.

## Updating

```sh
git pull
docker compose up -d --build
```

Conversations and memory are in the data folder and are not touched by an update. Run the
backup command first anyway.

If your install is from before 15 December 2026, its data is still in the Docker volume: follow
[Moving from the Docker volume](#moving-from-the-docker-volume) instead of the two lines above,
once.

If your install is from before backups existed (12 December 2026), run
`mkdir -p -m 700 ~/marcel-backups` before this update, then set up the nightly timer above.

## What it costs

Each model answer leaves one line in marcel-agent's log with its tokens, never the conversation.
This prints them per member and day, in UTC: answers, tokens by how they are billed, how often the
cache had gone cold, the pauses longer than five minutes, the largest prompt, and the dollars:

```sh
docker compose logs --timestamps --no-log-prefix marcel-agent \
  | docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.costs
```

Docker keeps the log until the container is made again (an update recreates it), so run it before
updating if you want the days so far.

## Notifications

When Marcel finishes a reply the app did not show, the member's phone shows a notification:
the assistant's name and "Answered your message.", never the reply itself (what is in a
notification passes through Apple). A reply that stopped to wait for the phone (its location or
calendar) or for the member's yes says "Open Marcel to go on." instead. A job the member asked for
says "Did something you asked for.", "Something you asked for needs you." or "Something you asked
for could not be done." Nothing is shown while the app is open. The app tells marcel-agent when it
has shown a reply to its end; a reply it has not confirmed within 10 seconds of its end is
announced, so a phone that lost its signal or was switched off mid-reply still hears of it. An app
from before 16 December 2026 never confirms, so every reply is announced; while it is open the
notification is not shown. Each phone gives its
address when the app starts; marcel-agent keeps it in `push.json`. A phone cut off with
`members relink` is told nothing any more.

This needs the paid Apple developer membership and a key from it, made once:

1. At developer.apple.com, under Certificates, Identifiers & Profiles, then Keys, add a key with
   "Apple Push Notifications service (APNs)" ticked. Download it: a file named
   `AuthKey_<key id>.p8`. Apple lets you download it once only; keep a copy somewhere safe. If you
   copy it onto the server, close it to other users there (`chmod 600 AuthKey_<key id>.p8`); the
   repository ignores `*.p8` files, so it is never committed by accident.
2. Put a copy in the data folder as `apple-push-key.p8`, readable by you only:

   ```sh
   install -m 600 AuthKey_<key id>.p8 ~/.marcel/apple-push-key.p8
   ```

3. In `.env.local`, set `MARCEL_PUSH_KEY_ID` (the 10 characters in the file name) and
   `MARCEL_PUSH_TEAM_ID` (your team's id, top right of the developer site), then
   `docker compose up -d marcel-agent`.

Without the key or either id, nothing is sent and everything else works as before. The key is in
the data folder, so the nightly backup keeps a copy of it.

## What is not there yet

- The backups stay on the server's own disk, and nobody is told when one fails.
- After a reboot the missed backup runs at once, possibly before Marcel is up. That run then
  fails and the next one is the following night.
