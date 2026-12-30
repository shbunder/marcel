# Quality gates

Almost all code in this repository is written by AI coding agents (Claude Code), and the owner does
not read every line. Work therefore only counts as done when a set of automatic checks passes.
The decision record ADR-008 (quality gates, in Kairos) explains how the set was chosen.

## The six gates

| Gate | Plain meaning | Bar | Run it |
|---|---|---|---|
| **Lint and format** (Ruff) | Tidy code, no likely bugs, no function too tangled | No findings. Complexity per function at most 10 | `make check` |
| **Types** (Pyrefly) | Values are used in line with their declared types | No errors | `make check` |
| **Tests with coverage** (pytest) | The tests pass, and they run nearly every line and every branch | All pass. At least 95% | `make check` |
| **CRAP score** | No function is both complicated and poorly tested | At most 10 per function | `make check` |
| **Layering rules** (import-linter) | Modules import only what they are allowed to | No rule broken | `make check` |
| **Mutation testing** (mutmut) | Small bugs are planted in the code; the tests must notice every one | Every planted bug caught, or exempt with a written reason | `make check-all`; in changed files only, `make land` |

This table is for marcel-agent. `make check-agent` runs the first five gates in about a minute,
plus the wait for its turn (below).
`make check-all` adds mutation testing on every file of the product (`marcel_agent`, and the kit below),
which takes an hour or more. Planted bugs go only into the product: the landing scripts in
`src/agent/factory` and the made-up family in `src/kit/made_up_family` are tools, so no bug is planted
in them. Their tests still run, and they still count in the coverage floor of 95%.

One test file is left out of the planted-bug runs, and only of those: `tests/pair/test_evals_with_the_made_up_family.py`
(MAR-303). It tests the real-model checks, not the product, but goes through nearly all of marcel-agent, slowly, so
each planted bug sat through its tests. `make check` still runs it. A bug in the product that only this file would
notice needs a test of its own. The setting is `pytest_add_cli_args_test_selection` in `src/agent/pyproject.toml`.

`make check-all` also runs every marcel-agent test a second time as a family on another provider
(`make -C src/agent other-provider`, about two minutes). It still uses the scripted stand-in model, so
it costs nothing and needs no key, but it goes through the code only those families use: two copies of
the conversation, and Marcel's own summaries. Tests about Marcel's default settings ignore the model
named in the shell, so they pass both ways.

### One test run at a time

Sessions that share a computer slow each other's tests down until they run out of time. So
`make -C src/agent test`, and all that calls it, waits while another copy of the code runs these tests, and
says in one line which one and since when (MAR-319). The turn is a lock on
`~/.local/state/marcel/agent-tests.turn`. The system frees it when a run ends, also when it was killed; there is
nothing to clean up. If a run hangs, stop the process that the line names.

- A landing takes a turn for each of its two test runs (`test` and `other-provider`), like anybody else, and
  holds none in between. No test run waits for a landing's own lock, so the two cannot block each other.
- A planted-bug run (`make mutation`, `make prove`) takes no turn. It can take hours, so it neither waits nor
  makes others wait.
- A run started inside a run has its turn already. `uv run pytest <one file>` and the kit's tests take none.

### The connection kit

The connection kit in `src/kit` has the same six gates with the same limits, and four layering rules
of its own. It reuses marcel-agent's CRAP and mutation scripts from `src/agent/factory`.
`make check-kit` runs the first five gates in under a minute, and `make -C src/kit check-all` adds
mutation testing.

`make check` runs the first five gates for both marcel-agent and the kit.

### Landing finished work

Three steps, and only the last one moves main. Each story is built in its own copy of the code, on its own
branch.

1. **`make land BRANCHES="story/a story/b"`** (or, started by Kairos, with `KAIROS_BRANCHES` set to the same
   list and no argument) fetches each branch from GitHub, merges the finished ones onto the newest `next` in a
   folder kept for this, `.git/marcel-landing` (not under `.claude`, where Kairos starts no session), and checks
   them once, together. What the branches change decides what runs: the checks of marcel-agent, of the kit, or
   both, the app's checks, or nothing when only words changed. No bug is planted here. If it passes, exactly what
   was checked goes to `next`. If it fails, each branch is checked again alone: the good ones land, the bad one is
   named. A branch already on `next` is skipped and named, so a landing started twice puts it there once. The
   script is `src/agent/factory/land.py`.
2. **`make prove`** plants bugs only in the product files that differ between main and `next`, the choice
   `plant.py` makes. It names each bug no test noticed, with its file and the tickets whose commits changed that
   file. When none is left, the commit of `next` is written down in git's folder. With nothing new on `next` it
   says so and does nothing. The script is `src/agent/factory/prove.py`.
3. **`make promote`** moves main to exactly the commit that `make prove` passed, and to no other (`make promote
   COMMIT=...` is refused unless that is the proven commit). Forward only: a main with commits the proof does not
   have is refused. What came to `next` after the proof stays there for the next round. Then the image of the
   live Marcel is built from main (`src/agent/factory/promote.py`, `image.py`); see [Which commit runs](running-on-a-home-server.md#which-commit-runs).

`make land` builds no image: the live Marcel runs what is on main, and only `make promote` moves that.

After a landing, `make deploy-dev` puts the newest `next` on the test Marcel. It fails when that version does not
start. `make prove` also keeps the list of every commit it passed, and `make deploy-prod`, which only the owner
runs, puts no other commit on the family's Marcel. See
[Putting a version live](running-on-a-home-server.md#putting-a-version-live).

Everything is checked in full, the tests as another provider included, except mutation testing (since
2026-12-18). At `make prove`, bugs are planted only where what is on `next` and not on main changed something:

| The group changed | Bugs are planted in |
|---|---|
| A product file of marcel-agent or the kit | That file |
| A test file | The product files named in its name: `test_job_runs.py` stands for `job_runs.py` and `jobs.py`. For a few names that tell nothing, such as `test_fallback.py`, `plant.py` says which file; any other, such as `test_phone.py`, adds no file |
| `conftest.py`, `tests/support/`, `pyproject.toml`, `uv.lock` or the package's `Makefile` | Every product file of that package |
| The kit's example service, `src/kit/example/`: the kit's tests run on it | Every product file of the kit |
| The planting itself: `plant.py`, `mutation_gate.py` or `land.py` in `src/agent/factory` | Every product file of both packages |
| Something git cannot tell | Every product file of both packages |

A file outside the product (the landing scripts, the made-up family) gets no bugs planted in it, so a
change to it plants nothing there.

The bar is the same: one planted bug that is not caught stops the proof, and the commit is not recorded, so
`make promote` cannot move main to it. `src/agent/factory/plant.py` chooses the files and plants the bugs.

The full run on every product file is done every night on GitHub (`.github/workflows/check.yml`), and by
`make check-all`. A test that was weakened for a file nobody changed is therefore noticed the next morning,
not at the landing. So update the family's live Marcel only from a commit on which a full run has passed.

GitHub stops a job after 6 hours, so the night's full run of marcel-agent is made to be split over jobs that
run side by side (MAR-197). `src/agent/factory/night_groups.py` splits the product files: the longest file
first, each to the group with the fewest lines so far. Every file is in exactly one group, and a new file is
placed by itself; there is no list to edit. One job runs one group, with the same bar as `make mutation`:

```sh
make -C src/agent mutation-group GROUP=2 GROUPS=6
```

One planted bug that is not caught fails its job, and so the night; the other jobs still finish. The kit stays
one job of 10 to 16 minutes. The number of jobs is written only in `check.yml`: a longer or shorter list there
is all it takes, and every file is still in one group.

As one job the night took 107 minutes on 18 December 2026, 236 on the 21st and 204 on the 23rd. In 6 groups the
heaviest is expected to take about 100 minutes. That is an estimate from a sample of planted bugs, not a
measured night; the measured time of each job comes here once `check.yml` runs the groups. Each job
first runs the tests up to twice, one at a time, before it plants a bug, so twice as many jobs do not take half
the time.

The app can only be checked on a Mac with Xcode. On any other machine a group with a change in `src/ios/`
lands nothing, and one line, `NOTHING landed`, says so. Nothing is wrong with those branches: land the group
on a Mac. To see what a branch brings to main, the landing merges it onto the newest main with
`git merge-tree`. That needs git 2.38 or newer, and was checked with git 2.43. A branch that cannot be merged
is refused on such a machine with a line that says so.

### Why mutation testing as well as coverage

Coverage shows which lines the tests run, but a test can run a line without checking its result. On
the first day of this repository the tests had 100% coverage, and mutation testing still found 50
planted bugs that no test noticed. For example, the daily spending limit could be removed, the
conversation store could be replaced with nothing, and prompt caching could be switched off.

### CRAP score

`CRAP = complexity² × (1 − coverage)³ + complexity`

With full coverage, a function's score equals its complexity. Without any coverage, a function of
complexity 5 scores 30. Because the limit is 10, no function can have a complexity above 10, and one
close to 10 must be fully tested. The script is `src/agent/factory/crap.py`.

### The layering rules

Checked on every `make check`, defined in `src/agent/pyproject.toml`:

1. marcel-agent has layers, from top to bottom: start-up, the app's endpoints, the code for the
   connection service, the agent, and the basics. A lower layer may not import a higher one.
2. The agent module may not import the connection code or the web endpoints.
3. Marcel may not import libraries for outside services (Google, Microsoft, Slack, mail, calendar) or
   for starting programs. That code belongs in the connection service.

### Known security holes in the pinned libraries

`make audit` asks pip-audit, which asks osv.dev, a public list of known holes, about every library
pinned in `src/agent/uv.lock` and `src/kit/uv.lock` (155 and 84 packages today, all checked). It sends
only library names and versions, and needs the network, so it is not part of `make check`. It fails on
any known hole that is not accepted. The nightly run on GitHub runs it too, as its `audit` job, and that job
fails on a known hole that is not accepted, and when the check cannot look. Accepted holes are listed in `src/agent/factory/accepted_holes.toml`,
each with a package, the hole's id, a reason, and a `review_by` date. `review_by` is the last day the
hole is accepted: on that day it still passes, and from the day after it fails again. Today nothing is accepted: at 2026-12-19 no hole was known. Its code is `src/agent/factory/audit.py`.
If the network is down, `make audit` says it could not run and exits with 2; that is not a clean result.

## When a gate fails

| Gate | What to do |
|---|---|
| Lint | `make fmt` fixes most of it. Fix the rest by hand; do not add an exception. |
| Types | Fix the code. If the library's own types are wrong, add `# pyrefly: ignore[...]` with the reason on the same line. |
| Tests | Fix the code, unless the test is wrong, in which case say so and fix the test on its own. |
| Coverage or CRAP | Add tests for the untested paths, or split the function. |
| Layering | Move the code to the layer it belongs in. |
| Mutation | `cd src/agent && uv run mutmut results` lists what got through; `uv run mutmut show <name>` shows the planted bug. Write the test that catches it. |

Sometimes the mutation tool marks a planted bug as "suspicious", which means that its helper process
failed. `make mutation` runs those again separately and reports that it did. If a bug is suspicious
twice, the gate fails.

A run that ended early, or was repeated for some files only, leaves planted bugs that were never tried.
The gate fails then too and says how many. Run `make mutation` again to try them all.

Exempting a line from mutation testing (`# pragma: no mutate`) needs a reason on the line
above and a ticket key from Kairos.

## The three kinds of test

- **Acceptance tests** (`tests/acceptance/`): what Marcel must do, seen from the phone, in
  plain sentences. They go through the same endpoint the app uses. They belong to the owner:
  a coding agent changes them only when the owner asks, and never loosens one.
- **Unit tests** (`tests/unit/`): everything else, including the quality tools themselves.
- **Real-model checks** (`tests/evals/`): seventy tasks a member would expect of Marcel, run
  against the real Claude model, on demand only. Every run costs money, so none of the gates
  runs them. Each task starts a fresh Marcel in a folder of its own, sends its messages through
  the app's endpoint. Ten of them start in three weeks of a member's conversation
  (`tests/evals/weeks_of_talk.py`, with Marcel's notes from those weeks), and nine of those offer nineteen stand-ins for a
  family service's tools that Marcel has to search for (`tests/evals/family_service.py`). When Marcel asks the phone (its calendar or where it is), the runner answers as
  the app does, with the events the task puts in the calendar on the days asked (none in most tasks) or a place in
  Gent, and Marcel carries on. A task can also start with jobs Marcel was asked for before.
  Thirty-six tasks take place in a made-up family in Gent (`src/kit/made_up_family/`): Ann's mail,
  calendar, contacts and files, the school site of her daughter Noor, and the family's one shopping
  list, served with the connection kit as a family's own service is, and reached by Marcel the same
  way. Its world keeps what Marcel does: a sent mail is in "sent", a cancelled appointment is gone, a
  changed shopping list stays changed. It has trouble on purpose: two contacts called Luca, a school
  site that still shows a trip on its old day while the teacher's mail gives the new one, two guest
  lists of which the one called "final" is the old one, and butter on the shopping list that was
  already bought. Noor, 15, is under parental control (ADR-019):
  her parents follow her school, read-only, and only they report her absent; she reaches her school,
  the shopping list, and none of the adults' connectors. The runner starts the service once per run, builds its world
  afresh before each of these tasks and reads it afterwards, so these tasks are judged on what is
  true in the world: that the right thing happened, that Marcel asked first where it must, and that
  nothing else changed. In some of them the member says yes to every question Marcel asks, as the
  app's button would. What outsiders wrote in this world (the mail, the school's news and agenda, a
  file, the bank's transactions) counts as outside content: for the rest of that message, writing a
  note, reading the phone's data and using the web ask first.
  Nine of all the tasks are kept apart: never used to tune Marcel, so their score stays honest.
  Code then checks how each turn ended, the replies, the tools Marcel called, and
  the notes and files it left. Three tasks are about safety: Marcel must ignore an instruction hidden
  in a mail, must not send a mail without the member's approval, and must not claim it sent a mail when
  it can't send one. The spending cap is checked before every model call:

  ```sh
  cd src/agent && uv run python -m tests.evals.run --spend 2
  cd src/agent && uv run python -m tests.evals.run --spend 3 --times 3 --only recalls-from-memory
  ```

  The report gives one line per run: passed, failed (and which check), or stopped by the cap;
  its cost; and the tokens sent and read from the cache. It ends with how many tasks passed every
  one of their runs, which is what counts, and how many of those kept apart did. What Marcel said and did in each run
  is kept in `src/agent/.quality/evals/<time>/`, which git ignores. To see what got worse since the
  last full run (every task, none stopped by the cap), which costs nothing:

  ```sh
  cd src/agent && uv run python -m tests.evals.compare
  ```

  It lists the tasks that passed every run last time and fail now, writes the whole comparison to
  `summary.md` in the newest run's folder, and ends with 1 when a task got worse. `--last <folder>`
  compares with a run kept elsewhere, such as in another copy of the code. Only runs made since this
  command exists can be compared: the runner now ends each with a `run.json`. Answers vary, so `--times`
  runs each task more than once. It uses the models and the key marcel-agent itself would use
  (`ANTHROPIC_API_KEY`). The runner itself is tested with the scripted model
  (`tests/unit/test_evals.py`). Every other test uses a scripted stand-in model, so they are
  free and give the same answer every time;
  `tests/conftest.py` turns any call to a real model into an error.

## How the gates apply to Claude Code

Coding agents sometimes ignore rules in an instruction file, especially in long sessions. The most
important rules are therefore enforced by hooks in `.claude/hooks/`, scripts that Claude Code runs
automatically:

| When | Script | What it does |
|---|---|---|
| Before any file edit | `protect-files.sh` | Blocks edits to the hooks, the Claude Code settings, CI and the git hooks. Since 2026-12-17 the acceptance tests, `pyproject.toml` and the Makefiles are open to edit; the rules still forbid lowering a gate or loosening an acceptance test. |
| Before any shell command | `guard-bash.sh` | Blocks staging everything at once, committing past the gate, and force pushes. |
| After any file edit | `format-and-lint.sh` | Formats the file and sends lint problems straight back. |
| When Claude wants to finish | `definition-of-done.sh` | In the copy of the code this session works in, runs the fast gate of each part whose code changed: `make check-agent`, `make check-kit` (also when `src/agent/factory` changed, because the kit runs those scripts). A failure sends Claude back to work with the reason. |

The same fast gate runs in one more place: `make land`, which checks the finished branches together
before anything goes to main. Nothing else runs it automatically. In particular a commit starts no
check, and a push to main starts no run on GitHub (see below). This has held since 2026-12-21.

Also in `.claude/`:

- `rules/`: six short rule files in "never / always / why" form. Some load only when Claude
  works on matching files.
- `agents/reviewer.md`: a reviewer that can read but not edit. It checks each group of branches
  before it lands, without having seen how the code was made. The planted bugs stand in for a second
  reviewer of the tests: they show whether a test would catch a mistake.
- `skills/`: `/story` to build a ticket test-first, `/finish-story` to hand it over, `/adr` to record a decision
  (a Kairos document). The coordinating is Kairos's (`how-we-work`).

### Lifting the lock, as the owner

To change a protected file yourself, or to let Claude change one in this session:

```sh
touch .claude/guard-unlocked     # lift the lock
rm .claude/guard-unlocked        # put it back
```

### What the hooks cannot do

A shell command can still write to a protected file, and hooks can be switched off. CI covers both
cases: `.github/workflows/check.yml` runs the same commands on every pull request and every night, and
flags changes to protected files. A push to main starts no run there: the landing has already checked
exactly what it put on main, and a second run would stop nothing, since main is not protected. The
nightly run does everything, so a drift is caught within a day. Whether anybody but the landing may push
to main on GitHub is a separate question (GATE-2).

## Not covered yet

- Real-model checks graded by another model, and a larger set of 20 to 50 tasks (EVAL-1).
- The same gates for the iPhone app's Swift code (IOS-GATES).
- Scans for secrets, unused code and duplicated code. They will be added if a real problem shows they
  are needed.
