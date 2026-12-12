"""Score head blobs on a sim run at the app's live update rate (about 1.7 updates/s) and smoothing windows 3 and 7, from the
run's cached measures (measure_cache_headblob.json); writes nothing.

  python sim/bench/live_rate.py <run> <step>     step = keep every n-th cached sample (2: 3.3/s -> 1.7/s at 10 fps, 3/s -> 1.5/s at 6 fps)
"""
import json, sys
import numpy as np
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import evaluate as E
from app.sensing.counter import Smoother
run, step = sys.argv[1], int(sys.argv[2])
ctx = E.Ctx(run, 3.0)
c = json.loads((ctx.dir / "measure_cache_headblob.json").read_text())
assert c["idx"] == ctx.idx
keep = list(range(0, len(ctx.idx), step))
ctx.idx = [ctx.idx[i] for i in keep]; ctx.t = ctx.t[keep]; ctx.phase = ctx.phase[keep]
ctx.true = {z: v[keep] for z, v in ctx.true.items()}; ctx.vis = {z: v[keep] for z, v in ctx.vis.items()}
samples = [c["samples"][i] for i in keep]
for win in (3, 7):
    est = E.HeadBlob(); est.prepare(ctx); est.calibrate(ctx, samples)
    raw = {z: np.array([s[z] for s in samples]) for z in E.ZONES}
    sm = {z: Smoother(window=win) for z in E.ZONES}
    people = {z: np.array([sm[z].update(est.to_people(z, float(x))) for x in raw[z]], float) for z in E.ZONES}
    r = E.analyse(ctx, raw, people, c["seconds_per_update"])
    v = r["verdict"]; cr = r["crowded"]
    print(f"{run} at {1/(ctx.t[1]-ctx.t[0]):.2f}/s, window {win}: hold MAPE {r['mape_pct']['front']['hold']}%, lag {cr['lag_s']} s, "
          f"hold crossings {cr['hold_crossings_of_line']}, ranking {v['ranking_8_of_10']['value']}, "
          f"verdicts {[k for k, x in v.items() if x['pass']]} pass / {[k for k, x in v.items() if not x['pass']]} fail")
