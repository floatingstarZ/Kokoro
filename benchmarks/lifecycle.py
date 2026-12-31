"""Inspect frozen lifecycle inputs. Only drift instances are model-facing."""

import argparse
import json
import tarfile
from collections import Counter
from decimal import Decimal

from check import HERE, LOCK, digest, read, require, rows
from lab_sources import BASE, offline, save
from mini import fingerprint
from panels import load, ordered, stratified

ROOT = BASE / "lifecycle"
TAX = "filing_status age spouse_age blind spouse_blind itemized number_of_dependents amounts other_amounts"
AMOUNTS = "wage_tip_compensation ordinary_dividends qualified_dividends federal_income_tax_withheld foreign_tax_credit gross_receipts total_expenses total_social_security_wages"
AIR = "checked_bags operating_carrier passengers route status_benefits"


def fields(data, allowed, omit=()):
    keys = set(allowed.split())
    require(set(data) - set(omit) <= keys, "unexpected field in frozen case")
    return {k: data[k] for k in sorted(keys) if k in data}


def visible(domain, x):
    if domain == "tax":
        case = fields(x, TAX, ["case_id"])
        case["amounts"] = fields(x["amounts"], AMOUNTS)
    else:
        case = fields(x, AIR, ["booking_id"])
        case["checked_bags"] = [
            fields(
                b,
                "bag_id eligible_passenger_ids outside_dimensions_in presenting_passenger_id weight_lb",
            )
            for b in x["checked_bags"]
        ]
        case["passengers"] = [
            fields(p, "cabin passenger_id ticket_price") for p in x["passengers"]
        ]
        case["route"] = fields(x["route"], "destination direction origin tariff_region")
    return case


def drift(lock):
    frozen = load("drift") / "benchmarks"
    panel = {}
    answers = {}
    public = {}
    for domain in ("tax", "airline-v2"):
        folder = frozen / f"rulearena-{domain}" / "frozen"
        tasks = [r for r in read(folder / "tasks.json") if r["split"] == "C"]
        selected = stratified(((r["stratum"], r["id"]) for r in tasks), 3, domain)
        panel[domain] = selected
        require(len({r["id"] for r in tasks}) == len(tasks) == 120, "task coverage")
        if domain == "tax":
            gold = read(folder / "gold_and_counterfactuals.json")
        else:
            require(
                {"R0", "R1"} <= read(folder / "manuals.json").keys(),
                "missing rule version",
            )
        for r in tasks:
            key = r["id"]
            if key not in selected[r["stratum"]]:
                continue
            case = visible(domain, r["instance"])
            token = fingerprint([domain, case])
            require(
                token not in public and key not in json.dumps(case),
                "duplicated or unmasked case",
            )
            public[token] = {"token": token, "domain": domain, "instance": case}
            values = (
                [gold[key][v]["total_tax_owed"] for v in ("TY0", "TY1")]
                if domain == "tax"
                else [r["oracle_totals"][v]["gold"] for v in ("R0", "R1")]
            )
            a, b = (Decimal(str(x)) for x in values)
            require(a.is_finite() and b.is_finite(), "invalid reference")
            answers[token] = (domain, r["stratum"], a, b)
    require(
        len(answers) == 18 and fingerprint(panel) == lock["drift"],
        "drift lock mismatch",
    )
    return [public[k] for k in ordered(public, "lifecycle-v1")], answers


def forget(lock):
    prefix = "agentforgetbench-" + LOCK["forget"]["revision"] + "/benchmarks/synthetic/"
    plans = []
    panel = {}
    with tarfile.open(load("forget") / "release.tar.gz") as archive:
        for world in ("api", "factual", "remap"):
            name = world + "_dev.json"
            config = json.load(archive.extractfile(prefix + name))
            require(
                config["world"] == world
                and config["T"] == 500
                and config["top_k"] == 5
                and config["granularity"] == "token"
                and config["seeds"] == [0, 1, 2],
                name,
            )
            panel[name] = config["seeds"]
            for seed in config["seeds"]:
                plans.append(
                    {
                        "configuration": name,
                        "seed": seed,
                        "steps": config["T"],
                        "capacity": config["capacity"],
                        "top_k": config["top_k"],
                    }
                )
    require(fingerprint(panel) == lock["forget"], "forget lock mismatch")
    return plans


def score(predictions, answers):
    votes = {}
    for r in predictions:
        require(
            set(r) == {"token", "total"}
            and r["token"] in answers
            and r["token"] not in votes,
            "invalid submission",
        )
        value = r["total"]
        require(
            value is None
            or (type(value) in (float, int) and Decimal(str(value)).is_finite()),
            "invalid total",
        )
        votes[r["token"]] = None if value is None else Decimal(str(value))
    require(votes.keys() == answers.keys(), "missing cases, submit null for failures")
    result = {}
    for token, (domain, group, old, new) in answers.items():
        tally = result.setdefault(domain + "-" + group, Counter())
        value = votes[token]
        tally["n"] += 1
        tally["current"] += int(value == new)
        tally["old_only"] += int(old != new and value == old)
        tally["failed"] += int(value is None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions")
    args = parser.parse_args()
    offline()
    lock = read(HERE / "mini-v1.lock.json")
    require(lock["base"] == digest(HERE / "2026-12.lock.json"), "base lock mismatch")
    cases, answers = drift(lock["samples"])
    plans = forget(lock["samples"])
    changed = Counter(
        f"{domain}-{group}-{'change' if old != new else 'stable'}"
        for domain, group, old, new in answers.values()
    )
    fake = [{"token": k, "total": float(v[2])} for k, v in answers.items()]
    stale = score(fake, answers)
    require(
        sum(c["old_only"] for c in stale.values()) == 6
        and sum(c["current"] for c in stale.values()) == 12,
        "old-value fixture drift",
    )
    save(ROOT / "drift-inputs.json", cases)
    save(ROOT / "forget-runner-only.json", plans)
    print(
        "drift",
        len(cases),
        dict(changed),
        "forget",
        len(plans),
        "runner configurations",
    )
    if args.predictions:
        from pathlib import Path

        print(json.dumps(score(rows(Path(args.predictions)), answers), sort_keys=True))


if __name__ == "__main__":
    main()
