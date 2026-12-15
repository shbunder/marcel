<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-hello-dark.gif">
  <img src="docs/images/marcel-hello-light.gif" width="252" height="252" alt="Marcel, a pink pixel-art giraffe with a teal bow tie, blinking and looking around">
</picture>

# Marcel

**A personal AI assistant your family runs at home.**

Everyone in the family gets their own Marcel on their iPhone: one conversation that never
starts over, a memory of their own, and their own sign-ins. The AI runs on the family's own
home server, and what each person says to it stays theirs.

[Run it at home](docs/running-on-a-home-server.md) ·
[Build on it](docs/getting-started.md) ·
[What it is becoming](project/design/product.md) ·
[What is being built now](project/board.md)

</div>

<br>

<table align="center">
  <tr>
    <td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-thinking-dark.gif"><img src="docs/images/marcel-thinking-light.gif" width="126" height="126" alt="Marcel thinking"></picture><br><sub><b>thinking</b></sub></td>
    <td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-working-dark.gif"><img src="docs/images/marcel-working-light.gif" width="126" height="126" alt="Marcel typing on a laptop"></picture><br><sub><b>working</b></sub></td>
    <td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-talking-dark.gif"><img src="docs/images/marcel-talking-light.gif" width="126" height="126" alt="Marcel talking"></picture><br><sub><b>answering</b></sub></td>
    <td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-needs-you-dark.gif"><img src="docs/images/marcel-needs-you-light.gif" width="126" height="126" alt="Marcel with an exclamation mark, waiting for you"></picture><br><sub><b>needs you</b></sub></td>
    <td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-done-dark.gif"><img src="docs/images/marcel-done-light.gif" width="126" height="126" alt="Marcel with starry eyes, done"></picture><br><sub><b>done</b></sub></td>
  </tr>
</table>

<p align="center"><sub>Marcel sits at the top of the conversation and shows what it is doing, drawn pixel by pixel.</sub></p>

## What Marcel does today

<img align="right" width="300" alt="The app's welcome screen: the giraffe above &quot;Welcome to Marcel&quot;, with the buttons &quot;Scan the code&quot; and &quot;Paste the link&quot;" src="src/ios/Marcel/Welcome/Tests/MarcelWelcomeTests/__Snapshots__/Welcome.light.png">

- **Your own Marcel, on your own phone.** The person who runs Marcel at home adds you with one
  command. It prints a pairing link; you scan or paste it in the app, and you are in.
- **One conversation that carries on.** Replies appear as they are written. The conversation
  survives restarts and dropped connections, and each family member's is their own.
- **It remembers.** Each member has their own memory, which Marcel keeps up as you talk.
- **It asks your phone.** What is in your calendar and reminders: the phone answers itself,
  only for a question that needs it.
- **It reaches the outside through your family's own connections.** Weather and news today,
  from a connection service the family builds and runs itself.
- **Side chats** for a quick question beside the conversation, on a lighter model if you like.
- **Parents set limits, not read content.** A daily spending limit per member, and Marcel asks
  first before a tool that changes something.
- **Named by you.** Each member names their assistant and picks its tone: plain, warm or playful.
- **Everything in one folder you can open,** `~/.marcel` on the home server, with nightly backups
  beside it.

It runs on the owner's own home server and iPhone today. Next on the [board](project/board.md):
the conversation continuing the next day on that phone, asking the phone where it is,
notifications when a reply arrives while the app is closed, and searching the web.

<br clear="right">

## How it fits together

```mermaid
flowchart LR
    app["iPhone app<br/>(SwiftUI)"] -- "AG-UI, over HTTPS" --> agent["marcel-agent<br/>the AI, on the home server"]
    agent -- "Claude API" --> claude["Claude"]
    agent -- "MCP, with a signed note<br/>naming the member" --> conn["The family's own<br/>connection service"]
    conn --> world["weather · news · calendar · …"]
```

- **One Marcel per person.** One agent, one continuous conversation. No chat list.
- **The AI knows no outside service.** Every connection and sign-in lives in the family's own
  connection service, built with the connection kit in [`src/kit`](src/kit/README.md). Marcel
  only sees the tools it offers. On the owner's server an older one, **Harry**, still serves too.
- **Private by default.** A member's conversation, memory and connections are theirs.
- **Open standards** where they exist: AG-UI between the app and the AI, MCP to the connections.

## For developers

```sh
make install      # libraries and the git hook
make check        # the fast quality gates of marcel-agent and the connection kit, in seconds
make check-all    # everything, including mutation testing
```

### Settings: `.env` and `.env.local`

Marcel's settings live in two files at the top of the repository. Docker Compose reads both,
and every line starts with `export`, so a shell can read them too.

| File | In git | What it holds |
|---|---|---|
| `.env` | Yes | Every setting, with the value that works out of the box. Never a secret |
| `.env.local` | No | Your own values and every secret, such as `ANTHROPIC_API_KEY`. A line here wins over the same line in `.env` |

To change a setting, copy its line from `.env` into `.env.local` and change it there. Leave
`.env` as it is. The settings themselves are described in
[Running on a home server](docs/running-on-a-home-server.md#settings).

The two files are for Docker Compose on the home server. `make run` on your own machine reads
neither: export what you need in your shell, at least `ANTHROPIC_API_KEY`. Do not load `.env`
there: its connection address, `host.docker.internal`, only works inside Docker.

### Find your way

| You want to | Go to |
|---|---|
| Install it, run it, or change the code | [docs/](docs/README.md) |
| Understand what Marcel is and where it is going | [project/design/product.md](project/design/product.md) |
| See what is being built now | [project/board.md](project/board.md) |
| Know why something is the way it is | [project/decisions/](project/decisions/README.md) |

### Layout

```
src/        all code          src/agent    the AI service (Docker service: marcel-agent)
                              src/kit      the connection kit: what a family builds its own connection service with
                              src/ios      the iPhone app (SwiftUI)
docs/       for developers who install, run or change Marcel
project/    working material: research, design, decisions, the board
refs/       read-only links to earlier attempts and to Harry's own repository (not in git)
```
