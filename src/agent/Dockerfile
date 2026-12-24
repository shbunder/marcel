# marcel-agent, the AI service of Marcel. Built and started by docker-compose.yml in the repo root, as service "marcel-agent".
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    # Quiet start-up, and no daily "is there a new version" call from the model library.
    PYDANTIC_AI_NO_BANNER=1 \
    PYDANTIC_AI_NO_VERSION_CHECK=1 \
    MARCEL_DATA_DIR=/data \
    MARCEL_BACKUP_DIR=/backup

WORKDIR /app

# A font for the text in an SVG Marcel draws for the app (MAR-229): the slim image has none, so text would be left out.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*

# Libraries first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev

COPY marcel_agent ./marcel_agent

# User id 1000, stated so the folder mounted at /backup can be made writable for it on the server.
RUN useradd --uid 1000 --create-home marcel && mkdir /data /backup && chown marcel /data /backup
USER marcel

# The commit this is built from, for the first line of the log. `make image` gives it, and so do the
# build steps in docs/running-on-a-home-server.md. Near the end, so a new commit does not build everything
# before it again.
ARG MARCEL_COMMIT=
ENV MARCEL_COMMIT=$MARCEL_COMMIT

VOLUME /data
EXPOSE 7420

# A stop does not wait longer than 5 seconds for phones that are still connected (MAR-164): uvicorn ends their
# connections then. Without it a stop would wait for every open phone to hang up.
CMD ["/app/.venv/bin/uvicorn", "marcel_agent.main:build", "--factory", "--host", "0.0.0.0", "--port", "7420", "--timeout-graceful-shutdown", "5"]
