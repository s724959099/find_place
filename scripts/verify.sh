#!/usr/bin/env sh
# Single verification entry.
#   sh scripts/verify.sh               lint, format, types, no type ignores, tests, secret scan (pre-push)
#   sh scripts/verify.sh --pre-commit  secret scan of staged files, then lint, format, types, no type ignores
set -e
cd "$(dirname "$0")/.."

static_checks() {
    uv run --quiet ruff check .
    uv run --quiet ruff format --check .
    uv run --quiet pyright
    # A type error is fixed in the code, never silenced: no `type: ignore` / `pyright: ignore`.
    if git grep -nIE '#[[:space:]]*(type|pyright):[[:space:]]*ignore' -- '*.py'; then
        echo "verify: type-checker ignore comments are not allowed; fix the type error instead" >&2
        exit 1
    fi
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
