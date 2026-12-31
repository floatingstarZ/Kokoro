"""Matched App Server prompt ablation. Offline unless --run is passed."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import reader02 as prev
from matrix_reader import digest, read, require, save, sha

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
ROOT = prev.ROOT.parent / "reader03"
sys.path.insert(0, str(REPO / "src"))
from kokoro.core import experiment, profiles, profile_options

MODES = {
    "A": ("native", "native"),
    "B": ("native", "developer"),
    "C": ("none", "developer"),
}
SCHEMA = read(next((prev.ROOT / "schemas").glob("*.json")))
PLAN = sha((HERE / "READER03_PLAN.md").read_bytes())


def profile(arm):
    mode, role = MODES[arm]
    p = dict(
        profiles.TOOL_FREE,
        history="fresh",
        tools=mode,
        prompt_role=role,
        default_prompt="",
        auth="file",
        shell_tool="off",
        unified_exec="off",
        hooks="off",
        output_schema=json.dumps(SCHEMA),
    )
    profile_options.validate(p)
    return p


def invoke(arm, prompt):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "auth"
        home.mkdir()
        (home / "auth.json").symlink_to(Path.home() / ".codex/auth.json")
        space = SimpleNamespace(
            home=home,
            port=0,
            skills=root / "skills",
            database=root / "empty.db",
            cwd=root,
        )
        p = profile(arm)
        agent = dict(profile=p, memory=False, thread=None, sid="trial")
        c = experiment.start(space, agent)
        try:
            opts = experiment.options(space, agent, c)
            result = c.request("thread/start", opts)
            log = experiment.manifest(agent, opts, result, c)
            require(
                log["model"] == p["model"]
                and log["effort"] == p["effort"]
                and log["ephemeral"]
                and log["isolated"] == (arm == "C"),
                "model or isolation",
            )
            require(
                not log["skills"] and not log["mcp"] and not log["memory"],
                "unexpected capabilities",
            )
            require(
                log["base"] == log["developer"] == (None if arm == "A" else ""),
                "prompt settings",
            )
            tid = log.pop("thread")
            log.pop("profile")
            usage = []
            handle = c._handle_server_message

            def observe(e):
                x = e.get("params", {})
                if (
                    e["method"] == "thread/tokenUsage/updated"
                    and x.get("threadId") == tid
                ):
                    usage.append(x["tokenUsage"]["total"])
                handle(e)

            c._handle_server_message = observe
            start = time.monotonic()
            turn = c.request(
                "turn/start",
                dict(
                    threadId=tid,
                    input=[dict(type="text", text=prompt)],
                    **experiment.turn_options(p),
                ),
            )["turn"]["id"]
            items = []
            answers = []
            while time.monotonic() - start < 150:
                c.drain()
                while not c.events.empty():
                    e = c.events.get_nowait()
                    require("id" not in e, "server request")
                    x = e["params"]
                    if x.get("threadId") != tid:
                        continue
                    if e["method"] == "item/completed":
                        item = x["item"]
                        items.append(item["type"])
                        require(
                            item["type"]
                            in ("agentMessage", "userMessage", "reasoning"),
                            "unexpected item",
                        )
                        if item["type"] == "agentMessage" and item.get("phase") in (
                            None,
                            "final_answer",
                        ):
                            answers.append(item["text"])
                    if e["method"] == "turn/completed" and x["turn"]["id"] == turn:
                        require(x["turn"]["status"] == "completed", "turn failed")
                        require(
                            len(answers) == 1
                            and usage
                            and usage[-1]["inputTokens"] > 0,
                            "answer or usage",
                        )
                        response = json.loads(answers[0])
                        require(
                            list(response) == ["choice"]
                            and response["choice"] in list("abcdABCD"),
                            "invalid choice",
                        )
                        return dict(
                            status="ok",
                            choice=response["choice"].lower(),
                            usage=usage[-1],
                            items=items,
                            meta=log,
                            seconds=round(time.monotonic() - start, 3),
                        )
                time.sleep(0.025)
            raise TimeoutError("time limit")
        finally:
            c.disconnect()


def tasks():
    ids, all_tasks = prev.inputs()
    old = read(prev.ROOT / "answers.json")
    for i, k in enumerate(ids):
        arms = [(a, h) for a in MODES for h in ["R2", "R4"]]
        for a, h in arms[i % 6 :] + arms[: i % 6]:
            _, _, q, c, t = next(x for x in all_tasks if x[:2] == (k, h))
            prompt = t.format(query=q, context=c)
            prior = read(prev.ROOT / "reader" / (old[k][h]["key"] + ".json"))
            require(
                sha(prompt.encode()) == prior["spec"]["input"]
                and prior["spec"]["schema"] == SCHEMA,
                "prompt drift",
            )
            yield (
                dict(
                    arm=a,
                    context=h,
                    qid=k,
                    input=sha(prompt.encode()),
                    profile=digest(profile(a)),
                    plan=PLAN,
                ),
                prompt,
            )


def job(task, run):
    spec, prompt = task
    path = ROOT / "calls" / (digest(spec) + ".json")
    if not path.exists():
        require(run, "missing trial")
        path.parent.mkdir(exist_ok=True)
        lock = path.with_suffix(".lock")
        lock.touch(exist_ok=False)
        try:
            attempts = []
            for _ in range(2):
                try:
                    attempts.append(invoke(spec["arm"], prompt))
                    break
                except Exception as e:
                    attempts.append(
                        dict(
                            status="failed",
                            error=type(e).__name__,
                            code=str(e)[:70]
                            if isinstance(e, ValueError)
                            else "transport",
                        )
                    )
            save(path, dict(spec=spec, attempts=attempts, sha=digest(attempts)))
        finally:
            lock.unlink()
    rec = read(path)
    require(rec["spec"] == spec and digest(rec["attempts"]) == rec["sha"], "hash")
    r = rec["attempts"][-1]
    require(r["status"] == "ok", str(r))
    print(
        spec["qid"][:8],
        spec["arm"],
        spec["context"],
        r["usage"]["inputTokens"],
        flush=True,
    )
    return rec


def main(run):
    jobs = list(tasks())
    files = [
        Path(__file__),
        HERE / "reader02.py",
        Path(experiment.__file__),
        Path(profiles.__file__),
        Path(profile_options.__file__),
        REPO / "src/kokoro/codex/client.py",
    ]
    manifest = dict(
        plan=PLAN,
        versions={f.name: sha(f.read_bytes()) for f in files},
        cli=prev.a.m.CLI,
        profiles={a: profile(a) for a in MODES},
        tasks=[j[0] for j in jobs],
    )
    if run:
        require(
            subprocess.check_output(["codex", "--version"], text=True).strip()
            == manifest["cli"],
            "cli",
        )
        if not (ROOT / "manifest.json").exists():
            save(
                ROOT / "manifest.json",
                dict(manifest, start=datetime.now().astimezone().isoformat()),
            )
    f = read(ROOT / "manifest.json")
    print(f.pop("start"), flush=True)
    require(manifest == f, "manifest")
    with ThreadPoolExecutor(4) as pool:
        data = list(pool.map(lambda task: job(task, run), jobs))
    require(len(data) == 72, "coverage")
    prev.a.frozen(ROOT / "receipt.json", dict(count=len(data), evidence=digest(data)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", action="store_true")
    main(ap.parse_args().run)
