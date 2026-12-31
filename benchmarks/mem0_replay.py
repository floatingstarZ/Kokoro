"""Rebuild ephemeral Mem0 stores using cached extractions only. Offline, no judge."""

import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch
from importlib.metadata import version
import mem0_140 as sdk


def reproduce(uid, tmp):
    # Copy only saved extraction calls. No original Qdrant files or search hits.
    origin = sdk.OUT / uid
    saved = sdk.read(origin / "search.json")
    expected = {}
    for p in sorted(origin.glob("[0-9][0-9]")):
        dest = tmp / uid / p.name
        dest.mkdir(parents=True)
        for name in ["messages.json", "result.json"]:
            shutil.copyfile(p / name, dest / name)
        expected[p.name] = sdk.read(p / "stored.json")
    with patch.object(sdk, "OUT", tmp):
        sdk.process(uid)
    for key, row in expected.items():
        assert sdk.read(tmp / uid / key / "stored.json") == row, (uid, key)
    actual = sdk.read(tmp / uid / "search.json")
    assert saved.keys() == actual.keys()
    for k, v in saved.items():
        a = v["hits"]
        b = actual[k]["hits"]
        assert len(a) == len(b)
        for x, y in zip(a, b):
            assert x["memory"] == y["memory"] and x["created_at"] == y["created_at"], (
                uid,
                k,
            )
            assert abs(x["score"] - y["score"]) < 1e-6
    return len(expected), len(saved)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--ids", nargs="+")
    ids = args.parse_args().ids or list(sdk.read(sdk.PANEL / "history.json"))
    sdk.offline()
    with TemporaryDirectory(dir=sdk.OUT) as tmp:
        results = {uid: reproduce(uid, Path(tmp)) for uid in ids}
        if len(ids) == 10:
            with patch.object(sdk, "OUT", Path(tmp)):
                sdk.render()
            assert sdk.read(sdk.OUT / "context.json") == sdk.read(
                Path(tmp) / "context.json"
            )
        print("offline Mem0 replay", version("mem0ai"), json.dumps(results))


if __name__ == "__main__":
    main()
