FROM node:20-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.1 /uv /usr/local/bin/uv
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist web/dist
ENV FLIGHTY_HOST=0.0.0.0 \
    FLIGHTY_PORT=8787 \
    FLIGHTY_DATA_DIR=/data \
    FLIGHTY_WEB_DIR=/app/web/dist \
    TZ=America/Los_Angeles
VOLUME /data
EXPOSE 8787
HEALTHCHECK --interval=60s --timeout=10s --start-period=120s --retries=3 \
    CMD ["uv", "run", "--no-sync", "python", "-m", "flighty.healthcheck"]
CMD ["uv", "run", "--no-sync", "flighty", "serve"]
