#!/usr/bin/env sh
# Single verification entry.
#   sh scripts/verify.sh               lint, format, types, no suppressions, tests, secret scan of tracked files (pre-push)
#   sh scripts/verify.sh --pre-commit  secret scan of staged files, then lint, format, types, no suppressions
set -e
cd "$(dirname "$0")/.."

static_checks() {
    uv run --quiet ruff check .
    uv run --quiet ruff format --check .
    uv run --quiet pyright
    # A lint or type error is fixed in the code, never silenced: no `noqa`, `type: ignore`
    # or `pyright: ignore`.
    if git grep -niIE '#[[:space:]]*((type|pyright):[[:space:]]*ignore|noqa)' -- '*.py'; then
        echo "verify: suppression comments are not allowed; fix the code instead" >&2
        exit 1
    fi
}

# Copies exactly what would be committed (staged) or pushed (tracked) into a temp dir, so the
# scanner reads the index content rather than the working tree, and never runs git itself.
secret_scan() {
    snapshot=$(mktemp -d)
    trap 'rm -rf "$snapshot"' EXIT
    if [ "$1" = "staged" ]; then
        git diff --cached --name-only --diff-filter=ACMR -z |
            git checkout-index --stdin -z --prefix="$snapshot/"
    else
        git checkout-index --all --prefix="$snapshot/"
    fi
    uv run --quiet python scripts/check_secrets.py "$snapshot"
}

if [ "$1" = "--pre-commit" ]; then
    secret_scan staged
    static_checks
    echo "verify (pre-commit): OK"
    exit 0
fi
static_checks
uv run --quiet pytest
secret_scan tracked
echo "verify: OK"
