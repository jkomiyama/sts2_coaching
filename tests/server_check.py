"""Starts the coach's server as the mod does and talks to it over TCP: python tests/server_check.py [device] [frames.pkl of play_engine.py]"""
import pickle, socket, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "server"))
from protocol import AdvisorClient
from spire.proto import parse_frame
from spire.schema import G, Kind
device, frames = (sys.argv[1:] + ["auto"])[0], sys.argv[2] if len(sys.argv) > 2 else None
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
log = Path(tempfile.mkdtemp()) / "server.log"; server = [sys.executable, "-u", str(ROOT / "server" / "coach_server.py"), "--port", str(port), "--device", device]
game = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])   # stands for the game
p = subprocess.Popen(server + ["--parent-pid", str(game.pid), "--log", str(log)], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
try:
    t = time.time(); c = None
    while c is None and time.time() - t < 40 and p.poll() is None:
        try: c = AdvisorClient(port=port, timeout=40).connect()
        except OSError: pass
    assert c, log.read_text(encoding="utf-8")
    print("connected after %.1f s" % (time.time() - t)); hello = c.hello(); print(hello, "after %.1f s" % (time.time() - t)); assert hello["ok"]
    if frames:
        fr = pickle.load(open(frames, "rb")); fr = [x for x in fr if x[0] == fr[0][0]][:120]; ms = []
        for i, (_, _, data, _) in enumerate(fr):
            t = time.time(); r = c.infer(i, "g", data, peek=True); ms.append((time.time() - t) * 1e3); assert r["ok"] and r["id"] == i, r
        print("round trip: median %.0f ms, longest %.0f ms" % (sorted(ms)[len(ms) // 2], max(ms))); print({k: v for k, v in r.items() if k != "actions"}, r["actions"][:3])
        # A run as the mod sends it: every decision with the player's move before it, looks at a map in between, and back to the open decision.
        map_frame = next((x[2] for x in fr if parse_frame(x[2]).gvals[G.KIND] == Kind.MAP), None); assert map_frame; prev = (-1, None); looks = 0
        for i, (_, _, data, _) in enumerate(fr):
            f = parse_frame(data); r = c.infer(i, "h", data, prev_action=prev[0], prev_step_id=prev[1]); assert r["ok"] and not r["forgot"], (i, r)
            if i % 3 == 0:
                look = c.infer(i, "h", map_frame, peek=True); assert look["ok"], look
                again = c.infer(i, "h", data, peek=True); assert again["ok"] and again["actions"] == r["actions"], again; looks += 1
            prev = (r["actions"][0]["row"], int(f.step_id))
        print("a run with", len(fr), "decisions and", looks, "looks at the map: no move forgotten")
    bad = c.infer(1, "g", b"x"); print(bad); assert not bad["ok"]
    bad = c.call({"op": "what"}); print(bad); assert not bad["ok"]
    second = subprocess.run(server, capture_output=True, text=True, timeout=30); print("a second server on the port: exit", second.returncode); assert second.returncode == 3
    assert c.hello()["ok"]; game.kill(); game.wait(); print("the game ended: server exit", p.wait(10)); assert p.returncode == 0
    print("PASS")
finally:
    game.kill(); p.kill()
