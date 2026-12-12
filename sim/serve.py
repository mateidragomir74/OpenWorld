"""Static server for the crowd simulator. Standard library only.  python sim/serve.py --port 8780"""
import argparse, json, os, re, shutil, sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("SIM_DATA") or os.path.join(os.path.dirname(ROOT), "data", "sim")   # large outputs (git-ignored)
RUN_OK = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
ZONES = ["front", "back", "bar1", "bar2"]


LAST_TRUTH = {}


class Handler(SimpleHTTPRequestHandler):
    # Windows mimetypes can answer text/plain for .js, which breaks module loading: pin the types.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript",
                      ".json": "application/json", ".html": "text/html", ".css": "text/css", ".jpg": "image/jpeg", ".png": "image/png"}

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    # ---- capture endpoints: POST /post/<begin|frame|truth|file|end>?run=<name>&n=<frame>&name=<file>
    def do_POST(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if not u.path.startswith("/post/") or not RUN_OK.match(q.get("run", "")):
                return self.send_error(400, "bad request")
            kind, run = u.path[6:], q["run"]
            rd = os.path.join(DATA, run)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if kind == "begin":
                LAST_TRUTH[run] = -1
                if os.path.isdir(rd):
                    shutil.rmtree(rd)
                os.makedirs(os.path.join(rd, "frames"))
                with open(os.path.join(rd, "truth.csv"), "w", newline="") as f:
                    f.write("frame,time_s,step,total_on_site," + ",".join(f"{z}_count,{z}_visible,{z}_per_m2" for z in ZONES) + "\n")
                open(os.path.join(rd, "people.jsonl"), "w").close()
            elif kind == "frame":
                with open(os.path.join(rd, "frames", "%05d.jpg" % int(q["n"])), "wb") as f:
                    f.write(body)
            elif kind == "truth":
                t = json.loads(body)
                if t["frame"] > LAST_TRUTH.get(run, -1):        # a retried post that was already written is ignored
                    LAST_TRUTH[run] = t["frame"]
                    zs = {z["name"]: z for z in t["zones"]}
                    row = [str(t["frame"]), "%.4f" % t["time_s"], str(t["step"]), str(t["total"])]
                    for z in ZONES:
                        row += [str(zs[z]["count"]), str(zs[z]["visible"]), "%.4f" % zs[z]["per_m2"]]
                    with open(os.path.join(rd, "truth.csv"), "a", newline="") as f:
                        f.write(",".join(row) + "\n")
                    people = [{"id": p[0], "zone": p[1], "feet": [p[2], p[3]], "head": [p[4], p[5]], "visible_px": p[6], "head_visible": p[7], "x": p[8], "y": p[9], "state": p[10], "role": p[11], "in_frame": p[12]} for p in t["people"]]
                    with open(os.path.join(rd, "people.jsonl"), "a") as f:
                        f.write(json.dumps({"frame": t["frame"], "time_s": t["time_s"], "people": people}, separators=(",", ":")) + "\n")
            elif kind == "file":
                name = q.get("name", "")
                if not re.match(r"^[A-Za-z0-9_.-]{1,60}$", name):
                    return self.send_error(400, "bad file name")
                with open(os.path.join(rd, name), "wb") as f:
                    f.write(body)
            elif kind == "end":
                pass
            else:
                return self.send_error(404, "unknown")
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")
        except Exception as e:  # noqa: BLE001
            self.send_error(500, str(e)[:100])

    def log_message(self, fmt, *args):
        if "-q" not in sys.argv:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8780)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("-q", action="store_true", help="no request log")
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"crowd-sim on http://{a.host}:{a.port}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
