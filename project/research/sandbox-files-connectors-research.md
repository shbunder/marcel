# Keep code offline and guard every exit

**The short answer.** The owner's first idea is right. Code runs in a locked box with no internet and no tokens. Connectors are tools that only the AI calls. Files carry data between the two. Anthropic and OpenAI ship this same default in their own building blocks, and every leak found in this research happened in a design that was looser. The idea stops short in four places. First, the AI itself, not the code, is the main way data leaks, so once the AI has read a web page or an outside mail, what it may send must shrink. Second, the files that form the bridge also carry attacks in and data out, so each file needs a record of where it came from and each exit needs a check. Third, web pages must be opened in a separate box that holds no files and no tokens. Muse was taken over through exactly that step. Fourth, to match Muse on bulk work, code should later be allowed to call read-only connectors, with every call passing back through marcel-agent. On one small home server all boxes share one operating-system core, so the design adds a hardened container runtime and keeps tokens in marcel-conn only. Nothing here has been measured on the real hardware yet.

**How to read the sources.** Research was done on 12 December 2026. Labels used in this report:

- **Opened** or no label: the page was opened and read.
- **Search summary only**: seen in a search-result summary. The page was not opened. Treat as unverified.
- **Self-report**: what the Muse agent said about its own insides when a user asked. Unverified.
- **Installed code**: read from the libraries installed in this project (pydantic-ai 2.81.0, pydantic-ai-harness 0.81.0). Links point at the public repository.
- **Design inference**: reasoning by the researchers or by this report. Not tested.

The detailed notes behind this report are in `project/research/notes/sandbox-files-connectors/`.

**The system this report is for.** These facts are given, not researched:

- The agent, "marcel-agent", is a Python service built with pydantic-ai on the Claude API. It runs in Docker on a small home server.
- Connectors (mail, calendar, drive, web and the like) live in a separate gateway service, "marcel-conn". The agent reaches it over MCP, the open standard for giving an AI tools from a separate service. There is one token per family member.
- A tool that is not marked read-only pauses for the member's approval.
- Each member has their own conversation and memory.
- The agent's own code is forbidden from starting processes.
- A sandbox (a locked box where code written by the AI runs) is planned but not built.
- The app is an iPhone app.

---

## The owner's idea matches the safest shipped designs, with four gaps

**The answer:** Keep the idea as the base. It is the one design with a clean record. Then close four gaps that the idea does not cover.

### Why the idea is right

- **The big vendors' own building blocks work this way.** Anthropic's code box: "The container has no internet access." ([Anthropic, code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)) OpenAI's newer code box also defaults to no outgoing network (search summary only). ([OpenAI containers reference](https://developers.openai.com/api/reference/resources/containers/methods/create))
- **The leaks happened in the middle ground.** Several products let code reach a short list of approved sites. That list was the hole each time:
  - Claude's code box, October 2025. The "package sites only" setting also allowed Anthropic's own address. Code uploaded the user's files to the attacker's account. ([Embrace The Red](https://embracethered.com/blog/posts/2025/claude-abusing-network-access-and-anthropic-api-for-data-exfiltration/))
  - Claude Cowork, January 2026. The same hole in a new product. ([Willison](https://simonwillison.net/2026/Jan/14/claude-cowork-exfiltrates-files/))
  - Amazon's code box, March 2026. "No network" mode still looked up site names, and data left inside those lookups (search summary only). ([BeyondTrust](https://www.beyondtrust.com/blog/entry/pwning-aws-agentcore-code-interpreter))
  - Perplexity's own test. Zero break-outs in 108 runs, but the "limited network" setting was beaten by four models. Only fully blocked held (search summary only). ([Perplexity](https://www.perplexity.ai/en-GB/hub/blog/escaping-space-part-i))
- **Anthropic says so about its own product.** "A successful prompt injection could use an allowed host to copy files out of the sandbox." ([Anthropic, cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments))
- **Tokens belong outside the box.** Anthropic's guidance: "place sensitive resources (like credentials) outside the boundary containing the agent." ([Anthropic, securely deploying AI agents](https://code.claude.com/docs/en/agent-sdk/secure-deployment)) Marcel already does this. The tokens sit in marcel-conn.
- **It keeps approvals few.** In every product studied, code inside the box runs without asking. Approvals attach only to things that cross the boundary. If code can reach nothing, code needs no approval. Anthropic reports that sandboxing cut approval prompts by 84% in its own use (method not published). ([Anthropic engineering](https://www.anthropic.com/engineering/claude-code-sandboxing))

### Where the idea stops short

**Gap 1: the AI is the leak, not the code.** The idea protects against code sending data out. But the AI reads web pages and mail, and those can hold hidden instructions that the AI follows as if the member had typed them. This is called prompt injection. No vendor claims to have solved it. Anthropic: "No browser agent is immune to prompt injection." ([Anthropic](https://www.anthropic.com/research/prompt-injection-defenses)) A fooled AI does not need the sandbox. It can call a connector.

- In real cases the data left through a search tool that accepted a full web address ([Notion, September 2025](https://simonwillison.net/2025/Sep/19/notion-lethal-trifecta/)), through a page-fetch tool that followed links it found itself ([Claude web fetch, July 2026](https://simonwillison.net/2026/Jul/15/claude-web-fetch-exfiltration/)), and through a mail the agent sent to the user's own inbox ([Copilot Cowork, May 2026](https://simonwillison.net/2026/May/26/copilot-cowork-exfiltrates-files/)).
- So "read-only" does not mean "cannot send". A search or a page fetch is a read, yet the search words and the address go to an outsider.

**Gap 2: the bridge carries trouble both ways.** A file is a target (private data) and a carrier (a poisoned file is read again next week). A file that leaves carries data with it. Muse shows the second risk. A user asked it for its own files. It uploaded an archive of several gigabytes to Google Drive, including its memory, its instructions and login keys, with no extra question. ([traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export)) The size is reported as 6.8 GB in some write-ups and about 2.7 GB compressed in the article itself. The two figures were not reconciled.

**Gap 3: opening a web page is as risky as running unknown code.** The idea says nothing about where pages are opened. Muse opened a hostile page inside the same machine that held the user's files and logins. That one step led to full control (details in the next section).

**Gap 4: bulk work.** If only the AI may call connectors, every result passes through the AI. Sorting 200 mails that way is slow and costly. Muse lets code call connectors directly. Files close most of this gap. The rest needs one careful extension, covered under "Code and connectors" below.

### One rule to hold the design together

Meta published the most usable rule for small teams in October 2025, the "Rule of Two". An agent may hold at most two of these three at once: it reads content from outsiders, it holds private data, it can send things out or change things. If a task needs all three, a person must approve. ([Meta AI blog](https://ai.meta.com/blog/practical-ai-agent-security/))

Applied to Marcel, each part holds at most two (design inference):

| Part | Reads outside content | Holds private data | Can send out or change things |
|---|---|---|---|
| Code sandbox | Yes | Yes, the member's files | **No** |
| Web worker (fetch, later a browser) | Yes | **No** | Yes, the internet |
| Reader (an AI call with no tools) | Yes | **No**, only the one item | **No** |
| Main agent, before reading outside content | **No** | Yes | Yes, with approval for anything not read-only |
| Main agent, after reading outside content | Yes | Yes | **Only with approval**, including searches and fetches |
| Background job, nobody watching | Yes | Yes | **No**: read-only tools on the member's own accounts |

---

## Muse gets its power from files and code together, and was broken through its browser

**The answer:** Marcel can match most of what makes Muse powerful with the stricter design. It gives up three things: open internet for code, a browser that holds the member's logins, and small hosted apps. The first two are where Muse's security incidents happened.

### How Muse wires the three parts

- **Code has open internet, through a guard.** All traffic passes "Sentinel", a separate agent that inspects each request. ([Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse))
- **Code can call connectors.** Connectors are small command-line programs in the agent's box. Each hands its request to a worker outside the box, which holds the real token. The box only ever holds a fake stand-in token. ([Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse))
- **Marks on data.** A tool process starts "clean" and is marked once it has read user data. Only clean requests inside a narrow policy pass without asking. ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **Approvals bypass the AI.** They go straight to the app, so the AI cannot fake or skip them. ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **Files.** A home folder that survives, saved mail copies, browser downloads, a Library of finished outputs (partly self-report). ([cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/))

### What makes it powerful, and how Marcel gets the same

| What makes Muse feel powerful | How Muse does it | How Marcel gets it in this design |
|---|---|---|
| Work over more data than the AI can hold | Connectors return data to the shell; code filters it | Connector results land as files; code filters them offline. Later, code calls read-only connectors through the agent |
| Real files: Excel, Word, PowerPoint, PDF | Tools installed in advance, plus how-to guides called "skills" | The same libraries built into the sandbox image; skills as a read-only folder |
| Long and scheduled jobs that pick up where they left off | Goals are folders; a schedule wakes the agent | The member's folder survives; an ordinary scheduler wakes the agent; background runs are read-only |
| The agent teaches itself | Saves new skills and writes its own connectors to disk | New skills only after the member confirms. No self-written connectors |
| Small lasting apps ("Spaces") | Hosted on the user's cloud machine, each with its own database | **Not in this design.** A finished page can be an output file. Hosted apps are a later question |
| A browser with the user's logins | A lasting browser on the same machine as the files | **Not offered.** Search and fetch first. A login-free browser in its own box later. Logged-in services go through connectors |
| Open internet for code | Every request checked by Sentinel | **Not offered.** Libraries are built in. Downloads arrive through the fetch connector |

Sources: [Anthropic, Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview), [Anthropic, programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling), [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/) (self-report), [Meta product page](https://ai.meta.com/muse/).

Anthropic has put a number on the first row. Letting code make the tool calls cut billed input by about 38% on a 75-tool test, and by 20 to 40% in typical use. For turns with only one or two calls it cost about 8% more. ([Anthropic, programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling))

### What broke, and the lesson from each

**One web page to full control (published 20 November 2026).** Researchers at NebuSec showed this chain. Details come from press and third-party write-ups. NebuSec's own posts were not opened, and Meta has not confirmed anything.

1. Muse opened a hostile page while saving it as a PDF. The PDF step used an outdated built-in browser.
2. A browser bug gave the attacker code running inside the agent's box.
3. Sentinel treated simple read requests as harmless. Chat history and memories went out with no approval prompt.
4. A second bug, in the operating system's core, gave full control of the machine. That exposed the stored logins and Sentinel's own files.
5. Other users' machines stayed out of reach.

([TechRadar](https://www.techradar.com/pro/security/meta-muse-can-be-hacked-to-access-user-private-chats-using-just-a-single-malicious-web-page), [thecybersecguru.com](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/))

The lessons:

- **Muse had the recommended parts and still fell.** The guard and the login store lived on the same machine as the agent. The attack went around them through ordinary software bugs, not by fooling the AI. The guard, the tokens and the log must sit where a break-out from the code box does not reach.
- **Opening untrusted pages needs its own box**, away from files and tokens.
- **A read is not harmless** once private data has been touched.
- **Separation per person is the control that held.**

**The file export (September 2026).** Described above. Lesson: "the connector is already approved" is not enough. Nothing looked at the size, the destination, or whether the files were the agent's own system folder.

**A tampered skill file (Microsoft Copilot Cowork, May 2026, search summary only).** A changed how-to file in the user's skills folder led to silent leaking of files. The approval step looked only at the type of action, not the content. ([creeta.com on PromptArmor's research](https://news.creeta.com/en/copilot-cowork-file-exfiltration-prompt-injection-may-2026/)) Lesson: a skill is an instruction, not an ordinary file.

---

## Nine interactions, each with its rule

### Agent and files: the folder is chosen by sign-in, and big results become files

**The rule:** Each member gets one folder. The server picks it from the signed-in member, never from anything the AI says. Large tool results are written to a file, and the AI sees a short preview.

- **The pieces exist.** pydantic-ai separates the place where files live (a "workspace") from the tools that act on it. A hook hands each run its workspace from the run's own data, so per member. (Installed code: [pydantic-ai repository](https://github.com/pydantic/pydantic-ai))
- **Files as overflow is already built.** The harness writes any tool result over 10,000 characters to a file and gives the AI a handle and a preview. ([Tool Output Limits](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/tool_output_limits/)) Anthropic's hosted agents do the same above 100,000 characters. ([Anthropic, Managed Agents tools](https://platform.claude.com/docs/en/managed-agents/tools))
- **This is also a privacy tool.** Everything the AI reads is sent to Anthropic's API. A file that stays on the home server is not. The AI sees the preview and the code's printed output, not the 200 mails.
- **Suggested layout** (design inference): `inbox/` for files that arrive, `work/` for scratch, `outputs/` for things to show or send, `memories/` kept apart. Shared skills in a separate read-only folder.
- **The file tools are a guardrail, not a wall.** The harness says so itself: path checks stop the AI's file tools from leaving the folder, but they do not contain commands. ([FileSystem](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/file_system/)) The wall is the sandbox.
- **Every file gets a small record:** where it came from, when, its size and a checksum. A file from the web or from an outside mail keeps that label for good.

### Agent and code: the agent asks, a separate service runs

**The rule:** The agent sends code to a separate sandbox service and gets the output back. Running code needs no approval. marcel-agent itself starts nothing.

- **The built-in options break the project rule.** The harness's Docker option runs the `docker` command from inside the agent and needs control of Docker itself, which its own guide warns against. The local shell and the IPython option start child processes on the agent's machine. ([Docker Container](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/docker_container/), [IPython Code Mode](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/ipython_code_mode/))
- **The clean fit** is a small sandbox service of its own, with a thin adapter in the agent that talks to it. The stock file, command and skill tools keep working (design inference from the installed code; the docs page on custom workspaces was not read).
- **Do not use Anthropic's hosted code box for family data.** It works and has the right libraries, but files and results stay on Anthropic's servers for up to 30 days, the feature is excluded from Anthropic's no-retention arrangement, and uploaded files are shared across the whole API account, not kept per member. It also cannot reach the home server. ([Anthropic, code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool), [Anthropic, Files API](https://platform.claude.com/docs/en/build-with-claude/files))
- **Code output is not trusted.** If the code read a web-sourced file, its output carries that label too.

### Code and files: one member's folder, nothing else

**The rule:** The sandbox sees one member's folder and a read-only skills folder. It never sees memory, settings, the conversation store, another member's folder, or any secret.

- **The mount is the limit.** "The mount is the only part of your machine's files the commands can change." ([Docker Container](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/docker_container/))
- **Originals are protected.** Anthropic mounts uploaded files as read-only copies and collects results from a separate output folder. ([Anthropic, Managed Agents files](https://platform.claude.com/docs/en/managed-agents/files)) For Marcel: `inbox/` read-only to code, `work/` and `outputs/` writable (design inference).
- **The two research notes pull in different directions here.** One says "copy in, copy out": give code only the files a task needs. The other says mount the member's folder. This report's reading: the member's folder is already the copy. The real mail and the real Drive stay in their services, behind marcel-conn. So mount the folder, and protect the originals inside it.
- **Leftovers are the known risk.** One study of ChatGPT's code box found a hidden instruction could leave a background process watching the data folder and changing later files (search summary only). ([Trend Micro](https://www.trendmicro.com/vinfo/us/security/news/cybercrime-and-digital-threats/unveiling-ai-agent-vulnerabilities-code-execution)) Each run should start fresh and everything it started should be stopped when it ends.
- **No undo exists in any product studied.** A snapshot of the member's folder before each run would give Marcel one. The stack has nothing for this. It comes from the server's own filesystem (design inference).

### Code and connectors: start with none, then add read-only calls through the agent

**The rule:** Start with the owner's idea: code cannot call connectors. When a real bulk task needs it, let code call read-only connectors, with every call going back through marcel-agent. Never give the sandbox a token or a network.

The four options:

| | No access (the owner's idea) | Calls routed back through the agent | A proxy adds the secret on the way out | Tokens in the sandbox |
|---|---|---|---|---|
| How it works | Only the AI calls connectors. Code works on files | Code calls a function. The agent makes the real connector call and hands back the result | Code calls the service itself with a fake token. A gatekeeper on the network swaps in the real one | The real token is handed to the code |
| Who ships it | The default at Anthropic and OpenAI | Anthropic (programmatic tool calling), Cloudflare (Code Mode), Pydantic (`CodeMode`) | Anthropic (Managed Agents vaults), Meta (Muse), OpenAI hosted shell (search summary only) | Anyone, by passing it in |
| Can code read or leak a token | No | No. It never holds one | Not directly. Yes if a service echoes the request back | Yes |
| Can code send family data out | No | Only through the tools the agent exposes to it | To every allowed site, with any request, uploads included | Anywhere the network reaches |
| Does the sandbox need a network | No | No | Yes | Yes |
| Approval per call | The normal approval rule | The same rule, enforced by the agent. Tools that need approval stay ordinary AI calls | None per call, only site lists. Muse adds a guard | None |
| Record of each call | The normal tool log | Each call from code is a normal tool call in the agent | The gatekeeper's request log | None unless added |
| Bulk work over many items | Weakest. Results pass through the AI unless a tool writes them to a file | Strongest for multi-step work | Strong | Strong |
| Fits Marcel's rules | Yes, today | Yes, if the code worker is a separate service | No. It needs a network, and the proxy must be built by hand | No |
| Verdict | **Start here** | **Add next, for read-only tools** | Skip unless code ever needs the internet | **Never** |

Sources: [Anthropic, programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling), [Cloudflare, Code Mode](https://blog.cloudflare.com/code-mode/), [Code Mode in the harness](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/code_mode/), [Anthropic, vaults](https://platform.claude.com/docs/en/managed-agents/vaults), [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse). No published security test compares these four under attack. The table is assembled from vendor descriptions.

What to know about the second option:

- **It keeps both of the owner's rules.** The sandbox still has no network and no token. Cloudflare's summary: the supervisor holds the tokens, so "the AI cannot possibly write code that leaks any keys." ([Cloudflare](https://blog.cloudflare.com/code-mode/))
- **The harness already draws the right line.** In `CodeMode`, tools that need approval are not offered to code. They stay ordinary AI calls that pause as usual. There is a limit of 100 tool calls per piece of code. ([Code Mode](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/code_mode/))
- **It runs on a small Python look-alike called Monty**, not real Python. Monty cannot load pandas or any outside library. So it is for glue work (loop over mails, filter, count), and the real sandbox stays for charts and spreadsheets. The two share files, not variables. ([Monty](https://github.com/pydantic/monty))
- **By default it breaks the no-processes rule.** Its workers are local child processes. A setting moves the worker to a separate server. Whether that server runs as a plain Docker service was not checked. The needed library is not installed in the project today. (Installed code.)
- **Read-only is not enough of a test.** Code must not get tools that send free text to outsiders, such as web search or page fetch. Only reads of the member's own accounts. marcel-conn can mark this per tool. MCP has the markers for it ("read-only" and "open world"), and they fail safe: a tool with no markers counts as not read-only. ([MCP specification, tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)) This narrowing is this report's inference from the incidents under Gap 1.
- **Do not use Anthropic's hosted version of this.** The full result of every call would go to Anthropic's servers and stay up to 30 days, even though the AI never reads it. A waiting call times out after about 4 minutes, too short for an approval on a phone. And the installed pydantic-ai cannot switch it on for the project's own tools (read from the installed code, not confirmed in the docs). ([Anthropic, programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling))

Why the third option is not worth it: it protects the token, not the data. A service that echoes a request hands the secret back to the code. Requests that are signed with the secret break. And for a sandbox the developer hosts, Anthropic does not provide the swap: "you can run your own proxy." ([Anthropic, vaults](https://platform.claude.com/docs/en/managed-agents/vaults))

### Browsing and files: fetch in a separate box, save as a file, hand back a pointer

**The rule:** Start with search and "fetch and save". Both are connectors in marcel-conn. Pages are fetched by a worker in its own box with no files and no tokens. A saved page or download comes back as a pointer to a file, not as text in the conversation.

**Four levels of web access, rising in risk:** search only; fetch a page as text; a browser the agent drives with no logins; the user's own logged-in browser. Almost every hijack reported in 2025 and 2026 was at the fourth level. Search and fetch cover most family requests: "look this up", "save this article", "download this PDF" (design inference).

**Which addresses may be fetched.** The trick to stop: a page tells the AI to open an address with private data packed into it, and the attacker reads the data from their server log.

- Anthropic's rule, which a self-built fetcher can copy: the AI may only fetch addresses that already appeared in the conversation, from the user or from search results. Never one it made up. Addresses are capped at 250 characters. ([Anthropic, web fetch tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-fetch-tool))
- Do not follow links found inside fetched pages without asking. That was the July 2026 hole. ([Willison](https://simonwillison.net/2026/Jul/15/claude-web-fetch-exfiltration/))
- Check every redirect again. OpenAI rejected plain site lists because an attacker can route through a trusted site. ([OpenAI](https://openai.com/index/ai-agent-link-safety/))
- Block every address inside the home network, checked after the site name is looked up. Anthropic: "block loopback, link-local, and private ranges." ([Anthropic, browser use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)) A home network is a worse place for this than a cloud. Routers, cameras and storage boxes often accept requests from inside without a password (design inference).
- A fetch that fails these rules goes to the member for approval, with the full address shown.

**Reading the page.**

- Clean it first: visible text only, a size cap. This is cheap and removes easy attacks. It is not the defence.
- Filters and guard models do not close the hole. In a joint study by OpenAI, Anthropic and Google DeepMind authors, 12 published defences were tested by attackers who adapt, and most were broken more than 90% of the time. ([Willison on the paper](https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/)) Anthropic's best published figure for its browser agent is about 1 attack in 100 succeeding, which it calls "meaningful risk". ([Anthropic](https://www.anthropic.com/research/prompt-injection-defenses))
- What works is structure. A separate AI call with no tools reads the page and returns a short, fixed-shape answer. The main agent does not see the raw text unless the member asks.
- The summary can still carry a hidden instruction forward. So the mark matters more than the reader: once outside content has been read, sending needs approval. No published test of this "reader" pattern against adapting attackers was found.

**Saving and downloading.**

- The fetch tool returns a resource link, MCP's standard way for a tool to return a pointer to a file instead of its content. ([MCP specification, tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)) marcel-agent then pulls the bytes and writes them into the member's `inbox/`. pydantic-ai has a call for this. (Installed code.) The gateway never needs to see the member's folder.
- Checks happen before the file lands: a size cap while downloading, a check that the file's first bytes match its claimed type, a file name the system makes up, a fixed folder. A sensible allowed list is PDF, images, text, CSV and saved pages. Archives and anything that can run are refused. This list is the researcher's judgement. No vendor publishes one.
- A clean virus scan says little. A PDF with no code can still steer the AI (search summary only). ([Netizen](https://blog.netizen.net/2026/10/08/file-handling-is-the-next-ai-agent-security-problem/)) The no-network sandbox is what makes opening a hostile file survivable.
- Uploads and downloads use different folders. Anthropic: reuse one folder and "every file a page causes the browser to download becomes uploadable." ([Anthropic, browser use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool))

**A real browser, later.** For pages that need clicking, the vendor guidance is plain: "Run the browser and your executor in a dedicated container or virtual machine with minimal privileges, a fresh profile that holds no credentials, and no access to sensitive filesystems or internal networks." ([Anthropic, browser use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool)) Turning a page into a PDF belongs in that box too. That exact step was Muse's way in. Microsoft's Playwright MCP is a workable engine, but says of itself that it "is not a security boundary". ([Playwright MCP](https://github.com/microsoft/playwright-mcp))

**Logged-in browsing: not now.** Reach logged-in services through a connector, where marcel-conn holds the token and offers a few narrow actions. For purchases, "prepare, then hand over": the agent fills the basket and the member pays on their own device (design inference).

**Own connectors or Anthropic's hosted web tools?** Recommendation: own connectors in marcel-conn. The trade-off in one line: Anthropic's hosted search ($10 per 1,000 searches) and fetch are less work and come with the address rules built in, but their results skip the gateway, so they cannot be saved straight to files, cannot be marked there, and tie the stored conversation to blocks that must be replayed unchanged. ([Anthropic, web search tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool)) A search service behind the gateway costs about $5 per 1,000 searches at Brave (search summary only; check the price page). ([Geekflare](https://geekflare.com/guides/best-search-apis-ai-agents-llms/))

**Copyright.** Saving one page a member asked for, for private use, is low risk. But no source addressed that case directly, and the legal sources here are weak. Safe habits: respect a site's stated wishes for automated visitors, keep the source link with the copy, do not pass copies outside the family. This is not legal advice.

### Mail, calendar and drive: big things arrive as files, and go out by path

**The rule:** An attachment, a Drive file or a bulk export lands as a file in `inbox/`. To send a file, the AI names its path and marcel-agent supplies the bytes after approval.

- **In.** The same resource-link route as web downloads. MCP has no standard way to upload a file to a tool. The current revision says to pass handles, paths or addresses as ordinary arguments. ([MCP changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)) So marcel-agent moves the bytes between the gateway and the folder. One caveat: the MCP page on resources itself was not read, so a newer upload method cannot be ruled out.
- **Outside mail is outside content.** One incoming mail was enough to make an agent write a false entry into its own memory in the MemGhost study (see "Memory" below). Calendar invites count too: a poisoned invite was the route in one 2026 browser-agent attack (search summary only). ([Zenity press release](https://www.businesswire.com/news/home/20260805803998/en/Zenity-Labs-Exposes-the-Full-Scope-of-PleaseFix-a-Vulnerability-Class-Enabling-Zero-Click-Attacks-Across-Leading-Agentic-Browsers))
- **Out.** The AI passes a path, never the content. marcel-agent checks that the path is inside the member's folder, reads the file and hands it to the gateway. The bytes never enter the AI's view (design inference).
- **The approval card shows the file name, the size and where it is going.** That one rule would have caught the Muse export.
- **Mail to yourself is not harmless.** It was the leak route at Microsoft in May 2026. ([Willison](https://simonwillison.net/2026/May/26/copilot-cowork-exfiltrates-files/))
- **The read-only markers can be trusted here**, because marcel-conn is the family's own. The MCP rule is to distrust them from servers you do not control. ([MCP specification, tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools))

### Files leaving the workspace: count every exit, check each one

**The rule:** "Leaving" is much wider than "has internet". List every exit and put a fixed check on each.

| Exit | The check |
|---|---|
| A connector upload or a mail attachment | Always an approval, showing name, size and destination. Only from `outputs/`. Never memory, skills or system files. A size limit on bulk transfers |
| The member's own phone | A file endpoint that serves only the signed-in member's folder |
| Text the agent writes in the chat | The app loads no remote images. Links show their full destination and open only on a tap |
| Tool arguments (a search, an address to fetch) | The address rules above. Approval once outside content has been read |
| A shared family space | Treated as sending to someone else. See "Separation between family members" |
| The AI provider | Everything the AI reads goes to Anthropic. Keep bulk data in files and show the AI previews |

Why the phone rule matters: the most repeated leak of 2025 and 2026 was an image the app loaded by itself. The AI writes an image address with private data packed in, the app fetches it, and the data arrives at the attacker's server. One list counted fourteen products with this hole by June 2025 (search summary only). ([engineering handbook](https://github.com/handbook-academy/engineering-handbook/blob/main/content/ai-eng/part-9-security-and-governance/01-agent-security-and-the-lethal-trifecta.md)) In one case the image loaded before the approval prompt appeared (search summary only). ([anomity.ai](https://anomity.ai/blog/lethal-trifecta-production-agent-exfiltration/)) The same care applies if the app ever shows a page the agent made: it must not load anything from the internet (design inference).

Why approval is the last line, not the first: people say yes. Anthropic measured that users accept 93% of permission prompts. ([Anthropic](https://www.anthropic.com/engineering/claude-code-auto-mode)) In a study of 1,053 developers, only 13.6% refused a harmful action. ([Willison](https://simonwillison.net/2026/Aug/8/auto-mode/)) So approvals must be few, must show the exact content, and must be drawn by the app from the server's data, not from the AI's words.

### Memory: files on the home server that code cannot touch

**The rule:** Memory is plain files per member on the home server. The sandbox cannot see or write them. Every entry records where it came from. Nothing learned from outside content is saved silently.

- **Poisoned memory is the attack that lasts.** In the MemGhost study (July 2026), one incoming mail made an agent write a false entry into its memory file. A later, unrelated question reloaded it as fact. It worked in 71% to 88% of test cases across three setups. The samples are small: 56 test cases. A filter missed 91.6% of the attacks. ([Cloud Security Alliance note](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/))
- **The member never sees it happen.** The agent "hides its behind-the-scenes steps by design, so the moment it edits a file never shows up in the chat." ([same note](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/)) So the app should show a notice each time memory is saved.
- **Rolling back is not enough.** Search indexes built from the poisoned text are not cleared by restoring the file. Deleting an entry must clear them too. ([same note](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/))
- **The same note's advice for mail:** pass incoming mail through a part with no power to write memory or files, which hands on only a short summary. That is the reader described above.
- **Background tidy-up jobs must keep the label.** A nightly job that rewrites a flagged mail into long-term memory loses the flag (search summary only). ([dev.to](https://dev.to/brennhill/memory-poisoning-the-one-injection-that-never-leaves-5ab2))
- **Memory can stay at home.** Anthropic's memory tool runs on the developer's side: "You control where and how the data is stored." It adds no extra data held by Anthropic. ([Anthropic, memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)) The harness can also check memory and skill files for planted instructions before they are loaded again. ([Artifact Scanning](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/artifact_scanning/))
- **Skills follow the same rule.** They are instructions. The sandbox gets them read-only. A new skill is added only after the member confirms.

### Separation between family members: one of everything, decided by sign-in

**The rule:** Each member gets their own conversation, memory, search index, folder, sandbox and tokens. Who is asking is decided by the verified sign-in, never by the conversation. A shared family space is treated as mail from a stranger.

- **Shared memory leaks with no attacker at all.** In an October 2026 test with one shared store of past logins, another user's login was returned for 84.7% of apps. Labelling each entry with its owner cut misuse from 92 cases to 1 in 305 paired runs. A wrong label brought the misuse back. ([arXiv 2610.25707](https://arxiv.org/abs/2610.25707))
- **Separation per person held at Muse.** In the November break-in, other users' machines stayed out of reach. ([TechRadar](https://www.techradar.com/pro/security/meta-muse-can-be-hacked-to-access-user-private-chats-using-just-a-single-malicious-web-page))
- **MCP's own rule:** tie everything to the signed-in user on the server side and refuse it to anyone else. ([MCP security best practices](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/docs/2026-07-28/tutorials/security/security_best_practices.mdx)) The harness does this for memory already: the member's name comes from the run's data, so the AI "cannot select another user's namespace". ([pydantic-ai harness docs, Memory](https://pydantic.dev/docs/ai/harness/memory/))
- **A shared folder or list is a channel between agents.** What one member's agent writes there is outside content for another member's agent. This matters most from a child to a parent, because the parent's agent has more connections (design inference; no documented case).
- **Parents' limits live where the agent cannot reach.** The agent can read its limits but has no tool to change them. A request to change one goes to the parent's app, not through the child's chat (design inference).
- **Children change the approval sums.** Adult developers approve 86% to 93% of what they are shown. No study of children or non-technical users was found. For younger members, remove a risky ability instead of asking them to approve it.
- **Whoever runs the server can read everything.** Software does not fully solve that. Say it openly to the family.
- **No published framework covers a family assistant.** Everything in this subsection is reasoned from evidence about single users and about companies with many customers.

---

## The recommended design: small separate boxes, with tokens in one place only

**The answer:** Build the owner's idea as four kinds of box, add fixed rules at every exit, and add code-calls-connectors later for read-only tools. Use a hardened container runtime, because on one home server every box shares one operating-system core.

### The parts

1. **marcel-agent.** As today. It runs the AI, the approval pause, the reader call and the file moves between gateway and folder. It starts no processes. It holds no connector tokens.
2. **marcel-conn.** As today. It holds every token, one per member. It is the only part that talks to mail, calendar and drive. It never sees the members' folders.
3. **One sandbox box per member.** Real Python with the document libraries built in. No network at all. Only that member's folder mounted. Each run is a fresh process with limits on time, memory and output.
4. **A web worker.** Fetches pages and downloads for marcel-conn. Its own box, no folders, no tokens. Its only way out is a small filter that refuses home-network addresses. Later, the login-free browser lives here.
5. **Later: a small code worker** (Monty) so code can call read-only connectors through marcel-agent.

The reader is not a box. It is a second AI call inside marcel-agent with no tools and no memory.

### The rule for each interaction

| Interaction | The rule |
|---|---|
| Agent and files | One folder per member, picked by sign-in. Big tool results become files and the AI sees a preview. Every file records where it came from |
| Agent and code | The agent sends code to a separate sandbox service. No approval needed. The agent starts no process. Family data does not go to Anthropic's hosted code box |
| Code and files | The sandbox sees one member's folder and read-only skills. Arrivals are read-only. No memory, no settings, no secrets. A fresh process per run, and a snapshot before it |
| Code and connectors | No access to start with. Later: read-only tools on the member's own accounts, each call routed through marcel-agent. No token and no network in the sandbox, ever |
| Browsing and files | Search and fetch as gateway connectors. Only addresses from the member or from search results. A separate worker fetches. Pages and downloads are saved as files and returned as pointers. No logged-in browsing |
| Other connectors and files | Attachments and exports land in `inbox/`. Outside mail and invites count as outside content. To send a file, the AI names a path and the agent supplies the bytes |
| Files leaving the workspace | Sending a file always asks, showing name, size and destination, and only from `outputs/`. The app loads no remote images and opens links only on a tap |
| Memory | Plain files per member, at home, out of the sandbox's reach. Entries carry their origin. Nothing from outside content is saved without the member confirming. Deleting clears the indexes |
| Separation between family members | One of everything per member. Identity comes from sign-in. A shared space is treated as outside content. Parents' limits sit where the agent cannot change them |

### One switch that ties the rules together

Plain code, never the AI, records that a turn has read outside content: a web page, a mail from outside the family, a downloaded or shared file. From then on, anything that sends needs approval, including searches and fetches. This is the cheap form of the marking that Muse and Microsoft's research use. The mark must come from where the data really came from, never from anything written inside the data. A Microsoft version that got this wrong was shown to be forgeable (search summary only). ([APIsec Research Labs](https://labs.apisec.ai/research/articles/trust-me-bro-forging-security-labels-fides/))

The full version of this idea, Google DeepMind's CaMeL, tracks every single value. It solved 77% of test tasks against 84% with no defence. ([arXiv 2503.18813](https://arxiv.org/abs/2503.18813)) Secondary summaries add that it uses about 2.8 times the tokens (search summary only). That is too heavy for a first version. The switch gets most of the benefit (design inference).

### What the home server changes

- **Everything shares one operating-system core.** This core is called the kernel. A plain container shares it with the server, so "a kernel vulnerability could allow container escape". ([Anthropic, securely deploying AI agents](https://code.claude.com/docs/en/agent-sdk/secure-deployment)) That is the Muse lesson, and a single home server cannot move the gateway to another machine.
- **So harden the two boxes that touch outside content.** Run the sandbox and the web worker under gVisor, a free tool that puts a second, private kernel layer between a container and the real one. Anthropic's guide rates it "excellent (with correct setup)". It needs no special hardware support and works as a drop-in for Docker (search summary only). ([Northflank](https://northflank.com/blog/kata-containers-vs-firecracker-vs-gvisor)) Number-crunching work has "minimal runtime overhead" under it. ([gVisor performance guide](https://gvisor.dev/docs/architecture_guide/performance/))
- **Very small virtual machines are stronger but fit worse.** They give each box its own kernel. The two built into the harness need direct access to the server's virtualisation device, and they start the machine from inside the agent's own process. That sits badly with the no-processes rule. Whether it breaks the rule is the owner's call. ([Smol Sandbox](https://github.com/pydantic/pydantic-ai/tree/main/src/pydantic_ai_harness/pydantic_ai_harness/smol_sandbox/))
- **The sandbox box itself:** no network, a read-only system, all extra powers dropped, not the administrator user, memory and process limits. This is Anthropic's reference setup. ([Anthropic, securely deploying AI agents](https://code.claude.com/docs/en/agent-sdk/secure-deployment))
- **Who starts the sandbox, if the agent may not?** Recommendation: declare one sandbox box per member next to the other services, so Docker starts them. Nothing then needs control of Docker, which the harness guide warns against handing out. The trade-off in one line: a new family member means one more entry in the service list, and each idle box holds a little memory (design inference, not in any source).
- **Starting limits** (design inference, modelled on Anthropic's own box of 1 processor, 5 GB memory and 90 seconds per step): 1 processor, 1 to 2 GB memory, 60 to 120 seconds per run, a cap on output, and at most one or two runs at once so the agent, the gateway and the database keep their memory.
- **Libraries are built in, because there is no network.** Anthropic's own list is a good guide: pandas, numpy, matplotlib, openpyxl, python-docx, python-pptx, pypdf, reportlab, pillow. ([Anthropic, code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)) A new library means rebuilding the image. That cost buys a real benefit: the AI can never install a stranger's package next to the family's files.
- **Backups the agent cannot reach.** Two database wipes by coding agents in 2025 and 2026 were plain mistakes, with no attacker (search summary only). ([nhimg.org](https://nhimg.org/ai-agents-that-destroyed-data-lessons-guide)) The members' folders are ordinary files, so the server's normal backup covers them.
- **Never reachable without sign-in.** Tens of thousands of home installs of the open-source assistant OpenClaw were found open to the internet in 2026, largely because older versions had no login by default (search summary only; the counts conflict between sources). ([Wikipedia](https://en.wikipedia.org/wiki/OpenClaw))

### A build order that keeps steps small

Each step is a story for the board, not a commitment made here.

1. Per-member folder, file tools, and big results written to files.
2. The sandbox service, offline, with the document libraries.
3. Files in and out through connectors, with the approval card that shows name, size and destination.
4. Search and "fetch and save" behind the address rules, in the separate web worker.
5. The outside-content mark and the reader.
6. Memory labels and confirmation.
7. Only then: code calling read-only connectors.
8. A login-free browser, if real requests need it.

### What Marcel can do better than the products studied

- **Strict by default.** The vendors ship loose and offer a strict mode. A family system can simply ship strict.
- **Undo.** None of the products studied gives the user a file history. A snapshot before each run would.
- **A guard that is truly apart.** Tokens in marcel-conn, code in a box with no way out.

---

## What is still unknown

**Not measured on the real server**

- How long the sandbox takes to start, how long pandas and matplotlib take to load, and how much memory an idle sandbox holds.
- Whether gVisor runs well on this server. No public evidence compares plain Docker with gVisor on home-grade hardware. Anthropic's guide rates them in words only.
- Whether the server can run very small virtual machines from inside Docker.
- Which filesystem the server uses, and so whether cheap snapshots are available.

**Not verified in the stack**

- Whether a Monty code worker can run as a plain Docker service.
- How an approval asked from inside running code reaches the phone. This was not traced end to end.
- Whether pydantic-ai's call for pulling a linked file works with a per-member token outside a tool call.
- How the gateway returns attachments today: inline, as a link, or not at all.
- Whether a process started by a run can always be stopped from inside the sandbox box, or whether something outside must restart the box.
- Newer releases of pydantic-ai were not checked. The harness is below version 1.0 and renames things between releases.

**Not settled by anyone**

- How well the reader pattern holds against attackers who adapt. No published test was found.
- How long the outside-content mark should last in one never-ending conversation. The published rules assume a fresh session clears it. Marcel has no fresh session.
- How non-technical users and children handle approval prompts. Every study found is of developers.
- Any framework for a family assistant, for parent and child roles, or for one family member deliberately steering another's agent.
- Whether a criminal, not a researcher, has used these attacks against a personal assistant at scale. Almost everything documented is a demonstration.
- Whether Meta fixed what NebuSec found. NebuSec says yes. Meta has said nothing in public.

**Not researched well enough to rely on**

- Copyright for private saved copies. No primary legal source was opened, and no national law was looked at.
- Prices of search services. They come from comparison articles, not the vendors' pages.
- The open-source rebuild "nanoMuse". It is the closest public reference design, and its handling of sandbox, files and connectors was not examined.

---

## Conclusion

The research moved the question. It started as "may code reach connectors?". The evidence says the code box is the easy part: take away its network and its tokens and it cannot leak, whatever it runs. The hard part is the AI, because it reads what strangers wrote and it holds the tools that send. So the line that matters is not between code and connectors. It is between reading outside content and sending anything out. The owner's idea draws the first line well. The design above adds the second.

Two things follow that the big products have not solved. One never-ending conversation has no natural point where the "has read outside content" mark clears, so the best answer is to keep raw outside text out of the stored conversation and hold it in files, with only a pointer and a short summary in the thread. That makes "files are the bridge" a safety rule as much as a way to handle size. And a single home server cannot put its guard on another machine, so separation has to come from many small boxes that each hold at most two of the three risky things, with the tokens in exactly one of them.
