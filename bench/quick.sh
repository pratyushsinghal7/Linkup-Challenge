#!/usr/bin/env bash
# Fast iteration loop: run OUR agent on the ~150-question practice set, grade, compare with Exa's
# saved answers. Exa is never re-run.  Usage: bench/quick.sh <combo> [tag] [concurrency]
#   bench/quick.sh sonnet-opus-hybrid try1
set -euo pipefail
cd "$(dirname "$0")/.."
COMBO=${1:?combo, e.g. sonnet-opus-hybrid}; TAG=${2:-practice}; CONC=${3:-12}
uv run python bench/run.py --tasks bench/tasks_practice.csv --systems linkup --efforts medium \
  --combos "$COMBO" --tag "$TAG" --results results_v3 --concurrency "$CONC" | tail -3
uv run python bench/judge.py --results results_v3 | grep "judge cost"
uv run python bench/compare.py "linkup_medium_${COMBO}_${TAG}"
