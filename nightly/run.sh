#!/bin/sh
set -eu
umask 077
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
python="$root/.venv/bin/python"
if [ ! -x "$python" ]; then
    echo "首次使用请运行 $root/setup.sh" >&2
    exit 1
fi
module=$1
shift
exec "$python" -B "$root/scripts/$module.py" "$@"
