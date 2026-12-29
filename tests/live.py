"""Exercise the actual feed during tools/deploy.py test --versus."""
import json
from pathlib import Path
import socket
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from receiver import discover, frames


def run():
    host = discover(6500, 6)
    deadline = time.monotonic() + 660
    last = None
    disconnects = 0
    samples = []
    saved = False
    while time.monotonic() < deadline:
        try:
            with socket.socket() as slow:
                slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 512)
                slow.settimeout(3)
                slow.connect((host, 4343))  # Deliberately never read this client.
                for frame in frames(host, 4343):
                    now = time.monotonic()
                    if now > deadline:
                        raise AssertionError("Timed out before results")
                    players = frame["players"]
                    state = frame["state"]
                    key = state, [p["stocks"] for p in players], frame["winner_slot"]
                    if key != last:
                        print(state, frame["stage"], key[1:], frame["remaining_frames"], flush=True)
                        last = key
                    if state == "in_game":
                        assert len(players) == 2 and players[0]["slot"] < players[1]["slot"]
                        samples.append(now)
                        if len(samples) == 101:
                            print("100 intervals:", round(100/(now-samples[0]), 2), "Hz", flush=True)
                        if not saved and any(p["damage"] for p in players):
                            (ROOT/"example.json").write_text(json.dumps(frame, ensure_ascii=False, indent=2)+"\n",
                                                            encoding="utf-8")
                            saved = True
                    if state == "results" and frame["winner_slot"] is not None:
                        assert frame["winner_slot"] in [p["slot"] for p in players]
                        print(json.dumps(frame), "stale disconnects:", disconnects, flush=True)
                        assert saved
                        return
        except (ConnectionError, TimeoutError):
            if samples:
                print("Connected window:", len(samples), "frames", flush=True)
            disconnects += 1
            samples.clear()
            time.sleep(.5)
    raise AssertionError("No complete match received")


if __name__ == "__main__":
    run()
