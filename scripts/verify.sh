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
    # A lint or type error is fixed in the code, never silenced: no `noqa` in any form (line or
    # `# ruff: noqa` file-wide), no `type: ignore`, and no `# pyright:` comments at all (type
    # check settings live only in [tool.pyright]).
    if git grep -niIE '#.*noqa|#[[:space:]]*type:[[:space:]]*ignore|#[[:space:]]*pyright:' -- '*.py'; then
        echo "verify: suppression comments are not allowed; fix the code instead" >&2
        exit 1
    fi
    # Inside the package, modules import each other relatively (`from .config import ...`);
    # only code outside the package (tests, the start command) names `find_place`.
    if git grep -nE '^[[:space:]]*(from|import)[[:space:]]+find_place' -- 'src/find_place/*.py'; then
        echo "verify: use relative imports inside src/find_place" >&2
        exit 1
    fi
}

# Copies exactly what would be committed (staged) or pushed (tracked) into a temp dir, so the
# scanner reads the index content rather than the working tree, and never runs git itself.
secret_scan() {
    snapshot=$(mktemp -d)
    trap 'rm -rf "$snapshot" "$snapshot.list"' EXIT
    trap 'exit 130' INT TERM
    if [ "$1" = "staged" ]; then
        # Listed to a file first: in a POSIX sh pipe a failing `git diff` would go unnoticed and
        # the scan would pass on an empty snapshot.
        git diff --cached --name-only --diff-filter=ACMR -z >"$snapshot.list"
        git checkout-index --stdin -z --prefix="$snapshot/" <"$snapshot.list"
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
