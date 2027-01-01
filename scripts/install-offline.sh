#!/usr/bin/env bash
# Run in a transferred offline bundle; no package index, no external requests.
set -euo pipefail
BUNDLE="$(cd "${1:?Usage: install-offline.sh /path/to/bundle}" && pwd)"
(cd "$BUNDLE"; sha256sum -c SHA256SUMS >/dev/null)
python3 -m venv "$BUNDLE/source/.venv"
"$BUNDLE/source/.venv/bin/python" -m pip install --no-index --no-cache-dir --find-links "$BUNDLE/wheelhouse" --require-hashes -r "$BUNDLE/source/apps/api/requirements-linux-py312.lock"
"$BUNDLE/source/.venv/bin/python" -m pip check
printf 'Offline demo installed. See source/docs/demo/RUNBOOK.md.\n'
