# How shipped products and agent frameworks handle one long or never-ending LLM conversation

Researched 2026-12-17. "Today" in these notes means December 2026. Where a source is older, its date is given.
Where something comes from reverse-engineering or a third party rather than the vendor, it says so.
Local source checks were made against the versions installed in `src/agent/.venv`: `pydantic_ai_slim` 2.81.0, `pydantic_ai_harness` 0.81.0, `anthropic` 2.20.0.

## 1. Anthropic: Claude API compaction and context editing, the memory tool, Claude Code, Claude.ai memory and chat search

### Takeaway
Anthropic now offers three server-side ways to shrink a long conversation. (a) **Compaction on demand** (beta `compact-2026-09-04`): you ask for a summary when you choose, and you can keep recent turns word for word. (b) **Compaction at a token threshold** (beta `compact-2026-01-12`, edit `compact_20260112`): default trigger 150,000 input tokens, minimum 50,000. (c) **Context editing**: clears old tool results and old thinking by rule. Each one returns a signed `compaction` block that you store; the API then ignores everything before it. Your client keeps the full history if it wants to. Claude Code keeps the full transcript on disk, sends the model a summary plus reloaded files and instructions, and since 2026 also compacts a conversation you have left idle for about an hour, before its one-hour prompt cache runs out. Claude.ai keeps per-topic memory notes and a separate search over past chats that runs only when needed.

### Cited Findings

**Claude API: overview and choosing a mode**
- Compaction "replaces the older turns of a conversation with a summary that Claude writes on the server". Anthropic recommends "on-demand compaction wherever it is available". — [Compaction overview](https://platform.claude.com/docs/en/build-with-claude/compaction)
- Comparison table from the same page:
  - On demand: you decide when, and you send the block first in `messages` in place of the messages it summarises. Recent turns can stay word for word. It can run in the background. Kept turns keep their thinking on preserved-thinking models.
  - Threshold: the API decides when input tokens reach the trigger. You append the response as usual and "the API drops what came before the block". It cannot run in the background. Kept turns do not keep their thinking: you must strip it or use `prefix_mismatch_behavior: "drop_block"`.
  - Your own summariser: thinking in kept turns "fails the prefix check".
  - Source: [Compaction overview](https://platform.claude.com/docs/en/build-with-claude/compaction)

**Compaction on demand (`compact-2026-09-04`)**
- You send the conversation as it stands with `"compaction": {"type": "summarize"}`. The API "summarizes every message in the request once, generates no reply after it, and returns the block alone with `stop_reason` `"compaction"`". The block "holds the summary as text you can read, and a signature. Send it in future requests exactly as it came." — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- You should send the same `system` and `tools` as the conversation, because the summariser reads them. The summary call uses "the request's model, `system`, `tools`, thinking settings, and `max_tokens`". — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- `compaction` cannot be combined with `context_management` on one request. — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- No trigger is built in. The doc's loop adds `input_tokens + output_tokens` from the last response, plus `cache_read_input_tokens` and `cache_creation_input_tokens` when caching is on, and compacts when that passes a limit you choose. — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- Custom `instructions`: up to 16,384 characters, and they replace the default prompt entirely. "The summarizer reads the whole conversation, earlier thinking included, with or without `instructions`." — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- Compacting again: "The new block summarizes the old summary and everything after it. From then on, send only the newest block." — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- Billing: the summary call is billed like any request and reported in `usage.iterations` as a `compaction` entry. Sending a block back later "adds no compaction cost". — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- Two silent mistakes: leaving the block out (Claude gets no summary), or leaving the summarised messages after the block (they are sent again). — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- System messages and effort settings: `role: "system"` messages inside the summarised range are summarised, so "their text instructions stop applying once the block replaces them". A per-message effort level they set is not carried over either. — [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- Keeping recent turns: "No parameter sets which turns are kept. You pick a cut point." You send only the older turns to be compacted. The next request is the block, then the kept turns "exactly as they are in your history, thinking blocks included". The cut must not split a tool call from its result. The example keeps 2 turns. — [Compaction that keeps recent turns](https://platform.claude.com/docs/en/build-with-claude/compaction-keep-recent-turns)
- Background compaction: "The request runs while work continues, and you swap the block in when it arrives." Turns taken after the compaction request "follow the block unchanged". — [Compaction overview](https://platform.claude.com/docs/en/build-with-claude/compaction); [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)

**Compaction at a token threshold (`compact-2026-01-12`, edit `compact_20260112`)**
- Parameters:
  - `trigger` defaults to `{"type":"input_tokens","value":150000}`, minimum 50,000.
  - `pause_after_compaction` defaults to false. When true, the request stops with `stop_reason: "compaction"` so you can reinsert recent turns.
  - `instructions` replaces the default prompt entirely.
  - Source: [Compaction at a token threshold](https://platform.claude.com/docs/en/build-with-claude/compaction-threshold)
- "On later requests, the API ignores all content blocks before the last `compaction` block. Keeping your original messages is always safe." — [Compaction at a token threshold](https://platform.claude.com/docs/en/build-with-claude/compaction-threshold)
- Thinking: "Thinking blocks from before a `compaction` block are not carried forward, so the summary is all the model retains from that work." On the newest models (Fable/Mythos 5.x, Opus/Sonnet/Haiku 5.5), a request with custom `instructions` "summarizes only the visible conversation, without earlier thinking blocks". — [Compaction at a token threshold](https://platform.claude.com/docs/en/build-with-claude/compaction-threshold)
- One of the default prompts, verbatim: "You have written a partial transcript for the initial task above. Please write a summary of the transcript. The purpose of this summary is to provide continuity so you can continue to make progress towards solving the task in a future context, where the raw history above may not be accessible and will be replaced with this summary. Write down anything that would be helpful, including the state, next steps, learnings etc. You must wrap your summary in a <summary></summary> block." The page notes that the default varies by model. — [Compaction at a token threshold](https://platform.claude.com/docs/en/build-with-claude/compaction-threshold)
- Caching advice: put `cache_control` on the compaction block, and a breakpoint at the end of the system prompt, so "the system prompt then stays cached across compactions". — [Compaction at a token threshold](https://platform.claude.com/docs/en/build-with-claude/compaction-threshold)
- The trigger is checked at each sampling step, so one request can compact more than once. Message threads accept only `pause_after_compaction: true` with no instructions. Opus 4.5, Sonnet 4.5 and Haiku 4.5 do not support it. — [Compaction at a token threshold](https://platform.claude.com/docs/en/build-with-claude/compaction-threshold)

**Context editing (`context-management-2025-06-27`)**
- `clear_tool_uses_20250919`:
  - Default trigger 100,000 input tokens. Keeps the last 3 tool uses.
  - Replaces cleared results with placeholder text. Tool inputs are kept unless `clear_tool_inputs` is set.
  - `clear_at_least` exists so that each clear is worth the cache rewrite.
  - Source: [Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)
- `clear_thinking_20251015`:
  - With this edit present, `keep` defaults to 1 thinking turn.
  - Without the edit, the model's own default applies: Opus 4.5+, Sonnet 4.6+ and Haiku 5.5+ keep all earlier thinking. Older models keep only the current turn's thinking.
  - Source: [Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)
- "Context editing is server-side. Your client keeps the full, unmodified history and doesn't need to sync with the edited version." On preserved-thinking models, server-side context management "never invalidates thinking blocks". — [Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)
- Client-side SDK compaction (`compaction_control`, default threshold 100,000) is deprecated. It was removed from the Python SDK at v1.0. It replaced the entire history with the summary. — [Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)

**Memory tool (`memory_20250818`)**
- Client-side. Claude asks for file operations under `/memories` (view, create, str_replace, insert, delete, rename), and your application stores the files. Status: stable on all Claude 4 and later models. — [Memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)
- The API auto-injects this system text: "IMPORTANT: ALWAYS VIEW YOUR MEMORY DIRECTORY BEFORE DOING ANYTHING ELSE … ASSUME INTERRUPTION: Your context window might be reset at any moment, so you risk losing any progress that is not recorded in your memory directory." — [Memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)
- Pairing with context editing: when context nears the clearing threshold, "Claude receives a warning to save important information to memory files before it's cleared". Recommended for long agents: compaction plus memory, since "memory preserves the information that must survive summarization". — [Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing); [Memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)

**Anthropic engineering guidance (29 September 2025)**
- Claude Code compaction "preserves architectural decisions, unresolved bugs, and implementation details", drops redundant tool outputs, and continues with "the five most recently accessed files".
- Tool-result clearing is "one of the safest lightest touch forms of compaction".
- Sub-agents return condensed summaries of "1,000-2,000 tokens".
- Source: [Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)

**Claude Code**
- Full transcript is kept: "Each message, tool use, and result is written to a plaintext JSONL file under `~/.claude/projects/`". Sessions are independent. Cross-session continuity comes from auto memory (the first 200 lines or 25KB of MEMORY.md load at start) and CLAUDE.md. — [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works)
- What survives compaction:
  - System prompt and output style.
  - Reloaded from disk: project-root CLAUDE.md, auto memory, the plan-mode plan, and a fresh git status.
  - Up to "five of the most recently modified files", as text or as a path.
  - Invoked skill bodies, up to per-skill and total caps (oldest dropped first).
  - Context that hooks added earlier is summarised with the rest. Path-scoped rules and nested CLAUDE.md files are summarised away until they are triggered again.
  - Source: [Explore the context window](https://code.claude.com/docs/en/context-window)
- You can steer the summary with a "Compact Instructions" section in CLAUDE.md, or `/compact <focus>`. `/rewind` offers "Summarize from here / up to here". `/autocompact 500k` sets the window. — [Explore the context window](https://code.claude.com/docs/en/context-window); [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works)
- Thrashing guard: auto-compaction stops after a few attempts if one oversized item refills the context. — [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works)
- **Idle compaction** (`idleCompaction`, on by default, Claude Code v2.1.290 or later):
  - It compacts a conversation "you've stepped away from" when all of these hold: it is on the one-hour prompt-cache lifetime; context has reached the threshold (default 200,000 tokens); and "about an hour has passed since the last request".
  - The notice reads "Compacted while idle, before the prompt cache expired".
  - Source: [Settings reference, idleCompaction](https://code.claude.com/docs/en/settings-reference#idlecompaction)
- Why the timing matters: the summary request reuses the conversation's cached prefix. "After a break longer than the cache lifetime, there is no cache left to read, so the summarization request reprocesses that history as uncached input." — [Prompt caching: compacting the conversation](https://code.claude.com/docs/en/prompt-caching#compacting-the-conversation)
- **Precompute compaction** (`precomputeCompactionEnabled`): writes the summary "in the background before your context fills up". On by default for Pro, Max, Ultra and Team. Each background summary counts toward usage. — [Settings reference](https://code.claude.com/docs/en/settings-reference#precomputecompactionenabled)
- Telemetry: the `claude_code.compaction` event carries `trigger` (auto/manual), `pre_tokens`, `post_tokens` and `precompute_reuse`. — [Monitoring usage](https://code.claude.com/docs/en/monitoring-usage#compaction-event)
- Thresholds, **third-party and GitHub issues, not official docs**:
  - On a 200K window, auto-compact fires at about 83.5%, about a 33K buffer. It was about 77-78% in older versions.
  - `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` can only lower the threshold (`Math.min` clamp).
  - On 1M-context Opus 4.6, compaction moved to about 400K in v2.1.92.
  - Sources: [Issue #31806](https://github.com/anthropics/claude-code/issues/31806); [Issue #43989](https://github.com/anthropics/claude-code/issues/43989). The official docs point to a "Default auto-compact thresholds" table on the [model-config page](https://code.claude.com/docs/en/model-config#default-auto-compact-thresholds), which I did not read in full.

**Claude.ai memory and chat search**
- Current memory: "saves memory as individual topics during chats, not as a summary written after each conversation".
  - On Pro, Max and Ultra, a background review links notes, merges duplicates, and moves outdated lines under a History heading. It adds no new facts.
  - The legacy experience is a summary "updated every 24 hours". A search summary says the switch happened in July 2026; the help page itself gives no date.
  - Source: [Claude help: chat search and memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)
- Scope: each project has its own memory and can also use non-project memory. Incognito chats are excluded. Deleting a chat does not delete memories made from it. — [same](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)
- Chat search: uses RAG (retrieval-augmented generation, meaning a search whose hits are pasted into the prompt). It "shows up as a tool call", cites the original chats, and never crosses project boundaries. Paid plans only. — [same](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)
- Launch dates and tool names, **2025 third-party**: chat search launched 2025-08-11. The tools were named `conversation_search` and `recent_chats`. — via search summary of [alignednews](https://alignednews.substack.com/p/claude-can-now-search-your-past-conversations) (older, may be out of date)

### Inferences
- Anthropic's API is now built for "store everything, send less". The client may keep its whole history, because the API ignores what precedes the last compaction block (threshold mode) or never sees it (on-demand mode).
- On-demand compaction with a kept tail is the only Anthropic mode that keeps the thinking in recent turns valid on preserved-thinking models.
- Claude Code's idle compaction shows that one shipped product triggers compaction on cache economics (an idle hour before the one-hour cache expires), not only on size.

### Gaps
- Claude Code's own compaction prompt is not published. I found only third-party reconstructions and did not verify them.
- The exact official per-model auto-compact thresholds table was not read.
- The page on background compaction and "conditions for kept thinking to stay valid" was not read in full.
- How Claude.ai handles one very long single chat (whether and when it compacts) was not found in any primary source read.

## 2. OpenAI: ChatGPT memory, Responses API state and compaction, Codex CLI, Agents SDK sessions

### Takeaway
ChatGPT does not compact one chat into a visible summary. Instead it injects a memory profile into every new chat: saved facts, a summary of you, and short notes from recent chats. Since June 2026 these are unified into one memory with an editable summary. The Responses API offers server-side compaction (`context_management.compact_threshold`), a standalone `POST /responses/compact` endpoint, and an explicit `compaction_trigger` item. All of them return an encrypted, opaque compaction item. Codex CLI compacts at 90% of the window by default. It rebuilds history as recent user messages kept word for word (20K-token budget locally, about 64K remotely per teardowns), plus the re-injected instructions, plus the summary or encrypted item.

### Cited Findings

**ChatGPT memory**
- Two original features:
  - "Saved memories" are stored separately from chats, so deleting a chat does not delete them.
  - "Reference chat history" draws on past chats. "There is no separate storage limit for what ChatGPT can reference through chat history." Turning it off schedules that derived information for deletion within 30 days.
  - It "looks for relevant context when it is likely to improve a response" rather than on every response.
  - "Project-only memory" limits referencing to one project.
  - Source: [OpenAI Memory FAQ](https://help.openai.com/en/articles/8590148-memory-faq)
- 2026 timeline, **taken from a search summary of OpenAI's release notes; I did not open the notes page myself**:
  - 15 January 2026: more reliable recall of specific details, with past chats shown as sources.
  - 5 May 2026: personalised answers show sources (memory, past chat, file or email).
  - 4 June 2026: a new memory system with an "editable memory summary", replacing the two separate settings (kept as legacy). Extended to Go and Free on 9 June.
  - Source: [ChatGPT release notes](https://help.openai.com/en/articles/6825453-chatgpt-release-notes)
- **Reverse-engineered, 2025, older**:
  - The memory profile is injected into the system prompt in sections: "Model Set Context" (saved memories, written by a `bio` tool), "Assistant Response Preferences", "Notable Past Conversation Topic Highlights", "Helpful User Insights", "Recent Conversation Content", and "User Interaction Metadata".
  - "Recent Conversation Content" held about 40 recent conversations and contained only what the user typed, not the assistant's replies.
  - Sources: [Embrace The Red (Rehberger)](https://embracethered.com/blog/posts/2025/chatgpt-how-does-chat-history-memory-preferences-work/); [Hacker News comment](https://news.ycombinator.com/item?id=43884978); [Shlok Khemani](https://www.shloked.com/writing/chatgpt-memory-bitter-lesson)
- Rehberger warns that dumped prompts can contain hallucinated entries. — [Embrace The Red](https://embracethered.com/blog/posts/2025/chatgpt-how-does-chat-history-memory-preferences-work/)
- **Secondary source**: a Mem0 write-up describes a background "Dreaming" process that rewrites the memory profile from past chats. Not confirmed by OpenAI in what I read. — [Mem0 on X](https://x.com/mem0ai/article/2071990201531118063)

**Responses API conversation state**
- State can be managed three ways: manually, with `previous_response_id`, or with the Conversations API. Responses are kept 30 days by default. "Conversation objects and items in them are not subject to the 30 day TTL." With `previous_response_id`, "all previous input tokens … are billed as input tokens". — [Conversation state](https://developers.openai.com/api/docs/guides/conversation-state)

**Responses API compaction**
- Server-side: set `context_management` with `compact_threshold`. Crossing it "prunes context before continuing inference".
- Standalone: `POST /responses/compact` returns a new compacted window "including retained items from the previous window". It is stateless and ZDR-friendly (zero data retention).
- Explicit: append a `{"type":"compaction_trigger"}` item.
- The compaction item "is encrypted … opaque and not intended to be human-interpretable". It "carries forward key prior state and reasoning".
- You may drop items before the latest compaction item yourself, but not when using `previous_response_id`.
- Source: [Compaction guide](https://developers.openai.com/api/docs/guides/compaction)

**Codex CLI (open source)**
- Local compaction prompt, verbatim from source: "You are performing a CONTEXT CHECKPOINT COMPACTION. Create a handoff summary for another LLM that will resume the task. Include: Current progress and key decisions made; Important context, constraints, or user preferences; What remains to be done (clear next steps); Any critical data, examples, or references needed to continue. Be concise, structured, and focused on helping the next LLM seamlessly continue the work." — [codex-rs/prompts/templates/compact/prompt.md](https://github.com/openai/codex/blob/main/codex-rs/prompts/templates/compact/prompt.md)
- `const COMPACT_USER_MESSAGE_MAX_TOKENS: usize = 20_000;` in `codex-rs/core/src/compact.rs`. `build_compacted_history` keeps the newest user messages, working backwards, up to that budget. The summary is prefixed with `SUMMARY_PREFIX`. — [compact.rs](https://github.com/openai/codex/blob/main/codex-rs/core/src/compact.rs)
- **Third-party teardowns of the source**:
  - Auto-compact defaults to 90% of the context window. `model_auto_compact_token_limit` can only lower it. Examples: 244,800 on a 272,000 window; 450,000 on 500,000. In 0.166.0 it cannot be turned off.
  - For OpenAI models Codex calls `/responses/compact`. "Remote compaction v2" rebuilds history as real user messages kept verbatim (newest first, about 64K-token budget), then re-injected instructions, AGENTS.md and environment, then the opaque item.
  - Sources: [osolmaz gist](https://gist.github.com/osolmaz/a38acf6e522df67530e3ed47c80fdcd5); [dev.to: 90% rule](https://dev.to/its-tahir/i-read-codexs-source-to-find-when-it-auto-compacts-its-90-and-you-cant-turn-it-off-3fd6); [rwilinski.ai teardown](https://rwilinski.ai/posts/harness-teardown/). Older 2025 write-ups say 20K for both paths.

**OpenAI Agents SDK sessions**
- Storage backends: `SQLiteSession` (default), `RedisSession`, `SQLAlchemySession`, `OpenAIConversationsSession`, `EncryptedSession` (adds encryption and a time-to-live).
- `OpenAIResponsesCompactionSession` wraps another session, calls `responses.compact` after each turn when `should_trigger_compaction` says so, and "clears and rewrites the session history".
- `SessionSettings(limit=N)` sends only the last N items, which "can split a turn".
- Source: [Agents SDK: Sessions](https://openai.github.io/openai-agents-python/sessions/)

### Inferences
- OpenAI's API compaction is opaque, so a product built on it cannot show the user what the model "remembers" from the compacted part. Anthropic's block is readable text plus a signature.
- Both Codex and pydantic-ai-harness keep the user's own recent messages verbatim. User words are treated as the most important thing to preserve exactly.
- The Agents SDK compaction session overwrites the stored history. To keep the full transcript you would need a separate store.

### Gaps
- No official documentation of how ChatGPT handles one very long single chat (truncation versus summarisation). I found nothing primary.
- The default `compact_threshold` value and the list of supported models for Responses compaction are not stated in the guide.
- Codex remote-v2 64K budget comes from third parties only.

## 3. Google Gemini: memory and personal context, context caching, whether it summarises

### Takeaway
The Gemini app has a "Memory" feature that learns from past chats, plus a memory summary and saved instructions. The Gemini API has no built-in conversation summarisation or compaction. Developers manage history themselves, helped by implicit prefix caching and server-side state in the Interactions API.

### Cited Findings
- Gemini app:
  - "Your past chats with Gemini" launched 13 August 2025.
  - In March 2026 it was renamed Memory under "Personal Intelligence", with import from other AI apps.
  - The Privacy Hub describes a "memory summary" to view, edit and delete what Gemini understands about you.
  - Excluded from "Gems or Live chats" per the help page, although a 2026-08-26 announcement says Live now remembers past chats.
  - Source: search summary citing the [Gemini Apps Privacy Hub](https://support.google.com/gemini/answer/13594961?hl=en). Mostly third-party summaries; mechanism (retrieval versus a summary injected every time) undocumented.
- Gemini API caching:
  - Implicit caching is on by default on 2.5 and newer, with no storage fee. Implicit entries live up to 24 hours in memory, best effort.
  - Minimum cacheable size: 4,096 tokens on Gemini 3 and 4; 2,048 on 2.5.
  - Cached input discount: 90-95%.
  - "No built-in summarization or compaction of conversation history" is described.
  - The Interactions API `previous_interaction_id` keeps turns on the server but not tools, system instruction or config.
  - Source: [Gemini API context caching](https://aistudio.google.com/docs/caching)

### Inferences
- Among the big three API vendors, Google alone leaves compaction entirely to the developer as of December 2026.

### Gaps
- No primary source on how the Gemini app handles one long chat, or on how Memory is retrieved.

## 4. Companion apps built around one endless conversation: Character.ai, Replika, Pi, Nomi, Kindroid

### Takeaway
Companion apps all split memory into layers:
- a small verbatim recent window;
- a medium-term compressed layer (Kindroid's "Cascaded Memory", Nomi's medium-term memory);
- long-term facts pulled in by relevance;
- user-written pinned notes that are always sent (Character.ai pins and Story Memory, Kindroid key memories and journals, Nomi backstory).

None publishes token counts. Most of the detail comes from help centers and third-party reviews, not engineering write-ups.

### Cited Findings

**Kindroid** (official help center, the most detailed)
- "Five memory systems": persistent (backstory, key memories, directives, sent with every reply), chat history, cascaded memory, long-term memory, and journal entries. — [Kindroid Help: Memory](https://kindroid.ai/docs/article/memory/)
- Cascaded memory is medium-term. It extends recall to "hundreds or thousands of messages prior" at lower fidelity, and is for subscribers only. — [same](https://kindroid.ai/docs/article/memory/)
- Long-term memory consolidates automatically "at regular intervals" and is recalled by AI relevance scoring. Higher tiers recall more. — [same](https://kindroid.ai/docs/article/memory/)
- Journal entries are recalled by keyphrase match: up to 8 keyphrases, 20-500 characters each, 500 entries per journal. — [same](https://kindroid.ai/docs/article/memory/)
- "Learned Context" holds notes in three fields: relationship (800 characters), facts (1,200), and ongoing threads (800). — [same](https://kindroid.ai/docs/article/memory/)
- A "chat break" resets chat history but keeps cascaded memory unless you reset it. — [same](https://kindroid.ai/docs/article/memory/)

**Nomi**
- Short, medium and "infinite long term memory". The Identity Core (December 2024) lets the Nomi "more actively decide what things are important for them to remember". — [Nomi: Introducing the Identity Core](https://nomi.ai/updates/introducing-the-nomi-identity-core-fostering-dynamic-and-authentic-identities/)
- Mind Map 2.0 (October 2025), **third-party**: per-chat maps of people, places, topics and goals, built from long-term memories. Up to 150 entries can be recalled. A new map may take about 500 messages to form. — search summary of [Nomi reviews](https://companionrank.com/review/nomi-ai)

**Character.ai**
- Pinned Memories (2024, official): "pin 5 messages in each chat". — [Character.ai support: Pinned Memories](https://support.character.ai/hc/en-us/articles/24327914463003-New-Feature-Pinned-Memories)
- **Third-party**: "Chat Memories" (19 May 2025) were a 400-character field sent with every reply, later replaced by "Story Memory". Facts, story memories and recent history share one budget, and saved notes are protected while older chat is trimmed. — [roborhythms](https://www.roborhythms.com/character-ai-adds-chat-memories/); [pocketanimus](https://pocketanimus.com/guides/character-ai-memory/)

**Replika** (third-party, citing help center)
- A "Memory" tab of learned facts that you can read and delete. Chat log display reaches back about 4 months "because of technical limitations". — search summary citing [help.replika.com article](https://help.replika.com/hc/en-us/articles/360000874712-What-does-my-Replika-remember-about-me) (not opened directly)

**Inflection Pi** (2023, older)
- One conversation across web, iOS, WhatsApp, SMS and Messenger. It "remembers 100 turns of conversation with logged-in users across platforms". — [Forbes, 2 May 2023](https://www.forbes.com/sites/alexkonrad/2023/05/02/inflection-ai-ex-deepmind-launches-pi-chatbot/); [Fortune, 3 May 2023](https://fortune.com/2023/05/03/inflection-ai-deepmind-cofounder-mustafa-suleyman-pi-chatbot/)

### Inferences
- The common companion pattern is: always-sent user-curated facts, plus an automatically compressed middle layer, plus relevance-retrieved long-term memories, plus a short verbatim tail.
- Kindroid's chat break is effectively a user-triggered context reset that keeps the compressed middle layer.

### Gaps
- No vendor publishes window sizes, summarisation triggers or prompts.
- Pi's current (2026) memory design: no source found.
- Replika's mechanism: no primary source opened.

## 5. Agent frameworks and memory layers: Letta/MemGPT, Mem0, Zep/Graphiti, LangChain/LangGraph, LlamaIndex, pydantic-ai and pydantic-ai-harness, Cursor

### Takeaway
Frameworks fall into two families:
- **Rewrite the history in place.** LangChain `SummarizationMiddleware` (keep 20 messages), pydantic-ai-harness `SummarizingCompaction` (keep 20 messages, structured summary that it updates rather than re-summarises), Letta (summarise about 30% of the oldest messages, keep about 70%), and Cursor (trained self-summary of about 1,000 tokens).
- **Extract memories alongside the history.** Mem0 (facts; the paper used the last 10 messages plus a running summary), Zep/Graphiti (a time-aware knowledge graph built from episodes, using the last 4 messages for extraction context), and LlamaIndex (flushes old chat into fact and vector blocks).

Letta, Zep and pydantic-ai explicitly keep the original messages after compaction.

### Cited Findings

**Letta (formerly MemGPT)**
- Compaction modes are `sliding_window` (default), `all`, `self_compact_sliding_window` and `self_compact_all`. The "self_compact" modes include the agent's system prompt and tools "for cache compatibility".
- `sliding_window_percentage` defaults to 0.3 (summarise about 30%, keep about 70%), and rises in about 10% steps if still too large.
- `clip_chars` (summary length limit) is 50,000.
- Default summariser model: `claude-haiku-4-5`, `gpt-5-mini` or `gemini-2.5-flash` depending on provider.
- Source: [Letta: Compaction](https://docs.letta.com/guides/core-concepts/messages/compaction/)
- "Even after a compaction / eviction, an agent's old messages are still retrievable via the API (for developers) and retrieval tools (for agents)." Memory blocks are "pinned to the system prompt". — [Letta: Memory](https://docs.letta.com/guides/agents/memory)
- **Third-party**: compaction fires at about 90% of the window. The summary is inserted at index 1, after the system message. Evicted messages stay in "recall memory". — [Arize](https://arize.com/blog/context-management-in-agent-harnesses/); [lin-guanguo code walkthrough](https://lin-guanguo.github.io/llm-memory-research/letta.research/) (may be outdated)

**Mem0**
- Paper (28 April 2025):
  - Extraction uses a conversation summary S plus the last m=10 messages plus the new pair. S is regenerated asynchronously.
  - The update step chooses ADD, UPDATE, DELETE or NOOP against the top s=10 similar memories.
  - p95 latency 1.44 s versus 17.12 s for full context. About 1,764 tokens per query versus about 26,031.
  - Source: [Mem0 paper, arXiv 2504.19413](https://arxiv.org/html/2504.19413)
- Current docs: the Platform and open-source versions are described as "ADD-only" ("New memories are added without overwriting or deleting existing memories"). `infer=False` stores raw transcripts. This conflicts with the paper's UPDATE and DELETE step, so behaviour has changed since. — [Mem0 docs: add](https://docs.mem0.ai/core-concepts/memory-operations/add)

**Zep / Graphiti**
- Paper (20 January 2025):
  - Episodes are a "non-lossy data store" (the raw messages are kept).
  - Extraction uses the current message plus the last n=4 messages.
  - Bi-temporal facts: `t_valid`/`t_invalid` record when a fact was true; `t'created`/`t'expired` record when the system learned or dropped it.
  - Retrieval combines cosine similarity, BM25 keyword search, and breadth-first graph walks, followed by reranking.
  - LongMemEval: up to +18.5% accuracy with about 90% lower latency versus full context.
  - Source: [Zep paper, arXiv 2501.13956](https://arxiv.org/html/2501.13956)
- Current docs: the "Context Block" assembles facts, entities, episodes, thread summaries, observations and a user summary (up to five instructions shape it). — [Zep concepts](https://help.getzep.com/concepts)

**LangChain / LangGraph**
- `SummarizationMiddleware`:
  - `trigger=None` by default, so it never runs until configured.
  - `keep=("messages", 20)`. `_DEFAULT_TRIM_TOKEN_LIMIT = 4000` caps the input sent to the summariser.
  - It keeps tool-call pairs together.
  - It rewrites state with `RemoveMessage(id=REMOVE_ALL_MESSAGES)`, then the summary message ("Here is a summary of the conversation to date:"), then the preserved messages.
  - Its default prompt has sections SESSION INTENT, SUMMARY and ARTIFACTS, among others.
  - Source: [langchain summarization.py](https://github.com/langchain-ai/langchain/blob/master/libs/langchain_v1/langchain/agents/middleware/summarization.py); [SummarizationMiddleware reference](https://reference.langchain.com/python/langchain/agents/middleware/summarization/SummarizationMiddleware)
- Short-term memory docs show `trim_messages` as `@before_model` middleware and `RemoveMessage` for deletion. — [LangChain short-term memory](https://docs.langchain.com/oss/python/langchain/short-term-memory)

**LlamaIndex `Memory`**
- `token_limit` 30,000. `chat_history_token_ratio` 0.7. `token_flush_size` 3,000.
- Flushed messages go to memory blocks: `StaticMemoryBlock`, `FactExtractionMemoryBlock` (summarises when over `max_facts`), and `VectorMemoryBlock` (retrieves similar batches).
- Storage is SQL (in-memory SQLite by default).
- Source: [LlamaIndex Memory](https://developers.llamaindex.ai/python/framework/module_guides/deploying/agents/memory/)

**pydantic-ai (core) and pydantic-ai-harness** (read from installed source)
- Core `CompactionThreshold`: default `fraction=0.85` of the serving model's window, or an absolute `tokens`. The estimate starts from the last reported `input_tokens` and adds about 4 characters per token for newer messages.
- Core `NativeCompaction`: calls the provider's own compaction ("the OpenAI Responses API … and Anthropic's Claude models that compact on demand"). It is sent with the conversation's own settings, so "it reads the prompt cache the conversation's last request wrote".
- Source: `pydantic_ai/capabilities/compaction_threshold.py`, `native_compaction.py` (upstream: [pydantic-ai repo](https://github.com/pydantic/pydantic-ai))
- Harness strategies: `ClampOversizedMessages`, `SlidingWindowCompaction`, `ClearToolResults`, `DeduplicateFileReads`, `SummarizingCompaction`, `InContextCompaction`, `RelevanceCompaction`, `ResetCompaction`, `TieredCompaction` (cheap passes first, "the sensible default"), `FallbackCompaction`, `CompactOnRequest` (the model asks for compaction), `PruneToolResults`, `WarnNearLimits`, and `ReportContextUsage`.
  - Compaction is triggered by `'threshold'`, `'manual'`, `'model_requested'` or `'context_overflow'`. "Pydantic AI has no message-count trigger."
  - Source: [harness compaction README](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/compaction/)
- `SummarizingCompaction`:
  - `keep_messages=20`, `keep_tokens=None`, and `incremental=True`: the earlier summary is fed back as an "anchored" summary to update, which "avoids summary-of-summary decay" (credited to opencode).
  - `keep_user_messages=False` (optional verbatim user tail, 20,000 characters per message). `bridge_prefix` marks a summary written by a different model (credited to Codex).
  - Default prompt sections: Intent, Key decisions, Artifacts, Current state, Next steps, Open questions.
  - Source: `pydantic_ai_harness/compaction/_summarizing_compaction.py`
- `InContextCompaction`: the conversation's own model writes "a third-person summary and verbatim quotes" from the cached prefix. "With a cold cache it has no cost edge." — harness README
- **Store everything, send less, explicitly**: "the run's `result.conversation` keeps the whole history, including what a strategy dropped, so a `ConversationStore` stores every message." Carrying the full history into the next run means compacting it again. To avoid that, pass `result.all_messages()`. — harness README
- Core has prompt-cache collapse detection with a reason `'ttl_expired'`, but no idle or cache-expiry trigger for compaction. — `pydantic_ai/_cache_health.py`

**Cursor**
- Automatic summarisation when nearing the window, plus a `/summarize` command (changelog 1.6, 12 September 2025). — [Cursor changelog 1.6](https://cursor.com/changelog/1-6)
- "Training Composer for longer horizons" (17 March 2026): Composer is trained with RL (reinforcement learning) to summarise itself, with "compaction-in-the-loop". Its prompt is little more than "Please summarize the conversation". — [Cursor blog: self-summarization](https://cursor.com/blog/self-summarization)
- **Secondary**: summaries average about 1,000 tokens versus 5,000+ for prompted ones, with 50% fewer compaction errors. — search summary of coverage of the same post

### Inferences
- The "anchored incremental summary" (update the previous summary rather than summarise the summary) appears in pydantic-ai-harness and opencode. It is the main defence against drift over many compactions in a never-ending conversation.
- Default verbatim tails cluster around 20 messages (LangChain, pydantic-ai-harness), 70% of messages (Letta), or a token budget of user messages (Codex: 20K or 64K).

### Gaps
- Letta's exact trigger percentage and default summariser prompt are not in official docs.
- Whether LangGraph checkpoints keep pre-summary messages: the checkpointer stores per-step snapshots, so older checkpoints probably still hold them. This is an inference, not documented on the pages read.
- Cursor's trigger percentage is unofficial (a DEV.to post claims about 80-90%).

## 6. Across these: who keeps the full transcript but sends the model summary plus recent messages, and who triggers on idle time or cache expiry

### Takeaway
"Store everything, send less" is now the mainstream design:
- Claude Code keeps the full JSONL transcript.
- Anthropic's API lets the client keep all original messages and ignores what precedes the last compaction block.
- Context editing leaves the client history untouched.
- Letta keeps evicted messages searchable.
- Zep keeps raw episodes.
- pydantic-ai's `result.conversation` keeps every dropped message.
- ChatGPT, Claude.ai and Gemini keep chats and add memory and retrieval on top.

The exceptions that overwrite stored history are the OpenAI Agents SDK compaction session and the LangChain middleware (in current state).

Only one shipped product clearly triggers on idle time or cache expiry: Claude Code's idle compaction (about one hour idle, one-hour prompt cache, at least 200K tokens). Claude Code's precompute and Anthropic's background compaction prepare summaries ahead of need. Everything else triggers on size (a percentage or token count), a manual command, a model request, or an overflow error.

### Cited Findings
- Claude Code full transcript on disk. — [How Claude Code works](https://code.claude.com/docs/en/how-claude-code-works)
- Anthropic threshold compaction: "Keeping your original messages is always safe." — [Compaction at a token threshold](https://platform.claude.com/docs/en/build-with-claude/compaction-threshold)
- Context editing: "Your client keeps the full, unmodified history." — [Context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)
- Letta: old messages "retrievable via the API … and retrieval tools". — [Letta: Memory](https://docs.letta.com/guides/agents/memory)
- Zep: episodes as a "non-lossy data store". — [Zep paper](https://arxiv.org/html/2501.13956)
- pydantic-ai: `result.conversation` "keeps the whole history, including what a strategy dropped". — [harness compaction README](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/compaction/)
- OpenAI Agents SDK compaction session "clears and rewrites the session history". — [Agents SDK: Sessions](https://openai.github.io/openai-agents-python/sessions/)
- LangChain middleware rewrites state with `REMOVE_ALL_MESSAGES`. — [summarization.py](https://github.com/langchain-ai/langchain/blob/master/libs/langchain_v1/langchain/agents/middleware/summarization.py)
- Idle trigger: Claude Code `idleCompaction`, "Compacted while idle, before the prompt cache expired". — [Settings reference](https://code.claude.com/docs/en/settings-reference#idlecompaction)
- Cache-aware summarising: Letta `self_compact_*` modes, pydantic-ai `NativeCompaction` and `InContextCompaction`, and Anthropic on-demand compaction (send the same `system` and `tools`) all reuse the conversation's cached prefix. — [Letta compaction](https://docs.letta.com/guides/core-concepts/messages/compaction/); harness README; [Compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)
- Size-trigger defaults in one place:
  - Anthropic threshold: 150K (minimum 50K). Context editing: 100K.
  - Claude Code: about 83.5% of a 200K window (unofficial).
  - Codex: 90%.
  - pydantic-ai `CompactionThreshold`: 85%.
  - Letta: about 90% (third-party).
  - LangChain: none by default.
  - LlamaIndex: 70% of 30K.
  - Sources: as cited in sections 1, 2 and 5.

### Inferences
- For a never-ending personal conversation, compacting during an idle gap while the cache is still warm is the cheapest moment. Claude Code is the only shipped example found, and it ties the timing to the one-hour cache lifetime.
- Companion apps and ChatGPT go further than compaction. They add a separate always-sent profile (saved facts or a summary) and retrieval over old chats. Long-term continuity in consumer products does not rely on the rolling summary alone.

### Gaps
- No primary evidence of idle-triggered or cache-expiry-triggered compaction in ChatGPT, Gemini, the companion apps, Letta or Cursor.
- None of the consumer products document their in-chat compaction thresholds.
