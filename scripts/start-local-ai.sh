#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT/runtime/local-ai"; cd "$DIR"
printf '%s  %s\n' '061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a' 'Qwen3-1.7B-Q8_0.gguf' 'c6d9e1fc078b2e0de8321f014c93356b2495ccc4522482e255e5f45b161c4fe5' 'llama-b13876-bin-ubuntu-x64.tar.gz' | sha256sum -c -
# Re-extract the verified release to ensure the binary matches the pinned archive.
tar -xzf llama-b13876-bin-ubuntu-x64.tar.gz
exec ./llama-b13876/llama-server -m Qwen3-1.7B-Q8_0.gguf --offline --host 127.0.0.1 --port 18749 -c 2048 -np 1 -ngl 0 -t 3 --no-webui --log-disable --reasoning off
