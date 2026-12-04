# One image, two entrypoints: the OpsWarden agent (default) and the Chaos Lab.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.7.8 /uv /bin/uv
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PORT=8080
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY lab ./lab
COPY runbooks ./runbooks
COPY evals ./evals
RUN uv sync --frozen --no-dev && useradd -r -u 10001 opswarden && mkdir -p /data && chown opswarden /data
ENV PATH="/app/.venv/bin:$PATH"
USER opswarden
EXPOSE 8080
CMD ["sh", "-c", "uvicorn opswarden.api.app:app --host 0.0.0.0 --port ${PORT}"]
