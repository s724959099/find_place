#!/usr/bin/env sh
# Usage: sh scripts/export_history.sh SNAPSHOT_DIR
#
# Writes every file version ever committed on any branch, tag or remote-tracking branch to
# SNAPSHOT_DIR/<blob>/<path>, so scripts/check_secrets.py also sees keys that a later commit
# deleted: once the repository is public, its whole history is. Local-only refs such as the stash
# are left out; they are never pushed. Run from inside the repository.
set -e
out=${1:?usage: sh scripts/export_history.sh SNAPSHOT_DIR}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT TERM
# Listed to files first: in a POSIX sh pipe a failing git command would go unnoticed and the
# scan would pass on an empty snapshot.
git rev-list --objects --branches --tags --remotes HEAD >"$work/objects"
git cat-file --batch-check='%(objecttype) %(objectname) %(rest)' <"$work/objects" >"$work/typed"
while read -r kind blob path; do
    [ "$kind" = blob ] && [ -n "$path" ] || continue
    mkdir -p "$out/$blob/$(dirname "$path")"
    git cat-file blob "$blob" >"$out/$blob/$path"
done <"$work/typed"
