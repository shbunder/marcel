# Marcel. One place to run the checks, whatever part you are working on.
#   make check       the fast gate (seconds)
#   make check-all   everything, including mutation testing
#   make help        all commands

BACKEND := src/backend

.PHONY: help install fmt check check-all mutation run hooks

help:
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

install: hooks  ## Install libraries and the git hook
	$(MAKE) -C $(BACKEND) install

fmt:  ## Format the code
	$(MAKE) -C $(BACKEND) fmt

check:  ## Fast gate: lint, types, tests with coverage, CRAP score, layering rules
	$(MAKE) -C $(BACKEND) check

mutation:  ## Slow gate: mutation testing
	$(MAKE) -C $(BACKEND) mutation

check-all:  ## Every gate
	$(MAKE) -C $(BACKEND) check-all

run:  ## Start the backend on this machine
	$(MAKE) -C $(BACKEND) run

hooks:  ## Make git run the fast gate before every commit
	git config core.hooksPath .githooks
