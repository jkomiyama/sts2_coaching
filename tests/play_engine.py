"""Plays whole games with the coach's own inference path on the training run's Rust engine (in WSL), always the AI's first choice,
as the run's evaluation (code/ppo_eval.py) does with the same seeds. Shows that the checkpoint is loaded and fed as in training.

    python tests/play_engine.py <training repository checkout> <first seed> <games per cell> [device] [Standard|Dread|both] [seconds] [characters]

Stops after `seconds` (55) and reports the games still running by the floor they have reached.
"""
import hashlib, os, pickle, subprocess, sys, threading, time, traceback
from collections import Counter
from pathlib import Path
import numpy as np
REPO = Path(sys.argv[1]).resolve(); FIRST, GAMES, DEVICE = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else "auto"
MODES = [m for m in ("Standard", "Dread") if len(sys.argv) < 6 or sys.argv[5] in (m, "both")]
SECONDS = float(sys.argv[6]) if len(sys.argv) > 6 else 55.
ONLY = sys.argv[7].split(",") if len(sys.argv) > 7 else None
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import coach_engine as E
sys.path.append(str(REPO / "third_party" / "python")); sys.path.append(str(REPO / "code"))
from sts2env.env import _Process
from sts2env.protocol import parse
import spire.proto as P, spire.schema as S
CHARACTERS = "IRONCLAD SILENT DEFECT REGENT NECROBINDER FOOL".split()
linux = lambda p: "/mnt/" + str(p)[0].lower() + str(p)[2:].replace("\\", "/")


class Engine(_Process):
    def __init__(self):
        self._rust_handle = None
        self.p = subprocess.Popen(["wsl.exe", "-d", "sts2", "--", "env", "STS2_CZECH=1", "STS2_ENGINE=rust", "N6_EFFECTS=1", linux(REPO / "third_party/engine/sts2-serve-cal"), "frames"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)


def label(f, i): return S.Verb(int(f.table(S.Table.ACTIONS)[i, 0])).name, S.Kind(int(f.gvals[S.G.KIND])).name, int(f.gvals[S.G.KIND_SUB])


def play(coach, character, mode, k, out):
    import czech
    cell = 2 * CHARACTERS.index(character) + ("Standard", "Dread").index(mode)
    seed = "EV" + hashlib.sha1(f"{cell}-{k}".encode()).hexdigest()[:12].upper()
    e = Engine(); e.send(czech.reset(seed, character, mode)); step, prev, t, ms = 0, -1, time.time(), []
    name = f"{character}-{mode}-{k}"
    try:
        while True:
            o = parse(e.recv())
            if o.done or o.stuck or step >= 4000: break
            if time.time() > out["deadline"]: name += " (running)"; break
            if czech.words(o) is None: e.send(dict(op="step", action=0)); continue
            w, slots = czech.words(o)
            w[P._H_MAGIC], w[P._H_VERSION], w[P._H_MSG_TYPE] = czech.MAGIC, S.SCHEMA_VERSION, 1
            w[P._H_VOCAB_HASH], w[P._H_CATALOG_HASH], w[P._H_EPISODE_ID], w[P._H_STEP_ID] = coach.vocab.hash, 0, 1, step
            data = w.tobytes(); f = E.parse_frame(data)
            rows = np.full(o.num_actions, -1); rows[slots[:, 0]] = slots[:, 1]
            r = coach.handle(dict(op="infer", game=name, prev_action=prev, prev_step_id=step - 1), data); ms.append(r["ms"])
            offered = set(rows.tolist()); best = r["actions"][0]["row"]
            ranked = {a["row"] for a in r["actions"] if not a["out"]}   # what the coach ranks, against what the engine offers
            for i in ranked - offered: out["ranked, not offered"][label(f, i)] += 1
            for i in offered - {-1} - ranked: out["offered, not ranked"][label(f, i)] += 1
            if best not in offered:
                out["best not offered"] += 1; best = next(a["row"] for a in r["actions"] if a["row"] in offered)
            out["forgot"] += r["forgot"]; prev = best; step += 1
            e.send(dict(op="step", action=int(np.flatnonzero(rows == best)[0])))
            out["frames"].append((name, step - 1, data, sorted(offered)))
        out["games"].append((character, mode, "running" if "(running)" in name else bool(o.victory), int(o.floor), step, round(time.time() - t), round(float(np.mean(ms)), 1)))
    except Exception as x: out["games"].append((character, mode, "ERROR " + repr(x)[:300] + traceback.format_exc()[-600:], 0, step, 0, 0))
    finally: e.p.kill()


def main():
    coach = E.Coach(E.ROOT / "models" / "coach-latest-ema.pt", DEVICE); print(coach.hello(), flush=True)
    out = {"games": [], "forgot": 0, "frames": [], "best not offered": 0, "ranked, not offered": Counter(), "offered, not ranked": Counter(), "deadline": time.time() + SECONDS}
    threads = [threading.Thread(target=play, args=(coach, c, m, k, out)) for k in range(FIRST, FIRST + GAMES) for c in CHARACTERS if ONLY is None or c in ONLY for m in MODES]
    for t in threads: t.start()
    for t in threads: t.join()
    for g in sorted(out["games"], key=str): print(*g)
    print("wins", sum(g[2] is True for g in out["games"]), "of", len(out["games"]), "| best not offered", out["best not offered"], "| forgot", out["forgot"])
    for t in ("ranked, not offered", "offered, not ranked"): print(t, dict(out[t]))
    if os.environ.get("KEEP_FRAMES"): pickle.dump(out["frames"], open(os.environ["KEEP_FRAMES"], "wb"))


if __name__ == "__main__": main()
