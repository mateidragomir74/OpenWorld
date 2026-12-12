"""Deterministic capture of the crowd simulator: plays a scenario in headless Edge (GPU) and writes frames, truth and a video.

  python sim/bench/capture.py sim/bench/scenarios/example.json --run example [--width 1920 --height 1080] [--fps 10]
  python sim/bench/capture.py --random 40 --seed 3 [--run random_3]
  python sim/bench/capture.py sim/bench/scenarios/example.json --run det --check-determinism

Scenario JSON: {"seed": 7, "duration_s": 45, "capture_fps": 10, "steps_per_second": 30,
                "initial": {"front": 224, "back": 606, "total": 1300, "weather": "clear", "camPreset": "mast", ...any sim.set key...},
                "timeline": [{"t": 10, "set": {"front": 560, "back": 472}}, {"t": 35, "action": "disperse", "share": 0.25}]}
Actions: "surge" (share of the back area into the pen), "disperse" (share of the pen to the bars and sides), or "set" with any
sim.set() keys. Events apply at the first captured frame at or after t; frame k shows simulation time k / capture_fps.

Output in data/sim/<run>/ (git-ignored): frames/NNNNN.jpg, truth.csv, people.jsonl, areas.json, scenario.json, video.mp4.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import socket
import subprocess
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
REPO = SIM.parent
DATA = REPO / "data" / "sim"
PY = sys.executable
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")


def free_port(start: int) -> int:
    for p in range(start, start + 200):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("no free port")


def kill(pid: int):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


class Session:
    """One sim server + one headless Edge. Both are stopped by PID on exit."""

    def __init__(self, width=1920, height=1080, server_port=None, debug_port=None, headless=True):
        self.width, self.height = width, height
        self.pids: list[int] = []
        self.sport = server_port or free_port(8790)
        self.dport = debug_port or free_port(9400)
        self.errors: list[str] = []
        self._id = 0
        self.ws = None

    def __enter__(self):
        DATA.mkdir(parents=True, exist_ok=True)
        srv = subprocess.Popen([PY, str(SIM / "serve.py"), "--port", str(self.sport), "-q"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.pids.append(srv.pid)
        import urllib.request
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.sport}/index.html", timeout=1).read(10)
                break
            except Exception:
                time.sleep(0.2)
        prof = Path(os.environ.get("TEMP", ".")) / f"edge-bench-{self.dport}"
        args = [EDGE, "--headless=new", "--enable-gpu", "--use-angle=d3d11", "--ignore-gpu-blocklist", "--force_high_performance_gpu",
                f"--window-size={self.width},{self.height}", f"--remote-debugging-port={self.dport}", f"--user-data-dir={prof}",
                "--no-first-run", "--no-default-browser-check", "--disable-gpu-vsync", "--disable-frame-rate-limit",
                "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
                "--enable-unsafe-swiftshader=false", "about:blank"]
        edge = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.pids.append(edge.pid)
        from websockets.sync.client import connect
        wsurl = None
        for _ in range(80):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{self.dport}/json/list", timeout=1).read())
                wsurl = next(t["webSocketDebuggerUrl"] for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        if not wsurl:
            self.__exit__(None, None, None)
            raise RuntimeError("edge did not start")
        self.ws = connect(wsurl, max_size=None, open_timeout=20)
        for m in ("Runtime.enable", "Log.enable", "Page.enable"):
            self.send(m)
        return self

    def __exit__(self, *a):
        try:
            if self.ws:
                self.ws.close()
        except Exception:
            pass
        for pid in reversed(self.pids):
            kill(pid)
        self.pids.clear()

    # ---- DevTools protocol
    def send(self, method, params=None, timeout=600):
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        t0 = time.time()
        while True:
            raw = self.ws.recv(timeout=max(1, timeout - (time.time() - t0)))
            d = json.loads(raw)
            if d.get("id") == mid:
                if "error" in d:
                    raise RuntimeError(f"{method}: {d['error']}")
                return d["result"]
            m = d.get("method")
            if m == "Runtime.exceptionThrown":
                e = d["params"]["exceptionDetails"]
                self.errors.append("EXC " + (e.get("exception", {}).get("description") or e.get("text", "")))
            elif m == "Runtime.consoleAPICalled" and d["params"]["type"] == "error":
                self.errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in d["params"]["args"]))
            elif m == "Log.entryAdded" and d["params"]["entry"]["level"] == "error":
                self.errors.append(d["params"]["entry"]["text"] + " " + d["params"]["entry"].get("url", ""))

    def eval(self, expr, timeout=600):
        r = self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": False}, timeout)
        if "exceptionDetails" in r:
            raise RuntimeError("eval: " + str(r["exceptionDetails"].get("exception", {}).get("description", r["exceptionDetails"])))
        return r["result"].get("value")

    def open(self, query=""):
        q = f"?manual=1&w={self.width}&h={self.height}" + (("&" + query) if query else "")
        self.send("Page.navigate", {"url": f"http://127.0.0.1:{self.sport}/index.html{q}"})
        for _ in range(600):
            try:
                if self.eval("window.simReady === true", 10):
                    return
            except Exception:
                pass
            time.sleep(0.25)
        raise RuntimeError("page not ready: " + "; ".join(self.errors[:3]))

    def gpu(self):
        return self.eval("sim.gpu")

    def wait_play(self, label=""):
        t0 = time.time()
        last = -1
        while True:
            st = self.eval("JSON.stringify(sim.playState)")
            st = json.loads(st)
            if st["error"]:
                raise RuntimeError("play failed: " + st["error"])
            if st["done"] and not st["running"]:
                return st, time.time() - t0
            if st["frame"] != last and st["frame"] % 100 == 0:
                last = st["frame"]
                print(f"  {label} frame {st['frame']}/{st['frames']}  {time.time() - t0:.0f}s", flush=True)
            time.sleep(0.5)

    # ---- running things
    def play(self, scn: dict, run: str, encode=True, label=""):
        self.open()
        t0 = time.time()
        self.eval(f"sim.play({json.dumps(scn)}, {json.dumps(run)})")
        st, secs = self.wait_play(label or run)
        n = st["frame"]
        out = {"run": run, "frames": n, "seconds": secs, "frames_per_s": n / secs, "gpu": self.gpu(), "errors": list(self.errors)}
        rd = DATA / run
        if encode:
            out["encode_s"] = encode_video(rd, scn.get("capture_fps", 10), self.width)
        (rd / "capture_info.json").write_text(json.dumps(out, indent=1))
        return out

    def play_random(self, scenes: list, run: str):
        self.open()
        t0 = time.time()
        self.eval(f"sim.playRandom({json.dumps(scenes)}, {json.dumps(run)})")
        st, secs = self.wait_play(run)
        return {"run": run, "frames": st["frame"], "seconds": secs, "frames_per_s": st["frame"] / secs, "errors": list(self.errors)}


def encode_video(rd: Path, fps: int, width: int) -> float:
    t0 = time.time()
    mbps = 8 if width <= 1920 else 24
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(rd / "frames" / "%05d.jpg"), "-c:v", "libx264",
                    "-b:v", f"{mbps}M", "-pix_fmt", "yuv420p", "-preset", "medium", str(rd / "video.mp4")], check=True)
    return time.time() - t0


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ random scenes
WEATHERS = ["clear", "overcast", "haze", "fog", "rain", "dusk", "night"]


def random_scenes(n: int, seed: int) -> list:
    rnd = random.Random(seed)
    out = []
    for k in range(n):
        front = rnd.choice([0, 0, rnd.randint(1, 120), rnd.randint(100, 900), rnd.randint(100, 900), 900])
        back = rnd.choice([0, rnd.randint(1, 150), rnd.randint(100, 900), rnd.randint(100, 900), 900])
        h = round(rnd.uniform(6, 40), 1)
        dist = round(rnd.uniform(30, 62), 1)
        aim = rnd.uniform(-24, -6)
        import math
        pitch = round(math.degrees(math.atan2(h, aim + dist)), 1)
        weather = rnd.choice(WEATHERS)
        p = {"front": front, "back": back, "total": front + back + 28 + rnd.randint(14, 260), "clump": round(rnd.random(), 2), "energy": round(rnd.random(), 2),
             "penW": round(rnd.uniform(8, 30) * 2) / 2, "penD": round(rnd.uniform(6, 13) * 2) / 2, "weather": weather,
             "camPreset": "custom", "camH": h, "camDist": dist, "camPitch": max(3, min(85, pitch)), "lens": rnd.choice([18, 24, 24, 28, 35, 50]),
             "exposure": round(rnd.uniform(-0.5, 0.5), 2), "grain": round(rnd.uniform(0, 1), 2), "soft": round(rnd.uniform(0, 1), 2), "vignette": round(rnd.uniform(0, 1), 2)}
        if weather in ("clear", "overcast", "haze") and rnd.random() < 0.7:
            p["sunEl"] = round(rnd.uniform(6, 65), 1)
            p["sunAz"] = round(rnd.uniform(120, 260))
        out.append({"index": k, "seed": rnd.randint(1, 10 ** 6), "params": p, "steps": 60})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", nargs="?")
    ap.add_argument("--run", default=None)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--fps", type=int, default=None, help="capture rate (overrides the scenario)")
    ap.add_argument("--random", type=int, default=0, help="N random single-frame scenes")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--check-determinism", action="store_true", help="play the scenario twice and compare truth.csv byte for byte")
    ap.add_argument("--no-video", action="store_true")
    a = ap.parse_args()
    if a.random:
        run = a.run or f"random_{a.seed}"
        with Session(a.width, a.height) as s:
            print("GPU:", (s.open() or s.gpu()))
            res = s.play_random(random_scenes(a.random, a.seed), run)
        print(json.dumps(res, indent=1))
        return
    if not a.scenario:
        ap.error("scenario file or --random N required")
    scn = json.loads(Path(a.scenario).read_text())
    if a.fps:
        scn["capture_fps"] = a.fps
    run = a.run or Path(a.scenario).stem
    with Session(a.width, a.height) as s:
        res = s.play(scn, run, encode=not a.no_video)
        print(json.dumps(res, indent=1))
        if a.check_determinism:
            h1 = sha(DATA / run / "truth.csv"), sha(DATA / run / "people.jsonl")
            res2 = s.play(scn, run + "_again", encode=False)
            h2 = sha(DATA / (run + "_again") / "truth.csv"), sha(DATA / (run + "_again") / "people.jsonl")
            print("truth.csv sha256:", h1[0][:16], h2[0][:16], "IDENTICAL" if h1[0] == h2[0] else "DIFFERENT")
            print("people.jsonl sha256:", h1[1][:16], h2[1][:16], "IDENTICAL" if h1[1] == h2[1] else "DIFFERENT")


if __name__ == "__main__":
    main()
