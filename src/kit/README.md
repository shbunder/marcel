# marcel-kit: the connection kit

A Python package a family uses to build its own connection service: the program that gives
Marcel (and Claude) tools such as "look up a film" or "add a line to the notes". The service is
an ordinary MCP server, so any MCP client can use it. Marcel's own needs ride along in places
other clients ignore.

What it does today: declare tools, serve them, check every answer, check a whole service
(KIT-1), and let in only calls that say who is calling (KIT-2). Sign-ins (KIT-4) and the
template (KIT-5) come later.

## Declaring tools

```python
from typing import TypedDict
from marcel_kit import Service

service = Service('our-family', kit=1)
media = service.group('media', 'Films and series: look one up, ask for one', for_='everyone', main=True)


class Found(TypedDict):
    titles: list[str]


class Requested(TypedDict):
    title: str


@media.reads(summary='I look up which films are here or on their way')
def media_search(title: str) -> Found:
    """Find films whose title contains the given words. To ask for one, call media_request."""
    ...


@media.writes(summary='I ask for a film to be added', asks='Request {title} for the family?', button='Request')
def media_request(title: str) -> Requested:
    """Ask for a film that is not here yet."""
    ...
```

- A tool either **reads** (runs without asking) or **writes** (Marcel asks the member first).
- A writing tool must have `asks` (the question, with `{argument}` blanks and `[optional parts]`)
  and `button` (the words on the yes button). Without them the service does not start.
- The docstring is what the AI reads. The `summary` is what the member reads.
- The return type (a `TypedDict` or a pydantic model) is the shape of the answer. Every answer
  is checked against it before it leaves. A wrong answer becomes an error that says where it is
  wrong, never the value, and for a writing tool, that the change may already have happened.

The rules, checked the moment a tool is declared:

| What | Rule |
|---|---|
| Service | `kit=1` (the only version so far) |
| Group id | lowercase letters, digits and `_`, starts with a letter, at most 32 characters, unique |
| Group | one-line description; `for_` is `everyone`, `adults`, `owner` or `children-with-permission`; at most one `main` group; at most 10 tools |
| Tool name | `<group>_<verb>`, unique in the service |
| Summary | one line, at most 160 characters, starts with "I " |
| Docstring | not empty |
| Answer | a `TypedDict` or a pydantic model |
| `asks` | at most 200 characters; `{blanks}` name the tool's own arguments; `[optional parts]` in pairs, not nested |
| `button` | at most 3 words and 24 characters; not a negation ("No", "Cancel", "Don't ...") |
| Starts loaded | at most one reading tool in the whole service |

## Running a service

`service.app()` is one web app with:

- `/mcp`: every tool, over MCP (streamable HTTP), behind the door (below).
- `/mcp/<group>`: only that group's tools. A Claude user adds just the groups they want.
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
| `MARCEL_KIT_PERSONAL_TOKENS` | For a member's own Claude Code or Claude Desktop: `{"<token>": {"member": "ann", "role": "owner"}}`. The client sends the token as `Authorization: Bearer <token>`. |

Without either, no one gets in. A setting that cannot be read stops the start.

**marcel-agent's note** is a standard JSON Web Token, signed with Ed25519 (EdDSA). It names the
member (`sub`) and their `role`, is for this service (`aud`: the name given to `Service(...)`),
comes from `marcel-agent` (`iss`), and runs out a minute after it was made (`exp`). marcel-agent
makes a new one for every call. A note that is expired, for another service, from someone
else, signed with another key, changed, or missing any of those is refused. The public key is
given as a setting rather than fetched, so the service needs no network path to marcel-agent
and starts in any order.

**A tool learns who is calling** by taking a parameter typed `Caller`:

```python
from marcel_kit import Caller


@notes.writes(summary='I add a line to the family notes', asks='Add "{line}"?', button='Add it')
def notes_add(line: str, caller: Caller) -> Added:
    """Add one line at the end of the family notes."""
    ...  # caller.member is the member's id, caller.role their role
```

The kit fills it in for every call and leaves it out of what the AI sees, so the AI can neither
see nor choose it. The tool stays a plain function: in a family's own tests, pass a `Caller`
like any other argument. A question may not use it as a blank.

Not yet: the service itself refusing a tool of an owner-only group to a member (marcel-agent
does not offer it, but the service does not check it), and sign-in by the MCP authorization
standard for claude.ai (KIT-7).

## What a client receives

- Standard MCP: the tool's `title`; `readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint` (all four always sent); `outputSchema` and structured answers.
- In the tool's `_meta`: `marcel/summary`, `marcel/group`, `marcel/for`, `marcel/startsLoaded`,
  and for a writing tool `marcel/asks`, `marcel/button`, `marcel/mayStand`. Yes/no as JSON true/false.
- The service's description, in the `experimental` capability under `marcel/kit`:
  `{"kit": 1, "groups": [{"id", "description", "for", "main", "optIn"}]}`. Each group address
  describes only its own group.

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
the calls go through the real door.

## Working on the kit

| Command | What it does |
|---|---|
| `make install` | Install the pinned libraries |
| `make check` | Format, lint, types, tests with branch coverage (at least 95%) |
| `make fmt` | Format and auto-fix |
| `make run-example` | Serve the example service at `http://127.0.0.1:7430/mcp` (set `MARCEL_KIT_AGENT_KEYS` or `MARCEL_KIT_PERSONAL_TOKENS` first, or it lets no one in) |

`example/service.py` is a tiny family service (two groups for the family, a reading and a
writing tool each, and an owner-only group whose tool says who asked; nothing outside). The kit's tests run against it, and it seeds the template later.
