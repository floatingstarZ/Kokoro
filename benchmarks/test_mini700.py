"""Model-free checks. All generated receipts are temporary fixtures."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import mini700_report as report
import mini700_capture as capture
import mini700_io as io
import mini700_run as run
import mini700_verify as verify
from mini700_data import LOCK, OUT, SUITES, digest, read, save, sha


class Tests(unittest.TestCase):
    def test_ceiling(self):
        with self.assertRaisesRegex(ValueError, "16"):
            run.batch(Path("unused"), {}, 17, True)

    def test_original_frames(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            client = Mock()
            frames = capture.Frames(client, root)
            request = json.dumps(
                dict(
                    method="turn/start",
                    params=dict(
                        threadId="t",
                        input=[dict(text="x")],
                        model="test",
                        effort="high",
                        outputSchema={},
                    ),
                ),
                indent=2,
            )
            response = json.dumps(
                dict(
                    method="item/completed",
                    params=dict(
                        threadId="t",
                        item=dict(type="agentMessage", text='{"choice": "a"}'),
                    ),
                ),
                indent=4,
            )
            client.recv.side_effect = [
                json.dumps(
                    dict(
                        method="item/completed",
                        params=dict(item=dict(type="reasoning")),
                    )
                ),
                response,
            ]
            frames.send(request)
            frames.recv()
            self.assertFalse((root / "response.json").exists())
            self.assertEqual(frames.recv(), response)
            self.assertEqual((root / "request.json").read_text(), request)
            self.assertEqual((root / "response.json").read_text(), response)
            attempt = dict(
                frames=capture.hashes(root), status="ok", output=dict(choice="a")
            )
            spec = dict(input=sha(b"x"), model="test", effort="high", schema={})
            io.verify_frames(root, attempt, spec)
            (root / "response.json").write_text(response + " ")
            with self.assertRaises(ValueError):
                io.verify_frames(root, attempt, spec)

    def test_retry_and_tamper(self):
        with tempfile.TemporaryDirectory() as name:
            base = Path(name)
            spec = {
                "model": "test",
                "schema": {"required": ["choice"]},
                "input": sha(b"x"),
            }
            k = digest(spec)
            jobs = {k: (spec, "x")}
            with self.assertRaises(ValueError):
                run.batch(base, jobs, 2, False)
            with (
                patch.object(run.subprocess, "check_output", return_value=run.a.m.CLI),
                patch.object(
                    run,
                    "invoke",
                    side_effect=[
                        TimeoutError(),
                        dict(status="ok", output={"choice": "d"}),
                    ],
                ) as invoke,
            ):
                run.batch(base, jobs, 2, True)
                run.batch(base, jobs, 2, False)
                run.batch(base, jobs, 2, True)
                self.assertEqual(invoke.call_count, 2)
                path = base / "calls" / (k + ".json")
                saved = read(path)
                saved["attempts"][-1]["output"]["choice"] = "a"
                save(path, saved)
                with self.assertRaises(ValueError):
                    run.batch(base, jobs, 2, False)

    def test_missing_judge_input(self):
        with (
            tempfile.TemporaryDirectory() as name,
            patch.object(run, "OUT", Path(name)),
        ):
            with self.assertRaises(FileNotFoundError):
                next(run.judge_jobs())
            save(Path(name) / "answers.json", {"digest": "bad", "rows": []})
            with self.assertRaises(ValueError):
                next(run.judge_jobs())

    def test_fixture(self):
        # Exercise both stages and the independent verifier against real templates,
        # using a synthetic in-memory responder, never the real invocation function.
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for s in SUITES:
                (root / s).symlink_to(OUT / s, target_is_directory=True)
            with (
                patch.object(run, "OUT", root),
                patch.object(verify, "OUT", root),
                patch.object(run.subprocess, "check_output", return_value=run.a.m.CLI),
                patch.object(run, "invoke", side_effect=fake),
            ):
                run.run("infer", 8, True, "test")
                run.run("judge", 8, True, "test")
            with patch.object(verify, "OUT", root):
                result = verify.verify("test")
                self.assertEqual(result["methods"]["none"]["cells"]["beam"], 50)
                self.assertEqual(result["methods"]["upstream"]["gain"], 0)
                self.assertEqual(result["judge"]["references"], 3 * (420 + 343))
                self.assertLess(
                    result["judge"]["unique"], result["judge"]["references"]
                )
                self.assertEqual(result["panel"], digest(read(LOCK)))
                (root / "judge-v1").symlink_to(
                    root / "judge-test", target_is_directory=True
                )
                with (
                    patch.object(report, "OUT", root),
                    patch.object(report, "HERE", root / "benchmarks"),
                ):
                    report.render()
                    self.assertEqual(
                        len(
                            (root / "research/memory/Notes/Mini700-v1.csv")
                            .read_text()
                            .splitlines()
                        ),
                        2101,
                    )
            # Deleting a synthetic receipt after sealing must never start another call.
            next((root / "judge-test/calls").glob("*.json")).unlink()
            with patch.object(run, "OUT", root), patch.object(run, "invoke") as stub:
                with self.assertRaises(ValueError):
                    run.run("judge", 4, True, "test")
                stub.assert_not_called()


def fake(prompt, schema, model):
    fields = dict(
        choice="d",
        answer="test fixture",
        reasoning="",
        score=0.5,
        reason="test",
        correct=False,
    )
    return dict(
        status="ok",
        output={k: fields[k] for k in schema["required"]},
        usage=dict(inputTokens=1, outputTokens=1, totalTokens=2),
        seconds=1,
        items=["agentMessage"],
        meta=dict(
            model=model,
            base="",
            developer="",
            isolated=True,
            ephemeral=True,
            effort="high",
            memory=False,
            skills=[],
            mcp=[],
        ),
    )


if __name__ == "__main__":
    unittest.main()
