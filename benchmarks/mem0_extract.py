"""Isolated writer for the public LoCoMo benchmark. Receives no test questions."""

import json, sys, os, time
from pathlib import Path
import mini700_transport as tr
import mini700_capture as wire

os.umask(0o077)
wire.install(tr.experiment)
schema = dict(
    type="object",
    properties={
        "memory": dict(
            type="array",
            items=dict(
                type="object",
                properties={
                    "id": {"type": "string"},
                    "text": {"type": "string"},
                    "linked_memory_ids": dict(type="array", items={"type": "string"}),
                },
                required=["id", "text", "linked_memory_ids"],
                additionalProperties=False,
            ),
        )
    },
    required=["memory"],
    additionalProperties=False,
)


def validate(schema, value):
    assert list(value) == ["memory"] and type(value["memory"]) == list
    for v in value["memory"]:
        assert set(v) == {"id", "text", "linked_memory_ids"} and v["text"].strip()


tr.check_output = validate


def main(dest):
    messages = json.loads((dest / "messages.json").read_bytes())
    assert [x["role"] for x in messages] == ["system", "user"]
    text = "\n\n".join(x["content"] for x in messages)
    n = len(list((dest / "raw" / "add").glob("*"))) + 1
    with wire.capture(dest, "add", n) as folder:
        result = tr.invoke(text, schema, "gpt-6-luna")
        raw = wire.hashes(folder)
        assert set(raw) == {"request", "response"}
        (dest / "result.json").write_text(
            json.dumps(dict(**result, raw=raw, attempt=n), ensure_ascii=False)
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
