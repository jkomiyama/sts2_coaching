import csv
import json
from pathlib import Path
import tempfile
import unittest

from compare import CHARS, MODES, SCOPES, first, seeds
from report import compare, make_report, validate


class PairedRates(unittest.TestCase):
    def test_seed_panel(self):
        self.assertEqual(seeds(1024)[:2], ["VUG5VSL6N22R", "1TRBWWR6EFJC"])

    def test_pairs_keep_seed_clusters(self):
        rows = {}
        keys = [(i, char, "Standard") for i in range(4) for char in ["SILENT", "REGENT"]]
        for key in keys:
            for scope, wins in [("off", (0, 0, 1, 1)), ("boss", (1, 1, 0, 1))]:
                rows[key + (scope,)] = dict(win=wins[key[0]], end="Win" if wins[key[0]] else "Loss",
                                            decisions=10, stats={})
        result = compare(rows, keys, "boss")
        self.assertEqual((result["improved"], result["worsened"]), (4, 2))
        self.assertEqual(result["gain_pp"], 25.)
        self.assertEqual(result["pct"], 75.)
        single = compare(rows, keys[::2], "boss")
        self.assertAlmostEqual(result["lower_pp"], single["lower_pp"])
        self.assertAlmostEqual(result["upper_pp"], single["upper_pp"])

    def test_card_merging(self):
        moves = dict(actions=[dict(row=i, prob=p, out=False) for i, p in [(0, .4), (2, .32), (1, .28)]])
        self.assertEqual(first([0, 1, 1], moves), (2, False))
        self.assertEqual(first([0, 0, 0], moves), (0, True))

    def test_scope_validation(self):
        row = dict(seed=seeds(1)[0], dread=False, end="Loss", win=False,
                   stats=dict(Boss=1, Elite=2, Monster=4, searched=3, simulations=95))
        validate({(0, CHARS[0], "Standard", "elite"): row}, seeds(1))
        for scope in ("off", "boss", "all"):
            with self.assertRaises(AssertionError):
                validate({(0, CHARS[0], "Standard", scope): row}, seeds(1))

    def test_replay_fallback_counted_once(self):
        stats = dict(Boss=3, searched=1, simulations=32, skipped=1, fallback=1, replay_mismatch=1)
        stats["failure: room replay mismatch"] = 1
        row = dict(seed=seeds(1)[0], dread=True, end="Win", win=True, stats=stats)
        rows = {(0, CHARS[0], "Dread", "boss"): row}
        validate(rows, seeds(1))
        stats["skipped"] += 1
        with self.assertRaises(AssertionError):
            validate(rows, seeds(1))

    def test_partial_report_excludes_unfinished_seeds(self):
        panel = seeds(3)
        jobs = [dict(k=k, seed=panel[k], character=c, mode=m, dread=m == "Dread",
                     scope=s, decisions=10, end="Loss", win=False, stats={})
                for k in (0, 2, 1) for c in CHARS for m in MODES for s in SCOPES]
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            path = out / "games-test.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in jobs[:-1]), encoding="utf-8")
            make_report(out, 3, partial=True)
            self.assertFalse((out / "report.md").exists())
            self.assertEqual(json.loads((out / "interim.json").read_bytes())["seeds"], 1)
            timeout = [panel[1], CHARS[-1], MODES[-1], SCOPES[-1]]
            with self.assertRaises(ValueError):
                make_report(out, 3, timeout=[panel[0], *timeout[1:]])
            with self.assertRaises(ValueError):
                make_report(out, 3, partial=True, timeout=timeout)
            make_report(out, 3, timeout=timeout)
            report = json.loads((out / "report.json").read_bytes())
            self.assertEqual(report["timeout"], timeout)
            self.assertEqual(report["results"][3]["timeouts"], 1)
            self.assertEqual(report["results"][3]["cap"], 0)
            self.assertEqual(report["results"][3]["games"], 36)
            pairs_csv = (out / "report-pairs.csv").read_text(encoding="utf-8-sig")
            self.assertEqual(pairs_csv.count("wall_timeout"), 1)
            self.assertEqual(len(path.read_bytes().splitlines()), 143)
            with path.open("a", encoding="utf-8") as f:
                print(json.dumps(jobs[-1]), file=f)
            with self.assertRaises(ValueError):
                make_report(out, 3, timeout=timeout)
            make_report(out, 3)
            with (out / "report-pairs.csv").open(encoding="utf-8-sig", newline="") as f:
                pairs = list(csv.DictReader(f))
            self.assertEqual(len(pairs), 36)
            self.assertEqual([p["seed"] for p in pairs[::12]], panel)


if __name__ == "__main__":
    unittest.main()
