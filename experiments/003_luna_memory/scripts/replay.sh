#!/bin/sh
# Replay with pinned local inputs. Only --live can start a paid model call.
set -eu
if [ "$#" -ne 3 ] && [ "$#" -ne 5 ]; then
  echo "usage: replay.sh S.json public.jsonl output [--live BGE_DIR]" >&2
  exit 2
fi
umask 077
here=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
root=$(CDPATH='' cd -- "$here/../.." && pwd)
export PYTHONPATH="$root/src"
python=${PYTHON:-python3}
data=$1
public=$2
out=$3
history="$here/historical.json"
shift 3
live=
if [ "$#" -eq 2 ]; then
  [ "$1" = "--live" ] && [ -d "$2" ] || { echo 'missing BGE weights' >&2; exit 2; }
  live=--live
  set -- --weights "$2"
else
  [ -d "$out/rank" ] || { echo "missing local cache" >&2; exit 1; }
fi
"$python" -B "$here/audit.py" "$data" "$public" "$history" "$out" $live
"$python" -B "$here/study.py" "$data" "$history" "$out" "$@" $live
"$python" -B "$here/controls.py" "$data" "$history" "$out" $live
"$python" -B "$here/controls.py" "$data" "$history" "$out" --selectors $live
for r in 2 3; do
  "$python" -B "$here/study.py" "$data" "$history" "$out" --repeat "$r" $live
  "$python" -B "$here/controls.py" "$data" "$history" "$out" --repeat "$r" --selectors $live
done
# Label-informed diagnostics run separately and never supply candidates to preceding jobs.
"$python" -B "$here/controls.py" "$data" "$history" "$out" --diagnostics $live
"$python" -B "$here/inspect_case.py" "$data" "$out" --positions
"$python" -B "$here/summarize.py" "$out" --verify-cache --out "$out/summary.json"
