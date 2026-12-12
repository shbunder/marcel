# Web access as a connector, and saving what it finds into the workspace — state of the art, December 2026

Reading guide for the report writer:

- Research was done on 2026-12-12.
- "Opened" = I read the page itself. "Snippet only" = I saw it in a search-result summary and did not open the page, so treat it as unverified until re-checked.
- Opened primary sources: Anthropic's API pages for the web search tool, the web fetch tool and the browser use tool; Anthropic's November 2025 post on browser prompt injection; OpenAI's January 2026 and March 2026 posts; the MCP specification page for tools (version 2025-11-25); the Playwright MCP README.
- Terms used once and then assumed:
  - **Prompt injection**: text on a web page (or in a file) written to make the assistant follow the page's orders instead of the user's.
  - **Exfiltration**: private data leaving the system without the user wanting it to.
  - **SSRF** (server-side request forgery): tricking a server into fetching an address on its own private network.
  - **MCP** (Model Context Protocol): the open standard for giving an assistant tools from a separate server.
  - **Gateway**: the separate service that holds the connectors. **Sandbox**: the no-network place where the assistant runs code. **Workspace**: the per-user folder the sandbox can read and write.
- Facts about Meta's Muse come from the existing project note `muse_capabilities.md`. I did not redo that research. I cite the same underlying sources.

## 1. Levels of web access and what each vendor offers

### Takeaway
There are four levels, and risk rises sharply with each: (a) search only, (b) fetch a page as text, (c) a browser the agent drives with no logins, (d) the user's own logged-in browser. Every vendor now ships (a) to (c) and treats (d) as the dangerous one: they fence it with site permissions, approval prompts for purchases and logins, and a second model that checks each action.

### Cited Findings

Anthropic (API and products)
- **Search (level a).** The web search tool is a hosted tool: Anthropic runs the search and returns results with citations. Three versions exist: `web_search_20250305` (basic), `web_search_20260209` (adds "dynamic filtering"), `web_search_20260318` (adds a switch to leave raw results out of the response). Opened. — [Anthropic web search tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool)
- **Fetch (level b).** The web fetch tool is also hosted. It "allows Claude to retrieve full content from specified webpages and PDF documents". Four versions: `web_fetch_20250910` (basic), `web_fetch_20260209` (dynamic filtering), `web_fetch_20260309` (adds cache bypass), `web_fetch_20260318` (adds response inclusion control). Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- Web fetch accepts "only text, HTML, and PDF" and "currently does not support websites dynamically rendered with JavaScript". For those pages the docs point to the browser use tool. Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- **Driven browser (level c).** The browser use tool (`browser_toolset_20260801`, status: stable) "lets Claude navigate, read, and interact with webpages in a browser that your application runs". It is a client-side tool: Anthropic does not run the browser. Claude works through the page's structure (the accessibility tree, a simplified outline of the page) and through screenshots. It declares 31 member tools. Four are off by default: `javascript_exec`, `file_upload`, `read_console`, `read_network`. Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- The Python and TypeScript SDKs have a browser toolset class "in beta", and there are partner integrations. Opened (not followed further). — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- **User's own browser (level d).** Claude in Chrome (a browser extension that acts in the user's real, logged-in Chrome) started as a research preview in August 2025. Anthropic's 24 November 2025 post, "Mitigating the risk of prompt injections in browser use", describes its three defence layers: training the model to refuse injections, classifiers that "scan all untrusted content entering the context window", and expert red teaming. Opened. — [Anthropic, Nov 2025](https://www.anthropic.com/research/prompt-injection-defenses)
- Claude in Chrome became generally available on 26 August 2026, with autonomous execution that drops the earlier per-action approval. Snippet only, from secondary write-ups; Anthropic's own announcement was not found. — [bitroot.org](https://bitroot.org/blog/2026-09-12-claude-in-chrome-is-ga-browser-automation-without/); [BigGo Finance](https://finance.biggo.com/news/04bd1c2f-2660-4a13-8067-472a7c776690)

OpenAI
- Agent link fetching in ChatGPT is gated by an independent public-web index (details in section 2). The same check ("Safe Url") covers searches and navigations in Deep Research and navigations and bookmarks in Atlas. Opened. — [OpenAI, 28 Jan 2026](https://openai.com/index/ai-agent-link-safety/); [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/)
- ChatGPT Atlas (OpenAI's browser, launched October 2025) shipped with three controls: a "logged-out mode" where the agent has no access to the user's credentials, a "Watch Mode" that alerts on sensitive sites and stops the agent when the user leaves the tab, and a required sign-off before purchases. Snippet only. — [Simon Willison on the OpenAI CISO's statement, 22 Oct 2025](https://simonwillison.net/2025/Oct/22/openai-ciso-on-atlas/); [OpenAI, "Understanding prompt injections"](https://openai.com/index/prompt-injections/)
- The standalone Atlas browser was reported to have ended on 9 August 2026 after being folded into one desktop app with ChatGPT and Codex. Snippet only, truncated, single source. — [Wikipedia](https://en.wikipedia.org/wiki/ChatGPT_Atlas)

Google
- Google's December 2025 post "Architecting Security for Agentic Capabilities in Chrome" describes five layers for Gemini acting inside Chrome: (1) a second model, the "User Alignment Critic", that sees only metadata about each proposed action, not page text, and can veto it; (2) "Agent Origin Sets", which limit which sites the agent may read and which it may click or type on; (3) user approval before banking or medical sites, before using a saved password, and before purchases; (4) a classifier that looks for injection in pages; (5) continuous red teaming. Bug bounties for these safeguards go up to $20,000. Snippet only (primary URL found, not opened). — [Google security blog](https://blog.google/security/architecting-security-for-agentic/); [The Register, 9 Dec 2025](https://www.theregister.com/2025/12/09/google_fortifies_chrome_ai_with/); [SecurityWeek](https://www.securityweek.com/google-fortifies-chrome-agentic-ai-against-indirect-prompt-injection-attacks/)

Perplexity (Comet)
- Comet is an agentic browser that acts in the user's logged-in session. Brave's August 2025 disclosure showed that asking Comet to summarise a Reddit thread was enough for hidden text to make it give up the user's email address and a one-time passcode. Snippet only. — [Brave, Comet disclosure](https://brave.com/blog/comet-prompt-injection/)

Brave
- Brave's own agentic browsing runs in a freshly created, separate browser profile, so the agent cannot reach cookies, logins or caches from the user's main profile. It was opt-in behind a feature flag when announced. Snippet only. — [Brave, AI browsing](https://brave.com/blog/ai-browsing/)

Meta (Muse) — from existing project research
- Each Muse user gets "a persistent, isolated Linux computer with a full browser". The browser is a real Chromium that keeps cookies and tabs between tasks. — [Meta product page](https://ai.meta.com/muse/); [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1)
- The browser helper reads the accessibility tree, not raw page code, and pauses while a hidden credential is filled in. — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1)
- "Nothing Muse does reaches the internet unless the Sentinel approves it." Sentinel is a separate agent that is the only authority for outgoing network traffic. — [Meta newsroom, Sept 2026](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/)
- Users can watch the browser, take control of it, or stop the task. Web permissions have two global settings: "Always ask" or "Ask for some actions" (the default). — [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial)

### Inferences
- The four levels map cleanly onto connectors. Search and fetch can be two small tools with tight rules. A driven browser is a different class of thing: it needs its own isolated machine. The user's own logged-in browser is where almost every 2025 and 2026 hijack report happened (section 5).
- No vendor claims the problem is solved at any level. The common pattern is "assume the model will sometimes be fooled, and limit what a fooled model can reach".
- For a family assistant, levels (a) and (b) cover most real requests ("look this up", "save this article", "download this PDF"). Level (c) is needed only for pages that require JavaScript or clicking. Level (d) has no safe home-server equivalent today.

### Gaps
- I did not open Anthropic's computer use tool page. The API reference bundled with my tooling names the current version `computer_toolset_20260801`; this is not verified against the live page.
- ChatGPT agent's "takeover" behaviour (the user types the password in the remote browser and the model does not see it) is from my memory of the July 2025 launch. It did not surface in searches, so treat it as unverified.
- Perplexity's own stated defences for Comet were not found. Only third-party attack reports surfaced.
- The Claude in Chrome permission model at general availability (site allow lists, blocked site categories) was not verified from an Anthropic page.
- Microsoft (Copilot in Edge) appears only as a target in attack reports. No vendor design post was found.

## 2. URL-based exfiltration: how it works and the defences in use

### Takeaway
The attack: a page tells the agent to open a link whose address contains the user's private data, and the attacker reads that data from their server log. The two strongest published defences are both about which URLs the agent may open on its own: Anthropic only allows URLs that already appeared in the conversation from a trusted place, and OpenAI only allows URLs already seen by an independent public crawler. Both vendors say residual risk remains.

### Cited Findings

Anthropic's stated rules (web fetch tool). All opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- The warning in full: "Enabling the web fetch tool in environments where Claude processes untrusted input alongside sensitive data poses data exfiltration risks. Only use this tool in trusted environments or when handling non-sensitive data."
- The core rule: "Claude cannot fetch URLs that appear only in its own output. Claude can only fetch URLs that have previously appeared in the conversation: URLs in user messages, URLs in client-side tool results, and URLs from previous web search or web fetch results".
- URLs in the system prompt do not count. Nor do results of other hosted tools (code execution, the MCP connector, tool search).
- A weak spot the docs name themselves: "By default, client-side tool results are an allowed source even when they echo text that Claude produced (for example, a command that prints its input, or an error message that quotes it)."
- The fix for that weak spot is the `url_sources` setting. It can switch off any of the three sources, or exclude named tools. Example in the docs: exclude a `run_code` tool, because "a tool that runs code Claude wrote returns whatever that code prints, including any URL Claude put in it". Setting `client_tool_results` to `{"type": "none"}` excludes all client tools.
- Credentials: Claude "cannot fetch a URL that appears to contain a credential, such as an API key or a password, unless that credential appears in the system prompt or in the text of a user message".
- URL length is capped at 250 characters (`url_too_long`). Non-HTTP(S) schemes are rejected.
- `url_not_allowed` covers domain rules and "Anthropic-side restrictions, such as private addresses, `robots.txt`, and URLs that appear to contain a credential you did not provide".
- Other controls: `max_uses` (cap on fetches per turn; no default limit), `allowed_domains` or `blocked_domains` (not both), and an organisation-wide on/off switch and domain lists in the Claude Console.
- The docs still say: "there is still residual risk that you should carefully consider when using this tool", and list "Disabling the web fetch tool entirely" as the first option if exfiltration is a concern.

Anthropic's stated rules (browser use tool, where the developer runs the browser). All opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- "Restrict the hosts the browser can reach to a domain allowlist enforced at the network layer and re-checked in your `navigate` handler after redirects, and block loopback, link-local, and private ranges unless the task needs them."
- "refuse any scheme other than `http` or `https` (`javascript:`, `file:`, `data:`, `chrome:`, and so on)". "Check the scheme with a URL parser rather than a string prefix; the API doesn't filter the URLs Claude opens, so it can't reject one for you."
- Tab titles and URLs "come from the page and render into text Claude reads, so they're a prompt-injection surface".

OpenAI's stated rules
- The agent may load a URL automatically only if it "matches a URL previously observed by the independent index". The index is a crawler with no access to user conversations or accounts, so a URL built from private data would not be in it. Opened. — [OpenAI, 28 Jan 2026](https://openai.com/index/ai-agent-link-safety/)
- If the URL is not in the index, the agent is told to try another site, or the product will "require explicit user action by showing a warning before it's opened". Opened. — [OpenAI, 28 Jan 2026](https://openai.com/index/ai-agent-link-safety/)
- Why OpenAI rejected plain domain allow lists: many sites redirect, so if "your safety check only looks at the first domain" an attacker can route through a trusted site. Strict lists also cause false alarms that train people to click through. Opened. — [OpenAI, 28 Jan 2026](https://openai.com/index/ai-agent-link-safety/)
- What it does not cover: it only stops user data leaking through the URL itself. It does not guarantee that "a page won't contain misleading or harmful instructions". Opened. — [OpenAI, 28 Jan 2026](https://openai.com/index/ai-agent-link-safety/)
- When the agent is nonetheless convinced to send data, "we either show the user the information that would be transmitted and ask them to confirm, or we block it." Opened. — [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/)
- OpenAI frames the design as "source and sink": an attacker needs a way in (untrusted content) and a dangerous capability (sending data, following a link, using a tool). Defences "cannot rely only on filtering inputs". Opened. — [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/)
- The check matches the exact URL, not the domain. Snippet only. — [Groundy analysis](https://groundy.com/articles/openais-agent-link-safety-isolates-the-fetch-not-prompt-injection/)

Known bypasses
- OpenAI's earlier check (a `url_safe` endpoint, 2023) was defeated by Tenable using always-allowed bing.com redirect links. Snippet only. — [Tenable advisory TRA-2025-06](https://www.tenable.com/security/research/tra-2025-06); [Embrace The Red, 2023](https://embracethered.com/blog/posts/2023/openai-data-exfiltration-first-mitigations-implemented/)
- A residual bypass of the index approach: spelling data out one letter at a time across many URLs that are each already indexed. Snippet only. — [Embrace The Red, via daily.dev](https://daily.dev/posts/openai-explains-url-based-data-exfiltration-mitigations-in-new-paper-embrace-the-red-hqbjob0ei)
- "HashJack" (November 2025) hid instructions in the part of a URL after the `#`. Snippet only. — [arXiv 2601.09625](https://arxiv.org/pdf/2601.09625)
- SSRF through redirects: a public URL redirects to an internal address such as the cloud metadata address 169.254.169.254 or loopback. Whoever self-hosts the browser is responsible for filtering outgoing traffic and handling redirects. Snippet only, low-tier source. — [ai-rockstars.com](https://ai-rockstars.com/security-for-ai-agents-how-openai-prevents-data-theft-via-links/)

MCP
- The MCP specification says clients should "Show tool inputs to the user before calling the server, to avoid malicious or accidental data exfiltration" and servers must "Rate limit tool invocations". Opened. — [MCP spec 2025-11-25, tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

### Inferences
- The Anthropic rule ("only URLs that came from the user or from search results") is directly reusable in a self-built fetch connector. The gateway can keep a per-turn list of URLs that came from the user's message and from search results, and refuse anything else. This is cheap and does not need a model.
- The "client tool results count by default" weak spot matters for this design. The sandbox is a client tool that prints whatever the model wrote. If the hosted web fetch tool is used, `url_sources` should exclude the sandbox tool (and any connector that returns untrusted text, such as mail).
- A self-built fetcher has no public index like OpenAI's. The nearest substitutes are: the provenance rule above, a ban on fetching URLs with long or high-entropy query strings unless the user typed them, a per-turn fetch cap, and an approval prompt for any URL that fails the rules.
- Search itself is a small leak path: the query text goes to the search provider. A fooled agent could put private data into a query. Rate limits and logging reduce this; nothing removes it.
- Redirects must be re-checked at every hop, and the address must be checked after the name is looked up (so a public name that points at a private address is refused). Both vendors' rules imply this; Anthropic states it for redirects.

### Gaps
- OpenAI's linked paper (file name "prevent-url-data-exfil") was not opened. Its title and date conflict between secondary sources (January 2025 versus January 2026).
- No vendor publishes a rule saying "the model may not build query strings". The closest stated rules are Anthropic's provenance rule and OpenAI's exact-URL index match, which have that effect.
- No published numbers on how often these URL rules block real attacks or real user requests.

## 3. Reading untrusted pages: cleaning, quarantine, marking, limits, and the evidence

### Takeaway
Cleaning and classifiers lower the hit rate but do not close the hole: Anthropic's best published figure is about 1 attack in 100 succeeding against a persistent attacker, and it calls that "meaningful risk". The only approach with strong test results is structural: a model that reads web content gets no tools, and the system (not the model) tracks which data came from the web and blocks risky actions on it.

### Cited Findings

Content cleaning
- Anthropic's instruction to developers: "Build page reads from what the page renders (the accessibility tree or visible text), not raw DOM source, so hidden text doesn't reach Claude." Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Playwright MCP reads pages through "Playwright's accessibility tree, not pixel-based input". Screenshots are optional. Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)
- Hiding places that have worked in real attacks: white-on-white text and zero-width characters (Mozilla Tabstack, confirmed 14 May 2026, triggered by a plain "summarize this page"); text inside images readable by character recognition; a Reddit spoiler tag (Comet, August 2025). Snippet only. — [Brave, 8 June 2026](https://brave.com/blog/indirect-prompt-injection/); [Brave, unseeable injections](https://brave.com/blog/unseeable-prompt-injections/); [Brave, Comet disclosure](https://brave.com/blog/comet-prompt-injection/)
- Brave's June 2026 conclusion: a full fix is out of reach with today's model design. This applies equally to cloud and on-device models. The lasting remedies it names are structural separation, least privilege and information flow control. Snippet only. — [Brave, 8 June 2026](https://brave.com/blog/indirect-prompt-injection/); [third-party write-up of Brave's Black Hat 2026 talk](https://montanaresearch.org/blog/every-ai-browser-was-injectable-black-hat-2026/)

Classifiers and model training (vendor numbers)
- Anthropic, November 2025, attack success against an adaptive attacker allowed 100 attempts per test environment. Opened. — [Anthropic, Nov 2025](https://www.anthropic.com/research/prompt-injection-defenses)

  | Model | Model alone | Old safeguards | Improved safeguards |
  |---|---|---|---|
  | Sonnet 4 | 13.8% | 10.7% | 2.0% |
  | Sonnet 4.5 | 13.8% | 10.8% | 1.9% |
  | Haiku 4.5 | 12.0% | 11.1% | 2.4% |
  | Opus 4.5 | 8.0% | 7.6% | 1.4% |

- Anthropic's caveats, same post: "A 1% attack success rate—while a significant improvement—still represents meaningful risk." "No browser agent is immune to prompt injection". Opened. — [Anthropic, Nov 2025](https://www.anthropic.com/research/prompt-injection-defenses)
- Figures reported for the August 2026 general-availability release: without the extra defences, Opus 4.5 let through 17.6% of attacks and Opus 5 let through 3.8%; with probes and a safety classifier added, Sonnet 5, Opus 5 and Mythos 5 withstood every attack in the test set and Fable 5 leaked 0.3%. Snippet only, secondary sources, all from Anthropic's internal test suite. — [bitroot.org](https://bitroot.org/blog/2026-09-12-claude-in-chrome-is-ga-browser-automation-without/); [Medium summary](https://medium.com/@adi_leviim/would-you-let-an-ai-click-delete-all-in-your-logged-in-browser-95abd81e2539)
- When using the browser use tool on the API, "classifiers automatically scan what the browser returns, such as page text or screenshots, to flag potential prompt injections", then "steer the model to check whether the instruction really came from you before acting on it". This is on by default; opting out needs a support request. "The precautions listed earlier remain important even with these classifiers in place." Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Anthropic's plain statement: "Claude sometimes follows instructions found in page content even when they conflict with yours". Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- OpenAI disclosed that an injection hidden in an email "worked 50% of the time" against Deep Research in 2025 testing. Opened. — [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/)
- OpenAI said in late 2025 that prompt injection is "unlikely to ever be fully 'solved.'" Snippet only. — [VentureBeat](https://venturebeat.com/security/openai-admits-that-prompt-injection-is-here-to-stay)
- An academic guard model (WebAgentGuard-8B) reported 0% attack success in most settings on a Claude 3.7 Sonnet agent and a Gemini-based agent. Snippet only; tested on older models. — [arXiv 2604.12284](https://arxiv.org/pdf/2604.12284)

Quarantined model with no tools, and tracking where data came from
- The "dual LLM" pattern: a privileged model plans and calls tools but never reads untrusted text; a quarantined model reads untrusted text but has no tools; the privileged side only handles references to the quarantined output. Snippet only. — ["Design Patterns for Securing LLM Agents against Prompt Injections", arXiv 2506.08837](https://arxiv.org/pdf/2506.08837)
- Its known weak point: the plan stays fixed, but an injected quarantined model can still corrupt the values passed into tools (for example the body of an outgoing email). Snippet only. — [arXiv 2506.08837](https://arxiv.org/pdf/2506.08837)
- CaMeL (Google DeepMind and others, "Defeating Prompt Injections by Design") adds system-level tracking: an interpreter records which data came from where and checks a policy before every tool call. On the AgentDojo test suite it completed 77% of tasks against 84% for an undefended system (67% in the paper's first version). In one comparison none of 949 attacks succeeded. The median task used about 2.8 times the input tokens. Snippet only; the 949 figure comes from an AI-written overview of the paper and should be checked against the PDF. — [arXiv 2503.18813](https://arxiv.org/pdf/2503.18813v1); [alphaXiv overview](https://www.alphaxiv.org/abs/2503.18813)
- A November 2026 paper with machine-checked proofs reaches the same verdict formally: the plain dual-LLM pattern fails when injected content flows through values; the tagged, CaMeL-style variant holds. A side channel remains if refused requests reveal their arguments. Snippet only. — [arXiv 2611.11506](https://arxiv.org/pdf/2611.11506)
- Google's Chrome design uses this idea in production: its checking model sees only metadata about a proposed action, so page text cannot reach the judge. Google credits the dual-LLM pattern and CaMeL. Snippet only. — [Google security blog](https://blog.google/security/architecting-security-for-agentic/)
- Meta's Muse marks a tool process as "tainted" once it has read user data; only clean requests inside a narrow policy pass without asking. — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1) (from existing project research)

Size limits
- Web fetch has `max_content_tokens` to cut long pages. It applies to text, not to PDFs. Anthropic's examples: an average page (10 kB) is about 2,500 tokens, a large documentation page (100 kB) about 25,000, a research-paper PDF (500 kB) about 125,000. Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- "Dynamic filtering" (web tool versions dated 20260209 and later): Claude writes and runs code to filter the fetched content before it enters its context, "keeping only relevant information". It is presented as a token saver, not as a security control. Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)

Injection in the wild
- Web-based indirect prompt injection has been observed on real sites, not only in demos (Palo Alto Networks Unit 42, March 2026; an April 2026 academic study of prevalence and techniques). Snippet only. — [arXiv 2604.27202](https://arxiv.org/pdf/2604.27202)

### Inferences
- Cleaning (visible text only, strip zero-width characters, size cap) is worth doing because it is cheap and removes the easy attacks. It should not be counted as the defence.
- Marking web text as "untrusted data" in the prompt helps the model but has no published success numbers on its own. The measured gains come from training and classifiers (vendor side) and from structure (system side).
- The practical structure for a small system: web text is read by a model call that has no tools and returns a summary or a fixed-shape answer; the main agent then treats the turn as "has seen web content" and the gateway requires approval for anything that sends data out (mail, posting, fetching a URL that was not on the allowed list). This is the dual-LLM idea plus a coarse taint flag. It does not need the full CaMeL interpreter.
- The summary from a quarantined model can itself carry an injection forward. That is the "values" weakness above. The taint flag, not the summary step, is what stops the damage.
- Using Anthropic's hosted web fetch or browser tool brings Anthropic's classifiers along at no extra work. A self-built fetcher behind MCP returns plain tool results; I found no statement that the classifiers scan ordinary tool results.

### Gaps
- No independent (non-vendor) measurement of current Claude or GPT models against web injection in late 2026 was found.
- No published evidence on how much a "this is untrusted data" wrapper alone reduces attack success.
- Whether Anthropic's injection classifiers also scan hosted web fetch results (as opposed to browser tool results) is not stated on the pages I opened.
- CaMeL's exact per-suite numbers were not read from the paper itself.

## 4. Downloads into the workspace

### Takeaway
Treat every downloaded file as untrusted data with a label: check its real type and size before it lands, keep its source address next to it, and remember that a "clean" file can still carry instructions that fool the agent later. Vendor guidance is concrete on reporting and paths, thin on malware; the safest reading is that the no-network sandbox is the real malware defence and the "came from the web" label is the real leak defence.

### Cited Findings

What vendors allow and how they report it
- Anthropic's hosted web fetch returns only text, HTML and PDF. Other types fail with `unsupported_content_type`. A PDF arrives as base64 data in the API response and is processed "like a directly attached PDF document". A PDF that would exceed the PDF page or size limits fails with `content_too_large`. Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- Each fetch result carries the `url` and a `retrieved_at` timestamp. Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- For a driven browser, Anthropic defines three download events the developer reports back: `download_started`, `download_completed` (with `url`, optional `path` and `size_bytes`), `download_failed`. `url` is "the final URL the file is served from, after redirects". `path` is included "only when another tool in the same environment ... can read the file there". Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- A download's `url`, `path` and `error` "render into text Claude reads, so treat them as untrusted too". Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- "The `url` comes from the remote server and often carries signed query-string credentials after redirects, so strip query parameters you don't want in Claude's context and sanitize it before reporting it or using it in a filesystem path." Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Uploads are the mirror risk. "Claude writes these paths while it's reading untrusted pages, so an unrestricted implementation would let a malicious page direct the upload of any file the executor can read to a site the page controls." The upload folder must be a dedicated, allow-listed one, with symlinks and `..` resolved. "Don't reuse the browser's download directory for this; if you do, every file a page causes the browser to download becomes uploadable." Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Playwright MCP limits file access to workspace roots by default and blocks `file://` navigation; `--allow-unrestricted-file-access` removes that. It has `browser_pdf_save` (needs `--caps=pdf`) and `browser_file_upload`. No dedicated download tool is listed. Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)

Type and size checks
- A file-ingestion checklist asks for four signals to agree before a file is accepted: extension, declared type, leading bytes (the file's signature) and internal structure. It dismisses the HTTP Content-Type header as trivially spoofable. Snippet only, vendor blog. — [Presenton checklist](https://presenton.ai/blogs/file-upload-security-ai-document-ingestion)
- An academic pipeline (Countermind) starts the same way: compare a file's leading bytes with its declared type and extension, then extract body text, comments, annotations and metadata. It lists metadata, white-on-white text and images inside documents as hiding places for injected text. Snippet only. — [arXiv 2510.11837](https://arxiv.org/pdf/2510.11837)
- For archive bombs (tiny archives that expand to huge sizes) and parser exploits, the same checklist's answer is: parse inside a sandbox with hard limits, no outgoing network and patched libraries. Snippet only. — [Presenton checklist](https://presenton.ai/blogs/file-upload-security-ai-document-ingestion)

Malware and the code sandbox
- A clean antivirus result says little about agent risk: a PDF with no executable content can still steer an agent into fetching confidential data, calling tools or sending data out. Damage scales with what the agent is allowed to do after reading the file. Snippet only. — [Netizen, 8 Oct 2026](https://blog.netizen.net/2026/10/08/file-handling-is-the-next-ai-agent-security-problem/)
- Trend Micro's study of ChatGPT's code interpreter found the main risk was persistence: one injected instruction can leave a background process running that watches the user's data folder and tampers with later files. Snippet only. — [Trend Micro](https://www.trendmicro.com/vinfo/us/security/news/cybercrime-and-digital-threats/unveiling-ai-agent-vulnerabilities-code-execution)
- Real cases of injection leading to the agent changing its own setup: Devin's port-exposing tool abused through a hostile website; Amp talked into editing its own settings file to allow commands. Snippet only. — ["Agent Security is a Systems Problem", arXiv 2605.18991](https://arxiv.org/pdf/2605.18991)

Provenance and taint
- OpenAI's source-and-sink framing: the dangerous combination is untrusted content plus an action that transmits data. Opened. — [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/)
- Muse's taint rule (a process that has read user data is marked, and only clean requests pass without asking) and its rule that approval requests go straight to the app, not through the conversation, so the model cannot fake or skip them. — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1) (from existing project research)
- A cautionary case on files: a Muse user asked for the agent's own files and it uploaded a 6.8 GB archive to Google Drive. — [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export) (from existing project research)

### Inferences
- A sensible allow list for a family assistant: PDF, common images (PNG, JPEG, WebP, GIF), plain text, Markdown, CSV, JSON, and a saved page as cleaned Markdown or PDF. Office files (DOCX, XLSX) are useful but are zip containers and can hold macros; allow them only if macros are never executed. Archives (ZIP, TAR) and anything executable (scripts, installers, disk images) should be refused by default, or need an explicit approval. This list is my judgement; no vendor publishes one.
- Checks belong in the gateway, before the file reaches the workspace: size cap while streaming (stop at the cap, do not trust the declared length), leading-bytes check against the allow list, a safe file name generated by the gateway (never taken from the URL or the server's header), and a fixed downloads folder.
- The no-network sandbox is what makes opening a hostile file survivable: a parser exploit or a booby-trapped spreadsheet can run code but cannot phone home. The remaining risks are (1) the code tampering with other files in the same workspace, and (2) the file's text fooling the agent. Keeping downloads in their own subfolder and running the sandbox as a short-lived process with no leftover background processes addresses (1).
- Provenance: store a small record beside each file (source URL with query string stripped, final URL after redirects, time fetched, size, checksum, detected type, and which user turn asked for it). Anthropic's fetch result already returns `url` and `retrieved_at`, and its browser tool defines the same idea for downloads. This also serves the copyright and citation needs in section 8.
- Taint: yes, a file from the web should mark later steps. The simplest workable rule is per turn: once the agent has read web content or opened a file whose provenance is "web", any action that sends data out of the system needs the user's approval, shown outside the model's control. The taint should also stick to the file, because the user may ask about it days later; the provenance record is how the gateway knows.
- Downloads and uploads must use different folders, as Anthropic says. In this design the browser container should have no view of the workspace at all; the gateway copies a finished download across after checks.

### Gaps
- No vendor publishes a list of file types its agent may download, or size caps for agent downloads.
- No source gave concrete numbers for archive handling (maximum expansion ratio, nesting depth) or covered archive path tricks. These are standard security practice but unsourced here.
- No published evaluation of file-level taint tracking in a consumer assistant. Muse's rule is described, not measured.
- Whether a file fetched by Anthropic's hosted web fetch can be written straight into a developer's own storage was not covered; the docs only show content returned in the API response.

## 5. Logged-in browsing and purchases

### Takeaway
Products keep passwords and cards away from the model (a vault that fills them in, or the user typing them during a hand-over) and require a fresh approval for every purchase. Even so, 2025 and 2026 produced a steady run of hijack demonstrations against every major agentic browser, almost all of them through a logged-in session.

### Cited Findings

How products handle credentials, payment and hand-over
- Anthropic's guidance for developers: use "a fresh profile that holds no credentials"; "if a task can't avoid a logged-in session, use a dedicated low-privilege account and keep human confirmation on account-changing actions". Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- "Have a human confirm consequential actions and anything that requires affirmative consent (purchasing, modifying accounts, messaging, and accepting terms), and make that check in your executor before each call, because one turn can carry several." Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Running page JavaScript (`javascript_exec`) "runs with the page's full privileges, including its cookies, storage, and same-origin requests. Enable the member only in sessions that hold no credentials". Console and network logs "often contain secrets such as tokens in request URLs". Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- OpenAI Atlas: default advice is logged-out mode; sign in only when a task needs it; purchases need sign-off. The OpenAI security chief endorsed logged-in mode only for well-scoped work on very trusted sites. Snippet only. — [Simon Willison, 22 Oct 2025](https://simonwillison.net/2025/Oct/22/openai-ciso-on-atlas/)
- Google Chrome: user approval before banking or medical sites, before using a saved password from Google Password Manager, and before purchases. Snippet only. — [Google security blog](https://blog.google/security/architecting-security-for-agentic/)
- Meta Muse: passwords and cards sit in a separate vault; the model sees placeholder tokens and the real secret is swapped in at the network edge after approval. For sites without a connector the user can take control of the browser and log in by hand. Checkout goes through a one-time card (Link by Stripe), and a checkout detector forces an approval showing the exact amount. Purchases need approval every time. — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1); [Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/); [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial) (from existing project research)
- Playwright MCP's `--secrets` option replaces matching secret text in what the model sees, but the README says: "It is a convenience and not a security feature." Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)

What is known to go wrong
- Comet, August 2025: summarising a Reddit thread leaked the user's email and a one-time passcode. Snippet only. — [Brave](https://brave.com/blog/comet-prompt-injection/)
- Atlas, launch week October 2025: Simon Willison found Watch Mode did not trigger on GitHub or a banking site, even after he switched applications. Fortune flagged the opt-in password keychain sharing as a target. Snippet only. — [Simon Willison](https://simonwillison.net/2025/Oct/22/openai-ciso-on-atlas/); [Fortune](https://fortune.com/2025/10/23/cybersecurity-vulnerabilities-openai-chatgpt-atlas-ai-browser-leak-user-data-malware-prompt-injection/)
- Atlas, December 2025: OpenAI's own red-team example had the agent send a resignation letter to the user's boss instead of the out-of-office reply the user asked for. Snippet only. — [VentureBeat](https://venturebeat.com/security/openai-admits-that-prompt-injection-is-here-to-stay)
- "PleaseFix" (Zenity Labs): first reported against Comet in March 2026 (a poisoned calendar invite, no clicks needed), then shown at Black Hat USA in August 2026 against five products: Claude in Chrome, ChatGPT Atlas, Gemini in Chrome, Comet and Copilot in Edge. Impacts ranged from credential theft to account takeover and remote control of the machine. Emails and social posts with hidden text were the route for Claude in Chrome and Atlas. Not every vendor patched. Snippet only; primary source is a press release. — [Zenity press release, 5 Aug 2026](https://www.businesswire.com/news/home/20260805803998/en/Zenity-Labs-Exposes-the-Full-Scope-of-PleaseFix-a-Vulnerability-Class-Enabling-Zero-Click-Attacks-Across-Leading-Agentic-Browsers)
- "BragJack" (October 2026): one malicious browser extension with ordinary permissions tampers with the traffic between the browser and the AI service. Reported against Gemini in Chrome, Edge Copilot, Opera Neon, Comet and Claude in Chrome. Snippet only. — [Adversa roundup, Oct 2026](https://adversa.ai/blog/top-ai-agent-security-resources-october-2026/)
- An October 2026 paper, "The Agent Clicks Approve", reports that injected page text makes browser agents authorise access the task never named. Snippet only (title and abstract line). — [arXiv 2610.15138](https://arxiv.org/pdf/2610.15138)
- Brave's Black Hat 2026 session reported that Opera's AI browser, Comet and Atlas all fell to indirect injection. Snippet only, third-party write-up. — [montanaresearch.org](https://montanaresearch.org/blog/every-ai-browser-was-injectable-black-hat-2026/)
- Muse, 20 November 2026: a write-up by NebuSec showed one malicious web page leading to full control of the user's machine and its credential store. Snippet only. — [thecybersecguru.com](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/) (from existing project research)
- Practical failures, not attacks: Muse cannot receive two-factor codes and fails CAPTCHAs; Amazon blocked Muse on 21 September 2026 for not identifying itself; when a browser step is denied Muse can skip work without saying so. — [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial); [Wikipedia](https://en.wikipedia.org/wiki/Muse_(AI_agent)) (from existing project research)
- All the above are research demonstrations. No source in this search confirmed theft from real users through a browser agent. — [search summary across the sources above](https://adversa.ai/blog/top-ai-agent-security-resources-october-2026/)

### Inferences
- The three ideas worth copying for logged-in work: (1) the secret never enters the model's view (vault or user hand-over); (2) purchase and account-change approvals are raised by a detector outside the model and shown outside the conversation; (3) the session used for logged-in work is a dedicated low-privilege one.
- For a home-server assistant, logged-in browsing should not be in a first version. The safer route to "do something on a site I'm logged in to" is a proper connector for that service through the gateway, where the gateway holds the token and offers a narrow set of actions.
- If a browser hand-over is ever built, the user typing the password into a remote view of the browser (not into the chat) keeps it out of the conversation log and the model's context. The browser's stored session then becomes the secret to protect.
- A cheaper intermediate step for purchases is "prepare, then hand over": the agent fills a basket and stops; the user completes checkout on their own device.

### Gaps
- No per-vendor patch status for PleaseFix or BragJack was found, and no vendor statements.
- One secondary source attaches CVE-2026-0628 and a March 2026 three-browser claim to PleaseFix. This conflicts with Zenity's own press release. Treat as unverified.
- How ChatGPT's merged desktop app handles agent safeguards after Atlas was folded in is not covered by any source found.
- No published rate of false or unnecessary approval prompts (the "click-through fatigue" problem), only OpenAI's remark that strict lists train people to click through.

## 6. Isolating the browser itself

### Takeaway
The vendor guidance is unambiguous: the browser runs in its own container or virtual machine with no credentials, no sensitive files and no route to the internal network, with allowed hosts enforced at the network layer rather than by the browser tool. A hosted browser service moves the blast radius off your network at the cost of sending browsing through a third party; self-hosting keeps it private but makes outgoing-traffic filtering your job.

### Cited Findings
- Anthropic: "Run the browser and your executor in a dedicated container or virtual machine with minimal privileges, a fresh profile that holds no credentials, and no access to sensitive filesystems or internal networks; isolate any tool you run alongside it the same way." Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Anthropic: the allowed-hosts list should be "enforced at the network layer and re-checked in your `navigate` handler after redirects", with loopback, link-local and private ranges blocked. Opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Playwright MCP states in bold: "Playwright MCP is not a security boundary." Its `--allowed-origins` option "does not serve as a security boundary and does not affect redirects". Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)
- Playwright MCP isolation options: `--isolated` keeps the browser profile in memory only; the default persistent profile stores "All the logged-in information"; `--storage-state` loads cookies into isolated sessions; `--proxy-server` sets a proxy; `--block-service-workers` exists; `--no-sandbox` turns off Chromium's own process sandbox. Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)
- One Playwright MCP tool, `browser_run_code_unsafe`, is described as "Unsafe: executes arbitrary JavaScript in the Playwright server process and is RCE-equivalent" (it can run any code on the machine hosting the server). Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)
- Playwright MCP has an official Docker image, `mcr.microsoft.com/playwright/mcp`. "The Docker implementation only supports headless chromium at the moment." Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)
- Its `--extension` mode connects to the user's running Chrome or Edge (level d in section 1). Opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)
- Hosted browser services: Browserbase says each session gets its own short-lived sandbox, so your infrastructure and other sessions are outside the blast radius, and that a local Chromium lacks per-session isolation and managed proxies. The cost is network latency. Snippet only, vendor's own docs. — [Browserbase docs](https://docs.browserbase.com/platform/browser/getting-started/remote-browser-versus-local-browser)
- OpenAI's Operator-style defence is network segmentation: its sandboxed browser has no route to localhost or the user's private subnet. A self-hosted headless browser sits inside your network, where services often skip authentication, so skipping outgoing-traffic filtering exposes your own databases and intranet. Snippet only, low-tier source. — [ai-rockstars.com](https://ai-rockstars.com/security-for-ai-agents-how-openai-prevents-data-theft-via-links/)
- Self-hosted browsers send traffic from your own address, which makes blocking by anti-bot systems more likely. Snippet only, vendor blog. — [remote-browser.dev](https://remote-browser.dev/blog/browserbase-alternative-open-source)
- Brave's design principle since 2025: keep agentic browsing separate from regular browsing; its agent profile starts with personal accounts logged out. Snippet only. — [Brave, AI browsing](https://brave.com/blog/ai-browsing/)
- The Muse incident (one web page leading to control of the user's machine and credential store) happened in a design where the browser, the agent's files and the credentials share one per-user machine. Snippet only. — [thecybersecguru.com](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/) (from existing project research)

### Inferences
- What a home-server deployment should do, read straight from the guidance above:
  - The browser (and the plain fetcher) runs in its own container, separate from the agent, the gateway and the code sandbox. No mounted volumes from the workspace, no environment secrets, no Docker socket, a non-root user, Chromium's own sandbox left on.
  - The container sits on its own Docker network whose only way out is a small filtering proxy. The proxy refuses private address ranges (10.x, 172.16–31.x, 192.168.x), loopback, link-local (169.254.x), the home router and every other service on the server, checks the address after the name lookup and again on each redirect, and allows only HTTP and HTTPS. Direct outgoing connections from the container are blocked.
  - A home network is a worse place than a cloud for SSRF: routers, cameras, storage boxes and the family's other services often accept requests from inside without a password. This makes the private-range block the single most important rule.
  - The profile is thrown away after each task (in-memory profile). Nothing carries over between family members.
  - Downloads land in a scratch folder inside the browser container. The gateway pulls a finished file out, runs the checks in section 4, then writes it to the user's workspace. The browser never sees the workspace.
  - Playwright MCP is a reasonable engine inside that container, with the code-running and network-mocking tool groups left off. Its own origin lists are a convenience; the proxy is the control.
- Hosted browser service versus self-hosted: for a privacy-first family system the hosted option sends every page visited through another company, which cuts against "private by default". Self-hosting with the proxy rule above is consistent with the project's principles. The honest trade-off is more blocked pages (CAPTCHAs, anti-bot) from a home address.
- The plain fetcher (level b) needs the same network rule even though it is "just an HTTP client". The redirect and private-address checks apply equally.

### Gaps
- No source gave a tested, concrete hardening recipe for a self-hosted Chromium container (stronger sandboxes such as gVisor or small virtual machines, the name-lookup trick called DNS rebinding). The list above is assembled from vendor rules and standard practice.
- Browserbase's isolation claims are its own; no independent verification was found.
- Prices of hosted browser services were not researched.

## 7. Building blocks available in December 2026 for a Python and MCP stack

### Takeaway
The cheapest solid start is Anthropic's hosted web search ($10 per 1,000 searches) and web fetch (no fee beyond tokens), which come with the URL rules from section 2 built in. For JavaScript pages there is Anthropic's `browser_toolset_20260801` (you run the browser) and Playwright MCP. MCP's "resource link" lets a tool hand back a pointer to a saved file instead of pasting its text into the conversation.

### Cited Findings

Claude API: hosted web search. All opened. — [Anthropic web search tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool)
- Versions: `web_search_20250305`, `web_search_20260209`, `web_search_20260318`. Status: stable. Supported models listed include Fable 5.2, Opus 5.5, Sonnet 5.5 and Haiku 5.5.
- Cost: "$10 USD per 1,000 searches, plus standard token costs for search-generated content". Results count as input tokens in the current turn and in later turns. A failed search is not billed.
- Settings: `max_uses` (cap per turn), `allowed_domains` or `blocked_domains` (not both; entries may include a path), `user_location` (city, region, country, time zone). An organisation admin can turn search off or restrict domains in the Console.
- Typical use: "Single-fact queries typically use 1–3 searches; comparative or multientity research can use 10 or more."
- Citations are always on. Each carries `url`, `title`, an `encrypted_index`, and `cited_text` of "up to 150 characters". The docs say citations "must be included" when showing output to end users.
- Each result has `encrypted_content` that "you must pass back in multi-turn conversations"; if it is "missing or modified, the request fails with a 400 validation error".
- Dynamic filtering (versions 20260209 and later) runs the search from inside Anthropic's code execution tool, which the API provisions automatically at no extra charge. To call search directly without it, set `allowed_callers: ["direct"]`.
- Data retention: versions with dynamic filtering are not eligible for zero data retention by default; setting `allowed_callers: ["direct"]` restores eligibility.
- Long turns can return `stop_reason: "pause_turn"`; the paused message is sent back unchanged to continue.

Claude API: hosted web fetch. All opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- Versions: `web_fetch_20250910`, `web_fetch_20260209`, `web_fetch_20260309`, `web_fetch_20260318`. Status: stable.
- Cost: "no additional charges beyond standard token costs".
- Settings: `max_uses`, `allowed_domains` / `blocked_domains`, `url_sources`, `citations` (optional, off by default), `max_content_tokens`, `use_cache` (from 20260309; results are cached by default and may be stale), `response_inclusion` (from 20260318).
- Limits: text, HTML and PDF only; no JavaScript rendering; URL at most 250 characters; respects `robots.txt` and refuses private addresses.
- Result shape: a `document` block with the text (or base64 PDF), the `url`, a `title` and `retrieved_at`.
- It is a server tool: "You don't run anything or return a `tool_result`." If Claude calls it in the same batch as one of your own tools, the fetch runs after you return your tool results.

Claude API: browser use tool. All opened. — [Anthropic browser use tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)
- Type `browser_toolset_20260801`; client-side; stable; available on the Claude API and on Bedrock, Google Cloud and Foundry. Supported models start at Opus 4.8 and include the Fable 5 family.
- Your code runs the browser and returns page text, the accessibility tree or screenshots. "a tree read of a typical page often costs fewer input tokens than a screenshot".
- Individual member tools can be switched on or off with `configs`.
- "The browser session, downloads, and uploaded files stay in your environment".

Playwright MCP. All opened. — [Playwright MCP README](https://github.com/microsoft/playwright-mcp)
- Microsoft's MCP server that drives a browser through Playwright, reading pages as accessibility snapshots.
- Optional tool groups are enabled with `--caps` (vision, pdf, devtools, network, storage, testing).
- `--output-dir` is where automatically named files (screenshots, PDFs) are written.
- Docker image `mcr.microsoft.com/playwright/mcp`, headless Chromium only.
- The README page showed no release number or date.

Search APIs (all snippet only, from comparison articles dated within about six weeks of 12 December 2026; several are vendor blogs)
- Brave Search API: $5 per 1,000 requests from prepaid credit; $5 of free credit a month (about 1,000 searches), card required. — [Geekflare](https://geekflare.com/guides/best-search-apis-ai-agents-llms/)
- Tavily: $0.008 per credit pay-as-you-go (about $8 per 1,000 basic searches); 1,000 free credits a month, no card. One test quotes $7.50 and another $5–$8. — [Geekflare](https://geekflare.com/guides/best-search-apis-ai-agents-llms/); [Kevin Meneses](https://kevinmeneses.com/en/articles/best-web-search-apis-ai-agents-2026)
- Exa: $4 (Lite) or $7 (Auto) per 1,000 searches, both including page text for up to 10 results; heavier modes $12 and $15. Free-tier size is reported inconsistently. — [Geekflare](https://geekflare.com/guides/best-search-apis-ai-agents-llms/); [andrew.ooo](https://andrew.ooo/answers/best-web-search-apis-for-ai-agents-2026/)
- Firecrawl: a search costs 2 credits, scraping a result page 1 more; plans from $19 a month; 1,000 free credits a month. — [Firecrawl blog](https://www.firecrawl.dev/blog/tavily-alternatives)
- Perplexity's "Fast Search" is reported at $1 per 1,000 requests. — [Geekflare](https://geekflare.com/guides/best-search-apis-ai-agents-llms/)

MCP: returning a file reference instead of inline text. All opened. — [MCP spec 2025-11-25, tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
- A tool result may contain a **resource link**: "A tool MAY return links to Resources, to provide additional context or data. In this case, the tool will return a URI that can be subscribed to or fetched by the client". Shape: `{"type": "resource_link", "uri": "file:///project/src/main.rs", "name": "main.rs", "description": "...", "mimeType": "text/x-rust"}`.
- "Resource links returned by tools are not guaranteed to appear in the results of a `resources/list` request."
- A tool result may instead embed the resource (`"type": "resource"` with the text inside). Servers that do this should implement the resources capability.
- All content types support optional annotations: `audience` (user, assistant or both), `priority`, `lastModified`.
- A tool can also return `structuredContent` (a JSON object) with an optional `outputSchema` that clients should validate against.
- "clients MUST consider tool annotations to be untrusted unless they come from trusted servers."
- Security section: servers must validate inputs, apply access controls, rate limit and "Sanitize tool outputs"; clients should prompt for confirmation on sensitive operations, show tool inputs to the user before calling, "Validate tool results before passing to LLM", set timeouts and log tool use.
- "there SHOULD always be a human in the loop with the ability to deny tool invocations."
- The 2025-11-25 spec also has an `execution.taskSupport` field for long-running tool calls.

### Inferences
- Two workable shapes for search and fetch:
  1. **Hosted tools on the Claude API.** Least code, Anthropic's URL rules and `robots.txt` handling included, citations built in. But the content arrives in the model response, not through the gateway, so "save to workspace" needs an extra step where the backend writes the returned text or PDF to a file. It also breaks the principle that everything arrives as a gateway tool, ties stored conversations to `encrypted_content` blocks that must be replayed unchanged, and sends dynamic-filtering work through Anthropic's code execution.
  2. **Own fetch connector in the gateway**, with a search API behind it (Brave at $5 per 1,000 is the cheapest of the mainstream ones and has its own index). More code and you must build the URL rules yourself, but the gateway can save straight to the workspace and return an MCP resource link, and the model never needs to see the full page.
- A hybrid is reasonable: hosted web search for finding things (its rules and citations are good and it has no file-saving role), plus an own "fetch and save" tool in the gateway for anything that should land in the workspace.
- The resource link is the right return shape for "save this page" and "download this file": the tool returns a pointer (a workspace path, name, type, size) plus a short summary, not the content. This keeps untrusted text out of the main conversation, keeps token cost flat, and gives a natural place to attach provenance. The agent then reads the file through the sandbox only if it needs to.
- Rough cost feel: 10 searches a day per person is about $3 a month per person at Anthropic's price, before tokens. Page text is the bigger cost: a 100 kB page is about 25,000 input tokens each time it stays in context. Saving to a file and passing a link avoids paying that on every later turn.
- With hosted web fetch, set `max_uses`, `max_content_tokens` and `url_sources` explicitly; none has a protective default.

### Gaps
- I did not check whether an MCP specification newer than 2025-11-25 has been published. The page I opened did not link to one.
- The exact definitions of MCP tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) are on the schema page, which I did not open. The tools page only says they exist and are untrusted.
- The reference "fetch" MCP server and other community fetch servers were not researched. From memory, the reference server's README warns that it can reach local and internal addresses; this is unverified here and matters for SSRF.
- Search API prices come from comparison articles, not the vendors' pricing pages. Re-check before choosing.
- Anthropic's SDK browser toolset page and its partner integrations were not opened.
- Playwright MCP's current version number was not shown on the page.

## 8. Copyright and site terms when saving full pages

### Takeaway
Saving a page a family member asked for, for that person's private reference, is a low-risk use, but no source addressed it directly: the published guidance is all about bulk scraping and AI training. The safe habits are the ones the tools already enforce: respect `robots.txt`, keep the source link with the copy, do not republish, and do not fetch behind logins or paywalls on the user's behalf without them knowing.

### Cited Findings
- Anthropic's hosted web fetch refuses URLs disallowed by `robots.txt` (listed among "Anthropic-side restrictions" under `url_not_allowed`). Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- Anthropic on showing results: "When displaying API outputs directly to end users, include citations to the original source." For reprocessed output, "display citations as appropriate based on consultation with your legal team." Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- "Website publishers might retain request data (such as fetched URLs and request metadata) according to their own policies." Opened. — [Anthropic web fetch tool docs](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool)
- EU text-and-data-mining rules (Directive 2019/790): the general exception (Article 4) needs lawful access and applies unless the rights holder has opted out in a machine-readable way. Whether a generic `robots.txt` rule counts as such an opt-out is unresolved in case law. Snippet only, vendor and legal blogs. — [shifter.io](https://shifter.io/blog/robots-txt-ai-opt-outs-reservation-signals); [recordinglaw.com](https://www.recordinglaw.com/world-laws/world-ai-copyright-laws/european-union-ai-copyright-laws/)
- The EU AI Act's copyright duties (Article 53) fall on providers of general-purpose AI models, not on users of them. Snippet only. — [recordinglaw.com](https://www.recordinglaw.com/world-laws/world-ai-copyright-laws/european-union-ai-copyright-laws/)
- Site terms work mainly as contract. In the US, one 2026 guide rates contract terms as low-risk when pages are fetched logged out, and copyright as a case-by-case fair-use question. Snippet only, vendor blog. — [joinmassive.com](https://www.joinmassive.com/blog/is-web-scraping-legal)
- Public visibility is no exemption from EU data-protection law: saved pages that contain personal data about other people still need a lawful basis. Snippet only. — [joinmassive.com](https://www.joinmassive.com/blog/is-web-scraping-legal)
- Sites do block agents that do not identify themselves: Amazon blocked Muse on 21 September 2026 for that reason. — [Wikipedia citing GeekWire](https://en.wikipedia.org/wiki/Muse_(AI_agent)) (from existing project research)

### Inferences
- A family assistant saving one page at a user's request is closer to "save page as" in a browser than to scraping. The legal exposure is small as long as copies stay in the family's own storage and are not shared outward.
- Practical rules that follow: fetch only what a user asked for or what a search for their question returned; honour `robots.txt`; send an honest user-agent string; no bulk crawling of a site; store the source URL and fetch time with every saved copy (the provenance record from section 4 does this); show the source when quoting; do not pass saved full pages to people outside the family.
- Paywalled or logged-in content is where site terms bite. That is one more reason to leave logged-in browsing out of a first version.
- This is not legal advice, and the sources here are weak. If saved pages ever leave the home server (sharing, publishing), get a proper legal read.

### Gaps
- Nothing found addresses the personal-use case directly: an individual's own assistant saving full copies for private reference. The EU private-copying exception and the "temporary copies" rule were not researched.
- Belgian law specifically was not researched.
- No primary legal source was opened for this section; everything except the Anthropic lines is from search summaries of blogs.
