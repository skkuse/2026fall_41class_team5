#!/usr/bin/env bash
# Browser E2E (dev-header mode, real profile/activity services, tmp DB): two contexts, two users, different Activities.
# Needs playwright: PW_MODULE=/path/to/playwright/index.mjs (and PW_CHROMIUM if its browser isn't installed).
set -euo pipefail
cd "$(dirname "$0")/../../.."
API_PORT="${CP_E2E_API_PORT:-8767}"; WEB_PORT="${CP_E2E_WEB_PORT:-5299}"
TMP="$(mktemp -d)"
export CP_WEB_URL="http://127.0.0.1:$WEB_PORT" CP_DB="$TMP/e2e.sqlite" CP_SHOTS="${CP_SHOTS:-$TMP}"
export CP_ENV=dev CP_AUTH_MODE=dev-header CP_MODE=real
wait_for() { for _ in $(seq 40); do curl -sf "$1" >/dev/null && return 0; sleep 0.5; done; echo "timeout waiting for $1" >&2; return 1; }
for p in "$API_PORT" "$WEB_PORT"; do if lsof -tiTCP:"$p" -sTCP:LISTEN >/dev/null; then echo "port $p is busy" >&2; exit 1; fi; done
VCFG="$PWD/frontend/vite.e2e-pers.tmp.config.ts"
cat >"$VCFG" <<CFG
import base from './vite.config';
export default { ...base, server: { port: $WEB_PORT, strictPort: true, proxy: { '/api': 'http://127.0.0.1:$API_PORT' } } };
CFG
(cd frontend && npx vite --config "$VCFG" --host 127.0.0.1 >"$TMP/web.log" 2>&1 & echo $! >"$TMP/web.pid")
(cd backend && .venv/bin/uvicorn app.main:app --port $API_PORT >"$TMP/api.log" 2>&1 & echo $! >"$TMP/api.pid")
cleanup() { rm -f "$VCFG"; kill "$(cat "$TMP/api.pid")" "$(cat "$TMP/web.pid")" 2>/dev/null || true
  for p in "$API_PORT" "$WEB_PORT"; do lsof -tiTCP:"$p" -sTCP:LISTEN | xargs kill 2>/dev/null || true; done; }
trap cleanup EXIT
wait_for "http://127.0.0.1:$API_PORT/api/v1/health"; wait_for "$CP_WEB_URL/"
(cd frontend/tests/e2e && node personalization-flow.mjs)
echo "PERSONALIZATION E2E OK (tmp: $TMP)"
