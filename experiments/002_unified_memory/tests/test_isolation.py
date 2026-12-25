"""统一记忆的黑盒测试。每个用例从独立的空目录开始。"""

import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mem

ALICE, BOB, CAROL = "a" * 32, "b" * 32, "c" * 32
PROJECT, OTHER = "云港", "银沙"
TOPIC = "封面配色"


class IsolationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "memory"
        self.root.mkdir()
        self.turn = 0

    @contextmanager
    def session(self, sid, project=PROJECT, text="整理手册"):
        self.turn += 1
        with mem.Memory(self.root, sid, project) as memory:
            memory.input(f"turn-{self.turn}", text)
            yield memory

    def publish(self, sid, color, project=PROJECT, **options):
        with self.session(sid, project) as writer:
            writer.call(
                "remember",
                {
                    "text": f"封面配色选用{color}",
                    "visibility": "shared",
                    "topic": TOPIC,
                    **options,
                },
            )

    def read(self, sid, project=PROJECT, query=TOPIC):
        with self.session(sid, project) as reader:
            result = reader.call("recall", {"query": query})
        self.assertIsInstance(result, str)
        return result

    def test_only_explicit_summary_is_visible_to_peers(self):
        with self.session(ALICE, text="封面配色的原稿藏在月桂阁") as writer:
            writer.call("remember", {"text": "封面配色的草图藏在海棠院"})
            writer.call(
                "remember",
                {
                    "text": "封面配色选用青瓷绿",
                    "visibility": "shared",
                    "topic": TOPIC,
                },
            )

        self.assertIn("月桂阁", self.read(ALICE, query="原稿"))
        self.assertIn("海棠院", self.read(ALICE, query="草图"))
        self.assertIn("青瓷绿", self.read(BOB))
        for query in (TOPIC, "原稿", "草图", "青瓷绿"):
            with self.subTest(query=query):
                result = self.read(BOB, query=query)
                self.assertNotIn("月桂阁", result)
                self.assertNotIn("海棠院", result)

    def test_private_number_is_resolved_for_the_reader(self):
        for sid, location in ((ALICE, "紫藤巷"), (BOB, "琥珀湾")):
            with self.session(sid, text=f"灯塔记录来自{location}"):
                pass
        self.publish(ALICE, "青瓷绿")
        for sid, own, foreign in (
            (ALICE, "紫藤巷", "琥珀湾"),
            (BOB, "琥珀湾", "紫藤巷"),
        ):
            with self.subTest(sid=sid):
                result = self.read(sid, query="#1")
                self.assertIn(own, result)
                self.assertNotIn(foreign, result)
                self.assertNotIn("青瓷绿", result)

    def test_default_scope_is_project_and_global_is_explicit(self):
        self.publish(ALICE, "青瓷绿")
        self.publish(BOB, "珊瑚红", scope="global")
        local = self.read(CAROL)
        self.assertIn("青瓷绿", local)
        self.assertIn("珊瑚红", local)
        remote = self.read(CAROL, OTHER)
        self.assertNotIn("青瓷绿", remote)
        self.assertIn("珊瑚红", remote)

    def test_update_and_withdrawal_preserve_other_authors_and_projects(self):
        self.publish(ALICE, "青瓷绿")
        self.publish(ALICE, "葡萄紫", OTHER)
        self.publish(BOB, "珊瑚红")
        conflict = self.read(CAROL)
        self.assertIn("青瓷绿", conflict)
        self.assertIn("珊瑚红", conflict)
        self.assertNotIn("葡萄紫", conflict)

        self.publish(ALICE, "琉璃蓝")
        updated = self.read(CAROL)
        self.assertIn("琉璃蓝", updated)
        self.assertNotIn("青瓷绿", updated)
        self.assertIn("珊瑚红", updated)

        with self.session(ALICE) as writer:
            writer.call("forget_shared", {"topic": TOPIC})
        remaining = self.read(CAROL)
        self.assertNotIn("琉璃蓝", remaining)
        self.assertNotIn("青瓷绿", remaining)
        self.assertIn("珊瑚红", remaining)
        self.assertIn("葡萄紫", self.read(CAROL, OTHER))

    def test_invalid_arguments_cannot_publish_or_replace_a_summary(self):
        self.publish(ALICE, "青瓷绿")
        for options in (
            {"visibility": "public", "topic": TOPIC},
            {"visibility": "shared"},
            {"visibility": "shared", "topic": "   "},
            {"visibility": "shared", "topic": TOPIC, "scope": "everywhere"},
        ):
            with (
                self.subTest(options=options),
                self.session(ALICE) as writer,
                self.assertRaises(ValueError),
            ):
                writer.call("remember", {"text": "封面配色选用石榴红", **options})
        result = self.read(BOB)
        self.assertIn("青瓷绿", result)
        self.assertNotIn("石榴红", result)
        self.assertNotIn("石榴红", self.read(BOB, OTHER))

    def test_invalid_identity_is_rejected(self):
        for sid in ("", "a" * 31, "f" * 33, "z" * 32, "../" + "b" * 29):
            with (
                self.subTest(sid=sid),
                self.assertRaises(ValueError),
                self.session(sid),
            ):
                pass


if __name__ == "__main__":
    unittest.main()
