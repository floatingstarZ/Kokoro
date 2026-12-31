"""Content-keyed local Python runs. Only use reviewed scripts and non-secret arguments."""

import argparse
import fcntl
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / ".kokoro/benchmarks/records/runs"

# Best effort for trusted scripts. This is not an OS sandbox.
BOOT = """
import os, runpy, sys
root=os.getcwd()
def inside(p):
    if not isinstance(p, (str, bytes)) or os.path.commonpath([root, os.path.realpath(os.fsdecode(p))]) != root:
        raise PermissionError("write outside work directory")
def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.posix_spawn")) or event in {"os.system","os.fork"}:
        raise PermissionError("offline run")
    if event == "open" and isinstance(args[0], (str, bytes)) and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
        inside(args[0])
    if event in {"os.link","os.symlink","os.chdir","os.fchdir"}:
        raise PermissionError("link or directory change")
    if event in {"os.rename","os.remove","os.rmdir","os.mkdir","os.chmod","os.chown","os.truncate","os.utime"}:
        inside(args[0])
        if event=="os.rename":
            inside(args[1])
sys.addaudithook(guard)
sys.argv = sys.argv[1:]
sys.path.insert(0,os.path.dirname(os.path.abspath(sys.argv[0])))
runpy.run_path(sys.argv[0],run_name="__main__")
"""


def require(test, message):
    if not test:
        raise ValueError(message)


def encode(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def sha(path):
    require(path.is_file() and path.resolve() == path, f"expected regular file {path}")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def safe(name):
    require(
        isinstance(name, str)
        and name
        and name != "."
        and str(Path(name)) == name
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts,
        "expected canonical relative path",
    )
    return name


def specification(args):
    path = ROOT / safe(args.config)
    require(path.is_file() and path.resolve() == path, "regular config required")
    config = json.loads(path.read_bytes())
    require(isinstance(config, dict), "config object required")
    for k in ("dataset", "model"):
        require(isinstance(config.get(k), str) and config[k].strip(), k + " required")
    require(
        isinstance(config.get("budget"), dict) and config["budget"], "budget required"
    )
    require(type(config.get("seed")) is int, "integer seed required")
    for k in ("inputs", "dependencies", "outputs"):
        names = config.get(k)
        require(
            isinstance(names, list) and (names or k == "dependencies"), k + " required"
        )
        require(len({safe(n) for n in names}) == len(names), "duplicate file")
    require(
        safe(args.script).endswith(".py") and args.timeout > 0,
        "Python script and positive timeout required",
    )
    sources = [args.script, *config["inputs"], *config["dependencies"]]
    require(not set(sources).intersection(config["outputs"]), "output aliases source")
    env = {
        "python": sys.version,
        "executable": sha(Path(sys.executable).resolve()),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": sorted(
            [d.name, d.version] for d in importlib.metadata.distributions() if d.name
        ),
    }
    return {
        "runner": sha(Path(__file__).resolve()),
        "script": args.script,
        "args": args.parameters,
        "timeout": args.timeout,
        "config": config,
        "environment": env,
        "files": {p: sha(ROOT / p) for p in sources},
    }


def receipt(batch, spec):
    return {
        file: sha(batch / file)
        for file in (
            "run.log",
            "manifest.json",
            *("results/" + n for n in spec["config"]["outputs"]),
        )
    }


def reusable(batch, spec):
    try:
        status = json.loads((batch / "status.json").read_bytes())
        return (
            status["state"] == "passed"
            and status["start"] == batch.name
            and status["end"]
            and status["exit"] == 0
            and status["key"] == batch.parent.name
            and (batch / "manifest.json").read_bytes() == encode(spec)
            and receipt(batch, spec) == status["artifacts"]
        )
    except (ValueError, OSError, KeyError, TypeError):
        return False


def execute(batch, spec):
    with tempfile.TemporaryDirectory(dir=batch) as stage:
        work = Path(stage)
        for name, digest in spec["files"].items():
            dest = work / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
            require(sha(dest) == digest, "source changed")
        env = {
            "HOME": stage,
            "TMPDIR": stage,
            "PYTHONHASHSEED": "0",
            "PYTHONNOUSERSITE": "1",
            "HF_HUB_OFFLINE": "1",
            "OMP_NUM_THREADS": "1",
            "TZ": "UTC",
            "LC_ALL": "C",
            "PYTHONUTF8": "1",
            "RUN_CONFIG": encode(spec["config"]).decode(),
        }
        with (batch / "run.log").open("wb") as log:
            outcome = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-P",
                    "-s",
                    "-u",
                    "-c",
                    BOOT,
                    spec["script"],
                    *spec["args"],
                ],
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=spec["timeout"],
                check=False,
            )
        if outcome.returncode == 0:
            for name in spec["config"]["outputs"]:
                output = work / name
                dest = batch / "results" / name
                require(
                    output.is_file()
                    and output.resolve() == output
                    and output.stat().st_size > 0,
                    "missing or empty output: " + name,
                )
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(output, dest)
        return outcome.returncode


def record(folder, spec):
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    batch = folder / stamp
    batch.mkdir(mode=0o700)
    (batch / "manifest.json").write_bytes(encode(spec))
    (batch / "run.log").touch()
    status = {"key": folder.name, "start": stamp, "state": "running", "exit": None}
    path = batch / "status.json"
    path.write_bytes(encode(status))
    try:
        status["exit"] = execute(batch, spec)
        if status["exit"] == 0:
            status["artifacts"] = receipt(batch, spec)
            status["state"] = "passed"
    except subprocess.TimeoutExpired:
        status["error"] = "timeout"
    except (ValueError, OSError) as e:
        status["error"] = str(e)
    finally:
        if status["state"] != "passed":
            status["state"] = "failed"
            status["artifacts"] = {
                p: sha(batch / p) for p in ("manifest.json", "run.log")
            }
        status["end"] = datetime.now(UTC).isoformat()
        tmp = batch / "status.tmp"
        tmp.write_bytes(encode(status))
        tmp.replace(path)
    print(status["state"], batch)
    return int(status["state"] != "passed")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", required=True)
    cli.add_argument("--repeat", action="store_true")
    cli.add_argument("--timeout", type=int, default=300)
    cli.add_argument("script")
    cli.add_argument("parameters", nargs=argparse.REMAINDER)
    args = cli.parse_args()
    spec = specification(args)
    folder = RUNS / hashlib.sha256(encode(spec)).hexdigest()
    require(folder.resolve() == folder, "unsafe run folder")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(
        os.open(folder / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "rb+"
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        require(
            all(
                sha(ROOT / name) == expected for name, expected in spec["files"].items()
            ),
            "inputs changed while waiting",
        )
        if not args.repeat:
            for batch in sorted(folder.glob("*Z"), reverse=True):
                if reusable(batch, spec):
                    print("reused", batch)
                    return 0
        return record(folder, spec)


if __name__ == "__main__":
    sys.exit(main())
