"""Use the frozen RAW-RAG pipeline with a strict JSON cache comparison."""

import json
from unittest.mock import patch

import rawrag560 as raw
from rawrag140 import freeze


def checked_freeze(path, obj):
    if path.name == "spec.json" and raw.safe(path).is_file():
        # raw.run puts a tuple in blind_history. JSON arrays decode to lists.
        # Require the original bytes and signature before comparing Python types.
        original = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        raw.require(path.read_bytes() == original.encode(), "RAW spec bytes changed")
        raw.require(raw.sha(raw.read(path)) == raw.sha(obj), "RAW spec digest changed")
        raw.require(obj["blind_history"] == raw.PINS[obj["suite"]], "panel drift")
        obj = {**obj, "blind_history": list(obj["blind_history"])}
    return freeze(path, obj)


if __name__ == "__main__":
    with patch.object(raw, "freeze", checked_freeze):
        raw.main()
