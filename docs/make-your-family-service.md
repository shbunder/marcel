# Make your family's connection service

This guide is for the developer in the family. It takes you from a copy of the template to a service on
your home server whose tools Marcel and your own Claude Code can use.

## What the service is

Marcel gets its tools for outside services, such as your notes, the library or the calendar, from a
connection service. This is a small program that you write and run yourself. It has its own private git
repository, so you can use any Python library you like, and the members' sign-ins stay out of Marcel's
code.

You build it with Marcel's connection kit (`marcel-kit`, in `src/kit`). The kit checks who is calling,
makes Marcel ask for approval before a tool changes something, encrypts each member's sign-ins and checks
your tools against its rules. The result is an MCP server (MCP is the open standard that AI apps use for
tools), which is why Claude Code can use it too.

The [kit's README](../src/kit/README.md) is the full reference.

## 1. Copy the template

```sh
git clone --depth 1 --branch kit-0.6.0 https://github.com/shbunder/marcel /tmp/marcel
mkdir our-family && cp -R /tmp/marcel/src/kit/template/. our-family/
cd our-family
git init
uv lock          # fetches the kit and writes uv.lock; commit it
uv run pytest    # 6 passed
```

What you get:

| File | What it is |
|---|---|
| `service.py` | The service: two connectors to change or replace |
| `notes.png`, `library.png` | Each connector's icon |
| `tests/test_service.py` | Its tests: the kit's check on every tool, and calls through a real client |
| `pyproject.toml` | The kit and any other library you need |
| `settings.env` | Every setting, with a safe default. In git, so no secrets |
| `.env.local` | Your secrets. You make it; git keeps it out |
| `Dockerfile`, `compose.yml` | How it runs on the home server |
| `.gitignore` | Keeps `.env.local` and Python's caches out of git |

`pyproject.toml` installs the kit from the `src/kit` folder of Marcel's GitHub repository, at a fixed
version (a git tag):

```toml
[tool.uv.sources]
marcel-kit = { git = "https://github.com/shbunder/marcel", subdirectory = "src/kit", tag = "kit-0.6.0" }
```

To upgrade the kit, change the tag, run `uv lock` and run the tests. What this version asks of you is
under [Moving up to kit-0.6.0](#moving-up-to-kit-060).

Change the service's name in `service.py` (`serve('our-family', ...)`) to your family's.
marcel-agent calls it by that name.

## 2. Separate the client from the connector

The client is the code that talks to the outside service, for example the library's website, your
calendar or a file. It is plain Python that you can structure as you like. The AI does not see it, and it
can have more methods than your tools use.

The connector is what a member switches on in the app. It defines who may use it, how they sign in and
which tools it has. Make tools for the few questions people will ask, such as "what do I have on loan?",
and leave the client's other methods out.

Two connectors can share a client. An iCloud calendar and a calendar from a published link could be
separate connectors, for example. (Older code, Harry's included, may
call the client a "connector". In the kit, a connector is what the member connects.)

## 3. Declare a connector and its tools

A read-only tool runs immediately. When a tool changes something, Marcel first asks the member, using the
question and button text that you provide. A tool marked `open_world` reaches outside the family (a website,
or mail from outside it). Once a turn has had a result or an error from such a tool, Marcel asks the member first
for the rest of that turn before it writes memory, reads the phone's data (location, calendar, contacts), makes a
new job, searches or reads the web, or uses another `open_world` tool. In a job nobody can say yes, so there that
step does not run. A tool that changes something still asks with its own question and button.

A tool that reads only what is the member's own, such as their mail or calendar, can say so with
`own_source=True`. Marcel then reads it without asking, also after outside content and in a job:

```python
@mail.tool(read_only=True, summary='I read the mail in your inbox', open_world=True, own_source=True)
```

- Keep `open_world=True` when others can write what is in it, as with mail or a shared calendar. What the tool
  gives still counts as outside content for the steps after it.
- Never declare it on a tool that opens an address or searches a place the AI picks: a web page, a web search,
  a link in a mail. Such a request can carry private text out.
- Only a read-only tool can have it. The kit refuses it on one that changes something.

```python
from pathlib import Path
from typing import TypedDict
from marcel_kit import Connector, serve

notes = Connector(
    'notes', 'The family notes: read them, add a line', for_='everyone', main=True,
    png=Path(__file__).with_name('notes.png'),  # its icon, beside this file
)


class Added(TypedDict):
    line: str
    count: int


@notes.tool(
    read_only=False,  # it changes something, so Marcel asks first
    summary='I add a line to the family notes',  # what the member reads in the app
    ask='Add "{line}" to the family notes?',  # the question; {line} is filled from the call
    button='Add it',  # the words on the yes button
)
def notes_add(line: str) -> Added:
    """Add one line at the end of the family notes."""  # what the AI reads
    ...


service = serve('our-family', notes, kit=1)  # every connector, in the order the app lists them
```

- `for_` is `everyone`, `adults`, `owner` or `children-with-permission`. The kit rejects calls from
  anyone else without running the tool.
- `png` is the connector's icon, a PNG file you keep beside its code. Every connector needs one. Claude Code and other
  MCP clients get it as the standard MCP icon. A small square picture will do, such as 128 by 128
  pixels and a few kilobytes. Keep it small: newer clients get it whole with every answer. Draw your own, or use one whose licence allows
  it. Do not export Apple's SF Symbols: their licence limits where they may be used.
- The service does not start when the file is missing or is not a PNG. It says which connector it is.
- Marcel shows what the AI fills in for a blank in `ask` between quotes, on one line and cut off at 200
  characters. If you already put quotes around the blank, as above, it adds none.
- When a blank outside `[ ]` has no value, Marcel asks in its own words instead: the tool's name and every
  argument, each between quotes and cut off the same way.
- `icon='note.text'` is something else, and optional: the name of the SF Symbol the iPhone app shows.
- The return type is a `TypedDict` or a pydantic model. The kit checks every answer against it before
  sending it.
- `read_only` is required. A tool that changes something also needs `ask` and `button`, and a read-only
  tool can't have them. Your type checker reports a mistake while you write it, and the service does not
  start with one.
- You can put each connector in its own module and list it in `serve`.
  `serve` refuses a connector or tool named twice.
- The full rules (names, lengths, at most 10 tools a connector) are in the kit's README, under
  "Declaring tools".

## 4. Add a sign-in and a client

If a connector needs each member's own account, declare a form for it. The member fills it in in the
Marcel app, and the AI does not see the values. For every call, the function you pass as `client` builds
your client with the values of the member who is calling.

```python
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from marcel_kit import Connector, Field, Form, SignIn, SignInRefused


@dataclass
class Library:  # the client: plain Python
    card: str

    @classmethod
    def from_sign_in(cls, sign_in: SignIn) -> 'Library':
        if not my_library_accepts(sign_in['card'], sign_in['pin']):  # your own code
            raise SignInRefused('the library did not accept that card number and PIN')
        return cls(sign_in['card'])

    def loans(self) -> list[str]: ...


def library_check(library: Library) -> None:
    """Tried once, before the values are kept: opening the client is the test."""


library = Connector(
    'library', 'Your library card: what you have on loan', for_='adults', name='Library',
    png=Path(__file__).with_name('library.png'),
    sign_in=Form(
        fields=[
            Field('card', 'Card number', 'The number on your library card'),
            Field('pin', 'PIN', 'The PIN you use at the library website', secret=True),
        ],
        check=library_check,
    ),
    client=Library.from_sign_in,
)


class Loans(TypedDict):
    titles: list[str]


@library.tool(read_only=True, summary='I look at what you have on loan from the library')
def library_loans(library: Library) -> Loans:
    """The titles the member has on loan with their own library card."""
    return {'titles': library.loans()}
```

- A tool gets the client by taking a parameter typed with what `client` returns. It is built for
  every call, from the calling member's own sign-in, and never shared with another member.
- `client` needs that return type (so a `lambda` will not do), or is the class itself. Without
  a sign-in, it takes no argument: a weather client built from the family's settings, say.
- A `client` that is not async runs in a worker thread, so a slow sign-in does not block other calls.
- A tool can also take the member's values directly, with a parameter typed `SignIn`.
- If a member has not signed in, the tool does not run and the answer says "not connected".
- If the outside service rejects the values, raise `SignInRefused('why')` in the client or the tool. The
  member then sees the reason and is asked to sign in again.
- To find out who is calling, add a parameter typed `Caller` (`caller.member`, `caller.role`).
- The library in the template is fake and accepts PIN `0000`. Replace `Library` in
  `service.py` with the real calls.

### Words in English and Dutch

The app shows each member their own language, English or Dutch, and tells your service which one. The kit's own
sentences on the connection screens are in both. A text of yours is shown to everyone as you wrote it, unless you give
it in both languages with `Words`:

```python
from marcel_kit import Connector, Field, Words

library = Connector(
    'library',
    Words(en='Your library card: what you have on loan', nl='Je bibliotheekkaart: wat je geleend hebt'),
    name=Words(en='Library', nl='Bibliotheek'),
    ...,  # for_, png, sign_in, client, as above
)

card = Field(
    'card',
    Words(en='Card number', nl='Kaartnummer'),
    Words(en='The number on your library card', nl='Het nummer op je bibliotheekkaart'),
)


@library.tool(
    read_only=True,
    summary=Words(en='I look at what you have on loan', nl='Ik kijk wat je geleend hebt'),
)
def library_loans(library: Library) -> Loans: ...
```

- `Words` can go wherever the connection screens show a text: a connector's name and description, a field's `label`,
  `help` and `example`, a list's `label`, `help`, `value`, `value_help` and `example`, and a tool's `summary`.
- Give `en=`, `nl=` or both. A member whose language is not there sees the first one you gave.
- The kit's rules hold for each language: one line, not empty, no longer than allowed. A summary starts with "I " in
  English and with "Ik " in Dutch.
- The AI reads one language: the first one you gave. A docstring, `ask`, `button` and the reason in `SignInRefused`
  are plain texts.

### Lists the member changes after connecting

Some settings are a list rather than a sign-in, such as the calendars a member subscribes to by
link. Declare them with `lists=[Entries(...)]`. Each member adds, renames and removes their own
entries through the service's connection screens; no one else sees them.
A connector with lists and no sign-in is on once a list has an entry.

```python
from pathlib import Path

from marcel_kit import Connector, Entries, Entry, SignIn, SignInRefused


def calendar_answers(entry: Entry) -> None:
    """Tried on each new entry, before it is kept."""
    if not link_answers(entry.value):  # your own code
        raise SignInRefused(f'The calendar could not be read: {entry.name} did not answer')


calendars = Connector(
    'calendars', 'Calendars you subscribe to with a link', for_='everyone',
    png=Path(__file__).with_name('calendars.png'),
    lists=[
        Entries(
            'calendars', 'Calendars', 'Calendars you subscribe to with a link',
            value='Link', value_help='The .ics or webcal address', secret=True, check=calendar_answers,
        ),
    ],
)


@calendars.tool(read_only=True, summary='I read the calendars you subscribe to')
def calendars_events(day: str, sign_in: SignIn) -> Events:
    """The events on one day in the member's calendars."""
    ...  # for entry in sign_in.entries('calendars'): entry.name, entry.value
```

- `sign_in.entries('calendars')` gives the member's entries. A `client` gets the same `SignIn`.
- A `secret` value is kept encrypted and never sent back to the app: the app shows "Kept locked" in place of it.
  Without `secret`, the member sees each entry's value (a calendar's link) on their own list screen in the app; no
  other member does.
- In the app, the connection's screen leads to each list: the entries by name with their value, "Add a calendar"
  (named after the list), and on an entry's screen, renaming and removing. To change a value, the member removes the
  entry and adds it again.
- The kit's README lists every rule and the requests the app sends.

### Work in the background

Some work should not wait for a question: fetching the news every half hour, or a member's bank
transactions once a night. Give the connector a task with `every`. The kit runs it while the
service is up. It never shows in Marcel's job list, and the AI does not see it.

```python
from marcel_kit import Caller, Folder


@bank.every('daily 03:00')  # or '30m', '2h'
def bank_fetch(bank: Bank, folder: Folder) -> None:
    """Ask the bank only for what is newer than what is kept."""
    kept = folder.read('transactions.json') or []
    folder.write('transactions.json', kept + bank.newer_than(kept))  # your own code


@bank.tool(read_only=True, summary='I look at your transactions')
def bank_transactions(folder: Folder) -> Transactions:
    """The member's transactions, as kept."""
    return {'transactions': folder.read('transactions.json') or []}
```

- `'daily 03:00'` is 03:00 in the family's time zone: set `MARCEL_KIT_TIMEZONE` (for example
  `Europe/Brussels`) in `settings.env`. Left out, it is UTC.
- On a connector members sign in to (or with lists), the task runs once for each member who
  connected, with their own client, sign-in and `Folder`. On other connectors it runs once for the
  family.
- A `Folder` is where the connector keeps what it fetched: the member's own, or the family's. A
  tool that takes a `Folder` gets the same one, so it reads what the task kept. Switching the
  connection off removes the member's folder.
- A task runs when the service starts, then on its clock. A run missed while the service was down
  runs once at the start. A run still going when the next is due is skipped.
- `/health` shows each task's last run, last success and last error. To say why it failed, raise
  `TaskFailed('the bank did not answer')` (from `marcel_kit`); any other error shows only its kind,
  such as `ConnectionError`, because its message could hold a secret. The full error is in the
  service's log. `/health` answers anyone: never put a secret in `TaskFailed`'s words.
- Marcel reads `/health` every 5 minutes. When a task's last 3 runs failed, or it has not worked for 24
  hours while a run failed or got stuck, the owner's phone is told once, with the task's and the
  service's name only. The error goes into the owner's conversation. Told once more when it works again.
- When the whole service does not answer for an hour, the owner's phone is told that too, with the service's
  name only, and once more when it answers again.
- In tests, tasks run only on a clock you give: `running(service, keep=keep, clock=StandInClock(...))`
  from `marcel_kit.testing`. `await clock.advance(timedelta(hours=1))` moves it on.

## 5. Run the tests

```sh
uv run pytest
uv run ruff format . && uv run ruff check .
```

- `check(service)` checks every tool against the kit's rules through a real MCP client. New tools are
  included automatically.
- `connect(service, '/mcp/notes')` gives you an MCP client for calling tools as Marcel does, and
  `running(service, keep=keep)` gives you a web client for signing in as the app does. The template's
  tests use both.

## 6. Run it on the home server, beside Marcel

Marcel must already run there (see [Running on a home server](running-on-a-home-server.md)).
Your service joins Marcel's own network, so marcel-agent reaches it by name.

**On the server, in your service's folder:**

1. Make the family's key, and keep a copy somewhere safe (without it, everyone signs in again):

   ```sh
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

2. Get marcel-agent's public key. marcel-agent makes its signing key the first time it starts,
   and shows the public half to anyone at `/.well-known/jwks.json`:

   ```sh
   curl -s http://127.0.0.1:7420/.well-known/jwks.json
   ```

3. Write both in `.env.local` (git keeps it out):

   ```sh
   MARCEL_KIT_SECRET_KEY=<the key from step 1>
   MARCEL_KIT_AGENT_KEYS='<the whole answer from step 2, on one line>'
   ```

4. Start it:

   ```sh
   docker compose up -d --build
   docker compose ps     # family-kit should say "healthy"
   ```

**Then tell marcel-agent where it is.** In Marcel's own `.env.local`:

```sh
export MARCEL_CONNECTIONS_URL=http://family-kit:7430/mcp
export MARCEL_CONNECTIONS_SERVICE=our-family      # the name in serve('our-family', ...)
```

and in Marcel's folder: `docker compose up -d marcel-agent`.

With every call, marcel-agent sends a proof that names the member and is signed with its private key. Your
service checks the signature with the public key from step 3. The proof expires after a minute. If
marcel-agent's key is ever replaced, copy the new public key to your service.

The members' sign-ins are kept in the Docker volume `family-kit-data`, encrypted with the
family's key. What the connectors' tasks fetch is kept there too, not encrypted. Back up the volume
and the key, as below.

### A browser for web pages

The kit has a browser that Marcel can use on public web pages, without signing in. It comes with kit-0.6.0.
It takes about 2 GB of disk for its image, and 300 MB of memory for each task (at most two run at once).

It is made of three parts. Your service has the steps, such as opening a page and clicking. Chromium runs in a
container of its own, `browser`, which only your service can reach. Its only way out is the third, `gate`, which opens
public web addresses, refuses every address at home, and holds back everything that is sent until the member said yes
to it. The template's `compose.yml` has both containers; they start
only when you ask for them.

1. In `pyproject.toml`, ask for the kit with its browser, `"marcel-kit[browser]"`, and run `uv lock`.
2. In `service.py`, add it to your connectors:

   ```python
   from marcel_kit.browser import browser

   service = serve('our-family', notes, library, browser(), kit=1)
   ```

   It is for the adults of the family. `browser(for_='everyone')` is for everyone.
3. If your service does not come from the newest template, copy the services `browser` and `gate`, the networks
   `to-browser`, `to-gate` and `way-out`, and the folder `browser/` from it. Add `to-browser` to the networks of
   `family-kit`. In the `Dockerfile`, add `libatomic1` to the packages: the browser's library needs it. Copy the volume
   `gate-orders` too, and give it to `family-kit` and to `gate` at `/gate`, as in the template.
4. Start it with the profile, now and at every update:

   ```sh
   docker compose --profile browser up -d --build
   ```

The gate also refuses your home's own public address, because your router answers there. It asks for that address at
`https://checkip.amazonaws.com`, every ten minutes while pages are opened, and opens nothing until it knows it. If your
address never changes, write it in `settings.env` as `MARCEL_KIT_HOME`, and it asks nobody.

To hold something back the gate has to see it, so it opens the encrypted traffic of this browser, and checks each site's
certificate itself. It does so with a key that it makes when it starts and never writes down, and that only this browser
trusts. No other device in your home uses the gate. It writes down no content, no cookies, and of an address only the
name of the site.

Your service tells the gate what a member said yes to over a socket in the volume `gate-orders`. Never give that volume
to the container `browser`: whoever has it can say yes.

Docker 28 or newer is needed, for networks the server itself has no address on.

### A nightly backup

The kit has a backup command. It copies the service's data folder
and its key into a folder named after the day: `<copies>/2026-12-24/data` and `<copies>/2026-12-24/key`.
Both are readable by their own user only. A second copy on the same day replaces the first, and only
the newest 14 days are kept (`--keep` changes that).

Before it copies anything, it checks that the key opens every kept sign-in. A copy with a key that
cannot open the sign-ins is no backup. If the key cannot open one, the command stops with an error
that says how many it could not open, copies nothing and exits with 1.

When the copy worked, and only then, it touches `<backups>/<name>.last-backup`. That is the stamp
marcel-agent watches: if it gets more than 26 hours old, the owner's phone is told that the
backup has stopped working (see [Backups](running-on-a-home-server.md#backups)). A run that fails
leaves the earlier copies and the stamp as they were.

Keep the copies outside `~/marcel-backups`. They hold the family's key, and marcel-agent's container
can read everything in that folder. Only the stamp goes there. On the server:

```sh
mkdir -p -m 700 ~/family-kit-backups
docker compose run --rm --no-deps \
  -v "$HOME/family-kit-backups:/copies" -v "$HOME/marcel-backups:/stamps" \
  family-kit /app/.venv/bin/python -m marcel_kit.backup /copies --stamp-in /stamps --name family-kit
# Backed up to /copies/2026-12-24
```

It runs in its own container, beside the running service. It reads `MARCEL_KIT_DATA` and
`MARCEL_KIT_SECRET_KEY` from the same settings and sees the same volume. In the container the
service runs as user 1000, so both folders must be writable by that user. On most servers your own
user is 1000 (`id -u` shows it). The name takes letters, digits, `-` and `_`, starts with a letter or
a digit, and is not `marcel`. The owner is told about the backup by that name.

To run it every night, use a systemd timer, as for Marcel's own backup in
[Running on a home server](running-on-a-home-server.md#every-night), with the command above as its `ExecStart`
and your service's folder as its `WorkingDirectory`.

To put a copy back, stop the service, empty the volume, copy `<day>/data/.` into it, and set
`MARCEL_KIT_SECRET_KEY` in `.env.local` to the contents of `<day>/key` if it changed.

## 7. Add it to Claude Code with a personal token

Claude Code can't sign proofs as marcel-agent does, so each member gets a fixed personal token for it.

1. Make a token (on the server; the member id is the one `members list` shows, the role is
   `owner`, `parent` or `member`):

   ```sh
   docker compose exec family-kit /app/.venv/bin/python -m marcel_kit.tokens new ann owner
   ```

   It prints the token once, followed by a line `MARCEL_KIT_PERSONAL_TOKENS='...'` with a hash of every
   token. Replace the old line in `.env.local` with it and restart with `docker compose up -d`.

2. On the laptop, open a tunnel to the server (the service listens on the server itself only,
   at port 7440):

   ```sh
   ssh -N -L 7440:127.0.0.1:7440 <your server>
   ```

3. Add the connectors you want, each at its own address:

   ```sh
   claude mcp add --transport http family-notes http://127.0.0.1:7440/mcp/notes \
     --header "Authorization: Bearer <the token>"
   ```

   `/mcp` gives every connector at once; `/mcp/<connector>` only that one.

`python -m marcel_kit.tokens list` shows who has a token, with a short fingerprint of each.
`python -m marcel_kit.tokens remove ann` removes all of Ann's tokens and prints the new line. If a
laptop is lost, remove that member's tokens and make a new one.

Older versions of the command wrote the tokens themselves into the line. Those lines still work, and
`python -m marcel_kit.tokens hash` converts one to hashes. Nobody can get in with a hash, but
`.env.local` also contains the family's key, so keep the file secret.

## Moving up to kit-0.4.0

What is new:

- A connector can do its own work in the background, on a clock, with `@connector.every('30m')` (see
  [Work in the background](#work-in-the-background)).
- A tool or a task can keep data between calls, in a `Folder`.
- `/health` shows how each background task went. Without tasks it answers as before.
- A background task cut off by a hard stop (killed, out of memory, a power cut) is made up once at the
  next start. If that run is cut off by a hard stop too, it counts as failed and waits for its next
  time. Another task that was running at both hard stops is marked as failed too: the kit cannot tell
  which one caused them.
- A plain (not async) `check` of a form or a list no longer holds up other members' calls while it
  waits. It now runs in a worker thread.

What to do, for a service on version 0.2.0 or 0.3.0 of the kit (one on 0.1.0 must first be rewritten with
`Connector` and `serve`, as in steps 3 and 4 of this guide):

1. Change the tag in `pyproject.toml`, run `uv lock` and run the tests.
2. If a plain `check` uses something that may only be used from one thread, such as an open SQLite
   connection, open it inside the check.
3. Start the service again with `docker compose up -d --build`. The members' sign-ins and lists stay.

Only if you add a background task or a `Folder`:

- The service needs `MARCEL_KIT_SECRET_KEY` and `MARCEL_KIT_DATA`, even when no connector has a sign-in.
  Without them it does not start.
- For a `daily` task, add `MARCEL_KIT_TIMEZONE` to `settings.env`, such as `Europe/Brussels`. Left out,
  it is UTC.
- A member who connected before you moved up gets their background tasks after their next call to one
  of the service's tools, or after opening the connections in the app. Until then the service does not
  know whose sign-in it holds.

## Moving up to kit-0.5.0

What is new:

- Every connector needs an icon, a PNG file named with `png=`. Without one, the service does not start.
  Claude Code and other MCP clients get it. `icon=`, the SF Symbol the iPhone app shows, stays as it is.
- A tool that reads only what is the member's own, such as their mail or calendar, can say so with
  `own_source=True` (see [Declare a connector and its tools](#3-declare-a-connector-and-its-tools)). Marcel
  then reads it without asking, also after outside content and in a job.
- The kit has a backup command, `python -m marcel_kit.backup` (see [A nightly backup](#a-nightly-backup)).
- When a call or a background task fails because the outside refused a sign-in, and the member has signed in
  again meanwhile, the new sign-in stays on.
- When one member's kept file cannot be read, the other members' background tasks still run. The server's log
  names the file. A power cut can no longer leave an empty file in place of a good one.
- A plain (not async) `switched_off` of a form no longer holds up other members' calls while it waits. It
  now runs in a worker thread, as a plain `check` does since 0.4.0.

What to do, for a service on 0.4.0 (on 0.2.0 or 0.3.0, read [Moving up to kit-0.4.0](#moving-up-to-kit-040)
too; you can go to 0.5.0 in one step):

1. Change the tag in `pyproject.toml` to `kit-0.5.0` and run `uv lock`.
2. Put a PNG in each connector's own folder, beside its code, and name it in the declaration:
   `png=Path(__file__).with_name('notes.png')`.
3. Let git and the image take the pictures along. See that `.gitignore` and `.dockerignore` do not leave out
   `*.png`, and that the `Dockerfile` copies them. In the template's, that is `COPY service.py *.png ./`.
4. Add `own_source=True` to the tools that read only the member's own mail, calendar or notes. Never add it
   to a tool that opens an address or searches a place the AI picks. A tool that does not say
   `open_world=False` counts as reaching outside. Without `own_source=True`, Marcel asks before it uses such
   a tool after another outside read, and a job cannot use it then.
5. If a plain `switched_off` uses something that may only be used from one thread, such as an open SQLite
   connection, open it inside the function.
6. Run the tests, then start the service again with `docker compose up -d --build`. The members' sign-ins
   and lists stay.

## Moving up to kit-0.6.0

What is new:

- A browser for public web pages, without signing in (see [A browser for web pages](#a-browser-for-web-pages)).
  `marcel_kit.browser.browser()` is a connector you add to `serve`. Marcel sees one tool, `browse`, which takes a goal;
  marcel-agent hands the steps (open, read, click, type, choose, back, a picture of the page, send a form) to a helper
  with a short conversation of its own, and gets back what it found with the addresses it came from. Claude Code and
  other MCP clients see the steps as ordinary tools. It is for the adults; `browser(for_='everyone')` is for everyone.
  Each member's task has a Chromium of its own with an empty profile, closed at the end of the task or after 30
  minutes without a step, and nothing is kept. At most two tasks run at once. A click or Enter that would send a form
  is refused, and Marcel asks the member before it sends one. What a page's own code sends without a form is not
  stopped.
- What must run beside the service, for the browser only: the container `browser` (Chromium and Playwright's
  server, from the template's `browser/Dockerfile`), which only the service reaches, and the container `gate`, the
  browser's only way out. The gate (`python -m marcel_kit.gate`) opens only public web addresses, on ports 80 and 443,
  and refuses localhost, 10/8, 172.16/12, 192.168/16, link-local addresses, a name that leads to one, a redirect to
  one, and your home's own public address. Both are in the template's `compose.yml` under the profile `browser`, on
  networks the server itself has no address on (Docker 28 or newer). They take about 2 GB of disk and 300 MB of memory
  for each task.
- The gate asks an outside address, `https://checkip.amazonaws.com`, for your home's own public address, every ten
  minutes while pages are opened, and opens nothing until it knows it. It does not ask when `MARCEL_KIT_HOME` is set.
- New settings, in `settings.env`. Only the browser and the gate read them:

  | Setting | Default | What it is |
  |---|---|---|
  | `MARCEL_KIT_BROWSER` | `ws://browser:3000/` | Where the service finds the browser's Playwright server |
  | `MARCEL_KIT_GATE` | `http://gate:3128` | The gate, which the browser opens every page through |
  | `MARCEL_KIT_HOME` | empty: asked at `checkip.amazonaws.com` | Your home's public address or addresses, with commas between, which the browser may not open |

  On Marcel's side, `MARCEL_HELPER_MODEL` (empty: the model of the conversation) chooses the helper's model; one task
  stops at $5 or 20 minutes, whichever comes first, and Marcel then asks whether to go on. Every step counts in the
  member's daily limit. See [Getting started](getting-started.md).
- For your own connectors: `Helper(...)` makes a connector whose tools are steps for a helper, and a tool can answer
  with a `Picture(address=..., png=...)`. See the [kit's README](../src/kit/README.md#steps-for-a-helper).
- The kit's own dependencies did not change. The browser's library, Playwright, comes only with the extra
  `marcel-kit[browser]`.

What to do, for a service on 0.5.0 (on an older one, read the parts before this one too; you can go to 0.6.0 in one
step):

1. Change the tag in `pyproject.toml` to `kit-0.6.0`, run `uv lock` and run the tests.
2. Start the service again with `docker compose up -d --build`. Without the browser, nothing else changes, and the
   members' sign-ins and lists stay.

Only if you add the browser: follow the steps of [A browser for web pages](#a-browser-for-web-pages). In short, ask for
`"marcel-kit[browser]"`, add `browser()` to `serve`, copy `browser/`, the services `browser` and `gate` and the
networks `to-browser`, `to-gate` and `way-out` from the template's `compose.yml`, add `to-browser` to `family-kit`'s
networks, add `libatomic1` to the `Dockerfile`'s packages, add the three settings above to `settings.env`, and start
with `docker compose --profile browser up -d --build`.

## Moving up from kit-0.6.0

This is not in a numbered version yet.

What is new for every family:

- The connection screens speak the member's language. The kit's own sentences are in English and Dutch, and your own
  texts can be too, with `Words` (see [Words in English and Dutch](#words-in-english-and-dutch)). You need to change
  nothing: a plain text is shown to everyone, as before.

What is new for a family with the browser:

- Nothing leaves the browser without a yes. The gate holds back everything a page sends, with a form or by its own
  code, and asks through your service. See [A browser for web pages](#a-browser-for-web-pages).
- The browser does not order: where a page shows an amount or a way to pay, sending is refused without a question.
- `browser_send` has one more argument, `address`, and takes only what a refused click said. Every answer of a step
  that acts or shows a page has `held`: what the page tried to send, and why it was not sent.
- The gate has no fixed port any more: it opens one for each task. In `MARCEL_KIT_GATE` only the host counts.
- A new setting, `MARCEL_KIT_GATE_ORDERS` (default `/gate/orders`): the socket over which the service tells the gate
  what a member said yes to.
- The kit names `cryptography` and `h11` as its own dependencies. Both were already installed with it.

What to do for the browser, all together, or no page opens:

1. In `compose.yml`, take over from the template: the volume `gate-orders`, its line `gate-orders:/gate` at `family-kit`
   and at `gate`, and `tmpfs: [/tmp]` at `gate`.
2. Take over `browser/Dockerfile`: its last line now ends with `--unsafe`, with which your service can tell Chromium to
   trust the gate's key. Only your service reaches that server.
3. In `settings.env`, set `MARCEL_KIT_GATE=http://gate` and add `MARCEL_KIT_GATE_ORDERS=/gate/orders`.
4. Start it with `docker compose --profile browser up -d --build`.

## What is not built yet

- OAuth sign-in, as in "sign in with Google". A connector can declare it, but its tools answer "not
  connected" for now.
- Using the service as a custom connector in claude.ai, which needs the MCP sign-in standard (OAuth 2.1,
  story KIT-7). Claude Code works with a personal token. Claude Desktop has not been tried.
- Ready-made connections such as weather, calendars and mail (story KIT-6). For now you write each
  connection yourself.
- Asking a parent to approve a child's connection.
