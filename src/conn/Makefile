# marcel-conn, the connection service. Run from here, or from the repo root, which passes these on.
#
# It arrived as "Harry" (ADR-011) and comes in at its own bar: format, lint, types, and tests
# with a coverage floor of 85% (set in pyproject.toml). The bar is raised story by story.
#
# What make deliberately does NOT do is read `.env` or `.env.local`. `marcel_conn/config.py`
# is the only reader, which is what keeps `.env.local` winning over `.env` and a real
# environment variable winning over both. Make loading them would also break on the
# first value containing a `#` — `SLACK_DEFAULT_CHANNEL=#harry` already is one.

.DEFAULT_GOAL := help
SHELL := /bin/bash

# On a Mac the PDF library (WeasyPrint) draws through Homebrew's pango, and only finds it when
# told where it is. It has to be said on the command itself: macOS drops this variable whenever
# a system program such as the shell is started, so an `export` here would never arrive.
ifeq ($(shell uname),Darwin)
PDF_LIBS := DYLD_FALLBACK_LIBRARY_PATH=$(shell brew --prefix 2>/dev/null || echo /opt/homebrew)/lib
endif

# `python -m`, never the bare `pytest` or `coverage` command: those start through the shell,
# which is where a Mac loses the line above.
PY := $(PDF_LIBS) uv run python

# The tests draw pages with the server's own fonts and no others (tests/fonts/fonts.conf), so a
# layout that fits on the server fits in the tests on any machine. PANGOCAIRO_BACKEND=fc makes a
# Mac look fonts up the way Linux does, through that file.
TEST_PY := FONTCONFIG_FILE=$(CURDIR)/tests/fonts/fonts.conf PANGOCAIRO_BACKEND=fc $(PY)

WARN := \033[33m⚠\033[0m

.PHONY: help install browser env-template lock fmt lint types test test-cov test-live check \
        run job-run probe remarkable-pair digest-candidates digest-dry clean

help:  ## Show this help
	@grep -hE '^[a-z][a-z0-9-]*:.*?## ' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------

install:  ## Install the pinned libraries and the dev tools
	uv sync

browser:  ## Install the Chromium that reading De Tijd drives
	uv run playwright install chromium

env-template:  ## Write each capability's committed .env from its declaration. ARGS=--check to verify.
	$(PY) scripts/env_template.py $(ARGS)

lock:  ## Re-resolve the lockfile
	uv lock

# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------

fmt:  ## Format and auto-fix
	uv run ruff format .
	uv run ruff check --fix .

lint:  ## Format check, lint, and the two guards on the capabilities
	uv run ruff format --check .
	uv run ruff check .
	$(PY) scripts/check_capabilities.py
	$(PY) scripts/env_template.py --check

types:  ## Type check
	uv run pyright

test:  ## Run the tests, no coverage floor. Skips anything marked `live`.
	$(TEST_PY) -m pytest -m "not live" $(ARGS)

test-cov:  ## Run the tests under the coverage floor
	$(TEST_PY) -m coverage run -m pytest -m "not live"
	uv run coverage report

test-live:  ## Run the tests that reach a real external service. Never part of the gate.
	$(TEST_PY) -m pytest -m live $(ARGS)

check: lint types test-cov  ## The gate: run before every commit
	@echo "check: marcel-conn's gates passed"

# ---------------------------------------------------------------------------
# Running it on this machine
# ---------------------------------------------------------------------------

run:  ## Start marcel-conn on this machine, on whatever port .env/.env.local resolve to
	$(PY) -m marcel_conn --reload

probe:  ## The MCP probe: can a client reach it? Usage: make probe [ARGS="call --ping"]
	$(PY) scripts/mcp_probe.py $(or $(ARGS),serve)

remarkable-pair:  ## Pair this machine with the tablet. Usage: make remarkable-pair CODE=abcd1234
	@if [ -z "$(CODE)" ]; then \
	  echo "Get an 8-character code from my.remarkable.com/device/desktop/connect, then:"; \
	  echo "  make remarkable-pair CODE=<the code>"; \
	  echo "It expires in a few minutes, so fetch it and use it in the same sitting."; \
	  exit 1; fi
	$(PY) scripts/remarkable_pair.py $(CODE)

digest-candidates:  ## What today could contain — the weather, the agenda and the headlines
	$(PY) scripts/call_tool.py digest_list_candidates

digest-dry:  ## Build today's page from PICKS=a-file.json, to out/ and nowhere else
	@test -n "$(PICKS)" || { echo "PICKS=picks.json is required — make digest-candidates first"; exit 1; }
	HARRY_DIGEST_BUILD_OUT_DIR=out $(PY) scripts/call_tool.py digest_build \
	  --args "$$($(PY) -c 'import json,sys; a=json.load(open(sys.argv[1])); a["deliver"]=False; print(json.dumps(a))' $(PICKS))"
	@command -v open >/dev/null && open out/*.pdf || true

# ---------------------------------------------------------------------------
job-run:  ## Run one job now, in the running container, the way its schedule would. Usage: make job-run JOB=morning-page
	@if [ -z "$(JOB)" ]; then echo -e "$(WARN) Usage: make job-run JOB=morning-page"; exit 1; fi
	docker compose exec marcel-conn /app/.venv/bin/python -m marcel_conn run $(JOB)

# Housekeeping
# ---------------------------------------------------------------------------

clean:  ## Remove caches and build output
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov out build dist
