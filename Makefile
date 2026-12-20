# Marcel. One place to run the checks, whatever part you are working on.
#   make check       the fast gates of every part (marcel-agent and the kit)
#   make check-all   everything, including mutation testing
#   make help        all commands

AGENT := src/agent
KIT := src/kit

.PHONY: help install fmt check check-agent check-kit check-all land image mutation run hooks audit \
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
	@# Then the image of what landed. Also when a branch failed: the others may have landed.
	cd $(AGENT) || exit; uv run python -m factory.land $(BRANCHES); landed=$$?; \
	  uv run python -m factory.image --after-landing || exit; exit $$landed

image:  ## Build marcel-agent's image from a commit on main: make image COMMIT=1a2b3c4d (without: the newest)
	cd $(AGENT) && uv run python -m factory.image $(COMMIT)

test-marcel-start:  ## Start the test Marcel beside the live one (port 7421, the made-up family)
	cd $(AGENT) && uv run python -m factory.marcel_test start

test-marcel-update:  ## Build the code of this folder and start the test Marcel with it
	cd $(AGENT) && uv run python -m factory.marcel_test update

test-marcel-stop:  ## Stop the test Marcel; its folders stay
	cd $(AGENT) && uv run python -m factory.marcel_test stop

run:  ## Start marcel-agent on this machine
	$(MAKE) -C $(AGENT) run

audit:  ## Known security holes in the pinned libraries of agent and kit, not accepted. Needs the network; not in make check
	cd $(AGENT) && uv run python -m factory.audit . ../kit

hooks:  ## Make git run the fast gate before every commit
	git config core.hooksPath .githooks
