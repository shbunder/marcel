# marcel-conn: the documentation

marcel-conn is Marcel's connection service: it holds every connection and every sign-in, and
does what the agent decides. It arrived as a separate project called **Harry** (ADR-011).
These pages came with it and still call it that. Read "Harry" as "marcel-conn".

- The code is in `src/conn/`. A `make` command on these pages is run there.
- Its settings still start with `HARRY_`, and its capabilities live in `src/conn/.harry/`.
- **Which port.** These pages say `localhost:7430`, which is right when you start it on your
  own machine with `make run`. Started with Docker it is published on the server at
  `localhost:7432` instead (see [operating.md](operating.md)); on the owner's server 7430 is
  still the older Harry.
- A page that cites a rule file or a decision by an id such as `ADR-260912-…` means Harry's
  own repository, where this code came from: <https://github.com/shbunder/harry>.

| Page | What it covers |
|---|---|
| [operating.md](operating.md) | Running it on the home server, and renewing the credentials that expire |
| [mcp.md](mcp.md) | Registering Harry with Claude, what gets published, why most tools are not in the list, and what a caller gets when something fails |
| [morning-page.md](morning-page.md) | What the paper looks like, the two calls that build it, what a reader sets, and what it does when a source is gone |
| [sources.md](sources.md) | Where the morning page gets its facts, what every source promises, and what the page loses without each one |
| [jobs.md](jobs.md) | What Harry runs on its own clock, what it only watches somebody else's clock for, and what the watchdog can and cannot notice |
| [alerting.md](alerting.md) | Setting up Slack, what a message looks like, why the same fault does not tell you twice, and the two holes it cannot close |
| [capabilities.md](capabilities.md) | How Harry finds what it can do, what a capability writes, and what `/health` says when one is skipped |

A module gets its own page here when it lands, saying: what it does, what it needs in
`.env`, how to get those values, what it does when its source is unavailable, and what it
puts in Slack when that happens.
