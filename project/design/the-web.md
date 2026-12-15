# The web: search, read, and act

Owner, 2026-12-14:
1. Marcel searches the web, like Claude Code can.
2. Marcel acts on the web, for example ordering things ("the killer Muse feature").
3. Passwords are filled in by plain code, so the AI never sees them.
4. With [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/) in
   mind: a few tools that work well together, not hundreds of small ones.

## What the harness article asks of tools

- "Give Claude general tools with simple interfaces." "Avoid overlapping, single-purpose tools."
- "As Claude gets more capable, a narrow tool can become a ceiling because its author decides
  in advance what it can do."
- "Keep narrow tools that enforce a boundary or that testing shows are useful."
- A single agent that manages its own context often did better than a fixed team of helper
  agents, and making it hand work to helpers raised cost by about 55% with no gain.

**For the web this means three tools, each broad, each a real boundary:**

| Tool | What it does | Why it is its own tool |
|---|---|---|
| `web_search` | Search the web; answers come with their sources | Runs at Anthropic: nothing on the home server is reached |
| `web_fetch` | Read one page or PDF as text | Same |
| `browse` | Give a goal ("put two packs of these nappies in the basket at bol.com") to a browser; it clicks, types and reads, and reports back | The only one that can act, sign in or spend. It runs in the family's connection service, away from Marcel's files |

Not 18 small browser tools (navigate, click, type, scroll...). The model library offers those
too (`PlaywrightBrowser`), but they are the kind of narrow tools the article warns about, and
each one stays in every message.

## 1. Search and read: the model's own web tools

Claude has web search and web fetch built in: Anthropic runs them, and the answer comes back with
the sources it used. The model library switches them on with `WebSearch()` and `WebFetch()`.

- **Safe for the home network.** The page is fetched by Anthropic, not by the home server, so
  a page cannot reach the router or the storage box (the worry in
  `research/sandbox-files-connectors-research.md`).
- **Cost:** $10 per 1,000 searches, plus the text of the results as normal input. A family
  asking a few questions a day stays below a dollar a month on searches.
- **Prompt cache:** both are fixed tools, declared once like the others, so the cache holds.
- **Limits:** search can be told the member's country (`user_location`) for local answers, and
  blocked or allowed sites can be set by the owner.

**Not as small as it looks** (review, 2026-12-15). Anthropic's own page on web fetch: "Enabling the
web fetch tool in environments where Claude processes untrusted input alongside sensitive data
poses data exfiltration risks." Marcel is such a place: memory, the phone's calendar and location,
mail. So WEB-1 comes with:
- **Which links may be fetched.** By default a link becomes fetchable when it appears in a tool's
  answer, so a link in a mail could be opened. Allow only links the member typed and links from
  earlier searches (`url_sources`); "read the link in that mail" then needs the member to paste it.
- **Limits.** A cap on fetches and searches per message (`max_uses`) and on the size of a page
  (`max_content_tokens`): a long PDF would otherwise be about 125,000 tokens in the endless
  conversation.
- **Code at Anthropic.** Newer fetch versions run code at Anthropic to filter pages. Check which
  version the pinned library sends, and choose on purpose.
- **Spending.** Searches cost $10 per 1,000 and are counted apart from tokens. The daily limit must
  count them.
- **A switch per member**, set by a parent for a child (ADR-014).
- **After reading the web.** The library's injection check sees only local tool results, not
  native search or fetch. Decide what a turn that read a page may still do without asking (write
  memory, ask the phone where it is, read the calendar). This is the structural half of SAFE-1,
  and it comes first.

**Recommendation (WEB-1):** after the SAFE-1 decision above, switch both on with these settings.

## 2. Acting on the web: one browser, in the family's connection service

**Where it runs.** A browser that signs in to the member's shops is a connection, so it lives in
the family's own connection service (built with the kit, like the new Harry), not in
marcel-agent. That keeps the rule "the agent knows no connection", and keeps the browser away
from Marcel's files and memory. In its own container: no home-network addresses, downloads in
their own folder (Muse was broken into through its browser; Anthropic's advice is a dedicated
container with no access to internal networks).

**How it works.** The model library's `BrowserUse` gives exactly one tool, `browse_web(goal)`:
a browser agent with its own loop (it reads the page, clicks, recovers from mistakes) that
returns what it found or did. Marcel hands it a goal and gets an answer, without every click
filling Marcel's own conversation.

**Recommendation:** two steps.
- **WEB-2** `browse` without signing in: compare prices, check opening hours on a site that
  needs clicking, fill in a public form. Asks first before submitting anything.
- **WEB-3** `browse` signed in and buying (below).

## 3. Passwords: filled in by code, never seen by the AI

The member's sign-ins are already kept by the family's service, encrypted, per member, never
given to the AI (KIT-4). The browser uses them the way a password manager does:

1. The member adds a site in the app: the site's address, user name and password. They go
   straight to the family's service, past the AI (as KIT-4 already does for other sign-ins).
2. When the browser reaches a sign-in page **on that exact site**, plain code finds the sign-in
   fields (a password field, a field marked for the user name or e-mail) and types the values in.
   The AI only asked "sign in"; it sees neither the password nor the typed text.
3. The values are tied to their site. A page on another site, or a look-alike address, gets
   nothing, however it asks. This is the defence against a page that tries to trick the browser
   into typing a password somewhere else.
4. Anything that comes back from the page is scrubbed of the values before the AI sees it.
5. Two-step codes (a text message, an app): the browser stops and the member is asked on the
   phone, or takes over the browser for that one step.

`BrowserUse` has this built in (`sensitive_data`, tied to a site, the AI writes only a
placeholder name). The heuristic fill in point 2 is ours on top: the AI then does not even
choose where the password goes.

Payment cards are **not** stored. Paying is the member's own step (below).

## 4. Buying: the member presses "pay"

Ordering is the most dangerous thing Marcel will do: a hostile page or mail can tell an AI to
buy something (no browser agent is immune; Anthropic's best published figure is about 1 attack
in 100 succeeding). So:

- The browser fills the basket and goes as far as the last page before paying.
- The phone shows, from the shop's page itself and not from the AI's words: what is in the
  basket, the total, the delivery address. The member taps **Order** or **Cancel** (the ask-first
  rule, ADR-009).
- Only then does the browser press the shop's final button. Where the shop pays with a stored
  method (bol.com, Amazon), that is the end. Where a card is needed, the member pays on the
  phone themselves (Apple Pay or the shop's page opened on the phone).
- A limit per order and per month set by a parent, like the token budget.
- Every order is listed in the conversation with its total and the shop's order number.

## What else this asks of Marcel's tools

The same article applies to the tools Marcel has today: eight file tools (read, write, edit,
list, search, find, make a folder, file info) where one shell in a sandbox would do, as Claude
Code shows. That waits for the sandbox (Marcel runs no programs on the server today). Noted as
TOOLS-1, not part of the web work.

## Order

1. WEB-1 search and read: useful every day, after SAFE-1's decision on what a turn that read the
   web may do without asking.
2. WEB-2 a browser that does not sign in, in the family's service.
3. WEB-3 signing in by code, and buying with the member's tap on the phone. Needs an ADR: the
   earlier research advised against a browser with the member's logins, and this changes that
   with the safeguards above.
