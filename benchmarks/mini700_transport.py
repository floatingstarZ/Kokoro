"""Structured Codex App Server requests in the isolated Reader 03 C profile."""

import json, tempfile, time
from pathlib import Path
from types import SimpleNamespace
from reader03 import experiment, profile, profile_options, require


def check_output(schema, response):
    require(
        isinstance(response, dict) and set(response) == set(schema["required"]),
        "fields",
    )
    for k, v in response.items():
        if k == "correct":
            require(type(v) == bool, "bool")
        elif k == "score":
            require(type(v) in (int, float) and v in (0, 0.5, 1), "grade")
        elif k == "choice":
            require(
                type(v) == str and v.strip().lower().strip("(). ") in list("abcd"),
                "choice",
            )
        else:
            require(isinstance(v, str) and (k == "reasoning" or v.strip()), "text")


def invoke(prompt, schema, model):
    arm = "C"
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
        p.update(model=model, output_schema=json.dumps(schema))
        profile_options.validate(p)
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
                        if x["turn"]["status"] != "completed":
                            why = str(x["turn"].get("error", "")).lower()
                            raise ValueError(
                                next(
                                    (
                                        k
                                        for k in (
                                            "429",
                                            "rate limit",
                                            "usage limit",
                                            "quota",
                                            "overloaded",
                                            "503",
                                            "502",
                                            "unauthorized",
                                            "invalid schema",
                                        )
                                        if k in why
                                    ),
                                    "turn failed",
                                )
                            )
                        require(
                            len(answers) == 1
                            and usage
                            and usage[-1]["inputTokens"] > 0,
                            "answer or usage",
                        )
                        response = json.loads(answers[0])
                        check_output(schema, response)
                        return dict(
                            status="ok",
                            output=response,
                            usage=usage[-1],
                            items=items,
                            meta=log,
                            seconds=round(time.monotonic() - start, 3),
                        )
                time.sleep(0.025)
            raise TimeoutError("time limit")
        finally:
            c.disconnect()
