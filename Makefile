# Marcel. One place to run the checks, whatever part you are working on.
#   make check       the fast gates of every part (marcel-agent and the kit)
#   make check-all   everything, including mutation testing
#   make help        all commands

AGENT := src/agent
KIT := src/kit

.PHONY: help install fmt check check-agent check-kit check-all land mutation run hooks \
	test-marcel-start test-marcel-update test-marcel-stop

help:
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

install: hooks  ## Install libraries and the git hook
	$(MAKE) -C $(AGENT) install
	$(MAKE) -C $(KIT) install

fmt:  ## Format the code
	$(MAKE) -C $(AGENT) fmt
	$(MAKE) -C $(KIT) fmt

check: check-agent check-kit  ## Fast gates of every part

check-agent:  ## marcel-agent: lint, types, tests with coverage, CRAP score, layering rules
	$(MAKE) -C $(AGENT) check

mutation:  ## Slow gate: mutation testing (marcel-agent and the kit)
	$(MAKE) -C $(AGENT) mutation
	$(MAKE) -C $(KIT) mutation

check-kit:  ## The connection kit: lint, types, tests with coverage, CRAP score, layering rules
	$(MAKE) -C $(KIT) check

check-all:  ## Every gate
	$(MAKE) -C $(KIT) check-all
	$(MAKE) -C $(AGENT) check-all

land:  ## Put finished branches on main after every check: make land BRANCHES="story/a story/b"
	cd $(AGENT) && uv run python -m factory.land $(BRANCHES)

test-marcel-start:  ## Start the test Marcel beside the live one (port 7421, the made-up family)
	cd $(AGENT) && uv run python -m factory.marcel_test start

test-marcel-update:  ## Build the code of this folder and start the test Marcel with it
	cd $(AGENT) && uv run python -m factory.marcel_test update

test-marcel-stop:  ## Stop the test Marcel; its folders stay
	cd $(AGENT) && uv run python -m factory.marcel_test stop

run:  ## Start marcel-agent on this machine
	$(MAKE) -C $(AGENT) run

hooks:  ## Make git run the fast gate before every commit
	git config core.hooksPath .githooks
