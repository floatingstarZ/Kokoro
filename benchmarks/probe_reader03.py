"""Local test fixture with no login. Record counts only, never provider payloads."""

import sys
import json
import reader03 as r

sys.path[:0] = [str(r.REPO / "tests/network"), str(r.ROOT / "extras")]
from profile_native_checks import NativeProfiles


def probe():
    case = NativeProfiles()
    data = {}
    try:
        case.setUp()
        for a in r.MODES:
            p = dict(r.profile(a), auth="auto")
            name = "Test" + a
            case.s.action(dict(action="create", name=name, profile=p))
            body = case.send(name, "dummy-" + a)
            data[a] = dict(
                roles=[item.get("role") for item in body["input"]],
                tools=len(body.get("tools", [])),
                instructions=bool(body.get("instructions")),
                schema=body.get("text", {}).get("format", {}).get("schema") == r.SCHEMA,
            )
            print(a, data[a])
        r.require(
            data["C"]["roles"] == ["user"] and not data["C"]["instructions"],
            "isolation",
        )
        r.require(
            all(not x["tools"] and x["schema"] for x in data.values()),
            "tools or schema",
        )
        r.save(r.ROOT / "probe.json", data)
    finally:
        case.doCleanups()


if __name__ == "__main__":
    probe()
