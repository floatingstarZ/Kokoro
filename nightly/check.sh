#!/bin/sh
set -eu
cd "$(dirname "$0")"
python=.venv/bin/python
if [ ! -x "$python" ]; then
    echo '请先运行 nightly/setup.sh' >&2
    exit 1
fi
case "$*" in
    ''|--native|--soak) ;;
    *) echo 'usage: nightly/check.sh [--native|--soak]' >&2; exit 2 ;;
esac
"$python" -B -m unittest discover -s tests -v
if [ "$*" = --soak ]; then
    export KOKORO_SOAK=1
fi
if [ -n "$*" ]; then
    for backend in cli app-server; do
        KOKORO_TEST_MODE="$backend" "$python" -Bu tests/native_smoke.py
    done
fi
