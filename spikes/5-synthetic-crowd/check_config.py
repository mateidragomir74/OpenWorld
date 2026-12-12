"""Construct a ZoneCounter from app/config/camera.synthetic.json (no thread started, server untouched)."""
import json, os, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(REPO))
from app.sensing.counter import ZoneCounter
cfg = json.load(open(REPO / "app" / "config" / "camera.synthetic.json", encoding="utf-8"))
src = Path(cfg["source"]); src = src if src.is_absolute() else REPO / src
assert src.exists(), src
kw = {k: cfg[k] for k in ("imgsz", "device", "model", "sliced", "max_side") if k in cfg}   # same keys as app/server.py
zc = ZoneCounter(str(src), cfg.get("areas") or cfg.get("polygons"), **kw)
print("ZoneCounter built:", list(zc.areas), kw, "scale", cfg["scale"], "source ok:", src.name)
