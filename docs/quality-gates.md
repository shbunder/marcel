# Quality gates

Almost all code in this repository is written by AI coding agents (Claude Code). The owner
does not read every line. What makes that safe is a small set of automatic checks that decide
whether work is done. Why this set was chosen is in
[ADR-008](../project/decisions/ADR-008-quality-gates.md).

## The six gates

| Gate | Plain meaning | Bar | Run it |
|---|---|---|---|
| **Lint and format** (Ruff) | Tidy code, no likely bugs, no function too tangled | No findings. Complexity per function at most 10 | `make check` |
| **Types** (Pyrefly) | Every value is used as the kind of thing it is | No errors | `make check` |
| **Tests with coverage** (pytest) | The tests pass, and they run nearly every line and every branch | All pass. At least 95% | `make check` |
| **CRAP score** | No function is both complicated and poorly tested | At most 10 per function | `make check` |
| **Layering rules** (import-linter) | The parts only know what they are allowed to know | No rule broken | `make check` |
| **Mutation testing** (mutmut) | Small bugs are planted in the code; the tests must notice every one | Every planted bug caught, or exempt with a written reason | `make check-all` |

These six are marcel-agent's. `make check-agent` runs the fast five in about 20 seconds;
`make check-all` adds mutation testing and takes about three minutes more.

### The connection kit has the same six gates

`src/kit` (the kit a family builds its connection service with) is held to the same bar as
marcel-agent: lint and format, types, tests with at least 95% branch coverage, the CRAP score,
four layering rules, and mutation testing with every planted bug caught or exempt with a
reason. It runs marcel-agent's CRAP and mutation-gate scripts from `src/agent/factory`.
`make check-kit` runs the fast five in seconds; `make -C src/kit check-all` adds mutation
testing.

### marcel-conn comes in at its own bar

The connection service arrived as a separate project with lighter gates
([ADR-011](../project/decisions/ADR-011-two-services-agent-and-conn.md)). `make check-conn`
runs them, in about 8 minutes on a laptop (most of it is drawing test pages while coverage is measured):

| Gate | Bar |
|---|---|
| **Lint and format** (Ruff) | No findings. Complexity per function at most 12 |
| **Types** (Pyright) | No errors |
| **Two guards on the capabilities** | Every capability folder is well formed, and every committed settings template matches its declaration |
| **Tests with coverage** (pytest) | All pass. At least 85%, measured over its core (`marcel_conn/`) and `scripts/` only |

The connections themselves, in `src/conn/.harry/`, are **not** in that coverage number,
although that is where everything touches the outside world: their tests run a copy of each
folder, which the measurement does not follow. They are tested, about 700 tests' worth, but
no number says how fully.

No CRAP score, layering rules or mutation testing there yet. The bar is raised story by
story. `make check` runs both services' fast gates.

### Why coverage is not enough

Coverage says a line was *run* by a test. It does not say a test would *fail* if the line were
wrong. On this repository's first day the tests had 100% coverage, and mutation testing still
found 50 planted bugs that no test noticed. Three of them: the daily spending limit could be
removed, the conversation store could be replaced with nothing, and prompt caching could be
switched off. Mutation testing is the gate that catches tests that only look like tests.

### CRAP score

`CRAP = complexity² × (1 − coverage)³ + complexity`

With full coverage a function's score is simply its complexity. With no coverage a function
of complexity 5 already scores 30. A limit of 10 means: nothing more tangled than 10, and
anything near 10 must be fully tested. The script is `src/agent/factory/crap.py`.

### The layering rules

Checked on every `make check`, defined in `src/agent/pyproject.toml`:

1. marcel-agent is built in layers: start-up, then the app's door, then the wiring to the
   gateway, then the agent, then the basics. A lower layer never imports a higher one.
2. The agent module knows nothing about the gateway or the web endpoint.
3. No library for an outside service (Google, Microsoft, Slack, mail, calendar) and no way to
   start programs is imported anywhere in Marcel. Those belong behind the gateway.

## When a gate fails

| Gate | What to do |
|---|---|
| Lint | `make fmt` fixes most of it. Fix the rest by hand; do not add an exception. |
| Types | Fix the code. If the library's own types are wrong, add `# pyrefly: ignore[...]` with the reason on the same line. |
| Tests | Fix the code, unless the test is wrong, in which case say so and fix the test on its own. |
| Coverage or CRAP | Add tests for the untested paths, or split the function. |
| Layering | Move the code to the layer it belongs in. |
| Mutation | `cd src/agent && uv run mutmut results` lists what got through; `uv run mutmut show <name>` shows the planted bug. Write the test that catches it. |

Now and then the mutation tool marks a planted bug as "suspicious". That means its own helper
process failed, not that a test missed the bug. `make mutation` runs those once more, on their
own, and says so. One that is suspicious twice still fails the gate.

Exempting a line from mutation testing (`# pragma: no mutate`) needs a reason on the line
above and a story on the board that will remove it. Two lines are exempt today, both waiting
for story CONN-1.

## The three kinds of test

- **Acceptance tests** (`tests/acceptance/`): what Marcel must do, seen from the phone, in
  plain sentences. They go through the same endpoint the app uses. They belong to the owner;
  coding agents cannot edit them.
- **Unit tests** (`tests/unit/`): everything else, including the quality tools themselves.
- **Real-model checks**: not there yet (story EVAL-1). All tests today use a scripted
  stand-in model, so they are free and give the same answer every time. `tests/conftest.py`
  turns any call to a real model into an error.

## How Claude Code is held to the gates

Rules written in an instruction file get ignored on a long day. So the rules that matter are
enforced by hooks, small scripts Claude Code runs automatically, in `.claude/hooks/`:

| When | Script | What it does |
|---|---|---|
| Before any file edit | `protect-files.sh` | Blocks edits to the owner's files: the acceptance tests, the gate numbers in `pyproject.toml`, the Makefiles, the hooks, CI. Blocks any edit under `refs/`. |
| Before any shell command | `guard-bash.sh` | Blocks staging everything at once, committing past the gate, and force pushes. |
| After any file edit | `format-and-lint.sh` | Formats the file and sends lint problems straight back. |
| When Claude wants to finish | `definition-of-done.sh` | Runs the fast gate of each service whose code changed: `make check-agent`, `make check-conn` (also when `docs/conn/` changed, because marcel-conn's tests read those pages). A failure sends Claude back to work with the reason. |

Also in `.claude/`:

- `rules/`: six short rule files in "never / always / why" form. Some load only when Claude
  works on matching files.
- `agents/reviewer.md` and `agents/test-critic.md`: two reviewers that can read but not edit.
  They check a finished story with fresh eyes.
- `skills/`: `/story` to start a story test-first, `/finish-story` to close one properly,
  `/adr` to record a decision.

### Lifting the lock, as the owner

To change a protected file yourself, or to let Claude change one in this session:

```sh
touch .claude/guard-unlocked     # lift the lock
rm .claude/guard-unlocked        # put it back
```

### What the hooks cannot do

Hooks are a speed bump, not a wall. A shell command can still write to a protected file, and
hooks can be switched off. The wall is CI: `.github/workflows/check.yml` runs the same
commands on every push and flags any change to a protected file. Protect the main branch on
GitHub so nothing merges unless CI passes.

## Not covered yet

- Real-model checks of the agent's behaviour (EVAL-1).
- The same gates for the iPhone app's Swift code (IOS-GATES).
- Scans for secrets, unused code and duplicated code. Left out on purpose until a real
  failure shows the need.
