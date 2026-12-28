# The connection kit (marcel-kit). Run from here, or from the repo root with `make -C src/kit ...`.
# The limits (coverage floor, CRAP limit, complexity) are marcel-agent's, and are the bar.
# The CRAP score and the mutation gate are marcel-agent's own scripts, run from where they live
# (../agent/factory) with the kit's libraries: one copy of each, the same bar for both.

FACTORY := ../agent/factory
# Four at a time: several sessions share one computer, and a check of one must leave room for the others.
TESTS_AT_ONCE ?= 4

.PHONY: check-browser install fmt lint types test crap arch check mutation mutation-changed check-all run-example

install:  ## Install the pinned libraries, and the browser the tests of browser.py open (MAR-278)
	uv sync
	uv run playwright install chromium-headless-shell

fmt:  ## Format and auto-fix
	uv run ruff format .
	uv run ruff check --fix .

lint:
	uv run ruff format --check .
	uv run ruff check .

types:
	uv run pyrefly check

test:  ## All tests, with branch coverage (floor: 95%, set in pyproject.toml)
	@mkdir -p .quality
	uv run pytest -n $(TESTS_AT_ONCE) --cov --cov-report=term --cov-report=json:.quality/coverage.json

crap: test  ## No function may be both complicated and poorly tested
	uv run python $(FACTORY)/crap.py .quality/coverage.json --max 10

arch:  ## The layering rules: the kit's shape, and nothing from marcel-agent
	uv run lint-imports --no-cache

check: lint types crap arch  ## The fast gate: what a change must pass before it is finished
	@echo "check: all kit gates passed"

mutation:  ## Plant small bugs and make sure the tests catch every one. Slow; a full fresh run each time.
	rm -rf mutants
	uv run mutmut run
	@# "Suspicious" means the tool's own helper process failed, not that a test missed the bug.
	@# "Timeout" means the run ran out of time on a busy machine (MAR-123). Both are named, and run
	@# once more, on their own. One that is suspicious or out of time twice still fails the gate.
	uv run python $(FACTORY)/plant.py --again
	uv run mutmut export-cicd-stats
	uv run python $(FACTORY)/mutation_gate.py mutants/mutmut-cicd-stats.json

mutation-changed:  ## The same, only in the files named, as a landing does: make mutation-changed PLANT_IN="a.py b.py"
	uv run python $(FACTORY)/plant.py $(PLANT_IN)

check-all: check mutation  ## Everything. Run before calling a story done.
	@echo "check-all: every kit gate passed"

run-example:  ## Serve the example service on this machine, at http://127.0.0.1:7430/mcp
	uv run uvicorn --factory example.service:service.app --host 127.0.0.1 --port 7430

check-browser:  ## The wall around the browser, for real, in Docker. Opens https://example.com. Not in `make check`
	uv run pytest tests/browser_in_docker.py
