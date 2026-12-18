#!/bin/sh
set -eu
cd "$(dirname "$0")/../../.."
export https_proxy=http://127.0.0.1:7890
export http_proxy=http://127.0.0.1:7890
export all_proxy=socks5://127.0.0.1:7890
exec "${KOKORO_PYTHON:-$PWD/exps/archive/001_native_codex_tui_wrapper/.venv/bin/python}" \
  exps/archive/001_native_codex_tui_wrapper/tui_wrapper.py \
  --workspace "${KOKORO_WORKSPACE:-$PWD}" "$@"
