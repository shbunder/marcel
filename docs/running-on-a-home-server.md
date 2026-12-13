# Running on a home server

One home server is one family. The family's technical member installs Marcel once; everyone
else only needs the app and the server's address. This page covers `marcel-agent`, the AI
service, and what starting it does to `marcel-conn`, the connection service. Operating
marcel-conn itself (credentials, the morning page, alerts) is in
[conn/operating.md](conn/operating.md).

## Start it

The family file must be in place before the first start, so the order is: build, create,
copy the family file in, start. The format of `family.json` is shown in
[Getting started](getting-started.md).

```sh
cp env.example .env          # then put your ANTHROPIC_API_KEY in .env
mkdir -p -m 700 ~/marcel-backups   # where the nightly copies go; see "Backups" below
docker compose build
docker compose create
docker compose cp family.json marcel-agent:/data/family.json
docker compose up -d
docker compose ps            # marcel-agent, marcel-conn and marcel-conn-browser should say "healthy"
```

The first build takes several minutes: marcel-conn's image carries a browser.

`family.json` holds each member's gateway token, so treat it as a secret:

- Before copying it in, run `chmod 644 family.json`. The copy inside the container belongs to
  root and keeps your file's permissions, and the service runs as its own user, `marcel`. A
  file only you can read stops marcel-agent from starting.
- After the first start, hand it to the service user and close it again:
  `docker compose exec -u root marcel-agent sh -c 'chown marcel:marcel /data/family.json && chmod 600 /data/family.json'`
- Delete your own copy.

- **Service and container name:** `marcel-agent`
- **Port:** 7420, bound to the server itself only (`127.0.0.1`). Put your tunnel or reverse
  proxy in front of it; do not open the port to the internet directly.
- **Health check:** `GET /health` answers `{"status":"ok"}`. It is the only address that
  answers without a token.

## The data volume

Everything Marcel keeps is in the Docker volume `marcel-data` (mounted at `/data`):

| File | What |
|---|---|
| `family.json` | Members, roles, daily limits |
| `conversations.sqlite` | Every member's conversation |
| `memory.sqlite` | Each member's notes |

marcel-agent will not start without `family.json`. To change it later:

```sh
docker compose cp family.json marcel-agent:/data/family.json
docker compose restart marcel-agent
```

## Backups

One command copies everything in the data volume into a folder named after the day:

```sh
docker compose exec -T marcel-agent /app/.venv/bin/python -m marcel_agent.backup
# Backed up to /backup/2026-12-12, files: 3
```

- **Where the copies go:** the folder `marcel-backups` in your home folder on the server (set
  `MARCEL_BACKUP_FOLDER` in `.env` for another place). It is a plain folder, not a Docker
  volume, so removing the volume does not remove the copies.
- **Create that folder yourself, before starting Marcel:** `mkdir -p -m 700 ~/marcel-backups`.
  If Docker has to create it, it belongs to root and the backup fails with "permission
  denied". It must be writable by user id 1000, which is the first user on most Linux servers.
- **What a copy is:** the two databases, each copied whole even while Marcel is answering and
  checked for damage, plus `family.json`.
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
  'rm -f /data/*.sqlite-wal /data/*.sqlite-shm && cp /backup/2026-12-12/* /data/ && chown marcel:marcel /data/*'
docker compose start marcel-agent
```

## The connection service

Marcel reaches every outside service through a connection service. Each member's own token
for it goes in `family.json`.

`docker compose up` starts **marcel-conn** next to marcel-agent, with a locked-down browser
container it reads one newspaper with. As it arrives:

- It holds no credentials, so only the sources that need none (weather, news) work.
- Its clock is off: it builds no morning page and reports no missed one. Turn it on with
  `MARCEL_CONN_SCHEDULER_ENABLED=true` in `.env`.
- It is published on the server itself only, at `127.0.0.1:7432`
  (`MARCEL_CONN_HOST_PORT` in `.env` changes that).

**marcel-agent does not use it yet.** By default the agent still looks for the connection
service on the server at port 7430 (`MARCEL_CONNECTIONS_URL`), which on the owner's server is
the older Harry. Pointing the agent at marcel-conn, `http://marcel-conn:7430/mcp`, comes when
the two are proven together (story CONN-1 on the board). To start or update only the agent:
`docker compose up -d --build marcel-agent`.

## Updating

```sh
git pull
docker compose up -d --build
```

Conversations and memory are in the volume and are not touched by an update. Run the backup
command first anyway.

If your install is from before backups existed (12 December 2026), run
`mkdir -p -m 700 ~/marcel-backups` before this update, then set up the nightly timer above.

## What is not there yet

- The backups stay on the server's own disk, and nobody is told when one fails.
- After a reboot the missed backup runs at once, possibly before Marcel is up. That run then
  fails and the next one is the following night.
- Adding a member means editing `family.json` by hand (story BE-3).
- Daily spending counts start again when the container restarts (story BE-4).
- If the gateway is down, Marcel cannot answer (story BE-5).
