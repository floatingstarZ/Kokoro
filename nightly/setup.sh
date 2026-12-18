#!/bin/sh
set -eu
cd "$(dirname "$0")"
python=${PYTHON:-python3}
if ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo 'KoKoRo 需要 Python 3.11 或更新版本。可用 PYTHON=python3.12 ./nightly/setup.sh 指定。' >&2
    exit 1
fi
"$python" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
