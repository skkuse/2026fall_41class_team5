#!/usr/bin/env bash
# Starts API (real mode, file CP_DB) + web, runs generate/save/reload, RESTARTS the API, verifies persistence.
# Needs playwright: PW_MODULE=/path/to/playwright-core/index.mjs (and PW_CHROMIUM if its browser isn't installed).
# Optional: CP_CATALOG_DB=/path/to/catalog.db to run against the real (private) catalog.
set -euo pipefail
cd "$(dirname "$0")/../../.."
API_PORT="${CP_E2E_API_PORT:-8765}"; WEB_PORT="${CP_E2E_WEB_PORT:-5299}"  # not 8000/5173: those may belong to another dev session
TMP="$(mktemp -d)"; export CP_WEB_URL="http://127.0.0.1:$WEB_PORT"; export CP_DB="$TMP/e2e.sqlite" CP_MODE=real CP_SHOTS="${CP_SHOTS:-$TMP}" CP_ENV=dev CP_AUTH_MODE=dev-header
API_PID=""
start_api() { (cd backend && .venv/bin/uvicorn app.main:app --port $API_PORT >"$TMP/api.log" 2>&1 & echo $! >"$TMP/api.pid"); API_PID=$(cat "$TMP/api.pid"); wait_for "http://127.0.0.1:$API_PORT/api/v1/health"; }
stop_api() { [ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null || true; sleep 1; }
VCFG="$PWD/frontend/vite.e2e.tmp.config.ts"  # temporary, removed on exit; only changes the ports
cat >"$VCFG" <<CFG
import base from './vite.config';
export default { ...base, server: { port: $WEB_PORT, strictPort: true, proxy: { '/api': 'http://127.0.0.1:$API_PORT' } } };
CFG
(cd frontend && npx vite --config "$VCFG" --host 127.0.0.1 >"$TMP/web.log" 2>&1 & echo $! >"$TMP/web.pid"); wait_for() { for _ in $(seq 40); do curl -sf "$1" >/dev/null && return 0; sleep 0.5; done; echo "timeout waiting for $1" >&2; cat "$TMP/web.log" "$TMP/api.log" >&2 || true; return 1; }
wait_for "$CP_WEB_URL/"
trap 'rm -f "$VCFG"; stop_api; kill "$(cat "$TMP/web.pid")" 2>/dev/null || true' EXIT
start_api; (cd frontend/tests/e2e && node timetable-flow.mjs generate)
stop_api; start_api; (cd frontend/tests/e2e && node timetable-flow.mjs verify)
echo "E2E OK (screens in $CP_SHOTS)"
