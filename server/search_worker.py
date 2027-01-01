"""Private pipe to the C# search worker. Only network evaluations happen in Python."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import struct
import subprocess
import threading
import time

from protocol import encode_response, MAX_MESSAGE_BYTES

log = logging.getLogger("coach")
SIZE = struct.Struct("<I")


def send(pipe, data):
    pipe.write(SIZE.pack(len(data)) + data)
    pipe.flush()


def policy(answer):
    probs = [0.] * len(answer["actions"])
    for move in answer["actions"]:
        if not move["out"]:
            probs[move["row"]] = move["prob"]
    return probs


class SearchWorker:
    def __init__(self, root: Path):
        self.dist = root / "dist"
        self.process = None

    def run(self, request, groups, root_answer, evaluate):
        start = time.monotonic()
        watchdog = None
        try:
            if self.process is None or self.process.poll() is not None:
                game_dir = (self.dist / "game-dir.txt").read_text(encoding="utf-8-sig").strip()
                self.process = subprocess.Popen(
                    [self.dist / "search/SpireHost.exe", "--coach-search", "--game-dir", game_dir],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            p = self.process
            # The game's network thread must recover even if a modded room hangs the replay.
            watchdog = threading.Timer(35, p.kill)
            watchdog.daemon = True
            watchdog.start()
            send(p.stdin, encode_response(dict(request, groups=groups, prior=policy(root_answer))))
            while True:
                size, = SIZE.unpack(p.stdout.read(4))
                if not 0 < size <= MAX_MESSAGE_BYTES:
                    raise ValueError("invalid worker message length")
                message = p.stdout.read(size)
                if message.startswith(b"{"):
                    result = json.loads(message)
                    break
                answer = evaluate(message)
                send(p.stdin, encode_response(dict(value=answer["value"], prior=policy(answer))))
        except Exception as exc:
            if self.process is not None:
                self.process.kill()
                self.process.wait()
                self.process = None
            result = dict(status="fallback", reason=str(exc))
        finally:
            if watchdog is not None:
                watchdog.cancel()
        result["ms"] = round((time.monotonic() - start) * 1000)
        if result["status"] == "fallback":
            log.warning("lookahead: %s", result.get("reason"))
        return result
