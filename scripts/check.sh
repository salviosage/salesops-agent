#!/usr/bin/env sh
set -e

echo "=== Lint ==="
uv run ruff check src tests evaluation

echo ""
echo "=== Running unit tests ==="
uv run pytest -v

echo ""
echo "=== Running evaluation (real model, sampled) ==="
uv run salesops-agent init-db
uv run evaluate

echo ""
echo "All checks passed."
