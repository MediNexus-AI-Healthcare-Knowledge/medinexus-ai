#!/usr/bin/env bash
# Rebuild every requirements.txt from its requirements.in. Needs uv: https://docs.astral.sh/uv/
set -euo pipefail
cd "$(dirname "$0")/.."
for service in services/*/; do
  uv pip compile --quiet --universal --python-version 3.13 --no-emit-package medinexus-shared \
    --custom-compile-command "scripts/lock.sh" "${service}requirements.in" -o "${service}requirements.txt" "$@"
done
