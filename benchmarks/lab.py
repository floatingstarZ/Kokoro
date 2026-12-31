"""Single entry to the research lab. Only the explicit fetch stage uses the network."""

import argparse
import subprocess
import sys
import time
from datetime import UTC, datetime

from check import HERE, LOCK, digest
from lab_sources import BASE, save
from panels import OUT, L, S


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "stage",
        choices=(
            "fetch",
            "check",
            "quick",
            "panels",
            "compare",
            "replay",
            "verify",
            "all",
        ),
    )
    cli.add_argument("--run", default="trial1")
    cli.add_argument("--repeat")
    cli.add_argument("--timeout", type=int, default=1200, help="seconds per command")
    args = cli.parse_args()
    if (
        args.timeout <= 0
        or not args.run.isalnum()
        or (args.repeat and (not args.repeat.isalnum() or args.run == args.repeat))
    ):
        cli.error("positive timeout and distinct alphanumeric run identifiers required")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    folder = BASE / "checks" / stamp
    report = {
        "stage": args.stage,
        "start_utc": stamp,
        "status": "running",
        "steps": [],
        "code": {
            p.name: digest(p)
            for p in sorted(HERE.iterdir())
            if p.suffix in (".py", ".json", ".txt")
        },
    }

    def step(name, *params):
        target = HERE / (name + ".py")
        cmd = [sys.executable, "-B", str(target), *params]
        print(name, *params, flush=True)
        t = time.monotonic()
        log = folder / f"{len(report['steps']):02}-{name}.log"
        row = {"name": name, "args": params}
        report["steps"].append(row)
        save(folder / "status.json", report)
        with log.open("wb") as f:
            try:
                outcome = subprocess.run(
                    cmd,
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    cwd=HERE.parent,
                    timeout=args.timeout,
                    check=False,
                )
                row["status"] = outcome.returncode
            except subprocess.TimeoutExpired:
                row["status"] = "timeout"
        row.update(seconds=round(time.monotonic() - t, 3), sha256=digest(log))
        if row["status"] != 0:
            raise SystemExit(f"failed: {log}")
        return log.read_text().strip().splitlines()[-1]

    print(folder, flush=True)
    try:
        stage = args.stage
        if stage == "fetch":
            step("check", "--fetch", *LOCK)
            step("mini", "samples", "--fetch")
            step("lab_sources", "--fetch", "all")
        if stage in ("check", "all"):
            step("check")
            step("lab_sources")
            step("mini", "samples")
            step("admissions")
            step("verify_methods")
        if stage in ("quick", "all"):
            report["mini"] = step("mini", "run")
            report["recent"] = step("recent", "--quick")
        if stage in ("panels", "all"):
            step("mini", "samples")
            for name in ("blind", "paired", "qa", "namr", "lifecycle"):
                step(name)
            step("verify_qa")
            step("verify_lab")
            small = step("recent", "--quick")
            full = step("recent")
            step("verify_recent", full, small)
        if stage in ("compare", "all"):
            step("components", args.run)
            if args.repeat:
                step("components", args.repeat)
        if stage == "replay":
            for size in ("s", "m"):
                step("reproduce", "--size", size)
            step("mini", "calibrate")
        if stage in ("verify", "compare", "all"):
            step("verify_methods", args.run, *([args.repeat] if args.repeat else []))
            step(
                "comparison",
                args.run,
                *(["--repeat", args.repeat] if args.repeat else []),
            )
            report["components"] = str(BASE / "runs" / args.run / "summary.json")
        if stage in ("replay", "verify", "all"):
            if all((OUT / (s + ".json")).exists() for s in (S, L)):
                step("verify_mini", report.get("mini") or step("mini", "run"))
            else:
                report["calibration"] = "missing; use replay for full-pool parity"
        report["status"] = "passed"
    finally:
        if report["status"] == "running":
            report["status"] = "failed"
        save(folder / "status.json", report)
    print("OK", folder / "status.json")


if __name__ == "__main__":
    main()
