<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-characters-dark.webp">
  <img src="docs/images/marcel-characters-light.webp" width="483" alt="Nine pixel-art animals, each in its own colour, hopping and blinking: a yellow duck, an orange octopus, a turquoise rabbit, a blue narwhal, a pink giraffe, a green frog, a violet bat, a teal crocodile and a purple axolotl">
</picture>

# Marcel

**A personal AI assistant for your family, running on your own server.**

Everyone in the family has their own Marcel on their iPhone, with its own memory and its own
sign-ins. You talk to it in one long conversation that picks up where you left it.

[What it does](#what-marcel-does) ·
[Coming next](#coming-next) ·
[Run it at home](#run-it-at-home) ·
[For developers](docs/README.md)

</div>

<br>

## What Marcel does

### Conversation and memory

There is one conversation, so there are no old chats to look through. Marcel makes notes about
things that matter to you and can search back through everything you have said to it. If your
connection drops or you close the app while it is answering, the answer is there when you come back.

### An assistant of your own

After you join, you create your own Marcel in three steps. You shuffle through the nine animals at the
top of this page, in all kinds of colours, until you find one you like. Then you give it a name and
choose whether it speaks in a plain, warm or playful tone. The app takes on your avatar's colours, and
you can change all of it later under "Your Marcel", behind the avatar.

### Reminders and jobs

Ask for something like "remind me every Monday at 8". A job can run once, daily or weekly, and the
conversation shows each one that is added or cancelled. When an answer is ready and you don't have
the app open, you get a notification. It leaves out the answer itself, because notifications pass
through Apple.

### Calendar and location

Marcel can look up your calendar and reminders from every account on your iPhone. It can also ask
where you are, to about a kilometre, for questions like "what's the weather here?". The phone asks
your permission the first time.

### Connections

Weather, news, a shared calendar: your family decides what Marcel can reach and builds those
connections with the kit in this repository. When a connection needs an account, each person signs in with their own, in the app.
New connections show up without an app update.

### Your choice of AI provider

You pick the company whose AI model writes the answers: Anthropic, OpenAI, Google, Mistral, Groq, xAI,
Cohere or Amazon Bedrock. Marcel uses Anthropic's Claude unless you
[set another model](docs/getting-started.md#settings), and you only need an account with the provider
you use.

### Family and privacy

You join by scanning a code or pasting a link. Members can't open each other's conversation or
memory in Marcel, and that includes parents. Each member can have a daily spending limit.

Everything Marcel keeps is in one folder on your server, and you can set up a nightly backup of it.
Whoever runs the server can open the files in that folder. Your messages also go to the
AI provider you chose.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="src/ios/Marcel/Welcome/Tests/MarcelWelcomeTests/__Snapshots__/Welcome.dark.png">
    <img width="280" alt="The app's start page: the logo's two eyes on gold above &quot;Welcome to Marcel&quot;, with &quot;Scan the code&quot;, &quot;Paste&quot; and &quot;Type the link&quot;" src="src/ios/Marcel/Welcome/Tests/MarcelWelcomeTests/__Snapshots__/Welcome.light.png">
  </picture>
</p>

## Marcel reacts to your requests

<table align="center">
  <tr>
    <td align="center" width="25%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-thinking-dark.webp"><img src="docs/images/marcel-thinking-light.webp" width="126" alt="Marcel thinking"></picture><br><sub><b>thinking</b></sub></td>
    <td align="center" width="25%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-working-dark.webp"><img src="docs/images/marcel-working-light.webp" width="126" alt="Marcel typing on a laptop"></picture><br><sub><b>working</b></sub></td>
    <td align="center" width="25%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-talking-dark.webp"><img src="docs/images/marcel-talking-light.webp" width="126" alt="Marcel talking"></picture><br><sub><b>talking</b></sub></td>
    <td align="center" width="25%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/marcel-done-dark.webp"><img src="docs/images/marcel-done-light.webp" width="126" alt="Marcel with starry eyes, done"></picture><br><sub><b>done</b></sub></td>
  </tr>
</table>

<p align="center"><sub>The avatar at the top of the conversation changes while Marcel thinks, uses a tool or answers. You get the starry eyes after signing in to a connection.</sub></p>

## Coming next

- Long conversations with every provider. Marcel shortens old history before it sends it to the model,
  which only works with Claude today. With another provider, a conversation will in time grow too long
  for the model.
- Approving a change in the app before Marcel makes it.
- Side chats, for a quick question outside the main conversation.
- Web search.
- Cards and charts in the conversation.

The board (what is being built now) and the product description (the longer plan) are in Kairos, not in
this repository.

## Run it at home

One person in the family sets Marcel up, and should be comfortable with a terminal. The others only
install the app.

You need:

- a home server with Docker
- a web address that reaches the server (a tunnel works)
- an API key from your AI provider, such as [Anthropic](https://platform.claude.com) for Claude
- a Mac with Xcode, because the app is not in the App Store and you install it on the iPhones
  yourself
- a paid Apple developer membership, if you want notifications

Then:

1. [Start the server](docs/running-on-a-home-server.md) and add yourself and your family.
2. [Build the app](src/ios/README.md) and install it on your iPhone.
3. [Build your own connections](docs/make-your-family-service.md) when you want Marcel to reach more.

The [developer documentation](docs/README.md) explains how Marcel works inside and how to change it.
