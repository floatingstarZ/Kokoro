#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
export https_proxy=http://127.0.0.1:7890
export http_proxy=http://127.0.0.1:7890
export all_proxy=socks5://127.0.0.1:7890
export PYTHONPATH="${PYTHONPATH:-}:$PWD/src"
PYTHON_BIN="${KOKORO_PYTHON:-$PWD/exps/archive/001_native_codex_tui_wrapper/.venv/bin/python}"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN=python3
fi
exec "$PYTHON_BIN" exps/archive/001_004r_session_storage_capture/web_terminal.py \
  --host "${KOKORO_WEB_HOST:-127.0.0.1}" \
  --port "${KOKORO_WEB_PORT:-8770}" \
  --workspace "${KOKORO_WORKSPACE:-$PWD}" "$@"
