#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
if [ "$#" -eq 0 ]; then
    set -- web open
elif [ "$1" = tui ] || [ "$1" = --tui ]; then
    shift
    set -- web tui "$@"
elif [ "$1" = nightly ]; then
    shift
fi
if [ "${1-}" = web ]; then
    shift
    exec "$root/nightly/.venv/bin/python" -B "$root/src/kokoro_web.py" "$@"
fi
exec "$root/nightly/run.sh" launch "$@"
