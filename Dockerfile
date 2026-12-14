# syntax=docker/dockerfile:1
# Ranger publishes no image or binary; the service runs the scuti_ranger package.
FROM rust:1-bookworm AS build
ARG FIRECRAWL_LOCAL_VERSION=0.1.1
RUN cargo install firecrawl-local --version "${FIRECRAWL_LOCAL_VERSION}" --locked --root /out

FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app/src
# chromium renders JavaScript pages (Firecrawl uses the system one).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates chromium fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 ranger \
    && install -d -o ranger -m 700 /data \
    && install -d -o ranger -m 700 /internal

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache --no-install-project --extra service --extra stealth

# Scrapling's Chromium: install-deps uses apt (needs root); the browser binary
# is installed as the ranger user below so it lands in the ranger user's cache.
RUN DEBIAN_FRONTEND=noninteractive python -m patchright install-deps chromium

COPY src ./src
COPY web ./web

# Non-root: Chrome does not start its sandbox as root. Browsers are installed
# into the ranger user's home so they are readable by ranger.
USER ranger
ENV PLAYWRIGHT_BROWSERS_PATH=/home/ranger/.cache/ms-playwright
RUN python -m patchright install chromium

COPY --from=build /out/bin/firecrawl-local /usr/local/bin/firecrawl-local
EXPOSE 29406
CMD ["python", "-m", "scuti_ranger.service.run"]
