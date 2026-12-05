#!/usr/bin/env bash
# Builds the submission ZIP from the committed tree only (git archive), so .env, .venv,
# data/ and node_modules/ can never be included.
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-../opswarden-submission.zip}"
git archive --format=zip --prefix=opswarden/ -o "$out" HEAD
echo "wrote $out ($(du -h "$out" | cut -f1))"
unzip -l "$out" | grep -E "\.env$|\.venv/|node_modules/|^.*data/" && { echo "ERROR: excluded path found"; exit 1; } || echo "check: no .env / .venv / node_modules / data in archive"
