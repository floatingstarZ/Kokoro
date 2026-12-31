"""Enable or stop native Hindsight in this checkout, never the upstream Space."""

import argparse
import hashlib
import json
import os
import signal
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

if __package__:
    from .runtime import MODELS, ROOT, select_model
else:
    from runtime import MODELS, ROOT, select_model

sys.path.insert(0, str(ROOT / "src"))
from kokoro.memory import hindsight as hs, thoughts, workspace


def owners():
    with closing(sqlite3.connect((hs.SPACE / "state/space.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        for (sid,) in db.execute(
            "SELECT sid FROM agents WHERE memory IS NOT NULL AND owner_sid IS NULL AND closed_at IS NULL AND profile IS NULL"
        ):
            folder = hs.SPACE / "state/memory" / sid
            if (folder / "graph.db").is_file():
                yield folder


def stage_quality(home):
    assets = ROOT / ".kokoro/benchmarks/lab/assets/rerank"
    lock = json.loads((ROOT / "benchmarks/extensions.lock.json").read_text())["rerank"]
    if lock["repo"] != "onnx-community/bge-reranker-v2-m3-ONNX":
        raise ValueError("Unexpected reranker")
    target = home / "reranker"
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        local = target if target.exists() else Path(tmp) / "model"
        local.mkdir(exist_ok=True)
        for src, dest in (("onnx/model_quantized.onnx", "model.onnx"), ("tokenizer.json", "tokenizer.json")):
            if not target.exists():
                shutil.copyfile(assets / src, local / dest)
            with (local / dest).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != lock["files"][src]:
                    raise ValueError("Reranker asset failed verification")
        if not target.exists():
            (local / "config.json").write_text(json.dumps({"model_type": "xlm-roberta"}))
            local.rename(target)
    (home / "quality").touch()


def stop_observer():
    pid = hs.HOME / "thoughts.pid"
    if not pid.is_file():
        return
    number = int(pid.read_text())
    cmd = subprocess.run(["ps", "-p", str(number), "-o", "args="], text=True, capture_output=True)
    if str(ROOT / "scripts/hindsight/live.py") not in cmd.stdout:
        return
    os.kill(number, signal.SIGTERM)
    for _ in range(150):
        if not pid.exists():
            return
        time.sleep(.1)
    raise RuntimeError("Observer still shutting down")


def select_observer(model):
    if model not in thoughts.MODELS:
        raise ValueError("unsupported local model")
    if not any(thoughts.enabled(folder) for folder in owners()):
        raise SystemExit("Enable Thoughts first.")
    # Keep the mode enabled throughout. Never redirect a live session to the cloud.
    path = hs.HOME / "thoughts-model.json"
    previous = thoughts.local_model()
    if model != thoughts.LEGACY_MODEL and not (hs.HOME / "ollama-local/ollama").is_file():
        raise SystemExit("Install the private Ollama runtime first.")

    def activate(name):
        stop_observer()
        with tempfile.TemporaryDirectory(dir=hs.HOME) as temp:
            tmp = Path(temp) / "model"
            tmp.write_text(json.dumps(dict(space=(hs.SPACE / "id").read_text().strip(), model=name)))
            tmp.replace(path)
        watcher("on")
        if thoughts.signal_worker("model") != name:
            raise RuntimeError("Observer model mismatch")

    try:
        activate(model)
    except (OSError, RuntimeError, SystemExit):
        activate(previous)
        raise


def watcher(action):
    path = hs.HOME / "thoughts.json"
    if action == "off":
        path.unlink(missing_ok=True)
        stop_observer()
        print("Thoughts disabled. Previous recall mode restored.")
        return
    folders = [f for f in owners() if hs.binding(f) is not None]
    if not folders or not hs.request(folders[0], "status", timeout=2):
        raise SystemExit("Enable and start Hindsight first")
    if action == "on":
        try:
            thoughts.signal_worker("ping")
        except OSError:
            thoughts.launch()
        for _ in range(180):
            try:
                if thoughts.signal_worker("ping") == "ready":
                    break
            except OSError:
                pass
            time.sleep(.25)
        else:
            raise SystemExit("Thoughts watcher unavailable. Mode unchanged.")
        with tempfile.TemporaryDirectory(dir=hs.HOME) as temp:
            tmp = Path(temp) / "config"
            tmp.write_text(json.dumps(dict(space=(hs.SPACE / "id").read_text().strip(), autoInject="thoughts")))
            tmp.replace(path)
    try:
        state = thoughts.signal_worker("ping")
        running_model = thoughts.signal_worker("model") if state == "ready" else None
    except OSError:
        state, running_model = "offline", None
    print(dict(thoughts=thoughts.enabled(folders[0]), watcher=state, model=running_model, selected=thoughts.local_model(), owners=len(folders)))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["enable", "sync", "status", "disable", "restart", "quality", "basic", "migrate-m3", "model", "thoughts-on", "thoughts-off", "thoughts-status", "thoughts-model"]
    )
    parser.add_argument(
        "model", nargs="?", choices=(*MODELS, *thoughts.MODELS),
        help="Set the memory LLM for all current and future Hindsight banks in this Space and restart. "
             "luna uses cloud inference on private memory content. qwen uses local Ollama.",
    )
    parser.add_argument("--recent", type=int, default=0, choices=range(0, 11))
    args = parser.parse_args()
    if args.action == "thoughts-model":
        if args.model not in thoughts.MODELS:
            parser.error("Specify one of " + ", ".join(thoughts.MODELS))
        return select_observer(args.model)
    if (args.action == "model") != (args.model is not None) or (args.model and args.model not in MODELS):
        parser.error("Use control.py model {luna,qwen} to switch the Space-wide model")
    if args.action.startswith("thoughts-"):
        return watcher(args.action.split("-")[1])
    if args.action == "disable" and (hs.HOME / "thoughts.json").is_file():
        watcher("off")
    if args.action in ("quality", "basic"):
        if args.action == "quality":
            stage_quality(hs.HOME)
        else:
            (hs.HOME / "quality").unlink(missing_ok=True)
        print("Selected", args.action, "for the next Hindsight service start.")
        return
    enabled = hs.HOME / "enabled.json"
    if args.action == "model":
        if not enabled.is_file() or not any(hs.binding(folder) is not None for folder in owners()):
            raise SystemExit("Enable Hindsight in this Space first.")
        select_model(hs.HOME, args.model)
        args.action = "restart"
    if args.action == "migrate-m3":
        from m3 import verify
        verify(hs.HOME)
        if not enabled.is_file() or (hs.HOME / "data-m3").exists():
            raise SystemExit("Requires an enabled MiniLM bank. Existing databases preserved.")
    if args.action in ("disable", "restart", "migrate-m3"):
        if args.action == "disable" and enabled.exists():
            enabled.replace(hs.HOME / "disabled.json")
        pidfile = hs.HOME / "service.pid"
        if pidfile.exists():
            pid = int(pidfile.read_text())
            cmd = subprocess.run(["ps", "-p", str(pid), "-o", "args="], text=True, capture_output=True)
            if str(ROOT / "scripts/hindsight/service.py") in cmd.stdout:
                os.kill(pid, signal.SIGTERM)
                for _ in range(200):
                    if not pidfile.exists():
                        break
                    time.sleep(0.1)
                else:
                    raise SystemExit("Stopped accepting new work. Service still shutting down.")
        if args.action == "disable":
            print("Hindsight disabled. Local banks retained.")
            return
        if args.action == "migrate-m3":
            try:
                subprocess.run([hs.HOME / "env/bin/python", "-I", "-B",
                                Path(__file__).with_name("migrate_m3.py").resolve(), "--apply"], check=True)
            finally:
                # On a failed clone the old database is still selected.
                subprocess.run([sys.executable, "-B", Path(__file__).resolve(), "sync"], check=True)
            return
    if args.action == "enable" and not enabled.exists():
        if not (hs.HOME / "env/bin/python").is_file() or not (hs.HOME / "data/PG_VERSION").is_file():
            raise SystemExit("Prepare the isolated Hindsight runtime first.")
        start = {}
        for folder in owners():
            with closing(workspace.connect(folder, readonly=True)) as db:
                start[folder.name] = max(
                    0, db.execute("SELECT coalesce(max(id),0) FROM node").fetchone()[0] - args.recent
                )
        tmp = hs.HOME / "enable.pending"
        tmp.write_text(json.dumps(dict(space=(hs.SPACE / "id").read_text().strip(), start=start)))
        tmp.replace(enabled)
    for folder in owners():
        if hs.binding(folder) is None:
            print("Disabled")
            continue
        if args.action in ("enable", "sync", "restart"):
            hs.request(folder, "sync")
            for _ in range(360):
                if hs.SOCKET.exists():
                    break
                time.sleep(0.25)
        report = hs.request(folder, "status", timeout=2) if hs.SOCKET.exists() else None
        if not report:
            raise SystemExit("Hindsight is offline")
        if args.model and report.get("memory_llm") != MODELS[args.model]:
            raise SystemExit("Hindsight did not load the selected model")
        print(report)


if __name__ == "__main__":
    main()
