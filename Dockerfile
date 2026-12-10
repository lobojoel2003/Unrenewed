# syntax=docker/dockerfile:1.7
# One image for both the website (default command) and the pipeline CLI.

ARG PYTHON_VERSION=3.12

# ------------------------------------------------------------------ build
FROM python:${PYTHON_VERSION}-slim AS build

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
RUN pip install --no-cache-dir "uv>=0.5,<1"

WORKDIR /src
# Dependencies first, so code changes don't invalidate this layer.
COPY pyproject.toml uv.lock ./
COPY pipeline/pyproject.toml pipeline/README.md pipeline/LICENSE pipeline/
COPY web/pyproject.toml web/README.md web/LICENSE web/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace

COPY pipeline pipeline
COPY web web

# Build metadata shown by `unrenewed --version`, the site footer and /healthz.
ARG BUILD_NUMBER=""
ARG GIT_SHA=""
ARG BUILD_DATE=""
RUN printf '{"build_number": "%s", "commit": "%s", "built_at": "%s"}\n' \
        "$BUILD_NUMBER" "$GIT_SHA" "$BUILD_DATE" > pipeline/src/unrenewed/_build.json
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

# ------------------------------------------------------------------ runtime
FROM python:${PYTHON_VERSION}-slim AS runtime

ARG VERSION="0.0.0"
ARG BUILD_NUMBER=""
ARG GIT_SHA=""
ARG BUILD_DATE=""
LABEL org.opencontainers.image.title="Unrenewed" \
      org.opencontainers.image.description="Find 1931–1949 US songs whose copyright was never renewed" \
      org.opencontainers.image.source="https://github.com/lobojoel2003/Unrenewed" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later AND Apache-2.0" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      io.github.lobojoel2003.unrenewed.build-number="${BUILD_NUMBER}"

# Tesseract for OCR, Liberation fonts for the synthetic demo pages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app \
    && mkdir -p /data/work /data/catalog \
    && chown -R app:app /data

COPY --from=build /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    FORWARDED_ALLOW_IPS="*" \
    UNRENEWED_WORKDIR=/data/work \
    UNRENEWED_IMAGE_ROOT=/data/work \
    UNRENEWED_CATALOG=/data/catalog/volumes.toml

WORKDIR /data
USER app
EXPOSE 8000
VOLUME ["/data/work"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

CMD ["unrenewed-web"]
