"""Run research integration checks without spending model credits."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from kokoro import cli
from kokoro.core import research, research_methods, research_view


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_offline_cli_and_no_overwrite(self):
        path = self.root / "offline"
        with patch.object(research, "ask", side_effect=AssertionError), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["research", "--out", str(path)]), 0)
            with self.assertRaises(SystemExit):
                cli.main(["research", "--out", str(path)])
        data = json.loads((path / "report.json").read_text())
        self.assertEqual(set(data["scores"]), {"baseline", "fixed", "adaptive", "transfer", "note"})
        self.assertIn("放弃", (path / "index.html").read_text())
        self.assertTrue((path / "frozen.json").is_file())
        self.assertEqual(data, research.experiment(self.root / "repeat"))

    def test_bad_proposal_does_not_mean_abstain(self):
        with patch.object(research, "ask", return_value=[("true", {}), (None, {"error": "timeout"})]):
            result = research.experiment(self.root / "bad", 1, 2)
        team = [r for r in result["runs"] if r["arm"] == "team"]
        self.assertEqual([r["status"] for r in team], ["failed", "failed"])
        self.assertEqual(result["policies"]["team"], result["policies"]["baseline"])

    def test_compatible_null_preserves_ids(self):
        rows = [{"evidence": [{"id": "null"}]}, {"evidence": [{"id": "a"}]}]
        parse = research_methods._parse
        with self.assertRaises(ValueError):
            parse('["null","null"]', rows)
        self.assertEqual(parse('["null","null"]', rows, normalize=True), ["null", None])
        for text in ("[]", "[true,null]", '["unknown",null]'):
            with self.assertRaises(ValueError):
                parse(text, rows, normalize=True)

    def test_methods_need_explicit_opt_in(self):
        with self.assertRaises(SystemExit):
            cli.main(["research", "--write-methods"])

    def test_next_editor_receives_winning_method_only(self):
        prompts_seen = []

        def mock(directory, prompts, model, count):
            for prompt in prompts:
                prompts_seen.append((directory.name, prompt))
                if directory.name.startswith("propose"):
                    value = {"policy": "<script>", "method": "learned method"}
                else:
                    items = json.loads(prompt.splitlines()[-1])
                    self.assertTrue(all(set(i) == {"question", "evidence"} for i in items))
                    value = [None for _ in items]
                    if directory.name == "start":
                        value = [i["evidence"][0]["id"] for i in items]
                    if directory.name == "holdout":
                        self.assertTrue((directory.parent / "frozen.json").exists())
                yield json.dumps(value), {}

        with patch.object(research_methods, "ask", mock):
            result = research_methods.experiment(self.root / "open", 2, 1, "fake")
        second = next(prompt for stage, prompt in prompts_seen if stage == "propose-2")
        self.assertIn("learned method", second)
        self.assertIn("winner", result["scores"])
        self.assertNotIn("<script>", research_view.render(result))

    def test_methods_do_not_force_adoption_on_tie(self):
        def mock(directory, prompts, model, count):
            for prompt in prompts:
                if directory.name.startswith("propose"):
                    yield '{"method":"test","policy":"nothing"}', {}
                else:
                    yield json.dumps([None] * len(json.loads(prompt.splitlines()[-1]))), {}

        with patch.object(research_methods, "ask", mock):
            result = research_methods.experiment(self.root / "tie", 2, 1, "fake")
        self.assertIn("challenger", result["scores"])
        self.assertTrue(all(not h["retained"]["policy"] for h in result["history"]))
