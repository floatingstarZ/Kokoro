#!/usr/bin/env bash
# Run from the generated private lab after the first handoff.
set -euo pipefail
./lab audit
./lab report
./lab board
if [[ -n "${LAB_URL:-}" ]]; then
  node desk/webcheck.cjs
fi
