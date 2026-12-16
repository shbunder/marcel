# Make your family's connection service

For the developer in the family. By the end, Marcel (and your own Claude Code) can use tools
you wrote, running on your home server beside Marcel.

## What the service is

- Marcel's AI knows no outside service. Every tool it uses (your notes, the library, the
  calendar) comes from a **connection service**: a small program you build and run yourself.
- It lives in **your own private git repository**, not in Marcel's. You can use any Python
  library in it, and your sign-ins never touch Marcel's code.
- You build it with **Marcel's connection kit** (`marcel-kit`, in Marcel's `src/kit`). The kit
  does the hard parts: checking who is calling, asking first before a change, keeping each
  member's sign-ins encrypted, and checking every tool against its rules.
- It is an ordinary **MCP server** (MCP: the open standard AI apps use to reach tools), so
  Claude Code can use it too.

Everything the kit does is described in [src/kit/README.md](../src/kit/README.md). This page is
the path from nothing to running.

## 1. Copy the template

```sh
git clone --depth 1 --branch kit-0.2.0 https://github.com/shbunder/marcel /tmp/marcel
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
| `tests/test_service.py` | Its tests: the kit's check on every tool, and calls through a real client |
| `pyproject.toml` | The kit and any other library you need |
| `settings.env` | Every setting, with a safe default. In git, so no secrets |
| `.env.local` | Your secrets. You make it; git keeps it out |
| `Dockerfile`, `compose.yml` | How it runs on the home server |
| `.gitignore` | Keeps `.env.local` and Python's caches out of git |

**How the kit gets in.** `pyproject.toml` takes it straight from Marcel's repository on GitHub,
from the `src/kit` folder, at one named version (a git tag):

```toml
[tool.uv.sources]
marcel-kit = { git = "https://github.com/shbunder/marcel", subdirectory = "src/kit", tag = "kit-0.2.0" }
```

To move to a newer kit: change the tag, run `uv lock`, run the tests.

Change the service's name in `service.py` (`serve('our-family', ...)`) to your family's.
marcel-agent calls it by that name.

## 2. Two layers: the client, and the connector

Keep these apart. The kit only sees the second one.

- **The client** is how your service reaches the outside: the library's website, your calendar,
  a file. It is plain Python, written however you like, and never shown to the AI. It may do
  much more than the tools use.
- **The connector** is what a member connects, in the app: who may have it, how they sign in,
  and its **tools**. A tool is one of the few things someone would ask for ("what do I have on
  loan?"), not every method of the client.

A connector is not always one outside system: a calendar on iCloud and a calendar from a
published link can be two connectors that share one client. (Older code, Harry's included, may
call the client a "connector". In the kit, a connector is what the member connects.)

## 3. Declare a connector and its tools

A **tool** is either **read-only** (runs at once) or changes something (Marcel asks the member
first, with the question and button you give).

```python
from typing import TypedDict
from marcel_kit import Connector, serve

notes = Connector('notes', 'The family notes: read them, add a line', for_='everyone', main=True)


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

- **Who it is for**: `for_` is `everyone`, `adults`, `owner` or `children-with-permission`. The
  kit refuses a call from anyone else, and the tool does not run.
- **The answer** has a shape (a `TypedDict` or a pydantic model). The kit checks every answer
  against it before it leaves.
- **`read_only` must be said.** A tool that changes something cannot be declared without `ask`
  and `button`, and a read-only one cannot have them. Your type checker points at the mistake
  as you write it, and the service refuses to start.
- Each connector can live in its own module: build it there, and list it in `serve` once.
  `serve` refuses a connector or tool named twice.
- The full rules (names, lengths, at most 10 tools a connector) are in the kit's README, under
  "Declaring tools".

## 4. Add a sign-in and a client

When a connector needs each member's own password or account, it declares a form. The member
fills it in, in the Marcel app. The AI never sees the values. The connector's `client` builds
your client from them, for each call, for the member who is calling.

```python
from dataclasses import dataclass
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
- A plain (not async) `client` runs in a worker thread, so a slow sign-in holds up no one else.
- A tool may instead take the member's values directly, with a parameter typed `SignIn`.
- A member who has not signed in gets a plain "not connected" answer; the tool does not run.
- When the outside refuses the values, in the client or in a tool, raise `SignInRefused('why')`.
  The member is told, and asked to sign in again.
- A tool learns who is calling by taking a parameter typed `Caller` (`caller.member`, `caller.role`).
- The template's library is a pretend one that accepts PIN `0000`. Replace `Library` in
  `service.py` with the real calls.

## 5. Run the tests

```sh
uv run pytest
uv run ruff format . && uv run ruff check .
```

- `check(service)` in the tests checks every tool against the kit's rules, the way a real client
  sees them. A new tool is checked without a test of its own.
- `connect(service, '/mcp/notes')` gives a real MCP client, to call a tool as Marcel does.
  `running(service, keep=keep)` gives a web client, to sign in the way the app does. The
  template's tests show both.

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

**How the two trust each other.** For every call, marcel-agent writes a note that says which
member is asking, signs it with its private key, and sends it along. Your service checks the
signature with the public key you copied in step 3. No password is shared, and the note runs
out after a minute. If marcel-agent's key is ever replaced, copy the new public key again.

The members' sign-ins are kept in the Docker volume `family-kit-data`, encrypted with the
family's key. Back up the volume and the key.

## 7. Add it to Claude Code with a personal token

Claude Code cannot sign notes the way marcel-agent does. It sends a fixed **personal token**
instead, one per member.

1. Make a token (on the server; the member id is the one `members list` shows, the role is
   `owner`, `parent` or `member`):

   ```sh
   docker compose exec family-kit /app/.venv/bin/python -m marcel_kit.tokens new ann owner
   ```

   It prints the token once, and a line `MARCEL_KIT_PERSONAL_TOKENS='...'` holding a hash of every
   token, never the tokens themselves. Put that line in `.env.local` in place of the old one, and
   restart: `docker compose up -d`. A line written before the command wrote hashes still works;
   `python -m marcel_kit.tokens hash` prints it with hashes only.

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

`python -m marcel_kit.tokens list` shows who has a token (with a short fingerprint, never the
token). `python -m marcel_kit.tokens remove ann` takes away all of Ann's tokens and prints the
new line. A lost laptop: remove, make a new one.

A line the command printed holds only a hash of each token: the service hashes what Claude
sends and compares that, so the line itself lets nobody in. A line written before the command
wrote hashes still holds the tokens themselves until you run `python -m marcel_kit.tokens hash`.
Treat `.env.local` as a secret all the same: it also holds the family's key.

## What is not built yet

- **Sign-in by OAuth** (the "sign in with Google" kind): a connector can declare it, but its tools
  answer "not connected" for now.
- **claude.ai as a custom connector** needs the MCP sign-in standard (OAuth 2.1). That is story
  KIT-7. Claude Code works today with a personal token; Claude Desktop is not tried yet.
- **The library of ready connections** (weather, calendars, mail, and so on) that you switch on
  in your service: story KIT-6. Today you write each connection yourself.
- **Asking a parent** for a child's connection.
