FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --extra mlflow --no-install-project
COPY . .
RUN uv sync --frozen --no-dev --extra mlflow \
    && mkdir -p logs traces reports && useradd -u 1000 app && chown -R app data logs traces reports
USER app
ENV PATH="/app/.venv/bin:$PATH"
ENTRYPOINT ["salesops-agent"]
CMD ["--help"]
