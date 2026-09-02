#!/usr/bin/env bash
set -euo pipefail

KOKORO_SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
KOKORO_PROJECT_ROOT=$(cd "$KOKORO_SCRIPT_DIR/.." && pwd)
export PYTHONPATH="$KOKORO_PROJECT_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
exec "${KOKORO_CAPTURE_PYTHON:-python3}" -m kokoro.infra.trajectory.stack "$@"
