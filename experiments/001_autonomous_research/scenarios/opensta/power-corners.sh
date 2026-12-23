#!/usr/bin/env bash
# Run on the host against the isolated OpenSTA guest. Keep each pair of reports.
set -euo pipefail
root=${LAB_ROOT:?set LAB_ROOT}
mkdir -p "$root/workspace/runs"
output=$(mktemp -d "$root/workspace/runs/power-corners.XXXXXXXX")
printf '%s\n' "$output"
"$root/linux" "cd /mnt/sta/runs/${output##*/} && bash -se" <<'GUEST'
set -euo pipefail
ulimit -c 0
fast=/mnt/sta/code/test/nangate45/Nangate45_fast.lib
slow=/mnt/sta/code/test/nangate45/Nangate45_slow.lib
sta="$HOME/build/sta"
sha256sum "$sta" "$fast" "$slow" > SHA256SUMS
git -C /mnt/sta/code rev-parse HEAD > source.txt
git -C /mnt/sta/code status --short >> source.txt
cat >top.v <<'EOF'
module top(input a, output y);
  INV_X1 u_inv (.A(a), .ZN(y));
endmodule
EOF
cat >run.tcl <<EOF
read_liberty $fast
read_liberty $slow
read_verilog top.v
link_design top
create_clock -name clk -period 10 [get_ports a]
define_scene fast -liberty NangateOpenCellLibrary_fast
define_scene slow -liberty NangateOpenCellLibrary_slow
set_power_activity -global -activity 0.2 -duty 0.5
report_power -scene fast -instances u_inv -digits 9
report_power -scene slow -instances u_inv -digits 9
puts "POWER_CORNERS_TCL_COMPLETE"
EOF
python3 - "$slow" <<'PY'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text()
start = text.index("  cell (INV_X1)")
depth = 0
for i in range(text.index("{", start), len(text)):
    depth += (text[i] == "{") - (text[i] == "}")
    if depth == 0:
        Path("missing.lib").write_text(text[:start] + text[i + 1:])
        break
else:
    sys.exit("Incomplete INV_X1 definition")
PY
sed "s|$slow|missing.lib|" run.tcl > missing.tcl
sha256sum run.tcl missing.tcl top.v missing.lib >> SHA256SUMS
for name in run missing; do
  status=0
  "$sta" -no_init -exit "$name.tcl" > "$name.log" 2>&1 || status=$?
  echo "$status" > "$name.exit"
  echo "$name exit $status"
  if [[ "$name" == run ]]; then
    test "$status" = 0
    grep -q POWER_CORNERS_TCL_COMPLETE run.log
    test "$(grep -c 'u_inv' run.log)" -ge 2
  fi
done
exit "$status"
GUEST
