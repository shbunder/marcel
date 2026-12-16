# marcel-kit: the connection kit

A Python package a family uses to build its own connection service: the program that gives
Marcel (and Claude) tools such as "look up a film" or "add a line to the notes". The service is
an ordinary MCP server, so any MCP client can use it. Marcel's own needs ride along in places
other clients ignore.

What it does today: declare tools, serve them, check every answer, check a whole service
(KIT-1), let in only calls that say who is calling (KIT-2), and keep each member's sign-ins,
with a small web interface for the app's connection screens (KIT-4), and a template a family
copies to start its own service, with personal tokens for Claude Code (KIT-5). A service is a
list of connectors, each with its own tools and, if it likes, its own client (KIT-10).

**Making your family's own service?** Start with the guide:
[Make your family's connection service](../../docs/make-your-family-service.md). It copies
`template/`, a small working service with its own tests, `Dockerfile` and `compose.yml`.

## Declaring tools

```python
from typing import TypedDict
from marcel_kit import Connector, serve

media = Connector('media', 'Films and series: look one up, ask for one', for_='everyone', main=True)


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

- A **connector** is what a member connects: one audience, one sign-in, its own tools. It is
  built on its own, in its own module if you like. `serve` lists the family's connectors, in the
  order the app shows them, and checks the rules that span them.
- `read_only` has no default. A read-only tool runs without asking. A tool that changes
  something (`read_only=False`) must have `ask` (the question, with `{argument}` blanks and
  `[optional parts]`) and `button` (the words on the yes button); a read-only one may not.
  The type checker points at either mistake, and without them the service does not start.
- Other words for a changing tool: `may_stand` (may "yes, and do not ask again" be offered),
  `destructive` (True unless said otherwise, the careful side, as in MCP) and `idempotent`.
  `open_world` (whether it reaches outside the family) and `title` fit both kinds;
  `starts_loaded` only a read-only one.
- The docstring is what the AI reads. The `summary` is what the member reads.
- The return type (a `TypedDict` or a pydantic model) is the shape of the answer. Every answer
  is checked against it before it leaves. A wrong answer becomes an error that says where it is
  wrong, never the value, and for a writing tool, that the change may already have happened.

The rules, checked the moment a connector or tool is declared, and by `serve` for the whole service:

| What | Rule |
|---|---|
| Service | `kit=1` (the only version so far) |
| Connector id | lowercase letters, digits and `_`, starts with a letter, at most 32 characters, unique in the service |
| Connector | one-line description; `for_` is `everyone`, `adults`, `owner` or `children-with-permission`; at most one `main` connector; at most 10 tools |
| Tool name | `<connector>_<verb>`, unique in the service |
| Summary | one line, at most 160 characters, starts with "I " |
| Docstring | not empty |
| Answer | a `TypedDict` or a pydantic model |
| `ask` | at most 200 characters; `{blanks}` name the tool's own arguments; `[optional parts]` in pairs, not nested |
| `button` | at most 3 words and 24 characters; not a negation ("No", "Cancel", "Don't ...") |
| Starts loaded | at most one reading tool in the whole service |

## Running a service

`service.app()` is one web app with:

- `/mcp`: every tool, over MCP (streamable HTTP), behind the door (below).
- `/mcp/<connector>`: only that connector's tools. A Claude user adds just the connectors they want.
- `/connections`: the app's connection screens (see "Sign-ins" below). Not MCP, so the AI cannot reach it.
- `/health`: answers `{"status": "ok"}`.

```
uv run uvicorn --factory example.service:service.app --host 127.0.0.1 --port 7430
```

## Who is calling

Nothing reaches a tool without a bearer token the service accepts. A call without one, or with
a wrong one, is answered 401 before any tool runs. `/health` answers anyone. Two kinds are
accepted, both set in the service's environment:

| Setting | What it holds |
|---|---|
| `MARCEL_KIT_AGENT_KEYS` | marcel-agent's public key set, exactly as marcel-agent publishes it at `/.well-known/jwks.json`. With it, the service accepts marcel-agent's notes. |
| `MARCEL_KIT_PERSONAL_TOKENS` | For a member's own Claude Code or Claude Desktop: `{"sha256:<hex>": {"member": "ann", "role": "owner"}}`, the SHA-256 of each token, so the setting holds nothing a caller could send (the token itself in place of `sha256:<hex>` still works). The client sends the token as `Authorization: Bearer <token>`. |

Without either, no one gets in. A setting that cannot be read stops the start.

**marcel-agent's note** is a standard JSON Web Token, signed with Ed25519 (EdDSA). It names the
member (`sub`) and their `role`, is for this service (`aud`: the name given to `serve(...)`),
comes from `marcel-agent` (`iss`), and runs out a minute after it was made (`exp`). marcel-agent
makes a new one for every call. A note that is expired, for another service, from someone
else, signed with another key, changed, or missing any of those is refused. The public key is
given as a setting rather than fetched, so the service needs no network path to marcel-agent
and starts in any order.

**A tool learns who is calling** by taking a parameter typed `Caller`:

```python
from marcel_kit import Caller


@notes.tool(read_only=False, summary='I add a line to the family notes', ask='Add "{line}"?', button='Add it')
def notes_add(line: str, caller: Caller) -> Added:
    """Add one line at the end of the family notes."""
    ...  # caller.member is the member's id, caller.role their role
```

The kit fills it in for every call and leaves it out of what the AI sees, so the AI can neither
see nor choose it. The tool stays a plain function: in a family's own tests, pass a `Caller`
like any other argument. A question may not use it as a blank.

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

It writes no file; restart the service after changing the line. The line it prints holds each
token's SHA-256, never the token: the door hashes what a caller sends and compares that. A
leaked `.env.local` or backup then lets nobody in with a personal token. `<member>` is the id
marcel-agent's `members list` shows; `<role>` is `owner`, `parent`, `member` or `child`.

Not yet: sign-in by the MCP authorization standard for claude.ai (KIT-7).

## Sign-ins

A connector can say what each member signs in to it with. The connector is the connection: it already
has the description and audience the app shows, and it is what a member or Claude adds.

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
  connector with a form may have such a tool.
- **Not connected.** When the member's connection is not on (including a connector they may not
  have, with or without a sign-in), no tool of the connector runs. The
  answer is an MCP error with a sentence the AI can pass on, ending "Nothing was done.", for
  example `ben has not connected iCloud yet. They can switch it on in the Marcel app. Nothing was
  done.` Its `_meta` holds `marcel/notConnected`: `{"connection": "icloud", "state": "off",
  "stopped": null}`.
- **Stopped working.** A tool raises `SignInRefused('the password was refused')` when the outside
  refuses the values. The kit marks the member's sign-in as stopped, with the time and that
  reason, and answers as above. Until the member signs in again, the connector's tools do not run.

### The client

A connector may name a **client**: how the service reaches the outside, as plain Python. The kit
builds it for each call, for the member who is calling, and hands it to any tool that asks for it
by its type. The AI never sees it, and it is never kept from one call (or member) to the next.

```python
@dataclass
class ICloud:
    apple_id: str
    password: str

    @classmethod
    def from_sign_in(cls, sign_in: SignIn) -> 'ICloud':
        return cls(sign_in['apple_id'], sign_in['password'])

    def events(self, day: str) -> list[Event]: ...  # many more methods than tools, as you like


icloud = Connector('icloud', 'Your iCloud calendar', for_='adults', sign_in=Form(...), client=ICloud.from_sign_in)


@icloud.tool(read_only=True, summary='I read your calendar')
def icloud_calendar(day: str, icloud: ICloud) -> Events:
    """The member's events on one day."""
    return {'events': icloud.events(day)}
```

- `client` must say its return type: that is how a tool asks for it. A `lambda` has none and is
  refused. It may be the class itself, and it may be async. A plain one runs in a worker thread,
  so a slow sign-in holds up no other call.
- A tool that asks for another connector's client, which its own connector does not build, is
  refused by `serve`: the AI would otherwise be asked to fill it in.
- With a sign-in it takes the member's `SignIn`; without one it takes nothing (a weather client
  built from the family's settings, say).
- `SignInRefused` raised while building or using it stops the member's connection, as from a tool.
- A form's `check` may ask for the client instead of the `SignIn`: then opening the client is the
  check.
- Not every method of a client becomes a tool. A tool is one of the few things a member would
  ask for. One client may serve two connectors (iCloud with a password, and a published calendar
  link, say).

### States

| State | Means |
|---|---|
| `on` | No sign-in needed, or every field is given |
| `off` | The member can switch it on by signing in (an OAuth connection is always `off`, for now) |
| `stopped` | The member's sign-in stopped working; `stopped` says when and why |
| `waiting-for-owner` | A family setting is not given yet, and only the owner gives it |
| `owner-only` | The connector is for the owner, and the caller is not |
| `not-for-children` | The caller's role is `child`, and the connector is for adults or for children with a parent's permission (asking a parent is not built yet) |

### Where they are kept

In the service's own data folder, under `sign-ins/`: one file per member, named by a SHA-256
hash of the member's id, and one named `family` for the family settings. Each file is encrypted
whole with Fernet (AES with a check that it was not changed, from the `cryptography` library),
readable only by the service's own user. Nothing stays in memory between calls.

| Setting | What it holds |
|---|---|
| `MARCEL_KIT_SECRET_KEY` | The family's key. Make one with `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and keep a copy: without it the kept sign-ins cannot be read, and everyone signs in again. |
| `MARCEL_KIT_DATA` | The service's data folder, for example a volume mounted at `/data` |

A service with a form sign-in does not start without both. A key that is not a Fernet key stops
the start too.

**When the key changed** and no longer opens a member's file, nothing is done and no answer names
the file or the folder. A tool answers `Vault cannot read its kept sign-ins: the service's key
changed. The owner needs to set it back, or everyone signs in again. Nothing was done.` The
connection screens answer 500 `{"error": "The service cannot read its kept sign-ins: the
service's key changed. The owner needs to set it back, or everyone signs in again."}`. The
server's log (logger `marcel_kit`, level error) holds the file's full path.

### The connection screens

Plain web requests with JSON, outside MCP. marcel-agent relays them from the app with its signed
note for the member; a member's own Claude can use their personal token. The note decides whose
connections they are, never the request. Without a note or token the door accepts, the answer is
401.

| Request | Body | Answer |
|---|---|---|
| `GET /connections` | | 200 `{"connections": [<connection>, ...]}`, in the order the connectors are declared |
| `POST /connections/<id>/sign-in` | `{"values": {"apple_id": "...", "password": "..."}}` | 200 `{"connection": <connection>}`, or 422 `{"refused": "iCloud did not accept that password"}` |
| `POST /connections/<id>/switch-off` | `{"forget": true}` (`{}` means do not forget) | 200 `{"connection": <connection>}` |

Every other refusal is `{"error": "<what is wrong>"}`: 400 for a body that does not fit (not a
JSON object, values that are not text, fields missing or extra, a connection without a form),
403 for a connection the member may not have, 404 for one that does not exist, 500 when the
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
  }
}
```

`signIn` is `{"kind": "none"}`, `{"kind": "oauth"}` or the form as above. `stopped` is null
unless the state is `stopped`. `icon` and a field's `example` are null when not declared. No answer ever holds a value a member gave.

Switching off removes the member's values (the owner's removes the family settings too, which
switches the connection off for everyone) and then calls `switched_off(caller, forget)` if the
form has one. Signing in again replaces the values and clears a stop.

## What a client receives

- Standard MCP: the tool's `title`; `readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint` (all four always sent); `outputSchema` and structured answers.
- In the tool's `_meta`: `marcel/summary`, `marcel/group`, `marcel/for`, `marcel/startsLoaded`,
  and for a writing tool `marcel/asks`, `marcel/button`, `marcel/mayStand`. Yes/no as JSON true/false.
- The service's description, in the `experimental` capability under `marcel/kit`:
  `{"kit": 1, "groups": [{"id", "description", "for", "main", "optIn"}]}`. Each connector address
  describes only its own connector.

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

## Working on the kit

| Command | What it does |
|---|---|
| `make install` | Install the pinned libraries |
| `make check` | Format, lint, types, tests with branch coverage (at least 95%) |
| `make fmt` | Format and auto-fix |
| `make run-example` | Serve the example service at `http://127.0.0.1:7430/mcp` (set `MARCEL_KIT_AGENT_KEYS` or `MARCEL_KIT_PERSONAL_TOKENS` first, or it lets no one in, and `MARCEL_KIT_SECRET_KEY` and `MARCEL_KIT_DATA` for its vault) |

`example/service.py` is a tiny family service (two connectors for the family, a reading and a
writing tool each, an owner-only connector whose tool says who asked, and a vault each member signs
in to with a form: a pretend outside service that accepts one test password; nothing outside). The kit's tests run against it.

`template/` is what a family copies: its own project, with a `pyproject.toml` that takes the kit
from this repository by git tag. It is not part of the kit's package or its gates, apart from
formatting and lint. `tests/test_template.py` copies it to a fresh folder, points its kit at this
folder, installs it with `uv sync --offline` and runs its own tests (about 5 seconds). That one test
is left out of mutation testing: it runs in a separate program, so it could never see a planted bug.
