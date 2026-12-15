#!/usr/bin/env sh
# Usage: sh scripts/export_history.sh SNAPSHOT_DIR
#
# Writes every file version ever committed on any branch or tag to SNAPSHOT_DIR/<blob>/<path>,
# so scripts/check_secrets.py also sees keys that a later commit deleted: once the repository is
# public, its whole history is. Run from inside the repository.
set -e
out=$1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# Listed to files first: in a POSIX sh pipe a failing git command would go unnoticed and the
# scan would pass on an empty snapshot.
git rev-list --objects --all >"$work/objects"
git cat-file --batch-check='%(objecttype) %(objectname) %(rest)' <"$work/objects" >"$work/typed"
while read -r kind blob path; do
    [ "$kind" = blob ] && [ -n "$path" ] || continue
    mkdir -p "$out/$blob/$(dirname "$path")"
    git cat-file blob "$blob" >"$out/$blob/$path"
done <"$work/typed"
