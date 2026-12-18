# The made-up family's service, for the test Marcel. Built by src/agent/factory/marcel-test/compose.yml,
# which also says how it is started, from the folder src/kit.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH

WORKDIR /app

# Libraries first, so a code change does not reinstall them. The kit itself is run from its folder.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY marcel_kit ./marcel_kit
COPY made_up_family ./made_up_family

RUN useradd --uid 1000 --create-home service
USER service
EXPOSE 7430
