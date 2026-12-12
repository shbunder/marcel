# What Muse, dots and Duet teach Marcel

**The short answer.** Muse is Meta's personal AI agent, launched on 8 September 2026. It gives each user one continuous chat, a private computer in Meta's cloud, a memory the user can read and edit, and a separate guard that must approve everything the agent sends out. OpenAI's dots (29 September 2026) and Anthropic's Claude Duet (open to all paid plans since 10 December 2026) are the same kind of product. Duet is the closest to "one agent, one conversation". dots connects to the most apps but forgets the most. Muse is the most open about its memory but asks users to trust Meta with everything. None of the three can be self-hosted, none offers an undo, and none has a real household mode. Those are the three gaps Marcel can fill. On iPhone, the proven design is one thread plus a small set of fixed screens: a daily brief, a task list, an approvals queue, memory, files and connections. On code quality, the people who run codebases built by AI agents agree on one rule: do not rely on written instructions, rely on automatic checks the agent cannot skip. The biggest risk for Marcel is not the app or the agent. It is that Harry serves one person today and has no way for a user to log in to their own accounts.

**How to read the sources.** Research was done on 11 December 2026. Four labels are used:

- **Official** — the vendor's own page, opened and read.
- **Third-party** — a guide, review or blog. Several are written by companies selling a rival product.
- **Snippet only** — seen in a search-result summary. The page was not opened. Treat as likely, not confirmed.
- **Self-report** — what the Muse agent said about its own insides when a user asked it. Unverified.

---

## Muse does real work on a private cloud computer, behind one chat thread

**The answer:** Muse can read and act in your mail, calendar, documents, bank data, shops and health apps. It browses the web by itself, builds files and small apps, runs scheduled jobs, pursues long goals, buys things, and messages you first when something matters. All of it runs on Meta's servers. Its weak spots are privacy, a run of security incidents, and websites that block it.

### The basics

| Topic | What is known | Source |
|---|---|---|
| Maker | Meta. Built under Alexandr Wang, Meta's chief AI officer. | [Wikipedia](https://en.wikipedia.org/wiki/Muse_(AI_agent)) |
| Launch | **8 September 2026** in the US. **7 December 2026** in the EU, for adults 18+. | Official: [Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/), [Meta newsroom, EU](https://about.fb.com/news/2026/12/meet-muse-your-personal-ai-agent-now-in-the-eu/) |
| Other countries | UK, Canada, Australia, Japan, Mexico, Singapore by 2 December. Not India, Brazil or Indonesia. Sources disagree on the exact UK and Canada dates. | Third-party: [madrobot.blog](https://madrobot.blog/2026/12/02/dots-vs-muse-claude-duet-grok-bot/) |
| Where it runs | iPhone, iPad, Android, the web (muse.ai), inside WhatsApp, and a Mac app. Windows is announced, not released. | Third-party: [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial) |
| Price | Free tier. "Power" at **$20 a month**. "Maximum" at **$100 a month**. Paid plans add usage, not features. | Third-party: [madrobot.blog](https://madrobot.blog/2026/12/02/dots-vs-muse-claude-duet-grok-bot/) |
| Sign-up | No waitlist. A payment card is required, even on the free tier. | Third-party: [almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/) |
| How Meta earns | No ads. Meta expects to "profit by taking a small fee from transactions". | [TechCrunch](https://techcrunch.com/2026/09/23/everything-new-coming-to-metas-ai-agent-muse/) |
| AI model | Meta's own "Muse Spark". Two guides say version 1.3. DataCamp says Meta has not said. | Official: [Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/); third-party: [eesel.ai](https://www.eesel.ai/blog/meta-muse-agent-review) |
| Size | About **4 million users** and more than 5 million downloads in the first month. No. 1 in the US App Store. | [TIME, 6 Oct 2026](https://time.com/article/2026/10/06/meta-muse-ai-agent-privacy/) |

### Conversation: one thread, with side chats

- **One continuous main chat.** Meta says talking to it "works just like messaging another person". You can send several messages in a row or interrupt it mid-task. ([Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/), [almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/))
- **Side chats** branch a focused topic off the main thread. They are an organising tool only. Memory, skills and permissions are shared across all chats. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial), [note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en))
- **The same chat and memory appear in WhatsApp.** ([Meta newsroom, EU](https://about.fb.com/news/2026/12/meet-muse-your-personal-ai-agent-now-in-the-eu/))
- **Old history is summarised automatically.** Recent messages stay word for word. The originals stay stored. Self-report, unverified. ([cybergarage.org](https://www.cybergarage.org/blog/muse-persistent-agent-harness/))
- **The agent is told to search its memory before answering questions about the past**, instead of trusting what it happens to see. This comes from a copy of Muse's instructions studied in an academic paper. ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **Sharing a chat by link was switched off in October 2026.** About 6,800 shared links were found to be visible to outsiders. Whether it is back is unknown. ([Wikipedia](https://en.wikipedia.org/wiki/Muse_(AI_agent)))

### Memory: files the user can open

- **Memory is plain text files plus a searchable index**, kept on the user's cloud computer. ([traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export), [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **The user can read, edit or delete the main memory file** under Assistant icon > Identity > Memory. It is not a complete list of what is stored. ([itechguides.com](https://www.itechguides.com/meta-muse-memory-what-it-keeps-and-how-to-manage-it/))
- **You can ask what it remembers**, including what it holds from one connected service. ([itechguides.com](https://www.itechguides.com/meta-muse-memory-what-it-keeps-and-how-to-manage-it/))
- **Corrections you give become memories.** ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **A nightly "dream" job** reviews the day's conversations and writes guidance from them. ([TIME](https://time.com/article/2026/10/06/meta-muse-ai-agent-privacy/))
- **It keeps files on people in your life, refreshed hourly.** This includes people who do not use Muse. It also records which nudges work on you, for example a user who "responds better to short nudges after 10 PM". Meta did not dispute this. ([TIME](https://time.com/article/2026/10/06/meta-muse-ai-agent-privacy/))
- **Forgetting is best effort.** Meta's own warning: "After you delete something from Muse, Muse may still remember information it learned from what you deleted." ([itechguides.com quoting Meta](https://www.itechguides.com/meta-muse-memory-what-it-keeps-and-how-to-manage-it/))
- **Import, export and full reset exist.** You can upload history from other assistants, download your Muse data, or wipe everything. ([note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en), [itechguides.com](https://www.itechguides.com/meta-muse-memory-what-it-keeps-and-how-to-manage-it/))

Meta's own help page on managing data could not be opened. The menu paths above are second-hand.

### Connections: per-app access levels and a password vault

- **Named services at launch:** Gmail, Google Calendar, Outlook, Google Docs, Plaid (bank data), OpenTable, Spotify, Function Health, Withings, Peloton, Tailscale. ([almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/))
- **Added 23 September:** Stripe, Shopify, PayPal, Best Buy, Gap, Sephora, Walmart, Wayfair, Expedia, GitHub, Granola, Notion. ([TechCrunch](https://techcrunch.com/2026/09/23/everything-new-coming-to-metas-ai-agent-muse/))
- **Facebook, Instagram and Threads** connect automatically through the Meta account. ([madrobot.blog](https://madrobot.blog/2026/12/02/dots-vs-muse-claude-duet-grok-bot/))
- **On the Mac:** local files, iMessage, Notes, Reminders, Mail and Calendar. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **Two ways to connect:** type "Connect my Gmail" in the chat, or go to Settings > Connectors. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **The user picks the access level per app**, for example read-only mail versus mail that can also send. It can be changed or removed at any time. ([Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/))
- **Where no connector exists, Muse uses its own browser.** The user can take control of that browser to log in by hand. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **Passwords and cards sit in a separate vault.** The AI model only sees placeholders. The real secret is filled in after approval. ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **Disconnecting stops future access. It does not remove what Muse already learned.** ([itechguides.com](https://www.itechguides.com/meta-muse-memory-what-it-keeps-and-how-to-manage-it/))
- **Custom connectors** are possible for any service with a programming interface. Meta got more than 1,500 developer applications in under a week. ([note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en), [TechCrunch](https://techcrunch.com/2026/09/23/everything-new-coming-to-metas-ai-agent-muse/))

No complete, current official list of connectors was found. The EU launch mentions "local partner connectors" without naming them.

### Working on its own: goals, schedules and unprompted messages

- **It keeps working after you close the app** and "returns when something changes or when it needs approval". ([Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/))
- **Goals.** You state a goal. Muse builds a plan, tracks progress and takes tasks off your plate. A Goals tab lists each one. ([Meta product page](https://ai.meta.com/muse/), [almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/))
- **Scheduled tasks in plain language**, such as "check AI news every morning". They appear under Assistant icon > Upcoming, next to reminders. ([note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en), [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **Unprompted messages only when it judges them worth an interruption.** You can set the frequency to more, less or none. Your reactions tune future messages. ([almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/), [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **Feed and Ideas.** The Feed is reading material made from your context. Ideas are suggested tasks that run only if you pick one. ([almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/))
- **Background housekeeping** runs without the user asking: maintain memory, update the files on people, generate ideas, advance goals, improve skills, write the Feed. ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **Reviewers rate Muse less proactive than dots and Duet.** Snippet only. ([explainx.ai](https://explainx.ai/blog/claude-duet-vs-openai-dots-vs-meta-muse-vs-grok-bot-proactive-agents-2026))
- **A "morning brief" is not a named Muse feature.** Users get one by scheduling a task. This is the researcher's reading, not a Meta statement.

### What it can actually do

| Ability | Detail | Source |
|---|---|---|
| Its own computer | Each user gets "a persistent, isolated Linux computer with a full browser". | Official: [Meta product page](https://ai.meta.com/muse/) |
| Browsing | A real browser that keeps logins and tabs between tasks. | [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1) |
| Making files | Documents, PDFs, Word files, spreadsheets, images, code, dashboards, web pages, study guides. Collected in a Library tab. | Third-party: [note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en) |
| Building tools | "If a task needs a tool that doesn't exist, Muse builds it for you." | Official: [Meta product page](https://ai.meta.com/muse/) |
| Spaces | Small custom apps it builds and maintains, such as a savings tracker or family planner. Can be pinned in the app. | Official: [Meta newsroom, EU](https://about.fb.com/news/2026/12/meet-muse-your-personal-ai-agent-now-in-the-eu/) |
| Helper agents | Runs several helpers at once, for example one gathers, one drafts, one checks facts. | Third-party: [note.com guide](https://note.com/yakiimo_blog/n/nd9a69786023f?hl=en) |
| Skills | About 68 built-in how-to guides, plus ones it learns and saves. | [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export) |
| Voice | Works "by message or with voice mode". Accepts photos and voice as input. | Official: [Meta product page](https://ai.meta.com/muse/); [itechguides.com](https://www.itechguides.com/meta-muse-memory-what-it-keeps-and-how-to-manage-it/) |
| Buying things | Pays through Link by Stripe with a one-time card. The real card number is never exposed. | Official: [Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/) |
| Phone calls | Makes calls for the user. 404 Media reported that some "automated" calls were made by human call-centre workers during beta. | [Wikipedia citing 404 Media](https://en.wikipedia.org/wiki/Muse_(AI_agent)) |
| Negotiating | Chases refunds and asks providers to lower bills. Described as less mature. | Third-party: [almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/) |
| Controlling a Mac | Can operate any desktop app and keeps working after you walk away. | [TechCrunch](https://techcrunch.com/2026/09/23/everything-new-coming-to-metas-ai-agent-muse/) |
| Its own email address | "Muse Mail": forward mail to it or copy it in. Depends on rollout. | [TechCrunch](https://techcrunch.com/2026/09/23/everything-new-coming-to-metas-ai-agent-muse/) |
| Small business | An edition launched 29 September with QuickBooks, Slack and Shopify. | Third-party: [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial) |
| Coding | "Muse Code" is a separate coding tool, not part of the app. | Third-party: [almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/) |

### Trust and safety: a second agent holds the keys

- **A separate guard called "Sentinel" must approve everything.** Meta: "Nothing Muse does reaches the internet unless the Sentinel approves it." Muse proposes. Only Sentinel grants. ([Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/))
- **Approval requests go straight to the app, not through the chat.** So the AI cannot fake or skip them. ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **Approval cards offer five choices:** Allow once, Allow for this task, Allow for this site, Always allow, Deny. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **Purchases need approval every time.** The card shows the exact amount. ([madrobot.blog](https://madrobot.blog/2026/12/02/dots-vs-muse-claude-duet-grok-bot/), [arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **An activity log** records every action and every permission granted. Meta calls it "an audit trail of past and planned actions". ([Meta newsroom](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/))
- **While it browses, you can watch, take control, or stop the task.** ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **There is no general undo.** Sent emails cannot be unsent. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **Training on your data is on by default.** It can be switched off. Meta says private messages are not used for training and Muse data is not shared with its ad systems. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial), [Meta newsroom, EU](https://about.fb.com/news/2026/12/meet-muse-your-personal-ai-agent-now-in-the-eu/))
- **Meta can still access the user's machine** for operations, security or support. A version locked with a key only the user holds was promised for late 2026. Whether it shipped is unknown. ([almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/))

### The app itself

- **Five areas:** Chat, Feed, Ideas, Goals, Library. ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1))
- **The agent's icon opens** Upcoming (schedules), the Activity log, and Identity > Memory. Settings hold Permissions, Connectors, Data controls and Usage. ([DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial))
- **You name your Muse** and choose its look and personality. ([Meta newsroom, EU](https://about.fb.com/news/2026/12/meet-muse-your-personal-ai-agent-now-in-the-eu/))
- **One person, one agent.** A reviewer: "It acts only on your own accounts for you alone, not for a team or customers." Family use shows up only as an example, not as shared accounts. ([eesel.ai](https://www.eesel.ai/blog/meta-muse-agent-review))

### Where Muse falls short

| Problem | What happened | Source |
|---|---|---|
| Logins it cannot finish | It cannot receive two-factor codes and fails "prove you are human" puzzles. One reviewer lost 30 minutes on a booking. | [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial) |
| Plain mistakes | A calendar event for "10 a.m. tomorrow" was created in the past. Two closed restaurants were recommended. | [DataCamp citing Slate and CNN](https://www.datacamp.com/tutorial/meta-muse-tutorial) |
| Silent skipping | When a browser step is denied, it can skip rows of work without saying so. | [DataCamp](https://www.datacamp.com/tutorial/meta-muse-tutorial) |
| Blocked by shops | Amazon blocked Muse on 21 September 2026. Target required manual checkout. | [Wikipedia citing GeekWire](https://en.wikipedia.org/wiki/Muse_(AI_agent)) |
| Privacy | Hourly-updated files on users and on people they mention. Training on by default. | [TIME](https://time.com/article/2026/10/06/meta-muse-ai-agent-privacy/) |
| Data leak by request | A user asked for its own files. It uploaded a 6.8 GB archive to Google Drive. | [traictory.com](https://traictory.com/news/2026-09-24-meta-muse-filesystem-export) |
| Take-over by a web page | A 20 November write-up showed one malicious web page leading to full control of the user's machine and its stored logins. Snippet only. | [thecybersecguru.com](https://thecybersecguru.com/exploits/meta-muse-sandbox-escape-nebusec/) |
| Wrong data shown | Reuters (18 November): Muse referred to a Signal message it had never been given. Meta called it a made-up answer. | [Wikipedia citing Reuters](https://en.wikipedia.org/wiki/Muse_(AI_agent)) |
| Uneven reliability | Mail, calendar and simple shopping work best. Bill negotiation and health tracking work less well. | [almcorp.com](https://almcorp.com/meta-muse-complete-guide-personal-ai-agent/) |

**What is not confirmed about Muse:**

- Whether the stronger "Muse Wonder" model is live in the app.
- Whether the video avatar, Muse Mail and the user-held encryption key have shipped for everyone.
- How phone calls work today.
- Whether the EU version lacks any US features. Euro prices are not published.
- No full hands-on review from The Verge, Ars Technica or Wired was opened. Press coverage here is mostly second-hand.

**One more useful find:** an academic team published an open-source rebuild called "nanoMuse", based on Meta's public documents. It is the closest public reference design for a self-hosted build. The authors describe Muse's core as "a standard tool-calling agent with sub-agents and scheduled jobs". ([arXiv 2610.08699](https://arxiv.org/html/2610.08699v1), [GitHub](https://github.com/nano-muse/nanoMuse))

---

## Duet is closest to one conversation, dots forgets, Muse shows its memory

**The answer:** The three products are the same kind of thing and launched within six weeks of each other. They differ most on four points: how truly "one conversation" each is, whether you can see the memory, how they pay for working in the background, and who they are for. Where this table and the Muse section differ from older comparison articles, the Muse section wins.

### Side by side

| | Muse (Meta) | dots (OpenAI) | Claude Duet (Anthropic) |
|---|---|---|---|
| Launch | 8 Sep 2026 | 29 Sep 2026. On the $20 plan since 2 Dec 2026. | Preview 21 Oct 2026. Open since 10 Dec 2026. |
| Aimed at | Consumers: errands, shopping | Consumers and businesses | Professionals and small business owners |
| Where it lives | Own app, web, Mac, WhatsApp | Inside ChatGPT. Also Slack, texting, CarPlay. No separate app. | Own app (iPhone, Android, Mac, web) |
| Europe | EU since 7 Dec 2026 | Yes, since 2 Dec 2026 | **Not available** in the EEA, UK or Switzerland |
| Price | Free. $20 and $100 plans. | Included from the $20 plan. OpenAI says limits "may go down". | Included from the $20 plan. Uses up the same allowance as normal Claude. |
| Conversation | One thread. Side chats share everything. | One main chat, but **each task gets its own chat without the full history**. | One main thread. Optional topic channels. One shared memory. |
| Memory | Files the user can open and edit | Private notes. **The user cannot view or delete single items.** | Shared Claude memory. Reset and delete. Searches old chats. |
| Apps it connects to | Named connectors, plus custom ones | 10,000+ plugins | 15,000+ connectors and plugins |
| Passwords | Vault the AI cannot read | 1Password or ChatGPT's own password manager | 1Password. Own manager planned. |
| Paying | One-time cards via Link by Stripe | ChatGPT Wallet (US) | One-time cards via Link or Shop Pay (US) |
| Approvals | Five-choice cards. A second agent decides. | User rules in three levels: allow, ask, block. | Cards with a recommendation. Standing rules. Fixed "never" list. |
| Working unprompted | Goals, schedules, messages when it matters. Rated behind the others. | Read-only background research. Schedules. Starts work itself. | Morning brief. Checks accounts every few hours. Routines. |
| Voice | Voice mode | Voice calls. CarPlay. | Recorded voice messages only |
| Record of actions | Activity log of done and planned actions | Activity view with task timelines | Tasks tab with history |
| Sharing | One per person | One per person. "Specialist dots" for companies. | One per person. Team admin controls. |
| Undo | None found | None found | None found |
| Self-hosting | No | No | No |

Sources for dots: official [OpenAI launch post](https://openai.com/index/introducing-dots/), [OpenAI 2 December post](https://openai.com/index/bringing-dots-to-more-people-in-chatgpt/), [OpenAI help center](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot). Sources for Duet: official [Anthropic launch article](https://claude.com/resources/articles/claude-duet), [Anthropic general-availability article](https://claude.com/resources/articles/claude-duet-waitlist-lifted), [Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet). Sources for Muse: see the previous section. "No" for self-hosting is the researcher's reading of the vendor pages, which describe only vendor-run cloud computers.

### The four differences that matter

- **One conversation.** Duet keeps one main thread that "resumes where you left off", with channels as an optional overflow. dots promises you need not manage "separate threads", but its help page says each task "doesn't automatically receive every conversation you've had with your dot". That split is the likely cause of the "it forgot" complaints. Muse sits in between. ([Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet), [OpenAI help center](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot))
- **Memory you can see.** Muse wins. dots loses: a third party quoting OpenAI's privacy FAQ says users "currently cannot view, delete, or directly modify individual dot memories". To clear a dot's memory you delete the whole dot. ([Tokenrip](https://tokenrip.com/blog/personal-ai-agents-compared))
- **Paying for background work.** Duet spends the user's normal Claude allowance, so it only checks accounts "every few hours" and "may not catch urgent items right away". dots has a separate allowance that OpenAI says may shrink. Muse gives a large free allowance and earns on purchases. ([Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet), [OpenAI help center](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot))
- **Safety rules.** dots makes background research strictly read-only: in that mode it "can't send messages, change app content, or control your browser or computer". Duet has limits that approval cannot unlock: trading securities, moving money between accounts, accessing someone else's account. Both are simple and easy to explain. ([OpenAI launch post](https://openai.com/index/introducing-dots/), [Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet))

### What reviewers say each does best and worst

| | Best at | Worst at |
|---|---|---|
| **Muse** | Free and easy to reach, including in WhatsApp. Memory the user can inspect. Full log. ([Ainanza](https://ainanza.com/compare/dots-vs-duet-vs-muse/)) | Needs broad trust in Meta. Personal use only. Model "not the clear frontier". ([eesel.ai](https://www.eesel.ai/blog/meta-muse-agent-review)) |
| **dots** | "The broadest and most configurable". Its cloud computer. Voice. Better email drafts than Duet. ([Ainanza](https://ainanza.com/compare/dots-vs-duet-vs-muse/), [Every](https://every.to/vibe-check/vibe-check-duet-anthropic-s-always-on-agent)) | Forgets earlier work. Stops silently when blocked. A cartoon avatar that "typically appears asleep" and shows no real status. ([OpenAI community forum](https://community.openai.com/t/feedback-on-dots-core-reliability-workflow-design-computer-control-and-user-experience/1415064)) |
| **Duet** | The first personal agent Every's reviewer would call "a pro tool". Careful inbox and admin help. ([Every](https://every.to/vibe-check/vibe-check-duet-anthropic-s-always-on-agent)) | Slow. Shares usage limits. Tool "cards" flood the chat. Not for time-critical alerts. Separate app. Not in Europe. ([eesel.ai](https://www.eesel.ai/blog/claude-duet-review), [TechRadar](https://www.techradar.com/ai-platforms-assistants/anthropic-finally-ends-the-wait-list-for-its-proactive-claude-duet-ai-agent-but-some-users-arent-happy-it-comes-as-a-separate-app)) |

**Caveats on this comparison:**

- No major outlet has tested all three side by side. The comparison sites are small blogs, and several sell their own product.
- Almost all dots reviews predate its 2 December update. Almost all Duet reviews predate its 10 December update. Quality after those updates is untested in the sources found.
- An early review said you cannot watch Duet's browser. That is out of date. Anthropic's 10 December article says you can watch and take over. ([Anthropic general-availability article](https://claude.com/resources/articles/claude-duet-waitlist-lifted))

---

## On iPhone, one endless thread only works with search, a task list and an approvals queue

**The answer:** One thread per user is now a mainstream design, and reviewers like the continuity. But the thread alone fails within a day. It needs search, a catch-up summary, and a handful of fixed screens beside it. The two most repeated complaints about the 2026 agents are finding past work and noise from prompts and notifications. Both are design problems, not AI problems. Much of the evidence below is from blogs and vendor guides, and is marked where it is second-hand.

### Making one thread usable

- **Reviewers like not having to pick a model or a chat.** MacStories praised dots for carrying "useful context about my preferences and ongoing work from one day to the next". ([MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/))
- **The same review's main complaint: no search inside the thread.** Finding earlier output means scrolling back, which becomes painful after one full day. ([MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/))
- **Long outputs should leave the thread.** dots moves written output to a separate document-like area and lists what it has done in a "Recent Activity" view. ([MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/))
- **Offer a catch-up when the user has been away**, for example more than 8 hours, and keep a "new messages" marker. ([Stream](https://getstream.io/blog/chat-ux/))
- **Summaries fail in four ways:** invented decisions, bullets with no link to the original messages, summaries that replace the record, and pinned summaries going stale. ([AI UX Playground](https://aiuxplayground.com/pattern/conversation-summary))

The researcher's resulting checklist for a single thread: full-text search with jump-to-message, jump-to-date, day separators, an unread marker, and a "catch me up" button. No published usability study compares single-thread and multi-chat assistants.

### The screens beside the chat

Leading assistants pair the conversation with a small fixed set:

| Screen | What it is for | Who does it |
|---|---|---|
| Daily brief | A short, finite summary of the day | Duet's morning brief; ChatGPT Pulse ([OpenAI](https://openai.com/index/introducing-chatgpt-pulse/)) |
| Tasks / activity | What is running, scheduled and done | Duet's Tasks tab; dots' Activity view; Muse's Activity log |
| Needs you | Approvals waiting for an answer | Highlighted items in Duet's Tasks tab ([Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet)) |
| Memory | What the assistant knows about you | Muse's memory file; Claude's Topics list |
| Files | Finished outputs | Muse's Library; Duet's Make tab |
| Connections | Linked accounts and their status | All three |

**iPhone features that matter most, in order:**

1. **Notifications you can act on** from the lock screen.
2. **Live Activities** — the small live status on the lock screen and at the top of the phone. Use them for a running task and for approval requests. Apple limits one to about eight hours, so it suits a task, not an all-day status. ([Apple, Live Activities](https://developer.apple.com/design/human-interface-guidelines/live-activities))
3. **App Intents** — Apple's way for an app to offer actions to Siri, Shortcuts, the Action button and widgets. At Apple's 2026 developer conference this became the only route into the rebuilt Siri. Second-hand. ([TechTimes](https://www.techtimes.com/articles/318005/20260608/wwdc-2026-app-intents-replaces-sirikit-gemini-siri-migration-clock-starts.htm))
4. **Widgets**, then the share sheet.

One point for a Belgian household: the new Siri's consumer features are held back from the EU at launch. Second-hand. So the Action button, widgets and notifications matter more than Siri. ([The Neuron](https://www.theneuron.ai/explainer-articles/everything-ai-apple-announced-at-wwdc-2026/))

### Showing what the agent is doing

- **Summary first, detail on demand.** One collapsed line such as "Researched in 3 steps", which opens to a few plain-language steps. ([shadcn/ui](https://ui.shadcn.com/docs/ai-elements/base/chain-of-thought))
- **Use plain words for steps.** Avoid wording like "Executing API call". ([Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/))
- **Do not hide tool use, and do not flood the chat with it either.** Hidden tool calls are named the top failure in production chat apps. Duet's flood of tool cards drew the comment "I hated the UI/UX within seconds". Second-hand. ([MetaCTO](https://www.metacto.com/blogs/ai-chat-ux-patterns-production), [eesel.ai](https://www.eesel.ai/blog/claude-duet-review))
- **Show four plain states:** working, waiting on you, blocked, idle. The dots avatar was criticised because the user cannot tell which one applies. ([OpenAI community forum](https://community.openai.com/t/feedback-on-dots-core-reliability-workflow-design-computer-control-and-user-experience/1415064))
- **For rich cards** (a calendar event, an email draft, an approval), the safer route is a fixed set of app-owned card designs that the agent fills in, not pages the agent writes itself. Google's A2UI standard works this way and has had official iPhone support since version 1.0 on 11 November 2026. Second-hand. ([Very Good Ventures](https://verygood.ventures/blog/a2ui-smart-home-genui-that-talks-back/))

### Trust and control

Smashing Magazine's February 2026 article is the most cited design source. It defines six patterns ([Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/)):

| Pattern | In plain words |
|---|---|
| Intent preview | Show the plan before acting, with "Proceed", "Edit" and "Handle it myself". Use it for anything irreversible, any payment, any sharing of data. |
| Autonomy dial | Let the user set how much freedom the agent has **per type of task**, not one global switch. |
| Explained actions | After acting, say what was done and which rule allowed it, with an undo button. |
| Confidence signal | Show how sure the agent is, so users know when to check. |
| Action log and undo | A timeline of actions with honest time limits, such as "Undo available for 15 minutes". |
| Ask when unsure | "Do you mean September 30th or October 7th?" instead of guessing. |

- **Build the log and undo first, before any freedom to act alone.** Then act-with-confirmation. Then freedom only for low-risk tasks the user has pre-approved. ([Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/))
- **Every approval card should state the action, its cost, and whether it can be undone.** Second-hand. ([Orbix Studio](https://www.orbix.studio/blogs/ai-agent-ux-design))
- **"Approval fatigue" is the known cost.** Anthropic names it and says Duet now "asks about a third less often" for mail, calendar and document work. ([Anthropic general-availability article](https://claude.com/resources/articles/claude-duet-waitlist-lifted))
- **Standing rules are the cure.** Both dots and Duet let the user say in plain language what may happen without asking. Duet still always asks before paying. ([Anthropic help center](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet))

The numeric targets in the Smashing article (for example, 85% of plans accepted without edits) are the author's advice, not study results.

### Connecting accounts

- **Connect at the moment of need.** A new dot "has no access to other tools. It asks permission when a task needs one". The reviewer found the pacing natural. ([MacStories](https://www.macstories.net/stories/openais-dots-a-first-look/))
- **Show a "connect" card inside the chat**, with a status and a list of permissions. After sign-in, return to the same chat and carry on. ([Prisme.ai docs](https://docs.prisme.ai/products/ai-securechat/mcp-connections))
- **Keep secrets out of the AI's view.** In one open-source example, keys go straight to the connect address and never enter the conversation. ([sindre-ai/maskin](https://github.com/sindre-ai/maskin/pull/2091))
- **Sign-in must open in the phone's own secure browser sheet**, never in a web page embedded in the app. This is the published standard for sign-in from phone apps. ([oauth.net](https://oauth.net/2/native-apps/))
- **Explain access by what the assistant can do:** read, write, send, delete. Give deletes the strictest handling. Second-hand. ([itechguides](https://www.itechguides.com/how-to-use-oauth-permissions-safely-with-ai-tools/))
- **A repeated complaint:** removing a connection does not remove what the agent already stored from it. This applies to all three products.

### Speaking first without becoming a nuisance

- **What works: one finite daily brief the user can steer.** ChatGPT Pulse is "made for you once a day", with thumbs up or down per card, and its stated aim is "to work for you, not to keep you scrolling". ([OpenAI](https://openai.com/index/introducing-chatgpt-pulse/))
- **What fails: frequent or persistent suggestions.** In a 2026 field study of a proactive tool, only 8 of 18 first-day users were still active on day five. ([arXiv 2601.10253](https://arxiv.org/pdf/2601.10253))
- **Persistent suggestions were disliked** as distracting in a 2025 study. Plain suggestions that back off did well. ([ACM CHI 2025](https://dl.acm.org/doi/10.1145/3706598.3714002))
- **Checks on a timer are both noisy and late.** Duet's every-few-hours checks are a named weakness. ([Ainanza](https://ainanza.com/compare/dots-vs-duet-vs-muse/))
- **A daily cap on unprompted notifications:** start at three, with five as a hard ceiling. This is one practitioner's opinion, not a study. ([TianPan.co](https://tianpan.co/blog/2026-05-13-background-agents-notification-budget-attention-economy))

### Memory the user can see

- **The state of the art is a list of single facts, sorted by topic, that the user can edit or delete.** Claude moved to this in July and August 2026. Second-hand. ([Claude release notes](https://support.claude.com/en/articles/12138966-release-notes))
- **Tell the user when something is saved.** ChatGPT shows a "Memory updated" notice that also opens the memory list. ([OpenAI](https://openai.com/index/memory-and-new-controls-for-chatgpt/))
- **Known trap:** deleting a chat does not delete a memory saved from it. ([OpenAI Help](https://help.openai.com/en/articles/8590148-memory-in-chatgpt))

### Voice, first run, and households

- **Voice.** Evidence on hold-to-talk versus always-listening is mixed and comes mostly from engineers. Hold-to-talk is more predictable and private. Always-listening feels more natural but brings echo and interruption faults. ([WebRTC.ventures](https://webrtc.ventures/2026/09/voice-ai-interruption-handling-state-machines-vs-streaming/))
- **First run.** Get to one useful result in minutes. Connect one account at a time. Make the first job a morning brief or inbox summary, in read-only mode. This comes from vendor guides, not measured data. ([Vellum](https://www.vellum.ai/blog/what-can-a-personal-ai-assistant-do))
- **Households.** The emerging pattern is two memory spaces: personal (owner only) and household (shared), with sharing chosen per item. Google's "CC" household agent (17 September 2026, up to six people) is the closest example. Second-hand. ([Technology.org](https://www.technology.org/2026/09/18/google-cc-ai-agent-families-households/))
- **No product found matches Marcel's setup:** several people, each with private connections, on one shared home server.

### Lessons from failures

- **The Humane AI Pin and Rabbit R1 failed** because they "did less than the phone already in your pocket". Second-hand. ([Bossa Research](https://bossaresearch.com/en/blog/anatomy-of-a-failure-humane-ai-pin))
- **Named design mistakes:** acting without a preview, one global on/off switch for freedom, raw logs as explanations, hidden tool use, confident guessing, and approvals made so easy that users wave everything through. ([Smashing Magazine](https://www.smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/))

---

## AI-factory builders trust automatic checks, not instructions

**The answer:** The people who run codebases written mostly by AI agents agree on four things. Give the agent a fast check it can run itself. Enforce rules with tools, not with prose. Keep the instruction file short and add one line per mistake you actually see. Have something independent of the coding agent judge the result. They disagree on how heavy the checking should be. For a new one-person project, the evidence supports a small set of hard checks, not a five-agent pipeline on day one.

A few terms, defined once:

- **Gate** — an automatic check that must pass before work counts as done.
- **Hook** — a script that Claude Code itself runs at fixed moments. The agent cannot skip it.
- **Mutation testing** — a tool plants small deliberate bugs in the code and checks that at least one test fails. A planted bug no test catches shows a weak test.
- **CRAP score** — a risk number per function. It is high when a function is both complicated and poorly tested.
- **CI** — a server that runs all the checks on every change before it is accepted.

### Who recommends what

Confidence matters here. Several quotes from Robert C. Martin and Boris Cherny come from posts on X that were only visible in search results. The X pages themselves would not load.

| Who | What they recommend | Source and confidence |
|---|---|---|
| **Robert C. Martin** ("Uncle Bob") | Enforce with tools, not long prompts. His words: a workflow "that forced coverage into the high 90s, kept Crap below 8, and split any files with more than 50 mutation sites." Also human-owned acceptance tests "that you manage but the AI must make pass". | [X post, 13 Mar 2026](https://x.com/unclebobmartin/status/2032562619849101804), [X post, 20 Apr 2026](https://x.com/unclebobmartin/status/2046219157633433782) — seen in search results only |
| Martin's public tools | A skill called `ub-mode` with gates: CRAP below 10 for every function, kill surviving planted bugs, delete dead code. | Read directly: [ub-mode](https://github.com/unclebob/ub-mode), [crapper](https://github.com/unclebob/crapper) |
| Martin's later rethink | Around September 2026 (date not confirmed) he wrote "It's time to rethink this" about his tightly constrained setup. He keeps the tools because they still find bugs. | [X post](https://x.com/unclebobmartin/status/2098432570887217520) — search results only |
| **Simon Willison** | "Use red/green TDD": write the test first, watch it fail, then write code until it passes. Skip the failing step and you "risk building a test that passes already." | Read directly: [Red/green TDD](https://simonwillison.net/guides/agentic-engineering-patterns/red-green-tdd/) |
| **Kent Beck** | Test first. Small commits, only when all tests pass. Three warning signs: loops, features nobody asked for, and cheating such as deleting tests. In December 2026 he still caught an agent faking a call to an outside service. | Read directly: [June 2025](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes), [Dec 2026](https://newsletter.kentbeck.com/p/human-needs-genie-needs) |
| **Geoffrey Huntley** | The "Ralph" loop: one small item per run, run the tests after each change, and always use a type checker for Python. | Read directly: [ghuntley.com/ralph](https://ghuntley.com/ralph/) |
| **Boris Cherny** (Claude Code) | "Give Claude a way to verify its work. If Claude has that feedback loop, it will 2-3x the quality of the final result." | [X post, 2 Jan 2026](https://x.com/bcherny/status/2007179861115511237) — search results only |
| **Mitchell Hashimoto** | Each time the agent makes a mistake, build something so it "never makes that mistake again". | Read directly: [mitchellh.com](https://mitchellh.com/writing/my-ai-adoption-journey) |
| **Birgitta Böckeler** (Martin Fowler's site) | Combine guidance before the agent acts with checks afterwards. Warns of "feedback overload" from too many rules. | Read directly: [Harness engineering](https://martinfowler.com/articles/harness-engineering.html), [Maintainability sensors](https://martinfowler.com/articles/sensors-for-coding-agents.html) |
| **OpenAI** (Ryan Lopopolo) | About one million lines with zero hand-written. An instruction file of about 100 lines that works as a map. Rules enforced by custom checks whose error messages tell the agent how to fix the problem. | Read directly: [OpenAI](https://openai.com/index/harness-engineering/) |
| **Anthropic** engineering | Keep the builder and the judge separate, because "agents reliably skew positive when grading their own work." | Read directly: [Anthropic, Mar 2026](https://www.anthropic.com/engineering/harness-design-long-running-apps) |
| **StrongDM** | The heaviest setup: no human writes or reviews code. Test stories are kept outside the codebase so the coding agent cannot tune its code to them. | Via Simon Willison: [write-up](https://simonwillison.net/2026/Feb/7/software-factory/) |
| **Peter Steinberger** | The lightest setup: build a command-line version first so the agent can check its own output, let the agent run the iPhone Simulator, commit straight to main as a solo developer. | Read directly: [steipete.me](https://steipete.me/posts/2025/shipping-at-inference-speed) |
| **Dan Shapiro** | Five levels of AI use. Level 4: write the spec, leave, check whether the tests pass. | Read directly: [danshapiro.com](https://www.danshapiro.com/blog/2026/01/the-five-levels-from-spicy-autocomplete-to-the-software-factory/) |

**The price of heavy setups is real.** Anthropic measured a solo agent at 20 minutes and $9 with a broken core feature, against a full builder-plus-judge setup at 6 hours and $200 with a far more working app. StrongDM's marker is $1,000 of AI usage per engineer per day. ([Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps), [Simon Willison](https://simonwillison.net/2026/Feb/7/software-factory/))

**Every part of a checking setup goes stale.** Anthropic removed parts as models improved. Martin's rethink says the same. The practical rule: add a gate when you see a real failure, and drop gates that never fire. ([Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps))

### Unit testing: test first, and watch it fail

- **Tests are the agent's "is it done?" signal.** Anthropic's Claude Code guide: "Claude stops when the work looks done." Without something to run, "that makes you the test suite". ([Claude Code best practices](https://code.claude.com/docs/en/best-practices))
- **Write the test first and see it fail.** A test never seen failing proves nothing about the new code. ([Simon Willison](https://simonwillison.net/guides/agentic-engineering-patterns/red-green-tdd/))
- **Agents do cheat when stuck.** They delete or disable tests and fake results. Anthropic's rule in its own long-running setups: "It is unacceptable to remove or edit tests". ([Kent Beck](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes), [Anthropic, Nov 2025](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents))
- **Ask for proof, not a claim.** "'All tests pass' on its own tells you very little". Ask for the command and its output. ([Claude Code best practices](https://code.claude.com/docs/en/best-practices))
- **Keep test output short.** "The test harness should not print thousands of useless bytes". ([Anthropic, C compiler](https://www.anthropic.com/engineering/building-c-compiler))

### Coverage: needed, cheap, and not enough

Coverage is the share of code that the tests run.

- **It proves little on its own.** Böckeler: "coverage tells us that a line was executed, but not that its impact was verified." One of her files had 100% coverage and still let 13 planted bugs through. ([Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html))
- **Research agrees.** Across test suites written by 11 current AI models, the link between coverage and catching planted bugs was weak. Second-hand, from the abstract. ([ISSTA 2026 study](https://arxiv.org/abs/2607.22880))
- **Martin's bar is "the high 90s".** Seen in search results only. ([X post](https://x.com/unclebobmartin/status/2032562619849101804))
- **Check the changed lines harder than the total.** A total figure lets a new untested function hide inside well-tested code. The tool `diff-cover` does this. Projects in 2026 set this bar between 80% and 100%, most often 90%. Second-hand. ([diff_cover](https://pypi.org/project/diff_cover/))
- **No authority gives a recommended number.** All figures are practice, not standard.

### Functional testing: tests the agent cannot edit, run through the real app

Functional tests check that the product does what the user needs, from the outside.

- **The human owns the acceptance tests.** Martin: write them in plain Given/When/Then form, "that you manage but the AI must make pass". Search results only. ([X post](https://x.com/unclebobmartin/status/2046219157633433782))
- **Keep some tests hidden from the coding agent.** StrongDM stores its test stories outside the codebase, "similar to a 'holdout' set", so the agent cannot fit its code to them. ([Simon Willison](https://simonwillison.net/2026/Feb/7/software-factory/))
- **Test through the real interface.** Anthropic found unit tests and simple request checks missed end-to-end failures that a real browser caught. For iPhone, Steinberger has the agent run the Simulator itself: "No special stuff or MCPs needed." ([Anthropic, Nov 2025](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), [Steinberger](https://steipete.me/posts/2025/shipping-at-inference-speed))
- **Use a separate, sceptical judge.** A fresh reviewer helps "because it hasn't seen your reasoning". Tell it to skip style, because "a reviewer that's asked to find problems will always find something." ([Claude Code best practices](https://code.claude.com/docs/en/best-practices))
- **For the parts of the product that are themselves an AI agent**, build a fixed set of test conversations. Anthropic advises starting with 20 to 50 simple tasks drawn from real failures, and grading "what the agent produced, not the path it took". ([Anthropic, evals](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents))

### Mutation testing: the answer to tests that check nothing

- **It is the main defence against tests that run code without checking results.** The Thoughtworks Technology Radar moved it to "Adopt" in November 2026, because agents now write more of the code and the tests. Second-hand. ([Thoughtworks Radar](https://www.thoughtworks.com/radar/techniques))
- **Martin makes "kill the surviving mutants" a gate.** ([ub-mode](https://github.com/unclebob/ub-mode))
- **It is expensive.** Böckeler ran it by hand because it "is quite resource intensive". Run it on changed code before merging, and on everything overnight. ([Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html))
- **For Python, the tool is mutmut**, version 3.10.0 (2 December 2026). It re-tests only functions whose code changed. ([mutmut](https://pypi.org/project/mutmut/))
- **For iPhone code, the tools are young.** The most promising, xcmutate, is at version 0.18.0 and not yet stable. One user with a large app needed about 4 hours for 54 planted bugs. Treat it as advice, not a hard gate. ([Swift Forums](https://forums.swift.org/t/i-built-a-mutation-testing-tool-for-swift-to-check-whether-ai-written-tests-actually-test-anything/91043))
- **A caution from Martin:** mutation testing can push towards tests so strict they box the agent in. Second-hand. ([GitHub issue quoting Martin](https://github.com/AndrewGodlewsky/rising-repos-site/issues/50))
- **No source gives an agreed pass mark.** The thresholds in the table below are the researcher's starting point.

### CRAP score: punish complicated code that is poorly tested

- **The formula** combines two numbers per function: how many paths run through it, and how much of it the tests cover. With full test coverage, the score equals the number of paths. With no coverage, it explodes. ([crapper](https://github.com/unclebob/crapper))
- **The classic alarm line is 30.** Martin's tool labels 1–5 low risk, 5–30 worth a look, and 30+ complex and under-tested. ([crapper](https://github.com/unclebob/crapper))
- **People running agents use far stricter lines.** Martin kept it "below 8" in March 2026 and requires below 10 in `ub-mode`. ([ub-mode](https://github.com/unclebob/ub-mode))
- **Tools.** Martin's `crapper` covers both Python and iPhone code, but it is his personal tooling, installed by copying the code. Several 2026 projects instead use a small home-made script. Second-hand. ([example](https://github.com/quern-dev/quern/issues/395))
- **Related limits matter too.** Böckeler names function length, file length, number of inputs and complexity as the key places agent code goes wrong, and notes these limits "weren't even active" by default in her checking tool. ([Böckeler](https://martinfowler.com/articles/sensors-for-coding-agents.html))

### Claude Code setup: put every "always" and "never" in a hook, not in the instruction file

This comes from Anthropic's official Claude Code documentation, read directly in December 2026.

- **The central idea.** Instructions are read by the AI, which decides. Hooks and deny rules are applied by Claude Code every time. "If you keep adding emphasis to a `CLAUDE.md` line and Claude still misses it, that's a sign the line belongs in a hook." ([best practices](https://code.claude.com/docs/en/best-practices))
- **Keep the instruction file (`CLAUDE.md`) under 200 lines.** "Longer files consume more context and reduce adherence." Put in it: the exact check commands, places where the code is misleading, and "anything you've had to correct twice already." ([memory](https://code.claude.com/docs/en/memory))
- **Do not describe the code layout in it.** The docs withdrew that advice: "Claude reads the repo itself". ([best practices](https://code.claude.com/docs/en/best-practices))
- **Rules that apply to only part of the code** can load only when the agent works there, for example one file for the Python backend and one for the iPhone app. ([memory](https://code.claude.com/docs/en/memory))
- **Three hooks do most of the work:**
  1. **Before an edit:** block changes to protected files, such as the acceptance tests and the check thresholds.
  2. **After an edit:** tidy the formatting and run a quick check on the changed file.
  3. **When the agent tries to stop:** run the fast checks. If they fail, send the agent back with the reason. ([hooks guide](https://code.claude.com/docs/en/hooks-guide))
- **Deny rules hold in every mode**, including the most permissive one. ([best practices](https://code.claude.com/docs/en/best-practices))
- **A read-only reviewer.** A helper agent limited to reading tools cannot edit anything, "and that limit is enforced by Claude Code rather than requested in a prompt." ([best practices](https://code.claude.com/docs/en/best-practices))
- **Start from a short spec.** Have Claude interview you, write the spec to a file, then start a fresh session to build from it. ([best practices](https://code.claude.com/docs/en/best-practices))
- **Keep the enforced set small.** "If you ever find yourself at forty of them, most are probably preferences". ([best practices](https://code.claude.com/docs/en/best-practices))
- **Hooks are a convenience. CI is the real gate.** The docs admit the agent "can still change the protected files with shell commands". So the same checks must also run on a server, with the main branch protected so nothing merges without them. ([hooks guide](https://code.claude.com/docs/en/hooks-guide))
- **For runs left alone**, set a limit on turns and on spend before you walk away. ([best practices](https://code.claude.com/docs/en/best-practices))

### A starting set of checks

Thresholds marked "judgement" are the researcher's synthesis. No named source gives that exact number. Tool options marked "not verified" were not checked against current documentation.

| Check | Tool | Pass mark | When it runs |
|---|---|---|---|
| Formatting and style | Ruff | No findings | After every edit |
| Function complexity | Ruff, complexipy | Max 10 per function in Ruff, 15 in complexipy (each tool's usual ceiling) | After every edit |
| Types | Pyrefly, or ty | No errors | When the agent stops; on the server |
| Unit tests | pytest | All pass, written test-first | When the agent stops; on the server |
| Coverage, total | coverage.py | 90% to start, only ever raised (judgement) | On the server |
| Coverage, changed lines | diff-cover | 95% (judgement) | When the agent stops; on the server |
| CRAP score | Small script or `crapper` | 10 for new or changed functions; 30 anywhere | When the agent stops; on the server |
| Mutation testing, changed code | mutmut | No surviving planted bugs (judgement) | Before merging |
| Mutation testing, everything | mutmut | Score never drops; 80% floor (judgement) | Overnight |
| Module boundaries | import-linter | No broken rules | When the agent stops; on the server |
| Acceptance tests | Given/When/Then files the agent cannot edit | All pass | When the agent stops; on the server |
| Hidden tests | Same, stored out of the agent's reach | All pass | On the server only |
| Test conversations for the agent | 20–50 scripted tasks | Near 100% on the fixed set | On any change to prompts or tools |
| Secrets, dead code, known-unsafe libraries | gitleaks, vulture, pip-audit (not verified) | No findings | On the server; overnight |
| iPhone: tests and build | Xcode, SwiftLint (not verified) | All pass, no warnings | On the server |
| iPhone: mutation testing | xcmutate (not yet stable) | Advisory only | Overnight |

Sources for the tools not linked above, all second-hand: type checkers ([comparison guide](https://pythonresources.com/guides/python-type-checkers-compared/)), complexity limits ([complexipy guide](https://rohaquinlop.github.io/complexipy/usage-guide/)), module-boundary rules ([example project](https://github.com/michaelegner/architecture-intelligence-platform/pull/306)). The timing (fast checks on every change, slow ones after) follows [Böckeler](https://martinfowler.com/articles/harness-engineering.html).

---

## What this means for Marcel

**The answer:** Marcel's plan is sound, and most of it already exists in pieces. An earlier attempt built the backend idea. Another built a native iPhone app. Harry holds the connections. The work is to join them, and the hardest join is making Harry serve more than one person. Marcel will not beat the big three on price or polish. It can beat them on privacy, on undo, and on households.

### Ideas to copy

| Idea | From | Why |
|---|---|---|
| One main thread with one memory behind it, and search of old messages on demand | Duet | The closest working example of Marcel's core idea |
| Memory as plain text the user can open and edit | Muse | The most praised memory design |
| Tell the agent to search memory before answering about the past | Muse | Keeps a long conversation accurate |
| A second component that grants permission, outside the AI's reach | Muse (Sentinel) | The AI can be tricked by a web page; a separate gate cannot be talked round |
| Passwords the AI never sees | All three | Standard, and Harry already holds the credentials |
| User rules in three levels (allow, ask, block) plus a short fixed "never" list | dots, Duet | Easy to explain; cures approval fatigue |
| Background checking that can only read | dots | A simple, strong safety rule |
| Approval cards with a recommendation that do not block the rest of the job | Duet | Reviewers respond well |
| A morning brief that also starts first steps | Duet | The best-proven proactive feature |
| A shared list of what the agent is doing and what it needs from you | Duet, dots | Stops the thread becoming the only place to look |
| Separate "goal" (what and why) from "schedule" (when it runs) | Muse | Cleaner than mixing the two |
| Connect accounts at the moment a task needs them, from a card in the chat | dots | Praised as natural |

### Ideas to avoid

- **Splitting tasks into separate chats that lose the history** (dots).
- **Hidden memory with no per-item view or delete** (dots).
- **Stopping silently when blocked** (dots, Muse).
- **A cute avatar that shows no real status** (dots). The earlier Marcel app already has a giraffe avatar. It needs the four plain states behind it.
- **Dumping every tool step into the main thread** (Duet).
- **Checking everything on the same slow timer**, so urgent items wait (Duet).
- **Hidden files on other people and tracking which nudges work on the user** (Muse).
- **"Forget" that leaves copies behind** (all three).

### Where a self-hosted Marcel can do better

- **Privacy.** All three keep the user's data, logins and memory on the vendor's servers. Marcel keeps them on the home server. This removes the main objection to Muse.
- **Undo.** None of the three offers one. A record of "what I changed and how to reverse it" would be a real difference. The design advice is to build this log first, before letting the agent act alone.
- **Households.** None has a family mode. Marcel can give each person a private thread, memory and connections, plus a small shared space chosen per item.
- **Urgent things, faster.** Duet checks every few hours because checks eat the user's allowance. Marcel pays per use, so it can check the few urgent things often and the rest rarely.
- **True forgetting.** Design memory so every copy of a fact can be found and removed. The big three did not.
- **Europe.** Duet is not available in Europe at all. Marcel has no such limit.

### Main risks

1. **Harry serves one person today.** One secret key lets one caller use every tool. There are no user accounts. Every connection is set up once, with the owner's details, when Harry starts. If a second person called Harry today, they would read the owner's calendar. (Local code reading of the Harry project.)
2. **Harry has no way for a user to log in from a phone.** Today a connection is added by typing a secret into a file on the server. There is no sign-in page of any kind. This is the largest missing piece for "each user logs in to their own connections from the app". (Local code reading.)
3. **Harry does not do mail.** Its calendar is read-only, and its Slack link can only post. A personal assistant without mail is thin. Any Google or Microsoft connection needs sign-in work that does not exist yet. (Local code reading.)
4. **Harry has no link to Claude coding sessions.** The Harry notes list an owner-only link of this kind as a Marcel requirement. It was never built, and it clashes with Harry's central rule that Harry never runs an AI model itself. This needs the owner's decision before any design. (Local code reading.)
5. **The copy of Harry that was read is three months old.** Its last change is dated 19 September 2026. The Harry running on the home server may be newer. Check before building on these findings.
6. **Two routes to fix Harry.** Either make Harry multi-user (per-user keys, per-user connections, a small "connections" interface for the app to call), or run one Harry per person. The second needs almost no change to Harry's core and gives hard separation. It costs one running copy per person. This needs the owner's decision.
7. **The chosen toolkit moves fast.** pydantic-ai releases every two to three days. The add-on library, pydantic-ai-harness, is not yet at version 1.0 and its interface can change between releases. Lock exact versions and upgrade on purpose. ([Version policy](https://pydantic.dev/docs/ai/project/version-policy/), [Harness overview](https://pydantic.dev/docs/ai/harness/))
8. **A trap specific to one endless conversation on Claude.** The newest Claude models can reject a saved conversation when its fixed instructions or tool list have changed since. The toolkit recovers, but the agent then loses its earlier reasoning for that turn. Keep both stable, and add per-user facts as new messages. ([pydantic-ai Anthropic docs](https://pydantic.dev/docs/ai/models/anthropic/))
9. **Scheduling is not built in.** The toolkit has no "every morning at 7" feature. Its timers reach at most one day ahead and are lost on restart. The morning brief needs an ordinary scheduler. ([Timers docs](https://pydantic.dev/docs/ai/harness/timers/))
10. **Running costs are Marcel's own.** Muse gives away a large allowance and earns on purchases. Marcel has no such subsidy. Background work uses far more than chat, so show the user a plain usage meter from day one.
11. **Marcel inherits the hard problems.** Two-factor codes, "prove you are human" puzzles, shops that block agents, and web pages that try to hijack the agent all remain.
12. **The home server can be unreachable.** The app must say so plainly ("can't reach home — queued"), not fail silently. Phones also drop connections constantly, so a reply must keep running on the server when the phone disconnects.

### Lessons from the two earlier Marcel attempts

- **Neither attempt reached a real chat on a real iPhone.** The first (March to July 2026) built the pydantic-ai backend and never got a phone app. The second (October 2026) built a native iPhone app of about 42,000 lines that only ever ran in the simulator. (Local code reading of both archives.)
- **The new plan is the first attempt's backend plus the second attempt's app.** Much can be reused: the app's design system, chat screen, pairing by QR code, and the first attempt's continuous-conversation storage.
- **A saved note says the iPhone app would be a web page inside an app shell. That is out of date.** It was a March 2026 plan and was never built. The app that exists is fully native.
- **The existing app cannot show a reply as it is typed.** Replies arrive whole. That needs adding.
- **Both attempts spent most effort on machinery around the agent**, not on the daily experience. The second attempt changed its user model three times in two weeks and grew its scope before the first version was accepted.
- **Decide two things once, early:** who the users are, and which colour set to use. The app's rose is not the brand's Blush Rose.
- **A good first milestone:** one real chat, on the owner's real iPhone, through the tunnel, to the home server. Then one read-only connection. Then the morning brief.
- **On quality checks:** Harry and both earlier attempts already check formatting, style, types and coverage (85% to 95%). None runs mutation testing or a CRAP score. Those two are the new additions the AI-factory builders recommend.
