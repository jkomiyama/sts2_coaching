"""The coach's SpireNet input against the training run's: the C# encoder of mod/HostSrc (in a SpireHost built from it, v0.115.0)
and the training repository's Rust engine (STS2_CZECH=1, what the network was trained on) play the same seeds with the same moves; at
every decision where the two games stand at the same point their 32 tables and 64 global words are compared.

    python tests/encoder_parity.py <training repository checkout> <folder of SpireHost.exe> <result folder> [--games 6144] [--workers 24]
                                   [--engine <sts2-serve.exe>] [--game-dir <the game folder SpireHost reads>]

Game g: character g % 6, A10 Standard for even g // 6, Dread for odd, seed 2412240000 + g. The engine is the checkout's
third_party/engine/sts2-serve-cal in WSL (distro sts2), as in tests/play_engine.py, or a Windows build given with --engine. Moves
are random among the actions both offer (in a fight a card 95% of the time, else the end of the turn); a game stops where the two
part (another decision, gold, HP, potions, creatures, the hand, or the cards of the piles and the deck without their order:
SpireHost's own simulation drifts from the game now and then, while the engine keeps to the C# headless, so a card one side has
elsewhere or not at all is the game's, not the input's). Prints per character the decisions compared, those with a
difference and the most frequent differing cells (table.column entity: rust value, host value). Started again with the same
folder it goes on with the games that are missing.

A page only one side shows is played by that side alone and not compared: SpireHost skips a lone choice (a lone path on the
map, an event page with one option, one card to select) and shows what the engine does by itself (the Proceed that ends an
event, the confirmation of a selected card, the opening of a chest, the gold of a reward). Each game keeps the engine's moves
(rust_moves), so a game that parts can be replayed on another engine.
"""
import argparse, collections, json, os, random, re, struct, subprocess, sys, time
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
CHARACTERS = "IRONCLAD SILENT DEFECT REGENT NECROBINDER FOOL".split()
RESET_FLAGS = int(re.search(r"^RESET_FLAGS = (\d+)", (ROOT / "server" / "coach_engine.py").read_text(encoding="utf-8"), re.M)[1])
TABLES = ("SEATS CARDS VARS CREATURES POWERS INTENTS RELICS POTIONS ORBS ARROWS MAP_NODES MAP_EDGES OPTIONS REFS CELLS ACTIONS FORECAST "
          "TURN FOE ROUTE STRUCT_REF PUB_RUN PUB_CARD_META PUB_FOE_PASSIVE PUB_CARD_ROW_EXTRA PUB_MAP_NODE_ODDS PUB_PARENT_MENU POT_CALC "
          "CARD_X_CALC FOE_CALC5 FOE_CALC6 TURN_CALC6 GLOBAL").split()
COLUMNS = {1: "ZONE SEAT POS COUNT CARD_ID UPGRADE ENERGY_COST COST_FLAGS ENERGY_COLOR STAR_COST STAR_COLOR KEYWORDS ENCHANT_ID "
              "ENCHANT_AMT ENCHANT_STATUS AFFL_ID AFFL_AMT REPLAY HAND_FLAGS UNPLAYABLE VAR_OFF VAR_CNT LINK_ROW AUX SEL_COUNT",
           2: "OWNER_TABLE OWNER_ROW TARGET_ROW VAR_ID SHOWN BASE ENCHANTED FLAGS",
           3: "KIND SEAT POS MODEL HP MAX_HP HP_DISPLAY BLOCK ALIVE HITTABLE SLOT POWER_OFF POWER_CNT INTENT_OFF INTENT_CNT POISON_NEXT",
           4: "OWNER_ROW POWER_ID AMOUNT STACK_TYPE TYPE_NOW APPLIER_ROW VISIBLE_MASK VAR_OFF VAR_CNT ORDER",
           17: "OWNER HP BLOCK INCOMING END_BLOCK END_DMG END_LOSS HP_LOSS_NOW BLOCK_REACHABLE HP_LOSS_MIN FLAGS",
           18: "OWNER TO_KILL DMG_REACHABLE INCOMING_FROM FLAGS",
           29: "OWNER SLIPPERY MAX_HITS HP_DMG POST_SLIP_POISON EXPLOSIVE EXPL_SELF_NOW EXPL_SELF_MIN DEATHBLOW COUNTDOWN FLAGS"}
# The column naming a row's entity (CARDS card, VARS var name, CREATURES monster, POWERS power) and its vocabulary category.
ENTITY = {1: (4, "card"), 2: (3, "var_name"), 3: (3, "monster"), 4: (1, "power"), 5: (2, None), 6: (1, None), 7: (2, None)}
MAX_STEPS = 3000
END_TURN, PLAY_CARD, USE_POTION, DISCARD_POTION, TRAVEL, SELECT_CARD, CONFIRM, CANCEL, SKIP, CHOOSE_OPTION, PROCEED, OPEN_CHEST = \
    1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14   # spire.schema.Verb


def seed_text(n):
    """The game's 12-character seed of a seed number (SpireHost reads the number, the Rust engine the text)."""
    s = ""
    for _ in range(12):
        n, t = divmod(n, 34); s = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"[t] + s
    return s


def tables(w):
    """The 32 tables of a frame's words: the first 16 from the directory at word 80, each later one after its predecessor."""
    out, p = [], 0
    for k in range(32):
        if k < 16: p = 80 + 5 * k
        t, n, m, start, _ = w[p:p + 5]
        assert t == k, (t, k)
        p = start // 4 + n * m; out.append(w[start // 4:p].reshape(n, m))
    return out


class Engine:
    """The Rust engine's frames protocol: a JSON line in, a length-prefixed frame out."""
    def __init__(self, cmd, env=None):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, env=env)

    def send(self, req):
        self.p.stdin.write((json.dumps(req) + "\n").encode("utf-8")); self.p.stdin.flush()

    def read(self, n):
        b = bytearray()
        while len(b) < n:
            c = self.p.stdout.read(n - len(b))
            if not c: raise EOFError(f"the engine has ended ({self.p.poll()})")
            b += c
        return bytes(b)

    def recv(self):
        body = self.read(struct.unpack("<i", self.read(4))[0])
        if len(body) >= 4 and struct.unpack_from("<i", body)[0] == -1: raise RuntimeError(body[4:].decode("utf-8"))
        return body

    def close(self):
        try: self.p.stdin.close(); self.p.wait(5)
        except Exception: self.p.kill()


def choose(x, common, rng, combat):
    acts = [(j, l, int(x[15][j][0])) for j, l in common]
    if combat:
        plays = [a for a in acts if a[2] == PLAY_CARD]
        if plays and rng.random() < 0.95: return rng.choice(plays)
        ends = [a for a in acts if a[2] == END_TURN]
        if ends and rng.random() < 0.8: return ends[0]
        others = [a for a in acts if a[2] not in (END_TURN, DISCARD_POTION)]
        return rng.choice(others or acts)
    good = [a for a in acts if a[2] not in (DISCARD_POTION, SKIP)]
    return rng.choice(good or acts)


def worker(a, k):
    sys.path.insert(0, str(ROOT / "server")); sys.path.append(str(Path(a.checkout) / "third_party" / "python"))
    from spire.proto import ResetCmd, encode_reset, encode_step, parse_frame, read_message, write_message
    from sts2env.protocol import parse
    vocab = json.loads((ROOT / "vocab" / "vocab.json").read_text(encoding="utf-8"))["categories"]
    char_id = {c: vocab["character"]["entries"].index(c) for c in CHARACTERS}
    half = a.workers // 2; mode = 0 if k < half else 1
    out = Path(a.out) / f"games-{k}.jsonl"
    done = {json.loads(l)["game"] for l in out.read_text(encoding="utf-8").splitlines()} if out.exists() else set()
    games = [g for g in range(a.games) if (g // 6) % 2 == mode][k % half::half]
    host_dir = Path(a.host); host_env = dict(os.environ, **({"SPIREHOST_GAME_DIR": a.game_dir} if a.game_dir else {}))
    host_cmd = [str(host_dir / "SpireHost.exe"), "--serve"] + ["--dread"] * mode
    engine_env = dict(os.environ, STS2_CZECH="1", N6_EFFECTS="1", STS2_ENGINE="rust")
    linux = lambda p: "/mnt/" + str(p)[0].lower() + str(p)[2:].replace("\\", "/")
    engine_cmd = [a.engine, "frames"] if a.engine else ["wsl.exe", "-d", "sts2", "--", "env", "STS2_CZECH=1", "STS2_ENGINE=rust", "N6_EFFECTS=1",
                                                       linux(Path(a.checkout).resolve() / "third_party/engine/sts2-serve-cal"), "frames"]
    book = open(out, "a", encoding="utf-8"); host = None
    for g in games:
        if g in done: continue
        ch = CHARACTERS[g % 6]; n = 2412240000 + g; rng = random.Random(g); t0 = time.time()
        rec = dict(game=g, character=ch, mode=("Standard", "Dread")[mode], seed=seed_text(n), compared=0, diff_decisions=0, cells={}, end=None,
                   rust_moves=[])
        rust = Engine(engine_cmd, engine_env)
        def move(j):
            rec["rust_moves"].append(j); rust.send(dict(op="step", action=j))
        try:
            if host is None: host = subprocess.Popen(host_cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, env=host_env)
            write_message(host.stdin, encode_reset(ResetCmd((char_id[ch],), 10, n, flags=RESET_FLAGS)))
            f = parse_frame(read_message(host.stdout))
            rust.send(dict(op="reset", mode="run", seed=seed_text(n), character=ch, ascension=10, game_mode=rec["mode"], auto_gold=False,
                           auto_relics=False, snapshots=True, route_summary=True, combat_enhanced=True, module_v2=True, module_v21=True,
                           module_v22=True))   # the training run's reset (code/czech.py)
            held = None   # the engine's frame, kept while SpireHost alone takes a step
            for i in range(MAX_STEPS):
                o = held if held is not None else parse(rust.recv()); held = None
                if not f.is_obs or not len(f.actions) or not len(o.cand_ints): rec["end"] = "over"; break
                w = o.tok_feats[o.tok_ints[:, 4] <= -200].flatten().astype(np.int32)
                x, y = tables(w), tables(np.asarray(f.words))
                pairs = w[w[7] // 4:w[7] // 4 + 2 * len(o.cand_ints)].reshape(-1, 2)
                idx = {int(s): int(orig) for orig, s in pairs}
                # Decisions only one side asks: a lone End Turn of the engine's, a reward it takes by hand.
                if len(idx) == 1 and 0 in idx and x[15][0, 0] == 1 and (f.kind != w[16] or len(y[15]) != 1 or w[36] != f.gvals[20]):
                    move(int(idx[0])); continue
                if w[16] == 4 and (f.kind == 5 or x[0][0, 8] < y[0][0, 8] or len(x[7][x[7][:, 1] == 1]) < len(y[7][y[7][:, 1] == 1])):
                    # The reward SpireHost took itself: its gold, a potion, or the card reward it opened (OPTIONS: KEY_ID 3 cards,
                    # 4 gold with its AMOUNT, REF_TABLE 7 a potion), never a potion to drink.
                    opts = [(j, x[12][l[3]]) for j, l in enumerate(x[15]) if j in idx and l[0] == CHOOSE_OPTION]
                    if x[0][0, 8] < y[0][0, 8]: pick = [j for j, r in opts if r[3] == 4 and r[6] == y[0][0, 8] - x[0][0, 8]]
                    elif f.kind == 4: pick = [j for j, r in opts if r[7] == 7]
                    else: pick = [j for j, r in opts if r[3] == 3]
                    move(int(idx[(pick or [j for j, _ in opts] or [min(idx)])[0]])); continue
                lone = lambda t: [j for j, r in enumerate(t) if r[0] not in (USE_POTION, DISCARD_POTION)]
                hl, rl = lone(y[15]), lone(x[15])
                if [y[15][j].tolist() for j in hl] != [x[15][j].tolist() for j in rl]:
                    if [int(y[15][j][0]) for j in hl] in ([PROCEED], [OPEN_CHEST], [CONFIRM], [CONFIRM, CANCEL]):
                        write_message(host.stdin, encode_step(f.step_id, hl[0])); f = parse_frame(read_message(host.stdout)); held = o; continue
                    if len(rl) == 1 and x[15][rl[0]][0] in (PROCEED, TRAVEL, CHOOSE_OPTION, SELECT_CARD) and rl[0] in idx:
                        move(int(idx[rl[0]])); continue
                # (The cards of the draw, discard and exhaust piles and of the deck, without their order: id, upgrade, enchantment.)
                cards = lambda t: sorted(map(tuple, t[np.isin(t[:, 0], (2, 3, 4, 6))][:, [0, 4, 5, 12]].tolist()))
                why = [n for n, bad in (
                    ("potions", not np.array_equal(x[7][x[7][:, 1] == 1, 2:4], y[7][y[7][:, 1] == 1, 2:4])),
                    ("decision", w[16] != f.kind), ("floor", w[17] != f.gvals[1]), ("gold", x[0][0, 8] != y[0][0, 8]),
                    ("hp", x[0][0, 5] != y[0][0, 5]), ("creatures", not np.array_equal(x[3][:, 3:6], y[3][:, 3:6])),
                    ("hand", not np.array_equal(x[1][x[1][:, 0] == 1][:, [4, 5, 12]], y[1][y[1][:, 0] == 1][:, [4, 5, 12]])),
                    ("cards", cards(x[1]) != cards(y[1]))) if bad]
                if why:
                    rec["end"] = dict(parted=i, floor=int(w[17]), why=why); break
                rec["compared"] += 1; names = set()
                for t, (p, q) in enumerate(zip(x + [w[16:80].reshape(1, -1)], y + [np.array(f.gvals).reshape(1, -1)])):
                    if p.shape != q.shape:
                        col = ENTITY.get(t, (None,))[0]
                        if col is None: names.add(f"{t}|size|{p.shape[0]}|{q.shape[0]}"); continue
                        cp = collections.Counter(int(v) for v in p[:, col]) if len(p) else collections.Counter()
                        cq = collections.Counter(int(v) for v in q[:, col]) if len(q) else collections.Counter()
                        names |= {f"{t}|rows|{v}|rust" for v in cp - cq} | {f"{t}|rows|{v}|host" for v in cq - cp}
                    elif not np.array_equal(p, q):
                        col = ENTITY.get(t, (None,))[0]
                        names |= {f"{t}|{c}|{int(p[r, col]) if col is not None else -9}|{int(p[r, c])}|{int(q[r, c])}" for r, c in np.argwhere(p != q)[:40]}
                if names:
                    rec["diff_decisions"] += 1
                    for key in names: rec["cells"][key] = rec["cells"].get(key, 0) + 1
                    if len(rec["cells"]) > 600: rec["cells"] = dict(collections.Counter(rec["cells"]).most_common(400))
                common = [(j, l) for j, r in enumerate(x[15]) for l, t in enumerate(y[15]) if np.array_equal(r, t)] \
                    if not np.array_equal(x[15], y[15]) else [(j, j) for j in range(len(x[15]))]
                common = [(j, l) for j, l in common if j in idx]
                if not common: rec["end"] = dict(no_common_action=i, floor=int(w[17])); break
                j, l, _ = choose(x, common, rng, w[16] == 2)
                write_message(host.stdin, encode_step(f.step_id, l)); f = parse_frame(read_message(host.stdout))
                move(int(idx[j]))
            else:
                rec["end"] = "max_steps"
        except Exception as e:
            rec["end"] = dict(error=f"{type(e).__name__}: {e}"[:400])
            if host is not None: host.kill(); host = None
        finally:
            rust.close()
        rec["seconds"] = round(time.time() - t0, 1); print(json.dumps(rec), file=book, flush=True)
    if host is not None: host.kill()


def report(a):
    vocab = json.loads((ROOT / "vocab" / "vocab.json").read_text(encoding="utf-8"))["categories"]
    def name(t, v):
        cat = ENTITY.get(t, (None, None))[1]
        try: return vocab[cat]["entries"][v] if cat else str(v)
        except (IndexError, KeyError): return str(v)
    def label(key):
        p = key.split("|"); t = int(p[0])
        if p[1] == "rows": return f"{TABLES[t]} rows: {name(t, int(p[2]))} only in {p[3]}"
        if p[1] == "size": return f"{TABLES[t]} rows: rust {p[2]} host {p[3]}"
        cols = COLUMNS.get(t, "").split(); c = int(p[1])
        return f"{TABLES[t]}.{cols[c] if c < len(cols) else c} {'' if p[2] == '-9' else name(t, int(p[2]))}: rust {p[3]} host {p[4]}"
    recs = [json.loads(l) for f in sorted(Path(a.out).glob("games-*.jsonl")) for l in f.read_text(encoding="utf-8").splitlines()]
    for ch in CHARACTERS:
        rs = [r for r in recs if r["character"] == ch]
        if not rs: continue
        comp, diff = sum(r["compared"] for r in rs), sum(r["diff_decisions"] for r in rs)
        errors = sum(isinstance(r["end"], dict) and "error" in r["end"] for r in rs)
        over = sum(r["end"] == "over" for r in rs)
        print(f"{ch}: {len(rs)} games ({over} to the end), {comp} decisions compared, {diff} with a difference ({100 * diff / max(comp, 1):.1f}%), {errors} errors")
        cells = collections.Counter()
        for r in rs: cells.update(r["cells"])
        groups = collections.Counter()
        for key, v in cells.items(): groups["|".join(key.split("|")[:3])] += v
        for g, v in groups.most_common(a.top):
            example = max((kv for kv in cells.items() if kv[0].startswith(g + "|")), key=lambda kv: kv[1])[0]
            print(f"  {v:7d}  {label(example)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("checkout"); ap.add_argument("host"); ap.add_argument("out")
    ap.add_argument("--games", type=int, default=6144); ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--engine", help="a Windows build of sts2-serve instead of the checkout's Linux engine in WSL")
    ap.add_argument("--game-dir", help="SPIREHOST_GAME_DIR for SpireHost"); ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--worker", type=int, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.worker is not None: worker(a, a.worker); sys.exit()
    Path(a.out).mkdir(parents=True, exist_ok=True); a.workers += a.workers % 2   # half of them play Standard, half Dread
    procs = [subprocess.Popen([sys.executable, "-B", __file__] + sys.argv[1:] + ["--worker", str(k)]) for k in range(a.workers)]
    for p in procs: p.wait()
    report(a)
