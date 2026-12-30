# Running on a home server

Each family runs its own Marcel on its own server. One person installs it, and the others only need
the app and a pairing link. This page covers `marcel-agent`, the AI service, and how it connects to
the family's connection service.

## Start it

Marcel needs at least one family member before it can start, so add yourself after building it and
before starting it.

```sh
install -m 600 /dev/null .env.local   # this server's own settings; git keeps the file out
$EDITOR .env.local                    # ANTHROPIC_API_KEY and MARCEL_PUBLIC_URL; see "Settings" below
mkdir -p -m 700 ~/.marcel ~/marcel-backups   # Marcel's data and its nightly copies; see "The data folder"
docker compose build --build-arg MARCEL_COMMIT=$(git rev-parse --short=8 HEAD) marcel-agent
docker compose run --rm marcel-agent /app/.venv/bin/python -m marcel_agent.members add "Ann"
docker compose up -d
docker compose ps            # marcel-agent should say "healthy"
```

## Settings

marcel-agent's settings are in two files next to `docker-compose.yml`:

| File | In git | Contents |
|---|---|---|
| `.env` | Yes | Every setting with its default value. Secrets are empty |
| `.env.local` | No | The values and secrets for this server. These override `.env` |

To change a setting, copy its line from `.env` to `.env.local` and edit it there. Leave `.env` as it
is. Every line starts with `export`, so you can also load both files in a shell. A server needs at
least:

```sh
export ANTHROPIC_API_KEY=sk-ant-...
export MARCEL_PUBLIC_URL=https://marcel.example.org
```

Run `docker compose up -d marcel-agent` after a change, because a running container keeps its old
values. If the key of its model's provider is missing (`ANTHROPIC_API_KEY` for Claude,
`OPENAI_API_KEY` for OpenAI, and so on), marcel-agent does not start and its log says why. To use
another provider, set `MARCEL_MODEL` to one of its models, put its key in `.env.local`, and set
`MARCEL_FALLBACK_MODEL` to `none` or to a model of that provider; see
[Settings](getting-started.md#settings).

If you installed Marcel before the settings were split into two files, your own settings are in
`.env`. That file is now part of the repository, so `git pull` stops with "untracked working tree
files would be overwritten". Rename yours before you pull:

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

- The command asks for that member's token for the connection service and hides what you type.
- It then prints a pairing link, and under it the same link as a QR code. The member scans the code
  with the Marcel app (Welcome, "Scan the code") or pastes the link. The link can be used once and
  expires after 24 hours. Anyone who sees the code can use it, so treat a photo of it like the link.
- The code is left out when the terminal is too narrow for it or cannot show it, and when the output
  goes to a file or another program. The link is always printed.
- The first member you add is the owner. Later members have the role `member` unless you pass
  `--role parent` or `--role owner`.
- `--daily-budget` is what they may spend per day, in US dollars. Leave it out for no limit.
- `--assistant-name` sets the name of the member's assistant: 1 to 30 characters, on one line, without
  `<` or `>`. The default is Marcel.
- `--tone` is how their assistant speaks to them: `plain` (clear and to the point, the
  default), `warm` (kind and encouraging) or `playful` (light, with a touch of humour).
- `--web off` keeps Marcel from using the web for that member (see [The web](#the-web)).
- You don't need to restart marcel-agent.
- `MARCEL_PUBLIC_URL` in `.env.local` must hold the address phones reach Marcel at, starting with
  `https://`, for example `https://marcel.example.org`, because the pairing link is built from it. If
  you add it while Marcel is running, run `docker compose up -d` before you add a member.
- `MARCEL_GET_THE_APP` in `.env.local` is the one line the pairing page shows under "Open the Marcel app and paste
  this link", on how to get the app, for example "Get Marcel from TestFlight: https://…". Empty: no line.

## The web

When the model is Claude at Anthropic, Marcel can search the web and read a page or PDF. Anthropic does the
searching and fetches the pages: nothing on your home network is reached, and your server opens no page itself.
Each use is a short call of its own to the conversation's model. That call sees the question Marcel asks, and none
of the member's notes, files or conversation.

- **On for everyone** unless you switch it off for a member, for example a child:

  ```sh
  docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members change cas --web off
  ```

  `--web on` puts it back. It holds from their next message. `list` shows who has the web off.
- **Asking first.** After one search or page, every further one in the same message asks the member first, and so does
  writing a note. The same goes after Marcel has read a mail or anything else from outside.
- **Links.** Marcel reads only a link the member typed themselves, or one a search found. For a link in a mail, the
  member pastes it. A job reads only what a search found.
- **Limits.** One message uses the web at most 5 times. One use makes at most 3 searches or reads one page, of which
  about 25,000 tokens are read. Anthropic does not hold a PDF to that size.
- **Cost.** $10 per 1,000 searches, and the text at the model's normal price. Both count in the limit of one message
  and in the member's daily limit.

## The browser

If your family's connection service has the kit's browser (see
[A browser for web pages](make-your-family-service.md#a-browser-for-web-pages)), Marcel can also click around on
public web pages: follow links, use a site's filters, fill in a form. A helper does it: a second, short conversation
that knows the goal and nothing else of the member. Marcel's own conversation gets the answer and the addresses of the
pages, not the pages. It works with any provider's model.

- **It does not sign in**, and never fills in a password. Every task begins with an empty browser, and nothing of it
  is kept.
- **It cannot reach your home.** Addresses on the home network, and your home's own public address, are refused.
- **Nothing is sent without a yes.** Everything the browser says passes one gate on your server, which holds back
  whatever is more than reading a page. When a click sends something, the card shows the site, the address and the
  content, read by code. A yes lets just that through, once. If the page then sends something else, Marcel asks again,
  and after a second time the member does it on their phone.
- **What a page sends by itself, or to another site, is refused** without a question. So a part of some pages can stay
  empty.
- **It does not order or pay.** Where a page shows an amount of money or a way to pay, sending is refused and nobody is
  asked: the member does it on their phone. This also stops harmless things on such pages, such as a newsletter in a
  shop. Code does not recognise every order, so each question says "This may be an order".
- **What a yes does not cover:** a plain link or address, which only asks for a page. A badly built site can do
  something on one, and an address can carry the words of the goal.
- **The gate reads all that the browser sends**, also on secure pages, because it could hold nothing back otherwise. It
  writes down no content, no cookies, and of an address only the name of the site.
- **The limit of one task** is $5 or 20 minutes, whichever comes first. Then Marcel says how far it is and asks
  whether to go on. A yes gives the same again. While it waits for an answer, the page stays open for half an hour.
- **Cost.** Every step counts in the member's daily limit, which is checked before each step.
- **A job** never asks. Its task stops at the job's own limit and says what it found.
- `--web off` takes the browser away from that member too.

To change the limits or the model, set them in `.env.local` and run `docker compose up -d`:

```sh
MARCEL_MAX_USD_PER_TASK=2
MARCEL_MAX_SECONDS_PER_TASK=600
MARCEL_HELPER_MODEL=anthropic:claude-sonnet-5-5
```

## Side chats and their model

marcel-agent supports side chats, separate from the main conversation, for quick questions (ADR-017).
The app has no screen for them yet. They are stored with the conversations until the member deletes
them, and they count towards the same daily limit.

Side chats can use a lighter, cheaper model than the conversation. Set it in `.env.local` and run
`docker compose up -d`:

```sh
MARCEL_SIDE_CHAT_MODEL=anthropic:claude-sonnet-5-5
```

Leave it out, or empty, and side chats use the same model as the conversation (`MARCEL_MODEL`).

## Jobs, their model and their limit

A job is something a member asked Marcel to do later or on a schedule. Jobs run on a cheaper model than
the conversation, Claude Sonnet, and one run may cost at most $0.50 in model calls. A job that reaches
that limit stops, and its message in the conversation says so. What a job spends also counts in the
daily limit of the member who asked for it.

To change either, set it in `.env.local` and run `docker compose up -d`:

```sh
MARCEL_JOB_MODEL=anthropic:claude-opus-5-5
MARCEL_MAX_USD_PER_JOB=1
```

If `MARCEL_MODEL` is not a Claude model and `MARCEL_JOB_MODEL` is empty, jobs use `MARCEL_MODEL`.

## Changing or removing a member

```sh
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members list
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members another-phone ben
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members relink ben
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members relink ben --phone 2
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members change ben --role parent --daily-budget 4.50
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members change ben --assistant-name Juno --tone warm
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members remove ben
```

- `list` shows every member: id, name, role, daily limit, the numbers of their paired phones, and
  their assistant's name and tone.
- A member can use Marcel on several phones or iPads at the same time. `another-phone` prints a pairing link
  for one more; the phones already paired stay so. Each phone gets the next number: 1, 2, 3.
- `relink` disconnects every phone of that member immediately and prints a new pairing link, also as a
  QR code to scan. Use it when a phone is lost or replaced, or when a link expired before it was used. With
  `--phone 2` only that phone is disconnected and their other phones stay paired; `list` shows the numbers.
- `change` sets a member's role (`--role`), daily limit (`--daily-budget`), use of the web (`--web`), or takes the limit
  away (`--no-daily-limit`), and renames their assistant (`--assistant-name`) or changes its
  tone (`--tone`). Options you leave out keep their value. You cannot change the role of the only owner.
  A new name reaches the assistant with the member's next message, and the app shows it the
  next time it loads the conversation.
- `remove` takes the member out of the family and blocks their phone. Their conversation and Marcel's
  notes about them stay on the server, in `members/<member id>/`. The only owner cannot be removed.

### Adding someone with the name of a removed member

A member's id is made from their name, and what a removed member left is kept under their id. So
`add "Ben"` is refused while the folder of an earlier Ben is still there. Say which of the two it is:

```sh
# The same Ben comes back, and gets their own conversation, notes, files and jobs again.
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members add "Ben" --same-person
# Another Ben, who starts empty, under an id of their own.
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.members add "Ben" --id ben-2
```

- Use `--same-person` only for the person themselves: whoever pairs with that link can read
  everything the earlier member said to Marcel.
- If they had an id other than their name, give it too: `add "Dee" --id dee-2 --same-person`.
- Role, daily limit, and the assistant's name, tone and avatar are not kept after a removal. Give the
  first four again with `add`; the member picks the avatar in the app.

## Network access

The service and its container are both called `marcel-agent`. It listens on port 7420 on `127.0.0.1`,
so it can only be reached from the server itself. Put your tunnel or reverse proxy in front of it
and don't open the port to the internet directly.

Four addresses answer without an app token. `GET /health` needs nothing and returns
`{"status":"ok"}`. `GET /pair` needs nothing and shows anyone the same plain page, which says to paste
the pairing link in the app. `POST /pair` needs an unused pairing code that has not expired, and
returns an app token. `GET /.well-known/jwks.json` needs nothing and returns the public key that
connection services check Marcel's proofs with. Every other address needs an app token.

## The data folder

Everything Marcel keeps is in one folder on the server: `~/.marcel`, in the home folder of the
user who runs Marcel (`MARCEL_DATA_FOLDER` in `.env`; inside the container it is `/data`).

Create the folder before the first start with `mkdir -p -m 700 ~/.marcel`. Docker does not create it,
because a folder made by Docker belongs to root and Marcel could not write to it. If the folder is
missing, `docker compose up` stops with "bind source path does not exist".

Marcel writes as user id 1000, the first user on most Linux servers. If your own id is different, give
the folder to user 1000 with `sudo chown 1000 ~/.marcel`.

You can open the files with ordinary tools, for example to read a member's notes in an editor. Stop
marcel-agent first if you want to change anything (`docker compose stop marcel-agent`).

Keep the folder readable by you only (mode 700). It contains every conversation, the key files, and
the signing key that proves to the connection service who is calling.

Contents:

| File | What |
|---|---|
| `family.json` | Members, roles, daily limits, who has the web off, each member's assistant name, tone and avatar. Written by the add-member command, by pairing, and when a member changes their own assistant (in the app's Settings, or `PATCH /assistant`) |
| `family.json.lock` | Empty. Keeps two changes to the family file from happening at the same moment |
| `conversations.sqlite.split` | Every member's conversation and side chats as they were kept before 2026-12-15, in one database for all members, `conversations.sqlite`. At the first start after the update each member's part is moved into their own database (below), checked to be whole, and this file is renamed, so the move is done once. Not used after that, and not in the nightly backup. Delete it once the members' conversations are there in the app |
| `spending.sqlite` | What each member spent today, against their daily limit, so a restart does not reset it. A count is dropped when its day is over |
| `memory.sqlite.copied` | Each member's notes as they were kept before 2026-12-15, in `memory.sqlite`. At the first start after the update its notes are copied into each member's `memory/` folder and the file is renamed, so the copy is done once and a note forgotten later does not come back. Not used after that, and not in the nightly backup (it takes `*.sqlite`). It also still holds notes members later asked Marcel to forget: delete it once you have checked the members' `memory/` folders |
| `push.json` | Where Apple reaches each member's phone, for notifications, with the phone it came from |
| `backups-told.json` | Which nightly backups the owner was last told had stopped working (see [Backups](#backups)), so a restart does not tell them again |
| `tasks-told.json` | Which background tasks of the connection services the owner was last told keep failing, which services have stopped answering and since when, and what still waits to be told, so a restart neither repeats nor loses it |
| `connections-kept.json` | The groups and tools the connection service offered when marcel-agent last read them. Used only when marcel-agent starts while the service is out of reach, so that Marcel can still say in words that a tool is not answering. Holds no sign-in and nothing a member said. Written again each time the service is read; may be removed |
| `family-jobs.json` | The jobs of the whole family, in the same form as a member's `jobs.json`, each with the owner who added it. Only an owner can have Marcel add, list or cancel one ("make this a job for the family"). It runs as the owner who added it, or as the family's first owner when that member no longer is one: it uses that owner's connections and daily limit, and what it did goes to their conversation and phone only. Made with the first such job, and in the nightly backup |
| `apple-push-key.p8` | Only if you set up notifications (below): the key Apple's push service checks |
| `members/<member id>/` | Each member's own files, in three folders: `inbox/` (what arrived from outside; Marcel can read it but not change it), `work/` and `outputs/` (Marcel reads and writes here), and `memory/`: Marcel's notes about the member as plain Markdown, with `MEMORY.md` as the main page. Marcel's memory tools are the only ones that change `memory/`; its file tools cannot reach it. A tool result of 10,000 characters or more (a long web page, a big search) is kept in `.pydantic-ai-harness/tool-output/` there, so Marcel reads it in parts instead of sending it whole with every message; Marcel can read it but not change it, and the nightly backup removes the ones older than a week. Made the first time the member talks to Marcel, and opened by the service user only (mode 700). Marcel can never reach another member's folder |
| `members/<member id>/conversation.sqlite` | The member's conversation and side chats, in full, in a database of their own. Only marcel-agent reads and writes it; Marcel's file tools cannot reach it. A copy for the member to read is planned (DATA-4) |
| `members/<member id>/jobs.json` | The jobs a member asked Marcel for ("remind me every Monday at 8"): what to do, when, and whether it repeats, and what a job did until it is in the member's conversation and their phone is told. Changed only by Marcel's job tools and the job runs. marcel-agent looks every minute for a job whose time has come. After a backup is put back, a job more than 3 hours late is noted as missed rather than run |
| `members/<member id>/.turns-begun` | Fingerprints (checksums) of the ids of the member's last 1000 or so messages and turns, about 65 kB at most. With it a request that arrives twice is not carried out twice, not even after a restart. It holds nothing anyone said. Do not remove it: a message that was answered is still known by the conversation, but one whose turn failed or was cut off only by this file. When it cannot be read or written (a full disk, no rights), the member's messages are refused until it can, and the log names the file. Damaged lines in it are passed over |
| `members/<member id>/.turns-running` | The id and start time of each reply Marcel is working on for the member, so that one a restart cuts off is told: a line in the conversation, and a notification if the app is not opened within half a minute of the start. For a side chat: the line in that side chat, and no notification. An entry goes when the reply ends, or when the member was told. For a side chat it also holds the words of the message being answered, which are put back in the side chat if the reply is cut off; of the conversation it holds nothing anyone said. When it cannot be written, the member's messages are refused until it can, and the log names the file |

Adding the first member creates `family.json`, and marcel-agent does not start without it. If the file
can't be read, marcel-agent does not start either, and the log says what is wrong and where, for
example `family.json, member 2 ('ben'): 'name' is missing`. Use the commands above to change a member
instead of editing the file.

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
docker compose build --build-arg MARCEL_COMMIT=$(git rev-parse --short=8 HEAD) marcel-agent
docker compose up -d marcel-agent
```

This does not change the volume. To go back, check out the earlier commit and run
`docker compose up -d marcel-agent`. When Marcel runs from the folder and you have checked that the
conversations are there, remove the volume with `docker volume rm marcel-data`.

## Backups

One command copies everything in the data folder into a folder named after the day:

```sh
docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.backup
# Backed up to /backup/2026-12-12, files: 3   (plus one for each file in the members' folders)
```

The copies go to `~/marcel-backups` on the server. Create that folder before you start Marcel with
`mkdir -p -m 700 ~/marcel-backups`. If Docker creates it, it belongs to root and the backup fails with
"permission denied". User id 1000 must be able to write to it. To use another folder, set
`MARCEL_BACKUP_FOLDER` in the shell where you run `docker compose`, because Docker Compose needs it
before it reads `.env.local`.

A backup contains every database in the data folder (files ending in `.sqlite`, including each
member's conversation), the `.json` files such as `family.json`, the key files and the members' files. Databases are copied
safely while Marcel is running and then checked for damage. Links in a member's folder are copied as
links. If a member's folder contains a `.sqlite` file that is not a database, the backup fails and the
error names the file.

Before copying, the command deletes long tool results older than a week from the members'
`.pydantic-ai-harness/tool-output/` folders, and any folders this leaves empty. It deletes nothing
else from the data folder.

The day's folder only appears when every file in it is complete. If something goes wrong, the command
fails and leaves earlier copies alone. A second backup on the same day replaces the first. The newest
14 days are kept (`MARCEL_BACKUPS_TO_KEEP`), and folders that the command did not make are left alone.

Keep the backup folder readable by you only (mode 700), as it contains the same secrets as the data
folder.

The copies are on the same disk as the data, so they help after a mistake or a bad update but are lost
if the disk fails. Copy the folder to another machine to cover that.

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

When a backup stops working, the owner's phone is told, if notifications are set up (below).
marcel-agent looks at the backups folder when it starts and every hour after. When the newest copy is
more than 26 hours old, whether the backup failed or never ran, the owner gets one notification: "The
nightly backup of Marcel has not worked since Saturday 12 December." They get one more when a new copy
appears: "The nightly backup of Marcel works again." The log says the same. The notification names only
the backup and the day of its last copy, never the error, because it passes through Apple. To see what
went wrong, run `systemctl --user status marcel-agent-backup.service`. Between runs, "inactive (dead)"
with `status=0/SUCCESS` is normal. Before the first copy is made, nothing is told.

Another backup on the server can be watched the same way, such as your connection service's. Keep
its copies outside `~/marcel-backups`: marcel-agent's container can read everything in that folder,
and a connection service's copies hold the key to every member's saved sign-ins. Instead, when one of
its copies has worked, the backup touches an empty file there, named after it:

```bash
touch ~/marcel-backups/harry.last-backup     # the last line of harry's backup, run only when the copy worked
```

A service made with Marcel's connection kit has a backup command that does both: it copies the
service's data folder and key into a dated copy, and touches the stamp only when that worked (see
[A nightly backup](make-your-family-service.md#a-nightly-backup)).

The file's time is when the last copy was made. The notification names the backup after the file:
"The nightly backup of harry has not worked since …". Use letters, digits, `-` and `_` in the
name, and not `marcel`. To stop watching a backup, delete its file. marcel-agent never changes these
files, and the nightly backup leaves them alone.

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
`conversations.sqlite.split` from the earlier split is still in the data folder. In that case it stops
with a message so that the file isn't overwritten. Move the file somewhere else and start again.

## A member's data to take along

When a member wants their data, to keep or to take to another assistant, one command writes it
all into a new folder, in plain files:

```sh
docker compose exec marcel-agent /app/.venv/bin/python -m marcel_agent.export ann /backup/ann-2026-12-17
# Wrote Ann's conversation, 2 side chats and files to /backup/ann-2026-12-17
```

`/backup` is the backups folder, so the copy appears on the server in
`~/marcel-backups/ann-2026-12-17`. The nightly backup leaves a folder named like this alone; it
only removes folders named after a day. The folder holds:

- `conversation.md`: the member's conversation as their app shows it, under a heading for each
  day, with the time of each message in the family's time zone. Marcel's tool steps are named,
  not what they returned; notes sent from a side chat, what a job answered and jobs added or
  cancelled are quoted.
- `side-chats/`: each side chat the same way, numbered in the order they were last used.
- A copy of everything else in the member's folder: `memory/` (their notes), `inbox/`, `work/`,
  `outputs/` and `jobs.json`. A link is copied as a link.

Only you can open it (folders 700, files 600). It is a copy of that moment and is not kept up to
date: delete it once the member has it. The command never writes over a folder that already
exists, refuses a folder inside the data folder (in a member's folder, their Marcel could read
it), and leaves nothing behind when it fails halfway.

## The connection service

Marcel reaches every outside service through the family's one connection service, built with the
connection kit (`src/kit`, ADR-016). Nothing of it is kept in `family.json`.

`docker compose up` only starts marcel-agent. You run the connection service separately, and
marcel-agent connects to it at `MARCEL_CONNECTIONS_URL`. The default is port 7440 on the server.

Point marcel-agent at it with two settings in `.env.local`:

| Setting | Value |
|---|---|
| `MARCEL_CONNECTIONS_URL` | The service's MCP address, for example `http://family-kit:7440/mcp` |
| `MARCEL_CONNECTIONS_SERVICE` | The service's name, as written in `Service('<name>', ...)`. Required: marcel-agent does not start without it |

How to make the service and run it here: [Make your family's connection service](make-your-family-service.md).
Every call to it carries a proof signed by marcel-agent that names the member and the service's name.

`MARCEL_CONNECTIONS` is no longer read. A settings file that still has it stops marcel-agent from
starting, with one sentence saying what to change. Remove that line from `.env.local` and start again.

The app's connection screens go through marcel-agent, which forwards these requests to the service
with a signed proof that names the member:

| The app asks | What it does |
|---|---|
| `GET /connections` | Lists the member's connections, with the state of each |
| `POST /connections/<id>/sign-in` | Signs the member in, with the values they typed |
| `POST /connections/<id>/switch-off` | Switches the connection off for them, and can forget what they gave |
| `POST /connections/<id>/lists/<list>/entries` | Adds an entry to one of the member's lists, such as a calendar link |
| `POST /connections/<id>/lists/<list>/entries/<entry>/rename` | Renames one of the member's entries |
| `POST /connections/<id>/lists/<list>/entries/<entry>/remove` | Removes one of the member's entries |

- marcel-agent sends them to the same host and port as the service's MCP address, at
  `/connections`. The service must serve both from there; the kit does.
- The app gets the service's responses unchanged, also its sentence that its key changed (status 500).
  If the service does not respond within 20 seconds, the app gets status 503 with a one-sentence
  explanation.
- These requests do not go through the AI.

The family's service stores the sign-ins, and marcel-agent has no copy of them. Set
`MARCEL_KIT_SECRET_KEY` (the key that encrypts the sign-ins) and `MARCEL_KIT_DATA` (the folder they are
stored in) in that service's own environment. Keep a copy of the key, because without it every member
has to sign in again.

If the service does not answer, Marcel keeps answering without its tools and says so plainly.

### What the owner is told when something stays broken

marcel-agent reads the `/health` page of each kit service when it starts and every 5 minutes after. Only
the owner is told, on their phone, if [notifications](#notifications) are set up. There is nothing to set.

| When | The notification |
|---|---|
| A service has not answered for an hour | "The connection service harry has not answered for an hour." |
| It answers again after that | "The connection service harry answers again." |
| A background task's last 3 runs failed, or it has not worked for 24 hours while a run failed or got stuck | "The background task bank_fetch of harry keeps failing." |
| It works again after that | "The background task bank_fetch of harry works again." |

- Each is told once, also when marcel-agent restarts in between.
- Restarting or updating a service takes minutes, so nothing is told. Any answer in between starts the
  hour again. An error page (such as a 502) does not count as an answer.
- While a service is down, its background tasks tell nothing.
- The notification never holds the error or the service's address, because it passes through Apple. A task's
  error is added to the owner's conversation. For a service that is down, look at its container:
  `docker compose ps` and `docker compose logs`, in that service's own folder.
- An older service without a name (one that uses each member's own token) is not watched.

## Putting a version live

Three commands put versions of marcel-agent on this server. They use the images that `make promote` builds from
main (see [Which commit runs](#which-commit-runs)), so nothing is built from the folder you are in.

| Command, from the top of the repository | What it does | Who starts it |
|---|---|---|
| `make deploy-dev` | Puts the newest `next` on the [test Marcel](#a-test-marcel-beside-the-live-one) | A step of the flow in Kairos, or anyone |
| `make deploy-prod` | Puts the newest commit on main on the family's Marcel. `COMMIT=1a2b3c4d` takes that commit | You, by hand |
| `make rollback` | Puts the version that was live before back | You, by hand |

Run the last two in the folder the live Marcel is started from; anywhere else they refuse. They also refuse
inside a Claude Code or Kairos session.

**`make deploy-prod`** takes only a commit that is on main and passed `make prove` in this repository. Then it:

1. checks that the new version accepts your settings;
2. copies the family's data to `~/marcel-backups/before-deploy/<time>-<commit>/` and checks the copy;
3. replaces the live Marcel, which is away for up to a minute;
4. checks that it answers at `/health`, that its log names the commit, and that it reads every member in
   `family.json`.

If step 1 or 2 fails, nothing has changed. If step 3 or 4 fails, it puts the version before back by itself and
says why. Run again for the version that is live, it changes nothing. The copies are never removed: delete old
ones yourself.

**`make rollback`** goes back one version, and only one. For any other, use `make deploy-prod COMMIT=...`.

**Going back does not change the data back.** Some versions store data in a way an older one cannot read. Each
such change has a line in `src/agent/data-changes.md`. `make deploy-prod` shows those lines before it replaces
anything. If such a version fails its check, it stays in place, because going back is then your decision. The
message names the copy of the data and the command: `make rollback DESPITE_DATA_CHANGE=yes`. First do what the
line says, such as putting `family.json` back from that copy:

```sh
docker compose stop marcel-agent
cp -p ~/marcel-backups/before-deploy/<time>-<commit>/<day>/family.json ~/.marcel/family.json
make rollback DESPITE_DATA_CHANGE=yes
```

Changes to the family since that copy are then lost. If a phone was cut off or a member removed since, do that
again at once, because the copy lets the old phone in.

**Which commits are proven** is written in `~/.local/state/marcel/proofs.json` (under `$XDG_STATE_HOME` when
that is set; `MARCEL_PROOFS` names another file), for every copy of the repository on this computer, under the
address of the repository's origin. `make prove` writes it, in whatever folder Kairos proves in, and
`make deploy-prod` reads it here: the two folders need not be the same. Each copy also keeps its own last proof
in `.git/marcel-proven.json`, which `make promote` reads. A proof from before 28 December 2026 was written only
there; it counts as soon as `make prove` or `make promote` has run once more in that folder, also when it has
nothing to do. If `proofs.json` cannot be read, `make deploy-prod` refuses every version and `make prove` proves
nothing, until you repair it or move it away. Never write a commit in it by hand: only what passed `make prove`
goes live.

What is live is written in `docker-compose.override.yml` and `.marcel-live/`, in the same folder. Git ignores
both. Because of the first, every `docker compose` command on this page keeps to the version that is live. After
a change to `.env.local`, `docker compose up -d marcel-agent` still works, and `--build` builds nothing.

### The first time

The first `make deploy-prod` moves the family from the image you built with `docker compose build` to these
images. That one gets a name of its own, so `make rollback` can go back to it. In the folder the live Marcel is
started from:

1. If `docker volume ls` shows `marcel-data`, do [Moving from the Docker volume](#moving-from-the-docker-volume)
   first.
2. Run `git checkout main`, then `git pull`. A folder on one commit of its own (`git status` says "HEAD
   detached at ...", as after installing one particular commit) cannot pull until it is back on main. The
   version before keeps the settings it runs with, also if `.env` changes now.
3. Look in `.env.local` for `MARCEL_CONNECTIONS`. A version after 20 December 2026 does not start while it has a
   value: put a `#` before it, and name the one service in `MARCEL_CONNECTIONS_URL` and
   `MARCEL_CONNECTIONS_SERVICE`. If you forget, step 1 above stops the deploy and nothing changes.
4. If you set `MARCEL_DATA_FOLDER` or `MARCEL_BACKUP_FOLDER` when you started Marcel, set them in this shell too.
   Without them the command refuses.
5. Run `make deploy-prod`. If it says the commit is not proven, it has not passed `make prove` on this computer
   yet: wait for Kairos to prove and promote it, or run `make prove` and `make promote` yourself in the folder
   Kairos works in. If it has no image, run `make image COMMIT=...`.

From an image of before 24 December 2026 it shows two changes to the data, both in `family.json`. So if this
first move fails, it does not go back by itself: follow the message.

After the first time, use `make deploy-prod` instead of the steps under Updating.

## Updating

After your first `make deploy-prod`, use that command instead of these steps.

```sh
docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.backup   # a copy first
git rev-parse --short=8 HEAD                                    # write this down: the commit to go back to
docker tag marcel-marcel-agent marcel-marcel-agent:before-update   # keeps the image that runs now
git pull
docker compose build --build-arg MARCEL_COMMIT=$(git rev-parse --short=8 HEAD) marcel-agent
docker compose up -d marcel-agent
docker logs marcel-agent 2>&1 | head -1                         # names the commit you built
```

- Read [Settings that changed](#settings-that-changed) before the last `up`.
- `docker compose up -d --build` also updates Marcel, but its log then says "commit not known".
- To install one particular commit instead of the newest, replace `git pull` with
  `git fetch && git checkout <commit>`. Run `git checkout main` before the next `git pull`.
- Updating does not change the conversations or memory in the data folder. The backup is for going back:
  the new version can rewrite `family.json` in a form the old one refuses.

If your install is from before 15 December 2026, its data is still in the Docker volume: follow
[Moving from the Docker volume](#moving-from-the-docker-volume) instead of the steps above, once.

If your install is from before backups existed (12 December 2026), run
`mkdir -p -m 700 ~/marcel-backups` before this update, then set up the nightly timer above.

### Settings that changed

Between commits `e56dffa8` and `7995d054` (December 2026):

| Setting | What changed | What to do |
|---|---|---|
| `MARCEL_CONNECTIONS` | Removed. marcel-agent does not start while it has a value | Put a `#` before its line in `.env.local`. Name the one service in the two settings below |
| `MARCEL_CONNECTIONS_URL` | The default in `.env` went from port 7430 to port 7440 | If your service is on another port, set its address in `.env.local` |
| `MARCEL_CONNECTIONS_SERVICE` | Now required. The default in `.env` went from empty to `harry` | If your service has another name, set it in `.env.local` |
| `MARCEL_MAX_TOKENS_PER_TURN` | Removed. It is ignored, and nothing says so | Remove its line, and use the setting below for a limit |
| `MARCEL_MAX_USD_PER_TURN` | New: the most one message may cost in model calls, in US dollars. The default is 5 | Set it in `.env.local` only if you want another limit |

### Going back to the version before

The new version rewrites `family.json` when a phone pairs, when a member is added, changed, relinked or
removed, and when a member changes their assistant or avatar. After that, `e56dffa8` and earlier
versions refuse to start. The log then says `'connections_token' is missing` or
`an avatar is a code like giraffe-00k8-0jeq`. So put back `family.json` from the backup you made before
the update, and then start the old image:

```sh
docker compose stop marcel-agent
cp -p ~/.marcel/family.json ~/.marcel/family.json.after-update       # what the new version wrote
cp -p ~/marcel-backups/2026-12-24/family.json ~/.marcel/family.json   # the day of your backup
git checkout 1a2b3c4d                                                # the commit you wrote down
docker tag marcel-marcel-agent:before-update marcel-marcel-agent
docker compose up -d marcel-agent
```

- Use a backup made before the update. A backup made later on the same day replaces that day's folder,
  so it can hold the new `family.json`.
- If you are not user 1000, put `sudo` before the two `cp` commands.
- Undo your changes to `.env.local` too: remove the `#` before `MARCEL_CONNECTIONS`, for example.
- Put back only `family.json`. The old version reads the conversations the new version wrote, so they are
  kept. [Putting a copy back](#putting-a-copy-back) would replace them with those of the backup.
- Changes to the family since the backup are lost. Add new members again, and `relink` anyone whose phone
  was paired after it. If you relinked or removed someone because a phone was lost, do that again at once:
  the backup lets the old phone in.
- If the image from before the update is gone, build it after `git checkout`, with the `docker compose build`
  command above.
- Before you update again, run `git checkout main`.

## Which commit runs

The first line of marcel-agent's log names the commit it was built from, also when it then refuses to start:

```sh
docker logs marcel-agent 2>&1 | head -1     # INFO marcel_agent.main: marcel-agent starts, commit 1a2b3c4d...
```

It says "commit not known" for an image built without `MARCEL_COMMIT`, for example by
`docker compose up -d --build`. The build steps on this page pass it: the commit that is checked out, so
build without changes of your own in the folder. Versions up to `e56dffa8` do not have this line.
`/health` does not give the commit, because that address answers anyone on the internet.

`make image` builds an image from main, in a clean copy, whatever is checked out:

| Command, from the top of the repository | What it does |
|---|---|
| `make image` | Builds the image of the newest main |
| `make image COMMIT=1a2b3c4d` | Builds the image of that commit, which must be on main |

`make promote` does this on the home server when `src/agent` or `src/kit` changed since the last image,
after main has moved. `make land` (onto `next`) builds nothing. The image is called `marcel-agent:<short commit>`, and `marcel-agent:main` is the newest commit that has
one. To see them, and the commit and build date of one:

```sh
docker images marcel-agent
docker image inspect marcel-agent:main --format '{{index .Config.Labels "org.opencontainers.image.revision"}} {{index .Config.Labels "org.opencontainers.image.created"}}'
```

- The last ten stay on the server. After that each new one removes the oldest, but never one that a container
  uses, running or stopped, and never an image with another name.
- Neither command starts, stops or updates a Marcel. [`make deploy-prod`](#putting-a-version-live) puts an image
  on the live one. It names it `marcel-agent-live:<short commit>` too, so the version before is always kept.
- `make deploy-dev` builds from `next`. Its images are called `marcel-agent-next` and `marcel-family-next`, and
  never go live.

## A test Marcel beside the live one

For trying a change before the family gets it, a second Marcel can run on the same server. Its
members are made up (Ann, Pieter and Noor), and so is everything it can reach: its only connection is
the made-up family's service in `src/kit/made_up_family`. Nothing you do there reaches a real member.
It shares nothing with the live Marcel:

| | Live | Test |
|---|---|---|
| Docker Compose project | `marcel` | `marcel-test` |
| Containers | `marcel-agent` | `marcel-test`, `marcel-test-family` |
| Port on the server | 7420 | 7421 |
| Data folder | `~/.marcel` | `~/.marcel-test` |
| Backup folder | `~/marcel-backups` | `~/marcel-test-backups` |
| Settings | `.env`, `.env.local` | `src/agent/factory/marcel-test/settings.env`, `~/.config/marcel-test/env.local` |

Make its private settings once, for every copy of the code. Give it a model key of its own:

```sh
mkdir -p -m 700 ~/.config/marcel-test
install -m 600 /dev/null ~/.config/marcel-test/env.local
$EDITOR ~/.config/marcel-test/env.local      # ANTHROPIC_API_KEY=..., MARCEL_PUBLIC_URL=https://...
```

If the file is missing, `make deploy-dev` makes it with a made-up key. The test Marcel then starts, but every
message ends in an error. Without `MARCEL_PUBLIC_URL`, pairing links only work on the server itself. The file is
outside the repository and outside the containers, so a deploy keeps both settings. After a change to it, run
`make deploy-dev`: that starts the test Marcel again with it, also when `next` has nothing new.

Then, from the top of the repository:

| Command | What it does |
|---|---|
| `make deploy-dev` | Builds the newest `next` in a clean copy and replaces both containers with it. If the new one does not start, answer and name its commit in its log, it puts the version before back and fails. If `next` is there already, or changed nothing in `src/agent` and `src/kit`, it changes nothing, unless `env.local` changed since it started |
| `make test-marcel-start` | Starts it and waits until both containers are healthy. The first time it also builds them, makes the two folders, adds the three members and prints their pairing links |
| `make test-marcel-update` | Builds the code of this folder, whatever branch it is on, and replaces both containers with it. Run `git pull` first for the newest main |
| `make test-marcel-stop` | Stops it and removes its containers. The folders stay, so the next start goes on where it was |

### Reaching it from a phone

The test Marcel listens on the server itself only. Give it an https address of its own, and leave the live
Marcel's address and tunnel as they are. With a Cloudflare tunnel that serves a domain apart from the live one, that is
one rule in the tunnel's configuration file, above any rule with a `*`, because the first that fits wins:

```yaml
ingress:
  - hostname: marcel-test.example.org
    service: http://localhost:7421
```

Check the file with `cloudflared tunnel --config <file> ingress validate` and restart that tunnel. If the domain has no
DNS record for `*`, add one for this name with `cloudflared tunnel route dns <tunnel> marcel-test.example.org`. Don't put
a sign-in page of the tunnel in front of it: the app cannot pass one. Then set `MARCEL_PUBLIC_URL` to the address and
run `make deploy-dev`.

Anyone on the internet can then reach it. As with the live one, only [four addresses](#network-access) answer
without an app token. The members are made up, but what they ask costs real money, so:

- **A key of its own**, never the live Marcel's, from a workspace of its own with a monthly spending limit in the
  Anthropic Console. You can then withdraw it without touching the family's Marcel.
- **$2 a day for each member.** `make deploy-dev` and the two start commands give it to a member who has no
  daily limit. For another amount: `docker exec marcel-test /app/.venv/bin/python -m marcel_agent.members change ann --daily-budget 5`.
  Removing the limit does not last: the next of those commands that starts it puts $2 back.
- **A leaked link or lost phone:** `relink`, below, cuts off every phone of that member.

### Good to know

- Use these commands, not `docker compose` in the top folder: that one is the live Marcel.
- Its connection is fixed in `compose.yml`: a connection setting in its `env.local` has no effect.
- For a new pairing link: `docker exec marcel-test /app/.venv/bin/python -m marcel_agent.members relink ann`.
- The made-up family's mail, calendar and the rest are kept in memory and built around the day the
  service starts. `docker restart marcel-test-family` gives a fresh world around today.
- It has no nightly backup. Don't make a timer for it.
- To use it from your iPhone, beside the family's Marcel: `make marcel-test-app` puts the app Marcel Test on it.
  See [src/ios/README.md, "Marcel Test"](../src/ios/README.md#marcel-test).
- To begin again with empty conversations, stop it, remove `~/.marcel-test` and start it.
- Like the live one, it writes as user id 1000, so start it as that user.

## What it costs

marcel-agent logs the number of tokens for every model answer, without any text from the conversation.
The command below adds them up per member and day (UTC), with the member's jobs on a line of their own,
marked `jobs`, what was looked up on the web on another, marked `web`, and tasks in the browser on one marked `browse`. It prints the number of answers, the tokens by how they are billed, how often the prompt
cache had expired, the number of pauses longer than five minutes, the largest prompt and the cost in dollars:

```sh
docker compose logs --timestamps --no-log-prefix marcel-agent \
  | docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.costs
```

Below that it counts the gaps between each member's messages over the whole log: up to 5 minutes, 5 to
60 minutes, and longer than 60 minutes. The prompt cache lives 5 minutes, so after a longer gap the whole
conversation is read in again at full price. A cache that lives an hour would also cover the middle
column, but costs more to write. A gap runs from one answer to the next. The steps of one message are
not counted, unless Marcel waited longer than 5 minutes between them, for example for the member's
approval. Jobs, looks on the web and tasks in the browser are left out. The log does not tell side chats from the main
conversation, so their answers count too.

Docker deletes the log when it recreates the container, for example during an update. Run the command
before you update if you want to keep the numbers.

## Notifications

The app asks iOS whether it may show notifications after the first message Marcel answers, not when it opens.

When Marcel finishes a reply that the app did not show, the member gets a notification with the
assistant's name and one of these texts:

| Text | When |
|---|---|
| "Answered your message." | The reply is ready |
| "Open Marcel to go on." | Marcel is waiting for the phone (location or calendar) or for the member's approval |
| "Did something you asked for." | A job ran |
| "Something you asked for needs you." | A job left out a step that needs the member's yes. Its message in the conversation tells what it found and what it did not do |
| "Something you asked for could not be done." | A job failed |
| "Something you asked for may not have been done." | marcel-agent stopped before it could keep what a job answered, or the job reached the most one job may cost |

Notifications pass through Apple, so they do not include the reply itself. They are not shown while the
app is open.

The app tells marcel-agent when it has shown a complete reply. If that does not happen within 10
seconds after the reply ends, marcel-agent sends the notification. This also covers a phone that lost
its signal or was switched off during the reply. App versions from before 16 December 2026 do not
confirm replies, so marcel-agent sends a notification for every reply to those.

Each phone sends its push address when the app starts, and marcel-agent stores it in `push.json`. A member
with several phones gets the notification on each phone that did not show the reply. After `members relink`,
the phones cut off get no more notifications.

Notifications need a paid Apple developer membership and a key that you create once:

1. At developer.apple.com, under Certificates, Identifiers & Profiles, then Keys, add a key with
   "Apple Push Notifications service (APNs)" ticked. Download it: a file named
   `AuthKey_<key id>.p8`. You can only download it once, so keep a copy somewhere safe. If you copy it
   to the server, make it readable by you only (`chmod 600 AuthKey_<key id>.p8`). Git ignores `*.p8`
   files in this repository.
2. Put a copy in the data folder as `apple-push-key.p8`, readable by you only:

   ```sh
   install -m 600 AuthKey_<key id>.p8 ~/.marcel/apple-push-key.p8
   ```

3. In `.env.local`, set `MARCEL_PUSH_KEY_ID` (the 10 characters in the file name) and
   `MARCEL_PUSH_TEAM_ID` (your team's id, top right of the developer site), then
   `docker compose up -d marcel-agent`.

If the key or one of the ids is missing, Marcel works normally but sends no notifications. The key is in
the data folder, so the nightly backup includes it.

## What is not there yet

- Backups are only stored on the server's own disk, and there is no alert when one fails.
- If the server was off at backup time, the backup runs right after it starts, possibly before Marcel is
  running. It then fails, and the next attempt is the following night.
