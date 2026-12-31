# Several stages. `dev` is what `make up` runs (docker-compose.yml asks for it by name).
# `prod` is what Cloud Run runs. It comes last, so a plain `docker build` makes it.
# Why each choice was made: docs/deployment.md.

# --- base: what both share -------------------------------------------------------------
FROM python:3.12-slim AS base

# uv binary from the official image. Pinned, so a rebuild can't change it by surprise.
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

# Keep the project venv outside the /app bind mount used in docker-compose,
# so a mounted host directory can't shadow the installed dependencies.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependency lists only, so changing app code doesn't reinstall every package.
COPY pyproject.toml uv.lock ./

# --- dev: local development, with test tools and auto-reload ---------------------------
FROM base AS dev

RUN uv sync --frozen --no-install-project
COPY . .
RUN uv sync --frozen

EXPOSE 8000
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# --- prod-packages: the installed packages for prod, without the test tools ------------
FROM base AS prod-packages

# --no-dev leaves out pytest, mypy and ruff: a smaller image with less to patch.
RUN uv sync --frozen --no-dev

# --- prod: what gets deployed ----------------------------------------------------------
# Starts from plain Python, not `base`, so uv itself isn't in the deployed image.
FROM python:3.12-slim AS prod

# Security fixes released since the base image was published. Without this, the scan in
# deploy-dev.yml can block a deploy until the base image catches up.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=prod-packages /opt/venv /opt/venv

# Only what the app and the migration job need: no tests, no scripts.
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app

# Run as an ordinary user, so a bug in the app can't change the installed code.
RUN useradd --system --no-create-home app
USER app

# Cloud Run chooses the port and passes it in $PORT.
#   - No [ ] brackets: this form runs in a shell, which is what fills in $PORT.
#   - exec: uvicorn replaces that shell, so it gets Cloud Run's "shut down" signal and
#     can finish the requests in progress.
#   - --proxy-headers and --forwarded-allow-ips: Cloud Run only ever passes on requests
#     from Google's front end, so trust its word on whether the visitor used https.
#   - --no-access-log: that log prints full addresses, and EXPA's sign-in code is in the
#     address of the callback. Cloud Run keeps its own request log.
EXPOSE 8080
CMD exec /opt/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*' --no-access-log
