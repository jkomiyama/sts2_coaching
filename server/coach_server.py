"""The coach's local inference server: the mod sends a decision frame over TCP (protocol.py), the server answers with the AI's opinion.

    python server/coach_server.py [--port 47810] [--device auto|cuda:0|cuda:1|cpu] [--model models/coach-latest-ema.pt]
                                  [--parent-pid PID] [--log FILE]

The mod starts it hidden with the game (--parent-pid: it ends when the game does). It listens on this computer only.
"""
from __future__ import annotations

import argparse, logging, logging.handlers, os, socket, sys, threading, time
from pathlib import Path

from protocol import WireError, decode_request, encode_response, read_message, write_message

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("coach")
PORT_IN_USE = 3   # exit code


def end_with(pid: int) -> None:
    """Ends this process when process `pid` ends."""
    if sys.platform == "win32":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True); k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)   # SYNCHRONIZE
        if h: k.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF)
    else:
        child = os.getppid() == pid   # (started by the mod: an ended game can stay visible as a zombie, but its children get a new parent)
        while not child or os.getppid() == pid:
            try: os.kill(pid, 0)
            except OSError: break
            time.sleep(1)
    log.info("the game (process %d) has ended", pid)
    logging.shutdown(); os._exit(0)


def serve(conn: socket.socket, ready: threading.Event, coach: list) -> None:
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    with conn:
        try:
            while (data := read_message(conn)) is not None:
                ready.wait()   # (a client that connects while the model loads gets its answer when it is loaded)
                header = {}
                try:
                    header, frame = decode_request(data)
                    answer = coach[0].handle(header, frame)
                except Exception as e:
                    log.exception("request %s failed", {k: header.get(k) for k in ("op", "id", "game")})
                    answer = dict(ok=False, error=f"{type(e).__name__}: {e}")
                if "id" in header: answer = dict(answer, id=header["id"])
                write_message(conn, encode_response(answer))
        except (OSError, WireError) as e: log.info("connection closed: %s", e)


def main() -> None:
    a = argparse.ArgumentParser(); a.add_argument("--port", type=int, default=47810); a.add_argument("--device", default="auto")
    a.add_argument("--model", type=Path, default=ROOT / "models" / "coach-latest-ema.pt")
    a.add_argument("--parent-pid", type=int, default=0); a.add_argument("--log", type=Path); a = a.parse_args()
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if a.log:
        a.log.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(a.log, maxBytes=2_000_000, backupCount=1, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    if a.parent_pid: threading.Thread(target=end_with, args=(a.parent_pid,), daemon=True).start()
    s = socket.socket()
    if sys.platform == "win32": s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else: s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try: s.bind(("127.0.0.1", a.port))
    except OSError as e:
        log.error("port %d is in use: %s", a.port, e); sys.exit(PORT_IN_USE)
    s.listen(8)
    ready, coach = threading.Event(), []

    def accept() -> None:
        while True: threading.Thread(target=serve, args=(s.accept()[0], ready, coach), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()
    log.info("loading %s", a.model)
    try:
        from coach_engine import Coach
        coach.append(Coach(a.model, a.device))
    except Exception as e:
        log.exception("the model could not be loaded")
        print(f"ERROR {type(e).__name__}: {e}", file=sys.stderr, flush=True); logging.shutdown(); os._exit(1)
    ready.set(); log.info("ready on 127.0.0.1:%d", a.port)
    try:
        while True: time.sleep(3600)
    except KeyboardInterrupt: pass


if __name__ == "__main__": main()
