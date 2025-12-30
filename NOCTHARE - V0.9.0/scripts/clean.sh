#!/usr/bin/env sh
set -eu

# Removes local artifacts that bloat the repo / sdists:
# - __pycache__ folders
# - *.pyc files
# - common tooling caches
#
# Usage:
#   ./scripts/clean.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "Cleaning local artifacts under $ROOT"

find "$ROOT" -type d -name "__pycache__" -prune -exec rm -rf {} +
find "$ROOT" -type f -name "*.pyc" -delete

rm -rf .pytest_cache .mypy_cache .ruff_cache build dist || true

echo "Done."


