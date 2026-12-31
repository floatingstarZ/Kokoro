"""Organizer projection and read-only MEME replay. Only the driver touches the timeline."""

from copy import deepcopy
from dataclasses import dataclass

from .audit import DOMAINS, check_episode, overlap, pair_key, profile, timestamp
from .sources import (
    CACHE,
    GATED,
    LOCK,
    PHASES,
    SUITE,
    VARIANT,
    audit_items,
    decode,
    encode,
    episodes,
    require,
    save,
    sha,
)

PILOT = CACHE / "pilot"
SEED = "meme/pilot/1/"


def choose(rows, exposed):
    """Pilot only. Select one previously public episode per domain × after-question count."""
    result = []
    for domain in DOMAINS:
        for n in (6, 7, 8):
            pool = [
                e
                for e in rows
                if e["domain"] == domain
                and e["episode_id"] in exposed
                and len(e["after_questions"]["questions"]) == n
            ]
            require(pool, f"empty pilot stratum: {domain}/{n}")
            result.append(
                min(pool, key=lambda e: sha((SEED + e["episode_id"]).encode()))
            )
    return result


@dataclass
class Driver:
    events: list
    blind: dict
    history: dict

    def replay(self, memory):
        """Return {qid: context}. The memory sees only writes and the current question."""
        contexts = {}
        history = []
        snapshot = None
        for event in self.events:
            op = event["op"]
            if op == "reset":
                memory.reset()
                history, snapshot = [], None
            elif op == "write":
                s = event["session"]
                history.extend(
                    [
                        [m["content"], m["role"], timestamp(s["timestamp"])]
                        for m in s["conversation"]
                    ]
                )
                memory.ingest_session(deepcopy(s))
                snapshot = None
            elif op == "finalize":
                snapshot = event["user"]
                require(
                    history == self.history[snapshot], "write order or prefix drift"
                )
                memory.finalize_ingest()
            else:
                require(op == "query", "unknown replay event")
                key = event["id"]
                case = self.blind[key]
                require(
                    key not in contexts and snapshot == case["user"],
                    "repeated query or wrong snapshot",
                )
                text = memory.retrieve(case["retrieval"])
                require(isinstance(text, str), "retrieval must return text")
                contexts[key] = text
        require(contexts.keys() == self.blind.keys(), "missing queries")
        return contexts

    def files(self):
        return {
            "events.jsonl": b"".join(encode(event) for event in self.events),
            "blind.json": encode(self.blind),
            "history.json": encode(self.history),
        }


def project(rows, *, namespace):
    """Project validated, whole episodes to one blinded driver and one private scoring key."""
    require(
        rows and len(rows) == len({e["episode_id"] for e in rows}),
        "empty or duplicate episodes",
    )
    driver, gold = Driver([], {}, {}), {}
    for ep in rows:
        check_episode(ep)
        eid = ep["episode_id"]
        cursor, turns, pre = 0, [], {}
        driver.events.append({"op": "reset"})
        for phase in PHASES:
            block = ep[phase + "_questions"]
            # The source index includes the final visible session.
            end = block["position_after_session"] + 1
            while cursor < end:
                s = ep["sessions"][cursor]
                messages = [
                    {"role": m["role"], "content": m["content"]}
                    for m in s["conversation"]
                ]
                session = {
                    "session_id": f"s{cursor:04d}",
                    "timestamp": s["timestamp"],
                    "conversation": messages,
                }
                driver.events.append({"op": "write", "session": session})
                turns.extend(
                    [
                        [m["content"], m["role"], timestamp(s["timestamp"])]
                        for m in messages
                    ]
                )
                cursor += 1
            snap = sha(encode([namespace, "snapshot", eid, phase]))[:24]
            require(snap not in driver.history, "snapshot collision")
            driver.history[snap] = list(turns)
            driver.events.append({"op": "finalize", "user": snap})
            for i, q in enumerate(block["questions"]):
                key = sha(encode([namespace, "query", eid, phase, i]))[:24]
                require(key not in driver.blind, "question collision")
                driver.blind[key] = {
                    "user": snap,
                    "query": q["question"],
                    "retrieval": q["question"],
                    "meta": {"query_timestamp": timestamp(block["timestamp"])},
                    "none": "",
                }
                driver.events.append({"op": "query", "id": key})
                pair = pair_key(q)
                if phase == "before":
                    pre[pair] = key
                gate = (
                    pre[pair] if phase == "after" and q["task_type"] in GATED else None
                )
                gold[key] = {
                    "episode": eid,
                    "phase": phase,
                    "index": i,
                    "task": q["task_type"],
                    "hop": q.get("hop"),
                    "entity_values": deepcopy(q["entity_values"]),
                    "before_id": gate,
                }
    return driver, gold


def pilot(*, verify=False):
    exposed = {r["episode"] for r in audit_items()}
    rows = episodes()
    chosen = choose(rows, exposed)
    selected = [e["episode_id"] for e in chosen]
    spec = LOCK["sources"][SUITE]
    namespace = [spec["revision"], VARIANT, SEED]
    driver, gold = project(chosen, namespace=namespace)
    files = driver.files()
    manifest = {
        "status": "pilot-only",
        "ids": sorted(driver.blind),
        "sha256": {k: sha(v) for k, v in files.items()},
    }
    for name, data in files.items():
        save(PILOT / "driver" / name, data, verify=verify)
    save(PILOT / "driver/manifest.json", encode(manifest), verify=verify)
    save(PILOT / "private/gold.json", encode(gold), verify=verify)
    summary = {
        "status": "pilot-only",
        "variant": VARIANT,
        "version": SUITE,
        "revision": spec["revision"],
        "source_sha256": spec["files"][f"meme_{VARIANT}.json"]["sha256"],
        "seed": SEED,
        "episode_ids": selected,
        "exposed_pool": len(exposed),
        "selection": "public-audit episodes, minimum sha256(seed + episode_id) by domain and after count 6/7/8",
        "profile": profile(chosen),
        "overlap": overlap(rows, chosen),
        "driver_sha256": sha(encode(manifest)),
        "gold_sha256": sha(encode(gold)),
    }
    save(PILOT / "private/selection.json", encode(summary), verify=verify)
    return summary


def load_driver(root, *, expected):
    """Load an isolated driver directory with a receipt from the organizer."""
    data = (root / "manifest.json").read_bytes()
    require(sha(data) == expected, "driver manifest drift")
    manifest = decode(data)

    def read(name):
        data = (root / name).read_bytes()
        require(sha(data) == manifest["sha256"][name], f"driver drift: {name}")
        return data

    driver = Driver(
        [decode(line) for line in read("events.jsonl").splitlines()],
        decode(read("blind.json")),
        decode(read("history.json")),
    )
    require(sorted(driver.blind) == manifest["ids"], "pilot coverage")
    return driver
