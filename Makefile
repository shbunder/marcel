# Marcel. One place to run the checks, whatever part you are working on.
#   make check       the fast gates of both services (marcel-agent: seconds; marcel-conn: minutes)
#   make check-all   everything, including mutation testing
#   make help        all commands

AGENT := src/agent
CONN := src/conn

.PHONY: help install fmt check check-agent check-conn check-all mutation run run-conn hooks

help:
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

install: hooks  ## Install libraries and the git hook
	$(MAKE) -C $(AGENT) install
	$(MAKE) -C $(CONN) install

fmt:  ## Format the code
	$(MAKE) -C $(AGENT) fmt
	$(MAKE) -C $(CONN) fmt

check: check-agent check-conn  ## Fast gates of both services

check-agent:  ## marcel-agent: lint, types, tests with coverage, CRAP score, layering rules
	$(MAKE) -C $(AGENT) check

check-conn:  ## marcel-conn: lint, types, tests with coverage. At its own bar for now (ADR-011)
	$(MAKE) -C $(CONN) check

mutation:  ## Slow gate: mutation testing (marcel-agent only, for now)
	$(MAKE) -C $(AGENT) mutation

check-all: check-conn  ## Every gate
	$(MAKE) -C $(AGENT) check-all

run:  ## Start marcel-agent on this machine
	$(MAKE) -C $(AGENT) run

run-conn:  ## Start marcel-conn on this machine
	$(MAKE) -C $(CONN) run

hooks:  ## Make git run the fast gate before every commit
	git config core.hooksPath .githooks
