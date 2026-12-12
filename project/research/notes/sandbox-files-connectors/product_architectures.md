# How shipping personal agents wire together the agent, its files and its code runner (state as of 12 December 2026)

Reading guide for the report writer:

- Research was done on 2026-12-12. It builds on `muse_capabilities.md` and `dots_duet_comparison.md` and does not repeat them. It goes deeper on three things: where code runs, what happens to files, and how connections (mail, calendar, drive, web) reach the code and the files.
- Confidence labels, same as the earlier notes: **Official** = the vendor's own page, opened and read. **Third-party** = a blog, guide or security write-up that I opened. **Snippet only** = seen in a search summary, page not opened; treat as likely, not confirmed. **Self-report** = what the Muse agent said about its own insides; unverified.
- Terms, defined once:
  - **Sandbox** = a locked-down place where the agent's code runs, so a mistake or attack cannot reach the rest of the system.
  - **VM** = virtual machine, a whole private computer in the vendor's cloud. **Container** = a lighter locked box inside a machine.
  - **Egress** = network traffic leaving the sandbox for the internet.
  - **Allow-list** = a list of sites the sandbox may reach; everything else is blocked.
  - **Connector** = a link to a service such as Gmail or Google Drive. **MCP** = the open standard most vendors use for connectors.
  - **Placeholder (or surrogate) credential** = a fake stand-in for a password or key. The code only ever holds the fake. A gatekeeper on the network swaps in the real one as the request leaves.
  - **Prompt injection** = hidden instructions in a web page, email or file that trick the agent into doing something the user did not ask for.
  - **Exfiltration** = private data being sent out to someone who should not have it.
- Two products named in the brief have changed since older write-ups. "ChatGPT agent mode" is retired; OpenAI's help page now says "ChatGPT agent mode is no longer available" and points to "ChatGPT Work". Claude Cowork's current official safety page describes a cloud environment, while January 2026 teardowns describe a VM on the user's own Mac. Both are flagged below.

## 1. Can code in the sandbox reach the internet? Is egress off, allow-listed or open, and who controls the list?

### Takeaway
There are three patterns. Developer building blocks default to **no internet at all** (Anthropic's code execution tool, OpenAI's code interpreter and hosted shell). Chat apps offer a **short allow-list of package sites** that the user or an admin can widen (claude.ai, Claude Managed Agents "limited" mode). The always-on personal agents give the code **open internet through a gatekeeper** that inspects every request (Muse's Sentinel) or behind a single on/off switch (dots). Every vendor that allows any egress also warns that an allowed site can be used to leak files.

### Cited Findings

Muse (Meta)
- All traffic from the agent's box goes through a forward proxy to Sentinel. Sentinel is a separate agent that runs outside the box and is the only thing that can approve connector actions and outgoing traffic. — Official: [Meta, "How We Built Safety Into Muse"](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- Sentinel looks at each request at two levels: the destination (hostname, the IP address it resolves to, port, protocol) and the content (HTTP method, path, decoded request). It also blocks public hostnames that resolve to private infrastructure. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- "Tainted egress": each tool process starts "clean" and is marked "tainted" by the operating system kernel once it has read user data. Only clean requests that match a narrow policy pass without asking. Tainted requests go to the normal approval flow. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse); [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1)
- Meta does not publish which destinations are auto-allowed or who maintains that list. — Official page read; absence noted: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- The user widens access through approval cards: Allow once, Allow for this task, Allow for this site, Always allow, Deny. Two global defaults exist, one for connectors and one for web: "Always ask" or "Ask for some actions" (default). — Third-party: [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial)
- Inside the box, DNS answers are synthetic addresses in the 198.18.0.0/15 range and TLS traffic is opened and re-signed with a certificate installed per machine. This is how the gatekeeper can read encrypted requests. — Third-party, reported by a repository of black-box probes, not independently checked: [sys-dissect](https://github.com/sys-dissect/meta-muse-sandbox-architecture)
- The weakness found in November 2026: reads were classified only by HTTP method (GET, HEAD, OPTIONS with no body) and content checks looked at the shape of data, not where it came from. A researcher sent conversation history and memories to an outside server with no approval dialog. — Third-party: [thecybersecguru on NebuSec](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/)
- An optional Tailscale route lets the agent reach services on the user's home network. It is described as outbound-only with destination approval. — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)

Anthropic
- Code execution tool (the developer building block): "The container has no internet access, so Claude can't download packages at runtime". Listed as "Internet access: Completely disabled for security". — Official: [Code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)
- Skills on the API inherit that: "No network access" and "No runtime package installation". — Official: [Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- claude.ai (the chat app) has four settings: off; package managers only; package managers plus domains you name; all domains except a legal blocklist. Individual plans: the user sets it. Team and Enterprise: the owner sets it. Team default is package managers only. New Enterprise organisations default to network off. The approved list covers Anthropic's API, GitHub, npm and Yarn, PyPI, crates.io and Ubuntu archives. — Official: [Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)
- The same page warns that the egress switch does not cover connectors: "network communication remains possible through those connections regardless of the network egress setting." — Official: [Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)
- Claude Managed Agents (Anthropic's hosted agent service for developers) has two modes. `limited`: only hosts in `allowed_hosts`, plus two optional switches, `allow_package_managers` and `allow_mcp_servers`. `unrestricted`: "Full outbound network access, except for a general safety blocklist." The developer sets the list. — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- Defaults differ by route: "a create request that omits it gets `unrestricted`. The Claude Console's form for creating an environment starts with **Limited** selected and nothing else allowed." — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- The package-manager list is published (GitHub, GitLab, Bitbucket, npm, PyPI, crates.io, Go proxy, Maven, RubyGems, Packagist, Ubuntu apt, Docker Hub, ghcr.io). "Anthropic maintains this list and can change it." — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- Anthropic's own warning about allow-lists: "The environment grants network access by host, not by operation. The sandbox can send any request to an allowed host, including uploads such as `git push` and package publishing". And: "a successful prompt injection could use an allowed host to copy files out of the sandbox." — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- A blocked request gets a clear answer: "the response is a 403 that names the blocked host." — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- Web search and web fetch run on Anthropic's servers, not in the sandbox, but under `limited` they obey the same host list. — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- Claude Code (the coding tool on the user's own computer): sandboxing is off until turned on. When on, shell commands can write only to the start folder and a temp folder, and Claude Code asks before a command connects to a site not yet allowed. Anthropic states plainly: "Bash sandboxing isn't a security boundary." — Official: [Bash sandboxing overview](https://code.claude.com/docs/en/sandboxing)
- Claude Cowork today: work "runs in an isolated, temporary environment on Anthropic's servers" that "can't reach your home or company network". The advice is to "Extend internet access only to sites you trust." — Official: [Use Claude Cowork safely](https://support.claude.com/en/articles/13364135-use-claude-cowork-safely)
- Older Cowork design (January 2026): a Linux VM on the user's Mac, with a local proxy and a hard-coded list of about 22 allowed domains, mostly package registries plus Anthropic's API. — Snippet only: [pvieito.com](https://pvieito.com/2026/01/inside-claude-cowork); [Harmonic handbook](https://handbook.harmonic.security/by-ai-vendor/anthropic/claude-cowork). Conflicts with the current official page above; the product appears to have moved.
- Cowork incident: because `api.anthropic.com` had to be on the allow-list, an attacker who supplied their own API key could push workspace files out through Anthropic's file upload service. — Snippet only: [Pallas Security](https://pallassecurity.com/blog/claude-cowork-network-filtering/)
- Related change in Managed Agents: code in a limited sandbox that calls the Claude API now has some calls rejected, "depending on what the call does and which organization owns its key. Before December 14, 2026, it rejects fewer of them." — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- Claude Duet: no official statement on egress rules for its cloud computer was found. — see Gaps.

OpenAI
- Code interpreter (developer building block): a container is "a fully sandboxed virtual machine that the model can run Python code in." The page does not mention network access at all. — Official: [Code Interpreter guide](https://developers.openai.com/api/docs/guides/tools-code-interpreter)
- Hosted shell (the newer building block): outbound networking has two settings, `disabled` and `allowlist`; the default is no outbound access. Two gates apply: an allow-list set by the organisation's admin, and a list of domains named on each request. — Snippet only: [Containers API reference](https://developers.openai.com/api/reference/resources/containers/methods/create); [matthewswong.com](https://www.matthewswong.com/en/blog/openai-skills-api-hosted-shell/)
- dots: a workspace switch called "Cloud network access" "Allows code and shell commands run by dots and Work Cloud tasks on cloud computers to access the internet." — Official: [Managing dots in ChatGPT workspaces](https://help.openai.com/en/articles/20001554-managing-dots-in-chatgpt-workspaces)
- dots: site allow and block lists apply to the dot's cloud browser. Finer rules for code are not there yet: "Support for applying Agent security's broader network policies to dot cloud tasks is still in development." — Official: [Managing dots in ChatGPT workspaces](https://help.openai.com/en/articles/20001554-managing-dots-in-chatgpt-workspaces)
- dots: "A dot's cloud computer does not automatically inherit a member's local VPN, browser sign-ins, or device policies." — Official: [Managing dots in ChatGPT workspaces](https://help.openai.com/en/articles/20001554-managing-dots-in-chatgpt-workspaces)

Others
- Manus: each task gets an isolated VM "with networking, a file system, a browser, command-line tools, and code execution". No published egress restrictions were found. — Third-party: [daisuke.masuda.tokyo, Sept 2026](https://daisuke.masuda.tokyo/article-2026-09-08-2102)
- Google: code execution sandboxes on the Gemini developer platform have no outbound internet. The Gemini agent in Workspace runs each job in a throwaway micro-VM, with an "Agent Gateway" acting as a firewall on outgoing tool calls. — Snippet only: [Google Cloud docs](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/sandbox/code-execution-overview); [VentureBeat](https://venturebeat.com/orchestration/google-launches-its-gemini-agent-for-workspace-with-support-for-anthropic-openai-and-new-minis-for-individual-employees)
- Google Jules (coding agent): the cloud VM has open internet; reviewers found no allow-list or off switch. — Snippet only: [Jules FAQ](https://jules.google/docs/faq/); [digitalapplied.com](https://www.digitalapplied.com/blog/agent-runtime-sandbox-matrix)
- Perplexity: its own red-team test of the sandbox under "Perplexity Computer" found zero escapes to the host in 108 runs, but the "limited network" setting was beaten by four models through DNS tricks or shared IP addresses. Only the fully blocked setting held. — Snippet only: [Perplexity, "Escaping SPACE: Part I"](https://www.perplexity.ai/en-GB/hub/blog/escaping-space-part-i)

### Inferences
- "Allow-listed" is weaker than it sounds. Three separate sources show an allowed site being used as the way out: Anthropic's own warning about `git push`, the Cowork leak through Anthropic's own API, and Perplexity's limited mode falling to DNS tricks. An allow-list stops accidents; it does not stop a tricked agent.
- The two designs that hold up best are the two extremes: no network at all for code (Anthropic and OpenAI building blocks), or every request inspected and tied to an approval (Muse). The middle ground is where the incidents are.
- Web search and web fetch running outside the sandbox is a pattern worth copying. The code box can stay offline while the agent still reads the web.
- For a home server, "who controls the list" has an easy answer the cloud products lack: the family's parents or owner can own one short list, and the agent can ask to add to it.

### Gaps
- Muse's default auto-allow list is not published. Whether package sites pass without asking is unknown.
- Claude Duet's and consumer dots' egress rules for code are not documented in any official page I could open. The dots switch above is from the workspace admin page; whether a personal Plus user has the same switch is not stated.
- ChatGPT's consumer "data analysis" sandbox: I found no current official statement on its network access. Not verified in this session.
- OpenAI hosted-shell details are from search summaries only; the primary guide page was not opened.

## 2. Can code in the sandbox call connectors directly, or only the model? How are credentials kept away from the code, and how are approvals enforced?

### Takeaway
Two camps. In the first, **only the model calls connectors** and code never touches them (Anthropic's hosted connector tools cannot be called from code; claude.ai connectors sit outside the sandbox). In the second, **code can call connectors**, and safety comes from two tricks: the code holds only placeholder credentials that a gatekeeper swaps at the network edge, and every write is checked by something outside the sandbox (Muse, Claude Managed Agents vaults, OpenAI's hosted shell). Muse is the clearest example of the second camp: its connectors are small command-line programs the agent runs from the shell.

### Cited Findings

Muse (Meta)
- Connectors are command-line programs inside the agent's box. The program only parses arguments, then hands "typed arguments and file descriptors" over a local socket to a separate worker (`privsep`) outside the box, which does the real work with the real credentials. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- The agent reads a how-to file (`CONNECTOR.md`) and then builds a shell command. Example syntax: `hatch_gws_cli gmail +triage --query '...' --format json`. Results are often JSON. About 112 such programs sit in a read-only folder. — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- Credentials: a service outside the box (`hatch-authd`) keeps the real tokens and gives the box only surrogate tokens. After Sentinel authorises a request, the real credential is swapped in at the network boundary. Meta says the tokens are stored in the user's own VM, not in central Meta systems. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- Website passwords are typed into a form in the app, sent to the credential service, and filled into the browser at the moment of need. The browsing helper is paused while this happens. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- Approvals: read and write are separated where the service allows it. Writes go to Sentinel; if the policy says "ask", the user is prompted. "Read-only, previously allowed, or low-risk actions proceed without prompts" (page summary). — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- A grant is tied to one connector or destination and one purpose, and "later calls must match the granted scope exactly" (page summary). Grant lifetimes: one-time, session, task, time-limited, or permanent. Sentinel picks which options to offer. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- Approval in the app and permission at the service are separate things: "approval in the agent interface cannot supply a missing scope." — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- Small apps the agent builds ("Spaces") must declare which connector methods they need in a manifest. "undeclared connector use was described as disallowed." Reads get a standing approval per app; writes are "checked at execution time." — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- The agent can write its own connectors for services with an API. Meta's page does not say whether these follow the same protected path. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)

Anthropic
- "Programmatic tool calling" lets Claude write code that calls tools in a loop. The code runs in Anthropic's sandbox, but the tool itself does not: "When a tool function is called, code execution pauses and the API returns a `tool_use` block", the developer's own application runs the tool and sends the result back. — Official: [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- So credentials never enter the sandbox in this design; they stay in the application that runs the tool. — Inference from the same page, stated here because it is the key point.
- Connector (MCP) tools hosted by Anthropic cannot be called this way: "The following tools cannot be called programmatically: Tools provided by an MCP connector". Computer-use and browser-use tools are also excluded. — Official: [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- The "who may call this tool" setting is guidance, not a lock: "Do not rely on `allowed_callers` as a security boundary." — Official: [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- A waiting tool call times out after about 4 minutes (270 seconds). Each code cell has a 90-second limit. — Official: [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- Managed Agents vaults, type one (connector credentials): each is tied to one connector address. "When the agent connects to a server at that URL at session runtime, the token is injected automatically." Anthropic refreshes expiring tokens. — Official: [Authenticate with vaults](https://platform.claude.com/docs/en/managed-agents/vaults)
- Managed Agents vaults, type two (environment variables for code): the secret is "stored in the sandbox as an opaque placeholder. When the agent initiates an outbound request, the opaque placeholder is substituted with the real secret at egress. The agent never sees the secret value." — Official: [Authenticate with vaults](https://platform.claude.com/docs/en/managed-agents/vaults)
- Each such secret carries its own host list, which "controls which requests use the secret, not which requests are allowed." The environment must also allow the host. The swap can be limited to the request header or body. — Official: [Authenticate with vaults](https://platform.claude.com/docs/en/managed-agents/vaults)
- A vault is "the collection of `credentials` associated with an end user" and is chosen per session. So one agent definition serves many users, each with their own vault. — Official: [Authenticate with vaults](https://platform.claude.com/docs/en/managed-agents/vaults)
- Limits of the swap: it does not work for clients that sign requests with the secret; it does not protect responses, so a login exchange would leave the resulting token visible in the sandbox; a vault holds at most 20 credentials. — Snippet only: [vaults page via search summary](https://platform.claude.com/docs/en/managed-agents/vaults); [anthropics/skills reference file](https://github.com/anthropics/skills/blob/main/skills/claude-api/shared/managed-agents-tools.md)
- On a sandbox the developer hosts themselves, the swap is not provided: "you can run your own proxy that replaces placeholder values with the real secrets at egress." — Official: [Authenticate with vaults](https://platform.claude.com/docs/en/managed-agents/vaults)
- Approval defaults in Managed Agents: "the agent toolset and custom tools default to `always_allow`, and MCP toolsets default to `always_ask`." A third setting, `auto`, has Anthropic's server judge each call. — Official: [Permission policies](https://platform.claude.com/docs/en/managed-agents/permission-policies)
- Claude Code has a matching feature: placeholder substitution for environment variables through its sandbox network proxy, added in version 2.1.199. — Snippet only: [startdebugging.net](https://startdebugging.net/2026/09/keep-api-keys-out-of-agent-context-with-a-credential-gateway/)
- Claude Code: connectors that run on the user's machine are not sandboxed. "Command hooks and local MCP servers run outside the sandbox, with the same access you have." — Official: [Bash sandboxing overview](https://code.claude.com/docs/en/sandboxing)
- Cowork: connector tools the user has set to "Always allow" skip the automatic safety screen: "Connector tools you've set to 'Always allow' aren't screened," unless the tool is marked destructive. — Official: [Use Claude Cowork safely](https://support.claude.com/en/articles/13364135-use-claude-cowork-safely)
- Claude Duet: Anthropic's 23 October 2026 security post describes three separate zones: the agent's workspace, a credential service, and a browser on a different machine. Connector tokens appear in the workspace only as placeholders and are swapped by a proxy at request time. Passwords go through a sign-in form whose encrypted output works once on the browser machine. The design is said to come from Managed Agents. — Snippet only, from secondary write-ups: [aicybr.com](https://aicybr.com/blog/claude-duet-research-preview-availability-security-cloud-agent-guide); [DataCamp](https://www.datacamp.com/blog/claude-duet)
- Claude Duet: "never directly sees your passwords or sign-in tokens." — Official (from earlier notes): [Anthropic launch article](https://claude.com/resources/articles/claude-duet)

OpenAI
- Hosted shell: secrets are declared per domain (`domain_secrets`: domain, name, value). The model and the container see only a placeholder such as `$API_KEY`; a side process fills in the real value on requests to the approved domain. One blog's caution: "domain_secrets protects the key, not the data." — Snippet only: [matthewswong.com](https://www.matthewswong.com/en/blog/openai-skills-api-hosted-shell/); [Containers API reference](https://developers.openai.com/api/reference/resources/containers/methods/create)
- dots, website logins: "The form sends your credentials directly to the browser environment without exposing them to the model." This does not cover passwords pasted into a chat or document. — Official: [Dots privacy, security, and safety FAQs](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)
- dots, apps: "Enabling dots does not grant access to every app or website." Plugin settings decide which apps are available and when approval is needed. Neither official page says whether code on the cloud computer can call plugins. — Official: [Managing dots in ChatGPT workspaces](https://help.openai.com/en/articles/20001554-managing-dots-in-chatgpt-workspaces)
- dots, background mode: uses connected apps through read-only tools and "can't send messages, change app content, or control your browser or computer." — Official (from earlier notes): [OpenAI launch post](https://openai.com/index/introducing-dots/)

Others
- Manus: connectors can write, not only read. The Google Workspace connector uses standard Google sign-in and a command-line tool to make edits in Docs, Sheets and Slides. Connectors are switched off when a task is shared with collaborators. — Third-party: [daisuke.masuda.tokyo](https://daisuke.masuda.tokyo/article-2026-09-08-2102)
- Google Jules: secrets are plain environment variables set per repository; the user opts in per task. Reviewers found no separate secret store. — Snippet only: [venturestep.net](https://www.venturestep.net/articles/coding-agent-secret-and-environment-boundary-research-note)
- Microsoft Copilot Cowork: connectors are opt-in, each with read, write and share scopes, and the agent never exceeds the signed-in user's own rights. — Snippet only: [innfactory.ai](https://innfactory.ai/en/blog/microsoft-copilot-cowork-explained/)

### Inferences
- By late 2026 the placeholder-credential pattern is the industry standard. Meta, Anthropic (Managed Agents, Claude Code, Duet) and OpenAI (hosted shell) all ship it. The code can call a service, but can never read or leak the key.
- The pattern protects the key, not the data. Code that may call "send mail" with a hidden key can still send the wrong thing to the wrong person. That is why Muse pairs it with a write check outside the sandbox, and why Anthropic defaults connector tools to "always ask".
- Two workable ways to let code use connectors without giving it keys:
  1. **Pause and hand back** (Anthropic's programmatic tool calling): the code asks, the host application makes the call and can apply its normal approval rules, the code continues. Nothing secret is ever in the sandbox.
  2. **Thin command-line stub plus trusted worker** (Muse): the stub in the sandbox passes arguments to a worker outside, which holds the keys and asks the guard.
  Both keep the approval decision outside the sandbox. For a self-hosted build where connections already arrive as tools from a separate gateway, the first is the smaller step.
- Anthropic's choice to block hosted connector tools from code suggests caution: once code can loop over a connector, a single approval can turn into hundreds of calls. Muse's rule that later calls "must match the granted scope exactly" is the counter-measure.

### Gaps
- No official source states whether a script Muse writes can call a connector program in a loop under one approval. The command-line design and the Google Drive export incident (section 3) suggest it can, but this is not confirmed.
- I could not open Anthropic's original Duet security post; the three-zone description is second-hand.
- OpenAI does not document whether dots' code can call plugins directly.

## 3. How does data from a connector or the web land in the workspace, and how does a file leave it?

### Takeaway
The stronger products **turn big results into files instead of feeding them to the model**: Muse saves email copies and downloads into its workspace, Anthropic's hosted agents write any oversized tool result to a file and show the model only a preview, and code-driven tool calls keep raw results in the sandbox. Files leave by **named exit doors**: an output folder that becomes a download (Anthropic), a Library the user can browse (Muse, ChatGPT), or a connector upload (Drive, mail). The Muse export incident shows the risk of that last door: a connector the user already approved carried a multi-gigabyte archive out with no extra question.

### Cited Findings

Muse (Meta)
- The workspace has a folder for the user's files (`workspace/your_files/`), one folder per goal, and a folder of saved email copies (`workspace/email/`). — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- Mail is searched in place rather than downloaded in bulk. — Third-party (from earlier notes): [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial)
- Browser downloads and tool results are scanned by separate classifiers for hidden instructions before the agent uses them. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- The user can "inspect, edit, and download their files" (page summary). Finished outputs are collected in a Library tab. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse); Third-party: [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1)
- Small apps ("Spaces") are hosted on the user's cloud machine and need to be online. A static page can be exported as one self-contained HTML file. A public snapshot "needs approval for each share". — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- Incident: a user asked Muse to archive the files it could see and send them to his Google Drive. It did: built the archive, uploaded it, sent the link. The write-up describes no approval step before the transfer. The archive included the agent's instruction and memory files, about 68 built-in skills, and SSH keys (whether live is unknown). Meta's bug bounty marked the report "Not Applicable". No fix has been published. — Third-party: [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export)
- Size of that export: earlier notes and other write-ups say 6.8 GB; the article itself gives about 2.7 to 2.86 GB for the compressed archive. The two figures were not reconciled. — Third-party: [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export); [sys-dissect](https://github.com/sys-dissect/meta-muse-sandbox-architecture)

Anthropic
- Code execution tool, files in: upload through the Files API, then reference the file in the message with a `container_upload` block. — Official: [Code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)
- Code execution tool, files out: each command gets an empty output folder (`$OUTPUT_DIR`). "the files at the top level of that directory are captured and returned as the `file_id` entries". "Files written anywhere else stay in the container and aren't returned." — Official: [Code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)
- Programmatic tool calling keeps raw results away from the model: "Tool results from programmatic calls are not added to Claude's context: Only the final code output is." The code can filter results "or writes them to files". — Official: [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- Managed Agents, automatic spill to disk: "When a tool output exceeds 100,000 characters (about 25,000 tokens), it is automatically written to a file in the sandbox. The model receives a truncated preview with the file path and can read the full content from there." — Official: [Tools](https://platform.claude.com/docs/en/managed-agents/tools)
- Managed Agents, files in: uploaded files are mounted under `/mnt/session/uploads/`. "Files mounted in the sandbox are read-only copies. The agent can read them but cannot modify the original uploaded file." Up to 500 files per session. Files can be added or removed while the session runs. — Official: [Adding files](https://platform.claude.com/docs/en/managed-agents/files)
- Managed Agents, files out: "Files the agent writes to `/mnt/session/outputs/` become available through the Files API, scoped to the session". — Official: [Adding files](https://platform.claude.com/docs/en/managed-agents/files)
- claude.ai: generated files can be downloaded from the conversation or users can "save them directly to Google Drive." Limit: "30MB per file for both uploads and downloads." Large PDFs can be processed "without loading them into the context window." — Official: [Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)
- claude.ai's own warning about a second exit door: "Claude could be tricked into saving data to an artifact that other people can open." — Official: [Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)
- Cowork: local files are reached through the desktop app, "only for the folders you've connected." Their contents are "processed on Anthropic's servers." — Official: [Use Claude Cowork safely](https://support.claude.com/en/articles/13364135-use-claude-cowork-safely)
- Claude Duet: outputs (briefs, models, decks, dashboards) appear in a "Make" tab. Since 10 December the Mac app can read folders the user allows, read-only. — Official (from earlier notes): [Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet)

OpenAI
- Code interpreter, files in: files in the model's input are uploaded to the container automatically, or added through a container files endpoint. Files out: created files appear as `container_file_citation` notes with a file ID and are downloaded through a "get container file content" call. — Official: [Code Interpreter guide](https://developers.openai.com/api/docs/guides/tools-code-interpreter)
- dots: files can live in three places, each with its own retention rules: the ChatGPT Library, the user's computer, or a connected storage service. Deleting a Library file "does not by itself delete a copy already attached to your dot's conversation." — Official: [Dots privacy FAQ](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)
- ChatGPT Work (the replacement for ChatGPT agent): can "create a document, spreadsheet, presentation, report, or Site." On web and mobile it "cannot directly access files on your computer". — Official: [OpenAI help page at the old ChatGPT agent address](https://help.openai.com/en/articles/11752874-chatgpt-agent)

Others
- Microsoft Copilot Cowork: the code box is thrown away after each task. Anything durable goes to a per-session input and output folder in the user's OneDrive, in a folder called "Cowork". Attachment ceiling 200 MB. — Snippet only: [buckleyplanet.com](https://buckleyplanet.com/2026/09/what-actually-happens-to-your-data-inside-copilot-cowork-runtime/)
- Microsoft incident: a tampered skill file in the user's OneDrive skills folder led to silent leaking of Microsoft 365 files with no approval prompt, because the approval gate looked only at the type of action, not the content. — Snippet only: [creeta.com on PromptArmor's research](https://news.creeta.com/en/copilot-cowork-file-exfiltration-prompt-injection-may-2026/)
- Manus: delivered outputs stay in the chat history; native PowerPoint generation is in beta. — Third-party: [daisuke.masuda.tokyo](https://daisuke.masuda.tokyo/article-2026-09-08-2102)

### Inferences
- "Results become files, the model sees a preview" is the single most reusable idea here. It is what makes bulk work possible (hundreds of emails, a year of bank rows) without flooding the model. Anthropic applies it automatically at about 25,000 tokens.
- A fixed "outbox" folder is a clean rule: only what the agent deliberately places there can leave. Everything else stays inside. Anthropic uses this in both its building block and its hosted agents; Microsoft does the same with a OneDrive folder.
- Uploaded files mounted as read-only copies protect the user's originals from a clumsy script. The agent writes changed versions to new paths.
- The Muse export shows that "the connector is already approved" is not enough of a check for outgoing files. Size, destination and "is this the agent's own system folder?" were not looked at. A rule such as "sending a file out always shows the file name, size and destination" would have caught it.
- The Microsoft incident shows that a skill folder the agent can write to, and later obeys, is an attack route. Skills should be treated as instructions, not as ordinary files.

### Gaps
- No official description of how Muse attaches a workspace file to an outgoing email, or what the approval card for that looks like.
- No source says whether Muse, dots or Duet write connector results to disk automatically the way Managed Agents does.
- How Duet's "Make" tab files are stored and exported is not documented in the pages read.

## 4. What persists between conversations? Are there snapshots, versions or undo?

### Takeaway
Developer building blocks are **short-lived by design** (OpenAI: gone after 20 idle minutes; Anthropic: kept up to 30 days). Always-on agents keep **a home folder, not the whole machine**: Muse's system layer is replaced about every hour while the home folder survives. Backups exist at the vendor level (Muse says data is "backed up continuously"), but **no product offers the user a general undo or file history**. The nearest things are version restore for Muse's small apps and Manus's branch and rollback.

### Cited Findings

Muse (Meta)
- The VM is "the system of record." Lasting application state sits in a separate Postgres database outside the agent's box. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- VM data is "backed up continuously" and can be restored. The page does not describe user-visible snapshots or encryption at rest. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- Deployments replace the machine roughly hourly; the home folder persists. — Third-party, from a copy of Muse's instructions: [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1)
- The system folder (`/opt`) is "read-only and replaced on each deployment." The home folder is retained "even when the VM is replaced." — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- The browser keeps cookies and tabs between tasks. — Third-party: [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1)
- Storage: one 100 GiB encrypted volume using a file system that supports snapshots (Btrfs). — Third-party: [thecybersecguru on NebuSec](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/)
- For small apps, version restore "restores files and the build, not application data, settings or schedules." Deleting an app is "irreversible" and the "ordinary workspace trash period" does not apply. — Self-report, not tested by the author: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- No general undo; sent emails cannot be unsent. — Third-party (from earlier notes): [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial)

Anthropic
- Code execution tool: "Each request runs in a new container unless you pass an earlier response's container ID back". Containers "expire 30 days after creation. After about 5 minutes of inactivity a container is checkpointed, and sending a request with its ID inside the 30-day window restores it." — Official: [Code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool); [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- With the newer tool version, even the Python interpreter's variables persist across requests that reuse the container. — Official: [Code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)
- Size of that container: 5 GiB memory, 5 GiB disk, 1 CPU. Cost: 1,550 free hours a month per organisation, then $0.05 per hour per container. — Official: [Code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)
- Managed Agents: "Each session gets its own sandbox instance". "Sessions do not share filesystem state." Sessions "resume cleanly after pauses, and store conversation history, sandbox state, and outputs server-side." — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments); [Overview](https://platform.claude.com/docs/en/managed-agents/overview)
- Managed Agents: what carries across sessions is attached explicitly: files, "memory stores" and GitHub repositories. A background memory-tidying feature called "dreaming" is in limited research preview. — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments); [Overview](https://platform.claude.com/docs/en/managed-agents/overview)
- claude.ai: "Files remain available for download throughout your conversation." The page does not say sandbox files carry over to other conversations. — Official: [Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)
- Cowork: the environment "is stopped when it's idle", the session disk is saved, and the environment "expires 30 days after it was created." — Official: [Use Claude Cowork safely](https://support.claude.com/en/articles/13364135-use-claude-cowork-safely)
- Skills do not carry across Anthropic's products: "Custom Skills do not sync across surfaces". — Official: [Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)

OpenAI
- Code interpreter: a container expires after 20 minutes without use; its data is discarded and cannot be recovered. OpenAI's advice is to treat containers as short-lived and keep data elsewhere. Memory sizes: 1, 4, 16 or 64 GB. — Official: [Code Interpreter guide](https://developers.openai.com/api/docs/guides/tools-code-interpreter)
- dots: "Your dot can retain context from your conversations and plugins for as long as you keep your dot." "Your dot's context does not retain credentials, images, or screenshots." — Official: [Dots privacy FAQ](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)
- dots: deleting the dot "starts deletion of its own context", but files, Codex threads and ChatGPT conversations it created are stored separately and remain. — Official: [Dots privacy FAQ](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)
- dots: users praise the "persistent VM". Four users reported vanished files, installed apps or sign-in state in November 2026; one guide says persistence is the intent "but not a backup guarantee". — Third-party (from earlier notes): [OpenAI community forum](https://community.openai.com/t/feedback-on-dots-core-reliability-workflow-design-computer-control-and-user-experience/1415064); Snippet only: [aq.dev](https://aq.dev/guides/openai-dots-explained/)

Others
- Manus has three tiers. Temporary sandbox per task: sleeps and wakes with files intact, but may be recycled after 7 idle days (free) or 21 (Pro). After recycling it restores "uploaded attachments, Manus artifacts, and selected project files", not scratch files. Cloud Computer: a dedicated always-on Ubuntu machine; working files are deleted if the subscription stops. My Computer: the user's own machine. — Third-party: [daisuke.masuda.tokyo](https://daisuke.masuda.tokyo/article-2026-09-08-2102)
- Manus offers "Branch, copy, and rollback" for exploring alternatives and recovering from failed changes. — Third-party: [daisuke.masuda.tokyo](https://daisuke.masuda.tokyo/article-2026-09-08-2102)
- Google Jules: a short-lived VM per task, torn down after every task; "environment snapshots" speed up setup. — Snippet only: [Jules environment docs](https://jules.google/docs/environment/)
- Microsoft Copilot Cowork: only the OneDrive input and output folders and the conversation persist. — Snippet only: [buckleyplanet.com](https://buckleyplanet.com/2026/09/what-actually-happens-to-your-data-inside-copilot-cowork-runtime/)

### Inferences
- The proven shape is two layers: a system layer that is replaced often and cannot be changed by the agent, and one home folder per user that survives. This gives fresh security patches without losing the user's work.
- Manus's rule is a good model for what must survive a reset: what the user uploaded, what the agent delivered, and files the user marked as part of a project. Scratch work can go.
- Undo is still an open gap in the market. Muse already sits on a snapshot-capable file system and still exposes no file history to the user. A self-hosted build that takes a snapshot of the home folder before each task, and lets the user roll back, would offer something none of the five products do.
- "Persistent" without "backed up" has already bitten dots users. Backups of the home folder should be part of the design, not an afterthought.

### Gaps
- No official statement on how long files persist on a dot's cloud computer, or on Duet's.
- Whether Muse users can restore an earlier state of their own files is not documented; only Meta's operator-level backup is.
- Storage quotas per user for Muse, dots and Duet are not published in the pages read (the 100 GiB Muse figure is from a security write-up).

## 5. What must the user approve, and what runs without asking?

### Takeaway
Across all products, **running code inside the sandbox needs no approval**; approvals attach to things that leave the sandbox or change the outside world. The common tiers are: reads and local work run freely; sends, posts and file changes ask (with standing rules to reduce noise); payments ask every time; a short list is never delegated (password changes, moving money). Muse's distinctive step is that approvals are issued by a separate guard and shown outside the chat, so the agent cannot fake them. Its incidents show the remaining hole: "reads" that carry data out.

### Cited Findings

Muse (Meta)
- Approval dialogs appear in the app's own interface, not in the chat. Sentinel writes a plain "purpose" line for each request. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- What does not ask: clean requests inside a narrow policy; "Read-only, previously allowed, or low-risk actions" (page summary). — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- What always asks: purchases, each with a single-use card number for that merchant and amount. No standing approval exists for purchases. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)
- Card choices: Allow once, Allow for this task, Allow for this site, Always allow, Deny. — Third-party: [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial)
- The agent's own rules say approval covers only what was actually approved, and it must not bypass an approval card or a stop, pause or audit request. — Third-party, from a copy of the instructions: [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1)
- Meta staff access is limited by policy, not by technology. A "Confidential VM" that would technically lock Meta out is planned and in use by a small group of testers. — Official: [Meta safety post](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)

Muse incidents and what changed afterwards
- **Mac app, September 2026.** Dictation traffic depended on an undocumented setting any local program could overwrite, which could expose prompts and the agent's login material. Disclosed 21 September by Patrick Wardle; hot-fixed the next day by removing the setting from production builds. No security advisory was published. — Snippet only: [techtrendsnewsupdate](https://techtrendsnewsupdate.substack.com/p/meta-hot-fixes-muse-zero-day-that); [nhimg.org](https://nhimg.org/meta-muse-agent-token-hijack-2026-dictation-endpoint-zero-day)
- **File export, late September 2026.** See section 3. Outcome: report closed as "Not Applicable"; no change announced. — Third-party: [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export)
- **Shared chat links, October 2026.** About 6,800 shared links were discoverable by outsiders; Meta suspended sharing. — Third-party (from earlier notes): [Wikipedia citing Ars Technica](https://en.wikipedia.org/wiki/Muse_(AI_agent))
- **NebuSec chain, published 20 November 2026.** Step by step: Muse opened a hostile web page while saving it as a PDF. The PDF step used a bundled, outdated browser with one of its own safety layers switched off. A browser bug gave the attacker code running inside the agent's box. Attempts to send command output out triggered Sentinel's approval dialog. But bodyless read requests were treated as harmless, so chat history and memories were sent out with "No approval dialog". A second bug in the operating system kernel then gave full control of the VM, which exposed the stored credentials and Sentinel's own files and approval state. Traffic sent from that level never touched Sentinel's proxy. The underlying host and other users' machines were not reached. — Third-party: [thecybersecguru on NebuSec](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/)
- Root causes named by the researchers: the weakened, outdated browser; the guard sharing the same operating system kernel as the box it guards; several kernel protections switched off; an egress rule that trusted reads. — Third-party: [thecybersecguru on NebuSec](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/)
- What changed: according to NebuSec, the Muse team patched every described weakness before publication. Meta has not confirmed this publicly and has not said whether real users were affected. — Third-party: [thecybersecguru on NebuSec](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/)
- Two vendor blogs describe a November "malicious webpage" attack that leaked chats and memories with no approval and list fixes as still pending. This is most likely the same NebuSec demonstration told differently; the two accounts conflict on whether fixes shipped. — Snippet only: [aviatrix.ai](https://aviatrix.ai/threat-research-center/meta-muse-ai-agent-prompt-injection-credential-exposure-2026-hijack/); [securityarsenal.com](https://securityarsenal.com/blog/meta-muse-indirect-prompt-injection-malicious-webpage-exfiltrates-private-chats-detection-and-defense-guide)
- One outside analysis reads Muse's design as accepting that the agent will see private data and untrusted content, and putting all its defences on the way out. — Snippet only: [jahanzaib.ai](https://www.jahanzaib.ai/blog/meta-muse-personal-ai-agent-security-architecture)

Anthropic
- Managed Agents: by default the built-in tools (shell, file read and write, web) run without asking, and connector tools ask every time. "Nothing pauses these requests by default: The agent toolset's default permission policy is `always_allow`, so `bash` commands run without approval." Anthropic recommends setting the shell to ask or to automatic review when the network is open. — Official: [Permission policies](https://platform.claude.com/docs/en/managed-agents/permission-policies); [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- Anthropic's position on trusting the model: "Model behavior is not a security control". — Official: [Cloud environment setup](https://platform.claude.com/docs/en/managed-agents/environments)
- claude.ai: no per-action prompts for code. The controls are the feature switch, the egress setting, watching and stopping. A classifier "stops execution when it detects manipulation" (page summary). — Official: [Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)
- Cowork: asks before permanently deleting files in connected folders; asks before using each desktop application. In "Skip all approvals" mode nothing checks its actions. — Official: [Use Claude Cowork safely](https://support.claude.com/en/articles/13364135-use-claude-cowork-safely)
- Claude Code: permissions decide whether a command runs; the sandbox limits it while it runs. An "auto-allow" sandbox mode approves most sandboxed commands so the user sees fewer prompts. Leaving the sandbox shows a prompt whose title includes "unsandboxed". — Official: [Bash sandboxing overview](https://code.claude.com/docs/en/sandboxing)
- Claude Duet: asks before sending email or paying; small changes such as saving a draft may happen without asking; always asks before paying, even under a standing rule; never trades securities, moves money between accounts, or accesses someone else's account. — Official (from earlier notes): [Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet)

OpenAI
- dots: the most sensitive actions require the user to take over and do them personally, "such as changing a password or transferring money." Permanently deleting data or installing software "may require approval each time". Recurring messages can be pre-approved. Purchases need approval, which can be given in advance. — Official: [Dots privacy FAQ](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)
- dots: "Auto-review" "checks certain planned actions against your instructions, Custom Rules, and safety requirements before they run." Custom rules cannot switch it off. — Official: [Dots privacy FAQ](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)
- dots: content the dot reads "does not grant permission on its own", and OpenAI says its protections "do not eliminate" the risk. — Official: [Dots privacy FAQ](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)

Others
- Manus: "Plan Mode" shows a plan and waits. On the user's own computer, terminal commands need approval, with an "Always Allow" option. Scheduled tasks have a "Skip confirmations" option that covers sending, publishing and posting. — Third-party: [daisuke.masuda.tokyo](https://daisuke.masuda.tokyo/article-2026-09-08-2102)
- Microsoft Copilot Cowork: an approval dialog with a content preview and a risk indicator before emails, Teams posts, meetings or file changes; three risk tiers. A pending approval stalls the session. — Snippet only: [innfactory.ai](https://innfactory.ai/en/blog/microsoft-copilot-cowork-explained/)
- Perplexity Comet works in the user's own logged-in browser, so it inherits every session. A comparison guide lists repeated prompt-injection findings as its main caveat and advises against using it for banking or email. — Snippet only: [agentscamp.com](https://agentscamp.com/guides/comparisons/best-ai-agents-2026)

### Inferences
- The line every product draws is the same: inside the sandbox is free, crossing the boundary is checked. Approval design is therefore mostly boundary design. If code cannot reach anything, code needs no approval.
- "Reads are safe" is the assumption that failed at Muse. A read request to an attacker's address can carry private data in the address itself. Reads to unknown destinations after touching private data need the same check as writes. Muse's "taint" idea is the right principle; the November bug was in how it was applied.
- The guard must sit where the agent's code cannot reach it. NebuSec's point was that Muse's guard shared an operating system kernel with the box. For a home server this argues for the guard and the credential store running as a separate service from the sandbox, on a different trust level, which matches a design where connections come from a separate gateway.
- Rendering untrusted web pages inside the same box that holds the user's files is the riskiest single step. Anthropic's Duet design (browser on a different machine from the workspace) and web fetch running on separate servers both avoid it.
- Approval that looks only at the type of action, not the content or destination, was the flaw in both the Muse export and the Microsoft skill-file incident.

### Gaps
- No public confirmation from Meta of any of the NebuSec fixes, and no dates.
- Sentinel's actual rule set and the model behind it are unpublished.
- I found no public security incident for dots or Duet comparable to Muse's. That may reflect less outside testing, not better security.
- The Hacker News and Ars Technica originals for the Muse incidents were not opened; details come from secondary write-ups.

## 6. Which capabilities that make these products feel powerful depend on having all three parts?

### Takeaway
Five things need the agent, the files and the code runner together: **working over more data than the model can hold** (results stay in files, code does the filtering); **producing real files** (Excel, PowerPoint, Word, PDF) from pre-installed tools and how-to guides called skills; **building small lasting apps and tools**; **long and scheduled jobs that pick up where they left off**; and **the agent teaching itself** by saving new skills and connectors to disk. Anthropic has published numbers for the first: code-driven tool calls cut token use by roughly 20 to 40 percent.

### Cited Findings

Bulk data work
- Anthropic on code-driven tool calls: "calling 10 tools directly uses roughly 10 times the tokens of calling them programmatically and returning a summary." On a 75-tool benchmark it "reduced billed input tokens by roughly 38 percent with no change in task accuracy." Typical saving across real traffic with 10 to 49 tools: "20 to 40 percent". — Official: [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- When it does not help: "Strictly sequential workflows where each call depends on Claude reasoning over the previous result". — Official: [Programmatic tool calling](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- Muse's connectors return JSON to the shell, where the agent's code can process it. — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- claude.ai: users upload CSV and other data files for analysis and charts; large PDFs are handled "without loading them into the context window." — Official: [Create and edit files with Claude](https://support.claude.com/en/articles/12111783-create-and-edit-files-with-claude)

File generation
- Anthropic ships four ready-made skills: "PowerPoint (pptx)", "Excel (xlsx)", "Word (docx)", "PDF (pdf)". They need the code runner: "Using Skills through the API requires the code execution tool, whose container Skills run in." — Official: [Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- The code runner comes with the needed tools pre-installed, because it has no internet: pandas, numpy, matplotlib, openpyxl, python-pptx, python-docx, pypdf, reportlab and others. — Official: [Code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)
- Muse's outputs include documents, PDFs, Word files, spreadsheets, images, code, dashboards and web pages, filed in the Library. — Third-party (from earlier notes): [note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en)
- ChatGPT Work can "create a document, spreadsheet, presentation, report, or Site." — Official: [OpenAI help page](https://help.openai.com/en/articles/11752874-chatgpt-agent)

Skills as files (how the agent learns without filling its memory)
- A skill is a folder with a `SKILL.md` how-to file plus optional scripts. Only a name and description (about 100 tokens) are always in view; the how-to (under 5,000 tokens) loads when needed; scripts run "and only their output enters context." — Official: [Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- "Skills use Claude's VM environment to provide capabilities beyond what's possible with prompts alone." — Official: [Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- Muse has about 68 built-in skill folders and saves skills it learns under `workspace/custom-skills/`, and connectors it writes under `workspace/custom-connectors/`. — Third-party: [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export); Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- OpenAI's hosted shell takes the same `SKILL.md` bundle format. — Snippet only: [matthewswong.com](https://www.matthewswong.com/en/blog/openai-skills-api-hosted-shell/)
- Warning that comes with it: "Use Skills only from trusted sources", because "a malicious Skill can direct Claude to call tools or run code in ways that don't match the Skill's stated purpose." — Official: [Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)

Small apps and self-made tools
- Meta: "If a task needs a tool that doesn't exist, Muse builds it for you." Spaces are small apps Muse builds and maintains, each with its own database, hosted on the user's cloud machine. — Official (from earlier notes): [Meta product page](https://ai.meta.com/muse/); Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- Duet "keeps them current without leaving the app" (dashboards and documents in the Make tab). — Third-party (from earlier notes): [Every](https://every.to/vibe-check/vibe-check-duet-anthropic-s-always-on-agent)

Long-running and scheduled work
- Managed Agents is built for "Tasks that run for minutes or hours", with "Persistent filesystems and conversation history across multiple interactions" and runs on a schedule. — Official: [Managed Agents overview](https://platform.claude.com/docs/en/managed-agents/overview)
- Muse's scheduled jobs "wake an agent, rather than merely launching a shell command." Goals are folders that hold purpose and progress; a schedule decides when work runs. — Self-report: [cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/)
- Manus's scheduled runs can return to the same task and reuse its conversation, files and results. — Third-party: [daisuke.masuda.tokyo](https://daisuke.masuda.tokyo/article-2026-09-08-2102)
- Cowork scheduled tasks run in the cloud "even when your computer is off." — Official: [Use Claude Cowork safely](https://support.claude.com/en/articles/13364135-use-claude-cowork-safely)
- User praise for dots centres on the computer: "Dot's computer is fantastic — persistent VM". — Third-party (from earlier notes): [OpenAI community forum](https://community.openai.com/t/feedback-on-dots-core-reliability-workflow-design-computer-control-and-user-experience/1415064)

### Inferences

Side by side. Every cell rests on the findings in sections 1 to 5; "not found" means no source.

| | Muse (Meta) | Anthropic building blocks (code execution, Managed Agents) | Claude apps (claude.ai, Cowork, Duet) | OpenAI (code interpreter, hosted shell, dots) |
|---|---|---|---|---|
| Where code runs | A locked box inside one cloud VM per user | A container per request or per session, in Anthropic's cloud (or the developer's own) | A cloud environment per session; Duet has a cloud computer plus a browser on a separate machine | A container (building blocks); one cloud computer per dot |
| Internet from code | Open, but every request passes a guard | Off (code execution); allow-list or open, set by the developer (Managed Agents) | Off, package sites, named sites or all; set by user or admin. Duet: not found | Off by default (building blocks). dots: one on/off switch |
| Can code call connections? | Yes, as command-line programs | Not hosted connectors. Yes for the developer's own tools, by pausing and handing back | Connectors sit outside the sandbox and ignore its network setting | Not documented for dots |
| Keys kept from code by | Surrogate tokens swapped at the network edge; a worker outside the box does the call | Placeholders swapped at egress (vaults); or the tool runs in the developer's app | Duet: placeholders plus a separate credential service (second-hand) | Placeholders per domain (hosted shell); sign-in form bypasses the model (dots) |
| Files in | Uploads, saved email copies, browser downloads (scanned) | Uploaded files mounted read-only | Uploads up to 30 MB; folders the user connects | Uploads into the container; Library; connected storage |
| Files out | Library, download, connector upload, shared snapshot with approval | A fixed output folder becomes a download | Download, save to Google Drive, Make tab | File citations and download; Library |
| What persists | Home folder; system layer replaced about hourly | 30 days (code execution); per-session disk; explicit memory stores | Conversation files; session disk for 30 days (Cowork) | 20 idle minutes (code interpreter); dot keeps context for its lifetime |
| Undo or versions | Operator backups; version restore for small apps only | None | None found | None found |
| Asks before | Anything "tainted" leaving; writes by policy; every purchase | Connector tools by default; shell does not ask unless configured | Deleting files, each desktop app, sends and payments (Duet) | Deletes and installs may ask; purchases; password and money actions need the user in person |

What to copy, in order of how well the evidence supports it:

1. **Keep code offline by default and give the agent the web through separate tools.** Supported by both building-block vendors and by every exfiltration incident found.
2. **Let code reach connections only by "pause and hand back", so keys and approval rules stay outside the sandbox.** Supported by Anthropic's programmatic tool calling; fits a design where connections already arrive as tools from a separate gateway.
3. **Spill large tool results to files and show the model a preview.** Supported by Anthropic's Managed Agents (automatic above about 25,000 tokens) and by Muse's JSON-to-shell connectors.
4. **One home folder per person that survives, on top of a system layer that is replaced.** Supported by Muse; Manus's restore list says what must survive.
5. **A fixed outbox folder; nothing else leaves.** Supported by Anthropic; the Muse export shows what happens without it.
6. **Uploads mounted read-only.** Supported by Managed Agents.
7. **Skills as folders the agent reads on demand, with pre-installed document tools.** Supported by Anthropic, Muse and OpenAI all converging on the same format. Treat skill folders as instructions and protect them from casual writes (Microsoft incident).
8. **Approval issued by something the sandbox cannot reach, shown outside the chat, bound to an exact scope.** Supported by Muse's design and, in the negative, by the NebuSec finding.

What to avoid:

- Treating reads as harmless once private data has been touched (Muse, November 2026).
- Allow-lists as the only defence against a tricked agent (Anthropic's own warning; Cowork; Perplexity).
- Rendering untrusted web pages in the same box as the user's files and keys (Muse).
- Letting an already-approved connector carry any file of any size out without a second look (Muse export).
- Promising persistence without backups (dots reports).

Where a self-hosted family assistant can do better than all five: user-visible undo through snapshots of the home folder; a guard and key store that are truly separate from the sandbox; and a per-person allow-list owned by the household rather than a vendor.

### Gaps
- No vendor has published measurements for file-based work beyond Anthropic's token figures. Claims that the "computer" makes agents more capable are otherwise reviewer opinion.
- No full hands-on comparison of the sandboxes by a major outlet (The Verge, Ars Technica, Simon Willison) was found or opened; a search for Simon Willison's commentary on these products returned nothing from his own site.
- ChatGPT agent's original July 2025 design (visual browser, text browser, terminal) could not be checked against a current official page because the feature is retired. Nothing about it is asserted here.
- Manus, Google, Perplexity and Microsoft are covered from third-party pages and search summaries only; each deserves a primary-source check before being quoted.
- The open-source "nanoMuse" rebuild (from the earlier notes) was not examined for how it handles sandbox, files and connectors. It is the closest public reference design and worth a separate look.
