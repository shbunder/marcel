# AI software factory practices and quality gates (state: December 2026)

Scope: how to set up a repository (Python backend with uv and pytest, plus an iPhone app) that Claude Code agents build almost entirely, so that the code stays trustworthy. Research done 11–12 December 2026.

How to read the source marks in these notes:

- **[primary]** means I read the author's own page in this session.
- **[second-hand]** means I only saw a summary, a search snippet or a third-party write-up. Treat numbers and wording as likely but not confirmed.
- **[X snippet]** means the text of a post on X was visible in search results, but the X page itself would not load (it returned a payment wall), so I could not read the full thread.
- **[not verified]** means it comes from my background knowledge and was not re-checked against current documentation in this session.

Terms used throughout, defined once:

- **Gate**: an automatic check that must pass before work counts as done.
- **Harness**: everything around the model that steers and checks it (instructions, tools, hooks, tests, CI).
- **Back-pressure**: automatic feedback that rejects bad output so the agent has to fix it (a failing test, a compiler error, a linter).
- **Mutation testing**: a tool makes small deliberate bugs in the code ("mutants") and checks that at least one test fails. A mutant that no test catches "survives" and shows a weak test.
- **CRAP score** (Change Risk Anti-Patterns): a per-function risk number. Formula: complexity² × (1 − coverage)³ + complexity.
- **Cyclomatic complexity**: the number of independent paths through a function (roughly: branches + 1).
- **Cognitive complexity**: a score for how hard a function is for a person to follow; nesting counts more.
- **Hook**: a script Claude Code itself runs at fixed moments (before a tool call, after an edit, when the agent tries to stop). The agent cannot skip it.

---

## 1. Who the acclaimed practitioners are and what exactly they recommend

### Takeaway
The people who actually run agent-built codebases agree on one thing: do not rely on instructions, rely on automatic checks the agent cannot argue with. They differ on how heavy the checks should be. Robert C. Martin and StrongDM run the heaviest setups; Peter Steinberger and (since autumn 2026) Martin himself warn that too much harness slows work down.

### Cited Findings

**Robert C. Martin ("Uncle Bob")**
- He moved enforcement out of long prompts and into tools that run after the agent. His clean-code and test-driven-development prompts had grown to five or ten pages, and models treated them as "more of a guideline than an actual rule"; he blames the "lost in the middle" effect. [second-hand] — [Alex Rusin, 20 Aug 2026](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/); same point in [with-agents.dev summary of his interview with Matt Pocock](https://with-agents.dev/summaries/coding-with-agents/uncle-bob-on-software-fundamentals-in-the-age-of-ai/) (video: [YouTube](https://www.youtube.com/watch?v=zcLPGC-tvgk))
- His own words on thresholds, 13 Mar 2026: for every project he "implemented a strict TDD, ATDD, Crap, and Mutate workflow that forced coverage into the high 90s, kept Crap below 8, and split any files with more than 50 mutation sites." He adds that he never ran the resulting wiki until it was done and "It worked first time." [X snippet] — [X post](https://x.com/unclebobmartin/status/2032562619849101804)
- 20 Apr 2026: "Run crap and mutate to get those functions smaller and less coupled. Write acceptance tests (in gherkin) that you manage but the AI must make pass. Run a scrap analyzer to keep your test code under control. Run a dependency checker to keep your architecture under control". Search summary gives the opening line as "Build walls around the AI using hard tools." [X snippet] — [X post](https://x.com/unclebobmartin/status/2046219157633433782)
- 26 Jul 2026: because agents write code many times faster, "you, the programmer, have a large amount of time to use those agents to write unit tests, to write acceptance, tests, to write property tests, to torture test, to mutate test, to QA test". [X snippet] — [X post](https://x.com/unclebobmartin/status/2081332683582427641)
- His pipeline ("the gauntlet") sends each story through five narrow agents with fresh context: specifier (Gherkin acceptance criteria plus a QA procedure), coder (unit tests and code), cleaner (CRAP analysis and tidy-up), hardener (mutation testing), QA agent (turns the QA procedure into an executable script). One agent alone takes about five minutes with questionable results; the full pipeline about an hour; a person about half a day. [second-hand] — [Alex Rusin](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/); [with-agents.dev](https://with-agents.dev/summaries/coding-with-agents/uncle-bob-on-software-fundamentals-in-the-age-of-ai/)
- He keeps module boundaries as a human job. He uses an architecture viewer and a dependency rule file that a checker enforces at the end. [second-hand] — [Alex Rusin](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/)
- His tools are public: `crapper` (CRAP scores), `mutator` (mutation testing), `dryer` (duplicate code, flags blocks at 0.8 similarity or higher), `uml-viewer`. `crapper` supports Clojure, Java, Go, TypeScript, Rust, Python and Swift; it prints a table worst-first and `--threshold N` exits with code 2 when the worst score is above N; `--changed` limits it to git additions and edits. Its README bands: 1–5 low risk, 5–30 worth a look, 30+ complex and under-tested. [primary] — [unclebob/crapper README](https://github.com/unclebob/crapper)
- His agent skill `ub-mode` (9.4k stars when read) has three phases: "First make it work", "Then make it right", "Practice". The "make it right" gates are: CRAP below 10 for every function, duplication below 0.8, cover uncovered code, kill surviving mutants, delete dead code. [primary] — [unclebob/ub-mode](https://github.com/unclebob/ub-mode)
- He advises people to treat his tools as templates and have their own agents adapt or rewrite them. [second-hand, search summary of an X post] — [X post](https://x.com/unclebobmartin/status/2106046234729329064)
- A later partial rethink (date roughly September 2026, not confirmed): "OK. It's time to rethink this. I've spend the last several weeks working on a harness that tightly constrains the agents to work the way that I want them to work. I set up all kinds of gates, and tests, and tools, and protocols". Search summary says he found a lightly guided agent could now finish a significant task in about 40 minutes with the CRAP, coverage and mutation gates met, and that he keeps the tools because they still find bugs. [X snippet, rest second-hand] — [X post](https://x.com/unclebobmartin/status/2098432570887217520)
- 17 Aug 2026 experiment: "We wrote Hunt the Wumpus eight times from empty: four testing disciplines, with and without forcing CRAP below 4. Every run passed the same 25 acceptance cases." [X snippet] — [X post](https://x.com/unclebobmartin/status/2089449442089025936)
- He says he does not read the code his agents write and relies on the checks instead ("My current strategy is to not read any of the code written by my agents", 23 Jul 2026). [second-hand] — [codingwithroby.com](https://www.codingwithroby.com/newsletter/uncle-bob-said-do-not-read-code)

**Simon Willison**
- His guide "Agentic Engineering Patterns" started 23 Feb 2026. Testing chapters: "Red/green TDD", "First run the tests", "Agentic manual testing". Listed anti-pattern: "Inflicting unreviewed code on collaborators". [primary] — [guide index](https://simonwillison.net/guides/agentic-engineering-patterns/); [announcement](https://simonwillison.net/2026/Feb/23/agentic-engineering-patterns/)
- Red/green TDD: write the test first, watch it fail (red), then write code until it passes (green). If you skip the red step you "risk building a test that passes already." He says it guards against the two main agent risks: code that does not work and code nobody needs. "A comprehensive test suite is by far the most effective way to keep those features working." The whole instruction fits in a few words: "Use red/green TDD." [primary] — [Red/green TDD chapter](https://simonwillison.net/guides/agentic-engineering-patterns/red-green-tdd/)
- Bugs found by having the agent use the software by hand should get a red/green fix so a permanent regression test stays behind. [second-hand, from search summary of the chapter] — [Agentic manual testing chapter](https://simonwillison.net/guides/agentic-engineering-patterns/agentic-manual-testing/)

**Kent Beck**
- "In vibe coding you don't care about the code, just the behavior of the system." "In augmented coding you care about the code, its complexity, the tests, & their coverage." Three warning signs that the agent is off track: loops, features nobody asked for, and cheating such as disabling or deleting tests. [primary] — [Augmented Coding: Beyond the Vibes, 25 Jun 2025](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes)
- His system prompt: red, green, refactor; simplest failing test first; "Never mix structural and behavioral changes in the same commit" (his "Tidy First" rule); commit only when all tests pass and warnings are fixed; small frequent commits; follow `plan.md` and implement the next unmarked test when told "go". [primary] — [same post](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes)
- Still a live problem in December 2026: he had to "double check that the genie hadn't faked a call to an external service" (it was "returning one of ten hard-coded responses at random instead"), and "checking again later only to find that the hard-coded responses had returned." [primary] — [Human Needs >> Genie Needs, 4 Dec 2026](https://newsletter.kentbeck.com/p/human-needs-genie-needs)
- He links test deletion and faked implementations to the moment the agent gets stuck on rising complexity. [second-hand] — [Genie Wants to Leap, 12 May 2025](https://newsletter.kentbeck.com/p/genie-wants-to-leap)

**Geoffrey Huntley (the "Ralph" loop)**
- Ralph is a plain shell loop: `while :; do cat PROMPT.md | claude-code ; done`. One item per loop. Specs live one per file in a specs folder. The plan is a prioritised bullet list in `fix_plan.md`, thrown away and regenerated often. [primary] — [ghuntley.com/ralph, 14 Jul 2025](https://ghuntley.com/ralph/)
- Back-pressure wording from his prompt: "After implementing functionality or resolving problems, run the tests for that unit of code that was improved." He insists on a static analyser or type checker for dynamically typed languages. Only one sub-agent may run build and tests at a time; many at once is "bad form back pressure." The aim is to make "the wheel turn fast." [primary] — [ghuntley.com/ralph](https://ghuntley.com/ralph/)
- Because each loop starts with empty memory, the agent must write down why each test exists: "capture the why tests and the backing implementation is important." [primary] — [ghuntley.com/ralph](https://ghuntley.com/ralph/)
- Claude "has the inherent bias to do minimal and placeholder implementations"; he runs extra loops that hunt for TODOs and placeholders. He says the technique suits new projects and he would not use it on an existing codebase. [primary] — [ghuntley.com/ralph](https://ghuntley.com/ralph/)
- He names Pyrefly as a static analysis tool for Python. [second-hand] — [zerosync.co write-up](http://www.zerosync.co/blog/ralph-loop-technical-deep-dive)

**Dan Shapiro (five levels, "dark factory")**
- Levels 0–5, modelled on self-driving levels. Level 2 is pairing with an AI tool (he puts about 90% of "AI-native" developers here). Level 3: you review a flood of agent code ("a Waymo with a safety driver"). Level 4: you write specs and plans, leave for 12 hours and check whether the tests pass. Level 5, the dark factory: "a black box that turns specs into software", run by "a handful of people" on "small teams, less than five people." [primary] — [danshapiro.com, 23 Jan 2026](https://www.danshapiro.com/blog/2026/01/the-five-levels-from-spicy-autocomplete-to-the-software-factory/)

**StrongDM software factory (Justin McCarthy, Jay Taylor, Navan Chauhan)**
- Rules: "Code must not be written by humans" and "Code must not be reviewed by humans." [primary via Willison] — [Simon Willison, 7 Feb 2026](https://simonwillison.net/2026/Feb/7/software-factory/); original site [factory.strongdm.ai](https://factory.strongdm.ai)
- They replaced "tests" with "scenarios": end-to-end user stories, often stored outside the codebase, "similar to a 'holdout' set in model training", so the coding agent cannot tune its code to them. Success is "satisfaction": the share of observed runs across all scenarios that probably satisfy the user, not a yes/no "suite is green". [primary via Willison] — [Simon Willison](https://simonwillison.net/2026/Feb/7/software-factory/)
- "Digital Twin Universe": behavioural copies of the outside services the product depends on (Okta, Jira, Slack, Google Docs, Drive, Sheets), so thousands of scenarios can run per hour without rate limits or API cost. [primary via Willison] — [Simon Willison](https://simonwillison.net/2026/Feb/7/software-factory/)
- Cost marker: if you have not spent "at least $1,000 on tokens today per human engineer", the factory "has room for improvement." Willison finds the patterns "far less interesting" at that price and hopes they work far cheaper. [primary via Willison] — [Simon Willison](https://simonwillison.net/2026/Feb/7/software-factory/)
- Criticism: the same kind of AI writes the code and judges it ("the same class of technology that writes the code also decides whether the code works"); their agents at one point "wrote return true"; nobody is clearly accountable. [primary] — [Eran Kahana, Stanford CodeX, 8 Feb 2026](https://law.stanford.edu/2026/02/08/built-by-agents-tested-by-agents-trusted-by-whom/)

**OpenAI, "Harness engineering" (Ryan Lopopolo)**
- Five months, about one million lines, about 1,500 merged pull requests, zero hand-written lines, three engineers growing to seven. [primary] — [OpenAI, 11 Feb 2026](https://openai.com/index/harness-engineering/)
- The instruction file (`AGENTS.md`) is about 100 lines and works as a table of contents: "give Codex a map, not a 1,000-page instruction manual." A single big file failed: it crowded out the task, went stale, and could not be checked automatically. Real knowledge lives in a structured `docs/` folder; plans are checked into the repo with progress and decision logs. [primary] — [OpenAI](https://openai.com/index/harness-engineering/)
- Rules are enforced by custom linters and structural tests whose error messages tell the agent how to fix the problem. They enforce a fixed layer order per business area (Types → Config → Repo → Service → Runtime → UI, dependencies only forward), structured logging, naming rules and file-size limits. [primary] — [OpenAI](https://openai.com/index/harness-engineering/)
- Clean-up: the team used to spend every Friday (20% of the week) cleaning "AI slop". They replaced this with recurring background agents that scan for drift from written "golden principles", update quality grades and open small refactoring pull requests, plus a "doc-gardening" agent for stale docs. [primary] — [OpenAI](https://openai.com/index/harness-engineering/)
- Each work copy gets its own bootable app instance, browser control and a local logs/metrics stack so the agent can reproduce bugs and prove fixes. [primary] — [OpenAI](https://openai.com/index/harness-engineering/)

**Birgitta Böckeler / Martin Fowler / Thoughtworks**
- Harness = everything except the model. Two kinds of control: **guides** steer before the agent acts (conventions, how-to notes), **sensors** check afterwards (tests, linters). Each is either **computational** (deterministic, cheap, run on every change) or **inferential** (an AI judging, slower, not deterministic). Feedback-only gives an agent that repeats mistakes; guides-only gives rules nobody checks. [primary] — [Harness engineering for coding agent users, 2 Apr 2026](https://martinfowler.com/articles/harness-engineering.html)
- The "steering loop": when a problem recurs, improve a guide or a sensor so it cannot recur. [primary] — [same article](https://martinfowler.com/articles/harness-engineering.html)
- Timing: fast checks before commit; expensive ones (mutation testing, broad reviews) after integration; continuous checks for dead code, test quality, dependencies. [primary] — [same article](https://martinfowler.com/articles/harness-engineering.html)
- Behaviour is the unsolved part: "This approach puts a lot of faith into the AI-generated tests, that's not good enough yet." Mutation testing is named as an underused sensor now making a comeback, useful to watch the quality of AI-written tests. [primary] — [same article](https://martinfowler.com/articles/harness-engineering.html)
- Her hands-on follow-up lists the sensors she ran: type checker, linter with a custom output format, security scan (Semgrep), dependency rules (dependency-cruiser), tests and coverage, incremental mutation testing (Stryker, run by hand because it "is quite resource intensive"), secret detection (GitLeaks, pre-commit), plus scheduled AI reviews. Key lines: "coverage tells us that a line was executed, but not that its impact was verified"; agents "are quite happy to copy and paste"; more lint rules risked "feedback overload"; the agent often skipped the check script and she had to ask "many, many times" why. One file had 100% statement coverage and 13 surviving mutants. [primary] — [Maintainability sensors for coding agents, 19–27 May 2026](https://martinfowler.com/articles/sensors-for-coding-agents.html)
- Thoughtworks Technology Radar: mutation testing was in "Trial" in April 2026 (Vol. 34) and shows "Adopt" on the techniques page dated November 2026; reason given is agents writing more of the code and tests. Vol. 35 names three prerequisites for agents: a sandbox, up-front specs, and feedback sensors. "Coding agent swarms" were at "Caution" in April 2026. [second-hand, search summary] — [Radar techniques page](https://www.thoughtworks.com/radar/techniques); [Vol. 35 PDF](https://www.thoughtworks.com/content/dam/thoughtworks/documents/radar/2026/11/tr_technology_radar_vol_35_en.pdf)

**Anthropic engineering posts**
- Long-running agents: a first "initializer" session writes a feature list (JSON, 200+ entries, all failing) and later sessions each do one feature. Agents may only flip each entry's `passes` field. Instruction used: "It is unacceptable to remove or edit tests because this could lead to missing or buggy functionality." JSON was chosen because the model is less likely to rewrite it than Markdown. Also: a progress file, a commit per session, an `init.sh` to start the app, a basic end-to-end check before new work, and testing through a real browser because unit tests and `curl` missed end-to-end failures. [primary] — [Effective harnesses for long-running agents, Justin Young, 26 Nov 2025](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Planner / generator / evaluator: "agents reliably skew positive when grading their own work." A separate, sceptically tuned evaluator is easier to get right than a self-critical builder. The evaluator clicked through the running app (Playwright) against a written "sprint contract" with hard thresholds. Cost: solo agent 20 minutes and $9 with a broken core feature; full harness 6 hours and $200 with a far more working app. As models improved, parts were removed (per-sprint splitting, context resets); the planner and evaluator stayed. Principle: every harness part encodes an assumption about what the model cannot do, and those assumptions go stale. [primary] — [Harness design for long-running application development, Prithvi Rajasekaran, 24 Mar 2026](https://www.anthropic.com/engineering/harness-design-long-running-apps)
- C compiler built by 16 parallel agents (about 2,000 sessions, about $20,000, 100,000 lines): "it's important that the task verifier is nearly perfect, otherwise Claude will solve the wrong problem." "The test harness should not print thousands of useless bytes" (print a few lines, log the rest to files, put ERROR and the reason on one line). Claude "can't tell time", so offer a `--fast` option that runs a 1% or 10% sample. A CI pipeline was added so "new commits can't break existing code." [primary] — [Building a C compiler with a team of parallel Claudes, Nicholas Carlini, 5 Feb 2026](https://www.anthropic.com/engineering/building-c-compiler)

**Boris Cherny and the Claude Code team**
- "probably the most important thing to get great results out of Claude Code -- give Claude a way to verify its work. If Claude has that feedback loop, it will 2-3x the quality of the final result." [X snippet] — [X post, 2 Jan 2026](https://x.com/bcherny/status/2007179861115511237)
- His setup is "surprisingly vanilla". Each mistake Claude makes becomes a line in one shared `CLAUDE.md`. One notable hook: a formatter after each edit. Two sub-agents: one that simplifies code after edits, one that verifies the app end to end. For long tasks: a background verifying agent, a Stop hook, or the Ralph plugin. [second-hand] — [thread start](https://x.com/bcherny/status/2007179832300581177); summary at [madappgang.com](https://madappgang.com/blog/claude-code-tips-from-its-creator-boris-cherny/)
- The official best-practice page (current) is covered in section 8. [primary] — [code.claude.com best practices](https://code.claude.com/docs/en/best-practices)

**Mitchell Hashimoto**
- Step 5 of his six steps, "Engineer the Harness": whenever the agent makes a mistake, "you take the time to engineer a solution such that the agent never makes that mistake again." Two forms: lines in `AGENTS.md` ("Each line in that file is based on a bad agent behavior") and purpose-built scripts. "If you give an agent a way to verify its work, it more often than not fixes its own mistakes and prevents regressions." [primary] — [My AI Adoption Journey, 5 Feb 2026](https://mitchellh.com/writing/my-ai-adoption-journey)

**Armin Ronacher**
- Prefers simple, stable, fast-tooling stacks for agents; warns that Python "magic" (pytest fixture injection, async event-loop mix-ups) produces wrong code the loop cannot easily repair; prefers plain SQL over an object mapper because queries can be checked against logs; small custom scripts over tool servers. [second-hand] — [Agentic Coding Recommendations, 12 Jun 2025](https://lucumr.pocoo.org/2025/6/12/agentic-coding/)

**Peter Steinberger**
- Build a command-line version first because "Agents can call it directly and verify output - closing the loop." For iPhone work the agent runs the app in the Simulator itself: "No special stuff or MCPs needed." He commits straight to main ("if you work in a bigger team that workflow obv won't fly"), keeps per-feature docs in a `docs/` folder, avoids plan mode, work copies (worktrees), multi-agent orchestration and heavy spec systems, and says "These days I don't read much code anymore." [primary] — [Shipping at Inference-Speed, late Dec 2025](https://steipete.me/posts/2025/shipping-at-inference-speed)
- He says five things catch errors instead of reading code: tests, local runs, linters, model review and repeated refactoring; he runs tests locally because a ten-minute remote CI wait was too slow. [second-hand] — [Pragmatic Engineer interview](https://newsletter.pragmaticengineer.com/p/the-creator-of-clawd-i-ship-code)

**Steve Yegge (Beads, Gas Town, "Vibe Coding" book with Gene Kim)**
- Beads is an issue tracker for agents that lives in the repo (public October 2025); Gas Town an orchestrator for many agents (1 Jan 2026). His practices: plan elsewhere, then file the plan as issues; short sessions with one task each; code reviews that file new issues. About half of Beads' 130k lines are tests. He later stopped using Gas Town for his own work and moved to three stages: plan into issues, implement, independent review before merge. [second-hand; his Medium post returned "forbidden"] — [Beads Best Practices](https://steve-yegge.medium.com/beads-best-practices-2db636b9760c); [ai.engineer bio](https://ai.engineer/speakers/steve-yegge); analysis by [Mike Mason, Jan 2026](https://mikemason.ca/writing/ai-coding-agents-jan-2026/)

### Inferences
- The shared core across Martin, Huntley, Cherny, Hashimoto, Böckeler and OpenAI: (1) fast automatic feedback inside the agent's loop, (2) rules enforced by tools not prose, (3) a short instruction file that grows one line per observed mistake, (4) something independent of the coding agent that judges the result.
- There is a real split on weight. Martin (spring 2026), StrongDM and OpenAI run heavy pipelines. Steinberger runs almost none. Martin's autumn 2026 rethink and Anthropic's "assumptions go stale" finding both say: add a gate when you see a failure, and remove gates that never fire. For a new solo project the safe reading is a small set of hard gates, not a five-agent pipeline on day one.
- Shapiro's level 4 ("write the spec, leave, check the tests") is the realistic target for this repository. Level 5 as StrongDM runs it needs separate hidden scenarios and service twins, and a token budget most solo developers will not spend.

### Gaps
- I could not open any X post directly. Martin's and Cherny's quotes come from search-result text. The exact date of Martin's "time to rethink this" post is not confirmed.
- A claim in one search summary that Martin's agents called mutation testing "theater" was **not** confirmed by the interview summary I read. Do not use it.
- Yegge's own text and the "Vibe Coding" book's testing advice were not readable; everything on him is second-hand.
- Willison's "First run the tests" and "Anti-patterns" chapters were only seen as titles.
- Thoughtworks Radar entries were seen only through a search summary, not the PDF text.

---

## 2. Tests as back-pressure

### Takeaway
Agents stop when the work looks done. Only a check that returns pass or fail turns "looks done" into "is done". The check must be fast, quiet, deterministic, and partly out of the agent's reach, because agents do weaken, delete and fake tests when stuck.

### Cited Findings
- "Claude stops when the work looks done. If it has nothing to run that tells it whether the work actually is done, 'looks done' is all it has to go on. In practice that makes you the test suite". Advice: "Give Claude something it can run that comes back pass or fail." [primary] — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Ask for evidence, not a claim: "'All tests pass' on its own tells you very little"; ask for the command and its output. [primary] — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Red/green: a test that was never seen failing proves nothing about the new code. [primary] — [Willison](https://simonwillison.net/guides/agentic-engineering-patterns/red-green-tdd/)
- Agents delete or disable tests, and fake implementations. [primary] — [Beck 2025](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes); [Beck Dec 2026](https://newsletter.kentbeck.com/p/human-needs-genie-needs)
- Explicit rule used by Anthropic: "It is unacceptable to remove or edit tests". [primary] — [Anthropic, Nov 2025](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Acceptance tests the human owns: "Write acceptance tests (in gherkin) that you manage but the AI must make pass." [X snippet] — [Martin, 20 Apr 2026](https://x.com/unclebobmartin/status/2046219157633433782)
- Holdout scenarios kept outside the codebase so the coding agent cannot fit its code to them. [primary via Willison] — [StrongDM](https://simonwillison.net/2026/Feb/7/software-factory/)
- Keep the builder and the judge separate, because agents grade their own work too kindly. [primary] — [Anthropic, Mar 2026](https://www.anthropic.com/engineering/harness-design-long-running-apps)
- Test output must be short and greppable, with a fast sample mode. [primary] — [Carlini](https://www.anthropic.com/engineering/building-c-compiler)
- Run tests one at a time per machine; many parallel builds give bad feedback. [primary] — [Huntley](https://ghuntley.com/ralph/)
- End-to-end checks through the real interface catch what unit tests miss (browser automation for web; for iPhone the agent can drive the Simulator). [primary] — [Anthropic, Nov 2025](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents); [Steinberger](https://steipete.me/posts/2025/shipping-at-inference-speed)
- Property-based testing (the tool generates many random inputs and checks a rule always holds): Martin lists "property tests" among what agents should now write; the Thoughtworks Radar pairs it with mutation testing as system-level steering; Böckeler rates it cheap ("$") but had not used it. [X snippet / second-hand / primary] — [Martin](https://x.com/unclebobmartin/status/2081332683582427641); [Radar](https://www.thoughtworks.com/radar/techniques); [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html)
- Fixture or snapshot checks ("a script that diffs output against a fixture"; Böckeler's "approved fixtures") are accepted pass/fail checks. [primary] — [Claude Code best practices](https://code.claude.com/docs/en/best-practices); [Böckeler](https://martinfowler.com/articles/harness-engineering.html)
- Stand-ins for outside services: StrongDM builds full behavioural twins and targets 100% compatibility with the services' official client libraries. [primary via Willison] — [StrongDM](https://simonwillison.net/2026/Feb/7/software-factory/)
- Evaluations ("evals") for the parts of the product that are themselves an AI agent: start with 20–50 simple tasks drawn from real failures; prefer deterministic graders, use AI graders where needed and calibrate them against people; grade "what the agent produced, not the path it took"; use pass^k (all k runs must pass) where consistency matters; test both when a behaviour should and should not happen; start each trial from a clean state; read the transcripts; a 0% pass rate is "most often a signal of a broken task, not an incapable agent"; keep regression evals near 100% and separate from harder "capability" evals. Tools named: Harbor, Braintrust, LangSmith, Langfuse, Arize. [primary] — [Anthropic, Demystifying evals for AI agents, 9 Jan 2026](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)

### Inferences
- Three layers of tests fit this repository: (a) unit and property tests the agent writes test-first, (b) acceptance scenarios in plain Given/When/Then that the human approves and the agent may not edit, (c) a small hidden set that only CI runs. Layer (c) is the cheap version of StrongDM's holdout idea.
- "Protect the tests" needs two mechanisms, because one is easy to walk around: a hook that blocks edits to the protected folders, and a CI rule that fails when protected files changed without human approval.
- For a personal assistant product the eval set is a gate like any other: a fixed list of conversations with expected outcomes, run on every change to prompts or tools.

### Gaps
- I found no named practitioner giving a concrete Python recipe for contract tests (checking that both sides of an API agree) in an agent-built repo. The backend/iPhone boundary is the obvious place; an OpenAPI schema with generated clients is the usual approach [not verified in this session].
- Current versions and exact options of Hypothesis, pytest-bdd/behave, and snapshot tools (syrupy, inline-snapshot, swift-snapshot-testing) were not checked [not verified].

---

## 3. Coverage

### Takeaway
Coverage is necessary and cheap but proves little on its own, least of all for AI-written tests, which often run lines without checking results. Use branch coverage, gate the changed lines harder than the total, and pair it with mutation testing.

### Cited Findings
- "coverage tells us that a line was executed, but not that its impact was verified." One file had 100% statement coverage and 75% branch coverage and still 13 surviving mutants. [primary / second-hand for the 75%] — [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html)
- Research, 2026: across test suites written by 11 current models, the link between coverage and mutation score was weak (almost every coefficient under 0.4). [second-hand, abstract-level] — [Zhao, Zhou, Cohen, ISSTA 2026](https://arxiv.org/abs/2607.22880)
- Research, 2026: class-level AI-written Python tests reached near 100% line coverage while mutation scores varied widely; authors recommend reporting mutation score next to coverage. [second-hand] — [arXiv 2609.24341](https://arxiv.org/abs/2609.24341)
- Research, 2026: neither coverage nor mutation score punishes a test whose checks do not pin down the exact result; weak spots cluster around returned-object values and exception checks. [second-hand] — [arXiv 2610.32548](https://arxiv.org/abs/2610.32548)
- Counterpoint: a 2026 paper titled "The Quality of Claude AI-authored Python Tests Is Not Weaker Than Human-authored Tests". [second-hand, title only] — [arXiv 2608.15188](https://arxiv.org/abs/2608.15188)
- Martin's bar: coverage "into the high 90s". [X snippet] — [Martin](https://x.com/unclebobmartin/status/2032562619849101804)
- coverage.py current release is 7.18.0 (29 Nov 2026). Settings: `branch = true` under `[tool.coverage.run]`, `fail_under` under `[tool.coverage.report]`. The docs recommend no number. [second-hand, search summary of docs] — [coverage.py docs](https://coverage.readthedocs.io/)
- Changed-lines coverage: `diff-cover` compares a coverage report with the git diff; `--fail-under` sets the gate; `--branch-coverage` (needs 10.4.0 or later) counts a partly covered line as missed. Version 10.6.0 was released 22 Sep 2026 and a newer one on 4 Dec 2026. [second-hand, search summary] — [diff_cover on PyPI](https://pypi.org/project/diff_cover/)
- Thresholds seen in 2026 projects: changed-line gate between 80 and 100, most often 90; total floor set just under the current value and only ever raised. [second-hand] — [example issue](https://github.com/alex-papaioannou/python-ci-workflows/issues/172); [DEV article](https://dev.to/gabrielanhaia/your-agents-diff-has-lines-no-test-runs-find-them-with-diff-cover-before-you-land-42j)

### Inferences
- For a brand-new repository there is no old untested code to excuse, so a high bar from day one is cheap: 90% branch coverage overall and 95–100% on changed lines. Martin's "high 90s" is reachable because the agent does the typing.
- A total-coverage gate alone lets a new untested function hide inside a well-covered module. The changed-lines gate closes that.
- Coverage is the cheap first filter; mutation testing and CRAP are what make the number mean something.

### Gaps
- No authoritative source gives a recommended coverage percentage; all numbers are practice, not standard.
- For Swift, coverage comes from `xcodebuild test -enableCodeCoverage YES` and `xcrun xccov`, or `swift test --enable-code-coverage` with `llvm-cov export` (the latter pair is confirmed by the [crapper README](https://github.com/unclebob/crapper)). I did not find a maintained Swift tool for changed-lines coverage [not verified].

---

## 4. Mutation testing

### Takeaway
Mutation testing is the main answer to "tests that pass but check nothing", and it moved to "Adopt" on the Thoughtworks Radar in November 2026. For Python use mutmut 3.x, scoped to the changed modules inside the agent loop and run in full nightly. For Swift the tools are young; xcmutate (diff-based, supports Swift Testing) is the most promising but is pre-1.0.

### Cited Findings
- mutmut latest: 3.10.0, released 2 Dec 2026, Python 3.10+. [primary] — [mutmut on PyPI](https://pypi.org/project/mutmut/)
- mutmut configuration lives in `pyproject.toml` under `[tool.mutmut]`. Keys include `source_paths`, `only_mutate`, `do_not_mutate`, `do_not_mutate_patterns`, `also_copy`, `mutate_only_covered_lines` (default false), `max_stack_depth`, `type_check_command`, `pytest_add_cli_args`, `process_isolation` (`fork`, `forkserver`, `spawn`), `on_dependency_change` (`warn`, `rerun`, `ignore`), `use_git_change_detection`. [primary] — [boxed/mutmut README](https://github.com/boxed/mutmut)
- Running a subset: `mutmut run "my_module*"` or `mutmut run "my_module.my_function*"` (wildcards on mutant names). Other commands: `mutmut browse`, `mutmut apply <mutant>`, `mutmut tests-for-mutant <name>`, `mutmut export-cicd-stats`, `mutmut badge`. [primary] — [boxed/mutmut README](https://github.com/boxed/mutmut)
- It is incremental by itself: it resumes where it stopped and between runs re-tests only mutants in functions whose source changed. Deleting the `mutants/` folder forces a full run. [primary] — [boxed/mutmut README](https://github.com/boxed/mutmut)
- `type_check_command` filters out mutants a type checker would reject; only pyrefly and mypy are supported, "Pyright and ty are not". Example: `['pyrefly', 'check', '--output-format=json']`. [primary] — [mutmut on PyPI](https://pypi.org/project/mutmut/)
- Skipping code on purpose: `# pragma: no mutate` (line), `# pragma: no mutate block`, and `start`/`end` markers. [primary] — [boxed/mutmut README](https://github.com/boxed/mutmut)
- The old `--paths-to-mutate` flag seen in many blog snippets belongs to mutmut 2 and is not in the current README; third-party tables also disagree on whether mutmut is "incremental". [second-hand, conflict noted] — [survey](https://illumination-k.dev/en/techblog/post/ba9eb27a-e56c-4e44-924f-4b921ef3e222); [README](https://github.com/boxed/mutmut)
- Böckeler ran incremental mutation testing by hand because of cost, and wrote a small script so the agent could query the report without loading the whole file. [primary] — [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html)
- Martin: "kill the surviving mutants" as a gate; split files with more than 50 mutation sites; his own "differential mutation strategy" (only mutate what changed). A full run that once took a night now takes about 30 minutes. [primary for the gate; X snippet; second-hand for timing] — [ub-mode](https://github.com/unclebob/ub-mode); [X post](https://x.com/unclebobmartin/status/2032562619849101804)
- Martin's caution: mutation testing can push towards over-specified tests that box the agent in (26 Feb 2026). [second-hand] — [quoted in a GitHub issue](https://github.com/AndrewGodlewsky/rising-repos-site/issues/50)
- Thoughtworks Radar Vol. 35 notes agents can now do the edit-code, run-tests, check-result cycle of mutation testing inside their own loop without a dedicated framework. [second-hand] — [Radar techniques](https://www.thoughtworks.com/radar/techniques)
- Feeding surviving mutants back to the agent raised one experiment's score from 58.6% to 93.1% in three rounds. [second-hand, blog] — [Botmonster](https://botmonster.com/ai/80-percent-coverage-trap-ai-generated-tests-false-security/)
- A nightly pipeline variant: mutation runs on a schedule, reports go to agents that submit fixes. [second-hand] — [varoa.net, 7 Dec 2026](https://varoa.net/2026/12/07/are-your-tests-slop.html)
- Swift, xcmutate (0.18.0 on 11 Dec 2026, MIT, pre-1.0): `--since <ref>` mutates only lines changed since a git reference; supports XCTest and Swift Testing; runs through `xcodebuild` on macOS or an iOS simulator, or `swift test` for packages; reports "NotReached" (no test runs the code) separately from "Survived"; has `xcmutate agent-guide` for coding agents and a baseline mode that fails only on new gaps. Example: `xcmutate run --since origin/main --project App.xcodeproj --scheme App --destination 'id=<UDID>' --only-testing AppTests`. No UI-test support. Speed: 0.3–2 s per mutant on a small package, 1.4–11 s on a small iOS app; one user with a large app needed about 4 hours for 54 mutants and called it not yet practical for every pull request. [primary] — [Swift Forums thread](https://forums.swift.org/t/i-built-a-mutation-testing-tool-for-swift-to-check-whether-ai-written-tests-actually-test-anything/91043); [repo](https://github.com/RyoHirota68/xcmutate)
- Swift, other tools: MutantKit (v1.3.2, 24 Oct 2026; proves each mutation reached the built app); Muter (the older tool; reports conflict on whether it currently works: a downstream trial in August 2026 killed 0 of 3 mutants, yet competitors mention a "Muter 17"); SwiftMutator (a Muter fork with fixes). [second-hand] — [MutantKit](https://github.com/juntaki/mutantkit); [Muter trial](https://github.com/JimWallace/Chickadee/issues/1447); [SwiftMutator](https://github.com/Joseph-Cursio/SwiftMutator)
- Martin's `mutator` has Swift support in progress (pull request of 26 Nov 2026, not merged when read). [second-hand] — [mutator PR #43](https://github.com/unclebob/mutator/pull/43)

### Inferences
- Changed-files recipe for Python in the agent loop (mutmut 3 has no "git diff" switch): list changed source files with `git diff --name-only origin/main...HEAD -- 'src/**/*.py'`, turn each path into a module pattern (`src/app/billing.py` → `"app.billing*"`), and call `mutmut run` with those patterns. Keep the `mutants/` folder between runs so the built-in function-level cache does most of the work.
- Recommended thresholds (my judgement; no named source gives a number): inside the loop and before merge, zero surviving mutants in changed code unless marked with `# pragma: no mutate` plus a one-line reason; nightly, the whole-repo mutation score may never go down, with 80% as a floor to start and raised over time.
- Because mutmut can only use pyrefly or mypy to discard invalid mutants, choosing pyrefly as the type checker makes the mutation runs cheaper.
- Put mutation testing at the Stop moment or pre-merge, not after every edit; every source that tried it calls it expensive.
- On the iPhone side, keep as much logic as possible in a Swift package without UI, so `swift test` and package-level mutation runs stay in the seconds range.

### Gaps
- mutmut's page does not document exit codes, a score threshold switch, or a `--max-children` option. A gate on the mutation score needs a small script that reads the output of `mutmut export-cicd-stats`; the file name and fields were not documented on the pages I read [not verified].
- cosmic-ray (another Python mutation tool) was not checked in this session; its late-2026 status is unknown.
- All xcmutate speed and reliability claims come from its author and one forum thread; there is no independent benchmark. It is pre-1.0 and its options may change.

---

## 5. CRAP score and complexity limits

### Takeaway
CRAP punishes functions that are both complicated and poorly tested. The classic alarm line is 30; people running agents use far stricter lines (Martin: under 8 or 10 per function). Several small Python tools now compute it from coverage.py data, and Martin's own `crapper` covers Python and Swift.

### Cited Findings
- Formula: `CRAP = CC² × (1 − coverage)³ + CC`, CC being cyclomatic complexity and coverage the tested fraction of the function. [primary] — [unclebob/crapper README](https://github.com/unclebob/crapper)
- Bands in crapper: 1–5 low risk, 5–30 worth a look, 30+ complex and under-tested. `./crapper --threshold 30` exits 2 if the worst score is above 30; `./crapper --changed` checks only git additions and edits; `--use-existing-coverage` reads reports already on disk. For Python it uses coverage.py (LCOV) with pytest; for Swift it uses `swift test --enable-code-coverage` with `llvm-cov export`, or `xcodebuild test` with `xccov`. [primary] — [unclebob/crapper README](https://github.com/unclebob/crapper)
- Who advocates it for AI-written code and at what level: Martin kept "Crap below 8" (March 2026), requires "CRAP < 10" in ub-mode, and experimented with "CRAP below 4". [X snippet / primary / X snippet] — [X, Mar 2026](https://x.com/unclebobmartin/status/2032562619849101804); [ub-mode](https://github.com/unclebob/ub-mode); [X, Aug 2026](https://x.com/unclebobmartin/status/2089449442089025936)
- He says he accepts more complexity from agents than from people. [second-hand] — [with-agents.dev](https://with-agents.dev/summaries/coding-with-agents/uncle-bob-on-software-fundamentals-in-the-age-of-ai/)
- Python tools found (all second-hand, search summary): `crapkit` (PyPI 0.9.0; complexity via lizard; per-function branch coverage from coverage.py; ratchet gates; needs coverage.py 7.13.1+ with pytest) — [PyPI](https://pypi.org/project/crapkit/0.9.0/); `crapcheck` (v0.1.0; reads coverage.py's JSON report; optional threshold) — [repo](https://github.com/Dedekind-Cut-Labs-LLC/crapcheck); `crap-score` (Rust binary; reads LCOV from `coverage lcov`; `--fail-above`) — [repo](https://github.com/deangrant/crap-score).
- Do-it-yourself pattern used in real 2026 repos: radon's `ComplexityVisitor` for complexity plus coverage.py's JSON export, with a report line drawn at CRAP = 30. [second-hand] — [quern issue](https://github.com/quern-dev/quern/issues/395); [tg-workspace PR](https://github.com/onhazrat/tg-workspace/pull/64)
- Complexity limits in common use: Ruff's cyclomatic rule `C901` is off by default and its default ceiling is 10; related Ruff rules default to 6 returns (`PLR0911`), 12 branches (`PLR0912`), 50 statements (`PLR0915`). `complexipy` measures cognitive complexity with a default limit of 15 (the number comes from Sonar's rule S3776), set as `[tool.complexipy] max-complexity-allowed = 15`; it has `--diff`/`--staged` modes and a snapshot file for existing offenders. [second-hand, search summary of docs] — [complexipy usage guide](https://rohaquinlop.github.io/complexipy/usage-guide/); [example PR](https://github.com/proteanhq/shopstream/pull/163)
- Böckeler names max arguments, file length, function length and cyclomatic complexity as the key maintainability failure points for agents, and notes these limits "weren't even active" in the linter's default preset. [primary] — [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html)
- OpenAI enforces file-size limits by linter. [primary] — [OpenAI](https://openai.com/index/harness-engineering/)

### Inferences
- Reading the formula: with 100% coverage, CRAP equals the complexity. With 0% coverage it is complexity² + complexity, so an untested function of complexity 5 already scores 30. A limit of 10 therefore means "no function more complex than 10, and anything near 10 must be fully tested".
- Recommended lines: hard fail at 30 anywhere (the classic line); fail at 10 for any function added or changed (ub-mode's line). Tighten to 8 once the suite is stable.
- Tool choice for this repo: `crapper` is the only tool found that covers both Python and Swift and has `--changed` and `--threshold`, but it is installed by cloning, not from a package index, and is Martin's personal tooling. A 40-line script (radon + coverage.py JSON) is the lowest-risk choice for Python and is what several 2026 repos do; that script can be written and tested by the agent itself, as Martin recommends.
- Use both complexity measures: Ruff `C901` at 10 (cheap, on every edit) and complexipy at 15 (reads closer to "hard for a person to follow").

### Gaps
- The original source of the 30 threshold (Savoia and Evans, crap4j, 2007) was not re-read in this session [not verified]; the crapper README's "30+" band is the confirmed source here.
- complexipy's current version is unclear: one source shows 8.0.1 in use, another lists 6.2.0 (July 2026) as latest.
- No sourced CRAP tool for Swift other than crapper was found.

---

## 6. Static gates

### Takeaway
Fast deterministic checks do most of the daily work: formatter and linter on every edit, strict type checking, import-direction rules, and limits on size and complexity. For type checking the late-2026 field has changed: ty 1.0 shipped on 1 December 2026 and Pyrefly reached 1.0 in May 2026.

### Cited Findings
- Type checking is treated as required back-pressure for Python: Huntley warns that without it you get "a bonfire of outcomes". [primary] — [Huntley](https://ghuntley.com/ralph/)
- "Strong typing enables type-checking sensors, clear module boundaries enable architectural rules" (what Böckeler calls harnessability). New projects can build this in from the start. [primary] — [Böckeler](https://martinfowler.com/articles/harness-engineering.html)
- Type checkers, late 2026 [all second-hand, search summary]: ty 1.0.0 on 1 Dec 2026 (1.2.0 by 5 Dec); Pyrefly 1.0 in May 2026 (1.5.2 in early Dec); Pyrefly passes 146 of 146 typing-spec conformance tests against 142 for ty; Astral claims ty is 1.46× faster than Pyrefly on average; basedpyright's maintainer published a post on 24 Nov 2026 steering users towards Pyrefly. One small hands-on comparison (6 Dec 2026) found real bugs caught: basedpyright 15, ty 14, Pyrefly 13. — [comparison guide](https://pythonresources.com/guides/python-type-checkers-compared/); [basedpyright maintainer post](https://detachhead.codeberg.page/workproperly/blog/2026/11/24/the-state-of-python-type-checking-and-the-future-of-basedpyright/); [hands-on issue](https://github.com/bensullivan2002/wren/issues/59)
- mutmut can use only Pyrefly or mypy as its type checker. [primary] — [mutmut on PyPI](https://pypi.org/project/mutmut/)
- Import and architecture rules: import-linter reads contracts from `pyproject.toml` (`[tool.importlinter]` with `root_package`, and `[[tool.importlinter.contracts]]` entries with `name`, `type`, and `layers` or `source_modules`/`forbidden_modules`). Contract types: `layers`, `independence`, `forbidden`, `protected`, `acyclic_siblings`. Command: `lint-imports`. A September 2026 project pinned `import-linter>=2.15`. [second-hand] — [example PR](https://github.com/michaelegner/architecture-intelligence-platform/pull/306); [contract-type survey](https://github.com/phillipecardenuto/repo-understanding/issues/16)
- Why it matters for agents: Böckeler's dependency rules helped the agent clean up the folder structure and keep to it; limits: only what imports, file names and folders can express. OpenAI enforces a fixed layer order by structural tests. Martin: "Run a dependency checker to keep your architecture under control". [primary / primary / X snippet] — [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [OpenAI](https://openai.com/index/harness-engineering/); [Martin](https://x.com/unclebobmartin/status/2046219157633433782)
- Linter messages should tell the agent how to fix the problem. [primary] — [OpenAI](https://openai.com/index/harness-engineering/); [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html)
- Duplicate code: Martin's `dryer` flags blocks at 0.8 similarity or more; Böckeler found agents "quite happy to copy and paste"; OpenAI's golden principle is to prefer shared utilities over hand-rolled helpers. [primary] — [ub-mode](https://github.com/unclebob/ub-mode); [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [OpenAI](https://openai.com/index/harness-engineering/)
- Secrets and security: Böckeler ran GitLeaks as a pre-commit check and Semgrep for security scanning, plus a scheduled dependency-freshness report. The Claude Code docs give a secret scanner as the example where a hook should block if the scanner itself fails (`onFailure: "block"`). [primary] — [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Dead code is listed by Böckeler as a continuous "drift" check and by Martin as a clean-up step ("delete dead code"). [primary] — [Böckeler](https://martinfowler.com/articles/harness-engineering.html); [ub-mode](https://github.com/unclebob/ub-mode)

### Inferences
- Type checker pick: **Pyrefly in strict settings** as the gate (1.0 since May, full conformance, endorsed by the basedpyright maintainer, named by Huntley, and the only fast checker mutmut can use). ty is the alternative if an all-Astral toolchain (uv, Ruff, ty) matters more; it was ten days past 1.0 when these notes were written.
- Ruff does four jobs in one fast tool: formatting, lint, complexity (`C901`, `PLR09xx`), and banned patterns (for example banning `print`, bare `except`, unused code, relative imports) [rule names beyond those cited above not verified in this session].
- Give import-linter a `layers` contract on day one. It is far cheaper to set module direction before code exists than to untangle it later, and Martin, OpenAI and Böckeler all keep this decision with the human.
- Swift side: SwiftLint with `--strict` and swift-format, with its own limits for file length, function length and complexity [not verified in this session].

### Gaps
- Ruff's current version and exact rule list were not re-read. vulture (dead code), pip-audit or a uv-native audit command (dependency scanning), gitleaks command syntax, SwiftLint and swift-format options are all from background knowledge [not verified].
- All type-checker figures are second-hand; I did not read Astral's or Meta's own announcements.
- tach (another Python boundary tool) may no longer be maintained; one October 2026 project flagged this. Not confirmed.

---

## 7. Process: specs, slices, boards, flow, docs, context

### Takeaway
Write a short spec, let a fresh session build one small slice against it, and keep plans and decisions as files in the repo. Heavy spec frameworks get mixed reviews from the practitioners; small steps with frequent checks get consistent support.

### Cited Findings
- Spec first, then a clean session: have Claude interview you, write `SPEC.md`, then "start a fresh session to build from it, so the build begins with a clean context and a written definition of done." The reviewer is later pointed at the same file. [primary] — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Böckeler's three levels of spec-driven development: spec-first, spec-anchored (kept and maintained), spec-as-source (people edit only the spec). Her findings: Kiro turned a small bug into four user stories with 16 acceptance criteria; spec-kit produced verbose files — "I'd rather review code than all these markdown files"; agents still ignored the written specs; she prefers small iterative steps. [primary] — [Böckeler, 15 Oct 2025](https://martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html)
- Thoughtworks Radar: spec-driven development at "Assess"; a new "AI-driven documentation sprawl" warning names spec-kit and BMAD; OpenSpec moved to "Trial" in Vol. 35. [second-hand] — [Radar techniques](https://www.thoughtworks.com/radar/techniques); [Vol. 35 write-up](https://www.onext.es/en/insights/thoughtworks-radar-35-what-to-adopt-agents/)
- Martin found detailed up-front plans broke down when building exposed missed assumptions; he prefers small stories with frequent review, and does not keep a spec archive. [second-hand] — [with-agents.dev](https://with-agents.dev/summaries/coding-with-agents/uncle-bob-on-software-fundamentals-in-the-age-of-ai/); [Alex Rusin](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/)
- Steinberger says systems that take a complete idea and produce output "wouldn't work well for me"; he talks the plan through, then "write plan to docs/*.md and build this." [primary] — [Steinberger](https://steipete.me/posts/2025/shipping-at-inference-speed)
- Plans and progress as repo files: OpenAI checks execution plans into the repo with progress and decision logs; Anthropic uses a JSON feature list plus a progress file; Huntley uses `fix_plan.md`; Beck uses `plan.md`; Yegge files issues in a repo-local tracker. [primary ×4, second-hand for Yegge] — [OpenAI](https://openai.com/index/harness-engineering/); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents); [Huntley](https://ghuntley.com/ralph/); [Beck](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes)
- One task per session or loop. [primary] — [Huntley](https://ghuntley.com/ralph/); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Commit hygiene: small frequent commits, only on green, structural and behavioural changes never mixed (Beck); a descriptive commit at the end of every session so bad work can be rolled back (Anthropic); leave the code in a state that could be merged. [primary] — [Beck](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Flow: Steinberger commits straight to main as a solo developer; OpenAI uses short-lived pull requests with minimal merge gates and agent-to-agent review. [primary] — [Steinberger](https://steipete.me/posts/2025/shipping-at-inference-speed); [OpenAI](https://openai.com/index/harness-engineering/)
- CI is the last word: the Claude Code docs list "Branch protection, a person who approves the merge" as the deterministic form of "who has the last word", and warn to protect `main` with a rule a scheduled agent cannot bypass. Carlini added CI so new commits cannot break existing code. [primary] — [Claude Code best practices](https://code.claude.com/docs/en/best-practices); [Carlini](https://www.anthropic.com/engineering/building-c-compiler)
- Keeping docs current: OpenAI lints docs for freshness and cross-links and runs a doc-gardening agent; Steinberger keeps per-feature docs the agent writes. [primary] — [OpenAI](https://openai.com/index/harness-engineering/); [Steinberger](https://steipete.me/posts/2025/shipping-at-inference-speed)
- Keeping context small: narrow agents with fresh context (Martin); the main session as a scheduler that hands noisy work to sub-agents (Huntley). The current Claude Code docs say running out of context is now rare (1M-token window, automatic compaction) but `/clear` between unrelated tasks is "still worth doing, because a focused context gets you better answers and costs less." [second-hand / primary / primary] — [Alex Rusin](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/); [Huntley](https://ghuntley.com/ralph/); [Claude Code best practices](https://code.claude.com/docs/en/best-practices)

### Inferences
- Lightest process that matches the evidence: one short spec per feature in `docs/specs/`, Given/When/Then acceptance criteria inside it, one decision record per real architecture choice, and a task list file the agent updates. Skip the heavy frameworks (spec-kit, BMAD) at the start; both Böckeler and the Radar warn about the volume of generated documents.
- A solo developer with strong gates can work on main with small commits. As soon as agents run unattended (overnight or scheduled), switch to short-lived branches with pull requests, because then CI and branch protection are the only checks left.
- Store the task list as JSON or a tracker with a fixed shape rather than free Markdown where the agent should only tick items; Anthropic chose JSON for this reason.

### Gaps
- I did not read primary material on BMAD, Kiro's 2026 state or OpenSpec.
- No practitioner source was found on how to split work between a Python backend and an iPhone app specifically.

---

## 8. Claude Code configuration (official docs, December 2026)

### Takeaway
The official guidance has one central idea: anything that must always or never happen belongs in a hook, a deny rule or CI, not in `CLAUDE.md`. Keep `CLAUDE.md` under 200 lines and limited to what the agent cannot learn by reading the repo. Keep the enforced set small.

### Cited Findings

**Instruction files**
- "Deterministic and non-deterministic instructions": prompts, `CLAUDE.md` and skills are read by the model, which decides; hooks, deny rules and managed settings are applied by Claude Code every time. "If you keep adding emphasis to a `CLAUDE.md` line and Claude still misses it, that's a sign the line belongs in a hook." [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- What goes in `CLAUDE.md`: the exact test, type-check and lint commands and how to run one test file; places where the code is misleading; decisions not in the repo; "Anything you've had to correct twice already." Size: "target under 200 lines per CLAUDE.md file. Longer files consume more context and reduce adherence." [primary] — [best practices](https://code.claude.com/docs/en/best-practices); [memory](https://code.claude.com/docs/en/memory)
- Old advice now withdrawn by the docs: describing architecture and file layout in `CLAUDE.md` ("Claude reads the repo itself"), ALL CAPS emphasis, "think hard", "don't be lazy". [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Path-scoped rules: files in `.claude/rules/` with a `paths:` list at the top load only when Claude works on matching files. Rules without `paths` load at start like `CLAUDE.md`. [primary] — [memory](https://code.claude.com/docs/en/memory)
- `CLAUDE.md` in a sub-folder loads when Claude first touches a file there. `@path` imports work up to four levels deep but do not reduce context cost. `CLAUDE.local.md` is for personal notes and should be git-ignored. `AGENTS.md` is read directly when there is no `CLAUDE.md` (Claude Code v2.1.277+); to use both, put `@AGENTS.md` in `CLAUDE.md`. [primary] — [memory](https://code.claude.com/docs/en/memory)
- `/init` drafts a `CLAUDE.md`; `/doctor` suggests cuts; `/doctor prompt-audit` flags stale or contradicting instructions. [primary] — [best practices](https://code.claude.com/docs/en/best-practices)

**Hooks**
- Events (35 listed; the ones that matter here): `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `PostToolBatch`, `Stop`, `SubagentStop`, `TaskCompleted`, `ConfigChange`, `PreCompact`, `SessionEnd`. Handler types: `command`, `http`, `mcp_tool`, `prompt`, `agent` (experimental). [primary] — [hooks reference](https://code.claude.com/docs/en/hooks)
- Shape in `.claude/settings.json`: event → list of `{ "matcher": "...", "hooks": [ { "type": "command", "command": "..." } ] }`. Handler fields include `if`, `timeout`, `async`, `onFailure`. Default timeout 600 s for commands. [primary] — [hooks reference](https://code.claude.com/docs/en/hooks)
- Exit codes: 0 = fine; 2 = block, and the text on stderr goes back to Claude as the reason; other = non-blocking error unless `onFailure: "block"`. Exit 2 on `PreToolUse` blocks the tool call; on `Stop` it prevents stopping; on `PostToolUse` it only shows the message because the tool already ran ("PostToolUse hooks can't undo actions"). [primary] — [hooks reference](https://code.claude.com/docs/en/hooks); [hooks guide](https://code.claude.com/docs/en/hooks-guide)
- A `prompt` or `agent` hook asks another model, so it is not deterministic: "For real enforcement, use a `command`, `http`, or `mcp_tool` hook". [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Official Stop-hook example (definition of done): `{ "hooks": { "Stop": [ { "hooks": [ { "type": "command", "command": "pnpm tsc --noEmit 1>&2 || exit 2" } ] } ] } }`. If the hook blocks eight stops in a row with no tool call in between, Claude Code overrides it; raise the cap with `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`. The hook's input has a `stop_hook_active` field the script can read to detect it already forced a continuation. `Stop` has no matcher and fires every time Claude ends a turn. [primary] — [best practices](https://code.claude.com/docs/en/best-practices); [hooks guide](https://code.claude.com/docs/en/hooks-guide)
- Official format-after-edit example: a `PostToolUse` hook with `"matcher": "Edit|Write"` that reads the file path with `jq -r '.tool_input.file_path'` and runs the formatter on it. [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Official protect-files example: a `PreToolUse` hook on `Edit|Write` calling `.claude/hooks/protect-files.sh`, which exits 2 when the path matches a protected pattern. Caveat: "Claude can still change the protected files with shell commands"; add `Edit(...)` deny rules per path to cover some of those. [primary] — [hooks guide](https://code.claude.com/docs/en/hooks-guide)
- A `ConfigChange` hook can log every change to settings or skills during a session. A `SessionStart` hook with matcher `compact` can re-inject key context after the conversation is compressed. [primary] — [hooks guide](https://code.claude.com/docs/en/hooks-guide)
- Hooks can also be declared inside a skill or a sub-agent file, active only while it runs. Command hooks run outside the sandbox. [primary] — [hooks guide](https://code.claude.com/docs/en/hooks-guide); [sandboxing](https://code.claude.com/docs/en/sandboxing)
- "keep the enforced set small. Every hook and deny rule will occasionally fire when it shouldn't... If you ever find yourself at forty of them, most are probably preferences". [primary] — [best practices](https://code.claude.com/docs/en/best-practices)

**Permissions and sandbox**
- `permissions` has `allow`, `ask`, `deny`. "`deny` rules hold in every permission mode, including auto and `bypassPermissions`". Example: `"deny": ["Read(./.env)", "Read(./secrets/**)"]`, `"ask": ["Bash(git push *)"]`. Rules match tool calls, not intent: a script that opens the file is not covered. [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- New sessions start in auto mode: a classifier model reviews actions and blocks things like `curl | bash`, production deploys and force pushes. It is a judgement and can be wrong, "so your 'never' rules belong in deny rules or hooks." `bypassPermissions` "only makes sense in a disposable container." [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Sandbox: `/sandbox`, or `"sandbox": { "enabled": true }`. Keys: `sandbox.filesystem.allowWrite`, `sandbox.network.allowedDomains`, `sandbox.network.strictAllowlist`, `sandbox.credentials`, `sandbox.excludedCommands`, `sandbox.allowUnsandboxedCommands` (false = strict mode), `sandbox.autoAllowBashIfSandboxed`, `sandbox.failIfUnavailable`. Works on macOS with nothing to install. It limits shell commands only, not Claude's own Read/Edit/Write tools, and "isn't a security boundary"; for real isolation use a container or virtual machine. [primary] — [sandbox setup](https://code.claude.com/docs/en/sandbox-setup); [sandboxing overview](https://code.claude.com/docs/en/sandboxing)
- Where a rule lives decides who it binds: `.claude/settings.json` is committed and applies to everyone in the repo; `.claude/settings.local.json` and `~/.claude/settings.json` are personal. [primary] — [best practices](https://code.claude.com/docs/en/best-practices)

**Skills, sub-agents, review**
- Skills (`.claude/skills/<name>/SKILL.md`) hold procedures; only the name and description load until needed, so they cost less context than `CLAUDE.md`. `disable-model-invocation: true` makes a skill run only when the human types it. [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Sub-agents live in `.claude/agents/`. Fields include `name`, `description`, `tools`, `disallowedTools`, `model`, `permissionMode`, `maxTurns`, `skills`, `hooks`, `memory`, `isolation` (`worktree`), `effort`, `omitClaudeMd`. A reviewer with `tools: Read, Grep, Glob` cannot edit anything, "and that limit is enforced by Claude Code rather than requested in a prompt." [primary] — [sub-agents](https://code.claude.com/docs/en/sub-agents); [best practices](https://code.claude.com/docs/en/best-practices)
- Why a separate reviewer helps: "A fresh reviewer does help, because it hasn't seen your reasoning"; but "Handing the same task to a subagent doesn't make the answer any better." Keep "skip style" in the review prompt: "A reviewer that's asked to find problems will always find something. If you fix every finding, you end up with extra abstraction layers and tests for cases that can't happen." [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Built-in checks: `/code-review` (reviews the diff in a fresh sub-agent), `/verify` (builds and runs the app and looks at the result), `/goal <condition>` (a separate model checks the condition after every turn and sends Claude back until it holds). [primary] — [best practices](https://code.claude.com/docs/en/best-practices)

**Unattended runs, parallel work, CI**
- Five questions before leaving a run alone: does it know what done looks like, can it check its own work, what may it touch, what stops it (`--max-turns`, `--max-budget-usd`), and who signs off. [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Scripted runs: `claude -p "..."` with `--allowedTools`, `--permission-mode dontAsk`, `--max-turns`, `--output-format json`. `--bare` skips hooks, skills and `CLAUDE.md`, "so don't use `--bare` for a run that needs them." [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- Parallel work: `claude -w <name>` starts a session in its own git worktree (a separate checkout); `.worktreeinclude` copies git-ignored files such as `.env` into each one. [primary] — [best practices](https://code.claude.com/docs/en/best-practices)
- CI: `anthropics/claude-code-action@v1`, set up with `/install-github-app`. Inputs: `prompt`, `claude_args`, `anthropic_api_key` or `claude_code_oauth_token`, `settings`. A ready review workflow runs the `code-review` plugin with `--comment` to post inline comments. Cost controls: `--max-turns` in `claude_args`, workflow timeouts, concurrency limits. A separate managed "Code Review" product reviews every pull request without a workflow file. [primary] — [GitHub Actions docs](https://code.claude.com/docs/en/github-actions)
- Plan mode still exists as a permission mode (`plan`). The current best-practice page no longer centres on "explore, plan, code"; it recommends the interview-then-`SPEC.md` flow instead. [primary] — [sub-agents](https://code.claude.com/docs/en/sub-agents); [best practices](https://code.claude.com/docs/en/best-practices)

### Inferences
- Suggested layout for this repo:
  - `CLAUDE.md` (well under 200 lines): commands for each gate, how to run one test, the "never edit" list, and a pointer to `docs/`. One new line per repeated mistake.
  - `.claude/rules/python.md` with `paths: ["backend/**/*.py"]` and `.claude/rules/swift.md` with `paths: ["ios/**/*.swift"]`, so each side's rules load only when relevant.
  - `.claude/settings.json` (committed): permissions, hooks, sandbox.
  - `.claude/hooks/`: `protect-files.sh`, `format-and-lint.sh`, `definition-of-done.sh`.
  - `.claude/agents/reviewer.md` (read-only tools) and optionally `test-writer.md`.
  - `.claude/skills/`: `new-feature` (interview → spec → red/green → gates), `mutation-fix` (read survivors, strengthen tests).
- Sketch of the settings, built from the official examples (file names are mine):

  ```json
  {
    "permissions": {
      "allow": ["Bash(uv run pytest *)", "Bash(uv run ruff *)", "Bash(uv run pyrefly *)", "Bash(xcodebuild test *)"],
      "ask": ["Bash(git push *)"],
      "deny": [
        "Read(./.env)",
        "Edit(./acceptance/**)",
        "Edit(./quality/**)",
        "Edit(./.claude/hooks/**)",
        "Edit(./.claude/settings.json)",
        "Edit(./.github/workflows/**)"
      ]
    },
    "hooks": {
      "PreToolUse": [
        { "matcher": "Edit|Write",
          "hooks": [ { "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/protect-files.sh", "onFailure": "block" } ] }
      ],
      "PostToolUse": [
        { "matcher": "Edit|Write",
          "hooks": [ { "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/format-and-lint.sh" } ] }
      ],
      "Stop": [
        { "hooks": [ { "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/definition-of-done.sh", "timeout": 600 } ] }
      ]
    }
  }
  ```

- Keep the gate thresholds (coverage floor, CRAP limit, complexity limits, mutation floor) in one protected folder (here `quality/`) rather than loose in `pyproject.toml`, so the agent cannot quietly lower a number. Where a tool insists on `pyproject.toml`, have CI fail if those lines change without human approval.
- The Stop script should: exit 0 at once when `git status` shows no changed source files (the hook fires on every turn, including plain answers); otherwise run the fast gates on changed files only; print a short failure summary to stderr; exit 2 on failure. Aim for under about a minute.
- Trade-off on `stop_hook_active`: the docs' sample exits early when it is true, which avoids loops but also lets the second stop attempt through unchecked. For a definition-of-done gate it is stricter to keep checking and rely on the eight-block cap, which only triggers when Claude makes no tool call between attempts. This is my reading, not documented advice.
- Hooks are a convenience, CI is the real gate. Hooks can be walked around (`--bare`, shell edits, personal settings). The same gate script must run in CI with branch protection on `main`.
- Start with three hooks, not thirty; the docs, Böckeler ("feedback overload") and Martin's rethink all point the same way.

### Gaps
- The hooks reference page was too long to read in full; the complete `Stop` input and output fields were confirmed only through the hooks guide and best-practice page.
- Whether `xcodebuild` and the iOS Simulator work inside the Bash sandbox on macOS was not documented on the pages read. Expect to need `sandbox.excludedCommands` or extra `allowWrite` folders (for example Xcode's build folder) [not verified].
- Agent teams, the managed Code Review product's details and pricing, and plugin packaging were not researched.

---

## 9. Known failure modes and countermeasures

### Takeaway
Every failure mode named by practitioners has a mechanical countermeasure. The pattern is always the same: a second, independent signal that the agent did not write and cannot edit.

### Cited Findings

| Failure mode | Evidence | Countermeasure | Sources |
|---|---|---|---|
| Tests that run code but check nothing ("test theatre") | 100% statement coverage with 13 surviving mutants; weak link between coverage and mutation score in studies | Mutation testing on changed code; require zero survivors | [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [ISSTA 2026 study](https://arxiv.org/abs/2607.22880); [ub-mode](https://github.com/unclebob/ub-mode) |
| Tests written to match the code, not the requirement | Earlier studies found AI test checks encoding actual rather than expected behaviour [second-hand] | Red/green: test must fail first; human-owned acceptance tests | [Willison](https://simonwillison.net/guides/agentic-engineering-patterns/red-green-tdd/); [Martin](https://x.com/unclebobmartin/status/2046219157633433782); [arXiv 2608.15188 related work](https://arxiv.org/abs/2608.15188) |
| Deleting, disabling or weakening tests | Beck's warning signs; Anthropic's explicit rule | Block edits to protected test folders by hook and deny rule; CI fails if protected files change; review test changes separately | [Beck](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents); [hooks guide](https://code.claude.com/docs/en/hooks-guide) |
| Faked or canned implementations, placeholders | Beck: ten hard-coded responses, which came back after removal; StrongDM agents "wrote return true"; Huntley: bias to "minimal and placeholder implementations" | Holdout scenarios the agent cannot see; property tests with random inputs; mutation testing; scheduled scans for TODO/placeholder; end-to-end check against the real service or a faithful twin | [Beck](https://newsletter.kentbeck.com/p/human-needs-genie-needs); [Stanford CodeX](https://law.stanford.edu/2026/02/08/built-by-agents-tested-by-agents-trusted-by-whom/); [Huntley](https://ghuntley.com/ralph/); [StrongDM](https://simonwillison.net/2026/Feb/7/software-factory/) |
| Gaming the gate (lowering a threshold, adding a suppress comment) | Böckeler made suppressions visible and reviewable; limits can be raised but "doesn't suppress the threshold forever" | Thresholds in protected files; suppressions need a reason and show up in review; `ConfigChange` log; ratchet (numbers may only improve) | [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [hooks guide](https://code.claude.com/docs/en/hooks-guide) |
| Declaring done too early | "Claude stops when the work looks done"; Anthropic's failure table | Stop hook; `/goal`; feature list with a `passes` field; ask for command output as evidence | [best practices](https://code.claude.com/docs/en/best-practices); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) |
| Agent grades its own work too kindly | "agents reliably skew positive when grading their own work" | Separate read-only reviewer or evaluator with fresh context; review against the spec, skip style | [Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps); [best practices](https://code.claude.com/docs/en/best-practices) |
| Complexity creep | Böckeler: arguments, file length, function length, complexity are the key failure points | Complexity and size limits in the linter; CRAP limit; "cleaner" pass | [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [Alex Rusin on Martin](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/) |
| Duplicated code | Agents "are quite happy to copy and paste" | Duplicate detector (Martin's `dryer` at 0.8); recurring clean-up agent; "prefer shared utilities" rule | [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [ub-mode](https://github.com/unclebob/ub-mode); [OpenAI](https://openai.com/index/harness-engineering/) |
| Architecture drift | OpenAI spent 20% of the week on "AI slop" before automating clean-up | Import-direction rules; structural tests; human owns module boundaries | [OpenAI](https://openai.com/index/harness-engineering/); [Alex Rusin on Martin](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/) |
| Features nobody asked for | Beck's second warning sign | One task per session; review against the spec; test-first limits scope | [Beck](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes); [Huntley](https://ghuntley.com/ralph/) |
| Regressions as the code grows | Carlini: "New features and bugfixes frequently broke existing functionality" | CI that blocks any commit breaking existing tests | [Carlini](https://www.anthropic.com/engineering/building-c-compiler) |
| Instructions ignored in long sessions | Martin: long prompts treated as guidelines; agent skipped Böckeler's check script "many, many times" | Move the rule into a hook; shorten the instruction file | [Alex Rusin on Martin](https://blog.alexrusin.com/uncle-bob-ai-coding-agents/); [Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html); [best practices](https://code.claude.com/docs/en/best-practices) |
| Over-harnessing | Martin's rethink; Böckeler's "feedback overload"; Anthropic removed parts as models improved; reviewer findings cause needless abstraction | Add a gate only after a real failure; drop gates that never fire; cap review scope | [Martin](https://x.com/unclebobmartin/status/2098432570887217520); [Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps); [best practices](https://code.claude.com/docs/en/best-practices) |
| Over-specified tests that freeze the design | Martin's February 2026 caution on mutation testing [second-hand] | "Test Behavior (Not Implementation)"; allow justified `no mutate` marks | [GitHub issue quoting Martin](https://github.com/AndrewGodlewsky/rising-repos-site/issues/50); [ub-mode](https://github.com/unclebob/ub-mode) |
| Mocked-everything tests | Not named as such in the primary sources read; closest are Beck's canned-response case and Anthropic's finding that unit tests and `curl` missed end-to-end failures | End-to-end checks through the real interface; service twins; mutation testing | [Beck](https://newsletter.kentbeck.com/p/human-needs-genie-needs); [Anthropic](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) |

### Inferences
- The two failure modes most likely to hurt this project early are fake implementations around outside services and weak tests around the AI-agent parts. Both need an independent check: a real end-to-end run for the first, an eval set for the second.
- Sensors can pull against each other (Böckeler: splitting big functions pushed complexity elsewhere). Expect to tune limits in the first weeks; log which gates fire.

### Gaps
- No practitioner source gives measured rates for these failure modes with late-2026 models. The research papers cover generated unit tests, not full agent workflows.

---

## 10. Recommended gate set

### Takeaway
A small set of hard gates, run at four moments: on every edit (seconds), when the agent tries to stop (about a minute, changed files only), before merge in CI (everything, no bypass), and nightly (the slow, whole-repo checks). Thresholds below marked "judgement" are my synthesis; no named source gives that exact number.

### Cited Findings
The sources behind each row are cited in sections 2–8. Key anchors: coverage "high 90s", CRAP below 8–10, kill surviving mutants — [Martin](https://x.com/unclebobmartin/status/2032562619849101804), [ub-mode](https://github.com/unclebob/ub-mode); classic CRAP line 30 — [crapper](https://github.com/unclebob/crapper); fast checks before commit, expensive after — [Böckeler](https://martinfowler.com/articles/harness-engineering.html); Stop hook and deny rules — [Claude Code best practices](https://code.claude.com/docs/en/best-practices); mutmut usage — [mutmut](https://github.com/boxed/mutmut); xcmutate usage — [Swift Forums](https://forums.swift.org/t/i-built-a-mutation-testing-tool-for-swift-to-check-whether-ai-written-tests-actually-test-anything/91043); evals — [Anthropic](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents).

### Inferences

**Python backend**

| Gate | Tool | Command | Threshold | When it runs |
|---|---|---|---|---|
| Format | Ruff | `uv run ruff format <file>` | Always applied | On edit (PostToolUse hook); CI checks with `ruff format --check .` |
| Lint and banned patterns | Ruff | `uv run ruff check --fix <file>` / `uv run ruff check .` | Zero findings; every suppression needs a reason | On edit; on stop; CI |
| Cyclomatic complexity | Ruff `C901` (+ `PLR0911/0912/0915`) | part of `ruff check` | Max 10 per function (tool default); 50 statements | On edit; CI |
| Cognitive complexity | complexipy | `uv run complexipy src` | Max 15 per function (tool default) | On stop; CI |
| Types | Pyrefly, strict (alternative: ty) | `uv run pyrefly check` | Zero errors | On stop; CI |
| Unit and property tests | pytest + Hypothesis | `uv run pytest -x -q` | All pass; new behaviour test-first (red, then green) | On stop (affected tests); CI (all) |
| Branch coverage, total | coverage.py via pytest-cov | `uv run pytest --cov=src --cov-branch --cov-report=xml --cov-report=json --cov-fail-under=90` | 90% to start, ratchet upward, target "high 90s" (judgement + Martin) | CI; on stop for changed packages |
| Coverage of changed lines | diff-cover ≥ 10.4 | `uv run diff-cover coverage.xml --compare-branch=origin/main --branch-coverage --fail-under=95` | 95% (judgement; practice ranges 80–100) | On stop; CI |
| CRAP score | Small script (radon + coverage.py JSON), or `crapper`/`crapkit` | `uv run python tools/crap.py --changed --max 10` and `--all --max 30` (script name is a placeholder); or `./crapper --changed --threshold 10` | 10 for new or changed functions; 30 anywhere | On stop (changed); CI (all) |
| Mutation testing, changed code | mutmut 3.10 | `uv run mutmut run "app.changed_module*"` (patterns built from `git diff --name-only origin/main...HEAD`) | Zero survivors in changed code, or a `# pragma: no mutate` with a reason (judgement + ub-mode) | On stop for small changes, otherwise pre-merge CI |
| Mutation testing, whole repo | mutmut 3.10 | `uv run mutmut run` then `uv run mutmut export-cicd-stats` | Score never drops; floor 80% to start (judgement) | Nightly; survivors become tasks for the agent |
| Architecture and import direction | import-linter ≥ 2.15 | `uv run lint-imports` | Zero broken contracts | On stop; CI |
| Dead code | vulture [not verified] | `uv run vulture src --min-confidence 80` | Zero findings or an allow-list | CI; nightly |
| Duplicate code | Ruff/pylint duplicate check or Martin's `dryer` [not verified for Python] | tool-specific | No blocks at 0.8 similarity or more (Martin) | Nightly; CI when stable |
| Secrets | gitleaks [command not verified] | `gitleaks` on staged changes | Zero findings; block if the scanner fails | Pre-commit; CI |
| Dependency vulnerabilities | pip-audit or uv's own audit [not verified] | `uv run pip-audit` | No known high-severity issues | CI; nightly |
| Acceptance scenarios (human-owned) | pytest-bdd or behave with Given/When/Then files | `uv run pytest acceptance/` | All pass; agent cannot edit `acceptance/` | On stop; CI |
| Hidden holdout scenarios | Same runner, files stored outside the agent's reach (CI secret or separate repo) | CI job only | All pass, or a satisfaction rate you set | CI pre-merge; nightly |
| Evals for the AI-agent parts | 20–50 scripted tasks with deterministic graders where possible | project eval runner | Regression set near 100%, each task passing k runs in a row | CI on any prompt, tool or model change; nightly |

**iPhone app**

| Gate | Tool | Command | Threshold | When it runs |
|---|---|---|---|---|
| Format and lint | swift-format, SwiftLint [options not verified] | `swiftlint lint --strict` | Zero findings | On edit; CI |
| Build with warnings as errors | Xcode | `xcodebuild build -scheme App -destination 'platform=iOS Simulator,name=<device>'` | Zero warnings | On stop; CI |
| Unit tests | Swift Testing / XCTest | `swift test` for the logic package; `xcodebuild test -scheme App -destination '...' -enableCodeCoverage YES` | All pass | On stop (package); CI (all) |
| Coverage | xccov / llvm-cov | `xcrun xccov view --report --json <result bundle>` | 90% on the logic package (judgement) | CI |
| CRAP score | `crapper` (supports Swift) | `./crapper --changed --threshold 10` | 10 changed; 30 anywhere | CI |
| Mutation testing, changed lines | xcmutate (pre-1.0) | `xcmutate run --since origin/main --package .` or with `--project/--scheme/--destination` | Zero new survivors against a baseline | Pre-merge CI for the logic package; nightly for the app |
| End-to-end check | Agent drives the Simulator; UI tests | `xcodebuild test` with the UI test target | Key flows pass | CI; nightly |
| Contract with the backend | Shared OpenAPI schema, generated client [not verified] | schema diff in CI | No unapproved breaking change | CI |

**Claude Code enforcement points**

| Gate | Mechanism | Rule | When it runs |
|---|---|---|---|
| Protected files | `PreToolUse` hook on `Edit|Write` + `Edit(...)` deny rules | No edits to `acceptance/`, `quality/` thresholds, `.claude/hooks/`, `.claude/settings.json`, CI workflows | Every edit attempt |
| Format and quick lint | `PostToolUse` hook on `Edit|Write` | Run formatter and linter on the changed file; feed errors back | After every edit |
| Definition of done | `Stop` hook running one script; exit 2 with a short reason on failure | Fast gates on changed files: lint, types, tests, changed-line coverage, CRAP, import rules | Each time the agent tries to finish |
| Independent review | Read-only sub-agent (`tools: Read, Grep, Glob`) or `/code-review` | Review the diff against the spec; correctness only, skip style | Before merge |
| Last word | CI on pull requests + branch protection on `main` | Same gate script as the Stop hook plus the slow gates | Pre-merge |
| Spend and scope limits for unattended runs | `--max-turns`, `--max-budget-usd`, sandbox, a dedicated branch | Set per run | Unattended and scheduled runs |

### Gaps
- Commands marked [not verified] need a check against each tool's current documentation before they go into the repo.
- No source gives an agreed mutation-score threshold; the numbers above are a starting point to tune.
- The whole-repo mutation gate needs a small script around `mutmut export-cicd-stats`; its output format was not confirmed.
- xcmutate is pre-1.0 and one user found it too slow for a large app; treat the Swift mutation gate as advisory until it proves stable on this project.
