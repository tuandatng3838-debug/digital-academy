#!/usr/bin/env bash
# Pinned, Linux x86_64 CPU-only prototype artifacts. No external inference.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT/runtime/local-ai"
mkdir -p "$DIR"; cd "$DIR"
MODEL=Qwen3-1.7B-Q8_0.gguf
ARCHIVE=llama-b13876-bin-ubuntu-x64.tar.gz
if [ ! -f "$MODEL" ]; then curl --fail --location --show-error --retry 2 'https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/90862c4b9d2787eaed51d12237eafdfe7c5f6077/Qwen3-1.7B-Q8_0.gguf' -o "$MODEL.part"; mv "$MODEL.part" "$MODEL"; fi
if [ ! -f "$ARCHIVE" ]; then curl --fail --location --show-error --retry 2 'https://github.com/ggml-org/llama.cpp/releases/download/b13876/llama-b13876-bin-ubuntu-x64.tar.gz' -o "$ARCHIVE.part"; mv "$ARCHIVE.part" "$ARCHIVE"; fi
printf '%s  %s\n' '061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a' "$MODEL" 'c6d9e1fc078b2e0de8321f014c93356b2495ccc4522482e255e5f45b161c4fe5' "$ARCHIVE" | sha256sum -c -
tar -xzf "$ARCHIVE"
