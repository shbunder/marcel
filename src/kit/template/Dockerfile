# Our family's connection service. Built and started by compose.yml, as service "family-kit".
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv

# git, to fetch Marcel's connection kit from its repository (see pyproject.toml). libatomic1, for the kit's extra
# `browser`: the library that steers the browser does not start without it.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates libatomic1 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Libraries first, so a change to the service does not reinstall them. uv.lock is made by `uv lock`.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# The service, and each connector's icon.
COPY service.py *.png ./

# Its own user, and the folder the sign-ins are kept in (a volume, see compose.yml).
RUN useradd --uid 1000 --create-home service && mkdir /data && chown service /data
USER service
VOLUME /data
EXPOSE 7430

CMD ["/app/.venv/bin/uvicorn", "--factory", "service:service.app", "--host", "0.0.0.0", "--port", "7430"]
