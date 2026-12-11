#!/usr/bin/env bash
# Start backend (Fake mode by default) + frontend. Ctrl-C stops both.
#   scripts/dev.sh           REAL auth (CP_AUTH_MODE=session): sign up with a @skku.edu address; the verification
#                            mail is written to backend/.outbox/*.json (no mail is sent; the file holds the code).
#   scripts/dev.sh --demo    local DEMO mode (CP_AUTH_MODE=dev-header, CP_ENV=dev): X-Dev-User header, demo-user /
#                            demo-admin seeded, MOCK login. Spoofable by design: never expose this server.
#                            Shows the campus-life screens (beta) by default, with real services on
#                            backend/beta.sqlite. CP_BETA=0 scripts/dev.sh --demo gives the previous screens.
# Real mode per feature: CP_TIMETABLE_MODE=real scripts/dev.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export CP_ENV="${CP_ENV:-dev}"
# Other ports for a second copy: CP_API_PORT=8012 CP_WEB_PORT=5183 scripts/dev.sh (the web proxy follows the API port).
export CP_API_PORT="${CP_API_PORT:-8000}"
export CP_API_URL="${CP_API_URL:-http://127.0.0.1:$CP_API_PORT}"
if [ "${1:-}" = "--demo" ]; then
  export CP_AUTH_MODE=dev-header
  export CP_BETA="${CP_BETA:-1}"
  export VITE_CP_BETA="${VITE_CP_BETA:-$CP_BETA}"
  if [ "$CP_BETA" = "1" ]; then
    export CP_MODE="${CP_MODE:-real}"
    export CP_DB="${CP_DB:-$PWD/backend/beta.sqlite}"
  fi
  echo "[dev] screens: $([ "$CP_BETA" = "1" ] && echo 'campus life (beta)' || echo 'official'), DB: ${CP_DB:-in memory}" >&2
  echo "[dev] DEMO auth: X-Dev-User header accepted (CP_ENV=$CP_ENV). Local use only." >&2
else
  export CP_AUTH_MODE="${CP_AUTH_MODE:-session}"
  export CP_DB="${CP_DB:-$PWD/backend/dev.sqlite}"  # accounts + sessions survive restarts (gitignored *.sqlite)
  echo "[dev] REAL auth (session). Verification mails: backend/.outbox/ . Admin: scripts/auth_admin.py promote <email>" >&2
fi
(cd backend && .venv/bin/uvicorn app.main:app --reload --port "$CP_API_PORT") &
BE=$!
trap 'kill $BE 2>/dev/null' EXIT
cd frontend && npm run dev
