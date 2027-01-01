#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROFILE="${1:-}"
case "$PROFILE" in office) HOST=127.0.0.1; PORT=18081; AI_MODE="${ACADEMY_OFFICE_AI_MODE:-disabled}" ;; lms) HOST=127.0.0.2; PORT=18082; AI_MODE="${ACADEMY_LMS_AI_MODE:-fixture}" ;; *) echo 'Usage: scripts/start-demo.sh office|lms' >&2; exit 2;; esac
: "${ACADEMY_DEMO_PASSWORD:?Set a synthetic demo password of at least 10 characters in your shell (do not commit it).}"
BASE="$ROOT/runtime/$PROFILE"
mkdir -p "$BASE"
export ACADEMY_PROFILE="$PROFILE" ACADEMY_DEPLOYMENT_ID="demo-$PROFILE" ACADEMY_DEMO=1
export ACADEMY_DATABASE_URL="sqlite:///$BASE/academy.db" ACADEMY_STORAGE_ROOT="$BASE/files" ACADEMY_ORIGIN="http://$HOST:$PORT" ACADEMY_AI_MODE="$AI_MODE"
cd "$ROOT/apps/api"
exec "$ROOT/.venv/bin/python" -m uvicorn app.main:create_app --factory --host "$HOST" --port "$PORT"
