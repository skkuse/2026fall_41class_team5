#!/usr/bin/env bash
# Real-auth browser E2E in DEV OUTBOX mode: signup -> verify (code read from the outbox file) -> API restart -> still
# logged in -> logout -> wrong password -> relogin. Isolated API/web ports and tmp DB/outbox. No network, no mail sent.
# Needs playwright: PW_MODULE=/path/to/playwright-core/index.mjs (and PW_CHROMIUM if its browser isn't installed).
set -euo pipefail
cd "$(dirname "$0")/../../.."
API_PORT="${CP_E2E_API_PORT:-8766}"; WEB_PORT="${CP_E2E_WEB_PORT:-5298}"
TMP="$(mktemp -d)"
export CP_WEB_URL="http://127.0.0.1:$WEB_PORT" CP_DB="$TMP/e2e.sqlite" CP_OUTBOX_DIR="$TMP/outbox" CP_SHOTS="${CP_SHOTS:-$TMP}"
export CP_ENV=dev CP_AUTH_MODE=session CP_EMAIL_MODE=outbox CP_E2E_STATE="$TMP/state.json"
API_PID=""
wait_for() { for _ in $(seq 40); do curl -sf "$1" >/dev/null && return 0; sleep 0.5; done; echo "timeout waiting for $1" >&2; cat "$TMP/web.log" "$TMP/api.log" >&2 || true; return 1; }
start_api() { (cd backend && .venv/bin/uvicorn app.main:app --port $API_PORT >"$TMP/api.log" 2>&1 & echo $! >"$TMP/api.pid"); API_PID=$(cat "$TMP/api.pid"); wait_for "http://127.0.0.1:$API_PORT/api/v1/health"; }
stop_api() { lsof -tiTCP:"$API_PORT" -sTCP:LISTEN | xargs kill 2>/dev/null || true; sleep 1; }
for p in "$API_PORT" "$WEB_PORT"; do if lsof -tiTCP:"$p" -sTCP:LISTEN >/dev/null; then echo "port $p is busy" >&2; exit 1; fi; done
VCFG="$PWD/frontend/vite.e2e-auth.tmp.config.ts"  # temporary, removed on exit; only changes the ports
cat >"$VCFG" <<CFG
import base from './vite.config';
export default { ...base, server: { port: $WEB_PORT, strictPort: true, proxy: { '/api': 'http://127.0.0.1:$API_PORT' } } };
CFG
(cd frontend && npx vite --config "$VCFG" --host 127.0.0.1 >"$TMP/web.log" 2>&1 & echo $! >"$TMP/web.pid")
stop_web() { kill "$(cat "$TMP/web.pid")" 2>/dev/null || true; lsof -tiTCP:"$WEB_PORT" -sTCP:LISTEN | xargs kill 2>/dev/null || true; }  # npx forks a child
trap 'rm -f "$VCFG"; stop_api; stop_web' EXIT
wait_for "$CP_WEB_URL/"
start_api
curl -s "http://127.0.0.1:$API_PORT/api/v1/health" | grep -q '"authentication":"session"'
(cd frontend/tests/e2e && node auth-flow.mjs signup)
stop_api; start_api
(cd frontend/tests/e2e && node auth-flow.mjs restart-check && node auth-flow.mjs relogin)
echo "AUTH E2E OK (tmp: $TMP)"
