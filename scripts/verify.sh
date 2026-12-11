#!/usr/bin/env sh
# Single verification entry.
#   sh scripts/verify.sh               lint, format, types, tests, secret scan of tracked files (pre-push)
#   sh scripts/verify.sh --pre-commit  secret scan of staged files, then lint, format, types
set -e
cd "$(dirname "$0")/.."

static_checks() {
    uv run --quiet ruff check .
    uv run --quiet ruff format --check .
    uv run --quiet pyright
}

if [ "$1" = "--pre-commit" ]; then
    uv run --quiet python scripts/check_secrets.py --staged
    static_checks
    echo "verify (pre-commit): OK"
    exit 0
fi
static_checks
uv run --quiet pytest
uv run --quiet python scripts/check_secrets.py --all
echo "verify: OK"
