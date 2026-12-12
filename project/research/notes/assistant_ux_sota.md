# State-of-the-art design and UX for personal AI assistant / agent apps on iPhone (as of December 2026)

Reading notes for the report writer:

- Research date: 2026-12-11. About 37 searches and page reads.
- Source quality is uneven. The 2026 personal-agent launches (Meta Muse, OpenAI dots, Claude Duet, Google CC, Pickle, Apple's Siri AI) are covered mostly by third-party blogs and a few press pieces (MacStories, 9to5Mac, TechRadar, The Verge second-hand). Where a claim comes only from a vendor blog or a search-result summary, it is marked "(secondary)".
- Three primary pages could not be read in full: Apple's HIG "Generative AI" page (body did not load; search snippet used instead), Meta's Muse approval help page (body truncated), and TechRadar's Claude Duet article (body truncated).
- "Older guidance" is marked where it predates agents (Microsoft HAX 2019, Google PAIR 2019/2021, WWDC23 Live Activities).

## 1. Single continuous conversation: making one endless thread usable

### Takeaway
One thread per user is now a mainstream choice (OpenAI dots, Pickle, Poke over iMessage), and reviewers like the continuity, but the best-known implementation ships without in-thread search and is criticised for exactly that. The thread only works if it has search, time navigation, an unread marker, bounded catch-up summaries that link back to the original messages, and a separate place for finished outputs.

### Cited Findings
- OpenAI dots (launched at DevDay, 29 Sept 2026) gives each user one dot and one persistent thread, synced across mobile and desktop. MacStories liked that it "carries useful context about my preferences and ongoing work from one day to the next" and that there is "no model to pick, effort level to specify, or speed to tweak". — [MacStories, "OpenAI's Dots: A First Look"](https://www.macstories.net/stories/openais-dots-a-first-look/)
- The same review's main complaints: search does not work inside the dot's thread; finding earlier output means scrolling back, which becomes painful after one full day of work; and one thread does not replace Projects for organising multi-project work. — [MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/)
- dots moves written output out of the thread into a "Space", a document-like surface where the user can keep asking questions (reviewer found it "a bit buggy"). A "Recent Activity" view lists what the dot has done. — [MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/)
- An essay on dots ("Why Would I Start a New Chat?") warns that stale or badly retrieved context can undermine the continuity benefit. — [Trilogy AI Substack](https://trilogyai.substack.com/p/openai-dot-why-would-i-start-a-new)
- The pattern has a name in some circles, "monothreads"; its viability is tied to context compaction, and a counter-view blames full context windows for worse output in long threads. — [Riffon insights](https://riffon.com/insight/ins_aqssns4m86a9) (secondary)
- Pickle (iPhone, Aug–Oct 2026) folds text chats and voice calls into one ongoing thread as its memory design. — [usecarly.com](https://www.usecarly.com/blog/pickle-ai/) (secondary); [RuntimeWire](https://runtimewire.com/article/pickle-personal-ai-agent-social-app)
- A hybrid design spec: one visible long-lived chat divided into "topics"; only the active topic is sent to the model; earlier topics stay readable and are reached through transcript search. — [TheIdeaPlace/AIChat issue #780](https://github.com/TheIdeaPlace/AIChat/issues/780)
- Catch-up summaries, transferable from team chat: generate a digest when the user has been away past a threshold (example: last-seen over 8 hours), and keep a Slack-style "new messages" marker for orientation. Example digest: "While you were away: 3 decisions in #product, 2 questions for you, Sarah shared Q4 roadmap". — [Stream, Chat UX Best Practices](https://getstream.io/blog/chat-ux/)
- Google Chat ties the summary card to unread messages and places it at the point of entry, which aids context recovery with little noise. — [AI UX Playground, Google conversation summaries](https://www.aiuxplayground.com/gallery/google-conversation-summary/)
- Four failure modes for conversation summaries: fabricated decisions; bullets with no link back to the source turns; summaries that overwrite the transcript; pinned summaries going stale. Refresh on user request or at clear milestones. — [AI UX Playground, Conversation Summary pattern](https://aiuxplayground.com/pattern/conversation-summary)
- Recaps with explicit limits (a date range, one thread, one topic) are easier to verify than open-ended ones. — [Claude docs, Catch up](https://claude.com/docs/claude-tag/users/use-cases/catch-up)
- Implementation detail from an open-source catch-up feature: on open, land on the unread divider and hold scroll position while new messages arrive; offer scope choices (unread, time window, custom range). — [Colorado-Mesh/mesh-client PR #1277](https://github.com/Colorado-Mesh/mesh-client/pull/1277)
- Claude's approach to the same problem is the opposite: from 16 Sept 2026 it rolled out a unified interface where agent ("Cowork") capabilities sit inside any conversation, keeping separate chats, tasks and projects. — [Claude release notes](https://support.claude.com/en/articles/12138966-release-notes) (via search summary)

### Inferences
- A single thread needs, at minimum: full-text search with jump-to-message, jump-to-date, sticky day separators, an unread divider, and a "catch me up" action scoped to "since I was last here".
- Long outputs (documents, lists, plans) should leave the thread and live in a files/artifacts area, with a compact card in the thread that links to them. dots' "Spaces" is the reference.
- Parallel background tasks should not interleave their step-by-step progress in the thread. Show one compact, updating task card per task in the thread and the full detail in a task/activity list (see section 3).
- Lightweight topic markers (auto-titled sections) give both the user and the model a way to bound context without introducing separate chats.

### Gaps
- No source found on sticky date headers or jump-to-date design specifically for AI threads.
- No published usability study comparing single-thread and multi-chat assistants.
- No details found on how Muse organises conversation (the 9to5Mac article does not cover it; "side chats" for project context are mentioned only second-hand).

## 2. Beyond chat: non-chat surfaces

### Takeaway
Leading assistants pair the conversation with a small set of fixed surfaces: a daily brief, a task/activity list, an approvals queue, a memory screen, and a place for outputs. On iPhone, the system surfaces that matter most are Live Activities (for running tasks and approval requests), App Intents (now the only route into Siri), widgets/controls, and the Action button.

### Cited Findings
- ChatGPT Pulse: a once-a-day set of "topical visual cards you can scan quickly or open for more detail", produced overnight; each card expands into a chat. Cards are "available for that day only unless you save it as a chat or ask a follow-up question". — [OpenAI, Introducing ChatGPT Pulse](https://openai.com/index/introducing-chatgpt-pulse/)
- Claude Duet (research preview 21 Oct 2026; general availability reported 11 Dec 2026) has a task list that lets users track and redirect work mid-task, plus a morning brief. — [DataCamp](https://www.datacamp.com/blog/claude-duet) and [TechSifted](https://techsifted.com/reviews/claude-duet-review-2026/) (secondary); availability per [TechRadar](https://www.techradar.com/ai-platforms-assistants/anthropic-finally-ends-the-wait-list-for-its-proactive-claude-duet-ai-agent-but-some-users-arent-happy-it-comes-as-a-separate-app)
- OpenAI dots has a "Recent Activity" view and "Spaces" for outputs. — [MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/)
- Claude mobile added interactive app connectors (live charts, diagrams, shareable assets) on 25 March 2026 and a Memory "Topics" list in settings on 25 Aug 2026. — [Claude release notes](https://support.claude.com/en/articles/12138966-release-notes) (via search summary); [TechPP update tracker](https://techpp.app/update-tracker/claude-app-all-updates-changelog) (secondary)
- Live Activities for agent work: the official Claude iOS app shows a "Claude is thinking" indicator with a stop button in the Dynamic Island during replies (reported in a bug thread; the reporter suspects it uses iOS 26's BGContinuedProcessingTask, unverified). — [anthropics/claude-code issue #101173](https://github.com/anthropics/claude-code/issues/101173)
- Third-party agent monitors use one Live Activity that cycles between three states: working, waiting-for-you, and session complete. — [AgentsRoom](https://agentsroom.dev/features/live-activities) (vendor)
- A community design concept reserves automatic Dynamic Island expansion for two events only: permission prompts and task completion. — [claude-live-activity concept](https://github.com/Sthitapragna-009/claude-live-activity)
- Recommended build pattern: the agent runs on a server and pushes step/status changes to the phone as push updates against an ActivityKit token. — [VP0 tutorial](https://vp0.com/blogs/ios-dynamic-island-live-activities-ai-agent) (secondary)
- Apple limits: a Live Activity should track a task of at most about eight hours, and iOS removes it from the Dynamic Island after that; no ads, promotions or sensitive information; alerts only for updates that genuinely need attention. — [Apple HIG, Live Activities](https://developer.apple.com/design/human-interface-guidelines/live-activities); [ActivityKit docs](https://developer.apple.com/documentation/activitykit/displaying-live-data-with-live-activities)
- Apple's WWDC23 design session prefers an expanded-island alert over a separate push notification for events during a running activity (older guidance, still current in HIG). — [WWDC23, Design dynamic Live Activities](https://developer.apple.com/videos/play/wwdc2023/10194/)
- At WWDC 2026, SiriKit was formally deprecated and App Intents became the required route for third-party apps into the rebuilt "Siri AI", which can chain actions across apps; apps without intents for their core actions are effectively invisible to it. — [TechTimes](https://www.techtimes.com/articles/318005/20260608/wwdc-2026-app-intents-replaces-sirikit-gemini-siri-migration-clock-starts.htm); [The Neuron](https://www.theneuron.ai/explainer-articles/everything-ai-apple-announced-at-wwdc-2026/) (secondary recaps)
- Siri AI consumer features are withheld from the EU and China at launch, although developer APIs ship there. — [The Neuron](https://www.theneuron.ai/explainer-articles/everything-ai-apple-announced-at-wwdc-2026/) (secondary)
- Apple's App Intents documentation lists Action button support for App Shortcuts and a side-button launch for a developer's own conversational app. — [Apple, App Intents](https://developer.apple.com/documentation/appintents) (via search summary; API name and eligibility not confirmed)
- Interactive snippets (iOS 26+, `SnippetIntent`): a result card shown after an action can contain controls that trigger follow-on intents. — [WWDC25, Explore new advances in App Intents](https://developer.apple.com/videos/play/wwdc2025/275/)
- One App Intent can power many surfaces: interactive widgets (iOS 17+), and a single control type for Control Center, Lock Screen and the Action button (iOS 18+). — [Blake Crosley, The iOS 26 Widget Surface](https://blakecrosley.com/blog/ios-26-widget-and-control-surface) (secondary)
- Poke takes the opposite approach: no app at all; it lives in iMessage, SMS, Telegram and WhatsApp. Reviews note polish drops outside iMessage. — [Notis review, Oct 2026](https://www.notis.ai/blog/poke-ai-review/) (competitor blog)
- Users complained that Claude Duet "comes as a separate app" from the main Claude app. — [TechRadar](https://www.techradar.com/ai-platforms-assistants/anthropic-finally-ends-the-wait-list-for-its-proactive-claude-duet-ai-agent-but-some-users-arent-happy-it-comes-as-a-separate-app)

### Inferences
- A sensible surface set for a one-agent app: (1) the conversation, (2) a "Today" brief, (3) Tasks/Activity (running, scheduled, done), (4) a "Needs you" approvals queue, (5) Memory, (6) Files/outputs, (7) Connections.
- On iPhone, prioritise in this order: actionable notifications, Live Activity for running tasks and approval requests, App Intents for "ask", "start voice", "show today" (which also unlock Siri, Shortcuts, Spotlight, Action button, widgets and controls), then widgets, then share sheet.
- Because Siri AI is not available to EU consumers at launch, an EU household cannot rely on Siri as the entry point; the Action button, widgets and controls matter more.
- A Live Activity lasts at most about eight hours, so it suits a running task, not an all-day "assistant status".

### Gaps
- No reliable source found on CarPlay or Apple Watch designs for personal agents in 2026.
- No source found on share-sheet patterns specific to assistants.
- iOS 27 design rules for how snippets render inside Siri AI were not found.

## 3. Showing agent work

### Takeaway
The 2026 default is "summary first, detail on demand": one collapsed line that expands into a handful of plain-language steps, tool calls always visible as small cards, raw reasoning hidden by default. For rich cards, the three protocols are layers, not rivals; A2UI 1.0 (Nov 2026) is the one with official native SwiftUI rendering.

### Cited Findings
- Agent UX catalogues rank summary-first with detail on demand above a full trace as the 2026 default. — [Kagan, Agent UX Patterns Catalog](https://kagan.ai/catalog/vol-13/) (secondary)
- Do not stream raw chain-of-thought by default; offer an opt-in reasoning panel that starts closed. Hidden tool calls are named the top failure in production chat interfaces. Each tool call should pass through announce, run and result states. — [MetaCTO, AI Chat UX Patterns](https://www.metacto.com/blogs/ai-chat-ux-patterns-production) (secondary)
- A tool card needs three fields: name, plain-language input summary, result. — [Kanopy Labs](https://kanopylabs.com/blog/agentic-ui-patterns-designing-ai-agent-interfaces) (secondary)
- Reference components: shadcn/ui "Chain of Thought" folds a run under one label such as "Researched in 3 steps", one line per step, open while running; Create UI labels by duration ("Thought for 6 seconds") with steps tagged pending/active/complete/error; another variant auto-closes after the last step. — [shadcn/ui AI Elements](https://ui.shadcn.com/docs/ai-elements/base/chain-of-thought); [Create UI](https://createui.co/docs/components/chain-of-thought)
- Density: about five to seven meaningful steps beats fifty lines of reflection; each step is a place the user can intervene. — [WikiVibe, Agentic UX](https://wikivibe.ru/en/vibe-design/ux-i-interfeisy/agentic-ux-dizayn-interfeysov-dlya-ai-agentov/) (secondary)
- Smashing Magazine: avoid vague status wording such as "Executing API call"; use plain-language steps. — [Smashing Magazine, Feb 2026](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/)
- Apple updated its HIG Generative AI page on 8 June 2026 with new material on refining results and feedback during in-progress generation. — [Apple Design, What's new](https://developer.apple.com/design/whats-new/) (via search summary)
- Generative UI protocols:
  - AG-UI (from CopilotKit) carries typed events both ways between agent and app; it does not define layout or components. — [pieper.io landscape map](https://pieper.io/blog/a2ui-ag-ui-mcp-landscape/)
  - MCP Apps (first official MCP extension, 26 Jan 2026; successor to MCP-UI) delivers developer-built HTML in sandboxed iframes; hosts named include ChatGPT, Claude and VS Code. Usual complaint: the isolated HTML can look foreign in the host app. — [sunpeak, MCP Apps vs A2UI](https://sunpeak.ai/blogs/mcp-apps-vs-a2ui/) (secondary)
  - A2UI (Google) renders natively from a component catalogue the client approves, so no executable code crosses the wire. Version 1.0 (11 Nov 2026) added official SwiftUI and Jetpack Compose renderers and typed two-way function calling; AG-UI is its standard transport. — [Very Good Ventures](https://verygood.ventures/blog/a2ui-smart-home-genui-that-talks-back/) (secondary)
  - Decision guidance: own both the app and a live agent session → AG-UI; want to appear inside someone else's assistant → MCP Apps; want brand consistency and one backend across web/iOS/Android → A2UI. — [sunpeak](https://sunpeak.ai/blogs/mcp-apps-vs-a2ui/); [Applied Technology Index](https://appliedtechnologyindex.com/research/2026-comparative-analysis-agent-user-interface-protocols-generative-ui/) (based on A2UI v0.9.1)
  - One benchmark (1,104 runs per format) scored A2UI at 95.6% structural validity and 96.6% render success. — [Kalaris Labs](https://kalarislabs.com/blog/generative-ui-in-ai) (secondary)
- Reviewers flagged that Claude Duet offered no way to watch or take over its cloud browser, while OpenAI's product allowed live inspection. — [TechSifted](https://techsifted.com/reviews/claude-duet-review-2026/); [fullstack.com](https://www.fullstack.com/blog/dots-duet-and-the-rise-of-ai-ssistants) (secondary)

### Inferences
- In the thread: a single collapsible "Worked for 40s · 4 steps" block per turn, closed once done, with tool cards inside; the answer below it leads with the outcome.
- For background tasks: one live task card in the thread (state, current step, stop button) mirrored in the task list and in a Live Activity.
- For rich cards (calendar event, email draft, approval, connect-account), a fixed, app-owned catalogue of native-looking cards that the agent fills in is the safer route than agent-written HTML; this is the A2UI model, and AG-UI/CopilotKit can carry it.
- Result summaries should state what was done, what changed, and what is waiting on the user, with a link to detail.

### Gaps
- No primary usability research found comparing collapsed and expanded reasoning displays.
- The A2UI 1.0 and MCP Apps details come from third-party blogs; the official specs were not read in this session.

## 4. Trust and control

### Takeaway
The consensus pattern set is: show the plan before acting, let the user set autonomy per type of action, explain actions after the fact, keep a readable log with undo, and ask when unsure. Every 2026 personal agent gates sends, payments and deletions behind approval, and "approval fatigue" is the acknowledged cost.

### Cited Findings
- Smashing Magazine (Victor Yocco, Feb 2026) defines six patterns — [Designing For Agentic AI](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/):
  - Intent Preview: a "conversational pause before action" listing numbered steps with "Proceed with this Plan", "Edit Plan" and "Handle it Myself". Use for irreversible actions, any financial transaction, and sharing data with others. Targets: over 85% of plans accepted without edits; over 10% overrides triggers a model review.
  - Autonomy Dial: four levels per task type — "Observe & Suggest", "Plan & Propose", "Act with Confirmation", "Act Autonomously" (example: pre-approved disputes under $50; separate dials for scheduling and sending email). Without it, users who hit one failure abandon the agent entirely.
  - Explainable Rationale: "I've rebooked your canceled flight" + "Why I took this action: You've pre-approved autonomous rebooking for same-day, non-stop flights" + "Undo this Action".
  - Confidence Signal: show certainty and scope so users know when to check.
  - Action Audit & Undo: a chronological timeline with status (successful, in progress, undone) and honest, visible time limits ("Undo available for 15 minutes"). If more than 5% of a task type's actions are undone, turn off automation for that task.
  - Escalation Pathway: ask instead of guessing ("Do you mean September 30th or October 7th?"). Healthy range: 5–15% of tasks escalate; over 90% then complete.
- Rollout order from the same article: build the log and undo first, before any autonomy; then act-with-confirmation; then autonomy only for pre-approved low-risk tasks, based on high proceed rates and low undo rates. — [Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/)
- Companion taxonomy of agent behaviour levels and their oversight needs. — [Smashing Magazine, Jan 2026](https://www.smashingmagazine.com/2026/01/beyond-generative-rise-agentic-ai-user-centric-design/)
- "Agentic sludge": approvals made so frictionless that users wave through actions that serve the business. — [Pixelmojo](https://www.pixelmojo.io/blogs/from-ux-to-ax-design-when-ai-becomes-coworker) (secondary, attributing the term to Smashing)
- Tie each approval to one exact version of the action; if it changes or expires, ask again. "An undo control needs a real inverse." — [MakeYourAgent](https://makeyouragent.ai/blog/agent-ux-patterns-visible-reversible-workflows) (secondary)
- Every approval card should state the action, its cost, and whether it can be undone. — [Orbix Studio](https://www.orbix.studio/blogs/ai-agent-ux-design) (secondary)
- A short undo window for sends and purchases is part of a wider pattern catalogue built on Yocco's six. — [agentic-ux.com framework](https://www.agentic-ux.com/framework)
- ChatGPT agent (2025) separates three mechanisms: explicit confirmation before real-world consequences such as purchases; "Watch Mode" active supervision for tasks like sending email; outright refusal of high-risk tasks such as bank transfers. A "take over" mode lets the user type logins privately. — [OpenAI, Introducing ChatGPT agent](https://openai.com/index/introducing-chatgpt-agent/)
- Claude Duet gates four action types behind approval: messages, payments, signatures and deletions. A stricter tier (payments, order deletions, account creation) prompts every time regardless of earlier approval. Securities trading and transfers between accounts cannot be unlocked. Anthropic names "approval fatigue" as the risk and says it is still tuning prompt frequency. — [DataCamp](https://www.datacamp.com/blog/claude-duet); [FreakyJolly guide](https://freakyjolly.com/claude-duet-guide/); [Medium](https://medium.com/@bhawnayv.08/claude-duet-is-a-proactive-agent-that-asks-before-it-acts-3-questions-before-you-join-the-waitlist-4f9748978135) (all secondary)
- Meta Muse: the user sets boundaries in three settings areas — per-connector permissions, approvals for scheduled tasks and artifacts, and a revocable list of allowed websites. — [Meta help, How Muse works with your guidance and approval](https://www.meta.com/help/superintelligence/1385290430137537/) (via search summary; page body not readable)
- Muse approvals are enforced by a separate component ("Sentinel"); the agent only proposes. Each grant covers a particular connector, destination and use case, with durations from one-time to permanent. Purchases and sends always need sign-off. The agent never sees real credentials, only placeholders. — [n8nlab](https://n8nlab.io/news/meta-muse-agent-security-stack); [wpnews](https://wpnews.pro/news/inside-meta-muse-how-its-agent-architecture-works) (secondary coverage of Meta's technical post)
- OpenAI dots starts with no access to any tool and asks permission when a task first needs one; the reviewer praised the pacing as natural, not interruptive. — [MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/)
- Apple HIG (Generative AI): keep people in control with dismiss, revert and retry; label AI output; confirm before destructive or purchase-type automation; do not pass AI off as a human author. — [Apple HIG, Generative AI](https://developer.apple.com/design/human-interface-guidelines/generative-ai) (via search snippet, possibly predating the June 2026 revision)
- Apple HIG (Machine learning) handles mistakes through five patterns: limitations, corrections, attribution, confidence, feedback. — [Apple HIG, Machine learning](https://developer.apple.com/design/human-interface-guidelines/machine-learning)
- Microsoft's 18 Guidelines for Human-AI Interaction (2019, older guidance) are organised by phase: initially, during interaction, when wrong, over time. No official agent-specific update was found. — [Microsoft Research](https://www.microsoft.com/en-us/research/project/guidelines-for-human-ai-interaction/)
- Google's People + AI Guidebook (2019, revised 2021; older guidance) has 23 patterns across six themes including feedback and control, explainability and trust, and errors and graceful failure. A generative-AI revision was described as unfinished. — [UX Collective overview](https://uxdesign.cc/the-rulebook-for-designing-ai-experiences-a22a50bb063c) (secondary)
- NN/g's 2026 output frames trust as the centre of AI design, names 2026 the year of "AI fatigue", and its rewritten Usability 101 adds delegation, understanding agent behaviour and regaining control as agent-era questions. — [Interface Wire](https://interfacewire.com/articles/nielsen-norman-group-reworks-usability-101-for-the-ai-era); [neuronux](https://www.neuronux.com/post/ui-ux-design-trends) (both secondary)

### Inferences
- A workable approval model: three classes of action. Read-only → no prompt. Reversible writes (create calendar event, draft email, add reminder) → act, log, offer undo. Irreversible or outward-facing (send, pay, delete, sign) → approval card every time unless the user has set a standing rule for that exact kind of action.
- Standing rules ("always allow sending calendar replies to family") are the cure for approval fatigue; they should be visible and revocable in one settings list, and each autonomous action should cite the rule that allowed it.
- Approvals must be answerable from the lock screen (notification action or Live Activity) and collected in a "Needs you" queue so nothing is lost in the thread.
- Enforce approvals in the server, not in the model's instructions (the Muse "agent proposes, a separate gate decides" design).
- An "everything the assistant did" timeline per user is the base layer and should ship before any autonomous behaviour.

### Gaps
- Could not read Meta's approval help page or Apple's HIG Generative AI page in full; exact wording is unverified.
- No official Anthropic or OpenAI design guidance document on agent UX was retrieved in this session; product behaviour is described through secondary coverage.
- Yocco's numeric targets (85%, 5%, 5–15%) are the author's recommendations, not results from a cited study.

## 5. Connections UX

### Takeaway
The best pattern is just-in-time: the assistant starts with few or no connections and shows a "connect this to continue" card in the conversation at the moment a task needs it, then returns to the same conversation. Sign-in must happen in the system browser sheet, never in an embedded web view, and the app should explain access by capability (read, write, send, delete) in plain words.

### Cited Findings
- OpenAI dots: "A new Dot has no access to other tools. It asks permission when a task needs one"; permissions are introduced gradually during use. — [MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/)
- In-chat connector card (Prisme.ai): triggered when a tool call needs sign-in; shows a status pill (required / verifying / connected), an optional "Required permissions" list, and a Connect button that becomes Disconnect; the chat polls status and continues when done. — [Prisme.ai docs, MCP Connections & OAuth](https://docs.prisme.ai/products/ai-securechat/mcp-connections)
- Open-source example: the agent calls a `connect_integration` tool and the app renders the same Connect card used in Settings, instead of pasting a URL; keys go straight to the connect endpoint so they never enter the model's context; after consent the flow returns to the same chat and the button locks to "✓ Connected". — [sindre-ai/maskin PR #2091](https://github.com/sindre-ai/maskin/pull/2091)
- Mobile example: in-chat connect cards on React Native, with different wording for first-time connect and reconnect, and a plain fallback line ("Couldn't load connection details."). — [Cloudgeni-ai/opengeni PR #6132](https://github.com/Cloudgeni-ai/opengeni/pull/6132)
- Break permission lists out by capability: read, write, send, delete, admin, offline access. Deletes get the strictest handling: per-action confirmation and a recovery option. — [itechguides, OAuth Permissions for AI Tools](https://www.itechguides.com/how-to-use-oauth-permissions-safely-with-ai-tools/) (secondary)
- Scope access on three dimensions: which resource, which action, for how long. — [Techyorker](https://techyorker.com/how-to-set-permissions-for-an-ai-agent-before-connecting-it-to-your-accounts/) (secondary)
- Consent fatigue (over-broad scopes plus click-through behaviour) is the core problem. — [RCN Guide](https://rcnguide.com/ai-personal-assistants-that-can-manage-your-entire-digital-life/) (secondary)
- RFC 8252 (OAuth for native apps): native apps must not use embedded web views for sign-in; use the system's in-app browser tab plus PKCE. On iOS that means ASWebAuthenticationSession. — [oauth.net, OAuth 2.0 for Native Apps](https://oauth.net/2/native-apps/); [NHI Mgmt Group guide](https://nhimg.org/oauth-native-apps-guide) (secondary)
- Google blocks sign-in from embedded web views with a `disallowed_useragent` error. — [dev.to, Mobile App Authentication](https://dev.to/mosmox_studio/mobile-app-authentication-oauth-20-with-pkce-access-and-refresh-tokens-4293) (secondary; enforcement date uncertain)
- ASWebAuthenticationSession shares the Safari session by default, so users already signed in get single sign-on; `prefersEphemeralWebBrowserSession` turns this off. Prefer Universal Links over a custom URL scheme for the return, because another app could register the same scheme. — [Contensu](https://contensu.com/blog/sso-and-deep-links-in-mobile-apps); [djini.ai](https://djini.ai/posts/oauth-in-mobile-apps-how-custom-schemes-can-leak-your-tokens/) (secondary)
- Claude Duet caveat that reviewers flagged: disconnecting an app does not delete what the agent already stored from it; that stays until a manual memory reset. — [TechSifted](https://techsifted.com/reviews/claude-duet-review-2026/) (secondary)
- Muse's agent handles only placeholders, never real credentials. — [n8nlab](https://n8nlab.io/news/meta-muse-agent-security-stack) (secondary)
- Google CC (household agent): sharing is per sender or per item, so whole inboxes stay out of the agent's reach. — [Beevaults](https://beevaults.com/google-cc-family-ai/) (secondary)

### Inferences
- For a multi-user household app, the shared-Safari-session default is a risk on a shared device (one person's Google session could be picked up by another user). Using the ephemeral session option per user is worth considering; this is an inference, not a sourced recommendation.
- A Connections screen per user should show, for each account: status (connected / needs attention / not connected), what the assistant can do with it in plain words, when it last used it, and Disconnect. Disconnect should offer "also forget what was learned from this account".
- Reconnect prompts should appear in three places: a card in the thread when a task fails for that reason, a badge on the Connections screen, and one notification (not repeated).
- Ask for the smallest permission first (read), and request send/delete only when the user first asks for an action that needs it.

### Gaps
- No first-party UX documentation from ChatGPT, Claude or Gemini on connector consent screens was found.
- No source on writing plain-language scope descriptions, or on measured drop-off during OAuth in onboarding.
- Apple's ASWebAuthenticationSession documentation was not read directly in this session.

## 6. Proactivity done well

### Takeaway
What works: one finite daily brief the user can steer, plus a small number of high-value alerts (things needing review, completed tasks, changes to meetings or travel). What fails: frequent or persistent unsolicited suggestions, and interval-based checks that are both noisy and late. Research consistently shows users drop proactive features that interrupt too often.

### Cited Findings
- Pulse design: "Made for you once a day, every day"; built overnight from memory, chat history and feedback; thumbs up/down per card with a viewable, deletable feedback history; a "curate" control to ask for topics; a closing message that previews tomorrow and asks what else to include; stated aim "to work for you, not to keep you scrolling". Gmail and Calendar connectors are "off by default". OpenAI admits it "won't always get things right", e.g. suggestions for work already finished. — [OpenAI, Introducing ChatGPT Pulse](https://openai.com/index/introducing-chatgpt-pulse/)
- Pulse reviews: about 5–10 cards per morning keeps it finite; quality depends on card-level feedback; drawbacks are hours-long lag on time-sensitive items and relevant topics falling below the cap; Tom's Guide asks whether it amounts to engagement "chatbait". — [Sider review](https://sider.ai/blog/ai-tools/chatgpt-pulse-review-is-openai-s-proactive-ai-briefing-worth-your-time); [History Tools](https://www.historytools.org/ai/chatgpt-pulse-guide-proactive-ai-briefing-2025); [Tom's Guide](https://www.tomsguide.com/ai/chatgpt-pulse-is-here-now-ai-starts-the-chat-and-curates-your-feed) (secondary)
- Poke's unprompted outreach: morning briefings, alerts about email from real people, self-initiated reminders, meeting and flight changes. Reviews are mixed: one week-long tester called it the closest thing to a truly proactive assistant; another saw no proactivity and little use; a product-manager blogger wanted better filtering and more autonomy. — [Product Hunt review thread](https://www.producthunt.com/p/poke-by-interaction-co/a-week-with-poke-review-a-promising-start-for-a-proactive-ai-assistant); [productpep](https://www.productpep.com/blog/2025/11/16/its-finally-cool-to-poke)
- Claude Duet: a morning brief plus checks of connected accounts every few hours; alerts at task completion or when review is needed. The Verge's week-long test (via secondary report) called it "surprisingly helpful" but somewhat high-strung; standout moments were cross-app inferences. One tester "tried it and then forgot about it". Drawback: interval-based checks can delay urgent items, and background checks count against plan limits. — [explainx.ai](https://explainx.ai/blog/claude-duet-proactive-agent-research-preview-opus-5-5-2026); [TechSifted](https://techsifted.com/reviews/claude-duet-review-2026/); [eesel review](https://www.eesel.ai/blog/claude-duet-review) (all secondary)
- Field study (IUI '26): 15 developers, 229 proactive interactions over five days in a production tool. Only 8 of 18 day-1 active users were still active on day 5. Ease of use was endorsed by 87%, reliability by 27%, comfort accepting suggestions by 47%. One participant: "dismissing the dialog is annoying." — [Developer Interaction Patterns with Proactive AI, arXiv 2601.10253](https://arxiv.org/pdf/2601.10253)
- CHI 2025 study: a "Persistent Suggest" variant was disliked as distracting and annoying, while the plain "Suggest" variant beat the baseline for 90% of its users. Recommendation: back off after repeated dismissals. — [Need Help? Designing Proactive AI Assistants for Programming](https://dl.acm.org/doi/10.1145/3706598.3714002) (recommendation via secondary overview)
- In a study of an attention assistant, "excessive notifications" was raised in 27.0% of logged concerns; users wanted adjustable intervention frequency and persistence. — [arXiv 2510.14513](https://arxiv.org/html/2510.14513)
- Receptivity depends on more than timing: the user's current activity, the content and source of the message, and past engagement. — [arXiv 2602.04000](https://arxiv.org/pdf/2602.04000) (literature review section)
- Practitioner "notification budget" (opinion, not a study): start at three unsolicited notifications per day with five as a hard ceiling, enforced by the planner; score each candidate by likely usefulness against attention cost; treat acted / dismissed / ignored as three different signals; offer a graded "less, please" before a full off switch; measure notifications acted on, not sent. Background figures quoted (46–63 pushes a day; about half of users who disable push later churn) are not tied to named sources. — [TianPan.co, May 2026](https://tianpan.co/blog/2026-05-13-background-agents-notification-budget-attention-economy)
- Smashing Magazine: significant proactive actions need an Intent Preview first; autonomous ones need an after-the-fact rationale notification. — [Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/)
- Apple HIG (Machine learning) on implicit feedback: combine several signals, weight recent ones, and hold back sensitive suggestions. — [Apple HIG, Machine learning](https://developer.apple.com/design/human-interface-guidelines/machine-learning)

### Inferences
- Default to one morning brief (finite, about 5–10 items, steerable, with per-item feedback), plus alerts only for: "needs your approval", "task finished", and time-critical changes. Everything else waits for the next brief.
- Use event triggers where possible (new mail from a known person, calendar change) instead of checking on a timer; Duet's interval checks are a named weakness.
- Put a hard daily cap on unsolicited notifications and let the user see and change it. Add quiet hours per user, with approvals held in the queue until morning unless marked urgent.
- Reduce a category automatically after repeated dismissals, and tell the user ("I'll stop flagging newsletters").
- The brief should also post into the thread so the single conversation remains the complete record.

### Gaps
- No large 2026 study quantifying the tolerable number of assistant notifications per day was found; the three-to-five figure is opinion.
- Quiet-hours design for assistants specifically: no source found.
- No information on Pulse's status or changes in late 2026.

## 7. Memory UX

### Takeaway
The state of the art has moved from an opaque summary to a list of individual, categorised facts the user can read, edit and delete, with a notice in the conversation when something is saved. The recurring complaint is memory the user cannot see: facts inferred from history, and data kept after a connection is removed.

### Cited Findings
- Claude rebuilt memory on 10 July 2026, replacing the old daily summary with separate categorised entries; on 25 Aug 2026 it added a Topics list in Settings > Memory where each remembered item can be edited or deleted, and made retention of sensitive personal information user-configurable. — [Claude release notes](https://support.claude.com/en/articles/12138966-release-notes) (via search summary); [TechPP tracker](https://techpp.app/update-tracker/claude-app-all-updates-changelog) (secondary)
- ChatGPT has two layers with unequal visibility: saved memories (listed, deletable individually, or by asking in chat) and "reference chat history" (no equivalent list). Controls live in Settings > Personalization > Memory. — [OpenAI Help, Memory in ChatGPT](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)
- An in-chat "Memory updated" notice doubles as an entry point to "Manage memories". — [OpenAI, Memory and new controls for ChatGPT](https://openai.com/index/memory-and-new-controls-for-chatgpt/)
- Gotcha: deleting a chat does not delete a memory saved from it; it must be removed directly. Turning off chat-history reference removes that derived information within 30 days. — [OpenAI Help](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)
- Meta Muse stores memory in a user-editable MEMORY.md file under Assistant → Identity → Memory; the user can also ask in chat to delete something. — [Pluto Security guide](https://pluto.security/blog/securing-meta-muse/) (secondary)
- Pulse lets users "view or delete your feedback history". — [OpenAI, Introducing ChatGPT Pulse](https://openai.com/index/introducing-chatgpt-pulse/)
- Claude Duet: unplugging an app does not purge what was stored from it. — [TechSifted](https://techsifted.com/reviews/claude-duet-review-2026/) (secondary)
- An essay on dots frames accumulated context as both the product's value and a dependency, raising portability and inspectability concerns. — [Berk Bayri](https://berkbayri.com/writing/openai-dots-is-a-test-of-whether-ai-can-carry-a-goal-not-just-complete-a-task)
- Apple HIG (Machine learning): explicit feedback should be voluntary, plainly worded, and take effect immediately and persistently. — [Apple HIG, Machine learning](https://developer.apple.com/design/human-interface-guidelines/machine-learning)

### Inferences
- Memory screen: plain-language facts grouped by topic, each showing where it came from (a link to the message or connected account) and when; edit, delete, and "don't remember things like this".
- Show a small "Remembered: …" chip in the thread when a fact is saved, tappable to edit or undo.
- Support "forget that" in conversation, with a confirmation of exactly what was removed.
- Make the invisible layer visible: when an answer relies on a memory, let the user tap to see which one.
- Offer export of all memory, which answers the portability concern and suits a self-hosted product.

### Gaps
- No design critique or user research on the new Claude Topics list or ChatGPT's "Memory summary" view was found.
- Gemini's memory controls were not researched.

## 8. Voice and multimodal input

### Takeaway
Evidence on push-to-talk versus always-listening live voice is mixed and mostly from engineers, not user research. Push-to-talk is more predictable and private; live voice feels more natural but brings barge-in and echo failures. Offering both, with a transcript, is the common recommendation.

### Cited Findings
- A practitioner interview favours push-to-talk for predictability and less code; live streaming's hidden cost is coordinating voice detection, echo handling and cancellation. Their hardest production bug: on some handsets the agent's own speech triggered its voice detection. — [WebRTC.ventures, Sept 2026](https://webrtc.ventures/2026/09/voice-ai-interruption-handling-state-machines-vs-streaming/)
- Privacy argument for push-to-talk: the microphone is active only while the key is held; toggle mode should be opt-in. The same guide concedes push-to-talk has accessibility downsides. — [Clicky AI](https://clicky-ai.com/blog/push-to-talk-ai-chrome-2026) (vendor)
- Counter-evidence: in a point-of-sale assistant study, users kept needing reminders to press the button. — [arXiv 2406.04851](https://arxiv.org/pdf/2406.04851) (2024, older)
- Full duplex brings backchannels and interruption without saying "stop"; keep a push-to-talk button, transcripts and switch control as accessibility fallbacks. — [Refact, Voice UI Design](https://refact.co/insights/digital-product/voice-user-interface-design) (secondary)
- OpenAI's GPT-Live (announced 8 July 2026, per one article) makes turn-taking a continuous model decision. — [Towards Deep Learning](https://www.towardsdeeplearning.com/when-interruptions-and-silence-became-intelligence-3ffa7e9e8e9b) (secondary)
- Pickle merges voice calls and text into the same thread. — [usecarly.com](https://www.usecarly.com/blog/pickle-ai/) (secondary)
- Sesame's iPhone preview (June 2026) is voice-first with four named agents; search, notes and summaries happen within one spoken session. — [Buzzing Tech News](https://buzzingtechnews.com/sesame-launches-iphone-voice-ai-app-with-four-agents/) (secondary)
- Claude mobile added health and fitness data analysis on iOS and Android (12 Jan 2026). — [Claude release notes](https://support.claude.com/en/articles/12138966-release-notes) (via search summary)

### Inferences
- Start with hold-to-talk dictation in the composer (transcript appears in the thread, editable before sending), then add a live voice mode as a second step.
- Voice sessions should write their transcript into the single thread, so the record stays in one place.
- Approval of risky actions during voice should fall back to a visible card, not a spoken "yes".

### Gaps
- No NN/g or other rigorous 2026 study comparing push-to-talk and live voice for assistants was found.
- Camera, photo and file input patterns were not researched in depth; no sourced findings.

## 9. Onboarding

### Takeaway
Get to one useful result in minutes, connect accounts one at a time as needed, and make the first job a morning brief or inbox triage run immediately, in read-only mode. Evidence here is vendor guides, not measured data.

### Cited Findings
- Time to first task is pitched at a few minutes; integrations are added one approval at a time as needed, not up front. — [Vellum](https://www.vellum.ai/blog/what-can-a-personal-ai-assistant-do) (vendor)
- The recommended first task is the morning briefing or inbox triage, because it recurs daily and the output is easy to check. — [Vellum](https://www.vellum.ai/blog/what-can-a-personal-ai-assistant-do); [PromptZone](https://www.promptzone.com/ailoot/what-can-a-personal-ai-assistant-actually-do-2026-4d2) (secondary)
- Keep scope narrow: one inbox and one calendar, and get the briefing right before adding anything; start in a read-only "briefing mode". — [Jamout](https://jamout.ai/blog/how-to-build-your-first-ai-executive-assistant-in-claude-7-steps-for-busy-business-owners) (secondary)
- Run the first brief immediately on day one, in the same form the scheduled one will take. — [digitalpeople.online](https://www.digitalpeople.online/agent-builder/ai-calendar-assistant) (vendor)
- One timeline: about 30 hands-on minutes, of which permission screens for email and calendar take about 7; then a two-week lookback over existing history as background warm-up. — [Sistava](https://sistava.com/en/insights/set-up-a-personal-ai-assistant-in-an-afternoon) (vendor)
- One account suggests a first week under a draft-only rule; the first two or three days are a net time cost because of tuning. — [Writingmate](https://writingmate.ai/blog/ai-personal-assistant-2026-delegate-draft-review-keep-manual-one-week-setup-test) (vendor)
- dots onboarding is light: name the dot and customise its character; permission requests come gradually during use. Muse also lets users rename the agent and change its avatar. — [MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/); [9to5Mac](https://9to5mac.com/2026/09/08/meta-ai-launches-muse-personal-agent-including-a-new-mobile-app-for-iphone/)
- Smashing Magazine: use onboarding to set autonomy low and let users raise it over time. — [Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/)
- Microsoft's guidelines (2019, older) for first contact: make clear what the system can do and how well it can do it. — [Microsoft Research](https://www.microsoft.com/en-us/research/project/guidelines-for-human-ai-interaction/)

### Inferences
- First-run flow: sign in → say hello in the thread → connect calendar (one tap, read-only) → assistant immediately produces "your day" → offer to make it a daily brief and pick the time → suggest mail next.
- The onboarding is the conversation itself; no separate wizard beyond sign-in.
- Start every action type at "ask first" and offer to relax a rule after the user has approved the same thing several times.

### Gaps
- No measured activation or retention data for assistant onboarding was found; all sources are vendor guides.

## 10. Multi-user households

### Takeaway
The emerging pattern is two memory spaces, personal (owner-only) and household (shared), with sharing opt-in per item. No product found matches "several people, each with their own private connections, one shared home server"; Google's CC is the closest reference.

### Cited Findings
- Google CC household version (Google Labs, 17 Sept 2026): up to six people; the agent has its own Google account; memory is sorted by owner — household-level (grocery list, favourite restaurants) and per-person (dietary preferences, time zones). Sharing is per sender or per item. One guide cautions that no independent audit backs the privacy claims. — [Beevaults](https://beevaults.com/google-cc-family-ai/); [Technology.org](https://www.technology.org/2026/09/18/google-cc-ai-agent-families-households/); [Digital Trends](https://www.digitaltrends.com/cool-tech/googles-new-ai-agent-wants-to-take-the-stress-out-of-running-a-family/) (secondary)
- Gemini for Home (unreleased, from app teardown): a two-tier Memory area — a personal tier visible only to its owner, and a household tier every home admin can view and edit — with a warning that deleting a household entry cannot be undone and removes it for everyone. — [Nerdschalk](https://nerdschalk.com/google-home-could-make-gemini-remember-the-household-without-exposing-everything/) (teardown; unreleased)
- A small third-party product (Cinnamon AI) advertises the same two-space pattern, with memories stored as plain-language facts users can inspect and delete. — [HN Showcase](https://hnshowcase.com/post/50590827/gemini-based-agent-for-households) (secondary)
- Pickle lets friends and their agents join group chats alongside the user's own AI. — [RuntimeWire](https://runtimewire.com/article/pickle-personal-ai-agent-social-app)
- Alexa+ offers shared calendars and to-do lists on the web. — [Technology.org](https://www.technology.org/2026/09/18/google-cc-ai-agent-families-households/) (passing mention)

### Inferences
- Default everything to private per user: thread, memory, connections, activity log. Sharing is an explicit act on a single item ("share with household"), and shared items are labelled with who added them.
- Any household-level fact should be visibly marked as shared at the moment it is saved, with a warning before deletion.
- The assistant must never reveal one member's private data when answering another, even indirectly ("Dad is busy then" is acceptable only if the calendar was shared as free/busy).
- Admin powers (adding users, server settings) should not include reading other members' threads or memory, and the app should say so in plain words.

### Gaps
- No source on Alexa+ private-versus-shared memory design.
- No source on children's accounts or parental controls in assistant apps.
- No source on fast user switching on a shared device.

## 11. Notable failures, anti-patterns, and published design guidance

### Takeaway
The clearest lessons: an assistant must do more than the phone already does, be fast and reliable before it is ambitious, never act without showing its hand, and never bury the user in prompts or notifications.

### Cited Findings
- Humane AI Pin: service ended 28 Feb 2025; assets went to HP; reportedly under 10,000 units sold; $700 plus $24 a month while still needing a phone; overheating and short battery life. — [TechRadar](https://www.techradar.com/computing/artificial-intelligence/from-the-ai-pin-to-microsoft-tay-5-ai-products-that-ended-in-disaster-and-why-they-failed); [Bossa Research](https://bossaresearch.com/en/blog/anatomy-of-a-failure-humane-ai-pin) (secondary)
- Rabbit R1: unclear purpose; inconsistent touchscreen behaviour between menus; low daily use among early buyers. — [IEEE Spectrum](https://spectrum.ieee.org/ai-gadgets-2024); [TechRadar](https://www.techradar.com/computing/artificial-intelligence/from-the-ai-pin-to-microsoft-tay-5-ai-products-that-ended-in-disaster-and-why-they-failed)
- Friend pendant: faulted for latency, forgetfulness and a fuzzy concept. — [Everyday AI Tech](https://www.everydayaitech.com/en/articles/ai-gadgets-flop-2025) (secondary; only one source)
- Shared lesson from post-mortems: the devices "did less than the phone already in your pocket"; the better route is AI folded into familiar tools without demanding big behaviour changes. — [Bossa Research](https://bossaresearch.com/en/blog/anatomy-of-a-failure-humane-ai-pin) (secondary)
- OpenAI dots: no search in the thread; heavy scrolling; one thread cannot organise several projects. — [MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/)
- Claude Duet: separate app annoyed users; no way to watch or take over the browser; timer-based checks delay urgent items; data kept after disconnecting an app; approval fatigue acknowledged. — [TechRadar](https://www.techradar.com/ai-platforms-assistants/anthropic-finally-ends-the-wait-list-for-its-proactive-claude-duet-ai-agent-but-some-users-arent-happy-it-comes-as-a-separate-app); [TechSifted](https://techsifted.com/reviews/claude-duet-review-2026/) (secondary)
- Poke: reliability and inconsistent proactivity; inbox coverage limited to Gmail and Outlook. — [Simone blog](https://simone.app/blog/poke) (competitor blog); [Product Hunt thread](https://www.producthunt.com/p/poke-by-interaction-co/a-week-with-poke-review-a-promising-start-for-a-proactive-ai-assistant)
- Pulse: suggestions for already-finished work; lag on time-sensitive items; "chatbait" concern. — [OpenAI](https://openai.com/index/introducing-chatgpt-pulse/); [Tom's Guide](https://www.tomsguide.com/ai/chatgpt-pulse-is-here-now-ai-starts-the-chat-and-curates-your-feed)
- Muse: Meta's terms put responsibility for fixing errors, including those involving third parties, on the user; an analyst argues that control granted by a platform is different from control the user holds independently. — [Meta help](https://www.meta.com/help/superintelligence/1385290430137537/) (via search summary); [Customer Futures](https://www.customerfutures.com/p/part-2-your-ai-agent-isnt-in-charge)
- Anti-patterns named in design literature: acting without a preview (users feel "ambushed"); one global autonomy switch; raw logs as explanations; hidden tool calls; guessing confidently when unsure; undisclosed undo windows; frictionless approvals ("agentic sludge"). — [Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/); [MetaCTO](https://www.metacto.com/blogs/ai-chat-ux-patterns-production); [Pixelmojo](https://www.pixelmojo.io/blogs/from-ux-to-ax-design-when-ai-becomes-coworker)
- NN/g chatbot guidelines (May 2026, via secondary): set scope clearly; on confusion, admit it, offer a couple of interpretations, and give a way out. — [Ultimate Design Tools](https://ultimatedesigntools.com/blog/wire-nng-chatbot-guidelines/) (secondary)
- NN/g, "AI Agents as Users" (April 2026): good accessibility markup (labels, roles, hierarchy) also makes an app usable by other agents, at far lower cost than screenshots. — [NN/g](https://www.nngroup.com/articles/ai-agents-as-users/)
- Apple HIG (Generative AI): apps should stay useful without the generative feature; scope features narrowly and disclose that errors are possible. — [Apple HIG, Generative AI](https://developer.apple.com/design/human-interface-guidelines/generative-ai) (via search snippet)

### Inferences
- A self-hosted phone app avoids the gadget failure (it lives on the device people already carry) but inherits the reliability risk: a home server that is unreachable must degrade clearly ("can't reach home — queued"), not silently.
- "No model picker, no effort setting" was praised; keep configuration out of the main experience.
- The two most repeated complaints about the 2026 agents are findability of past work and noise (prompts and notifications). Both are design problems, not model problems.

### Gaps
- No dedicated post-mortem of the Friend pendant was found.
- No official PAIR or HAX update for agents was found; both remain pre-agent guidance.
- No Anthropic or OpenAI first-party design guidance for agent UX was retrieved.
- Gemini, Perplexity assistant, Notion AI, Manus and Dia were not researched in this session.
