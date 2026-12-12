"""Test launcher: the normal app (Beach, Please!) but every quest counts as "filling too slowly" after 10 s, so the reward
escalation ("Reward raised") can be seen in a browser. In the real config the simulated crowd fills quests fast enough that it never fires.
Same flags as app.server:  python sim/tools/slow_quests_server.py --host 127.0.0.1 --port 3081 --no-camera --speed 10
Only a temporary copy of the site config is changed (in the system temp folder); the repo files stay as they are."""
import json, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app import ui_state  # noqa: E402

cfg = json.loads((ROOT / "app/config/festival.beachplease.json").read_text(encoding="utf-8"))
cfg["thresholds"].update({"escalate_every_s": 100, "escalate_below": 1.01})
tmp = Path(tempfile.mkdtemp(prefix="slowq-")) / "festival.slow.json"
tmp.write_text(json.dumps(cfg), encoding="utf-8")
ui_state.SITES["beachplease"] = tmp

from app import server  # noqa: E402
sys.argv = [sys.argv[0], *sys.argv[1:]]
server.main()
