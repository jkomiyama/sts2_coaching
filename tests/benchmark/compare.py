"""Paired, resumable runs of all four Coach settings on the game's C# engine."""
import argparse
import collections
import ctypes
import hashlib
import json
import multiprocessing as mp
from multiprocessing.connection import wait
import os
from pathlib import Path
import queue
import struct
import subprocess
import sys
import threading
import time
import traceback
import zlib

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
HOST = ROOT / "dist" / os.environ.get("COACH_BENCH_DIR", "bench") / "SpireHost.exe"
GAME = ROOT / "dist/game-dir.txt"
CHARS = "IRONCLAD SILENT DEFECT REGENT NECROBINDER FOOL".split()
SCOPES = ("off", "boss", "elite", "all")
MODES = ("Standard", "Dread")
ALPHABET = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
MODEL_SHA = "2262756d4b203212805d65970ecaaaf5ae574217cbc33430f87589f70cce038b"
WORD = struct.Struct("<i")


def seeds(n):
    # Fixed panel used in tests/win_rate.py. All characters and modes share it.
    seq = np.random.default_rng(20261221).integers(0, 34, (n, 12))
    result = ["".join(ALPHABET[i] for i in row) for row in seq]
    assert len(set(result)) == n
    return result


def completed(out):
    rows = {}
    for file in sorted(out.glob("games-*.jsonl")):
        for line in file.read_bytes().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = r["k"], r["character"], r["mode"], r["scope"]
            if key in rows:
                raise ValueError(f"duplicate result {key}")
            rows[key] = r
    return rows


def first(groups, answer):
    # Merge duplicate cards before applying the 90% skip or choosing the no-search move.
    scores, top = {}, {}
    for a in answer["actions"]:
        if a["out"]:
            continue
        row = a["row"]
        group = groups[row]
        top.setdefault(group, row)
        scores[group] = scores.get(group, 0.) + a["prob"]
    group = max(scores, key=scores.get)
    return top[group], len(scores) == 1 or scores[group] >= .9


def worker(index, args, conn, jobs, taken):
    import torch
    import coach_engine as E
    from protocol import encode_response
    from search_worker import send, policy
    from spire.proto import read_message
    from spire.tokenize import SampleBlock, TokenizerConfig
    torch.set_num_threads(1)
    cfg = json.loads((ROOT / "server/student_config.json").read_bytes())
    options = dict(cfg["tokenizer"], removal_ratings=str(E.VOCAB / "removal-ratings.json"))
    options["token_buckets"] = tuple(options["token_buckets"])
    tok, _ = E._tokenizer_and_catalog(TokenizerConfig(**options))
    removal = E.load_rule(tok.vocab, E.VOCAB / "removal-ratings.json")
    lock, pending, slots = threading.Lock(), queue.SimpleQueue(), {}
    env = dict(os.environ, DOTNET_PROCESSOR_COUNT="2", DOTNET_GCConserveMemory="9",
               DOTNET_EnableDiagnostics="0", DOTNET_TC_QuickJit="0")
    game_dir = GAME.read_text(encoding="utf-8-sig").strip()
    name = f"{args.shard}-{index}"
    log = (args.out / f"games-{name}.jsonl").open("a", encoding="utf-8")
    err = (args.out / f"errors-{name}.jsonl").open("a", encoding="utf-8")

    class Remote(E.Coach):
        def __init__(self, slot):
            self.tok, self.vocab, self.removal = tok, tok.vocab, removal
            self.config, self.temperature = cfg, cfg["combat_temperature"]
            self.meta, self.games = {"updates": 80312}, {}
            self.slot, self.ready = slot, threading.Event()
            slots[slot] = self

        def forward(self, enc, crystal=False):
            self.ready.clear()
            pending.put((self.slot, crystal, enc.samples(copy=True)[0]))
            lock.release()
            try:
                if not self.ready.wait(240):
                    raise TimeoutError("inference worker did not respond")
            finally:
                lock.acquire()
            x = self.answer
            return dict(logits=x[:-2], value=x[-2], pwin_logit=x[-1], floors_pred=0., hp_pred=0.)

    def submit():
        try:
            while True:
                first_item = pending.get()
                if first_item is None:
                    conn.send(None)
                    return
                items = [first_item]
                while not pending.empty():
                    items.append(pending.get())
                ids, flags, samples = zip(*items)
                conn.send((ids, flags, SampleBlock.from_samples(samples)))
        except (EOFError, OSError):
            os._exit(1)

    def receive():
        try:
            while (reply := conn.recv()) is not None:
                for i, result in zip(*reply):
                    slots[i].answer = result
                    slots[i].ready.set()
        except (EOFError, OSError):
            os._exit(1)

    def start(command):
        return subprocess.Popen([HOST, command, "--game-dir", game_dir], stdin=-1, stdout=-1,
                                stderr=subprocess.DEVNULL, env=env, creationflags=subprocess.CREATE_NO_WINDOW)

    def kill(p):
        if p is not None:
            if p.poll() is None:
                p.kill()
            p.wait()

    def search(w, coach, header, replay, save, answer, stats, frame, job, greedy):
        request = dict(hash=header["hash"], groups=header["groups"], replay=replay,
                       prior=policy(answer), save=save)
        send(w.stdin, encode_response(request))
        # Reuse identical leaf evaluations only within this search. The leaf evaluator
        # has no history and all simulations still run, including their rewards.
        cache = {}
        while True:
            m = read_message(w.stdout, 8 << 20)
            if not m:
                raise RuntimeError(f"search process ended: {w.poll()}")
            if m[:1] == b"{":
                result = json.loads(m)
                if result["status"] == "fallback":
                    # Follow the displayed recommendation even on a replay failure.
                    # Selecting only the games in which search succeeded biases win rates.
                    reason = result.get("reason", "unknown")
                    if not stats["fallback"]:
                        key = args.out / f"failed-{job['k']}-{job['character']}-{job['mode']}-{job['scope']}"
                        key.with_suffix(".bin").write_bytes(frame)
                        key.with_suffix(".z").write_bytes(zlib.compress(encode_response(request)))
                    stats["fallback"] += 1
                    stats["replay_mismatch"] += int(reason in ("room replay mismatch", "room replay diverged"))
                    stats["failure: " + reason[:120]] += 1
                    return greedy
                if result["status"] != "ok" or result["visits"] not in (31, 32):
                    raise RuntimeError(f"search did not complete: {result}")
                stats["simulations"] += result["visits"]
                stats["searched"] += 1
                stats["changed"] += int(result["best"] != result["greedy"])
                return result["best"]
            data = bytes(m)
            if data not in cache:
                with lock:
                    leaf = coach.evaluate_leaf(data)
                cache[data] = encode_response(dict(value=leaf["value"], prior=policy(leaf)))
                stats["leaves"] += 1
            send(w.stdin, cache[data])

    def run(hosts, coach, job):
        t = time.monotonic()
        coach.games.clear()
        if hosts[0] is None:
            hosts[0] = start("--benchmark")
        p = hosts[0]
        send(p.stdin, encode_response(job))
        n, prev, save, replay = 0, -1, None, []
        stats = collections.Counter()
        while True:
            m = read_message(p.stdout, 8 << 20)
            if not m:
                raise RuntimeError(f"game process ended: {p.poll()}")
            pos = 4 + WORD.unpack_from(m)[0]
            h = json.loads(m[4:pos])
            if pos == len(m):
                if h["outcome"] not in ("Win", "Loss") and not (
                        h["outcome"] == "Truncated" and h["reason"] == "max_policy_decisions" and n == 6000):
                    raise RuntimeError(f"incomplete game: {h}")
                assert n == h["decisions"] and h["ascension"] == 10
                assert all(h[k] == job[k] for k in ("seed", "dread", "character")), (job, h)
                return dict(**job, win=h["outcome"] == "Win", end=h["reason"] or h["outcome"],
                            decisions=n, floor=h["floor"], elites=h["elites"], bosses=h["bosses"],
                            seconds=round(time.monotonic() - t, 2), stats=dict(stats))
            with lock:
                answer = coach.infer("g", bytes(m[pos:]), prev, n - 1)
            assert not answer["forgot"] and coach.games["g"].pending.step_id == n
            prev, skip = first(h["groups"], answer)
            if h["room"]:
                stats[h["room"]] += 1
            if h["search"]:
                if h["save"]:
                    save, replay = h["save"], h["prefix"]
                if skip:
                    stats["skipped"] += 1
                else:
                    if hosts[1] is None:
                        hosts[1] = start("--coach-search")
                    prev = search(hosts[1], coach, h, replay, save, answer, stats, m[pos:], job, prev)
            if save is not None:
                replay.append(prev)
            n += 1
            p.stdin.write(WORD.pack(prev))
            p.stdin.flush()

    def play(slot):
        coach, hosts = Remote(slot), [None, None]
        try:
            while True:
                with taken.get_lock():
                    if taken.value >= len(jobs):
                        break
                    job = jobs[taken.value]
                    taken.value += 1
                for attempt in range(2):
                    try:
                        result = run(hosts, coach, job)
                        with lock:
                            print(json.dumps(result), file=log, flush=True)
                        break
                    except Exception as e:
                        with lock:
                            print(json.dumps(dict(**job, error=str(e)[:500], attempt=attempt,
                                                  trace=traceback.format_exc()[-900:])), file=err, flush=True)
                        for p in hosts:
                            kill(p)
                        hosts[:] = [None, None]
        finally:
            for p in hosts:
                kill(p)

    io_threads = [threading.Thread(target=fn, daemon=True) for fn in (submit, receive)]
    for th in io_threads:
        th.start()
    threads = [threading.Thread(target=play, args=(i,)) for i in range(args.hosts // args.workers)]
    for th in threads:
        th.start()
        time.sleep(.12)
    for th in threads:
        th.join()
    log.close()
    err.close()
    # Every game has received its last evaluation. Exchange an explicit stop
    # message so a successful close cannot look like a lost GPU process.
    pending.put(None)
    for th in io_threads:
        th.join()
    conn.close()


class Batches:
    """The network's forward on a batch of decisions as a CUDA graph; one shape per (batch, tokens, Crystal Sphere), which only
    grows, by powers of two: a graph takes a second to make."""
    def __init__(self, device, model):
        import torch, coach_engine as E
        from spire.model import BatchFastFlags, GraphRunner, packed_layout, packed_views
        torch.cuda.set_device(device)
        self.torch, self.E, self.layout, self.views = torch, E, packed_layout, packed_views
        self.net, self.tok, _, self.meta = E.load_student(model, torch.device(device))
        self.runner = GraphRunner(self.net, self.tok, max_graphs=128, include_pwin=True); self.runner._has_crystal_mod = False
        self.flags = {c: BatchFastFlags(**{k: getattr(E.FLAGS, k) for k in ("has_multiseat", "has_map_nodes", "has_noncombat_macro")}, has_crystal=c) for c in (False, True)}
        self.caps, self.free = {}, {}

    def go(self, blk, rows, crystal):
        """Starts the forward of the samples `rows`; its result is there once the event is."""
        torch = self.torch; s = self.tok.shape_block(blk, rows); two = lambda n, least: max(1 << (n - 1).bit_length() if n else 0, least)
        need = type(s)(two(s.batch, 8), s.tokens, two(s.actions, 32), *(two(x, 1024) for x in s.astuple()[3:])); key = need.batch, need.tokens, crystal; cap = self.caps.get(key)
        if cap is None or not cap.fits(need):
            if cap is not None: self.runner.drop_shape(cap); self.free.pop((key, cap), None); need = type(need)(*(max(x) for x in zip(cap.astuple(), need.astuple())))
            self.caps[key] = cap = need
        free = self.free.setdefault((key, cap), [])
        if free: st = free.pop()
        else:
            lay, size = self.layout(cap, self.tok.width, 0); buf = torch.empty(size, dtype=torch.uint8, pin_memory=True)
            st = buf, {k: v.numpy() for k, v in self.views(buf, lay).items()}, torch.empty((cap.batch, cap.actions + 2), dtype=torch.float32, pin_memory=True), torch.cuda.Event(), free
        self.tok.collate_block_into(blk, rows, cap, st[1])
        x = self.runner.run_packed(st[0], cap, len(rows), flags=self.flags[crystal])
        st[2][:len(rows)].copy_(x, non_blocking=True); st[3].record()
        return st

    def split(self, blk, crystal):
        """Row groups of at most 128 decisions of similar length."""
        n = np.asarray(blk.counts[:, 0]); c = np.asarray(crystal, bool); groups = []
        for flag in (False, True):
            ix = np.flatnonzero(c == flag); ix = ix[np.argsort(n[ix], kind="stable")]
            groups += [(ix[i:i + 128], flag) for i in range(0, len(ix), 128)]
        return groups


def run_gpu(args, jobs):
    procs, conns = [], []
    taken = mp.Value("i", 0)
    net = Batches(args.device, args.model)
    if net.meta["updates"] != 80312:
        raise ValueError("model version mismatch")
    print(args.device, "model", net.meta["updates"], "jobs", len(jobs), flush=True)
    for i in range(args.workers):
        a, b = mp.Pipe()
        p = mp.Process(target=worker, args=(i, args, b, jobs, taken))
        p.start()
        b.close()
        procs.append(p)
        conns.append(a)
    try:
        flight, buf = collections.deque(), []
        start = last = time.monotonic()
        since, calls, prev = None, 0, 0
        while conns or flight or buf:
            for c in wait(conns, timeout=0 if flight or buf else .1) if conns else []:
                try:
                    request = c.recv()
                    if request is None:
                        c.send(None)
                        continue
                    buf.append((c, *request))
                    since = since or time.monotonic()
                except (EOFError, OSError):
                    conns.remove(c)
                    c.close()
            count = sum(len(x[1]) for x in buf)
            if buf and len(flight) < 2 and (count >= args.hosts * .4 or
                                               time.monotonic() - since > (.025 if flight else .006)):
                batch, buf, since = buf, [], None
                blk = type(batch[0][3]).concat([x[3] for x in batch])
                flags = [f for x in batch for f in x[2]]
                parts = [(net.go(blk, ix, flag), ix) for ix, flag in net.split(blk, flags)]
                flight.append(([(c, ids) for c, ids, _, _ in batch], parts))
            elif flight and (len(flight) == 2 or all(st[3].query() for st, _ in flight[0][1])):
                routes, parts = flight.popleft()
                results = [None] * sum(len(ids) for c, ids in routes)
                for st, ix in parts:
                    st[3].synchronize()
                    out = st[2].numpy()[:len(ix)].copy()
                    st[4].append(st)
                    calls += len(ix)
                    for row, value in zip(ix, out):
                        results[row] = value
                pos = 0
                for c, ids in routes:
                    c.send((ids, results[pos:pos + len(ids)]))
                    pos += len(ids)
            elif flight or buf:
                time.sleep(.0004)
            now = time.monotonic()
            if now - last >= 30:
                print(f"{now-start:.0f}s {calls} evals {(calls-prev)/(now-last):.0f}/s "
                      f"started {taken.value}/{len(jobs)}, {len(conns)} workers, "
                      f"{net.torch.cuda.max_memory_reserved()/2**30:.1f} GiB", flush=True)
                last, prev = now, calls
        for p in procs:
            p.join()
            if p.exitcode:
                raise RuntimeError(f"worker {p.pid} failed ({p.exitcode})")
    finally:
        for c in conns:
            c.close()
        for p in procs:
            p.join(timeout=3)
            if p.is_alive():
                p.terminate()
                p.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--games", type=int, default=1024)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--hosts", type=int, default=128)
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--scopes", nargs="+", choices=SCOPES, default=SCOPES)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards or args.hosts % args.workers:
        parser.error("invalid shard or number of hosts")
    if not HOST.exists():
        parser.error("build the benchmark first")
    with args.model.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL_SHA:
            parser.error("expected the published 80312 checkpoint")
    args.out.mkdir(parents=True, exist_ok=True)
    done = completed(args.out)
    jobs = [dict(k=k, seed=seed, character=char, mode=mode, dread=mode == "Dread", scope=scope)
            for k, seed in enumerate(seeds(args.games)) for i, char in enumerate(CHARS)
            for j, mode in enumerate(MODES) if (k * 12 + i * 2 + j) % args.shards == args.shard
            for scope in args.scopes if (k, char, mode, scope) not in done]
    if not jobs:
        return
    ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)
    run_gpu(args, jobs)
    missing = set((r["k"], r["character"], r["mode"], r["scope"]) for r in jobs) - completed(args.out).keys()
    if missing:
        raise RuntimeError(f"{len(missing)} games missing, inspect errors and resume")


if __name__ == "__main__":
    main()
