# Developer documentation

These pages cover installing Marcel, running it and changing its code.

| Page | When you need it |
|---|---|
| [Running on a home server](running-on-a-home-server.md) | Putting Marcel on the family's server with Docker |
| [Getting started](getting-started.md) | Setting up your own machine: install, run the checks, start marcel-agent and send it a message |
| [Quality gates](quality-gates.md) | What each check does, how to run it, what to do when it fails, and how the checks apply to Claude Code |
| [Make your family's connection service](make-your-family-service.md) | Building your family's own tools with the connection kit, running them beside Marcel, and adding them to Claude Code |
| [The iPhone app](../src/ios/README.md) | Building the app, its screens, and how it talks to the backend |
| [Using the app from the command line](testing-the-app.md) | Starting the app in the simulator and tapping, typing, reading the screen and taking pictures from the terminal, against a stand-in backend |

## How it fits together

```mermaid
flowchart LR
    app["iPhone app<br/>(SwiftUI)"] -- "AG-UI, over HTTPS" --> agent["marcel-agent<br/>the AI, on the home server"]
    agent -- "the provider's API" --> model["The AI model<br/>(Claude unless you choose another)"]
    agent -- "MCP, with a signed note<br/>naming the member" --> conn["The family's own<br/>connection service"]
    conn --> world["weather · news · calendar · …"]
```

Each member has one agent and one continuous conversation.

marcel-agent contains no code for outside services. Connections and their sign-ins are in the
family's own connection service, built with the connection kit in [`src/kit`](../src/kit/README.md),
and marcel-agent only gets the list of tools that service offers. The owner's server also still runs
an older service called Harry.

Members cannot open each other's conversation, memory or connections. Where an open standard exists,
Marcel uses it: AG-UI between the app and marcel-agent, and MCP for the connections.

## Common commands

```sh
make install      # libraries and the git hook
make check        # the fast quality gates of marcel-agent and the connection kit
make check-all    # everything, including mutation testing
```

Settings are in two files at the top of the repository. `.env` is in git and has the defaults. Your own
values and secrets go in `.env.local`, which git ignores. See
[Settings](running-on-a-home-server.md#settings).

## Layout

```
src/        all code          src/agent    the AI service (Docker service: marcel-agent)
                              src/kit      the connection kit: what a family builds its own connection service with
                              src/ios      the iPhone app (SwiftUI)
docs/       for developers who install, run or change Marcel
project/    working material: research, design, decisions, the board
refs/       read-only links to earlier attempts and to Harry's own repository (not in git)
```

For the reasons behind the design, see [`project/`](../project/README.md). It has the
[product description](../project/design/product.md), the [decisions](../project/decisions/README.md)
and the [board](../project/board.md).
