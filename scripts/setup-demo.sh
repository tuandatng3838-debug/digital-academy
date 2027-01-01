#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
python3 -m venv .venv
.venv/bin/python -m pip install -r apps/api/requirements.txt
cd apps/web
npm ci --cache "${TMPDIR:-/tmp}/academy-npm-cache" --no-audit --no-fund
npm run build
