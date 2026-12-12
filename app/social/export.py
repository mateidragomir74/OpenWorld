"""The day's pack for the social team: one zip with the originals, every ready variant, a manifest and a README.

Day-1/README.txt
Day-1/manifest.csv                                  one row per ready variant (utf-8 with BOM, so Excel opens it)
Day-1/<artist-slug>/<clip_id[:8]>/original<ext>
Day-1/<artist-slug>/<clip_id[:8]>/<template_id>.mp4

Only clips with consent, eligible, not left out on /social, with at least one ready variant. The zip is written to
disk with ZIP_STORED (the videos are already compressed), never built in memory.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

COLUMNS = ["clip_id", "fan", "consent", "set_id", "artist", "song", "template_id", "template_name", "note", "note_source",
           "recommended", "why", "posted", "views", "views_source", "post_text", "file", "people_check"]
WHY = {"best": "Best so far", "testing": "Testing it"}
SOURCE = {"local": "Local estimate", "opusclip": "OpusClip"}
PEOPLE_CHECK = "Check before posting: other people in the shot have not agreed"


class NothingToPack(Exception):
    """No clip qualifies for the pack yet."""


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "artist"


def _post_text(tpl: dict | None, rec: dict, festival: str) -> str:
    text = (tpl or {}).get("post_text") or "{artist} live at {festival}. Filmed by fans, AI-edited."
    try:
        out = text.format(artist=rec.get("artist") or "", song=rec.get("song") or "", festival=festival)
    except (KeyError, IndexError, ValueError):
        out = text
    return out if "AI-edited" in out else f"{out} AI-edited."


def _readme(day: str, festival: str, n_clips: int, n_variants: int, sim: bool) -> str:
    lines = [
        f"{festival}: social pack, {day.replace('-', ' ')}",
        "",
        f"{n_clips} fan clips, {n_variants} edits.",
        "",
        "What is in here",
        "Each artist has a folder. Inside it, each clip has a folder named after the first 8 characters of its id, with",
        "original.* (the fan's upload, untouched) and one .mp4 per edit template. manifest.csv lists every edit: who filmed",
        "it (the fan's festival nickname), the set and song, the template, its virality note and the proposed post text.",
        "",
        "AI-edited",
        "Every edit carries a visible \"AI-edited\" tag for its whole length, and every proposed post text says so. Keep both.",
        "",
        "Permission",
        "Each fan ticked \"The festival may post my clip\" before uploading. That permission does not cover other people",
        "in the shot: they have not agreed. Look at every edit before posting and skip any with a close-up of someone's face.",
        "",
        "What to post",
        "Two rows per clip are marked recommended = yes. Post those two:",
        "  Best so far: the template that has done best up to now (its note, then the views you gave back).",
        "  Testing it: the template with the fewest results so far, so new templates get a fair try.",
        "Posting both is how the ranking keeps learning instead of always picking the same format.",
        "",
        "Giving views back",
        "After 24 hours, open the /social page, tick \"Posted\" on each edit you posted and type its views in",
        "\"Views after 24h\". The ranking updates at once and tomorrow's recommendations use it.",
    ]
    if sim:
        lines += ["", "Simulated views",
                  "Views marked SIM in manifest.csv (views_source = SIM) are simulated for the demo. They are not real results."]
    return "\n".join(lines) + "\n"


def build_pack(records: list[dict], state, social, festival: str, out_zip: Path, day: str = "Day-1") -> dict:
    tpls = {t["id"]: t for t in social.templates}
    picked = []
    for r in sorted(records, key=lambda r: r.get("created") or 0):
        ready = {tid: v for tid, v in (r.get("variants") or {}).items()
                 if v.get("status") == "ready" and v.get("path") and Path(v["path"]).is_file()}
        if r.get("consent") is True and (r.get("social") or {}).get("eligible") and not r.get("social_excluded") and ready:
            picked.append((r, ready))
    if not picked:
        raise NothingToPack()

    out_zip = Path(out_zip)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_zip.with_suffix(".part")
    rows, sim_any, n_var = [], False, 0
    order = list(tpls)
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
        for r, ready in picked:
            folder = f"{day}/{slug(r.get('artist') or '')}/{r['clip_id'][:8]}"
            src = Path(r.get("path") or "")
            if src.is_file():
                z.write(src, f"{folder}/original{src.suffix.lower() or '.mp4'}")
            recs = {x["template_id"]: x["why"] for x in state.recommend(list(ready))}
            for tid in sorted(ready, key=lambda t: order.index(t) if t in order else len(order)):
                v = ready[tid]
                name = f"{folder}/{tid}.mp4"
                z.write(v["path"], name)
                n_var += 1
                o = state.obs(r["clip_id"], tid) or {}
                if o.get("sim"):
                    sim_any = True
                rows.append({
                    "clip_id": r["clip_id"], "fan": r.get("fan_name") or "Fan", "consent": "yes", "set_id": r.get("set_id") or "",
                    "artist": r.get("artist") or "", "song": r.get("song") or "", "template_id": tid,
                    "template_name": (tpls.get(tid) or {}).get("name", tid), "note": "" if v.get("note") is None else v["note"],
                    "note_source": SOURCE.get(v.get("note_source") or "", v.get("note_source") or ""),
                    "recommended": "yes" if tid in recs else "no", "why": WHY.get(recs.get(tid) or "", ""),
                    "posted": "yes" if o.get("posted") else "no", "views": "" if o.get("views") is None else o["views"],
                    "views_source": "" if o.get("views") is None else ("SIM" if o.get("sim") else "real"),
                    "post_text": _post_text(tpls.get(tid), r, festival), "file": name, "people_check": PEOPLE_CHECK,
                })
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows)
        z.writestr(f"{day}/manifest.csv", buf.getvalue().encode("utf-8-sig"))
        z.writestr(f"{day}/README.txt", _readme(day, festival, len(picked), n_var, sim_any).encode("utf-8"))
    tmp.replace(out_zip)
    return {"clips": len(picked), "variants": n_var}
