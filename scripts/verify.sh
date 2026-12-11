#!/usr/bin/env bash
# 린트, 테스트, 계약 일치, 프론트엔드 빌드를 한 번에 확인한다.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "== backend lint/format/test"; (cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/python -m pytest -q)
echo "== contract drift"; backend/.venv/bin/python scripts/export_contracts.py --check
echo "== frontend"; (cd frontend && npm run gen:types >/dev/null && git diff --exit-code src/lib/api-types.gen.ts && npm run format:check && npm run typecheck && npm test && npm run build)
echo "ALL GREEN"
