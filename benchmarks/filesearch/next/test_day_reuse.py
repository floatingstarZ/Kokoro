"""Small differential cases with hand-built rows. No dev, Reader, or search replay."""
import random
import unittest

import day_reuse as prototype
import neighborhoods as stock
def synthetic(n):
    return {i:dict(dt=f"2024-03-{i%20+1:02d}", body="orchid lantern " + ("glow " * (i % 5)))
            for i in range(1, n + 1)}


KEY = ("bank", "view", "prefix", "database", "table")


class DateTests(unittest.TestCase):
    def setUp(self):
        self.audit = []
        self.cache = prototype.RequestDays(lambda result, hit, pool: self.audit.append((hit, pool)))

    def compare(self, rows, q, ranking, routes, key=KEY):
        expected = stock.rank_days(rows, ranking, routes, q)
        actual = self.cache.combine(key, rows, ranking, routes, q)
        self.assertEqual(expected, actual)
        return actual

    def test_merge_changes_and_return_values_are_fresh(self):
        rows = synthetic(10)
        q = "orchid March 2024"
        a = self.compare(rows, q, [10, 9], [("seed", "both", [8, 6])])
        b = self.compare(rows, q, [10, 9], [("extra", "user", [7, 4, 8])])
        self.assertNotEqual(a[0], b[0])
        a[0].clear()
        a[1]["spans"][0][0] = 1900
        a[1]["ranked"].clear()
        a[1]["scoped"].append(-1)
        self.compare({i:r.copy() for i, r in rows.items()}, q, [10, 9], [("seed", "both", [8, 6])])
        self.assertEqual(self.audit, [(False, 10), (True, 10), (True, 10)])

    def test_each_key_field_invalidates(self):
        rows = synthetic(12)
        q = "orchid 2024-03"
        self.compare(rows, q, [], [])
        for i in range(len(KEY)):
            other = KEY[:i] + ("changed",) + KEY[i+1:]
            changed = {n:dict(dt=r["dt"], body="jade") for n, r in rows.items()}
            self.compare(changed, q, [], [], other)
            self.compare(rows, q, [], [])
        self.compare(rows, "orchid 2024-03-02", [], [])
        self.compare(synthetic(13), "orchid 2024-03-02", [], [])
        self.assertEqual(len(self.audit), 13)
        self.assertFalse(any(hit for hit, _ in self.audit))

    def test_fallback_and_empty_inputs(self):
        rows = synthetic(6)
        for q in ["orchid", "orchid 2020-02-29", "seaweed", ""]:
            first = self.compare(rows, q, [], [])
            self.assertEqual(first[1]["eligible"], 0)
            self.assertEqual(bool(first[0]), "orchid" in q)
            self.compare(rows, q, [6, 5], [("seed", "both", [3, 5])])
            self.assertEqual(self.audit[-2:], [(False, 6), (True, 6)])
        self.compare({}, "empty March 2024", [], [])

    def test_caps_and_exact_days_without_lexical_hits(self):
        rows = synthetic(260)
        q = "orchid March 2024"
        seq, tr = self.compare(rows, q, list(range(260, 0, -1)), [])
        self.assertEqual((len(tr["scoped"]), len(tr["ranked"]), len(seq)), (70, 12, 260))
        self.assertEqual(len(self.cache.stats.raw), 160)
        self.assertEqual(len(self.cache.stats.coverage), 12 * 6)
        self.compare(rows, q, [], [("seed", "both", [233, 234])])
        q = "nocturne March 2 2024"
        exact, _ = self.compare(rows, q, [], [])
        self.assertEqual(exact, [i for i, r in rows.items() if r["dt"] == "2024-03-02"])
        self.compare(rows, q, [60, 61, 41], [])

    def test_deterministic_combinations(self):
        rnd = random.Random(37)
        dates = ["2024-02-29", "2023-02-28", "Feb-29-2024", "March-04-2024", "", "2024-03-03"]
        vocab = ["orchid", "ribbon", "glow", "lamp", "蓝", "the", "paper", "café"]
        for count in (1, 15, 185):
            rows = {i:dict(dt=rnd.choice(dates), body=" ".join(rnd.choices(vocab, k=7)))
                    for i in range(count, 0, -1)}
            for q in ("glow March 4, 2024 and February 2024", "蓝 2024/02/29",
                      "lamp ribbon", "orchid 2026-02", "March café paper", "2024-03-03"):
                for n in (0, 1, 4):
                    ranking = rnd.choices(list(rows), k=count)
                    routes = [("query", "both", rnd.choices(list(rows), k=count//2)) for _ in range(n)]
                    self.compare(rows, q, ranking, routes)
                self.assertEqual([h for h, _ in self.audit[-3:]], [False, True, True])
        self.assertEqual(len(self.audit), 54)


if __name__ == "__main__":
    unittest.main(verbosity=2)
