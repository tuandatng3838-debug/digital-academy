#!/usr/bin/env bash
# Prepare a Linux x86_64/CPython 3.12 demo bundle on a connected development machine.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
OUT="${1:-$ROOT/runtime/offline-bundle}"; mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
if [ -n "$(find "$OUT" -mindepth 1 -maxdepth 1 -print -quit)" ]; then echo "Output directory must be empty" >&2; exit 2; fi
if [ "$OUT" = "$ROOT" ]; then echo 'Choose a separate output directory' >&2; exit 2; fi
mkdir -p "$OUT/wheelhouse" "$OUT/source"
python3 -m pip download --no-cache-dir --only-binary=:all: --require-hashes -r apps/api/requirements-linux-py312.lock -d "$OUT/wheelhouse"
# The archive contains tracked source only, not runtime data or AI weights.
git archive HEAD | tar -xf - -C "$OUT/source"
(cd apps/web; npm ci --cache "${TMPDIR:-/tmp}/academy-npm-cache" --no-audit --no-fund; npm run build)
mkdir -p "$OUT/source/apps/web/dist"; cp -a apps/web/dist/. "$OUT/source/apps/web/dist/"
(cd "$OUT"; find source wheelhouse -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
