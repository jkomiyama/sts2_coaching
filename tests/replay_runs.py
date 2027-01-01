"""Play complete runs in the real game with the test driver. Verify *every* combat root.

The driver clicks the recommended action, using search in the chosen rooms.
Also verify the root *before* expansion for every fight, including high-confidence
and transient observations. --scope audit runs just the policy and replay check.
"""
import argparse
import collections
import concurrent.futures
import copy
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import time
import zlib

import play_in_game as game

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
from coach_server import serve
from protocol import encode_response
from search_worker import SearchWorker, send
from spire.proto import parse_frame, read_message
from spire.schema import G, Table

CHARACTERS = "IRONCLAD SILENT DEFECT REGENT NECROBINDER FOOL".split()
SCOPES = {"audit": set(), "boss": {"Boss"}, "elite": {"Boss", "Elite"}, "all": {"Boss", "Elite", "Monster"}}


def cell(idx):
    return CHARACTERS[idx % 12 // 2], ("standard", "dread")[idx % 2], f"COACHA{idx // 12:02d}0"


def differences(live, replay):
    import numpy as np
    diff = []
    for name, x, y in [("global", np.asarray(live.gvals), np.asarray(replay.gvals))] + [
            (t.name, live.table(t), replay.table(t)) for t in Table]:
        if x.shape != y.shape:
            diff.append([name, x.shape, y.shape])
        elif not np.array_equal(x, y):
            diff.append([name, [[*map(int, k), int(x[k]), int(y[k])] for k in list(zip(*np.where(x != y)))[:12]]])
    return diff


class Verify:
    """One run per server port, with a private C# replay worker and independent policy history."""

    def __init__(self, out, model, scope):
        self.out = out
        self.scope = scope
        self.coach = copy.copy(model)
        self.coach.games = {}
        self.coach.search = SearchWorker(ROOT)
        self.coach.lock = threading.Lock()

        def forward(enc, crystal=False):
            with model.lock:  # serialize access to the shared CUDA graph, not the C# workers
                return model.forward(enc, crystal)

        self.coach.forward = forward
        self.stats = collections.Counter()
        self.worker = None

    def check(self, header, frame):
        if self.worker is None:
            data = (ROOT / "dist/game-dir.txt").read_text(encoding="utf-8-sig").strip()
            self.worker = subprocess.Popen(
                [ROOT / "dist/search/SpireHost.exe", "--shadow-serve", "--game-dir", data],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=dict(os.environ, DOTNET_PROCESSOR_COUNT="2"))
        s = header["search"]
        req = dict(op="shadow_run", save_json=s["save"], replay_actions=s["replay"],
                   mode="verify_only", reset_flags=self.coach.hello()["reset_flags"])
        send(self.worker.stdin, encode_response(req))
        packet = read_message(self.worker.stdout)
        if not packet or packet.startswith(b"{"):
            raise RuntimeError(f"invalid replay response {str(packet)[:200]}")
        end = 5 + struct.unpack_from("<I", packet, 1)[0]
        result = json.loads(packet[5:end])
        f = parse_frame(frame)
        row = dict(id=header["id"], floor=int(f.gvals[G.TOTAL_FLOOR]), step=int(f.step_id),
                   depth=len(s["replay"]), room=self.coach.vocab["enum:RoomType"].entries[int(f.gvals[G.ROOM_TYPE])])
        if result["status"] != "verified" or s["hash"] != result.get("shadow_hash"):
            self.stats["mismatch"] += 1
            row.update(status=result["status"], detail=result.get("detail", "")[:200])
            if result["status"] == "verified":
                row["diff"] = differences(f, parse_frame(packet[end:]))
            # Only in this test's isolated output. The input contains the synthetic run save.
            key = self.out / f"diff-{header['id']}"
            key.with_suffix(".z").write_bytes(zlib.compress(encode_response(s)))
            key.with_suffix(".bin").write_bytes(frame)
        else:
            self.stats["verified"] += 1
        with (self.out / "checks.jsonl").open("a", encoding="utf-8") as book:
            print(json.dumps(row), file=book)
        return row["room"]

    def handle(self, header, frame):
        self.stats["received"] += 1
        try:
            if "search" in header and self.check(header, frame) not in SCOPES[self.scope]:
                header = {k: v for k, v in header.items() if k != "search"}
            answer = self.coach.handle(header, frame)
            if "search" in answer:
                info = answer["search"]
                self.stats[info["status"]] += 1
                self.stats["simulations"] += info.get("visits", 0)
            return answer
        except Exception:
            self.stats["errors"] += 1
            raise

    def close(self):
        for process in (self.worker, self.coach.search.process):
            if process is not None:
                process.kill()
                process.wait()


def lines(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]


def play(idx, args, model):
    character, mode, seed = cell(idx)
    work, name = args.work.resolve(), f"{args.name}{idx:03d}-{character}-{mode}"
    out = work / "out" / name
    if out.exists():
        raise FileExistsError(f"{out} exists, use a fresh --name")
    exe, out, data, cfg = game.prepare(work, argparse.Namespace(
        installed=True, game=game.GAME, window="960x540", x=60, name=name, game_language="eng",
        device=args.device, dump_frames=False, server_dir="", lookahead="all", seed=seed[:-1],
        characters=character, mode=mode, seconds=args.seconds, other=0, language="eng", hp=0,
        resume=False, keys=False, back=False, time_scale=12, shots=0, languages="", panel=False, combat_matrix=False))
    plan = out / "plan.json"
    plan.write_text(json.dumps(dict(json.loads(plan.read_bytes()), full_run=True)), encoding="utf-8")
    service = Verify(out, model, args.scope)
    ready = threading.Event()
    ready.set()
    start = time.monotonic()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        (cfg / "Sts2Coach.config.json").write_text(json.dumps(dict(
            start_server=False, port=sock.getsockname()[1], lookahead="all")), encoding="utf-8")

        def listen():
            try:
                while True:
                    serve(sock.accept()[0], ready, [service])
            except OSError:
                return  # server closed

        threading.Thread(target=listen, daemon=True).start()
        env = dict(os.environ, APPDATA=str(data), STS2_COACH_DATA=str(cfg), STS2_COACH_TEST=str(plan),
                   DOTNET_PROCESSOR_COUNT="3")
        p = subprocess.Popen([exe / "SlayTheSpire2.exe", "--force-steam=off", "--headless", "--max-fps", "60"],
                             cwd=exe, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            p.wait(timeout=args.seconds + 150)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            service.close()
    events = lines(out / "driver.jsonl")
    result = dict(name=name, character=character, mode=mode, seed=seed, code=p.returncode, scope=args.scope,
                  seconds=round(time.monotonic() - start), stats=service.stats,
                  terminal=next((x for x in events if x["what"] == "terminal"), None))
    (out / "result.json").write_text(json.dumps(result), encoding="utf-8")
    print(result, flush=True)
    return out


def audit(out, epilogue=None):
    result = json.loads((out / "result.json").read_bytes())
    plan = json.loads((out / "plan.json").read_bytes())
    assert plan.get("full_run") and not plan.get("combat_matrix") and len(plan["runs"]) == 1, out
    run = plan["runs"][0]
    assert run["hp"] == 0 and run["other"] == 0
    assert (run["character"], run["seed"], run["dread"]) == (
        result["character"], result["seed"], result["mode"] == "dread")
    driver = lines(out / "driver.jsonl")
    finished = driver if epilogue is None else lines(epilogue / "driver.jsonl")
    assert finished[-1]["what"] == "quit" and finished[-1]["code"] == 0, out
    assert any(m["what"] == "end" and m["over"] for m in finished), out
    terminal, = (m for m in finished if m["what"] == "terminal")
    # The Architect epilogue can end at zero HP even on a win. Use the game's
    # run history to confirm completion and identify the outcome.
    saves = Path("appdata/SlayTheSpire2/default/1/modded/profile1/saves")
    history, = ((epilogue or out) / saves / "history").glob("*.run")
    record = json.loads(history.read_bytes())
    if epilogue is None:
        assert result["code"] == 0 and result["terminal"] == terminal, out
    else:
        # A run saved after the final boss can finish its dialogue via Continue.
        # Require the same winning save and no additional combat in the second process.
        saved = json.loads((out / saves / "current_run.save").read_bytes())
        assert saved["pre_finished_room"]["room_type"].lower() == "boss"
        assert record["win"] and record["run_time"] == saved["win_time"] > 0
        assert record["start_time"] == saved["start_time"] and record["seed"] == saved["rng"]["seed"]
        assert not any(m.get("kind") == "Combat" for m in finished)
        assert not result["terminal"] and any(m["what"] == "dialogue" for m in finished)
        result.update(epilogue=epilogue.name, epilogue_code=finished[-1]["code"], terminal=terminal)
    assert not record["was_abandoned"] and not record["is_custom_game"] and record["ascension"] == 10
    assert record["seed"] == result["seed"] and record["game_mode"] == result["mode"]
    assert record["players"][0]["character"] == "CHARACTER." + result["character"]
    result["win"] = record["win"]
    result["version"] = record["build_id"]
    checks = lines(out / "checks.jsonl")
    # Cross-check the game's own history so a missing entire combat cannot pass unnoticed.
    points = (point for act in record["map_point_history"] for point in act)
    fights = [(floor, room["room_type"].capitalize()) for floor, point in enumerate(points, 1)
              for room in point["rooms"] if room["room_type"] in ("monster", "elite", "boss")]
    observed = {(r["floor"], r["room"]) for r in checks}
    assert set(fights) == observed, (out, "combat coverage", set(fights) ^ observed)
    result["fights"] = dict(collections.Counter(kind for floor, kind in fights))
    ids = {r["id"] for r in checks}
    assert ids and len(ids) == len(checks)
    missing = [m["serial"] for m in driver if m["what"] == "move" and m["kind"] == "Combat" and m["serial"] not in ids]
    assert not missing, (out, "unchecked combat choices", missing)
    stats = result["stats"]
    assert not stats.get("errors") and stats.get("verified", 0) + stats.get("mismatch", 0) == len(checks)
    assert not any("status" in r for r in checks) and not stats.get("mismatch"), (out, "replay mismatch")
    assert not stats.get("fallback"), (out, "search fallback")
    details = {}
    for line in (out / "coach/coach.log").read_text(encoding="utf-8").splitlines():
        if " INFO lookahead " in line:
            key, data = line.split(" INFO lookahead ", 1)[1].split(": ", 1)
            assert int(key) not in details, (out, "duplicate search", key)
            details[int(key)] = json.loads(data)
    assert len(details) == stats.get("ok", 0) + stats.get("skip", 0), out
    assert sum(r["visits"] for r in details.values()) == stats.get("simulations", 0), out
    clicked = {m["serial"]: m["row"] for m in driver if m["what"] == "move"}
    for serial, row in details.items():
        if row["status"] == "skip":
            assert row["visits"] == 0
        else:
            assert row["status"] == "ok" and row["visits"] in (31, 32)
            assert clicked.get(serial) == row["best"], (out, "wrong recommendation", serial)
    result["changed"] = sum(r["best"] != r["greedy"] for r in details.values() if r["status"] == "ok")
    if "scope" in result:
        targets = {row["id"] for row in checks if row["room"] in SCOPES[result["scope"]]}
        assert details.keys() == targets, (out, "wrong search scope")
    result["rooms"] = dict(collections.Counter(r["room"] for r in checks))
    return result


def report(outputs, file, complete=True, epilogues=None):
    rows = [audit(p, (epilogues or {}).get(p)) for p in outputs]
    cells = {(r["character"], r["mode"], r["seed"]) for r in rows}
    assert len(cells) == len(rows)
    if complete:
        assert cells == {cell(i) for i in range(120)}, "expected 10 complete runs in each of 12 cells"
    counts = collections.Counter()
    fights = collections.Counter()
    for r in rows:
        counts.update(r["rooms"])
        fights.update(r["fights"])
    total = dict(runs=len(rows), verified=sum(r["stats"]["verified"] for r in rows), rooms=dict(counts),
                 fights=dict(fights),
                 mismatches=sum(r["stats"].get("mismatch", 0) for r in rows),
                 fallbacks=sum(r["stats"].get("fallback", 0) for r in rows),
                 changed=sum(r["changed"] for r in rows),
                 searches=sum(r["stats"].get("ok", 0) for r in rows),
                 simulations=sum(r["stats"].get("simulations", 0) for r in rows),
                 wins=sum(r["win"] for r in rows))
    print(total)
    file.write_text(json.dumps(dict(total=total, runs=rows), indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--scope", choices=SCOPES, default="boss")
    parser.add_argument("--name", default="run")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int, default=120)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--seconds", type=int, default=3600)
    parser.add_argument("--report", nargs="+", type=Path, help="audit 120 existing result directories")
    args = parser.parse_args()
    if args.report:
        report(args.report, args.work / "replays.json")
    else:
        from coach_engine import Coach
        if not (args.work / "game/mods/CoachTest/CoachTest.dll").exists():
            parser.error("prepare the game copy with tests/play_in_game.py <work> --install-only")
        model = Coach(ROOT / "models/coach-latest-ema.pt", args.device)
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            paths = list(pool.map(lambda i: play(i, args, model), range(args.start, args.start + args.count)))
        report(paths, args.work / f"{args.name}.json", args.count == 120)
