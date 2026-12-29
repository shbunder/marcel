# marcel-kit: the connection kit

`marcel-kit` is a Python package for building a family's own connection service: the program that gives
Marcel and Claude tools such as "look up a film" or "add a line to the notes". The service is an MCP
server, so any MCP client can use it. Extra information for Marcel is sent in metadata that other
clients ignore.

With the kit you declare connectors and their tools and serve them over MCP. It checks the caller and
every answer, stores each member's sign-ins, provides the web interface behind the app's connection
screens, runs each connector's own background tasks on a clock, and supports personal tokens for
Claude Code.

To make your own service, start with the guide
[Make your family's connection service](../../docs/make-your-family-service.md). It uses `template/`, a
small working service with tests, a `Dockerfile` and a `compose.yml`. This page is the reference.

`made_up_family/` is a made-up family in Gent built with the kit: its mail, calendar, files, shopping
list and the rest keep what Marcel does. Marcel's real-model checks run against it (see
[the quality gates](../../docs/quality-gates.md)).

## Declaring tools

```python
from pathlib import Path
from typing import TypedDict
from marcel_kit import Connector, serve

media = Connector(
    'media',
    'Films and series: look one up, ask for one',
    for_='everyone',
    main=True,
    png=Path(__file__).with_name('media.png'),
)


class Found(TypedDict):
    titles: list[str]


class Requested(TypedDict):
    title: str


@media.tool(read_only=True, summary='I look up which films are here or on their way')
def media_search(title: str) -> Found:
    """Find films whose title contains the given words. To ask for one, call media_request."""
    ...


@media.tool(read_only=False, summary='I ask for a film', ask='Request {title} for the family?', button='Request')
def media_request(title: str) -> Requested:
    """Ask for a film that is not here yet."""
    ...


service = serve('our-family', media, kit=1)
```

- A connector is what a member switches on in the app. It has one audience, one sign-in and its own
  tools, and it can be in its own module. `serve` takes the family's connectors in the order the app
  shows them and checks the rules that apply across connectors.
- `png` is the connector's icon: a PNG file in the connector's own folder, as a path. Every connector
  must have one. Any MCP client gets it as the standard `icons` (see "What a client receives"). Keep it small,
  such as 128 by 128 pixels and a few kilobytes: newer clients (MCP 2026-07-28) get it whole with every
  answer, older ones once, when they connect. The iPhone app shows the SF
  Symbol named by `icon` instead. Do not export an SF Symbol as the PNG: Apple's licence limits where they
  may be used.
- `read_only` has no default. A read-only tool runs without asking. A tool that changes
  something (`read_only=False`) must have `ask` (the question, with `{argument}` blanks and
  `[optional parts]`) and `button` (the words on the yes button); a read-only one may not.
  The type checker points at either mistake, and without them the service does not start.
- Other words for a changing tool: `may_stand` (may "yes, and do not ask again" be offered),
  `destructive` (True unless said otherwise, the careful side, as in MCP) and `idempotent`.
  `open_world` (whether it reaches outside the family) and `title` fit both kinds;
  `own_source` and `starts_loaded` only a read-only one.
- `own_source=True` says that a tool reads only what is the member's own: their mail, calendar or notes.
  Once a turn has read text from outside, Marcel asks before any other `open_world` read, because a web
  address or a search can carry private text out. A tool with `own_source=True` is read without asking,
  also in a job. Its answers still count as text from outside, so keep `open_world=True` for mail and
  shared calendars. Never declare it on a tool that opens an address or searches a place the AI picks,
  such as a web page, a web search or a link in a mail. Left out, Marcel asks.
- The AI reads the docstring, and the member sees the `summary`.
- Every answer is checked against the return type (a `TypedDict` or a pydantic model) before it is sent.
  If it doesn't match, the caller gets an error that says where, without the value itself. For a tool
  that changes something, the error adds that the change may already have happened.

The rules, checked the moment a connector or tool is declared, and by `serve` for the whole service:

| What | Rule |
|---|---|
| Service | `kit=1` (the only version so far) |
| Connector id | lowercase letters, digits and `_`, starts with a letter, at most 32 characters, unique in the service |
| Connector | one-line description; `for_` is `everyone`, `adults`, `owner` or `children-with-permission`; at most one `main` connector; at most 10 tools |
| Connector's `png` | a file that is there and is a PNG |
| Tool name | `<connector>_<verb>`, unique in the service |
| Summary | one line, at most 160 characters, starts with "I " (in Dutch, "Ik ") |
| `Words` | `en=`, `nl=` or both; the rules of the text hold for each language |
| Docstring | not empty |
| Answer | a `TypedDict` or a pydantic model |
| `ask` | at most 200 characters; `{blanks}` name the tool's own arguments; `[optional parts]` in pairs, not nested |
| `button` | at most 3 words and 24 characters; not a negation ("No", "Cancel", "Don't ...") |
| Starts loaded | at most one reading tool in the whole service |
| Own source | only a reading tool |
| `helper` | `tool` lowercase letters, digits and `_`, starts with a letter, not the name of another tool; a description and a `how`; `ends` one of the connector's reading tools |

### Words in English and Dutch

A text the connection screens show is a plain `str`, the same for every member, or `Words(en='Calendar', nl='Agenda')`.
That goes for a connector's `name` and `description`, a field's `label`, `help` and `example`, a list's `label`,
`help`, `value`, `value_help` and `example`, and a tool's `summary`. The screens show the language the request's
`Accept-Language` header wants most; when `Words` has none of its languages, or there is no header, the first one given.

Everything sent over MCP, which the AI reads, is in one language: the first one given, and the kit's own sentences in
English. `ask`, `button`, docstrings and the reason of a `SignInRefused` are plain texts.

### Steps for a helper

A connector whose tools are small steps, such as clicking in a browser, is not for a conversation: its answers would
fill it. Declare it with `helper=`, and Marcel sees one tool in place of the steps. When the AI calls that with a goal,
marcel-agent starts a second, short conversation that has only these steps. Another MCP client sees ordinary tools.

```python
from marcel_kit import Connector, Helper

browser = Connector(
    'browser',
    'A browser for public web pages',
    for_='adults',
    png=Path(__file__).with_name('browser.png'),
    helper=Helper(
        tool='browse',
        description='Have a browser do something on public web pages. Give the goal in full.',
        how='A page is given as its outline: act on something by its ref.',
        ends='browser_close',
    ),
)
```

- `tool` and `description`: the one tool Marcel sees. Its name may not be that of another tool of the service.
- `how`: what the helper is told of the steps.
- `ends`: the reading tool of this connector, without arguments, that ends a task. marcel-agent calls it before and
  after every task; the helper does not get it.

A tool that returns a `Picture(address=..., png=...)` gives the AI the picture itself, with the address beside it.

### The browser

`marcel_kit.browser.browser()` is such a connector, ready to add to a service: it reads public web pages and clicks
around in them, without signing in. It needs the extra `marcel-kit[browser]`, a Playwright server
(`MARCEL_KIT_BROWSER`) and the gate (`python -m marcel_kit.gate`, `MARCEL_KIT_GATE`). The gate is a small web proxy
that looks up each name itself and connects only to public addresses. It opens the encrypted traffic with a key of its
own, checks each site's certificate, and holds back everything that is more than a plain read. The template's `compose.yml` puts both in place,
on networks where the gate is Chromium's only way out. The guide says
[how to add it](../../docs/make-your-family-service.md#a-browser-for-web-pages).

Each member's task has a Chromium of its own with an empty profile. It is closed at the end of the task, or after 30
minutes without a step, and nothing is kept. A click that would send something, with a form or by the page's own
code, is refused; `browser_send` does it again after the member's yes, and the gate lets one sending through, only when
it is exactly what the member was shown. What nobody clicked for, or what is for another site, is refused without a
question, and the answer's `held` says so. Where the page or the sending shows an amount or a way to pay, nobody is
asked: the browser does not order. The service gives the gate its orders over a socket they share
(`MARCEL_KIT_GATE_ORDERS`), which Chromium's container must not have.

## Running a service

`service.app()` is one web app with:

- `/mcp`: every tool, over MCP (streamable HTTP), for accepted callers only (see "Who is calling").
- `/mcp/<connector>`: only that connector's tools. A Claude user adds just the connectors they want.
- `/connections`: the app's connection screens (see "Sign-ins" below). Not MCP, so the AI cannot reach it.
- `/health`: answers `{"status": "ok"}`, and with background tasks, how each one went (see "Background tasks").

```
uv run uvicorn --factory example.service:service.app --host 127.0.0.1 --port 7430
```

## Who is calling

Every call needs a bearer token that the service accepts. Without a valid one, the response is 401 and no
tool runs. Only `/health` works without a token. The service accepts two kinds, both set in its
environment:

| Setting | What it holds |
|---|---|
| `MARCEL_KIT_AGENT_KEYS` | marcel-agent's public key set, exactly as marcel-agent publishes it at `/.well-known/jwks.json`. With it, the service accepts marcel-agent's notes. |
| `MARCEL_KIT_PERSONAL_TOKENS` | For a member's own Claude Code or Claude Desktop: `{"sha256:<hex>": {"member": "ann", "role": "owner"}}`, the SHA-256 of each token, so the setting holds nothing a caller could send (the token itself in place of `sha256:<hex>` still works). The client sends the token as `Authorization: Bearer <token>`. |

If neither is set, the service rejects every call. If a setting can't be read, the service does not start.

**marcel-agent's note** is a standard JSON Web Token, signed with Ed25519 (EdDSA). It names the
member (`sub`) and their `role`, is for this service (`aud`: the name given to `serve(...)`),
comes from `marcel-agent` (`iss`), and runs out a minute after it was made (`exp`). marcel-agent
makes a new one for every call. The service rejects a note that has expired, was changed, misses one of
these fields, is for another service, or is signed with another key. Because the public key is a setting,
the service does not need to reach marcel-agent, and you can start the two in any order.

**A tool learns who is calling** by taking a parameter typed `Caller`:

```python
from marcel_kit import Caller


@notes.tool(read_only=False, summary='I add a line to the family notes', ask='Add "{line}"?', button='Add it')
def notes_add(line: str, caller: Caller) -> Added:
    """Add one line at the end of the family notes."""
    ...  # caller.member is the member's id, caller.role their role
```

The kit fills in this parameter for every call and hides it from the AI. In your own tests you can call
the tool as a normal function and pass a `Caller` yourself. The parameter can't be used as a blank in
`ask`.

**A tool runs only for a member the connector is for**, with or without a sign-in. An `owner` connector's
tools refuse anyone but the owner; an `adults` or `children-with-permission` connector's tools refuse
a child (asking a parent is not built yet). The tool does not run, and the answer is the same
plain refusal as for a connection that is not on (see "Not connected" below), for example `Admin
is for the owner only. Nothing was done.` The tool list still shows every tool to everyone:
marcel-agent leaves out the ones a member may not have, and a refused call does nothing.

**Personal tokens** are made, listed and removed with a command, run where the service's
settings are (in its container: `docker compose exec family-kit /app/.venv/bin/python -m ...`):

| Command | What it does |
|---|---|
| `python -m marcel_kit.tokens new <member> <role>` | Makes a random token (32 bytes) and prints it once, with the whole new `MARCEL_KIT_PERSONAL_TOKENS='...'` line to put in `.env.local` in place of the old one |
| `python -m marcel_kit.tokens list` | Each token's member, role and fingerprint (the first 8 characters of its SHA-256), never the token |
| `python -m marcel_kit.tokens remove <member>` | Prints the line without any of that member's tokens |
| `python -m marcel_kit.tokens hash` | Prints the line with each token replaced by its hash, for a setting written before the command wrote hashes; the tokens keep working |

The command does not write any file. Put the line in place yourself and restart the service. It contains
only the SHA-256 of each token, so nobody can use a leaked `.env.local` or backup to call the service
with a personal token. `<member>` is the id
marcel-agent's `members list` shows; `<role>` is `owner`, `parent`, `member` or `child`.

Not yet: sign-in by the MCP authorization standard for claude.ai (KIT-7).

## Sign-ins

A connector can declare what each member needs to sign in. In the app, each connector appears as one
connection, with the connector's description and audience.

```python
from marcel_kit import Field, Form, SignIn, SignInRefused


def icloud_check(sign_in: SignIn) -> None:
    if not icloud_accepts(sign_in['apple_id'], sign_in['password']):  # your own code
        raise SignInRefused('iCloud did not accept that password')


icloud = Connector(
    'icloud',
    'Your iCloud calendar and mail',
    for_='adults',
    name='iCloud',
    png=Path(__file__).with_name('icloud.png'),
    icon='calendar',
    sign_in=Form(
        fields=[
            Field('apple_id', 'Apple ID', 'The email you sign in to Apple with', example='name@icloud.com'),
            Field(
                'password',
                'App password',
                'Not your Apple password: one made for Marcel',
                link='https://account.apple.com',
                secret=True,
            ),
        ],
        check=icloud_check,  # optional: tried before the values are kept
        switched_off=icloud_forget,  # optional: called with (caller, forget) after switching off
    ),
)


@icloud.tool(read_only=True, summary='I read your calendar')
def icloud_calendar(day: str, sign_in: SignIn) -> Events:
    """The member's events on one day."""
    ...  # sign_in['apple_id'], sign_in['password']: this member's own
```

- **Kinds.** Left out: no sign-in. `Form(fields=[...])`: fields the member fills in, in the app.
  `OAuth(authorize_url, token_url, scopes=[...])`: declared only, for now; its tools say "not connected".
- **A field** has a `name` (lowercase letters, digits and `_`), a one-line `label` and `help`, an
  optional `link` to a page on how to get one (`https://` only), `secret` (shown as dots, never
  sent back) and `per`: `'member'` (each member's own, the default) or `'family'` (one setting for
  the whole family, which only the owner gives).
- **A field's `example`** is optional greyed text the empty field shows ("name@icloud.com"): one
  line, at most 80 characters. A secret field may not have one: an example of a secret invites a
  real one.
- **A connector's `name`** is what the member calls it ("iCloud"). Left out, it is made from the id.
- **A connector's `icon`** is optional: the name of an Apple SF Symbol the app shows for it
  ("calendar", "envelope.badge"). Lowercase letters, digits and dots, at most 64 long. The kit does
  not check that Apple has the symbol; for a missing or unknown one the app shows a plain plug.
- **A tool is handed the sign-in** by taking a parameter typed `SignIn`, the same way as `Caller`:
  the AI never sees it. The values are the calling member's own and the family's settings. Only a
  connector with a form or a list (see "Lists") may have such a tool.
- **Not connected.** When the member's connection is not on (including a connector they may not
  have, with or without a sign-in), no tool of the connector runs. The
  answer is an MCP error with a sentence the AI can pass on, ending "Nothing was done.", for
  example `ben has not connected iCloud yet. They can switch it on in the Marcel app. Nothing was
  done.` Its `_meta` holds `marcel/notConnected`: `{"connection": "icloud", "state": "off",
  "stopped": null}`.
- **Stopped working.** A tool raises `SignInRefused('the password was refused')` when the outside
  refuses the values. The kit marks the member's sign-in as stopped, with the time and that
  reason, and answers as above. Until the member signs in again, the connector's tools do not run.
  The mark is set only while the sign-in is still the one the call was given: a member who signed in
  again while the call was going keeps the new sign-in on, and the call's answer says so.

### The client

A connector can have a client: your own Python code that talks to the outside service. The kit builds a
new one for each call, for the member who is calling, and passes it to every tool with a parameter of that
type. The AI does not see it.

```python
@dataclass
class ICloud:
    apple_id: str
    password: str

    @classmethod
    def from_sign_in(cls, sign_in: SignIn) -> 'ICloud':
        return cls(sign_in['apple_id'], sign_in['password'])

    def events(self, day: str) -> list[Event]: ...  # many more methods than tools, as you like


icloud = Connector(
    'icloud', 'Your iCloud calendar', for_='adults', png=..., sign_in=Form(...), client=ICloud.from_sign_in
)


@icloud.tool(read_only=True, summary='I read your calendar')
def icloud_calendar(day: str, icloud: ICloud) -> Events:
    """The member's events on one day."""
    return {'events': icloud.events(day)}
```

- `client` needs a return type, because the kit uses it to match the tools' parameters. That rules out a
  `lambda`. It can be the class itself, and it can be async. If it isn't async it runs in a worker
  thread, so a slow sign-in does not block other calls.
- A tool that asks for another connector's client, which its own connector does not build, is
  refused by `serve`: the AI would otherwise be asked to fill it in.
- With a sign-in it takes the member's `SignIn`; without one it takes nothing (a weather client
  built from the family's settings, say).
- `SignInRefused` raised while building or using it stops the member's connection, as from a tool.
- A form's `check` may ask for the client instead of the `SignIn`: then opening the client is the
  check.
- Make tools only for what a member would ask for; the client can have more methods than that. Two
  connectors can use the same client, for example for iCloud with a password and for a published calendar
  link.

### Lists

A connector can also keep lists: settings a member changes after connecting, each entry a name and
a value. Each member has their own entries (school, club, work); no one else sees or changes
them. Adding, renaming and removing an entry never switches the connection off.

```python
def calendar_answers(entry: Entry) -> None:
    """Tried on each new entry, before it is kept."""
    if not link_answers(entry.value):  # your own code
        raise SignInRefused(f'The calendar could not be read: {entry.name} did not answer')


ics = Connector(
    'ics_calendar',
    'Calendars you subscribe to with a link',
    for_='everyone',
    name='Calendars',
    png=Path(__file__).with_name('ics_calendar.png'),
    lists=[
        Entries(
            'calendars',
            'Calendars',
            'Calendars you subscribe to with a link',
            value='Link',
            value_help='The .ics or webcal address of the calendar',
            secret=True,
            check=calendar_answers,
        ),
    ],
)


@ics.tool(read_only=True, summary='I read the calendars you subscribe to')
def ics_calendar_events(day: str, sign_in: SignIn) -> Events:
    """The events on one day in the member's calendars."""
    ...  # for entry in sign_in.entries('calendars'): entry.name, entry.value
```

- **A list** has an `id` (lowercase letters, digits and `_`), a one-line `label` and `help`, and
  the label of its entries' `value` ("Link"), with optional `value_help`, `example` and `link` as for
  a field. A `secret` value is kept encrypted, never sent back, and may not have an example.
- **`check`** is called with each new `Entry` (its `id`, `name` and `value`) before it is
  kept, and raises `SignInRefused('why')` to refuse it: the app shows the reason, and nothing is
  kept. A renamed entry is not checked again; its value did not change.
- **A tool is handed the entries** in its `SignIn`: `sign_in.entries('calendars')` gives the
  calling member's entries, in the order they were added. The `client` is built from the same `SignIn`, so with lists it takes one argument even without a
  sign-in.
- **Without a sign-in**, the connection is on once one of the member's lists has an entry, and off
  while they are all empty. With a sign-in, the lists are extra: the
  connection is on once the member has signed in.
- An entry's name is 1 to 60 characters on one line, and unique among the member's entries in
  that list.

### States

| State | Means |
|---|---|
| `on` | No sign-in needed (and, with lists, one has an entry), or every field is given |
| `off` | The member can switch it on by signing in, or by adding an entry to a list (an OAuth connection is always `off`, for now) |
| `stopped` | The member's sign-in stopped working; `stopped` says when and why |
| `waiting-for-owner` | A family setting is not given yet, and only the owner gives it |
| `owner-only` | The connector is for the owner, and the caller is not |
| `not-for-children` | The caller's role is `child`, and the connector is for adults or for children with a parent's permission (asking a parent is not built yet) |

### Where they are kept

In the service's own data folder, under `sign-ins/`: one file per member, named by a SHA-256
hash of the member's id, and one named `family` for the family settings. A member's list entries are kept
in their own file. Each file is encrypted
whole with Fernet (AES with a check that it was not changed, from the `cryptography` library),
readable only by the service's own user. The service does not keep sign-ins in memory between calls.

| Setting | What it holds |
|---|---|
| `MARCEL_KIT_SECRET_KEY` | The family's key. Make one with `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and keep a copy: without it the kept sign-ins cannot be read, and everyone signs in again. |
| `MARCEL_KIT_DATA` | The service's data folder, for example a volume mounted at `/data` |

A service with a form sign-in, a list, a background task or a tool that takes a `Folder` does not
start without both. A key that is not a Fernet key stops
the start too.

**When the key changed** and no longer opens a member's file, nothing is done and no answer names
the file or the folder. A tool answers `Vault cannot read its kept sign-ins: the service's key
changed. The owner needs to set it back, or everyone signs in again. Nothing was done.` The
connection screens answer 500 `{"error": "The service cannot read its kept sign-ins: the
service's key changed. The owner needs to set it back, or everyone signs in again."}`. The
server's log (logger `marcel_kit`, level error) holds the file's full path.

**One unreadable file** (an empty one, after a power cut, say) leaves out only its member: the other
members' tasks still run, and the server's log names the file's full path, never its content.

### Backing them up

`python -m marcel_kit.backup <copies> --stamp-in <backups> --name <name> [--keep 14]`, run where the
service's settings are, first checks that `MARCEL_KIT_SECRET_KEY` opens every file under `sign-ins/`. If
it cannot open one, the command copies nothing, says how many it could not open (on standard error), and
exits with 1. Otherwise it copies the data folder and the key into `<copies>/<day>/data` and
`<copies>/<day>/key` (mode 700 and 600). The copy is made beside it and takes the day's place only
when whole, and only the newest `--keep` days stay. Last, it touches `<backups>/<name>.last-backup`,
the stamp marcel-agent watches (OPS-8). A run that fails touches no stamp. How to run it on the home
server: [A nightly backup](../../docs/make-your-family-service.md#a-nightly-backup).

### The connection screens

Plain web requests with JSON, outside MCP. marcel-agent relays them from the app with its signed
note for the member, and a member's own Claude can use their personal token. The member is always taken
from the note or token. Without a valid one, the response is 401.

The `Accept-Language` header picks the language of the kit's own sentences, English or Dutch (English when it asks for
neither), and of the texts declared with `Words`.

| Request | Body | Answer |
|---|---|---|
| `GET /connections` | | 200 `{"connections": [<connection>, ...]}`, in the order the connectors are declared |
| `POST /connections/<id>/sign-in` | `{"values": {"apple_id": "...", "password": "..."}}` | 200 `{"connection": <connection>}`, or 422 `{"refused": "iCloud did not accept that password"}` |
| `POST /connections/<id>/switch-off` | `{"forget": true}` (`{}` means do not forget) | 200 `{"connection": <connection>}` |
| `POST /connections/<id>/lists/<list>/entries` | `{"name": "Work", "value": "https://..."}` | 200 `{"connection": <connection>}`, or 422 `{"refused": "<the check's reason>"}` |
| `POST /connections/<id>/lists/<list>/entries/<entry>/rename` | `{"name": "Office"}` | 200 `{"connection": <connection>}` |
| `POST /connections/<id>/lists/<list>/entries/<entry>/remove` | `{}` | 200 `{"connection": <connection>}` |

Every other refusal is `{"error": "<what is wrong>"}`: 400 for a body that does not fit (not a
JSON object, values that are not text, fields missing or extra, a connection without a form),
403 for a connection the member may not have, 404 for a connection, list or entry that does not exist (another member's entry does not
exist for this member), 400 also for an entry name that is empty, too long, on more than one line
or already taken, or an empty value, 500 when the
service's key cannot open the member's kept sign-ins (see "When the key changed"). The values must
be exactly the fields the member is shown. The owner is also shown the family fields.

A `<connection>`:

```json
{
  "id": "icloud",
  "name": "iCloud",
  "description": "Your iCloud calendar and mail",
  "for": "adults",
  "icon": "calendar",
  "state": "stopped",
  "stopped": {"at": "2026-12-14T09:30:00+00:00", "reason": "the password was refused"},
  "reads": [{"tool": "icloud_calendar", "summary": "I read your calendar"}],
  "writes": [],
  "signIn": {
    "kind": "form",
    "fields": [
      {"name": "apple_id", "label": "Apple ID", "help": "The email you sign in to Apple with",
       "example": "name@icloud.com", "link": null, "secret": false, "per": "member"}
    ]
  },
  "lists": []
}
```

A list in `lists`:

```json
{
  "id": "calendars",
  "label": "Calendars",
  "help": "Calendars you subscribe to with a link",
  "value": {"label": "Link", "help": "The .ics or webcal address of the calendar",
            "example": null, "link": null, "secret": true},
  "entries": [
    {"id": "1f0c9a2b7d3e", "name": "Work", "value": null},
    {"id": "8b41d0e6a95c", "name": "Club", "value": null}
  ]
}
```

An entry's `value` is null when the list's values are secret. A member the connector is not for
is shown its lists without entries.

`signIn` is `{"kind": "none"}`, `{"kind": "oauth"}` or the form as above. `stopped` is null
unless the state is `stopped`. `icon` and a field's `example` are null when not declared. No answer ever holds a value a member gave in a sign-in, or the value of an entry in a secret list.

Switching off removes the member's values and entries (the owner's removes the family settings
too, which switches the connection off for everyone) and then calls `switched_off(caller, forget)`
if the form has one. Signing in again replaces the values and clears a stop; the entries stay.

## Background tasks

A connector can have its own work that runs in the background, such as fetching the news every half
hour or a member's bank transactions once a night. It is the connector's own: it never shows in
Marcel's job list, and the AI never sees it.

```python
from pathlib import Path
from marcel_kit import Connector, Folder, TaskFailed

news = Connector('news', 'The headlines of the day', for_='everyone', png=Path(__file__).with_name('news.png'))


@news.every('30m')
def news_refresh(folder: Folder) -> None:
    headlines = fetch_headlines()  # your own code
    if headlines is None:
        raise TaskFailed('the news site did not answer')  # these words show in /health
    folder.write('headlines.json', headlines)


@news.tool(read_only=True, summary='I read the headlines')
def news_headlines(folder: Folder) -> Headlines:
    """The headlines, as last fetched."""
    return folder.read('headlines.json') or {'headlines': []}
```

**How often.** `'30m'` or `'2h'`: every so many minutes or hours. `'daily 03:00'`: once a day at
that time on the family's clock. The family's clock is in the time zone the setting
`MARCEL_KIT_TIMEZONE` names, such as `Europe/Brussels`; left out, UTC. A name the kit does not
know stops the start.

**For whom.** On a connector with a sign-in or lists, the task runs once for each member whose
connection is on, among the members the service has met (a member is met on their first call to a
tool or the connection screens). On any other connector it runs once for the family.

**What it is handed.** A task takes only what the kit hands it, by type, as a tool does: its
`Folder`, the connector's client, and for a member's task the `Caller` and their `SignIn`. A task
for the family takes no `Caller` and no `SignIn`. A task's name starts with its connector's id, as
a tool's does. A plain (not async) task runs in a worker thread.

**Where it keeps things.** A `Folder` is the connector's data folder, in the service's data folder
under `connectors/<connector>/`: the member's own on a connector with a sign-in or lists, the
family's otherwise. Tasks and tools that take a `Folder` get the same one, so a tool reads what
the task fetched. `folder.read(name)` and `folder.write(name, value)` keep one JSON value under a
plain file name, written whole or not at all; `folder.path` is the folder itself, for anything
else. Folders and files are readable by the service's own user alone, and are not encrypted.
Switching a connection off removes the member's folder; a run still going then fails to write,
so nothing comes back.

**When it runs.** The kit looks once a minute. A task runs when the service starts (for a member,
within a minute of connecting), then on its clock. One run at a time for each task and member: a
run still going when the next is due is skipped, and that is noted in `/health` and in the
server's log. A run missed while the service was down runs once at the start, however many were
missed, and so does a run cut off because the service stopped. A plain task still going when the
service stops is not waited for, but its thread is: Docker stops the program after 10 seconds.
A member's task that raises `SignInRefused` stops the member's sign-in, as a tool does.

**After a hard stop** (killed, out of memory, a power cut) a run that was cut off is made up once,
at the next start. If that run is cut off by a hard stop too, it counts as failed and waits for its
next time, because the task itself may be what brings the service down. Another task that was
running at both hard stops is marked as failed too: the kit cannot tell which one caused them.

**When it fails.** Raise `TaskFailed('the bank did not answer')` to say why in words: `/health`
shows them. Any other error shows only its kind, `ConnectionError (the details are in the
service's log)`, because its message may hold a secret (a library's error often names the whole
link, a token included). The server's log has every error whole.

**What `/health` shows.** A row per task, and for a member's task, per member whose connection is
on or stopped:

```json
{"status": "ok", "tasks": [{"connector": "bank", "task": "bank_fetch", "every": "daily 03:00",
  "member": "ann", "lastRun": "2026-12-19T03:00:00+01:00", "lastSuccess": "2026-12-18T03:00:00+01:00",
  "lastError": {"at": "2026-12-19T03:00:00+01:00", "error": "the bank did not answer"},
  "failedInARow": 1, "lastSkipped": null}]}
```

`member` is `null` for the family's task. The words of a `TaskFailed` or `SignInRefused` are one
line of at most 300 characters, with every value the member gave in a sign-in or a list replaced
by `•••`. `/health` answers anyone, so never put a secret the kit cannot know (such as a token the
bank gave) in those words. What `/health` shows is kept in `tasks.json` in the data folder, so it
is the same after a restart. A row stays while the member's connection is on, or stopped by the
outside; it goes when they switch it off.

## What a client receives

- Standard MCP: the tool's `title`; `readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint` (all four always sent); `outputSchema` and structured answers; and each
  address's `instructions`: one line per connector there, its name and description.
- Also standard: `icons` in serverInfo, the PNG of the address's connector, as a `data:` address, so
  there is nothing more to fetch. `/mcp` sends that of the `main` connector, or without one, of the first.
- In the tool's `_meta`: `marcel/summary`, `marcel/group`, `marcel/for`, `marcel/startsLoaded`,
  for a reading tool declared so `marcel/ownSource` (true; otherwise it is not sent),
  and for a writing tool `marcel/asks`, `marcel/button`, `marcel/mayStand`. Yes/no as JSON true/false.
- The service's description, in the `experimental` capability under `marcel/kit`:
  `{"kit": 1, "groups": [{"id", "description", "for", "main", "optIn"}]}`. Each connector address
  describes only its own connector. A connector for a helper also has `"helper"`: `{"tool", "description", "how",
  "ends"}`.

## Checking a service

From a family's own tests:

```python
from marcel_kit.testing import check
from service import service


def test_every_tool_follows_the_kits_rules():
    check(service)
```

The check starts the service in-process, lists its tools over MCP at every address exactly as a
client would, and checks every rule above on what arrives. A new tool is checked without anyone
writing a test for it. `marcel_kit.testing.connect(service, '/mcp/media')` gives a real MCP
client for tests of your own. Both call the service as its owner; `connect(..., caller=Caller('ben',
'member'))` calls as someone else. The service is given a personal token for that caller, so
the calls go through the real door. `running(service, caller=...)` gives a web client for
`/connections`, sending that caller's token. Sign-ins are kept in a fresh folder that is removed
afterwards; pass the same `keep=Keep(folder, key)` to both to sign in and then call a tool.

Background tasks run only on a clock the test gives, so a check never reaches the outside.
`StandInClock(datetime(..., tzinfo=ZoneInfo('Europe/Brussels')))` starts at that time and moves
only when the test calls `await clock.advance(timedelta(minutes=30))`, which runs everything due
on the way. Pass it as `running(service, keep=keep, clock=clock)` or `connect(..., clock=clock)`.

## Working on the kit

| Command | What it does |
|---|---|
| `make install` | Install the pinned libraries, and the Chromium the browser's tests open |
| `make check` | Format, lint, types, tests with branch coverage (at least 95%) |
| `make fmt` | Format and auto-fix |
| `make check-browser` | Try the template's browser and gate in Docker: that Chromium reaches nothing but the gate. Not part of `make check`; opens `https://example.com` |
| `make run-example` | Serve the example service at `http://127.0.0.1:7430/mcp` (set `MARCEL_KIT_AGENT_KEYS` or `MARCEL_KIT_PERSONAL_TOKENS` first, or it lets no one in, and `MARCEL_KIT_SECRET_KEY` and `MARCEL_KIT_DATA` for its vault) |

`example/service.py` is a tiny family service (two connectors for the family, a reading and a
writing tool each, an owner-only connector whose tool says who asked, and a vault each member signs
in to with a form: a pretend outside service that accepts one test password; nothing outside). The kit's tests run against it.

`template/` is what a family copies: its own project, with a `pyproject.toml` that takes the kit
from this repository by git tag. It is not part of the kit's package or its gates, apart from
formatting and lint. `tests/test_template.py` copies it to a fresh folder, points its kit at this
folder, installs it with `uv sync --offline` and runs its own tests (about 5 seconds). That one test
is left out of mutation testing: it runs in a separate program, so it could never see a planted bug.
