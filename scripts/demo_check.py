"""Walk the whole demo path against a running server and print a pass/fail line per step.

  .venv/Scripts/python.exe scripts/demo_check.py <organizer_token> <join_token> [clip.mp4] [base_url]

Start the server first (with the camera, so the crowded zone comes from the video):
  .venv/Scripts/python.exe -m app.server --port 8765 --speed 10 --llm --site default
Writes data/demo_check.json. Exit code 0 only if every step passed.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx

ORG, JOIN = sys.argv[1], sys.argv[2]
CLIP = Path(sys.argv[3]) if len(sys.argv) > 3 else None
BASE = (sys.argv[4] if len(sys.argv) > 4 else "http://127.0.0.1:8765").rstrip("/")
c = httpx.Client(timeout=120)
steps = []


def step(name, ok, detail=""):
    steps.append({"step": name, "ok": bool(ok), "detail": detail})
    print(("PASS  " if ok else "FAIL  ") + name + (f"  [{detail}]" if detail else ""), flush=True)
    return ok


def snap():
    return c.get(f"{BASE}/api/snapshot", params={"k": ORG}).json()


def wait(fn, seconds, every=0.5):
    end = time.time() + seconds
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return None


def zone(s, zid):
    return next(z for z in s["zones"] if z["id"] == zid)


c.post(f"{BASE}/api/scenario/reset", params={"k": ORG})
s = wait(lambda: (lambda x: x if x["camera"].get("available") and x["camera"].get("areas") and any(a.get("count") for a in x["camera"]["areas"]) else None)(snap()), 90)
if step("1 camera gives a live count per area", s, s and ", ".join(f"{a['name']}: {a['count']} people" for a in s["camera"]["areas"])):
    f, b = zone(s, "main_front"), zone(s, "main_back")
    step("1 camera-driven zones are marked as camera, front is the crowded one",
         f["source"] == "camera" and b["source"] == "camera" and f["fill"] >= 0.85 and b["fill"] < f["fill"], f"front {f['fill']:.0%}, back {b['fill']:.0%}")
else:
    c.post(f"{BASE}/api/scenario/surge_main", params={"k": ORG})
    step("1 (no camera) simulated surge used instead", True)
c.post(f"{BASE}/api/scenario/bar_nord_idle", params={"k": ORG})
s = wait(lambda: (lambda x: x if any(t.get("idle") for t in x.get("taps", []) if isinstance(t, dict)) or zone(x, "bar_nord").get("idle") else None)(snap()), 60)
step("1 simulated wristband taps flag Bar Nord as idle", s)

phones = []
for tastes in (["trap"], ["house"], ["manele", "pop"]):
    j = c.post(f"{BASE}/api/fan/join", json={"token": JOIN, "tastes": tastes}).json()
    phones.append({"sid": j["sid"], "tastes": tastes, "name": j["state"]["fan"]["name"]})
step("3 three phones join without giving a name", len(phones) == 3, ", ".join(p["name"] for p in phones))

drafts = wait(lambda: (lambda d: d if any(q["proof"] == "tap" for q in d) and any(q["proof"] == "clip" and q["drafted_by"] != "social" for q in d) else None)(snap()["quests"]["drafts"]), 90)
step("2 the system drafts a walk quest and a film quest", drafts, drafts and "; ".join(f"{q['title']} ({q['drafted_by']})" for q in drafts))
if not drafts:
    sys.exit(1)
llm = wait(lambda: [q for q in snap()["quests"]["drafts"] if q["drafted_by"] == "llm"], 45)
step("2 the language model rewrote at least one draft before approval", llm, llm and llm[0]["title"])
drafts = snap()["quests"]["drafts"]
go = next(q for q in drafts if q["proof"] == "tap" and q["source"]["id"] == "main_front") if any(q["proof"] == "tap" and q["source"]["id"] == "main_front" for q in drafts) else next(q for q in drafts if q["proof"] == "tap")
film = next((q for q in drafts if q["film_type"] == "dispersal_angle"), None) or next(q for q in drafts if q["proof"] == "clip" and q["drafted_by"] != "social")
EDITED = "Free drink at Bar Nord, 3 minutes away"
r = c.post(f"{BASE}/api/quests/{go['id']}/approve", params={"k": ORG}, json={"title": EDITED, "slots": max(20, go["slots"] - 10)}).json()
live = next((q for q in snap()["quests"]["active"] if q["id"] == go["id"]), None)
step("2 organizer edits the walk quest, then approves it", r.get("ok") and live and live["title"] == EDITED and live["slots"] <= max(20, go["slots"] - 10),
     f"title set to '{EDITED}', slots {go['slots']} to {live and live['slots']}; {go['source']['name']} to {go['dest']['name']}, paid by {go['funded_by']}")
r = c.post(f"{BASE}/api/quests/{film['id']}/approve", params={"k": ORG}).json()
step(f"2 organizer approves: {film['title']}", r.get("ok"), f"{film['source']['name']} to {film['dest']['name']}, {film['slots']} slots, paid by {film['funded_by']}")


def state(p):
    return c.get(f"{BASE}/api/fan/{p['sid']}/state").json()


def offers(p):
    return state(p)["offers"]


got = wait(lambda: all(offers(p) for p in phones), 15)
titles = [offers(p)[0]["title"] for p in phones] if got else []
step("3 every phone receives an offer", got, " | ".join(titles))
bodies = [next((o["body"] for o in offers(p) if o["id"] == film["id"]), offers(p)[0]["body"]) for p in phones] if got else []
step("3 phones with different tastes see different wording on the unedited quest", len(set(bodies)) > 1, f"{len(set(bodies))} distinct messages for the film quest")
step("3 every phone shows the organizer's edited title for the edited quest", got and all(any(o["id"] == go["id"] and o["title"] == EDITED for o in offers(p)) for p in phones))

b = phones[1]
ob = next((o for o in offers(b) if o["id"] == film["id"]), None)
fr = c.post(f"{BASE}/api/fan/{b['sid']}/accept/{film['id']}")
film_ok = fr.status_code == 200 and fr.json().get("ok")
film_detail = f"{film['title']}; offered to this phone: {bool(ob)}; reply {fr.status_code} {fr.text[:120]}"
a = phones[0]
oa = next((o for o in offers(a) if o["id"] == go["id"]), None)
ok = oa and c.post(f"{BASE}/api/fan/{a['sid']}/accept/{go['id']}").json().get("ok")
step("4 a fan accepts the walk quest", ok, f"reward: {oa['reward']['label']}" if oa else "quest not offered to this phone")
r = c.post(f"{BASE}/api/fan/{a['sid']}/complete/{go['id']}").json()
step("4 the fan completes it with a (simulated) wristband tap", r.get("ok"), str(r.get("reward") or r.get("reason") or "")[:80])
step("4 the fan's level or completed count went up", state(a)["fan"]["completed_count"] >= 1)

moved = wait(lambda: (lambda x: x if x["stats"]["people_moved"]["value"] >= 20 else None)(snap()), 90, 1)
step("4 the simulated crowd responds", moved, moved and f"{moved['stats']['people_moved']['value']} people moved, {len(moved['movers'])} walking dots")
s = snap()
live = next((q for q in s["quests"]["active"] + s["quests"]["closed"] if q["id"] == go["id"]), None)
step("4 accepted never exceeds the slots", live and live["accepted"] <= live["slots"], live and f"{live['accepted']} of {live['slots']}")

if CLIP and CLIP.exists():
    step("5 a second fan accepts the film quest", film_ok, film_detail)
    t0 = time.time()
    up = c.post(f"{BASE}/api/fan/{b['sid']}/clip/{film['id']}?consent=1", files={"file": (CLIP.name, CLIP.read_bytes(), "video/mp4")})
    step("5 the clip upload is accepted", up.status_code == 200, f"{CLIP.stat().st_size / 1e6:.1f} MB, HTTP {up.status_code} {up.text[:80]}")
    ready = wait(lambda: (lambda cl: cl if cl and cl.get("status") in ("ready", "failed") else None)(state(b).get("clip")), 120, 1)
    secs = round(time.time() - t0, 1)
    step("5 the auto-edit comes back", ready and ready["status"] == "ready", f"{secs} s from upload to ready; {ready}"[:200])
    if ready and ready.get("status") == "ready":
        url = ready.get("edit_url") or ready.get("url")
        out = Path("data/work/demo_check_edit.mp4")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(c.get(BASE + url).content)
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name:format=duration",
                                "-of", "json", str(out)], capture_output=True, text=True).stdout
        info = json.loads(probe)
        v, dur = info["streams"][0], float(info["format"]["duration"])
        # a clip selected for the social pack gets the leading template's edit, which may be 7, 15 or 30 s long
        lengths = (7, 15, 30) if ready.get("selected") else (15,)
        step("5 the edit is a vertical video of the expected length", (v["width"], v["height"]) == (1080, 1920) and any(abs(dur - n) < 0.3 for n in lengths),
             f"{v['width']}x{v['height']} {v['codec_name']} {dur:.1f} s{' (selected for social)' if ready.get('selected') else ''}")
        other = c.get(f"{BASE}{url.replace(b['sid'], phones[2]['sid'])}") if b["sid"] in url else None
        if other is not None:
            step("5 another fan cannot fetch that edit", other.status_code in (401, 403, 404), f"HTTP {other.status_code}")
    pack = c.get(f"{BASE}/api/artist/pack", params={"k": ORG}).json()
    t = pack["totals"]
    step("5 the clip is in the artist's morning pack", t["edits_ready"] >= 1, f"{t['clips_received']} received, {t['edits_ready']} edits ready; " + ", ".join(f"{x['artist']}: {x['ready']}" for x in pack["sets"]))

s = snap()
src = s["stats"]["source"]
gap = src["fill_without_quests"] - src["fill_now"]
step("4 the crowded zone reads lower with quests than without, at the same instant (simulated moves on top of the camera count)",
     src["moved_out"] > 0 and gap > 0, f"{src['fill_without_quests']:.1%} without quests, {src['fill_now']:.1%} with; {src['moved_out']} people moved out of {src['name']}")
for sp in ("heineken", "cocacola"):
    rec = c.get(f"{BASE}/api/sponsor/{sp}", params={"k": ORG})
    body = rec.json() if rec.status_code == 200 else {}
    step(f"6 sponsor receipt for {sp}", rec.status_code == 200, json.dumps({k: body.get(k) for k in ("visitors", "clips", "fees_total", "reward_cost", "cost_per_visit", "budget_left") if k in body})[:200])
anon = httpx.Client(timeout=30)
step("organizer data is refused without the token", anon.get(f"{BASE}/api/snapshot").status_code == 401 and anon.get(f"{BASE}/api/artist/pack").status_code == 401)
flags = s["stats"]
step("every simulated headline number is flagged", all(flags[k]["simulated"] for k in ("people_moved", "extra_revenue", "reward_cost", "sponsor_fees")))

Path("data/demo_check.json").write_text(json.dumps({"steps": steps, "stats": s["stats"]}, indent=1), encoding="utf-8")
failed = [x for x in steps if not x["ok"]]
print(f"\n{len(steps) - len(failed)} of {len(steps)} steps passed")
sys.exit(1 if failed else 0)
