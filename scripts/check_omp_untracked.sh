#!/usr/bin/env sh
# Fails when Git tracks or has staged anything under .omp/ (local agent notes never go to Git).
# Run from inside the repository to check; `git ls-files` lists the index, so staged files count.
set -e
tracked=$(git ls-files -- .omp)
if [ -n "$tracked" ]; then
    echo "$tracked"
    echo "verify: .omp/ files must stay out of Git (git rm --cached them)" >&2
    exit 1
fi
