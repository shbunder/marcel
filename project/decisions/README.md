# Decisions

One short file per decision, with the reason. A decision that changes an earlier one gets a
new file; the old one is marked "replaced by".

| # | Decision | Status |
|---|---|---|
| [001](ADR-001-one-backend-is-one-family.md) | One backend is one family; every member has their own Marcel | decided |
| [002](ADR-002-one-agent-one-conversation.md) | One agent, one continuous conversation per member, kept on the server | decided; amended by 017 and 018 |
| [003](ADR-003-pydantic-ai-on-the-claude-api.md) | The agent is built with pydantic-ai and its harness, on the Claude API | decided; provider part replaced by 020 |
| [004](ADR-004-connections-live-in-harry.md) | Every connection lives in Harry; the agent knows none | amended by 016: the family's own connection service |
| [005](ADR-005-open-standards-first.md) | Open standards first: AG-UI, A2UI, MCP, OAuth, OpenTelemetry | decided |
| [006](ADR-006-sandbox-then-connections.md) | Code runs in a sandbox; the home server is reached only through connections | decided; amended by 016 |
| [007](ADR-007-native-app-chat-first.md) | A native iPhone app, chat first, reusing the earlier design kit | decided; its two open points are answered in ADR-015 |
| [008](ADR-008-quality-gates.md) | Six quality gates decide whether work is done | decided |
| [009](ADR-009-ask-first-unless-read-only.md) | Marcel asks first unless a tool is marked read-only | decided |
| [010](ADR-010-reuse-the-existing-repository.md) | Reuse the existing GitHub repository; archive what is there | decided |
| [011](ADR-011-two-services-agent-and-conn.md) | Two services, marcel-agent and marcel-conn; Harry moves here and becomes marcel-conn | superseded by ADR-016; `src/conn` removed on 2026-12-14 |
| [012](ADR-012-claude-sessions-as-a-connection.md) | Claude sessions are a connection; marcel-conn relays and never thinks | direction and API key decided; mechanics proposed |
| [013](ADR-013-marcel-conn-serves-each-user-separately.md) | marcel-conn serves each user separately, and the owner's own Claude is one of its users | partly replaced by 016; separate sign-ins still hold |
| [014](ADR-014-children-with-fewer-connections-and-a-parents-say.md) | Children may have a Marcel, with fewer connections and a parent's say over some | direction decided; how it works is open |
| [015](ADR-015-the-look-of-the-app.md) | The app is one clean conversation, coloured by the member's own avatar | decided; partly replaced by 022 |
| [016](ADR-016-core-library-and-family-connections.md) | One core for every family; each family runs its own connection service, built with Marcel's kit | decided; kit details proposed |
| [017](ADR-017-side-chats-behind-the-swipe.md) | Side chats, kept, behind a swipe; the main conversation stays one (amends 002) | decided; details open |
| [018](ADR-018-each-member-names-their-assistant.md) | Each member names their own assistant; the fixed instructions no longer say "Marcel" | decided |
| [019](ADR-019-parental-control-for-children.md) | A child can be under parental control, and then a parent can read their conversation, memory and files | decided; not built |
| [020](ADR-020-any-major-model-provider.md) | Marcel works with any major model provider, chosen by the family | decided; not built |
| [021](ADR-021-one-conversation-kept-whole-sent-short.md) | The one conversation is kept whole and sent short, by Marcel's own summaries | decided; not built |
| [022](ADR-022-a-bar-for-what-is-active-settings-behind-the-avatar.md) | A bar under the chat for what is active; Marcel's settings behind the avatar; a calmer Marcel | decided on wireframes; not built |
