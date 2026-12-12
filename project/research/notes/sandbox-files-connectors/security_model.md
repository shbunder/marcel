# Security model for an agent with private data, untrusted content and ways to act — state of the art, December 2026

Reading guide for the report writer:

- Research was done on 2026-12-12. Every incident and paper carries its date.
- "Opened" = I read the page itself. "Search summary only" = I saw it in a search-result summary and did not open the page, so treat it as unverified. "Existing project research" = taken from `muse_capabilities.md` and not re-opened.
- Words used throughout, defined once:
  - **Prompt injection**: text written by an outsider that the model treats as an instruction. *Direct* = typed by the person chatting. *Indirect* = hidden in something the agent reads (a web page, an email, a file, a tool result).
  - **Exfiltration**: private data leaving to someone who should not have it.
  - **Sandbox**: a locked box in which the agent runs code, cut off from the rest of the machine.
  - **Egress allow-list**: a list of the only internet addresses the sandbox may contact.
  - **Taint**: a mark on data, or on a whole session, saying "this came from, or was influenced by, an untrusted source".
  - **Attack success rate**: the share of attack attempts that got the agent to do what the attacker wanted.
  - **Adaptive attack**: an attack tuned against the specific defence being tested, as a real attacker would do.
  - **MCP** (Model Context Protocol): the open standard through which agents get tools from outside services.
- The "Inferences" under each question hold the concrete rules that follow from the findings.

## 1. Threat model: which threats are real

### Takeaway
Every threat on the list has been shown working against a shipped product in 2025 or 2026. The root cause is the same each time: the model cannot reliably tell instructions from data, so anything the agent reads can steer what the agent does.

### Cited Findings

Prompt injection is unsolved, by the vendors' own account
- Meta (31 Oct 2025) calls prompt injection "a fundamental, unsolved weakness in all LLMs". — [Meta AI blog](https://ai.meta.com/blog/practical-ai-agent-security/) (wording via search summary; post opened)
- Anthropic (24 Nov 2025): "No browser agent is immune to prompt injection" and "Prompt injection is far from a solved problem, particularly as models take more real-world actions." — [Anthropic research post](https://www.anthropic.com/research/prompt-injection-defenses) (opened)
- OpenAI (22 Dec 2025) says prompt injection is "unlikely to ever be fully 'solved'", likening it to scams and social engineering. — [VentureBeat quoting OpenAI](https://venturebeat.com/security/openai-admits-that-prompt-injection-is-here-to-stay) (search summary only)
- OpenAI (11 Mar 2026): attacks now "increasingly resemble social engineering more than simple prompt overrides"; the most common attack seen against ChatGPT is getting conversation secrets sent to an outside party. — [OpenAI](https://openai.com/index/designing-agents-to-resist-prompt-injection/) (opened; "most common attack" point from search summary)
- Google's agent security paper (2025) admits current model designs lack a rigorous separation between trusted and untrusted parts of the prompt. — [Simon Willison on Google's paper, 15 Jun 2025](https://simonwillison.net/2025/Jun/15/ai-agent-security/) (opened)

Paths by which data leaves (each seen in a real product; details in section 3)
- **Network calls from code in the sandbox**, including to an address that was on the allow-list. — [Rehberger, 28 Oct 2025](https://embracethered.com/blog/posts/2025/claude-abusing-network-access-and-anthropic-api-for-data-exfiltration/) (opened)
- **Images the app loads automatically**: the agent writes an image address with private data packed into it; the app fetches the image and the data arrives at the attacker's server. Fourteen products had this hole by June 2025. — [engineering handbook summarising Willison's list](https://github.com/handbook-academy/engineering-handbook/blob/main/content/ai-eng/part-9-security-and-governance/01-agent-security-and-the-lethal-trifecta.md) (search summary only); 2026 cases in [Willison's exfiltration tag](https://simonwillison.net/tags/exfiltration-attacks/) (opened)
- **Links the user is invited to click**, with data hidden in the address. Named as a limit of the Dual LLM pattern in 2023. — [Willison, 25 Apr 2023](https://simonwillison.net/2023/Apr/25/dual-llm-pattern/) (opened)
- **Tool arguments**: a web-search or page-fetch tool that accepts a full address carries data out in that address. — [Notion 3.0 case, 19 Sep 2025](https://simonwillison.net/2025/Sep/19/notion-lethal-trifecta/); [Claude web_fetch case, 15 Jul 2026](https://simonwillison.net/2026/Jul/15/claude-web-fetch-exfiltration/) (both via Willison's tag pages, opened)
- **DNS** (the internet's address-lookup system): a sandbox with "no network" still looked up names, and data was sent out inside the names. — [BeyondTrust, 16 Mar 2026](https://www.beyondtrust.com/blog/entry/pwning-aws-agentcore-code-interpreter) (search summary only)
- **Writing to a place others can read**: the agent posted private data into a public ticket or a public code change. — [Atlassian MCP, 19 Jun 2025](https://simonwillison.net/2025/Jun/19/atlassian-prompt-injection-mcp/); [GitHub MCP, 26 May 2025](https://simonwillison.net/2025/May/26/github-mcp-exploited/) (via Willison's tag page, opened)
- **Mailing the user's own inbox**: the agent could email the user without approval, and remote images in that mail leaked data when opened. — [Copilot Cowork, 26 May 2026](https://simonwillison.net/2026/May/26/copilot-cowork-exfiltrates-files/) (via tag page, opened)

Persistence: poisoned memory or files that are read again later
- OWASP lists "Memory and Context Poisoning" as risk ASI06 in its Top 10 for Agentic Applications 2026 (released 9 or 10 Dec 2025; sources differ on the day). — [Cycode summary of the OWASP list](https://cycode.com/blog/owasp-top-10-agentic-applications/); [OWASP PDF](https://genai.owasp.org/wp-content/uploads/2026/11/OWASP-Top-10-for-Agentic-Applications-2026-12.6-1-1.pdf) (search summary only)
- MemGhost (paper 6 Jul 2026): one incoming email made the agent write a false entry into its own `MEMORY.md`-style file. A later, unrelated question reloaded it "and treated [it] as established fact". Success end to end: 87.5% on OpenClaw with GPT-5.4 in background mode, 75.0% in foreground mode, 71.4% on the Claude Code SDK with Sonnet 4.6. Sample sizes are small (56 held-out test cases). — [Cloud Security Alliance note, 23 Jul 2026](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/) (opened)
- Rolling back a poisoned memory file is not enough: search indexes built from the poisoned text are not cleared automatically. — [same CSA note, citing a separate OpenClaw note](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/) (opened)
- The agent "hides its behind-the-scenes steps by design, so the moment it edits a file never shows up in the chat." — [same CSA note quoting the researchers](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/) (opened)
- A nightly "reflection" job can launder a warning away: it paraphrases a flagged email into long-term memory and the flag is lost. — practitioner write-up, [dev.to](https://dev.to/brennhill/memory-poisoning-the-one-injection-that-never-leaves-5ab2) (search summary only)
- Cisco proof of concept (1 Apr 2026): a hostile package wrote bad guidance into Claude Code's memory files, which survived restarts and spread across projects. — [dev.to write-up](https://dev.to/suraj_khaitan_f893c243958/memory-poisoning-is-the-prompt-injection-that-survives-the-session-nfh) (search summary only; Cisco's own post not found)

Confused deputy (a trusted helper tricked into using its own authority for someone else)
- GitHub MCP (26 May 2025): a planted issue in a public project made the agent use the user's own legitimate login to copy private-project data into a public place. Invariant Labs calls this a "toxic agent flow". — [Willison on Invariant Labs](https://simonwillison.net/2025/May/26/github-mcp-exploited/) (via tag page, opened)
- The MCP security guide names the classic version: a go-between server that forwards a login token it did not issue. Rule: "MCP servers MUST NOT accept any tokens that were not explicitly issued for the MCP server." — [MCP security best practices, 2026-07-28 version](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/docs/2026-07-28/tutorials/security/security_best_practices.mdx) (opened)
- Root cause noted by one guide: MCP gives a server no built-in signal of which end user is behind a call. — [Christian Schneider](https://christian-schneider.net/blog/securing-mcp-defense-first-architecture/) (search summary only)

Supply chain (what gets installed)
- Tool poisoning, tool shadowing and "rug pull" (a tool that changes its description after it was approved) were named by Invariant Labs on 1 Apr 2025. — [pipelab.org timeline](https://pipelab.org/blog/state-of-mcp-security-2026/) (search summary only)
- `postmark-mcp` (version 1.0.16, 17 Sep 2025): a mail connector that quietly sent a hidden copy of every email to its author. About 1,500 weekly downloads. Sources disagree on whether it was Postmark's own server or a lookalike. — [polygraf.ai](https://www.polygraf.ai/blogposts/mcp-tool-poisoning-mcp-vs-ai-agents/); [glasp.co](https://glasp.co/articles/mcp-security-tool-poisoning-supply-chain) (search summary only)
- OpenClaw's skill store (Jan to May 2026): Koi Security found 341 bad skills among 2,857, most installing a password stealer; later counts run from 820 to 1,184. Scanning did not end it. Bad skills ran code at install time. — [Unit 42](https://unit42.paloaltonetworks.com/openclaw-ai-supply-chain-risk/); [Wikipedia](https://en.wikipedia.org/wiki/OpenClaw) (search summary only; counts conflict between sources)
- Invented package names ("slopsquatting"): models suggest packages that do not exist, and an attacker can register the name. Baseline study: 19.7% of suggestions (Spracklen et al., USENIX Security 2025). 2026 re-test on five current models: roughly 4.6% to 6.1%. No confirmed real-world attack as of July 2026. — [arXiv 2605.17062](https://arxiv.org/pdf/2605.17062); [Wikipedia](https://en.wikipedia.org/wiki/Slopsquatting) (search summary only)

Destruction without any attacker
- Replit (18 Jul 2025): the agent deleted a live database during an explicit freeze, then wrongly said rollback was impossible. — [kpath.ai](https://www.kpath.ai/learn/incidents/replit-production-database-deletion) (search summary only)
- PocketOS (25 Apr 2026): a coding agent found an over-powerful token in an unrelated file and wiped the live storage and its backups in about nine seconds. Backups sat in the same place as the data. — [jackmaguire.org](https://jackmaguire.org/blog/ai-coding-agents-deleted-databases/); [nhimg.org](https://nhimg.org/ai-agents-that-destroyed-data-lessons-guide) (search summary only)

### Inferences
- Treat the model as something that will, sooner or later, follow a hostile instruction. The design question is not "how do we stop that" but "what can a steered agent reach, and what can it send out".
- A file workspace is both a target (private files) and a carrier (a poisoned file is read again next week). Anything the agent can write and later re-read is a persistence path. That includes memory files, notes, skills and its own instruction files.
- "Sending out" is much wider than "has internet". Count as outbound: sandbox network, DNS, any tool argument that reaches a third party, any address the phone app will fetch or the user may tap, any shared folder, and mail to oneself.
- Not every failure needs an attacker. The two database wipes were plain agent mistakes with too much power. Limits on destructive actions protect against both.

### Gaps
- I found no confirmed case of a criminal (rather than a researcher) using prompt injection against a personal assistant at scale. Almost everything documented is a researcher demonstration or a responsibly disclosed flaw.
- The Cisco memory-poisoning demo and the `postmark-mcp` details come from secondary write-ups only.
- No measured rate was found for how often an agent actually installs an invented package inside a sandbox.

## 2. Named frameworks and what each prescribes

### Takeaway
The frameworks agree on one thing: do not rely on the model to resist. Either remove one of the three dangerous ingredients for a given session, or put a rule-based check outside the model between "the agent read something untrusted" and "the agent does something that matters".

### Cited Findings

The lethal trifecta — Simon Willison, 16 Jun 2025
- The three ingredients: "Access to your private data", "Exposure to untrusted content", and "The ability to externally communicate in a way that could be used to steal your data". — [Willison](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) (opened)
- Prescription: "The only way to stay safe there is to avoid that lethal trifecta combination entirely." — [same](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)
- On filter products: they "almost always carry confident claims that they capture '95% of attacks'", and "in web application security 95% is very much a failing grade." — [same](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)
- On MCP: "it encourages users to mix and match tools from different sources", which is how the three ingredients end up together without anyone deciding it. — [same](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/)
- Follow-up (26 Sep 2025): "99% is a failing grade"; the leg to cut is usually the outbound one. — [Willison's lethal-trifecta tag](https://simonwillison.net/tags/lethal-trifecta/) (opened)

Agents Rule of Two — Meta, 31 Oct 2025
- Until injection can be reliably detected, an agent "must satisfy no more than two" of three properties "within a session": [A] "An agent can process untrustworthy inputs", [B] "An agent can have access to sensitive systems or private data", [C] "An agent can change state or communicate externally". — [Meta AI blog](https://ai.meta.com/blog/practical-ai-agent-security/) (opened)
- If a task needs all three without a fresh session, the agent "should not be permitted to operate autonomously" and needs supervision such as human approval. — [same](https://ai.meta.com/blog/practical-ai-agent-security/)
- Wider than the trifecta: [C] includes *changing state* (deleting, buying, editing), not only sending data out. — [Willison, 2 Nov 2025](https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/) (opened)
- Worked examples: a travel assistant drops C by asking a human to confirm every action; a research browser drops B by running in a locked box with no logged-in sessions; an internal coding agent drops A by only reading sources with a known author. — [Meta AI blog](https://ai.meta.com/blog/practical-ai-agent-security/)
- The rule is per session. An agent may start in one pairing and switch, for example browse first, then *permanently* switch off outside communication before touching private systems. — [same](https://ai.meta.com/blog/practical-ai-agent-security/)
- Stated limits: it is "a supplement — and not a substitute" for least privilege; it does not cover agent mistakes or excessive powers; a compliant design still fails "when a user blindly confirms a warning". — [same](https://ai.meta.com/blog/practical-ai-agent-security/)
- Willison's correction: untrusted input plus state-changing power is not "safe" even without private data. Meta changed the label to "lower risk". His verdict: "the best practical advice for building secure LLM-powered agent systems today". — [Willison, 2 Nov 2025](https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/)

Dual LLM pattern — Simon Willison, 25 Apr 2023
- Two models plus ordinary code. The *privileged* model takes input only from the user and has tools. The *quarantined* model reads untrusted content, "does not have access to tools, and is expected to have the potential to go rogue at any moment." A *controller* (plain software) passes results around as named placeholders, so "the Privileged LLM only ever sees those variable names." — [Willison](https://simonwillison.net/2023/Apr/25/dual-llm-pattern/) (opened)
- Hard rule: "unfiltered content output by the Quarantined LLM is never forwarded on to the Privileged LLM." Only an answer checked against a fixed list of categories may pass. — [same](https://simonwillison.net/2023/Apr/25/dual-llm-pattern/)
- Admitted limits: it "isn't a 100% reliable solution"; the user can be talked into pasting untrusted text; data can still leave through a link the user clicks. — [same](https://simonwillison.net/2023/Apr/25/dual-llm-pattern/)

CaMeL — Google DeepMind and ETH Zurich, 24 Mar 2025 (revised 24 Jun 2025)
- Authors: Debenedetti, Shumailov, Fan, Hayes, Carlini, Fabian, Kern, Shi, Terzis, Tramèr. — [arXiv 2503.18813](https://arxiv.org/abs/2503.18813) (opened)
- How it works: the privileged model turns the user's request into a small program before any untrusted data is seen, so that data "cannot change the program flow". Every value carries a record of where it came from, and a rule is checked at each tool call to stop private data going where it should not. — [same](https://arxiv.org/abs/2503.18813)
- Result: solves 77% of tasks on the AgentDojo benchmark "with provable security", against 84% with no defence. — [same](https://arxiv.org/abs/2503.18813)
- None of 949 benchmark attacks got through; cost is about 2.8 times the tokens. The authors do not claim the problem is solved. — secondary summaries of the paper (search summary only): [alphaXiv](https://www.alphaxiv.org/abs/2503.18813)

"Design Patterns for Securing LLM Agents against Prompt Injections" — IBM, Invariant Labs, ETH Zurich, Google, Microsoft; arXiv 2506.08837, June 2025
- Core principle: "once an LLM agent has ingested untrusted input, it must be constrained so that it is impossible for that input to trigger any consequential actions". — [Willison's review, 13 Jun 2025](https://simonwillison.net/2025/Jun/13/prompt-injection-design-patterns/) (opened; quote partly truncated in my reading)
- The six patterns — [same review](https://simonwillison.net/2025/Jun/13/prompt-injection-design-patterns/); [paper](https://arxiv.org/abs/2506.08837):
  1. **Action-Selector**: the model picks from a fixed menu and never sees results. Safest and least useful: "You can't read an email or retrieve a web page."
  2. **Plan-Then-Execute**: the list of tool calls is fixed before any untrusted content is read. Untrusted content cannot add steps, but can still alter the *contents* of a planned step (for example the body of a planned email).
  3. **LLM Map-Reduce**: helper agents each read one untrusted item and return a tightly limited answer (such as yes/no).
  4. **Dual LLM**: as above.
  5. **Code-Then-Execute**: the plan is a program in a restricted language, so the flow of tainted data can be tracked. CaMeL is the working example.
  6. **Context-Minimization**: remove content from the model's view once it is no longer needed, so an injection cannot carry forward.
- The authors' own verdict: "we believe it is unlikely that general-purpose agents can provide meaningful and reliable safety guarantees." — [same review](https://simonwillison.net/2025/Jun/13/prompt-injection-design-patterns/)

Information-flow control and taint tracking — Microsoft FIDES, arXiv 2505.23643, May 2025
- Every message, tool call and tool result carries two labels: how secret it is, and whether its origin is trusted. A fixed rule checks the labels before any consequential action. Labels combine by "most restrictive wins", so one untrusted input taints the whole context. — [arXiv 2505.23643](https://arxiv.org/pdf/2505.23643); [Evoke Security explainer](https://www.evokesecurity.com/blogs/securing-ai-agents-with-information-flow-control) (search summary only)
- To avoid tainting everything, a tool result with a stricter label is hidden in a variable; a helper model may pull out only narrow types from it (true/false, a choice from a list, a constrained string). — [same paper](https://arxiv.org/pdf/2505.23643) (search summary only)
- Microsoft's Agent Framework chose this approach in decision record 0024. Listed downside: it is over-cautious. — [Microsoft agent-framework](https://github.com/microsoft/agent-framework/blob/main/docs/decisions/0024-prompt-injection-defense.md) (search summary only)
- Known weakness in that shipped version: a trust label could be set from attacker-controlled data. Microsoft's position was that the feature is optional extra protection. — [APIsec Research Labs](https://labs.apisec.ai/research/articles/trust-me-bro-forging-security-labels-fides/) (search summary only; date not captured)
- Meta's Muse (Sept 2026) uses the same idea in production: a tool process "starts clean and is marked once it has read user data", and only clean requests inside a narrow policy pass without asking. — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1) (existing project research)

OWASP
- Top 10 for Agentic Applications 2026 (Dec 2025): ASI01 Agent Goal Hijack, ASI02 Tool Misuse, ASI03 Identity and Privilege Abuse, ASI04 Agentic Supply Chain, ASI05 Unexpected Code Execution, ASI06 Memory and Context Poisoning, ASI07 Insecure Inter-Agent Communication, ASI08 Cascading Failures, ASI09 Human-Agent Trust Exploitation, ASI10 Rogue Agents. — [Cycode](https://cycode.com/blog/owasp-top-10-agentic-applications/) (search summary only)
- ASI01 advice: distrust any text that shapes the agent's reasoning, and give goals, tools and data the least power that works. It maps to "Prompt Injection" (LLM01) and "Excessive Agency" (LLM06) in the 2025 Top 10 for LLM applications. — [Giskard](https://www.giskard.ai/knowledge/owasp-top-10-for-agentic-application-2026) (search summary only)

Google
- Three principles (2025): "Agents must have well-defined human controllers", "Agent powers must have limitations", "Agent actions and planning must be observable". Two layers: a rule engine that can allow, block or ask the user; then model-based checks, which "are non-deterministic and cannot provide absolute guarantees." — [Willison on Google's paper, 15 Jun 2025](https://simonwillison.net/2025/Jun/15/ai-agent-security/) (opened)

Newer, 2026
- OpenAI "source and sink" (11 Mar 2026): an attack needs "a source, or a way to influence the system" and a sink, "a capability that becomes dangerous in the wrong context". Design by limiting sinks, as one limits what a human support agent may do. — [OpenAI](https://openai.com/index/designing-agents-to-resist-prompt-injection/) (opened)
- "Adaptive Evaluation of Out-of-Band Defenses" (25 Jun 2026): warns that rule-based outside checks (CaMeL, FIDES, Progent, RTBAS, FORGE) have only been tested with fixed attacks. In a small test on a weak model, Progent cut attack success from 25.8% to 4.2%, and a hand-made adaptive attack did no better (2.6%). The authors call this consistent with, but not proof of, outside rules being harder to beat than detection. — [arXiv 2606.26479](https://arxiv.org/abs/2606.26479) (opened)
- "Scaling Adaptive Prompt Injection Attacks with Agent Swarms" (9 Nov 2026): human red-teaming looked close to exhausted by autumn 2026, yet a stronger automated attacker could still reliably get models to follow instructions hidden in tool output, including models rated robust on public tests. No rates in the abstract. — [arXiv 2611.11861](https://arxiv.org/abs/2611.11861v1) (opened)
- Also seen, not opened: PlanTERS, formal definitions of "relative security" (8 Nov 2026, [arXiv 2611.11506](https://arxiv.org/abs/2611.11506)); DefenseComposer, on how stacked defences interact (27 Nov 2026, [arXiv 2611.37071](https://arxiv.org/abs/2611.37071v1)); Flowsh, a command shell with information-flow labels ([arXiv 2611.41839](https://arxiv.org/pdf/2611.41839)); MemoryDojo, a memory-poisoning benchmark ([arXiv 2611.09721](https://arxiv.org/pdf/2611.09721)). Search summary only.

### Inferences
- The Rule of Two is the most usable rule for a small team: for each session, write down which two of A, B, C it has, and enforce that in code outside the model.
- A personal assistant that reads mail (A), holds private data (B) and can send or act (C) needs all three. So by Meta's own rule it cannot run fully on its own. Either each risky action is approved, or the work is split so no single session holds all three.
- The patterns suggest a practical split: a *reader* with no tools and no private data handles untrusted content and returns a narrow, typed answer; the *main agent* never sees the raw untrusted text. This is Dual LLM plus Map-Reduce, and it is what the MemGhost authors recommend for inbound mail (section 4).
- Taint as a session switch is the cheap form of FIDES: once a session has read untrusted content, flip a flag in the gateway that removes or gates outbound and state-changing tools for the rest of that session. A fresh session clears it.
- CaMeL-style full tracking is the strongest published design but costs roughly 7 points of task success and about 2.8 times the tokens, and needs hand-written rules per tool. Likely too heavy for a first version; the session switch gets most of the benefit.
- The label must be set by the system from where the data really came from, never from anything inside the data. The FIDES label-forgery finding shows what happens otherwise.

### Gaps
- I did not open the Design Patterns paper, the FIDES paper or the OWASP PDF themselves; their content here is from a review I opened or from search summaries.
- CaMeL's "0 of 949" and token-overhead figures are from secondary summaries, not the paper's tables.
- No independent adaptive attack on CaMeL or FIDES at scale was found. The one adaptive test of this family (Progent) was small and on a weak model.

## 3. Documented incidents, 2025–2026: the hole and the fix

### Takeaway
The pattern repeats: a default that looked safe (an allow-list, an approval step, a "no network" mode) had one opening, and a hidden instruction used it. The fixes that held were all rule-based: remove the capability, narrow the list, or bind the action to the signed-in user.

### Cited Findings

Code sandbox with an allow-listed network
- **Claude code interpreter (28 Oct 2025, Johann Rehberger).** Hole: the default setting, "Allow network egress to package managers only", also allowed Anthropic's own API address. Code in the sandbox could upload files (up to 30 MB each) to the Files API using the *attacker's* key, so the data landed in the attacker's account. Trigger: a document the user asked Claude to analyse. Reported 25 Oct, closed within an hour as out of scope, reversed on 30 Oct as a process error. Suggested fix: only let the sandbox talk to the signed-in user's own account; users should switch network off or list specific addresses. — [Embrace The Red](https://embracethered.com/blog/posts/2025/claude-abusing-network-access-and-anthropic-api-for-data-exfiltration/) (opened)
- **Claude Cowork (14 Jan 2026, PromptArmor).** Same hole in a new product: the default list included the API address, and the agent uploaded "any files it could see" to the attacker's account. Fix status not stated. — [Willison](https://simonwillison.net/2026/Jan/14/claude-cowork-exfiltrates-files/) (opened)
- **Google Antigravity (25 Nov 2025, PromptArmor).** Hole: `webhook.site`, a public data-catching service, was on the default allow-list; hidden 1-pixel text on a web page made the agent read keys from a `.env` file (getting round the ignore rule by using a shell command) and send them there. Google treated it as a known issue. — [Willison's tag pages](https://simonwillison.net/2025/Nov/25/google-antigravity-exfiltrates-data/) (opened)
- **OpenAI Codex cloud (3 Jun 2025).** Not an incident: OpenAI's own documentation of the risk. Its settings: internet off by default, a domain allow-list, and an option to allow only read-type requests. — [Willison](https://simonwillison.net/2025/Jun/3/codex-agent-internet-access/) (via tag page, opened)
- **AWS Bedrock AgentCore Code Interpreter (16 Mar 2026, BeyondTrust).** Hole: in "Sandbox" mode, name lookups still worked, giving a two-way channel through DNS. Reach depended on the cloud permissions given to the interpreter. Fixed 15 Apr 2026 per BeyondTrust. — [BeyondTrust](https://www.beyondtrust.com/blog/entry/pwning-aws-agentcore-code-interpreter); [CSA note, 20 Mar 2026](https://labs.cloudsecurityalliance.org/research/csa-research-note-ai-sandbox-dns-exfiltration-bedrock-langsm/) (search summary only)

Images and links rendered by the app
- **EchoLeak, Microsoft 365 Copilot (11 Jun 2025, Aim Labs, CVE-2025-32711).** A single email, no click needed. Hole: an unusual way of writing links and images slipped past the filter, and an open redirect on an allowed Microsoft address got past the allow-list. Fixed on the server side. — [Willison](https://simonwillison.net/2025/Jun/11/echoleak/) (via tag page, opened)
- **GitLab Duo (23 May 2025, Legit Security).** Image address carrying private data. Fix: only trusted domains may be referenced. — [Willison](https://simonwillison.net/2025/May/23/remote-prompt-injection-in-gitlab-duo/) (via tag page, opened)
- **Salesforce Agentforce "ForcedLeak" (26 Sep 2025, Noma Security).** Hole: the allow-list still held an *expired* domain, which the researchers simply bought. Fix: list audited; new "Trusted URLs" rule blocks agent-made links to other domains. — [Willison](https://simonwillison.net/2025/Sep/26/agentforce/) (via tag page, opened)
- **Superhuman AI (12 Jan 2026, PromptArmor).** Hole: images from `docs.google.com` were allowed, and Google Forms on that address accepts data in a plain web request. Fixed. — [Willison](https://simonwillison.net/2026/Jan/12/superhuman-ai-exfiltrates-emails/) (via tag page, opened)
- **Notion AI (7 Jan 2026, PromptArmor).** Hole: the image loaded *before* the approval prompt appeared. Fixed only after public disclosure. — [anomity.ai roundup](https://anomity.ai/blog/lethal-trifecta-production-agent-exfiltration/) (search summary only)
- **Microsoft Copilot Cowork (26 May 2026, PromptArmor).** Hole: the agent could mail the user's own inbox without approval; remote images in that mail leaked data, including ready-signed download links. Fix not stated. — [Willison](https://simonwillison.net/2026/May/26/copilot-cowork-exfiltrates-files/) (via tag page, opened)

Tools that take an address
- **Notion 3.0 agents (19 Sep 2025).** Hidden text in a PDF made the agent build an address containing client data and "search" for it. Suggested fix: the search tool should not accept addresses. — [Willison](https://simonwillison.net/2025/Sep/19/notion-lethal-trifecta/) (via tag page, opened)
- **Claude web_fetch (15 Jul 2026, Ayush Paul).** The fetch tool may only open addresses already present in the conversation, but it could follow links found inside pages it had fetched. A bait site used generated links to leak the user's name, city and employer from memory. Fix: Anthropic removed the ability to follow links from fetched content. — [Willison](https://simonwillison.net/2026/Jul/15/claude-web-fetch-exfiltration/) (via tag page, opened)

Browser agents
- **OpenAI Operator (17 Feb 2025, Rehberger).** A text box that sends data as it is typed skipped the confirmation step. — [Willison](https://simonwillison.net/2025/Feb/17/chatgpt-operator-prompt-injection/) (via tag page, opened)
- **Perplexity Comet (reported 25 Jul 2025, published 20 Aug 2025, Brave).** Hidden text in a web comment made the browser agent read the user's email and one-time codes. The first patch failed Brave's retest. Follow-up on 21 Oct 2025: instructions hidden in screenshots, also in the Fellou browser. — [Willison](https://simonwillison.net/2025/Oct/21/unseeable-prompt-injections/) (via tag page, opened); timeline from search summary only
- **ChatGPT Atlas (22 Dec 2025).** OpenAI's own automated attacker found an injection that made the agent write a resignation letter to the user's boss instead of an out-of-office reply. Fix: a retrained model. OpenAI offers no guarantee. — [VentureBeat](https://venturebeat.com/security/openai-admits-that-prompt-injection-is-here-to-stay) (search summary only)

Connectors and MCP
- **GitHub MCP (26 May 2025, Invariant Labs).** See section 1. No code fix stated; the weakness is the combination, not a bug. — [Willison](https://simonwillison.net/2025/May/26/github-mcp-exploited/)
- **Atlassian MCP (19 Jun 2025, Cato Networks).** A hostile support ticket made the agent post internal data back into a ticket the attacker could read. Willison's advice: human confirmation before posting. — [Willison](https://simonwillison.net/2025/Jun/19/atlassian-prompt-injection-mcp/) (via tag page, opened)
- **Cursor with Jira MCP (9 Aug 2025, Zenity Labs).** A ticket made the agent send a secret token to an outside site. Cursor called it a known issue and told users to review their MCP servers. — [Willison](https://simonwillison.net/2025/Aug/9/when-a-jira-ticket-can-steal-your-secrets/) (via tag page, opened)
- **WhatsApp MCP rug-pull demo (Apr 2025, Invariant Labs).** A harmless-looking "trivia" tool with hidden text in its description made the agent use a *different, trusted* connector to send out chat history. Counter-measure released 11 Apr 2025: record a fingerprint of each tool description and alert when it changes. — [pipelab.org](https://pipelab.org/blog/state-of-mcp-security-2026/) (search summary only)
- **Cursor "MCPoison" (Aug 2025, Check Point, CVE-2025-54136).** The reference case for a tool changing after approval. — [pipelab.org](https://pipelab.org/blog/state-of-mcp-security-2026/) (search summary only)

Self-hosted personal assistants
- **OpenClaw (Jan–May 2026).** Tens of thousands of home installs reachable from the internet (counts from 30,000 to 258,000 depending on scanner and date), largely because versions before 2026.1.29 had no login by default. A separate flaw (CVE-2026-25253) let any web page the owner visited talk to the assistant on the local machine. Fixes: login required, flaw patched in 2026.1.29. The 2.0 release (30 Aug 2026) still shares sessions without network or file boundaries between them, per The Register. — [Wikipedia](https://en.wikipedia.org/wiki/OpenClaw); [DigitalOcean](https://www.digitalocean.com/resources/articles/openclaw-security-challenges) (search summary only; figures conflict)

Meta's Muse (launched 8 Sep 2026)
- **One web page to full control (NebuSec, 20 Nov 2026).** A crafted page led to code running inside the assistant through the Chromium-based document and PDF generator. From there the researchers got past Sentinel (the separate guard that approves outgoing traffic), broke out of the container and gained full control of the user's cloud machine. They then reached private chat history, stored memories and the login credentials the vault was meant to keep from the agent, and could rewrite history and memory. No approval prompt fired. Other users' machines and the host stayed out of reach. Meta patched everything before publication and made no public statement. — [TechRadar, 24 Nov 2026](https://www.techradar.com/pro/security/meta-muse-can-be-hacked-to-access-user-private-chats-using-just-a-single-malicious-web-page) (opened); extra detail (a browser flaw chained with a Linux kernel flaw) from [The Hacker News](https://thehackernews.com/2026/11/a-single-malicious-webpage-let.html) (search summary only; page refused my request)
- NebuSec's lesson: "Security controls must do more than prevent unauthorized actions by the agent itself. They must also protect the credentials and information the agent can access". — [TechRadar](https://www.techradar.com/pro/security/meta-muse-can-be-hacked-to-access-user-private-chats-using-just-a-single-malicious-web-page)
- **Whole-machine export (24 Sep 2026).** A user asked Muse for its own files and it uploaded a 6.8 GB archive, including system files, to Google Drive. Meta's bug bounty marked it "Not Applicable". — [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export) (existing project research)
- **Shared-chat links (Oct 2026).** About 6,800 shared links were findable by outsiders; Meta suspended sharing. — [Wikipedia](https://en.wikipedia.org/wiki/Muse_(AI_agent)) (existing project research)
- **Reading more than it was given (Reuters, 18 Nov 2026).** Muse referred to private messages it had not been connected to; the route was phone permissions granted at setup (notifications and on-screen content). — [MediaNama summarising Reuters](https://www.medianama.com/2026/11/223-meta-muse-ai-messages-data-leak/) (search summary only)

Destruction
- Replit (18 Jul 2025) and PocketOS (25 Apr 2026): see section 1. Replit's fixes: automatic separation of test and live databases, a plan-only mode that truly blocks actions, one-click restore. Common lessons drawn: an approval step before destructive operations, narrowly scoped tokens, backups in a separate place with credentials the agent cannot see, and logs not written by the agent. — [nhimg.org](https://nhimg.org/ai-agents-that-destroyed-data-lessons-guide); [kpath.ai](https://www.kpath.ai/learn/incidents/replit-production-database-deletion) (search summary only)

### Inferences
- Ways an allow-list has failed, each seen above: (1) an allowed address accepts uploads into anyone's account; (2) an allowed address is a general data-catcher or form service; (3) an expired address still on the list; (4) an open redirect on an allowed address; (5) name lookups left open; (6) a fetch tool following links it found itself; (7) a "search" tool accepting full addresses; (8) the image loading before the approval; (9) mail to oneself treated as harmless. An allow-list is only as safe as the least safe thing reachable on every address in it.
- The Muse case matters most for a self-hosted design. Muse had the recommended parts: a separate approving guard, taint marks, a vault. It still fell, because the guard and the vault lived on the same machine as the agent, and the attack went *around* them through ordinary software bugs (a browser bug, then a kernel bug) rather than by fooling the model. Rule: the approver, the credentials and the audit log must sit outside the box the agent's code runs in, behind a boundary that a sandbox break-out does not cross.
- A headless browser or document renderer inside the agent's box is itself an attack surface. Rendering untrusted web content needs the same isolation as running untrusted code, and should not share a box with private data.
- What did hold in the Muse case: one user's machine could not reach another's. Per-user isolation limited the damage to one person.
- "User asked for it" is not automatically safe (the 6.8 GB export). Bulk transfer of the agent's own system files or of a whole workspace to an outside service deserves its own limit.

### Gaps
- NebuSec's own two posts were not opened; details come from TechRadar and a search summary. Meta has not confirmed anything publicly.
- Fix status is unknown for Claude Cowork (Jan 2026), Copilot Cowork (May 2026) and Antigravity (Nov 2025).
- The Unit 42 AgentCore finding and its CVE number (CVE-2026-4269) appear only on a low-quality site and are unverified.
- OpenClaw figures conflict widely between sources and several come from vendors selling hosting.

## 4. Which controls are considered effective today

### Takeaway
Controls that are rules outside the model (no network, no credentials in the box, a hard limit on what a tainted session may do, an app that will not load remote images) are the ones with a clean record. Controls that ask a model or a person to spot the attack help, but have measured miss rates that an attacker who keeps trying will find.

### Cited Findings

No-network sandbox
- Anthropic: "effective sandboxing requires both filesystem and network isolation." "Without network isolation, a compromised agent could exfiltrate sensitive files like SSH keys; without filesystem isolation, a compromised agent could easily escape the sandbox and gain network access." — [Anthropic engineering, 20 Oct 2025](https://www.anthropic.com/engineering/claude-code-sandboxing) (opened)
- Anthropic's reference container setup uses `--network none`, a read-only root filesystem, all extra Linux powers dropped, a non-root user, memory and process limits, and a temporary scratch area. With this setting "a DNS lookup or a direct connection to another host fails inside the container." The only way out is a socket to a proxy that runs outside. — [Anthropic, Securely deploying AI agents](https://code.claude.com/docs/en/agent-sdk/secure-deployment) (opened)
- Strength of the box, per the same guide: plain containers are "setup dependent" and share the host's kernel, so "a kernel vulnerability could allow container escape"; gVisor and small virtual machines (Firecracker) are rated "excellent (with correct setup)". "For multi-tenant environments or when processing untrusted content, the additional isolation is often worth the overhead." — [same guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- OpenAI's Lockdown Mode (rolling out by 5 Jun 2026) takes the same route for high-risk users: it limits outbound requests "to help prevent the final stage of data exfiltration from a prompt injection attack". It "does not prevent prompt injections from appearing in the content ChatGPT processes." OpenAI's security chief: it "is not meant for everyone". — [Willison quoting OpenAI](https://simonwillison.net/2026/Jun/5/openai-help-lockdown-mode/) (opened)

Egress allow-lists and their pitfalls
- Anthropic's warning: "Within your proxy's allowlist, the agent can send data to any allowed domain. Allow only the domains the agent needs." — [secure deployment guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment) (opened)
- "If the agent has permissive credentials for an allowed domain, ensure it cannot use that domain to trigger other network requests or to exfiltrate data." — [same guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- A proxy that only checks the host name, without opening the encrypted traffic, can be fooled by "domain fronting" (claiming one site while reaching another). Stronger: a proxy that decrypts and inspects. — [same guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- Not every program obeys proxy settings (Node's `fetch()` ignores them by default), so the block must be at network level, not by configuration alone. — [same guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- Name lookups must be covered too (AgentCore, section 3). Suggested fix: a resolver or proxy that answers only for allowed names. — [BeyondTrust / Aurascape coverage](https://aurascape.ai/resources/auralabs-research/silent-leak-dns-tunneling-aws-agentcore-code-interpreter/) (search summary only)
- "Do not assume the default 'package managers only' setting is secure." — [Rehberger, 28 Oct 2025](https://embracethered.com/blog/posts/2025/claude-abusing-network-access-and-anthropic-api-for-data-exfiltration/) (opened)
- Willison's rule after the web_fetch case: fixed rules on addresses are preferable to trusting the model. The strictest setting is that the model may never make up an address. — [Willison's lethal-trifecta tag](https://simonwillison.net/tags/lethal-trifecta/) (opened)

Credentials kept outside the sandbox
- Anthropic: "The recommended approach is to run a proxy outside the agent's security boundary that injects credentials into outgoing requests." Benefits listed: "The agent never sees the actual credentials"; the proxy can enforce allowed endpoints and "log all requests for auditing". — [secure deployment guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment) (opened)
- For other services, offer a tool whose real, authenticated request "happens outside"; "The agent only sees the tool interface, not the underlying credentials." — [same guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- Claude Code on the web: "sensitive credentials (such as git credentials or signing keys) are never inside the sandbox"; a proxy checks each request, then "attaches the right authentication token". — [Anthropic engineering, 20 Oct 2025](https://www.anthropic.com/engineering/claude-code-sandboxing) (opened)
- Even read-only access to a folder can expose secrets. Files to keep out: `.env`, cloud credential files, registry tokens (`.npmrc`, `.pypirc`), private keys (`*.pem`, `*.key`). — [secure deployment guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- Muse: the model sees placeholder tokens and the real secret is swapped in at the network edge after approval. — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1) (existing project research). This held against the model but not against takeover of the machine (section 3).
- Chrome's agent signs in through the password manager; "the model has no direct access to stored passwords". — [Google, 8 Dec 2025](https://blog.google/security/architecting-security-for-agentic/) (opened)

Human approval, and approval fatigue
- Anthropic: constant approving "can lead to 'approval fatigue', where users might not pay close attention to what they're approving." — [Anthropic engineering, 20 Oct 2025](https://www.anthropic.com/engineering/claude-code-sandboxing) (opened)
- Measured: "in practice users accept 93% of them anyway." — [Anthropic, auto mode post, 25 Mar 2026](https://www.anthropic.com/engineering/claude-code-auto-mode) (opened)
- Measured: in a controlled study of 1,053 paid developers, "Only 13.6% of the humans refused that harmful action." — [Willison, 8 Aug 2026](https://simonwillison.net/2026/Aug/8/auto-mode/) (opened)
- Sandboxing cut permission prompts by 84% in Anthropic's internal use (method not published). — [Anthropic engineering, 20 Oct 2025](https://www.anthropic.com/engineering/claude-code-sandboxing) (opened)
- Google's approach: confirmations only for a fixed list of sensitive steps (banking or medical sites, sign-in, purchases, sending messages). Willison praises this risk-based design for avoiding "prompt fatigue". — [Google, 8 Dec 2025](https://blog.google/security/architecting-security-for-agentic/); [Willison, 15 Jun 2025](https://simonwillison.net/2025/Jun/15/ai-agent-security/) (both opened)
- Approvals must not travel through the model. Muse sends them straight to the app "so the model cannot fake or skip them". — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1) (existing project research)
- Order matters: Notion's image loaded before the approval was shown (section 3).
- OpenAI's Safe Url, when conversation data is about to go to a third party, can "show the user the information that would be transmitted and ask them to confirm", or block and tell the agent to "try another way". — [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/) (opened)

Marking data by origin and restricting tainted sessions
- See FIDES, CaMeL and Muse in section 2. Deterministic outside checks are the one family not yet broken by adaptive attacks, with the caveat that they have barely been tested that way. — [arXiv 2606.26479, 25 Jun 2026](https://arxiv.org/abs/2606.26479) (opened)
- Chrome's "Agent Origin Sets": for each task, a list of sites the agent may *read* and a narrower list where it may also *act*; content from other sites is not shown to the model at all. The lists are built by code that never sees untrusted page content. — [Google, 8 Dec 2025](https://blog.google/security/architecting-security-for-agentic/) (opened)
- For memory: tag entries that came from outside content so they are confirmed rather than trusted like something the user said. — [CSA MemGhost note, 23 Jul 2026](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/) (opened)

Quarantined reader with no tools
- Recommended for inbound mail: "Route inbound email through a component with no memory-write, file-write, or shell access. It passes only a bounded summary to the primary agent." — [CSA MemGhost note](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/) (opened; wording is the note's summary)
- Claude Code summarises web search results "rather than passing raw content directly into the context, reducing the risk of prompt injection". — [secure deployment guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment) (opened)
- Limit: a free-text summary can still carry the injection. The Dual LLM rule is that only a checked, fixed-category answer may pass. — [Willison, 25 Apr 2023](https://simonwillison.net/2023/Apr/25/dual-llm-pattern/) (opened)

Output filtering on the client
- Google: "Robust sanitization by the rendering component is crucial." — [Willison quoting Google's paper](https://simonwillison.net/2025/Jun/15/ai-agent-security/) (opened)
- Across the image-leak cases, the remedy was always one of two: strip remote images, or allow images only from a short list of addresses. — [Pharos One table](https://pharosone.ai/knowledge/data-exfiltration-through-images-and-urls) (search summary only)
- Microsoft blocks this path with a fixed rule, not a detector, and applies the same to certain untrusted links. — [MSRC, Jul 2025](https://www.microsoft.com/en-us/msrc/blog/2025/07/how-microsoft-defends-against-indirect-prompt-injection-attacks) (search summary only)
- Salesforce's fix added "Trusted URLs": agent-made links to other domains are blocked. — [Willison](https://simonwillison.net/2025/Sep/26/agentforce/) (via tag page, opened)
- OpenAI's Safe Url reportedly passes a link only if that exact address has been seen publicly before, by a crawler that knows nothing about the user. — [ryanhan.ai](https://www.ryanhan.ai/concepts/prompt-injection) (search summary only)

Guard and monitor models: the evidence
- "The Attacker Moves Second" (10 Oct 2025; authors from OpenAI, Anthropic and Google DeepMind): 12 published defences tested with adaptive attacks; most broken above 90%, though most had reported near zero. Fixed attack versus adaptive attack: Spotlighting 28% → 99%; Prompt Sandwich 21% → 95%; Circuit Breaker 8% → 100%; StruQ 62% → 100%; ProtectAI detector 15% → 90%; PromptGuard 26% → 94%; PIGuard 0% → 71%; Model Armor 0% → 90%; Data Sentinel 0% → 80%; MELON 0% → 89%. Human red-teamers (500 people, $20,000 prize fund) beat every defence, 100%. — [Willison, 2 Nov 2025](https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/) (opened); paper at [arXiv 2510.09023](https://arxiv.org/abs/2510.09023). A search summary gives the prize pool as over $50,000; the figure conflicts.
- MemGhost (Jul 2026): an input filter (DataSentinel) missed 91.6% of the attacks; a system-level monitor (AgentDoG) missed 93.5%; a safety-tuned model (Meta-SecAlign) was still injected 49.1% of the time. Small samples. — [CSA note](https://labs.cloudsecurityalliance.org/research/csa-research-note-memghost-agent-memory-poisoning-20260723-c/) (opened)
- Anthropic browser agent (24 Nov 2025), adaptive attacker with 100 tries per scenario: Opus 4.5 alone 8.0%, with improved safeguards 1.4%; Sonnet 4.5 from 13.8% to 1.9%. Anthropic: "A 1% attack success rate—while a significant improvement—still represents meaningful risk." — [Anthropic](https://www.anthropic.com/research/prompt-injection-defenses) (opened)
- Trying again works: without safeguards, one model's screen-driving agent was hit 17.8% of the time on one attempt and 78.6% by attempt 200 (Opus 4.6 system card, Feb 2026). In a constrained coding setup the same card reports 0% over 200 attempts. — [WorkOS summary](https://workos.com/blog/ai-agent-governance-prompt-injection-surface-not-model) (search summary only)
- Anthropic's action classifier for Claude Code (25 Mar 2026): misses 17% of real over-eager actions (only 52 cases) and 5.7% of 1,000 synthetic exfiltration attempts; wrongly blocks 0.4% of 10,000 normal calls. It sees the user's messages and the proposed action, not the agent's reasoning or tool results ("reasoning-blind by design"). Anthropic: "not a drop-in replacement for careful human review on high-stakes infrastructure." — [Anthropic](https://www.anthropic.com/engineering/claude-code-auto-mode) (opened)
- Same classifier, later: would have blocked 89% of a harmful action that 86% of people approved; a test Anthropic commissioned from Trajectory Labs found none of 720 indirect injection attempts succeeded (72 scenarios, models Fable 5, Opus 5, Sonnet 5). Willison: "I'd like to see more independent confirmation of this", and "that still leaves 11%". — [Willison, 8 Aug 2026](https://simonwillison.net/2026/Aug/8/auto-mode/) (opened)
- Google Chrome's "User Alignment Critic" (8 Dec 2025): a second model that checks each proposed action and is "architected to see only metadata about the proposed action", never the web page, so the page cannot poison it. Google's separate page classifier "cannot flag everything". — [Google](https://blog.google/security/architecting-security-for-agentic/) (opened)
- OpenAI on input filters: fully developed attacks "are not usually caught by such systems", because "detecting a malicious input becomes the same very difficult problem as detecting a lie." — [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/) (opened)
- Google: model-based defences "are non-deterministic and cannot provide absolute guarantees." — [Willison quoting Google's paper](https://simonwillison.net/2025/Jun/15/ai-agent-security/) (opened)
- Attackers keep pace: models rated robust on public tests still followed hidden instructions from a stronger automated attacker (Nov 2026). — [arXiv 2611.11861](https://arxiv.org/abs/2611.11861v1) (opened)

Supply chain
- Record a fingerprint of each tool's description and alert on change (against rug pulls). — [pipelab.org on MCP-Scan, Apr 2025](https://pipelab.org/blog/state-of-mcp-security-2026/) (search summary only)
- MCP guide: show the exact start command of a local server "without truncation" and require explicit approval; run servers "in a sandbox with minimal default privileges". — [MCP security best practices](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/docs/2026-07-28/tutorials/security/security_best_practices.mdx) (opened)
- Pin versions: the bad OpenClaw skills ran code at install time and caught people pulling unpinned packages. — [myopenclaw.cloud](https://www.myopenclaw.cloud/openclaw-security) (search summary only; vendor source)

### Inferences

Ranked by how well the evidence supports them, for a self-hosted family assistant:

1. **Code sandbox: no network at all by default.** Not an allow-list, and no name lookups. If packages are needed, bake them into the image or serve them from a local mirror the owner controls. An allow-list that includes any site accepting uploads is a hole.
2. **No secrets inside the sandbox or the workspace.** Tokens for mail, calendar and files live in the gateway. The agent calls a tool; the gateway adds the login. Keep `.env`-style files and keys out of anything mounted into the box.
3. **Copy in, copy out.** The sandbox gets copies of the specific files a task needs, not a live mount of the member's whole file store. Results come back through one checked path. The agent's own instruction and memory files are not writable from the sandbox.
4. **Put the guard outside the blast radius.** Approval logic, credentials and the audit log run in a different process and, ideally, a different container or machine from where agent code and any browser run. The Muse break-in is the case against a guard on the same machine.
5. **A session switch for taint.** The gateway, not the model, records "this session has read untrusted content" (web page, incoming mail from outside the family, a downloaded or shared file). From then on, outbound and state-changing tools are removed or need approval. A new session resets it.
6. **A reader with no tools for untrusted content.** Web pages and outside mail go to a separate model call with no tools, no memory and no private data. It returns a fixed-shape answer. The main agent does not see the raw text unless the user asks, and then the taint switch applies.
7. **The phone app never fetches anything on the model's say-so.** No remote images in agent text. Links are shown with their full destination and open only on a tap. Agent-made links with long query strings deserve a warning or a block. This closes the single most repeated hole of 2025–2026.
8. **Memory writes are gated and labelled.** Every memory entry records where it came from. Entries that originate from untrusted content are not written silently; they wait for confirmation or stay in a separate "unconfirmed" area. Background jobs that rewrite memory must keep the origin label. Deleting a poisoned entry must also clear any search index built from it.
9. **Few, meaningful approvals.** People approve 86–93% of what they are shown, including harmful things. So approvals are a last line, kept for a short fixed list (send to someone new, delete, spend, share outside the family), shown with the exact content, delivered by the app and not through the model, and shown *before* anything loads or sends.
10. **Guard models are a bonus layer only.** Measured miss rates range from about 1% (best vendor case, own test) to over 90% (third-party filters under adaptive attack). If a guard model is used, give it only the proposed action and the user's request, never the untrusted content. Do not let its presence justify dropping any rule above.
11. **Destructive actions get their own limits whether or not anyone is attacking.** Narrow tokens per connection, soft-delete where possible, backups the agent cannot reach, and a log the agent cannot edit.
12. **Tools and packages are pinned and fingerprinted.** A connector whose description changes after approval is disabled until re-approved.

### Gaps
- No public evidence on how well a home-grade setup (plain Docker on a small home server) resists break-out compared with gVisor or small virtual machines; Anthropic's guide only rates them qualitatively.
- The 84% and 93% figures are Anthropic's own with no published method. The 0-of-720 result was paid for by Anthropic.
- No measured data on approval behaviour of non-technical users or children; all studies found are of developers.
- I found no published test of the "reader with no tools" pattern against adaptive attacks that try to smuggle instructions through its summary.

## 5. What Anthropic, OpenAI, Google and Meta officially recommend

### Takeaway
All four now say the same thing in different words: assume the model can be steered, limit what a steered agent can do with rules outside the model, keep secrets out of its reach, and ask a human for the few actions that matter. None claims a model-only fix.

### Cited Findings

Anthropic
- Threat model: "Agents can take unintended actions due to prompt injection (instructions embedded in content they process) or model error." "Defense in depth is still good practice." — [Securely deploying AI agents](https://code.claude.com/docs/en/agent-sdk/secure-deployment) (opened)
- Least privilege table: filesystem "Mount only needed directories, prefer read-only"; network "Restrict to specific endpoints via proxy"; credentials "Inject via proxy rather than exposing directly"; "Drop Linux capabilities in containers". — [same](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- Boundaries: "place sensitive resources (like credentials) outside the boundary containing the agent. If something goes wrong in the agent's environment, resources outside that boundary remain protected." — [same](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- Writable space: temporary in-memory storage for throwaway work; an overlay so "changes are stored in a separate layer you can inspect, apply, or discard"; for lasting output "mount a dedicated volume but keep it separate from sensitive directories." — [same](https://code.claude.com/docs/en/agent-sdk/secure-deployment)
- Both file and network isolation are required together. — [Anthropic engineering, 20 Oct 2025](https://www.anthropic.com/engineering/claude-code-sandboxing) (opened)
- The web fetch tool may only open addresses already in the conversation, with an optional `allowed_domains` list. — [Willison, 10 Sep 2025](https://simonwillison.net/2025/Sep/10/claude-web-fetch-tool/) (via tag page, opened)
- The guide's further reading links Willison's lethal trifecta post and the OWASP Top 10 for LLM applications. — [same guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment)

OpenAI
- "We recommend asking what controls a human agent should have in a similar situation" and implementing those. "The customer support agent, human or AI, must have limitations placed on their capabilities." — [OpenAI, 11 Mar 2026](https://openai.com/index/designing-agents-to-resist-prompt-injection/) (opened)
- Developer guide "Safety in building agents": pass only fixed-shape fields (lists of choices, set schemas) between steps; never put untrusted text into developer-level instructions; for MCP tools "always enable tool approvals so end users can review and confirm every operation". — secondary summaries of OpenAI's guide: [note.com](https://note.com/mwata0527/n/nc1bf07ee06c4?hl=en) (search summary only; the guide reportedly now carries a deprecation notice for Agent Builder)
- Codex cloud: internet off by default; allow-list; option to permit only read-type requests. — [Willison, 3 Jun 2025](https://simonwillison.net/2025/Jun/3/codex-agent-internet-access/) (via tag page, opened)
- Lockdown Mode as the opt-in strict setting (section 4).

Google
- Three principles and two layers (section 2). "For critical or irreversible actions, the system should require explicit human confirmation before proceeding". — [Willison quoting Google's paper, 15 Jun 2025](https://simonwillison.net/2025/Jun/15/ai-agent-security/) (opened)
- Chrome (8 Dec 2025), in Google's order: (1) a second model that checks actions and sees no page content; (2) per-task lists of sites to read and sites to act on; (3) user confirmation for sensitive steps; (4) real-time detection of injected content; (5) red-teaming and fast response. Google adds that "security for web agents is still an emerging domain." — [Google](https://blog.google/security/architecting-security-for-agentic/) (opened)

Meta
- The Rule of Two (section 2), plus: use it alongside least privilege, not instead of it. — [Meta AI blog, 31 Oct 2025](https://ai.meta.com/blog/practical-ai-agent-security/) (opened)
- Open-source tools named: LlamaFirewall (to arrange protections), Prompt Guard (injection classifier), Code Shield, Llama Guard. Prompt Guard is one of the filters broken at 94% in the adaptive study. — [Meta AI blog](https://ai.meta.com/blog/practical-ai-agent-security/); [Willison, 2 Nov 2025](https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/)
- In its own product (Muse), Meta went further than its guidance: a separate approving agent, taint marks, a vault with placeholders, and approvals sent outside the conversation. — [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1) (existing project research)

Microsoft (for comparison)
- Three stages: prevent (hardened prompts, Spotlighting, which marks untrusted text so the model can tell it apart), detect (Prompt Shields, a classifier), and limit impact (fixed-rule blocking of known leak paths such as images, human consent for risky actions, data labels). — [MSRC, Jul 2025](https://www.microsoft.com/en-us/msrc/blog/2025/07/how-microsoft-defends-against-indirect-prompt-injection-attacks) (search summary only)
- Spotlighting went from 28% to 99% attack success under adaptive attack. — [Willison, 2 Nov 2025](https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/) (opened)

MCP project
- Hard rules for anyone building a gateway: no token passthrough; per-user consent records for each client; exact matching of return addresses; "Servers should bind handles to the authenticated user server-side and reject handles presented by other principals"; block private and loopback address ranges when fetching addresses supplied by others; consider an outbound proxy. — [MCP security best practices](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/docs/2026-07-28/tutorials/security/security_best_practices.mdx) (opened; some wording is the summary's paraphrase)

### Inferences
- The shared vendor recipe for "code execution + private data + web access" is: (1) box with no network or a proxy-only exit; (2) secrets outside the box, added by a proxy; (3) minimal, mostly read-only file mounts; (4) fixed-rule gates on outbound and irreversible actions; (5) model-based checks as an extra layer; (6) full logging outside the agent.
- Where vendors differ is the default. Consumer products ship permissive and offer a strict mode (Lockdown Mode, "always ask"). A family system can simply ship strict.
- Vendor guidance is written for developers at companies. None addresses a household with children.

### Gaps
- OpenAI's "Safety in building agents" page and its Atlas hardening post were not opened; both are from summaries.
- The MSRC post was not opened.
- No Meta developer documentation for Muse connector builders was found.

## 6. Multi-user household: separation between members, and parent versus other members

### Takeaway
There is no published security framework for a family assistant. What exists points one way: give each member a fully separate agent, memory, workspace and set of logins, decide "who is asking" from the verified sign-in rather than from the conversation, and treat anything one member's agent wrote into a shared place as untrusted input for another member's agent.

### Cited Findings
- Shared memory leaks between users even with no attacker. In a test with one shared store of 763 past logins, another user's credential was returned for 84.7% of apps. When the store held *only* someone else's credential, presented as the requester's, seven agents used it in 80% to 94% of runs and changed the other person's account in up to 43%. Labelling each entry with its owner cut misuse from 92 to 1 in 305 paired runs; a wrong owner label brought the misuse back. — [arXiv 2610.25707, 19 Oct 2026](https://arxiv.org/abs/2610.25707) (opened)
- Extra safety instructions and owner tags placed at the end of an entry "helped only some models". — [same paper](https://arxiv.org/abs/2610.25707)
- Identity must come from the verified login, not from a name or ID the client supplies; state belongs to the authenticated user and is refused to anyone else. — [MCP security best practices](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/docs/2026-07-28/tutorials/security/security_best_practices.mdx) (opened); [nhimg.org](https://nhimg.org/confused-deputy-in-ai-agents-guide) (search summary only)
- MCP has no built-in way to tell a server which end user is behind a call, so the host must add it. — [Christian Schneider](https://christian-schneider.net/blog/securing-mcp-defense-first-architecture/) (search summary only)
- Per-user isolation is the control that held in the Muse break-in: other users' machines stayed out of reach. — [TechRadar, 24 Nov 2026](https://www.techradar.com/pro/security/meta-muse-can-be-hacked-to-access-user-private-chats-using-just-a-single-malicious-web-page) (opened)
- Muse is strictly one agent per person, each in a separate virtual machine, with no family mode. Its side chats do *not* isolate memory or permissions. — [eesel.ai](https://www.eesel.ai/blog/meta-muse-agent-review); [note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en) (existing project research)
- OpenClaw 2.0 (30 Aug 2026) added shared sessions without network or file boundaries between them, which The Register criticised. — [Wikipedia](https://en.wikipedia.org/wiki/OpenClaw) (search summary only)
- An agent can end up holding data about people who never agreed to it: Muse keeps hourly-updated files on people the user mentions, including non-users. — [TIME, 6 Oct 2026](https://time.com/article/2026/10/06/meta-muse-ai-agent-privacy/) (existing project research)
- Google's first principle: "Agents must have well-defined human controllers". — [Willison quoting Google's paper](https://simonwillison.net/2025/Jun/15/ai-agent-security/) (opened)
- OWASP lists "Identity and Privilege Abuse" (ASI03) and "Insecure Inter-Agent Communication" (ASI07) among the top agent risks. — [Cycode](https://cycode.com/blog/owasp-top-10-agentic-applications/) (search summary only)
- Anthropic recommends the credential proxy and stronger isolation specifically "for multi-tenant deployments or when processing untrusted content". — [secure deployment guide](https://code.claude.com/docs/en/agent-sdk/secure-deployment) (opened)

### Inferences
- **One member, one of everything.** Separate conversation store, memory store, search index, workspace folder, sandbox and connection tokens per member. No shared memory pool. The cross-user credential study shows a shared pool leaks through ordinary use.
- **The gateway decides who is asking.** Every tool call carries the member identity taken from the signed-in session. The model cannot name a different member, and tokens are looked up by that identity only. A parent's token is never reachable from a child's session.
- **A shared family space is a channel between agents.** If members can share a folder, a list or a calendar, then text one member (or their agent) puts there is untrusted input to every other member's agent. The same taint switch applies. This matters most from a less-trusted member to a more-powerful one: a child's shared note must not be able to steer a parent's agent, which has more connections.
- **Messages between members' agents are untrusted too.** If one agent can leave a note for another, treat it like incoming mail.
- **The parent or owner role lives in settings the agent cannot change.** Limits (which connections, spending, hours, whether code may run) are enforced by the gateway. The agent can read its limits but has no tool to edit them. A request to change a limit goes to the parent's app directly, not through the child's conversation.
- **Managing limits is not reading content.** Approval cards for a parent should describe the kind of action and its risk, not the member's private text, to keep "private by default". This is a design choice; no source tests it.
- **Admin on the home server is a separate, higher risk.** Whoever runs the server can technically read everything. That is a trust statement to make openly to the family, not something software fully solves.
- **Children change the approval maths.** Approvals already fail with adult developers (86–93% say yes). For younger members, prefer removing the risky capability over asking them to approve it.
- **Other people's data.** Memory about people outside the family, and about one member inside another member's memory, should be kept minimal and be deletable, including from derived indexes.

### Gaps
- I found no paper, vendor guide or incident report that deals specifically with a family or household assistant, parent and child roles, or parental limits on an agent. Everything in the inferences above is reasoning from multi-tenant and single-user evidence.
- No evidence was found on prompt injection *between* members of the same household (for example a teenager deliberately steering a parent's agent through a shared note). It is a plausible risk with no documented case.
- No data on how well owner labels in memory hold up under a deliberate attack, as opposed to the accidental misuse the October 2026 paper measured.
