# pydantic-ai and pydantic-ai-harness with the Anthropic Claude API (state on 2026-12-11)

How these notes were made: version numbers come from the PyPI JSON API, read on 2026-12-11. Everything else comes from the official docs at `pydantic.dev/docs/ai/` (the old `ai.pydantic.dev` address redirects there), read the same day from the site's full-text export. Repository facts come from the GitHub API. Anthropic's own docs site was not fetched in this pass; where a claim is about the Anthropic API itself, the source is what the pydantic-ai docs say about it, and that is flagged.

Short glossary, used throughout:
- **Capability**: pydantic-ai's plug-in unit. One object you add to `Agent(capabilities=[...])` that can bring tools, hooks, instructions and model settings.
- **Toolset**: a group of tools given to an agent, for example everything one MCP server offers.
- **MCP**: Model Context Protocol, the standard way for an agent to reach external tools on a separate server.
- **AG-UI**: Agent-User Interaction protocol, a standard event stream between an agent backend and a UI.
- **Deferred tool**: a tool call the agent proposes but does not run in the same step, because it needs approval or an outside result.

## pydantic-ai: latest version, Python support, install extras, v1 to v2 changes, deprecations

### Takeaway
pydantic-ai is on major version 2. The latest release is **2.81.0, uploaded 2026-12-11**, needing **Python 3.11+**. Version 2 (stable since 2026-06-23) renamed a lot of the v1 API, so any v1-era example (`MCPServerStreamableHTTP`, `agent.to_ag_ui()`, `history_processors=`, `builtin_tools=`) is wrong today.

### Cited Findings
- Latest `pydantic-ai` is 2.81.0, uploaded 2026-12-11T20:50:36; `requires_python` is `>=3.11`. Releases are very frequent: 2.78.0 on 12-02, 2.79.0 on 12-04, 2.80.0 on 12-09, 2.81.0 on 12-11. 375 releases in total. — [PyPI JSON](https://pypi.org/pypi/pydantic-ai/json), [PyPI page](https://pypi.org/project/pydantic-ai/)
- A v1 maintenance line still ships: 1.107.12 was uploaded 2026-12-09. — [PyPI JSON](https://pypi.org/pypi/pydantic-ai/json)
- "Pydantic AI V1 was released in September 2025, and the stable V2.0 was released on June 23, 2026". No intentional breaking changes in minor releases. Deprecated features stay until the next major, which will not ship sooner than 3 months after V2.0. V1 gets security fixes for at least 6 months after V2's stable release. — [Version Policy](https://pydantic.dev/docs/ai/project/version-policy/)
- Things that are *not* treated as breaking and can change in a minor release: new message parts and stream events, OpenTelemetry span attributes, `__repr__`, and the list of known model names. The docs say: "Always code defensively when consuming message parts or event streams, and use the `ModelMessagesTypeAdapter` to (de)serialize message histories." — [Version Policy](https://pydantic.dev/docs/ai/project/version-policy/)
- The four sibling packages share the same version number 2.81.0: `pydantic-ai`, `pydantic-ai-slim`, `pydantic-graph`, `pydantic-evals`. `pydantic-ai` is a thin wrapper that depends on `pydantic-ai-slim[anthropic,cli,evals,google,logfire,mcp,openai,web]==2.81.0`. — [PyPI JSON pydantic-ai](https://pypi.org/pypi/pydantic-ai/json), [PyPI JSON pydantic-ai-slim](https://pypi.org/pypi/pydantic-ai-slim/json)
- So a plain `pip install pydantic-ai` already includes Anthropic, MCP, Logfire and evals support, but **not** AG-UI. The docs confirm: `bedrock`, `groq`, `mistral`, `cohere`, `xai`, `huggingface`, `temporal`, `ag-ui`, `ui`, and `spec` "are no longer included by default". — [V1 to V2 Migration Map, Packaging](https://pydantic.dev/docs/ai/overview/migration/)
- Extras on `pydantic-ai-slim` relevant here, with their pinned dependencies in 2.81.0: `anthropic` (`anthropic>=1.15.0,<3`), `mcp` (`fastmcp-slim[client]>=3.3.0,<4.2.6`), `ag-ui` (`ag-ui-protocol>=0.1.10`, `starlette>=0.46.2`), `ui` (`starlette`), `logfire` (`logfire[httpx]>=4.39.0`), `evals` (`pydantic-evals==2.81.0`), `temporal` (`temporalio>=1.27.0`), `dbos` (`dbos>=3.4.0`), `prefect` (`prefect>=3.9.0`), `hatchet`, `retries` (`tenacity`), `web` (`starlette`, `uvicorn`), `mcp-tasks`. Core dependencies include `pydantic>=2.12`, `httpx2>=2.7`, `opentelemetry-api>=1.28.0`. — [PyPI JSON pydantic-ai-slim](https://pypi.org/pypi/pydantic-ai-slim/json)
- The HTTP library is now `httpx2`, not `httpx`. "A legacy `httpx.AsyncClient` is not accepted: `anthropic` 1.0 is built on `httpx2` and rejects one at client construction." — [Anthropic model docs, Custom HTTP Client](https://pydantic.dev/docs/ai/models/anthropic/)
- Key v1 to v2 renames (old on the left, current on the right) — [V1 to V2 Migration Map](https://pydantic.dev/docs/ai/overview/migration/):
  - `Agent(builtin_tools=[...])` → `Agent(capabilities=[NativeTool(...)])`; module `pydantic_ai.builtin_tools` → `pydantic_ai.native_tools`
  - `Agent(history_processors=...)` → `Agent(capabilities=[ProcessHistory(...)])`
  - `Agent(event_stream_handler=...)` → `Agent(capabilities=[ProcessEventStream(...)])` (the `event_stream_handler=` argument on `run()` and friends is unchanged)
  - `Agent(instrument=...)` → `Agent(capabilities=[Instrumentation(...)])`
  - `Agent(mcp_servers=[...])` → `Agent(toolsets=[...])`; `Agent.run_mcp_servers()` → `async with agent:`
  - `MCPServerStdio`, `MCPServerSSE`, `MCPServerStreamableHTTP`, `MCPServerHTTP`, `FastMCPToolset` → one class, `pydantic_ai.mcp.MCPToolset`
  - `Agent.to_ag_ui()`, `AGUIApp`, `pydantic_ai.ag_ui` → `pydantic_ai.ui.ag_ui.AGUIAdapter`
  - `Agent.to_a2a()` → moved out to the `fasta2a` package
  - `DeferredToolCalls` → `DeferredToolRequests`; `.tool_calls` → `.calls`; `DeferredToolset` → `ExternalToolset`
  - `Agent(output_retries=N)`, `Agent(tool_retries=N)` → `Agent(retries={'output': N, 'tools': N})`
  - `result.usage()` → `result.usage` (property); `Usage` → `RunUsage`; `request_tokens`/`response_tokens` → `input_tokens`/`output_tokens`
  - `async for event in agent.run_stream_events(...)` → `async with agent.run_stream_events(...) as events:`
  - `Agent('gpt-5')` with no provider prefix now raises `UserError`; always write `provider:model`
  - `pydantic_graph.persistence` removed; for saving agent run state the docs point to the harness's `StepPersistence`
- Behaviour changes with no rename: default `end_strategy` went from `'early'` to `'graceful'` (function tools requested next to a successful output tool now run); `sequential=True` is now a per-tool barrier. — [V1 to V2 Migration Map](https://pydantic.dev/docs/ai/overview/migration/)
- "Message history serialized with V1 still deserializes in V2." — [V1 to V2 Migration Map](https://pydantic.dev/docs/ai/overview/migration/)
- Deprecated in V2, removed in V3: calling `result.usage()` with parentheses; `RetryPromptPart` (replaced by `ToolReturnPart` with `outcome='retried'` and `RetryFeedbackPart`; use `is_retry(part)` to detect both). Since v2.60.0 (2026-10-22), `isinstance(part, RetryPromptPart)` silently matches nothing. — [Upgrade Guide](https://pydantic.dev/docs/ai/project/changelog/)
- The durable-execution wrapper agents such as `TemporalAgent` are described as "deprecated wrapper agents"; the current form is a capability such as `TemporalDurability`. — [Durable Execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/)
- Note in the MCP capability docs: "Prefixing MCP tool names by default is planned for v3." — [MCP Capability](https://pydantic.dev/docs/ai/capabilities/mcp/)

### Inferences
- With a release every two to three days, the project must pin exact versions in its lock file and upgrade on purpose, reading the "Compatibility Notes" of each release.
- A sensible install line for this project is `pydantic-ai-harness[anthropic]==0.81.0` plus `pydantic-ai-slim[mcp,ag-ui,logfire,evals]==2.81.0` (the harness pins the matching slim version, see next section).

### Gaps
- The docs' Upgrade Guide lists compatibility notes only up to v2.78.0. Notes for 2.79.0, 2.80.0 and 2.81.0 were not reviewed; read them on [GitHub Releases](https://github.com/pydantic/pydantic-ai/releases) before pinning.
- No date for a V3 was found.

## pydantic-ai-harness: what it is, version, what it provides, maturity, how it plugs in

### Takeaway
`pydantic-ai-harness` is the Pydantic team's official add-on library of ready-made capabilities for pydantic-ai: memory, compaction, sub-agents, skills, approvals helpers, file and shell tools, sandboxes, database-backed conversation stores and more. Latest is **0.81.0 (2026-12-11)**; it is production-intended but its API may change between minor releases.

### Cited Findings
- Latest `pydantic-ai-harness` is 0.81.0, uploaded 2026-12-11T20:50:40, `requires_python >=3.11`, summary "The official capability SDK and harness for Pydantic AI". First release was 0.1.1 on 2026-04-13; 70 releases since. It depends on exactly `pydantic-ai-slim==2.81.0`. — [PyPI JSON](https://pypi.org/pypi/pydantic-ai-harness/json), [PyPI page](https://pypi.org/project/pydantic-ai-harness/)
- Version pairing rule: "each Harness release ships alongside the Pydantic AI release with the same minor and patch number (Harness 0.51.0 ships with Pydantic AI 2.51.0) and pins that exact `pydantic-ai-slim` version". — [Harness overview, Version policy](https://pydantic.dev/docs/ai/harness/)
- Maturity statement: "Pydantic AI Harness uses 0.x versioning to signal API stability, not maturity: the capabilities are tested end-to-end and meant for production use, but their APIs may change between minor releases ... with deprecation warnings where practical." The only capability currently marked experimental is ACP. — [Harness overview, Version policy](https://pydantic.dev/docs/ai/harness/)
- Source code now lives inside the main pydantic-ai repository, under `src/pydantic_ai_harness`. PyPI lists `Source: https://github.com/pydantic/pydantic-ai`. — [PyPI JSON](https://pypi.org/pypi/pydantic-ai-harness/json), [example source link in the Compaction docs](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/compaction/)
- The separate repository `github.com/pydantic/pydantic-ai-harness` still exists but is **archived** (last push 2026-10-02, 953 stars, description "Batteries for your Pydantic AI agent."). The main repo `pydantic/pydantic-ai` has 21,653 stars and was pushed on 2026-12-11. — [GitHub API, harness repo](https://api.github.com/repos/pydantic/pydantic-ai-harness), [GitHub API, main repo](https://api.github.com/repos/pydantic/pydantic-ai)
- Docs home for the harness: `https://pydantic.dev/docs/ai/harness/`. — [Harness overview](https://pydantic.dev/docs/ai/harness/)
- How it plugs in: "Everything here is one primitive: a capability, a self-contained unit of agent behavior you add to `capabilities=[...]` on any agent. There are 100+ of them". Installing the harness installs `pydantic-ai-slim` with it. — [Harness overview](https://pydantic.dev/docs/ai/harness/)
- The split between core and harness is "mechanical, not a maturity tier": core ships what needs model or framework support (provider-native compaction, tool search, thinking, MCP, web search); the harness ships everything else. — [Harness overview, When do you need the Harness?](https://pydantic.dev/docs/ai/harness/)
- Canonical minimal example from the harness docs (a coding agent, copied as written): — [Harness overview, Quick start](https://pydantic.dev/docs/ai/harness/)

  ```bash
  pip install "pydantic-ai-harness[coder,anthropic]"
  ```
  ```python
  from pydantic_ai import Agent
  from pydantic_ai.capabilities import LocalWorkspace
  from pydantic_ai_harness.coder import Coder

  agent = Agent(
      'anthropic:claude-opus-5-5',
      capabilities=[LocalWorkspace('.'), Coder()],
  )
  result = agent.run_sync('Find out why tests/test_parser.py fails and fix the bug it caught.')
  print(result.output)
  ```
- What the harness provides, by the docs' own grouping (page names in brackets are under `https://pydantic.dev/docs/ai/harness/`): — [Docs index](https://pydantic.dev/docs/ai/llms.txt), [Harness overview](https://pydantic.dev/docs/ai/harness/)
  - Ready-made agents: `Coder` [coder], `Researcher` [researcher]
  - Workspaces and sandboxes: Docker, Smol, BoxLite, OpenSandbox, Kubernetes, Modal, E2B, Daytona, Render, Sprites, boxd, SSH, Bubblewrap
  - Files and shell: `FileSystem` [filesystem], Smart Search, `Shell` [shell]
  - Planning and delegation: Planning, Plan Mode, `SubAgents` [subagents], Peers, `Timers` [timers], Dynamic Workflow, Advisor, Background Tools
  - Context management: Code Mode [code-mode], IPython Code Mode, Tool Bridge, Compaction Strategies [compaction], `ToolOutputLimits` [tool-output-limits], Warn On Cache Busts
  - Knowledge and memory: `Memory` [memory], Pixeltable, `ConversationSearch` [conversation-search], `WorkLog` [work-log], `Skills` [skills], Repo Context, `AnnounceCurrentTime`
  - Control and safety: Guardrails [guardrails], Goal, Prompt Injection Defender, Spend Limits [spend], `AskUser` [ask-user], Deny Unanswered, System Reminders, `DetectLoops`, `ReportToolErrors`, `ToolBudgets`, Trajectory Judge, Tool Call Judge, Approval Reviewer, `Permissions` [permissions], Wrap Up At Limits
  - Execution runtime: `StepPersistence` [step-persistence], Media Stores, Conversation Stores [conversation-store] (SQLite, PostgreSQL, MongoDB), Managed Prompt, Repair Tool Arguments
  - Extra durable-execution engines: AWS Lambda, Absurd, pgtask, Azure Durable Task
  - Pre-wired MCP integrations: GitHub, Linear, Google Workspace, Notion, Slack, PostHog and others
- Extras published on the harness package include: `anthropic`, `cli`, `coder`, `code-mode`, `skills`, `logfire`, `mongodb`, `temporal`, `dbos`, `prefect`, `pgtask`, `aws-lambda`, `prompt-injection-defender`, `repair-tool-arguments`, `researcher`, `google-workspace`, `slack`, `notion`, `github`, plus one per sandbox vendor. — [PyPI JSON](https://pypi.org/pypi/pydantic-ai-harness/json)
- Import paths differ per capability. Some are top-level (`from pydantic_ai_harness import Memory, SubAgent, SubAgents, Timers, TieredCompaction, ClearToolResults, SummarizingCompaction`); the conversation stores are submodule-only: "there is no top-level `pydantic_ai_harness` re-export". — [Conversation Stores](https://pydantic.dev/docs/ai/harness/conversation-store/), [Memory](https://pydantic.dev/docs/ai/harness/memory/), [Subagents](https://pydantic.dev/docs/ai/harness/subagents/)
- Recent example of harness API churn: in v2.78.0 the capability `CurrentTime` was renamed `AnnounceCurrentTime` (old name still works with a `HarnessDeprecationWarning`). — [Upgrade Guide, v2.78.0](https://pydantic.dev/docs/ai/project/changelog/)

### Inferences
- For a personal agent that "knows nothing about integrations", the harness pieces that fit are: `Memory` (per-user notebook), a `ConversationStore` backend (SQLite or Postgres), a compaction strategy, and later `SubAgents`, `Skills`, `AskUser` and `Timers`. The pre-wired integration capabilities (Google Workspace, Slack and so on) are not needed if the team's own MCP gateway owns integrations.
- Because the harness pins one exact pydantic-ai version, the harness version is the single version to choose; pydantic-ai follows from it.

### Gaps
- Whether the SQLite and PostgreSQL conversation and memory stores need an extra, or which Postgres driver they expect, is not confirmed. The docs example uses `asyncpg.Pool`; no `postgres` extra exists on the package.
- Details of `Permissions`, `Guardrails`, `Skills`, `Code Mode` and `Planning` pages were not read in depth; only their existence and one-line purpose are confirmed.

## Anthropic with pydantic-ai: model classes, model selection, caching, thinking, server tools, compaction, token counting, MCP connector

### Takeaway
Use the model string `'anthropic:<model-id>'` or `AnthropicModel` + `AnthropicProvider`. pydantic-ai 2.81 covers the current Claude feature set: prompt caching (`cache=True`), adaptive thinking and effort, server-side compaction (`AnthropicCompaction`), token counting, web search, code execution, the memory tool, tool search and Anthropic's MCP connector. The main trap is that the newest Claude models tie their "thinking" blocks to the exact conversation prefix, so instructions and tool lists must stay stable between turns.

### Cited Findings
- Install and create (copied from the docs): — [Anthropic model docs](https://pydantic.dev/docs/ai/models/anthropic/)

  ```python
  from pydantic_ai import Agent
  from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
  from pydantic_ai.providers.anthropic import AnthropicProvider

  # short form: reads ANTHROPIC_API_KEY
  agent = Agent('anthropic:claude-sonnet-5-5')

  # explicit form
  model = AnthropicModel('claude-sonnet-5-5', provider=AnthropicProvider(api_key='your-api-key'))
  settings = AnthropicModelSettings(anthropic_effort='low', service_tier='auto')
  agent = Agent(model, model_settings=settings)
  ```
- Model selection: "`AnthropicModelName` lists the latest Anthropic models for autocomplete. Any other model id the API accepts works too." Model ids used in the current docs include `claude-sonnet-5-5`, `claude-opus-5-5`, `claude-opus-5`, `claude-opus-4-8`, `claude-haiku-5-5`, `claude-fable-5-1`, and the docs discuss Claude Fable 5.2 and Mythos 5.2. — [Anthropic model docs](https://pydantic.dev/docs/ai/models/anthropic/)
- `max_tokens`: if unset, pydantic-ai sends the model's maximum output (for example 128,000 on Claude Opus 5 and Haiku 5.5) and streams behind the scenes, because such a response "can take more than 10 minutes". A `timeout` then limits the wait between chunks, not the whole response. — [Anthropic model docs, Model settings](https://pydantic.dev/docs/ai/models/anthropic/)
- Sampling settings: pydantic-ai silently drops `temperature`, `top_p`, `top_k` for the newer models (`claude-opus-4-7` onward, `claude-sonnet-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`, Fable, Mythos). With `anthropic>=2`, which sends API version `2026-10-21`, they are dropped for every model. — [Anthropic model docs, Sampling settings](https://pydantic.dev/docs/ai/models/anthropic/)
- Retries: the Anthropic client retries failed requests itself, `max_retries=2` by default, "so a request can reach the network up to three times before your code sees an error". — [Anthropic model docs, Custom HTTP Client](https://pydantic.dev/docs/ai/models/anthropic/)
- **Prompt caching.** Simplest switch is the provider-neutral setting: `Agent('anthropic:claude-opus-5-5', model_settings={'cache': True})` (or `'1h'`), or the `Caching` capability. On Anthropic this places cache breakpoints after tool definitions and static instructions and caches the conversation automatically. Anthropic-specific knobs: `anthropic_cache`, `anthropic_cache_messages`, `anthropic_cache_tool_definitions`, `anthropic_cache_instructions`, and `CachePoint` in message content. Cache writes cost 1.25x input (5-minute) or 2x (1-hour); reads cost 0.1x. Usage shows up as `result.response.usage.cache_write_tokens`, `.cache_read_tokens`, `.cache_hit_ratio`. — [Anthropic model docs, Prompt Caching](https://pydantic.dev/docs/ai/models/anthropic/), [Caching capability](https://pydantic.dev/docs/ai/capabilities/caching/)
- **Thinking.** Settings: unified `thinking` (`True`/`False`/effort level such as `'low'`...`'max'`), plus `anthropic_thinking={'type': 'adaptive'}`, `anthropic_effort='high'`, `anthropic_thinking_display` and `thinking_summary`. Fixed budgets (`{'type': 'enabled', 'budget_tokens': N}`) are deprecated on `claude-opus-4-6` and removed on Opus 4.7 and later, Sonnet 5 and 5.5, and Haiku 5.5. — [Thinking capability, Anthropic](https://pydantic.dev/docs/ai/capabilities/thinking/)
- Newer models think by default: "Claude Opus 5 and later, Claude Sonnet 5, Haiku 5.5, and the Claude Fable and Mythos models think adaptively without any thinking setting." Opus 5.5 and Fable/Mythos cannot turn thinking off; `thinking=False` sends lowest effort instead. Sonnet 5.5 uses `{'type': 'between_tools'}` as its "off". — [Thinking capability, Adaptive Thinking & Effort](https://pydantic.dev/docs/ai/capabilities/thinking/)
- Thinking text is hidden by default on Opus 4.7, 4.8 and the 5-series (`display: 'omitted'`). The unified `thinking` setting asks for summaries so they can be shown. — [Thinking capability, Adaptive Thinking & Effort](https://pydantic.dev/docs/ai/capabilities/thinking/)
- **Thinking blocks are bound to the conversation prefix.** "Claude Fable 5.1 and 5.2, Claude Mythos 5.2, Claude Opus 5.5, Claude Sonnet 5.5, and Claude Haiku 5.5 bind each thinking block to the conversation prefix that produced it." Anthropic returns a 400 when history is replayed after `system`, `tools` or earlier messages change. Two ordinary pydantic-ai features trigger it: dynamic instructions whose text changes between runs (fix: `on_change='append'`), and a toolset that shows a new tool mid-conversation (fix: deferred loading). pydantic-ai retries once with `prefix_mismatch_behavior='drop_block'` and raises `AnthropicStaleThinkingBlockWarning`; the model then loses that turn's reasoning. Fable 5.2 and Mythos 5.2 enforce the check on every account; on the other models it is enforced for accounts created on or after 2026-08-31. — [Anthropic model docs, Thinking block binding](https://pydantic.dev/docs/ai/models/anthropic/)
- Stored thinking: a `ThinkingPart` whose signature "didn't survive your storage round trip" is re-sent as text in a separate user message wrapped in `<assistant_thinking>`. — [Anthropic model docs, Carried-over thinking](https://pydantic.dev/docs/ai/models/anthropic/)
- **Forced tool choice** is rejected by Fable 5.1/5.2, Mythos 5.1/5.2, Opus 5.5 and Sonnet 5.5. An explicit `tool_choice='required'` raises `UserError`. A plain structured `output_type` uses "Native Output" on thinking requests instead of an output tool. — [Anthropic model docs, Forced tool choice](https://pydantic.dev/docs/ai/models/anthropic/)
- **Server-side compaction.** — [Anthropic model docs, Message Compaction](https://pydantic.dev/docs/ai/models/anthropic/)

  ```python
  from pydantic_ai import Agent
  from pydantic_ai.models.anthropic import AnthropicCompaction

  agent = Agent(
      'anthropic:claude-sonnet-5-5',
      capabilities=[AnthropicCompaction(token_threshold=100_000)],
  )
  ```
  `token_threshold` defaults to 150,000 (minimum 50,000). Options: `instructions`, `pause_after_compaction`. It sends the `compact-2026-01-12` beta. "Compaction blocks returned by Anthropic contain readable text summaries. They are automatically round-tripped in subsequent requests when included in the message history." After compaction, requests send only from the latest compaction block onward.
- On-demand compaction: `NativeCompaction` capability with `compact=` on the run method, or `await model.compact_messages(ModelRequestContext(...), instructions=...)`, which returns a `ModelResponse` holding one `CompactionPart`. It uses the `compact-2026-09-04` beta. Do **not** combine on-demand compaction with `AnthropicCompaction` in one conversation: "Anthropic rejects every request that carries both the block and the edit." Images and documents in summarized messages do not survive. — [Anthropic model docs, Compacting on demand](https://pydantic.dev/docs/ai/models/anthropic/)
- Lower-level context management: `AnthropicModelSettings(anthropic_context_management={'edits': [...]})`. — [Anthropic model docs, Message Compaction](https://pydantic.dev/docs/ai/models/anthropic/)
- **Message threads (beta)**: `AnthropicModelSettings(anthropic_previous_message_id='auto')` lets Anthropic hold the conversation so each request sends only what is new. Threads expire 5 minutes after last use, are not Zero-Data-Retention eligible, and a request "is sent without a thread" when it uses context management. So threads and compaction do not combine. — [Anthropic model docs, Message threads](https://pydantic.dev/docs/ai/models/anthropic/)
- **Token counting**: `model.count_tokens()` and `UsageLimits(count_tokens_before_request=...)` call Anthropic's token counting endpoint. MCP servers are never counted (the endpoint rejects them). — [Anthropic model docs, Token counting](https://pydantic.dev/docs/ai/models/anthropic/)
- Context fill level is available in hooks and tools as `ctx.context_window_used` (fraction of the window used as of the last response). — [Compaction capability](https://pydantic.dev/docs/ai/capabilities/compaction/)
- **Server-side ("native") tools**: web search has "Full feature support" on Anthropic (`WebSearch()` capability from `pydantic_ai.capabilities`, or `NativeTool(...)`). Code execution is supported on compatible models, with the tool version chosen automatically, but not on the Bedrock clients. `WebSearch()` and `WebFetch()` are native-only by default in v2 and raise on models without support. — [Native Tools](https://pydantic.dev/docs/ai/tools-toolsets/native-tools/), [V1 to V2 Migration Map](https://pydantic.dev/docs/ai/overview/migration/)
- **Anthropic memory tool**: supported on Anthropic only. You add `NativeTool(MemoryTool())` and define a function tool named `memory` that forwards to a subclass of `anthropic.lib.tools.BetaAbstractMemoryTool`; storage is yours. — [Native Tools, Memory Tool](https://pydantic.dev/docs/ai/tools-toolsets/native-tools/)

  ```python
  from pydantic_ai import Agent, MemoryTool
  from pydantic_ai.capabilities import NativeTool

  agent = Agent('anthropic:claude-sonnet-5-5', capabilities=[NativeTool(MemoryTool())])

  @agent.tool_plain
  def memory(**command):
      return my_memory_backend.call(command)  # a BetaAbstractMemoryTool subclass
  ```
- **Anthropic MCP connector** (Anthropic's servers call the MCP server for you): exposed as `MCPServerTool` in `pydantic_ai.native_tools`, with "Full feature support" on Anthropic. The `MCP` capability picks between local and provider-side: `MCP(url)` runs locally by default in v2; `MCP(url, native=True)` prefers the provider-side connector; `MCP(url, native=True, local=False)` is provider-side only. — [MCP Capability](https://pydantic.dev/docs/ai/capabilities/mcp/), [Native Tools, MCP Server Tool](https://pydantic.dev/docs/ai/tools-toolsets/native-tools/)
- **Mid-conversation system messages**: any `SystemPromptPart` outside the first request is sent in place, which keeps the cached prefix. Request-scoped prompts (`scope='request'`) are sent as turn-scoped system messages with the `mid-conversation-system-clear-at-2026-08-21` beta added automatically. — [Anthropic model docs, Mid-conversation system messages](https://pydantic.dev/docs/ai/models/anthropic/)
- Refusals: Claude's safety classifiers can refuse; this surfaces as `ContentFilterError`. The docs suggest the `ModelFallback` capability, "which falls back to another model on such a refusal by default". — [Anthropic model docs, Refusals on repeated prompts](https://pydantic.dev/docs/ai/models/anthropic/)
- Other settings found: `anthropic_speed='fast'` (fast mode), `anthropic_task_budget` (beta), `anthropic_betas=[...]`, `anthropic_container`, `anthropic_cache_diagnostics`. — [Anthropic model docs](https://pydantic.dev/docs/ai/models/anthropic/)

### Inferences
- For one never-ending conversation per user, the design goal is a **stable request prefix**: fixed instructions, fixed tool list, appended history. That keeps the prompt cache warm (cost) and avoids the thinking-block 400 (correctness). Per-user facts and "today's date" should enter as appended messages or request-scoped system prompts, not by rewriting the instructions.
- Because the MCP gateway's tool list can change per user and over time, deferred loading with tool search (next section) is the natural fit: tool definitions stay out of the prefix.
- Use `AnthropicCompaction` **or** the harness strategies as the main compaction mechanism, not Anthropic message threads; threads and compaction exclude each other.
- The MCP gateway should be called locally via `MCPToolset` rather than through Anthropic's MCP connector: local calls keep per-user credentials, approvals, hooks and tracing on the home server, and a home server behind a tunnel may not be reachable from Anthropic's side anyway.

### Gaps
- Anthropic's own documentation (platform.claude.com) was not fetched in this pass. Model ids, prices, beta header names and model-by-model rules above are as the pydantic-ai docs state them. Verify the current model list at [Anthropic models overview](https://platform.claude.com/docs/en/about-claude/models/overview) and deprecations at [model deprecations](https://platform.claude.com/docs/en/about-claude/model-deprecations) before fixing a model id in config.
- Which exact Claude model the team should use (cost versus capability) is out of scope here.
- Whether `AnthropicCompaction`'s threshold compaction satisfies the thinking-block binding check on Fable 5.2 without dropped blocks is not stated in the pydantic-ai docs.

## MCP client side: remote streamable HTTP, per-user auth per run, dynamic toolsets, tool search, prefixes, elicitation, auth errors

### Takeaway
One class does it all: `pydantic_ai.mcp.MCPToolset`. Pass a function as `auth=` (or `headers=`) and it is called at the start of every run with the run context, so each user gets their own token and their own MCP session. Add `.prefixed('name')` to avoid name clashes and `.defer_loading()` so a large tool catalogue is discovered by search instead of being sent up front.

### Cited Findings
- Install: `pip install "pydantic-ai-slim[mcp]"` (already included in full `pydantic-ai`). It installs FastMCP 4 (`fastmcp-slim[client]`), which by default speaks the 2026-07-28 MCP protocol. `MCPToolset` also supports FastMCP 3. — [MCP Client](https://pydantic.dev/docs/ai/mcp/client/)
- `MCPToolset`'s first argument can be a URL string (Streamable HTTP, or SSE if the path ends in `/sse`), a script path (stdio), a FastMCP transport, a pre-built `fastmcp.Client`, or an in-process FastMCP server. "The Streamable HTTP transport is the recommended way to connect to a remote MCP server." — [MCP Client](https://pydantic.dev/docs/ai/mcp/client/)
- Per-user credentials (copied from the docs): — [MCP Client, Per-user authentication](https://pydantic.dev/docs/ai/mcp/client/)

  ```python
  from dataclasses import dataclass

  from pydantic_ai import Agent, RunContext
  from pydantic_ai.mcp import MCPToolset


  @dataclass
  class UserDeps:
      mcp_token: str


  def mcp_token(ctx: RunContext[UserDeps]) -> str:
      return ctx.deps.mcp_token


  toolset = MCPToolset('http://localhost:8000/mcp', auth=mcp_token)
  agent = Agent('openai:gpt-6.1-sol', deps_type=UserDeps, toolsets=[toolset])


  async def main():
      result = await agent.run('What is 7 plus 5?', deps=UserDeps(mcp_token='<token>'))
  ```
- What `auth` accepts: "a bearer token string, any `httpx2.Auth` ..., the literal string `'oauth'` to enable FastMCP's OAuth flow, or a function that returns the credentials for each agent run". The function can be sync or async and can return anything a fixed `auth` accepts except `'oauth'`. "`headers` accepts a function in the same way, for credentials the server expects in a different header." Type aliases: `MCPAuthFunc`, `MCPHeadersFunc`. — [MCP Client, HTTP authentication](https://pydantic.dev/docs/ai/mcp/client/), [pydantic_ai.mcp API](https://pydantic.dev/docs/ai/api/pydantic-ai/mcp/)
- Isolation guarantee: "Each run then connects to the server in an MCP session of its own, opened with the credentials the function returned, so concurrent runs on behalf of different users never share a session." Each session also gets its own HTTP client unless you pass a shared `http_client`; "Don't share an `http_client` between runs on behalf of different users" (cookies would leak). — [MCP Client, Per-user authentication](https://pydantic.dev/docs/ai/mcp/client/)
- Warning against the obvious shortcut: a single `MCPToolset` with a fixed `auth` that reads a `ContextVar` is unsafe for concurrent users, because one session is shared. — [MCP Client, Per-user authentication](https://pydantic.dev/docs/ai/mcp/client/)
- Side effect: with a function `auth`, the toolset connects only inside an agent run. `async with agent:` does not open a connection and `toolset.list_tools()` raises `UserError`; outside a run use `await toolset.for_run(ctx)`. — [MCP Client, Per-user authentication](https://pydantic.dev/docs/ai/mcp/client/)
- Same thing through the higher-level capability: `MCP('https://mcp.example.com/api', authorization_token=fn)` where `fn(ctx)` returns `f'Bearer {ctx.deps.mcp_token}'`; `headers` accepts a function too. — [MCP Capability, Per-user credentials](https://pydantic.dev/docs/ai/capabilities/mcp/)
- **Dynamic toolsets**: when a user needs more than their own token (for example their own server URL), build the toolset per run: "an `@agent.toolset` function with `per_run_step=False` that returns an `MCPToolset` for the run's user". The function takes `RunContext` and returns a toolset or `None`; by default it is re-called before every step. — [MCP Client, Per-user authentication](https://pydantic.dev/docs/ai/mcp/client/), [Toolsets, Dynamically Building a Toolset](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)
- **Tool-name prefixing**: `MCPToolset(url).prefixed('weather')` gives `weather_*` names. With the capability: `MCP(url, tool_prefix='tickets')` or `MCP(url, id='docs', tool_prefix=True)`. — [MCP Client, Tool prefixes](https://pydantic.dev/docs/ai/mcp/client/), [MCP Capability, Tool names](https://pydantic.dev/docs/ai/capabilities/mcp/)
- **Tool search / deferred loading** (copied): — [Advanced Tool Features, Tool Search](https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/)

  ```python
  from pydantic_ai import Agent
  from pydantic_ai.mcp import MCPToolset

  mcp = MCPToolset('http://localhost:8000/mcp')
  agent = Agent('anthropic:claude-sonnet-5-5', toolsets=[mcp.defer_loading()])
  ```
  `.defer_loading()` hides all tools (or a named list) until found by search. The `ToolSearch` capability is "auto-injected into every agent when searchable deferred tools exist". On Anthropic (Sonnet 4.5+, Opus 4.5+, Haiku 4.5+) it uses the provider's own server-side tool search (BM25/regex); elsewhere a local `search_tools` function tool. Options: `ToolSearch(strategy='keywords'|'bm25'|'regex'|callable)`, `ToolSearch(tools='all' | [names] | {'searchable': True})`.
- When to use it: "tool selection accuracy noticeably degrades past ~30-50 available tools"; reach for it when "the agent exposes ~10+ tools or more than ~10k tokens of tool definitions"; "keep your handful of most-used tools eagerly loaded; defer the long tail". Native search keeps the prompt cache intact because discovery is appended, not a tool-list rewrite. — [Advanced Tool Features, Tool Search](https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/)
- Tool naming advice for search: "give them descriptive names with consistent prefixes (`github_*`, `slack_*`, `mortgage_*`) and put the keywords a user might search for in the tool's description". — [Advanced Tool Features, Tool Search](https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/)
- Alternative to per-tool search: **on-demand capabilities**, which hide a whole group of tools plus its instructions until the model loads the bundle. — [Toolsets, Deferred Loading](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/), [On-Demand Capabilities](https://pydantic.dev/docs/ai/capabilities/on-demand/)
- Skipping the per-run tool listing: by default `MCPToolset` connects and lists tools once per run. Pass a stored list as `MCPToolset(url, tools=tools)` and the session opens lazily on the first tool call. This works with prefixes, filtering, deferred loading and per-user `auth`. — [MCP Client, Skipping the connection with a kept tool list](https://pydantic.dev/docs/ai/mcp/client/)
- Tool list changes: `MCPToolset` refreshes its cache on a `list_changed` notification, but on the 2026-07-28 protocol a server can only send that while handling a request; for servers whose tools change between requests set `cache_tools=False`. — [MCP Client, Install note](https://pydantic.dev/docs/ai/mcp/client/)
- **Tool errors**: `MCPToolset(..., tool_error_behavior='retry' | 'failed' | 'error')`. `'retry'` (default) sends the error back to the model as a retry; `'failed'` records a failed tool result and lets the model decide; `'error'` raises and fails the run. "Protocol and transport errors are not reported as completed failed tool calls." — [MCP Client, Tool errors](https://pydantic.dev/docs/ai/mcp/client/)
- **Elicitation** (the MCP server asking the user for input mid-call): pass `elicitation_handler=` to `MCPToolset`. Handler signature in the docs: `async def handle_elicitation(message: str, response_type: type | None, params: ElicitRequestParams, context: object) -> ElicitResult[dict[str, Any]]`, returning `ElicitResult(action='accept', content=...)`, `'decline'` or `'cancel'`. Only flat schemas of string, number, boolean and enum are supported. Default `elicitation_handler` differs from v1. — [MCP Client, Elicitation](https://pydantic.dev/docs/ai/mcp/client/), [V1 to V2 Migration Map, MCP](https://pydantic.dev/docs/ai/overview/migration/)
- **Server instructions**: on `MCPToolset`, `include_instructions` is off by default "because the server writes this text, and the model receives it with the same authority as the instructions you write yourself"; the `MCP` capability turns it on. For an untrusted server use `.with_authority('none')`. Give each toolset an explicit `id=`; durable execution requires one. — [MCP Client, Server instructions](https://pydantic.dev/docs/ai/mcp/client/), [MCP Capability](https://pydantic.dev/docs/ai/capabilities/mcp/)
- **Approval on MCP tools**: wrap the toolset with `.approval_required(lambda ctx, tool_def, tool_args: ...)` (class `ApprovalRequiredToolset`). MCP tool `meta` and `annotations` are available on `tool_def.metadata` for the decision. — [Toolsets, Requiring Tool Approval](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/), [MCP Client, Tool metadata](https://pydantic.dev/docs/ai/mcp/client/)
- Other MCP client features present: resources, MCP sampling, background tasks (`mcp-tasks` extra), MCP Apps, `load_mcp_toolsets` for JSON config files. — [MCP Client](https://pydantic.dev/docs/ai/mcp/client/)

### Inferences
- Recommended wiring for the gateway (assembled from the documented pieces; the chaining order is my assumption, test it):

  ```python
  gateway = (
      MCPToolset('https://gateway.internal/mcp', id='gateway', auth=user_token, tool_error_behavior='failed')
      .prefixed('gw')
      .approval_required(needs_approval)   # (ctx, tool_def, tool_args) -> bool
      .defer_loading()
  )
  agent = Agent('anthropic:claude-sonnet-5-5', deps_type=UserDeps, toolsets=[gateway],
                output_type=[str, DeferredToolRequests])
  ```
- "This integration needs the user to sign in" is best modelled by the gateway returning a normal, structured tool error (which `tool_error_behavior='failed'` passes to the model as a failed result) or by MCP elicitation, rather than by an HTTP 401 on the gateway connection itself.
- The `auth` function runs once per run, so a token that expires mid-run needs either a long enough lifetime or an `httpx2.Auth` object that refreshes itself.

### Gaps
- The docs do not describe what `MCPToolset` does on an HTTP 401 or an MCP "authorization required" response at the transport level (retry, refresh or raise). Not confirmed; expect it to surface as a transport error that fails the tool call or run. Needs a direct test.
- How elicitation is bridged to a remote UI (for example turning an elicitation into an AG-UI event and waiting for the phone) is not documented as a ready-made feature. Not confirmed. The harness `AskUser` capability and `HandleDeferredToolCalls` with a resume token look like the building blocks.
- URL-mode elicitation (sending the user to a sign-in page) support in `MCPToolset` is not confirmed.

## Human-in-the-loop: deferred tools, tool approval, resuming after approval

### Takeaway
The names from the brief are still current: `DeferredToolRequests`, `DeferredToolResults`, `ApprovalRequired`, plus `ToolApproved`, `ToolDenied` and `requires_approval=True`. There are two ways to resolve an approval: end the run and start a follow-up run with the answers (fits a phone UI), or resolve inside the run with the `HandleDeferredToolCalls` capability.

### Cited Findings
- Marking tools: `@agent.tool_plain(requires_approval=True)` for always-ask; `raise ApprovalRequired(metadata={...})` inside a tool for conditional ask, checking `ctx.tool_call_approved`; `FunctionToolset(requires_approval=True)` for a whole set; `.approval_required(fn)` on any toolset including MCP. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/), [Toolsets, Requiring Tool Approval](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)
- Round trip (trimmed from the docs example): — [Deferred Tools, Human-in-the-Loop Tool Approval](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)

  ```python
  from pydantic_ai import (
      Agent, ApprovalRequired, DeferredToolRequests, DeferredToolResults, RunContext, ToolDenied,
  )

  agent = Agent('openai:gpt-6.1-sol', output_type=[str, DeferredToolRequests])

  @agent.tool
  def update_file(ctx: RunContext, path: str, content: str) -> str:
      if path in {'.env'} and not ctx.tool_call_approved:
          raise ApprovalRequired(metadata={'reason': 'protected'})
      return f'File {path!r} updated: {content!r}'

  @agent.tool_plain(requires_approval=True)
  def delete_file(path: str) -> str:
      return f'File {path!r} deleted'

  result = agent.run_sync('Delete `__init__.py`, write `Hello, world!` to `README.md`, and clear `.env`')
  messages = result.all_messages()
  assert isinstance(result.output, DeferredToolRequests)
  requests = result.output

  results = DeferredToolResults()
  for call in requests.approvals:
      if call.tool_name == 'update_file':
          results.approvals[call.tool_call_id] = True
      else:
          results.approvals[call.tool_call_id] = ToolDenied('Deleting files is not allowed')

  result = agent.run_sync(
      'Now create a backup of README.md',     # optional new prompt
      message_history=messages,
      deferred_tool_results=results,
  )
  ```
- `DeferredToolRequests` fields: `approvals` (list of `ToolCallPart`), `calls` (external or question calls), `metadata`, `validated_args`; methods `kind()` (returns `'approval'`, `'question'` or `'external'`) and `build_results(approvals=..., calls=..., approve_all=True)`. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Approval values: `True`/`False`, `ToolApproved(override_args=...)` (lets the approver edit arguments), `ToolDenied(message)`. `DeferredToolResults` also has `metadata` and `answered_by`. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- The stop-and-resume flow needs `DeferredToolRequests` in `output_type` (on the agent or per run). The follow-up "is a separate agent run with its own `run_id` (do not reuse the paused run's); keep pause/resume correlation via `conversation_id`." — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- A stored `Conversation` keeps the pending requests (`deferred_tool_requests`), so the pause survives a restart; resume with `conversation=` plus `deferred_tool_results=`. — [Persistence](https://pydantic.dev/docs/ai/core-concepts/persistence/), [Deferred Tools, Pausing a conversation](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Show the approver `requests.validated_args[call.tool_call_id]` (what the tool will actually receive), not the raw model arguments. Known bug: `run_stream()` and `run_stream_sync()` do not fill `validated_args` for a call they end on ([issue #13690](https://github.com/pydantic/pydantic-ai/issues/13690)). — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Inline alternative: `Agent(..., capabilities=[HandleDeferredToolCalls(handler=handle_deferred)])` where `async def handle_deferred(ctx, requests) -> DeferredToolResults`. A handler with a third parameter gets a resume token, hands it to the approver, and "your approval endpoint resolves the token with the decision"; the wait happens in-process by default, or durably on Temporal, AWS Lambda durable functions and Absurd. Unresolved calls still bubble up as `DeferredToolRequests`. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/), [Handle Deferred Tool Calls](https://pydantic.dev/docs/ai/capabilities/handle-deferred-tool-calls/)
- External tools (result produced elsewhere): `raise CallDeferred` in the tool; questions to the user: `raise CallDeferred(kind='question')`, which is what the harness `AskUser` does. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Security warning, stated twice in the docs: "Approval is not an authorization boundary against an untrusted client." When a UI adapter accepts the approval from the client, "A client that can reach the endpoint can approve a tool call of its own making." Authenticate the endpoint, enforce authorization inside the tool using the user from `deps`, and keep history on the server. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/), [UI overview, Trust model](https://pydantic.dev/docs/ai/integrations/ui/overview/)
- "Base the decision on arguments and context your code can check, not on a confidence or risk score the model reports". — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Harness helpers around approvals exist: `AskUser`, `Permissions`, `ApprovalReviewer` (a reviewer model pre-screens approvals), `ToolCallJudge`, `DenyUnanswered`. — [Docs index](https://pydantic.dev/docs/ai/llms.txt), [Harness overview](https://pydantic.dev/docs/ai/harness/)
- Tool result ordering changed in v2: results follow the order the model emitted the calls, not grouped by kind. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)

### Inferences
- For a phone app, where the user may answer minutes or hours later and the server may restart meanwhile, the stop-and-resume flow with the pause stored in a `ConversationStore` is the safer default. The in-process token wait would lose pending approvals on restart unless a durable engine is added.
- "Risky" should be decided by code from tool metadata the gateway supplies (for example an MCP annotation such as a destructive hint), in the `.approval_required(...)` predicate.

### Gaps
- Details of the harness `Permissions` rule format and `ApprovalReviewer` configuration were not read.
- Whether MCP tool annotations (read-only or destructive hints) are mapped to approval automatically is not confirmed; the docs only say they are available in `tool_def.metadata`.

## Conversation persistence: serialization, history processors, compaction, long-term memory

### Takeaway
The current unit to store is a **`Conversation`** (messages plus usage, conversation id and pending approvals), not a bare message list. `ModelMessagesTypeAdapter` still exists for message lists. The harness ships ready SQLite, PostgreSQL and MongoDB conversation stores, a menu of compaction strategies, and a per-user long-term `Memory` notebook.

### Cited Findings
- Store and restore (copied): — [Persistence, Storing a conversation yourself](https://pydantic.dev/docs/ai/core-concepts/persistence/)

  ```python
  from pydantic_ai import Agent, ConversationTypeAdapter

  agent = Agent('openai:gpt-6.1-sol', instructions='Be a helpful assistant.')

  result = agent.run_sync('Tell me a joke.')
  stored = ConversationTypeAdapter.dump_json(result.conversation)   # bytes for a jsonb column

  conversation = ConversationTypeAdapter.validate_json(stored)
  result = agent.run_sync('Explain?', conversation=conversation)
  ```
- Message-list form (still supported): `from pydantic_ai import ModelMessagesTypeAdapter`; `ModelMessagesTypeAdapter.validate_json(...)` / `validate_python(...)`; dump with `pydantic_core.to_json` / `to_jsonable_python`; pass as `message_history=`. `result.all_messages()` and `result.new_messages()` are unchanged. — [Messages and chat history, Storing and loading messages](https://pydantic.dev/docs/ai/core-concepts/message-history/)
- Why `Conversation`: messages alone lose the running `usage` (so `UsageLimits` restart from zero each turn) and the details of paused deferred tool calls. "No schema migration is needed when Pydantic AI adds a message part, because a conversation serialized by an older version still deserializes." — [Persistence](https://pydantic.dev/docs/ai/core-concepts/persistence/)
- Store with a `ConversationStore` (copied, harness SQLite backend): — [Conversation Stores](https://pydantic.dev/docs/ai/harness/conversation-store/)

  ```python
  import sqlite3

  from pydantic_ai import Agent, Conversation
  from pydantic_ai_harness.conversation_store import SqliteConversationStore

  store = SqliteConversationStore(connection=sqlite3.connect(':memory:', check_same_thread=False))
  agent = Agent('openai:gpt-6.1-sol')


  async def chat(conversation_id: str, prompt: str) -> str:
      conversation = await store.load(conversation_id) or Conversation(conversation_id=conversation_id)
      result = await agent.run(prompt, conversation=conversation)
      await store.save(result.conversation)
      return result.output
  ```
- Store behaviour: append-only log, each message stored once; `save` checks a `revision` and raises `ConversationConflict` if someone else saved in between; `scope=` on `save`/`load` ties a conversation to a user id so a guessed id returns nothing; `list_conversations`, `fork`, `branch`, `update(title=..., metadata=...)`, `load(conversation_id, limit=20)`, `load_entries`. Core ships `ConversationStore` (base class) and `InMemoryConversationStore` in `pydantic_ai.conversation_store`; the harness ships `SqliteConversationStore`, `PostgresConversationStore(pool)` and `MongoConversationStore`. — [Persistence, Using a conversation store](https://pydantic.dev/docs/ai/core-concepts/persistence/), [Conversation Stores](https://pydantic.dev/docs/ai/harness/conversation-store/)
- Failed runs can be saved too: an `AgentRunError` carries `error.conversation`; for other exceptions wrap the run in `capture_run_conversation`. — [Persistence, Using a conversation store](https://pydantic.dev/docs/ai/core-concepts/persistence/)
- Caveat on usage limits with a store: the run "counts on from the stored conversation's usage, so `usage_limits`, including the default `request_limit` of 50, cover the whole conversation rather than each request. A conversation that reaches a limit fails every later turn"; pass limits sized for a whole chat or `UsageLimits(request_limit=None)`. — [UI overview, Saving to a conversation store](https://pydantic.dev/docs/ai/integrations/ui/overview/)
- **History processors** are now the `ProcessHistory` capability (`Agent(capabilities=[ProcessHistory(fn)])`). — [V1 to V2 Migration Map](https://pydantic.dev/docs/ai/overview/migration/), [Compaction capability, Model-agnostic compaction](https://pydantic.dev/docs/ai/capabilities/compaction/)
- **Compaction in core**: provider-native (`AnthropicCompaction`, `OpenAICompaction`), on-demand (`NativeCompaction`, `ctx.request_compaction(reason, focus)`), a `CompactionThreshold` trigger, and a `compact_history` hook. The docs say the built-in portable summarizer "follows in a later release. Until then, you write the capability that compacts on other models" (or use the harness). A summary you write yourself goes into a `CompactionPart` with only `content` set. — [Compaction capability](https://pydantic.dev/docs/ai/capabilities/compaction/)
- **Compaction in the harness** (model-agnostic): `ClampOversizedMessages`, `ClearToolResults`, `DeduplicateFileReads`, `SlidingWindowCompaction`, `SummarizingCompaction`, `RelevanceCompaction`, `ResetCompaction`, `CompactOnRequest`, `PruneToolResults`, `WarnNearLimits`, `FallbackCompaction`, and the "recommended default" `TieredCompaction`, which runs cheap tiers first and only summarizes if still over target. Triggers use `max_fraction` of the context window. — [Harness Compaction](https://pydantic.dev/docs/ai/harness/compaction/)

  ```python
  from pydantic_ai import Agent
  from pydantic_ai_harness import ClearToolResults, SummarizingCompaction, TieredCompaction

  agent = Agent(
      'anthropic:claude-sonnet-5-5',
      capabilities=[
          TieredCompaction(
              tiers=[ClearToolResults(keep_pairs=3), SummarizingCompaction(keep_messages=20)],
              target_tokens=120_000,
          )
      ],
  )
  ```
  (adapted from the docs example by dropping the file-read tier and changing the model string)
- Compaction between runs, for a `/compact` button: `from pydantic_ai_harness.compaction import compact_now`; `history = await compact_now(strategy, history, model='anthropic:claude-sonnet-5-5', focus='...')`. — [Harness Compaction, compact_now](https://pydantic.dev/docs/ai/harness/compaction/)
- **Important interaction between a store and harness compaction**: "the run's `result.conversation` keeps the whole history, including what a strategy dropped, so a `ConversationStore` stores every message. Carried into the next run, it is compacted again, which for `SummarizingCompaction` and `RelevanceCompaction` means another model call over the whole, growing history. To carry the compacted history instead, pass `result.all_messages()` as `message_history=`." — [Harness Compaction](https://pydantic.dev/docs/ai/harness/compaction/)
- With provider-native compaction the stored full history is fine: "Don't trim the stored history around compaction boundaries yourself -- each model adapter already omits what compaction from its own canonical system replaces". — [Compaction capability, Client-held history](https://pydantic.dev/docs/ai/capabilities/compaction/)
- What a compaction replaced is reported on `result.compactions` (`CompactionRecord`), for append-only audit logs. — [Compaction capability, Storing the full conversation](https://pydantic.dev/docs/ai/capabilities/compaction/)
- **Long-term memory**: harness `Memory` gives the agent a notebook of Markdown files (`MEMORY.md` plus others) and four tools: `write_memory`, `read_memory`, `delete_memory`, `search_memory`. A bounded excerpt is injected before the user's prompt. Stores: `FileMemoryStore`, `InMemoryMemoryStore`, `SqliteMemoryStore`, `PostgresMemoryStore`. Per-user isolation via `namespace=lambda ctx: ctx.deps.user_id`; "The model therefore cannot select another user's namespace in a tool call." — [Harness Memory](https://pydantic.dev/docs/ai/harness/memory/)

  ```python
  from pydantic_ai import Agent
  from pydantic_ai.workspaces import LocalWorkspaceBackend
  from pydantic_ai_harness import Memory
  from pydantic_ai_harness.memory import FileMemoryStore

  agent = Agent(
      'anthropic:claude-opus-5-5',
      deps_type=AppDeps,
      capabilities=[
          Memory(
              FileMemoryStore('.', workspace=LocalWorkspaceBackend('/var/lib/myapp/memory')),
              namespace=lambda ctx: ctx.deps.user_id,
          )
      ],
      defer_model_check=True,
  )
  ```
- Memory safety note: "Memory is content the model wrote ... a note can be mistaken or planted by whoever the agent was talking to." It is injected as user-role content, "but that is not a hard prompt-injection boundary". On case-insensitive filesystems, normalize the case of the user id. — [Persistence, Remembering across conversations](https://pydantic.dev/docs/ai/core-concepts/persistence/), [Harness Memory, Namespaces](https://pydantic.dev/docs/ai/harness/memory/)
- Related harness pieces: `ConversationSearch` (lets the model pull back earlier turns that compaction dropped; builds on `StepPersistence`), `WorkLog` (keeps full tool results so the model can re-read them after compaction), `StepPersistence` (run log and snapshots; "not for storing sessions"). — [Persistence, Recording what each run did](https://pydantic.dev/docs/ai/core-concepts/persistence/)
- Client-supplied history is untrusted: use `sanitize_messages(...)` from `pydantic_ai.messages` before passing browser-supplied history, or better, keep history server-side. — [Messages and chat history, Loading untrusted history](https://pydantic.dev/docs/ai/core-concepts/message-history/)
- The docs' own steer: "Reaching for a durable engine because you wanted to store a chat thread is the common mistake -- a `jsonb` column is enough for that." — [Persistence](https://pydantic.dev/docs/ai/core-concepts/persistence/)

### Inferences
- A workable default for "one continuous conversation per user": one `conversation_id` per user, a harness `SqliteConversationStore` or `PostgresConversationStore` with `scope=user_id`, `AnthropicCompaction` for context size (so the full transcript stays in the store while Claude only sees from the last summary on), and `Memory` for facts that must outlive compaction.
- If the team prefers harness `TieredCompaction` over Anthropic's server-side compaction, it must also decide how to avoid re-summarizing the whole growing history every run (the caveat quoted above), for example by keeping a separate "working history" from `result.all_messages()` next to the full archive.
- Storing thinking parts faithfully (signatures included) matters on the newest Claude models; use the provided type adapters or stores rather than a hand-rolled format.

### Gaps
- How `AnthropicCompaction` and a `ConversationStore` interact over months of history (load time, request size before the adapter trims) was not measured or documented. `load(conversation_id, limit=N)` exists but whether a limited load still includes the latest compaction block is not confirmed.
- Schema details of `PostgresConversationStore` beyond table names were not read.

## Streaming to a UI: AG-UI, Vercel AI, event stream handlers, what an iOS client consumes

### Takeaway
AG-UI support is built in as `pydantic_ai.ui.ag_ui.AGUIAdapter` (the old `agent.to_ag_ui()` is gone). One call, `AGUIAdapter.dispatch_request(request, agent=agent, ...)`, turns a FastAPI/Starlette request into a Server-Sent-Events stream of AG-UI events, including tool activity and approval "interrupts". A Vercel AI adapter and a raw event stream exist too.

### Cited Findings
- Install: `pip install 'pydantic-ai-slim[ag-ui]'` (brings `ag-ui-protocol` and `starlette`). — [AG-UI](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- Minimal endpoint (copied): — [AG-UI, Handle a Starlette request](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)

  ```python
  from fastapi import FastAPI
  from starlette.requests import Request
  from starlette.responses import Response

  from pydantic_ai import Agent
  from pydantic_ai.ui.ag_ui import AGUIAdapter

  agent = Agent('openai:gpt-6.1-sol', instructions='Be fun!')

  app = FastAPI()


  @app.post('/')
  async def run_agent(request: Request) -> Response:
      return await AGUIAdapter.dispatch_request(request, agent=agent)
  ```
- `dispatch_request` "also takes optional `Agent.iter()` arguments including `deps`, that you can vary for each request (e.g. based on the authenticated user)". Lower-level pieces: `AGUIAdapter.build_run_input(body)`, `AGUIAdapter(agent=, run_input=, accept=)`, `.run_stream(on_complete=, on_cancel=)`, `.run_stream_native()`, `.transform_stream()`, `.encode_stream()`, `.streaming_response()`, `.from_request()`, `load_messages` / `dump_messages`. — [AG-UI, Usage](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- Transport: "Events from the agent, including tool calls, are converted to AG-UI events and streamed back to the caller as Server-Sent Events (SSE)." The integration "supports all features of the spec": events, messages, state management, tools. — [AG-UI, Design](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- **Approvals over AG-UI**: tools with `requires_approval=True` map to AG-UI "interrupts". The stream ends with `RUN_FINISHED` whose `outcome.type` is `"interrupt"` and `outcome.interrupts[]` lists pending approvals (`Interrupt.id` = `int-<tool_call_id>`, `Interrupt.message` = `Approve <tool_name>(<args>)?`). The client posts the next `RunAgentInput` with `resume[]` entries whose payload is `{ "approved": bool, "editedArgs"?: object, "reason"?: string }`. The agent needs `output_type=[str, DeferredToolRequests]`. Requires `ag-ui-protocol >= 0.1.19`; on older installs the adapter silently sends a bare `RUN_FINISHED` and ignores `resume[]`. — [AG-UI, Tool approval (interrupts)](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- Note the mismatch: the `ag-ui` extra only requires `ag-ui-protocol>=0.1.10`, so interrupts need an explicit higher pin. — [PyPI JSON pydantic-ai-slim](https://pypi.org/pypi/pydantic-ai-slim/json), [AG-UI, Version requirement](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- **Keep the history on the server.** By default AG-UI clients send the whole conversation each time and the adapter trusts it. Set `manage_message_history='server'` and pass your stored `message_history`, or pass `conversation_store=store, conversation_scope=user_id` and let the adapter load and save. The docs call server-side history "recommended for approval-gated tools": then "an approval or denial has to answer a tool call that the stored history is waiting on". With a store, the conversation id is the AG-UI `threadId` unless you pass `conversation_id`. — [UI overview, Keeping the history on the server](https://pydantic.dev/docs/ai/integrations/ui/overview/), [AG-UI, Tool approval](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)

  ```python
  # adapted from the docs' conversation_store_ui.py (which uses VercelAIAdapter) to the AG-UI adapter
  @app.post('/agent')
  async def run_agent(request: Request) -> Response:
      user = authenticate(request)                       # your own auth
      return await AGUIAdapter.dispatch_request(
          request,
          agent=agent,
          deps=UserDeps(user_id=user.id, mcp_token=user.gateway_token),
          conversation_store=store,
          conversation_scope=user.id,
      )
  ```
- Why server-side matters beyond trust: records that are not chat messages (compaction items, tool-search reveals, on-demand capability loads, enqueued messages) travel as AG-UI "activity" messages, and the standard JS client `@ag-ui/client` "leaves them out of every request it sends". With client-held history "the model then sees a different conversation than it did on the earlier run" and the prompt cache misses. — [AG-UI, Records carried as activity messages](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- **Dropped connections**: "A client that disconnects (or aborts its request) is seen by the server as an external `asyncio.CancelledError`", so neither `on_complete` nor `on_cancel` runs "and the partial turn the user saw is lost". The fix is to detach the run from the request: run the event stream on its own task, relay through a queue, and use a `CancellationToken` for deliberate stops from a separate cancel endpoint. A worked `detached_run.py` example is in the docs. — [UI overview, Handling a client disconnect](https://pydantic.dev/docs/ai/integrations/ui/overview/), [AG-UI, Usage](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- Runs that do not complete are not saved by `on_complete` or by the store; save cancelled runs via `on_cancel` with `RunCancelled.all_messages()`. — [UI overview, Keeping the history on the server](https://pydantic.dev/docs/ai/integrations/ui/overview/)
- Running the agent away from the request (background job or durable worker): feed its events to `adapter.transform_stream(events)`, or use `AGUIEventStream(thread_id=..., run_id=...)` from `pydantic_ai.ui.ag_ui` with no request at all. The transport must carry what `agent.run_stream_events()` yields, including the final `AgentRunResultEvent`. — [UI overview, Running the agent elsewhere](https://pydantic.dev/docs/ai/integrations/ui/overview/)
- Tool activity display: every tool call is streamed with arguments and full result by default; per-tool `ui_visibility` hides sensitive results from the client. Tools can push progress with `ctx.emit(CustomEvent(...))`. Tool-search reveals arrive as `pydantic_ai_tool_availability_delta` activity snapshots. — [UI overview, Tool visibility](https://pydantic.dev/docs/ai/integrations/ui/overview/), [AG-UI, Events](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- Protocol versions: every `ag-ui-protocol` from 0.1.10 is supported and newer features are gated by installed version and by the request's `protocolVersion`. "Clients on older AG-UI versions, such as CopilotKit's current `@ag-ui/core`, reject" the 1.0 `cancelled` marker and `pendingToolCallIds`, so they are only sent to 1.0 clients. — [AG-UI, Protocol version compatibility](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- Security defaults: adapters accept only `application/json` bodies (415 otherwise), strip client-sent system prompts, drop dangling tool calls and non-HTTP file URLs. "UI adapter endpoints aren't authentication boundaries"; run them inside your own authenticated route. AG-UI clients can also declare their own frontend tools; filter `run_input.tools` if that is unwanted. — [UI overview, Trust model](https://pydantic.dev/docs/ai/integrations/ui/overview/), [AG-UI, Trust model](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)
- **Vercel AI**: `from pydantic_ai.ui.vercel_ai import VercelAIAdapter` with the same `dispatch_request` / `load_messages` / `dump_messages` shape, plus `VercelAIEventStream`. — [Vercel AI](https://pydantic.dev/docs/ai/integrations/ui/vercel-ai/), [UI overview](https://pydantic.dev/docs/ai/integrations/ui/overview/)
- **Raw events without a UI protocol**: `async with agent.run_stream_events(...) as events:` (context manager in v2); `event_stream_handler=` on `run()`/`run_stream()`/`iter()`; the `ProcessEventStream` capability; `@agent.on_event`. Event types include `PartStartEvent`, `PartDeltaEvent`, `FunctionToolCallEvent` (field `tool_call_id`), `FunctionToolResultEvent` (field `part`), `ToolAvailabilityDeltaEvent`, `ModelResponseRejectedEvent`, `AgentRunResultEvent`. New event types can be added in minor releases. — [V1 to V2 Migration Map](https://pydantic.dev/docs/ai/overview/migration/), [Version Policy](https://pydantic.dev/docs/ai/project/version-policy/), [Upgrade Guide](https://pydantic.dev/docs/ai/project/changelog/)
- Other interfaces in the docs: a built-in web chat UI, ACP (experimental), and "Channels" (Slack). — [Docs index](https://pydantic.dev/docs/ai/llms.txt)

### Inferences
- An iOS client consumes a plain HTTPS POST that returns Server-Sent Events with JSON AG-UI events: text deltas, tool call start/args/result, activity snapshots, custom events, and `RUN_FINISHED` (optionally with an interrupt outcome) or `RUN_ERROR`. A native Swift client needs an SSE reader and JSON decoding of the AG-UI event types; a web view can reuse the JavaScript `@ag-ui/client` or CopilotKit.
- If the app uses CopilotKit / `@ag-ui/client` inside a web view, two things follow from the docs: activity records are not echoed back (so server-side history is required for compaction and tool search to work), and CopilotKit's current core package predates AG-UI 1.0 fields.
- Phones lose connections constantly, so the detached-run pattern (agent run on its own task, events fanned out, client can reconnect) should be designed in from day one rather than using `dispatch_request` directly in the request task.

### Gaps
- Whether an official AG-UI Swift or iOS client library exists was not checked. Not confirmed.
- Whether current CopilotKit releases support AG-UI interrupts (the approval flow) end to end is not confirmed; the pydantic-ai docs only state the server side and the `ag-ui-protocol >= 0.1.19` requirement.
- Reconnecting to an in-flight run (resume the SSE stream from an offset) is documented only for Temporal Workflow Streams; a generic built-in reconnect is not confirmed.
- How MCP elicitation requests surface over AG-UI is not confirmed.

## Durable, long-running and background execution; scheduled runs

### Takeaway
Durable execution is a capability you add to the agent, with ten supported engines. It is for runs that must survive a crash mid-step or wait hours for a person; it is not needed just to store chats. For self-scheduling, the harness has `Timers`, but it does not work together with a durable engine.

### Cited Findings
- Supported engines and how to attach them: Temporal (`pydantic-ai-slim[temporal]`, `TemporalDurability` from `pydantic_ai.durable_exec.temporal`), DBOS (`[dbos]`, `DBOSDurability` from `pydantic_ai.durable_exec.dbos`), Prefect (`[prefect]`, `PrefectDurability`), Hatchet (`[hatchet]`, `HatchetDurability`), Restate (`RestateAgent` in Restate's own package), AWS Lambda / Absurd / pgtask / Azure Durable Task (in the harness: `AWSLambdaDurability`, `AbsurdDurability`, `PGTaskDurability`, `AzureDurableTaskDurability`), and Apache Airflow. There is also a builder for other engines. — [Durable Execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/)
- What it does: "A durable engine journals the agent's model requests and the tool calls it wraps, and a restarted run replays the completed ones from the journal and retries the one in flight." Which tool calls (function tools, MCP) get wrapped and how streaming is delivered "differ per engine". — [Durable Execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/)
- "Durability is not storage": saving, resuming later and forking need no engine. — [Durable Execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/)
- One engine per agent; attaching a second raises `UserError`. Some capabilities refuse durable execution (browser capabilities, `Peers`, `IPythonCodeMode`, `Timers`). — [Durable Execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/), [Timers](https://pydantic.dev/docs/ai/harness/timers/)
- MCP toolsets need an explicit `id=` under durable execution. — [MCP Client, Server instructions](https://pydantic.dev/docs/ai/mcp/client/)
- Durable waits for approvals: Temporal, AWS Lambda durable functions and Absurd can suspend a run until an approval token is resolved. — [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Upgrade hazard: several minor releases changed the recorded step sequence, which "can break replay of durable workflows paused across the upgrade" (for example v2.60.0 and v2.62.0, and many notes in v2.78.0). — [Upgrade Guide](https://pydantic.dev/docs/ai/project/changelog/)
- **Self-scheduled wake-ups**: harness `Timers` gives the model `schedule_timer(prompt, delay_seconds=None, interval_seconds=None, max_fires=None)`, `list_timers()` and `cancel_timer(timer_id)`. For a multi-turn host, create a `TimerRegistry(on_wakeup=...)`, keep it open for the process lifetime, and pass `Timers(registry=registry, conversation_id=...)`; when a timer fires the host starts an automated turn with `agent.run(None, ...)`. Limits: `max_timers` 10, `max_delay_seconds` 86,400 (one day). Timers are in-process and not recorded across restarts. — [Timers](https://pydantic.dev/docs/ai/harness/timers/)
- Background work inside a run: harness `Background Tools`, `SubAgents` task control, and core batch processing (`BatchModelRequests`, Anthropic Message Batches at 50% price) exist. — [Docs index](https://pydantic.dev/docs/ai/llms.txt), [Anthropic model docs, Batch API](https://pydantic.dev/docs/ai/models/anthropic/)
- Stopping a run: first-party cancellation via `CancellationToken`, `ctx.cancel()`, `AgentRun.cancel()` or `timeout=`; the cancelled history is available from `RunCancelled.all_messages()`. — [AG-UI, Usage](https://pydantic.dev/docs/ai/integrations/ui/ag-ui/)

### Inferences
- A sensible staged plan: start without a durable engine (conversation store + stop-and-resume approvals already survive restarts between turns). Add an engine only if runs themselves become long (many minutes, many tool calls) and losing one mid-flight is unacceptable. On a single home server, the Postgres-based options (DBOS, or the harness's pgtask and Absurd) avoid running a separate Temporal cluster; that trade-off was not evaluated in depth here.
- Cron-style scheduled runs ("every morning at 7") are not a pydantic-ai feature as far as the docs read show; use an ordinary scheduler (or the durable engine's own schedules) to call `agent.run(...)` on the user's conversation. `Timers` covers model-initiated check-ins up to one day ahead while the process stays up.

### Gaps
- No built-in cron or calendar scheduler was found in the docs; not confirmed either way beyond `Timers`.
- Per-engine detail (which engines wrap MCP calls, streaming behaviour, DBOS versus pgtask versus Absurd trade-offs) was not read.
- Whether `Timers` state can be persisted across a process restart by a custom registry is not confirmed.

## Testing: TestModel, FunctionModel, Agent.override, ALLOW_MODEL_REQUESTS, pydantic-evals

### Takeaway
All the names in the brief are current. Unit tests swap the real model with `TestModel` or `FunctionModel` through `agent.override(...)`, and set `models.ALLOW_MODEL_REQUESTS = False` so no test can reach the real API. Quality of answers is a separate job for `pydantic-evals`.

### Cited Findings
- The docs' recommended recipe: pytest; `TestModel` or `FunctionModel` "in place of your actual model"; `Agent.override` "to replace an agent's model, dependencies, or toolsets"; "Set `ALLOW_MODEL_REQUESTS=False` globally to block any requests from being made to non-test models accidentally"; optionally `inline-snapshot` and `dirty-equals`. — [Testing](https://pydantic.dev/docs/ai/guides/testing/)
- Pattern (adapted from the docs' test files and fixture example): — [Testing](https://pydantic.dev/docs/ai/guides/testing/)

  ```python
  import pytest

  from pydantic_ai import models, capture_run_messages
  from pydantic_ai.models.test import TestModel

  from my_app import agent, UserDeps

  pytestmark = pytest.mark.anyio
  models.ALLOW_MODEL_REQUESTS = False


  @pytest.fixture
  def override_agent():
      with agent.override(model=TestModel()):
          yield


  async def test_turn(override_agent: None):
      with capture_run_messages() as messages:
          result = await agent.run('hello', deps=UserDeps(mcp_token='test'))
      assert result.output
  ```
- `TestModel` "will (by default) call all tools in the agent, then return either plain text or a structured response"; it generates schema-valid dummy arguments with no AI. Options seen: `TestModel(call_tools=[...])`, `TestModel(custom_output_text='Paris')`, `test_model.last_model_request_parameters.function_tools`. — [Testing](https://pydantic.dev/docs/ai/guides/testing/), [Toolsets](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)
- `FunctionModel(fn)` from `pydantic_ai.models.function`, where `fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse`, lets a test script exact tool calls (`ModelResponse(parts=[ToolCallPart('tool_name', args)])`). — [Testing, FunctionModel](https://pydantic.dev/docs/ai/guides/testing/)
- Streaming gotcha: "A `FunctionModel` built with only a `function` answers only non-streamed requests", and a run streams whenever something listens to events (an `event_stream_handler`, `@agent.on_event`, some harness capabilities, `run_stream*`). For those tests pass `stream_function=` as well. — [Testing, FunctionModel](https://pydantic.dev/docs/ai/guides/testing/)
- Native (provider-side) tools: "`TestModel` cannot emulate provider-executed native tools"; use `agent.override(model=TestModel(), native_tools=[])`. — [Testing](https://pydantic.dev/docs/ai/guides/testing/)
- Approvals can be tested with `TestModel(call_tools=[...])`: the docs' own `ApprovalRequiredToolset` example runs the full approve/deny round trip on `TestModel` (tool call ids look like `pyd_ai_tool_call_id__<tool_name>`). — [Toolsets, Requiring Tool Approval](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)
- MCP in tests: `MCPToolset` accepts "an in-process FastMCP server (for testing or single-process deployments -- no network round trip)". Running a real FastMCP server needs the full `fastmcp` package, not only the client half the `mcp` extra installs. — [MCP Client](https://pydantic.dev/docs/ai/mcp/client/)
- Storage in tests: `InMemoryConversationStore` "is for tests and examples"; `InMemoryMemoryStore` exists for the harness `Memory`; `Timers` accepts injected `clock` and `sleep` for deterministic tests. — [Persistence](https://pydantic.dev/docs/ai/core-concepts/persistence/), [Harness Memory](https://pydantic.dev/docs/ai/harness/memory/), [Timers](https://pydantic.dev/docs/ai/harness/timers/)
- `defer_model_check=True` on `Agent(...)` appears in harness examples; it delays the model/API-key check so an agent can be built at import time. — [Harness Memory](https://pydantic.dev/docs/ai/harness/memory/)
- `pydantic-evals` 2.81.0 is the evaluation package ("Framework for evaluating stochastic code execution"), with datasets, built-in and LLM-judge evaluators, span-based and agentic evaluators, and online evaluation. In v2 `Dataset(name=...)` is required and `evaluate()` options are keyword-only. — [PyPI JSON pydantic-evals](https://pypi.org/pypi/pydantic-evals/json), [V1 to V2 Migration Map, Pydantic Evals](https://pydantic.dev/docs/ai/overview/migration/), [Evals overview](https://pydantic.dev/docs/ai/evals/evals/)
- Unit tests "don't tell you whether the model's answers are good; that is what evals are for." — [Testing](https://pydantic.dev/docs/ai/guides/testing/)

### Inferences
- A practical test layout for this backend: (1) unit tests with `TestModel`/`FunctionModel`, an in-process FastMCP fake gateway and `InMemoryConversationStore`; (2) a small set of `pydantic-evals` cases against the real Claude model, run on demand because they cost money.
- Because the AG-UI adapter listens to events, tests that go through the HTTP endpoint will stream, so `FunctionModel` tests there need a `stream_function`.

### Gaps
- The evals API (`Case`, `Dataset.evaluate`, evaluator classes) was not read in detail; only the v2 changes and page list are confirmed.
- Whether a function-typed `auth` on `MCPToolset` is applied when the client is an in-process FastMCP server is not confirmed.

## Observability: Logfire and OpenTelemetry

### Takeaway
Tracing is standard OpenTelemetry. Two lines turn it on with Pydantic Logfire; any other OpenTelemetry backend also works, so traces can stay on the home server if wanted.

### Cited Findings
- With Logfire (copied): — [MCP Client](https://pydantic.dev/docs/ai/mcp/client/), [Observability](https://pydantic.dev/docs/ai/integrations/logfire/)

  ```python
  import logfire

  logfire.configure()
  logfire.instrument_pydantic_ai()
  ```
- The Logfire SDK is included with full `pydantic-ai`; on slim use the `logfire` extra. A setup wizard exists: `uvx logfire-cli wizard --task pydantic-ai`. — [Observability, Using Logfire](https://pydantic.dev/docs/ai/integrations/logfire/)
- Without Logfire: configure an OpenTelemetry `TracerProvider` and exporter yourself, then call `Agent.instrument_all()`. Per-agent: `Agent(capabilities=[Instrumentation(...)])` (replaces v1's `instrument=`). — [Observability, OTel without Logfire](https://pydantic.dev/docs/ai/integrations/logfire/), [V1 to V2 Migration Map](https://pydantic.dev/docs/ai/overview/migration/)
- What is traced: "a full trace of every run: every model call and tool call, with token and cost tracking. It's standard OpenTelemetry, so any OTLP backend works". — [Harness overview, Observability](https://pydantic.dev/docs/ai/harness/)
- Data format: `InstrumentationSettings` default version is 5; versions 2-4 still work but warn. Run spans report token usage as `gen_ai.aggregated_usage.*`. Span attributes may change in minor releases. Options exist to exclude binary content, prompts and completions. — [V1 to V2 Migration Map, Instrumentation](https://pydantic.dev/docs/ai/overview/migration/), [Version Policy](https://pydantic.dev/docs/ai/project/version-policy/), [Observability](https://pydantic.dev/docs/ai/integrations/logfire/)
- Correlation: every message is stamped with `run_id` and `conversation_id`, "so a history reloaded from storage stays correlated in Logfire with no bookkeeping of your own". — [Persistence](https://pydantic.dev/docs/ai/core-concepts/persistence/)
- Useful built-in signals: prompt-cache health metrics, an `anthropic.input_transformations` span event when a stale thinking block is dropped, `compact_messages` spans for harness compaction, and the harness `WarnOnCacheBusts` capability. — [Observability, Prompt-cache health](https://pydantic.dev/docs/ai/integrations/logfire/), [Anthropic model docs, Thinking block binding](https://pydantic.dev/docs/ai/models/anthropic/), [Harness Compaction, Tracing](https://pydantic.dev/docs/ai/harness/compaction/)
- Cost tracking: responses carry a `cost` (via the `genai-prices` dependency) and `UsageLimits(cost_limit=Decimal('5'))` can cap a run; harness `SpendLimits(budgets=[Budget(usd=..., window='day')])` caps per day or tenant. — [Harness overview, From problem to capability](https://pydantic.dev/docs/ai/harness/)

### Inferences
- Since prompts will contain personal mail and calendar data, decide early whether traces go to hosted Logfire or to a self-hosted OpenTelemetry backend, and whether to exclude prompt and completion content from spans.

### Gaps
- Logfire pricing, retention and self-hosting options were not researched.

## Multi-agent and sub-agent delegation

### Takeaway
Two supported routes: write a tool that calls another agent (core), or add the harness `SubAgents` capability, which exposes one `delegate_task(agent_name, task)` tool. Either can be added later without changing the main agent's shape.

### Cited Findings
- The docs list five levels: single agent; agent delegation via tools; programmatic hand-off in application code; graph-based control flow (`pydantic-graph`); and "Deep Agents" (planning, files, delegation, sandboxed code). — [Multi-Agent Patterns](https://pydantic.dev/docs/ai/guides/multi-agent-applications/)
- Hand-written delegation: inside a tool, `r = await other_agent.run(prompt, usage=ctx.usage)` so the delegate's usage counts toward the parent's limits. Agents are stateless and can be module globals. Different models per agent are fine. — [Multi-Agent Patterns, Agent delegation](https://pydantic.dev/docs/ai/guides/multi-agent-applications/)
- Harness route (copied): — [Subagents](https://pydantic.dev/docs/ai/harness/subagents/)

  ```python
  from pydantic_ai import Agent
  from pydantic_ai_harness import SubAgent, SubAgents

  researcher = Agent('anthropic:claude-opus-5-5', name='researcher', description='Researches a topic')
  writer = Agent('anthropic:claude-opus-5-5', name='writer', description='Turns notes into polished prose')

  orchestrator = Agent(
      'anthropic:claude-opus-5-5',
      capabilities=[SubAgents(agents=[SubAgent(researcher), SubAgent(writer)])],
  )
  ```
- `SubAgents` behaviour: each delegation "runs the chosen sub-agent in its own run, which never sees the parent conversation"; the `task` must be self-contained; the parent gets `str(result.output)`; it forwards deps, threads usage limits and lists delegates in the cached part of the system prompt. It also supports delegating to the agent itself, per-delegation model choice, approving a delegate's tool calls, background tasks with events, remote sub-agents, and delegates as child workflows under durable execution. — [Subagents](https://pydantic.dev/docs/ai/harness/subagents/), [Multi-Agent Patterns](https://pydantic.dev/docs/ai/guides/multi-agent-applications/)
- Cancellation is run-scoped; a shared `CancellationToken` cancels a whole tree of runs. — [Multi-Agent Patterns](https://pydantic.dev/docs/ai/guides/multi-agent-applications/)
- Handing off without coming back uses an output function. — [Multi-Agent Patterns](https://pydantic.dev/docs/ai/guides/multi-agent-applications/)
- Other harness coordination capabilities exist: `Peers`, `Dynamic Workflow`, `Advisor`, `Planning`, `Plan Mode`. — [Docs index](https://pydantic.dev/docs/ai/llms.txt)

### Inferences
- Sub-agents are a good later fit for reading-heavy side tasks (for example "go through 200 mails and summarize") on a cheaper Claude model, keeping the main conversation's context small. Because forwarded deps carry the user's gateway token, the per-user MCP auth pattern should work unchanged for delegates; this is an expectation, not something the docs state for MCP specifically.

### Gaps
- How approvals raised inside a delegate surface to the main run's UI was only seen as a section heading ("Approving a delegate's tool calls"); the mechanics were not read.
- Maturity of `Peers`, `Dynamic Workflow` and `Advisor` is not assessed.
