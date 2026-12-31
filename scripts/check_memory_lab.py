"""Check the running loopback service and a synthetic packet from the same checkout."""
import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from kokoro.memory import retrieval
from kokoro.runtime import PROJECT, space_dir
from kokoro.web.launcher import control


def main():
    root = Path(__file__).resolve().parents[1]
    state = space_dir(root)
    if PROJECT != root or state != root / ".kokoro/state":
        raise SystemExit("Unexpected project or state directory")
    url, info = control(state)
    if not url or info.get("code") != str(root) or not info.get("runner"):
        raise SystemExit("Start this checkout with scripts/memory-lab start")
    base = url.partition("#")[0].rstrip("/")
    if base != "http://127.0.0.1:8786":
        raise SystemExit("Unexpected research port")
    http = build_opener(ProxyHandler({}))
    req = Request(base + "/api", json.dumps(dict(action="web-version", cwd=str(root))).encode(),
                  {"Content-Type": "application/json", "X-KoKoRo": "1", "X-Space-Key": info.get("access", "")})
    with http.open(req, timeout=3) as response:
        build = json.load(response)
    if build.get("backend_match") is not True:
        raise SystemExit("Backend files changed or unavailable. Restart the research service when idle.")
    with http.open(base, timeout=3) as response:
        if "<title>KoKoRo · Space</title>" not in response.read().decode():
            raise SystemExit("Expected KoKoRo Web interface")
    source = Path(retrieval.__file__).resolve()
    if source != root / "src/kokoro/memory/retrieval.py":
        raise SystemExit("Unexpected retrieval module")
    sample = retrieval.Record(1, "星舟例会在白桦厅", "user", "2026", "example")
    packet, trace = retrieval.packet([sample], "星舟", [[1]])
    if "白桦厅" not in packet["candidates"]["A"]["text"] or trace["A"]["ids"] != [1]:
        raise SystemExit("Unexpected synthetic evidence")
    print(f"Web PID {info['pid']} · {build['version']} · backend {build['startup']} · {root}")
    print(f"Startup Git {build['git']} · isolated packet OK · {source}")


if __name__ == "__main__":
    main()
