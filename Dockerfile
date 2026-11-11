FROM node:24-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web .
RUN npm run build

FROM python:3.14-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY sdk/pyproject.toml sdk/
RUN uv sync --locked --no-dev --no-install-workspace
COPY src src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim
RUN useradd --no-create-home --uid 10001 stepwell
COPY --from=build /app/.venv /app/.venv
COPY --from=web /web/dist /app/web
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    STEPWELL_HOST=0.0.0.0 \
    STEPWELL_WEB_DIR=/app/web
USER stepwell
EXPOSE 8000
ENTRYPOINT ["stepwell"]
CMD ["serve"]
