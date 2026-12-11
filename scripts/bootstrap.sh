#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --data-dir) DATA_DIR="${2:?--data-dir requires a path}"; shift 2 ;;
    -h|--help) echo "usage: scripts/bootstrap.sh [--data-dir RAW_DATA_DIR]"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

if command -v uv >/dev/null 2>&1; then
  (cd "$ROOT/backend" && uv venv --python 3.12 .venv && uv pip install -p .venv/bin/python -r requirements-dev.txt)
else
  python3 -m venv "$ROOT/backend/.venv"
  "$ROOT/backend/.venv/bin/python" -m pip install -r "$ROOT/backend/requirements-dev.txt"
fi
(cd "$ROOT/frontend" && npm ci)

if [[ -n "$DATA_DIR" ]]; then
  if [[ -d "$DATA_DIR/everytime_db" ]]; then
    CATALOG_SRC="$DATA_DIR/everytime_db"
  else
    CATALOG_SRC="$DATA_DIR"
  fi
  "$ROOT/backend/.venv/bin/python" "$ROOT/tools/ingest/ingest_catalog.py" --src "$CATALOG_SRC" --out "$ROOT/private_data"
fi

# Without --data-dir nothing is written to private_data/: the app and the tests treat any
# private_data/catalog.db as the real catalog, and the app has built-in demo courses.
# An existing catalog is hidden from verify.sh so the run stays deterministic.
(cd "$ROOT" && CP_CATALOG_DB="$ROOT/.bootstrap-no-private-catalog.db" scripts/verify.sh)
