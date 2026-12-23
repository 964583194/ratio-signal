"""Deterministic tests. No network, API keys or changes to the real data directory."""
import copy
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import flow_observe as fo


def fixture_split(a, b, before, after):
    return 2 if a == 2*b and before*2 == after else 1


class ObserveTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.folder = self.root / "data"
        self.folder.mkdir()
        self.output = self.folder / "flow_observe.json"
        self.days = [f"2026-12-{day:02d}" for day in [14, 15, 16, 17, 18, 21, 22]]
        self.raw = {"shares": {}, "nav": {}}
        groups = {}
        for name in "ABCDEFGH":
            self.raw["shares"][name] = dict.fromkeys(self.days, 100000000)
            self.raw["nav"][name] = dict.fromkeys(self.days, 1)
            groups[name] = {"kind": "行业", "codes": [name, name], "complete": [False] + [True]*6,
                            "f": [0]*7, "p": [100]*7, "s": [1]*7}
        for kind in ["宽基", "红利", "概念（东财主力）"]:
            groups[kind] = dict(groups["A"], kind=kind)
        self.data = {"since": self.days[0], "series": {"g": groups, "dates": self.days}}
        self.calendar(self.days)

    def calendar(self, days):
        (self.folder / "etf300.json").write_text(json.dumps(
            {"series": [[d, 1, 2, 3, 4000] for d in days]}), encoding="utf-8")

    def build(self):
        with contextlib.redirect_stdout(io.StringIO()):
            obj = fo.build(self.data, self.raw, self.root, fixture_split)
        self.assertEqual(obj, fo.read_json(self.output))
        return obj

    def test_coverage_fallback_then_late_arrival(self):
        for c in "AB":
            self.raw["shares"][c].pop(self.days[-1])
        obj = self.build()
        self.assertEqual((obj["latestCoverage"], obj["coverage"], obj["date"]), (6, 8, self.days[-2]))
        self.assertEqual(obj["history"]["dates"][-1], self.days[-2])
        self.raw["shares"]["A"][self.days[-1]] = 110000000
        obj = self.build()
        self.assertEqual((obj["date"], obj["coverage"]), (self.days[-1], 7))
        self.assertIsNone(obj["groups"]["B"]["flow"][-1])
        self.assertAlmostEqual(obj["groups"]["A"]["flow"][-1], .1)
        self.raw["shares"]["B"][self.days[-1]] = 100000000
        self.assertEqual(self.build()["coverage"], 8)

    def test_idempotent_atomic_and_split(self):
        self.raw["shares"]["A"].update(dict(zip(self.days[-2:], [50000000, 60000000])))
        self.raw["nav"]["A"].update(dict.fromkeys(self.days[-2:], 2))
        obj = self.build()
        g = obj["groups"]["A"]
        self.assertEqual(g["codes"], ["A"])
        self.assertEqual(g["price"][-3:], [100, 100, 100])
        self.assertEqual(g["stock"][-3:], [100, 100, 120])
        self.assertEqual(g["flow"][-3:], [0, 0, .2])
        with mock.patch.object(fo.os, "replace", side_effect=OSError("disk full")):
            self.assertEqual(self.build(), obj)
            self.raw["shares"]["A"][self.days[-1]] = 70000000
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(fo.read_json(self.output), obj)
        self.assertEqual(set(self.folder.iterdir()), {self.output, self.folder / "etf300.json"})

    def test_keep_last_valid_on_regression_outage_and_bad_calendar(self):
        self.build()
        previous = self.output.read_bytes()
        saved = copy.deepcopy(self.raw)
        for n in [1, 3, 8]:
            self.raw = copy.deepcopy(saved)
            for c in list(self.raw["shares"])[:n]:
                self.raw["nav"][c].pop(self.days[-1])
            with self.assertRaises(ValueError):
                self.build()
            self.assertEqual(self.output.read_bytes(), previous)
        self.raw["shares"] = {}
        with self.assertRaises(ValueError):
            self.build()
        self.raw = saved
        for days in [self.days[:-1], self.days*2, self.days[::-1], [], ["无效日期"]]:
            self.calendar(days)
            with self.assertRaises(ValueError):
                self.build()
            self.assertEqual(self.output.read_bytes(), previous)

    def test_gaps_are_not_zero_and_are_recomputed(self):
        self.raw["shares"]["A"][self.days[3]] = 115000000
        self.raw["nav"]["A"].pop(self.days[2])
        g = self.build()["groups"]["A"]
        self.assertEqual(g["flow"][:5], [None, 0, None, None, -.15])
        self.assertIsNone(g["price"][2])
        self.raw["nav"]["A"][self.days[2]] = 1
        self.assertEqual(self.build()["groups"]["A"]["flow"][:5], [None, 0, 0, .15, -.15])

    def test_archive_isolated_and_restored(self):
        g = self.data["series"]["g"]["A"]
        g["f"][2], g["complete"][2] = 123, False
        obj = self.build()
        self.assertEqual(set(obj["groups"]), set("ABCDEFGH"))
        archive = obj["history"]
        self.assertEqual(set(archive["groups"])-set(obj["groups"]), {"宽基", "红利"})
        self.assertIsNone(archive["groups"]["A"]["flow"][2])
        self.assertIsNone(archive["groups"]["A"]["price"][2])
        g["f"] = ["bad"]*7
        self.raw["shares"]["C"][self.days[2]] = 90000000
        obj = self.build()
        self.assertEqual(obj["history"], archive)
        self.assertEqual(obj["groups"]["C"]["flow"][2], -.1)
        g["f"] = [0]*7
        g["complete"][2] = True
        self.assertEqual(self.build()["history"]["groups"]["A"]["flow"][2], 0)

    def test_undercoverage_first_run_no_fake_success(self):
        self.raw["shares"] = {}
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.output.exists())

    def test_group_loss_does_not_shrink_denominator(self):
        old = self.build()
        for name in "ABC":
            del self.data["series"]["g"][name]
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(fo.read_json(self.output), old)

    def test_split_with_other_member_gap(self):
        self.data["series"]["g"]["A"]["codes"] = ["A", "B"]
        self.raw["nav"]["B"].pop(self.days[4])
        for d in self.days[4:]:
            self.raw["shares"]["A"][d] = 50000000
            self.raw["nav"]["A"][d] = 2
        g = self.build()["groups"]["A"]
        self.assertEqual(g["price"][-3:], [None, 100, 100])
        self.assertEqual(g["flow"][-3:], [None, None, 0])

    def test_no_split_assumption_across_gap(self):
        for d in self.days[1:-2]:
            del self.raw["shares"]["A"][d]
        for d in self.days[-2:]:
            self.raw["shares"]["A"][d] = 50000000
            self.raw["nav"]["A"][d] = 2
        g = self.build()["groups"]["A"]
        self.assertEqual(g["price"][-2:], [200, 200])
        self.assertEqual(g["flow"][-2:], [None, 0])


if __name__ == "__main__":
    unittest.main()
