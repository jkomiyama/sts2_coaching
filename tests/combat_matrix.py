"""Audit tests/play_in_game.py --combat-matrix results, including the moves actually clicked.

    python tests/combat_matrix.py <one or more out/name directories>
"""
import argparse
import collections
import json
import math
from pathlib import Path

MODES = {"boss": {"Boss"}, "elite": {"Boss", "Elite"}, "all": {"Boss", "Elite", "Monster"}}
ROOMS = ["Monster"] * 6 + ["Elite", "Monster", "Elite", "Boss"]
SCOPES = ["all", "all", "boss", "boss", "elite", "elite", "boss", "all", "elite", "boss"]


def audit(out):
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert plan.get("combat_matrix"), f"{out} is not a matrix run"
    driver = [json.loads(x) for x in (out / "driver.jsonl").read_text(encoding="utf-8").splitlines()]
    decisions = [json.loads(x) for p in sorted((out / "coach").glob("decisions-*.jsonl"))
                 for x in p.read_text(encoding="utf-8").splitlines()]
    runs = list(dict.fromkeys(d["run"] for d in decisions))
    logged = {(runs.index(d["run"]) + 1, d["step"]): d for d in decisions}
    assert driver[-1]["what"] == "quit" and driver[-1]["code"] == 0, f"{out} did not finish"
    assert not any(m["what"] in ("error", "stuck", "click failed") for m in driver), f"{out} driver trouble"
    assert len(runs) == len(plan["runs"])
    last_move = {(m["run"], m["step"]): m for m in driver if m["what"] == "move"}
    rows = []
    for run, params in enumerate(plan["runs"], 1):
        fights, current = [], None
        for m in driver:
            if m["run"] != run:
                continue
            if m["what"] == "fight":
                assert current is None and m["fight"] == len(fights) + 1
                current = dict(room=m["room"], enemy=m["enemy"], mode=m["mode"], fight=m["fight"],
                               decisions=0, ok=0, skip=0, fallback=0, changed=0, simulations=0)
                fights.append(current)
            elif m["what"] == "fight_end":
                assert current and current["fight"] == m["fight"] and current["room"] == m["room"]
                current = None
            elif m["what"] == "move" and last_move[run, m["step"]] is m:
                d = logged.get((run, m["step"]))
                assert d and d["you"] == m["label"], (out, run, m["step"], "unrecognized move")
                info = d.get("search")
                if current is None:
                    assert info is None, (out, run, m["step"], "search outside combat")
                    continue
                current["decisions"] += 1
                enabled = current["room"] in MODES[current["mode"]]
                assert enabled == (info is not None), (out, run, m["step"], current, info)
                if info is None:
                    continue
                current[info["status"]] += 1
                if info["status"] == "fallback":
                    current.setdefault("failures", []).append(dict(step=m["step"], reason=info["reason"]))
                if info["status"] == "ok":
                    moves = info["candidates"]
                    assert 2 <= len(moves) <= 4 and moves[0]["prior"] < .9
                    assert sum(a["visits"] for a in moves) == info["visits"] == (31 if len(moves) == 3 else 32)
                    best = max((a for a in moves if a["visits"] >= 4),
                               key=lambda a: math.log(max(a["prior"], 1e-6)) + a["q"] / .06)
                    assert best["row"] == info["best"] and moves[0]["row"] == info["greedy"]
                    assert m["row"] == info["best"] and d["same"], (out, run, m["step"], "wrong recommendation")
                    current["changed"] += int(info["best"] != info["greedy"])
                    current["simulations"] += info["visits"]
        assert current is None and [f["room"] for f in fights] == ROOMS, (out, run, "incomplete fights", fights)
        assert [f["mode"] for f in fights] == SCOPES, (out, run, "wrong scope")
        for mode in MODES:
            assert any(f["ok"] for f in fights if f["mode"] == mode), (out, run, mode, "no search completed")
        rows.append(dict(character=params["character"], difficulty="Dread" if params["dread"] else "A10",
                         seed=params["seed"], hp=params["hp"], time_scale=plan["time_scale"], fights=fights))
    return rows


def summarize(rows):
    counts = collections.Counter()
    for row in rows:
        for f in row["fights"]:
            counts[f["room"]] += 1
            counts.update({k: f[k] for k in ("decisions", "ok", "skip", "fallback", "changed", "simulations")})
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = [row for path in args.results for row in audit(path)]
    cells = {(r["character"], r["difficulty"]) for r in rows}
    expected = {(c, d) for c in ("IRONCLAD", "SILENT", "DEFECT", "REGENT", "NECROBINDER", "FOOL")
                for d in ("A10", "Dread")}
    assert cells == expected and len(rows) == 12, f"expected 12 distinct cells, got {cells}"
    for row in rows:
        print(row["character"], row["difficulty"], summarize([row]))
    print("total", summarize(rows))
    if args.output:
        args.output.write_text(json.dumps(dict(total=summarize(rows), runs=rows), indent=2), encoding="utf-8")
