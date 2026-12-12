# Running on a home server

One home server is one family. The family's technical member installs Marcel once; everyone
else only needs the app and the server's address. This page covers `marcel-agent`, the AI
service. The connection service, `marcel-conn`, is not in this repository yet; until it is,
Harry does that job.

## Start it

The family file must be in place before the first start, so the order is: build, create,
copy the family file in, start. The format of `family.json` is shown in
[Getting started](getting-started.md).

```sh
cp env.example .env          # then put your ANTHROPIC_API_KEY in .env
docker compose build
docker compose create
docker compose cp family.json marcel-agent:/data/family.json
docker compose up -d
docker compose ps            # the service is called marcel-agent, and should say "healthy"
```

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

Back up this volume and Marcel is backed up. marcel-agent will not start without
`family.json`. To change it later:

```sh
docker compose cp family.json marcel-agent:/data/family.json
docker compose restart marcel-agent
```

## The gateway

Marcel reaches every outside service through the gateway, Harry, which runs next to it. The
compose file expects it on the server at port 7430; change `MARCEL_CONNECTIONS_URL` in `.env`
if yours is elsewhere. Each member's own gateway token goes in `family.json`.

## Updating

```sh
git pull
docker compose up -d --build
```

Conversations and memory are in the volume and are not touched by an update.

## What is not there yet

- Nothing backs up the `marcel-data` volume yet (story OPS-1).
- Adding a member means editing `family.json` by hand (story BE-3).
- Daily spending counts start again when the container restarts (story BE-4).
- If the gateway is down, Marcel cannot answer (story BE-5).
