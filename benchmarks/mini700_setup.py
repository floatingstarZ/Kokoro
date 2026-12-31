"""Install only the public calibration manifest and choice schema if missing."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / ".kokoro/benchmarks"


def ensure(path, data):
    if path.exists():
        if json.loads(path.read_text()) != data:
            raise ValueError(f"Existing configuration differs: {path.name}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    ensure(
        BASE / "alignment/manifest.json",
        json.loads((HERE / "mini700_dev.json").read_text()),
    )
    schema = json.loads(
        json.loads((HERE / "reader03_profile.json").read_text())["output_schema"]
    )
    key = hashlib.sha256(
        json.dumps(
            schema, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()
    ensure(BASE / "reader02/schemas" / (key + ".json"), schema)
