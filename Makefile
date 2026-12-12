# Marcel. One place to run the checks, whatever part you are working on.
#   make check       the fast gate (seconds)
#   make check-all   everything, including mutation testing
#   make help        all commands

AGENT := src/agent

.PHONY: help install fmt check check-all mutation run hooks

help:
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

install: hooks  ## Install libraries and the git hook
	$(MAKE) -C $(AGENT) install

fmt:  ## Format the code
	$(MAKE) -C $(AGENT) fmt

check:  ## Fast gate: lint, types, tests with coverage, CRAP score, layering rules
	$(MAKE) -C $(AGENT) check

mutation:  ## Slow gate: mutation testing
	$(MAKE) -C $(AGENT) mutation

check-all:  ## Every gate
	$(MAKE) -C $(AGENT) check-all

run:  ## Start marcel-agent on this machine
	$(MAKE) -C $(AGENT) run

hooks:  ## Make git run the fast gate before every commit
	git config core.hooksPath .githooks
