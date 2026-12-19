# marcel-agent, the AI service. Run from here, or from the repo root, which passes these on.
# The limits (coverage floor, CRAP limit, complexity) are the bar. Lowering one needs the owner's say-so.

# Two copies of the code can each run their own: `make run PORT=7421`.
PORT ?= 7420
# Four at a time: several sessions share one computer, and a check of one must leave room for the others.
TESTS_AT_ONCE ?= 4

.PHONY: install fmt lint types test crap arch check other-provider mutation mutation-changed check-all run

install:  ## Install the pinned libraries
	uv sync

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
	uv run python -m factory.crap .quality/coverage.json --max 10

arch:  ## The layering rules, including "the agent knows no connection"
	uv run lint-imports --no-cache

check: lint types crap arch  ## The fast gate: run before every commit
	@echo "check: all fast gates passed"

mutation:  ## Plant small bugs and make sure the tests catch every one. Slow; a full fresh run each time.
	rm -rf mutants
	uv run mutmut run
	@# "Suspicious" means the tool's own helper process failed, not that a test missed the bug.
	@# It happens to about one planted bug in 400, a different one each run. Those are run once
	@# more, on their own. One that is suspicious twice still fails the gate.
	@again=$$(uv run mutmut results | awk -F': ' '$$2 == "suspicious" { gsub(/ /, "", $$1); print $$1 }'); \
	  if [ -n "$$again" ]; then echo "Suspicious, run once more: $$again"; uv run mutmut run $$again; fi
	uv run mutmut export-cicd-stats
	uv run python -m factory.mutation_gate mutants/mutmut-cicd-stats.json

mutation-changed:  ## The same, only in the files named, as a landing does: make mutation-changed PLANT_IN="a.py b.py"
	uv run python -m factory.plant $(PLANT_IN)

other-provider:  ## The tests again, as a family on another provider. Free: still the scripted stand-in model.
	MARCEL_MODEL=openai:gpt-5 uv run pytest -n $(TESTS_AT_ONCE)

check-all: check other-provider mutation  ## Everything. Run before calling a story done.
	@echo "check-all: every gate passed"

run:  ## Start marcel-agent on this machine (needs ANTHROPIC_API_KEY and a data folder with family.json)
	uv run uvicorn marcel_agent.main:build --factory --host 127.0.0.1 --port $(PORT)
