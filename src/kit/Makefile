# The connection kit (marcel-kit). Run from here, or from the repo root with `make -C src/kit ...`.
# The limits (coverage floor, complexity) live in pyproject.toml and are the bar.

.PHONY: install fmt lint types test check run-example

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
	uv run pytest --cov --cov-report=term

check: lint types test  ## The fast gate: format, lint, types, tests with coverage
	@echo "check: all kit gates passed"

run-example:  ## Serve the example service on this machine, at http://127.0.0.1:7430/mcp
	uv run uvicorn --factory example.service:service.app --host 127.0.0.1 --port 7430
