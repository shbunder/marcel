# Marcel

A personal AI assistant a family runs for itself.

- The **iPhone app** is the screen. Each person has their own Marcel: one continuous
  conversation, their own memory, their own sign-ins to mail, calendar and the rest.
- The **backend** runs on the family's own home server. One backend is one family. It is
  **marcel-agent** (the AI).
- marcel-agent knows no outside service. Every connection and sign-in lives in the family's
  own connection service, which the family builds with the **connection kit** (`src/kit`) in
  its own private repository. On the owner's server an older connection service, **Harry**,
  still does the job.

**State today (December 2026):** the marcel-agent skeleton works and is fully tested: a family
member can send a message and get a streamed reply, conversations continue across restarts
and stay separate per member, spending limits and ask-first rules are enforced. It runs on
the owner's home server and answers messages sent from a laptop, including one that used a
tool from Harry. There is no iPhone app in this repository yet.
See [project/board.md](project/board.md) for what is next.

## Find your way

| You want to | Go to |
|---|---|
| Install it, run it, or change the code | [docs/](docs/README.md) |
| Understand what Marcel is and where it is going | [project/design/product.md](project/design/product.md) |
| See what is being built now | [project/board.md](project/board.md) |
| Know why something is the way it is | [project/decisions/](project/decisions/README.md) |

## Quick start for a developer

```sh
make install      # libraries and the git hook
make check        # the fast quality gates of marcel-agent and the connection kit, in seconds
make check-all    # everything, including mutation testing
```

## Layout

```
src/        all code          src/agent    the AI service (Docker service: marcel-agent)
                              src/kit      the connection kit: what a family builds its own connection service with
                              src/ios      the iPhone app (a first shell; not connected to the backend yet)
docs/       for developers who install, run or change Marcel
project/    working material: research, design, decisions, the board
refs/       read-only links to earlier attempts and to Harry's own repository (not in git)
```
