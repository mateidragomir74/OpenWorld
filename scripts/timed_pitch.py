"""Rehearse the 4-minute pitch against the clock, with simulated people.

Nobody is on stage here. A script plays the presenter (a draft narration spoken at a set pace, clicks at the pace of a
hand) and three fans holding phones, who are as slow as the README's pass bars allow: 10 s to scan and join, 4 s to read
and tap, 15 s to film, 20 s to upload on mobile data. Real time passes, so the app's own clock, the offer window and the
edit time are what they would be on stage. The answer it gives: does the section 7 path fit in 240 seconds, and where
does the presenter have to wait for the app.

  .venv/Scripts/python.exe scripts/timed_pitch.py <organizer_token> <join_token> <clip.mp4> [base_url] [words_per_minute]

Start the server first (camera and model wording on, demo speed):
  .venv/Scripts/python.exe -m app.server --port 8766 --speed 10 --llm --site default
or run all three rehearsals with `bash scripts/timed_pitch.sh`. Appends to data/work/timed_pitch.jsonl.
The narration below is a DRAFT written to be timed, not the team's final wording.
"""
import json
import sys
import threading
import time
from pathlib import Path

import httpx

ORG, JOIN, CLIP = sys.argv[1], sys.argv[2], Path(sys.argv[3])
BASE = (sys.argv[4] if len(sys.argv) > 4 else "http://127.0.0.1:8766").rstrip("/")
WPM = float(sys.argv[5]) if len(sys.argv) > 5 else 140.0
LIMIT_S = 240.0

# How slow the simulated people are. Phones get the README pass bars, i.e. the slowest phone we would still accept.
JOIN_S, READ_TAP_S, FILM_S, UPLOAD_S, WALK_TAP_S = 10.0, 4.0, 15.0, 20.0, 6.0
CLICK_S, TYPE_TITLE_S = 2.0, 8.0          # presenter's hand: one click, retyping one quest title
EDITED = "Free drink at Bar Nord, 3 minutes away"

NARRATION = {
    "0 opening": "Every big festival has the same problem every night. Everyone stands in the same place. The front of the main "
                 "stage is packed, the bar two minutes away is empty, and the organizer can only watch. We built Quest Control. "
                 "It sees where the crowd is and rewards people for moving. Scan the code on the screen and pick your sound: "
                 "you are now at our festival.",
    "1 map": "This is the organizer's screen. The red zone is the front of the main stage, counted live from a camera: no faces, "
             "just heads per area. On the left are wristband payments at each bar, and Bar Nord has gone quiet. A crowd problem "
             "and an empty bar, at the same moment.",
    "2 draft, edit, approve": "The system has already drafted two quests to fix it, and wrote the wording itself. The first sends "
                              "people from the front to Bar Nord for a free drink. I can change anything before it goes out, so I "
                              "rewrite the title and approve. The second is a filming quest. Approve. That is the organizer's "
                              "whole job.",
    "3 phones": "Look at your phones. You did not all get the same message. A trap fan and a house fan get the same quest in "
                "different words, because a quest only works if you want to do it. Spots are limited, so the quiet place does "
                "not become the next crowded one.",
    "4 accept, complete, crowd": "One fan accepts, walks over and taps a wristband at the bar. Reward unlocked. On the map people "
                                 "are leaving the front, and this tile is the number that matters: how full the front would be "
                                 "without quests, and how full it is with them. The moving crowd is simulated; the count under it "
                                 "comes from the camera.",
    "5 film, edit, artist pack": "Now the filming quest. We do not ask people to film the stage; thousands already do. We ask for "
                                 "the clip they already took, or one from a quieter spot, which moves them too. A fan has just "
                                 "uploaded fifteen seconds. The system finds the song by its sound, picks the best seconds, puts "
                                 "clean audio under it and labels it AI-edited. The fan gets it back ready to post, and the artist "
                                 "gets the best ones the next morning.",
    "6 sponsor receipt": "Who pays for the rewards? The sponsor. This is the receipt: visitors delivered, a fee per visitor, the "
                         "total. Every figure on it is simulated today and labelled that way. An empty bar is an advertising slot "
                         "nobody has sold yet.",
    "7 close": "What you saw is built and running. Next: quests sent before the headliner ends, using the timetable; the best "
               "fan clips on the stage screens between sets; and a safety mode that stops sending people toward a zone that is "
               "too full. Organizers approve and relax. Thank you.",
}

c = httpx.Client(timeout=120)
T0 = 0.0
rows, log, fans = [], [], {}


def clock():
    return time.time() - T0


def note(who, what):
    log.append({"t": round(clock(), 1), "who": who, "what": what})
    print(f"  {clock():6.1f} s  {who}: {what}", flush=True)


def snap():
    return c.get(f"{BASE}/api/snapshot", params={"k": ORG}).json()


def zone(s, zid):
    return next(z for z in s["zones"] if z["id"] == zid)


def wait(fn, seconds, every=0.5):
    end = time.time() + seconds
    while time.time() < end:
        try:
            v = fn()
        except Exception:
            v = None
        if v:
            return v
        time.sleep(every)
    return None


def beat(name, during=None, need=None, need_label="", timeout=75):
    """Speak this beat's narration; `during` is what the presenter's hands do meanwhile; `need` must be true on screen before moving on."""
    words = len(NARRATION[name].split())
    talk = words / (WPM / 60.0)
    start = clock()
    print(f"{start:6.1f} s  BEAT {name}  ({words} words, {talk:.0f} s of talking)", flush=True)
    if during:
        during()
    left = talk - (clock() - start)
    if left > 0:
        time.sleep(left)
    spoken = clock()
    got = wait(need, timeout) if need else True
    dead = clock() - spoken if need else 0.0
    rows.append({"beat": name, "start_s": round(start, 1), "words": words, "talk_s": round(talk, 1), "hands_over_talk_s": round(max(0.0, spoken - start - talk), 1),
                 "waited_for_app_s": round(dead, 1), "needed": need_label, "ok": bool(got), "end_s": round(clock(), 1)})
    if need:
        print(f"{clock():6.1f} s  {'OK  ' if got else 'MISSING  '}{need_label}  (waited {dead:.1f} s after the talking ended)", flush=True)
    return got


# ---- the three fans, each on their own thread with their own connection
def fan(tag, tastes, start_after):
    h = httpx.Client(timeout=120)
    me = fans[tag] = {"tastes": tastes}
    time.sleep(start_after + JOIN_S)                                   # hears "scan the code", scans, picks a taste
    j = h.post(f"{BASE}/api/fan/join", json={"token": JOIN, "tastes": tastes}).json()
    me["sid"], me["joined_s"] = j["sid"], round(clock(), 1)
    note(f"fan {tag}", "joined")

    def offers():
        return h.get(f"{BASE}/api/fan/{me['sid']}/state").json()["offers"]

    def pick(quest):
        return next((o for o in offers() if o["id"] == quest.get("id")), None)

    if tag == "A":                                                     # the walker
        o = wait(lambda: walk_id.get("id") and pick(walk_id), 200)
        if not o:
            return note("fan A", "never got the walk quest")
        me["offer_title"], me["offered_s"] = o["title"], round(clock(), 1)
        go_signal.wait(200)                                            # accepts when the presenter says "one fan accepts"
        time.sleep(READ_TAP_S)
        r = h.post(f"{BASE}/api/fan/{me['sid']}/accept/{o['id']}")
        me["accept"] = f"{r.status_code} {r.text[:80]}"
        me["accepted_s"] = round(clock(), 1)
        note("fan A", f"accepted the walk quest ({r.status_code})")
        time.sleep(WALK_TAP_S)
        r = h.post(f"{BASE}/api/fan/{me['sid']}/complete/{o['id']}")
        me["completed"], me["completed_s"] = r.status_code == 200 and bool(r.json().get("ok")), round(clock(), 1)
        note("fan A", f"tapped at the bar, completed: {me['completed']}")
    elif tag == "B":                                                   # the filmer
        o = wait(lambda: film_id.get("id") and pick(film_id), 200)
        if not o:
            return note("fan B", "never got the film quest")
        me["offer_body"], me["offered_s"] = o["body"], round(clock(), 1)
        time.sleep(READ_TAP_S)
        r = h.post(f"{BASE}/api/fan/{me['sid']}/accept/{o['id']}")
        me["accept"], me["accepted_s"] = f"{r.status_code} {r.text[:80]}", round(clock(), 1)
        note("fan B", f"accepted the film quest ({r.status_code}), starts filming")
        if r.status_code != 200:
            return
        time.sleep(FILM_S + UPLOAD_S)                                  # films 15 s, then a slow mobile upload
        t = time.time()
        up = h.post(f"{BASE}/api/fan/{me['sid']}/clip/{o['id']}?consent=1", files={"file": (CLIP.name, CLIP.read_bytes(), "video/mp4")})
        me["upload"], me["uploaded_s"] = up.status_code, round(clock(), 1)
        note("fan B", f"clip uploaded ({up.status_code})")
        ready = wait(lambda: (lambda cl: cl if cl and cl.get("status") in ("ready", "failed") else None)(h.get(f"{BASE}/api/fan/{me['sid']}/state").json().get("clip")), 120, 0.5)
        me["edit"] = (ready or {}).get("status")
        me["edit_ready_s"], me["upload_to_edit_s"] = round(clock(), 1), round(time.time() - t, 1)
        note("fan B", f"edit {me['edit']} ({me['upload_to_edit_s']} s after the upload began)")
    else:                                                              # the watcher: only compares wording
        o = wait(lambda: film_id.get("id") and pick(film_id), 200)
        me["offer_body"] = o and o["body"]


walk_id, film_id, go_signal = {}, {}, threading.Event()

# ---- before the clock: the screen is up and the scene is set, as it would be when the team walks on stage
t_setup = time.time()
c.post(f"{BASE}/api/scenario/reset", params={"k": ORG})
cam = wait(lambda: (lambda x: x if x["camera"].get("available") and any(a.get("count") for a in x["camera"].get("areas", [])) else None)(snap()), 90)
c.post(f"{BASE}/api/scenario/bar_nord_idle", params={"k": ORG})
ready = wait(lambda: (lambda d: d if any(q["proof"] == "tap" for q in d) and any(q["proof"] == "clip" and q["drafted_by"] != "social" for q in d) and any(q["drafted_by"] == "llm" for q in d) else None)(snap()["quests"]["drafts"]), 120)
setup_s = round(time.time() - t_setup, 1)
print(f"scene set in {setup_s} s (camera: {bool(cam)}, drafts with model wording: {bool(ready)})", flush=True)
if not ready:
    print("the drafts never appeared; not starting the clock")
    sys.exit(2)

# ---- the clock starts when the presenter starts speaking
T0 = time.time()
threads = [threading.Thread(target=fan, args=a, daemon=True) for a in (("A", ["trap"], 14.0), ("B", ["house"], 15.0), ("C", ["manele", "pop"], 16.0))]
for t in threads:
    t.start()                                                          # "scan the code" is said about 14 s into the opening

beat("0 opening", need=lambda: sum("sid" in f for f in fans.values()) == 3, need_label="three phones have joined")
beat("1 map", need=lambda: (lambda s: zone(s, "main_front")["fill"] >= 0.85 and (zone(s, "bar_nord").get("idle") or any(t.get("idle") for t in s.get("taps", []) if isinstance(t, dict))))(snap()),
     need_label="front of the main stage shows crowded and Bar Nord shows idle")


def approve_both():
    drafts = snap()["quests"]["drafts"]
    go = next((q for q in drafts if q["proof"] == "tap" and q["source"]["id"] == "main_front"), None) or next(q for q in drafts if q["proof"] == "tap")
    film = next((q for q in drafts if q["film_type"] == "dispersal_angle"), None) or next(q for q in drafts if q["proof"] == "clip" and q["drafted_by"] != "social")
    time.sleep(8.0)                                                    # two sentences in, the presenter reaches for the first quest
    time.sleep(CLICK_S + TYPE_TITLE_S + CLICK_S)                       # Edit, retype the title, Approve with changes
    r = c.post(f"{BASE}/api/quests/{go['id']}/approve", params={"k": ORG}, json={"title": EDITED})
    walk_id.update(id=go["id"], approved_s=round(clock(), 1))
    note("presenter", f"edited and approved the walk quest ({r.status_code})")
    time.sleep(CLICK_S)
    r = c.post(f"{BASE}/api/quests/{film['id']}/approve", params={"k": ORG})
    film_id.update(id=film["id"], approved_s=round(clock(), 1))
    note("presenter", f"approved the film quest ({r.status_code})")


beat("2 draft, edit, approve", during=approve_both,
     need=lambda: (lambda a: any(q["id"] == walk_id["id"] and q["title"] == EDITED for q in a) and any(q["id"] == film_id["id"] for q in a))(snap()["quests"]["active"]),
     need_label="both quests are live, the first with the presenter's title")
beat("3 phones", need=lambda: fans["A"].get("offer_title") == EDITED and fans["B"].get("offer_body") and fans["C"].get("offer_body") and fans["B"]["offer_body"] != fans["C"]["offer_body"],
     need_label="phones show the edited title, and the film quest in different words by taste")
beat("4 accept, complete, crowd", during=go_signal.set,
     need=lambda: fans["A"].get("completed") and (lambda st: st["people_moved"]["value"] >= 20 and st["source"]["fill_without_quests"] > st["source"]["fill_now"])(snap()["stats"]),
     need_label="the fan completed, people are moving on the map, and the tile shows a gap with vs without quests")
src = snap()["stats"]["source"]


def open_pack():
    time.sleep(26.0)                                                   # the presenter opens the artist page on the last sentence
    time.sleep(CLICK_S)


beat("5 film, edit, artist pack", during=open_pack,
     need=lambda: fans["B"].get("edit") == "ready" and c.get(f"{BASE}/api/artist/pack", params={"k": ORG}).json()["totals"]["edits_ready"] >= 1,
     need_label="the fan's edit is ready and it is in the artist's pack", timeout=120)
receipts = {}


def open_receipt():
    time.sleep(CLICK_S)
    for sp in ("heineken", "cocacola"):
        r = c.get(f"{BASE}/api/sponsor/{sp}", params={"k": ORG})
        if r.status_code == 200:
            b = r.json()
            receipts[sp] = {k: b.get(k) for k in ("visitors", "clips", "fee_per_visitor", "fees_total", "simulated")}


beat("6 sponsor receipt", during=open_receipt, need=lambda: any(v["visitors"] or v["clips"] for v in receipts.values()) or (open_receipt() or False),
     need_label="a sponsor receipt shows at least one delivered visitor or clip", timeout=30)
beat("7 close")
total = clock()

words = sum(r["words"] for r in rows)
dead = sum(r["waited_for_app_s"] for r in rows)
hands = sum(r["hands_over_talk_s"] for r in rows)
ok = all(r["ok"] for r in rows)
fits = total <= LIMIT_S
out = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "clip": CLIP.name, "words_per_minute": WPM, "words": words, "total_s": round(total, 1), "limit_s": LIMIT_S,
       "spare_s": round(LIMIT_S - total, 1), "waited_for_app_s": round(dead, 1), "hands_over_talk_s": round(hands, 1), "every_step_appeared": ok, "fits": fits,
       "would_take_s_at": {str(w): round(words / (w / 60.0) + dead + hands, 1) for w in (120, 130, 140, 150, 160)},
       "slowest_pace_that_fits_wpm": round(words / ((LIMIT_S - dead - hands) / 60.0), 1), "setup_before_clock_s": setup_s,
       "front_fill_without_quests": src["fill_without_quests"], "front_fill_with_quests": src["fill_now"], "moved_out": src["moved_out"],
       "film_quest": {k: fans["B"].get(k) for k in ("accepted_s", "uploaded_s", "edit_ready_s", "upload_to_edit_s", "accept")},
       "film_accept_after_approval_s": fans["B"].get("accepted_s") and round(fans["B"]["accepted_s"] - film_id["approved_s"], 1),
       "walk_accept_after_approval_s": fans["A"].get("accepted_s") and round(fans["A"]["accepted_s"] - walk_id["approved_s"], 1),
       "receipts": receipts, "assumed_people": {"join_s": JOIN_S, "read_and_tap_s": READ_TAP_S, "film_s": FILM_S, "upload_s": UPLOAD_S, "walk_and_tap_s": WALK_TAP_S,
                                                 "click_s": CLICK_S, "retype_title_s": TYPE_TITLE_S}, "beats": rows, "log": log}
Path("data/work").mkdir(parents=True, exist_ok=True)
with open("data/work/timed_pitch.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(out) + "\n")
print(f"\nTOTAL {total:.1f} s of {LIMIT_S:.0f} s at {WPM:.0f} words a minute ({words} words); waited for the app {dead:.1f} s; every step appeared: {ok}")
print("would take, by speaking pace:", ", ".join(f"{w} wpm: {s} s" for w, s in out["would_take_s_at"].items()), f"; slowest pace that still fits: {out['slowest_pace_that_fits_wpm']} wpm")
print("RESULT:", "PASS" if ok and fits else "FAIL")
sys.exit(0 if ok and fits else 1)
