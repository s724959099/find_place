#!/usr/bin/env sh
# Single verification entry: lint, tests, and a secret scan of every tracked file.
set -e
cd "$(dirname "$0")/.."
uv run --quiet ruff check .
uv run --quiet ruff format --check .
uv run --quiet pytest
uv run --quiet python scripts/check_secrets.py --all
echo "verify: OK"
