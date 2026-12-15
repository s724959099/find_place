#!/usr/bin/env sh
# Single verification entry.
#   sh scripts/verify.sh               lint, format, types, no suppressions, tests, secret scan of tracked files and of every committed version (pre-push)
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
    sh scripts/check_omp_untracked.sh
}

# Copies exactly what would be committed (staged), pushed (tracked) or ever published (history)
# into a temp dir, so the scanner reads Git's content rather than the working tree, and never
# runs git itself.
secret_scan() {
    snapshot=$(mktemp -d)
    trap 'rm -rf "$snapshot" "$snapshot.list"' EXIT
    trap 'exit 130' INT TERM
    if [ "$1" = "staged" ]; then
        # Listed to a file first: in a POSIX sh pipe a failing `git diff` would go unnoticed and
        # the scan would pass on an empty snapshot.
        git diff --cached --name-only --diff-filter=ACMR -z >"$snapshot.list"
        git checkout-index --stdin -z --prefix="$snapshot/" <"$snapshot.list"
    elif [ "$1" = "history" ]; then
        sh scripts/export_history.sh "$snapshot"
    else
        git checkout-index --all --prefix="$snapshot/"
    fi
    if ! uv run --quiet python scripts/check_secrets.py "$snapshot"; then
        if [ "$1" = "history" ]; then
            # Fixing the file now does not help: the old commit still holds the value.
            echo "The findings above are in earlier commits (<blob>/path); moving the value into" >&2
            echo ".env now does not remove them. Find the commits with" >&2
            echo "  git log --branches --tags --remotes --find-object=<blob>" >&2
            echo "then revoke the key and rewrite or delete those commits before pushing." >&2
        fi
        exit 1
    fi
    rm -rf "$snapshot" "$snapshot.list"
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
secret_scan history
echo "verify: OK"
