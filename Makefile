# Marcel. One place to run the checks, whatever part you are working on.
#   make check       the fast gates of every part (marcel-agent and the kit)
#   make check-all   everything, including mutation testing
#   make help        all commands

AGENT := src/agent
KIT := src/kit

.PHONY: help install fmt check check-agent check-kit check-all land prove promote image mutation run audit \
	deploy-dev deploy-prod rollback \
	test-marcel-start test-marcel-update test-marcel-stop marcel-test-app

help:
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | sort

install:  ## Install the pinned libraries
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

land:  ## Put finished branches on next after the fast checks: make land BRANCHES="story/a story/b"
	cd $(AGENT) && uv run python -m factory.land $(BRANCHES)

prove:  ## Plant bugs in what is on next and not on main; name each one no test noticed: make prove
	cd $(AGENT) && uv run python -m factory.prove

promote:  ## Move main to the commit that make prove passed, and to no other: make promote [COMMIT=1a2b3c4d]
	cd $(AGENT) && uv run python -m factory.promote $(COMMIT)

image:  ## Build marcel-agent's image from a commit on main: make image COMMIT=1a2b3c4d (without: the newest)
	cd $(AGENT) && uv run python -m factory.image $(COMMIT)

deploy-dev:  ## Put the newest next on the test Marcel, or the one before back when it does not start: a step of the flow
	cd $(AGENT) && uv run python -m factory.deploy_dev

# Going back over a change to how the data is stored: only when the owner says so.
DESPITE := $(if $(filter yes,$(DESPITE_DATA_CHANGE)),--despite-data-change)

deploy-prod:  ## For the owner, by hand: put a proven commit of main on the family's Marcel [COMMIT=1a2b3c4d]
	cd $(AGENT) && uv run python -m factory.deploy_prod deploy $(COMMIT) $(DESPITE)

rollback:  ## For the owner, by hand: put the version before back on the family's Marcel
	cd $(AGENT) && uv run python -m factory.deploy_prod rollback $(DESPITE)

test-marcel-start:  ## Start the test Marcel beside the live one (port 7421, the made-up family)
	cd $(AGENT) && uv run python -m factory.marcel_test start

test-marcel-update:  ## Build the code of this folder and start the test Marcel with it
	cd $(AGENT) && uv run python -m factory.marcel_test update

test-marcel-stop:  ## Stop the test Marcel; its folders stay
	cd $(AGENT) && uv run python -m factory.marcel_test stop

marcel-test-app:  ## Build the newest next and put the app Marcel Test on your iPhone, beside the family's Marcel
	@python3 src/ios/scripts/iphone.py

run:  ## Start marcel-agent on this machine
	$(MAKE) -C $(AGENT) run

audit:  ## Known security holes in the pinned libraries of agent and kit, not accepted. Needs the network; not in make check
	cd $(AGENT) && uv run python -m factory.audit . ../kit
