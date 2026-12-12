"""Phone test report: reads data/phone_test/events.jsonl and prints pass/fail per test-plan row.

    .venv/Scripts/python.exe scripts/phone_report.py [--dir data/phone_test] [--all]

By default only the newest server run is reported (events after the last run_start marker). Exit code 0 only if every
row passed. A row with no data is "NOT RUN (no data)", never a pass. Also writes report.json next to the events.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEVICES = ("iphone", "android", "other")
PASS, FAIL, NOT_RUN = "PASS", "FAIL", "NOT RUN (no data)"

# the bars from the test plan
MIN_PHONES, JOIN_MAX_S, PUSH_MAX_MS, UPLOAD_MIN_CLIP_S, UPLOAD_MAX_S = 5, 10.0, 2000.0, 12.0, 20.0
MATCH_CLIPS, MATCH_SHARE = 10, 0.8


def load_events(path: Path) -> list[dict]:
    out: list[dict] = []
    if not Path(path).is_file():
        return out
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("kind"), str) and isinstance(e.get("t"), (int, float)):
            out.append(e)
    return out


def latest_run(events: list[dict]) -> list[dict]:
    starts = [i for i, e in enumerate(events) if e["kind"] == "run_start"]
    return events[starts[-1]:] if starts else events


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _ev_time(e: dict) -> float:
    """When it happened on the phone: server receipt time minus the age the phone reported."""
    return e["t"] - (_num(e.get("ago_ms")) or 0.0) / 1000.0


def _spread(vals: list[float], unit: str) -> str:
    if not vals:
        return "no data"
    return f"n={len(vals)} median {statistics.median(vals):.1f}{unit} max {max(vals):.1f}{unit}"


def _by_device(items: list[tuple[str, float]], unit: str) -> dict:
    out = {"overall": _spread([v for _, v in items], unit)}
    for d in DEVICES:
        vs = [v for dev, v in items if dev == d]
        if vs:
            out[d] = _spread(vs, unit)
    return out


def _row(rid: int, name: str, bar: str, verdict: str, per_device: dict, notes: list[str] | None = None) -> dict:
    return {"id": rid, "name": name, "bar": bar, "verdict": verdict, "measured": per_device, "notes": notes or []}


def _by_sid(events: list[dict], kind: str) -> dict[str, dict]:
    first: dict[str, dict] = {}
    for e in events:
        if e["kind"] == kind and e.get("sid") and e["sid"] not in first:
            first[e["sid"]] = e
    return first


def build_report(events: list[dict]) -> dict:
    rows: list[dict] = []
    ev = sorted(events, key=lambda e: e["t"])

    # 1. phones joined
    joins = _by_sid(ev, "join")
    counts = {d: sum(1 for j in joins.values() if j.get("device") == d) for d in DEVICES}
    ok = len(joins) >= MIN_PHONES and counts["iphone"] >= 1 and counts["android"] >= 1
    rows.append(_row(1, "Phones joined", f"{MIN_PHONES} phones, at least 1 iPhone and 1 Android",
                     (PASS if ok else FAIL) if joins else NOT_RUN,
                     {"overall": f"{len(joins)} phone(s)", **{d: str(n) for d, n in counts.items()}}))

    # 2. join time (page start to join reply, without the time spent choosing a taste)
    jc = _by_sid(ev, "join_client")
    vals = [(e.get("device", "other"), s / 1000.0) for e in jc.values() if (s := _num(e.get("total_ms"))) is not None]
    rows.append(_row(2, "Join by link", f"every phone under {JOIN_MAX_S:.0f} s",
                     NOT_RUN if not vals else PASS if all(v < JOIN_MAX_S for _, v in vals) else FAIL, _by_device(vals, " s")))

    # 3. pushed quest appears
    pushes = [e for e in ev if e["kind"] == "push"]
    shown = [(e.get("device", "other"), v) for e in pushes if e.get("shown", True) and (v := _num(e.get("latency_ms"))) is not None]
    notes = []
    if len(pushes) > len(shown):
        notes.append(f"{len(pushes) - len(shown)} push(es) not on screen when they arrived (phone busy or asleep): not counted")
    notes.append("send to rendered-and-acknowledged on the server clock; the server's own 1 s tick before sending is not included")
    rows.append(_row(3, "Pushed quest appears", f"every push under {PUSH_MAX_MS / 1000:.0f} s",
                     NOT_RUN if not shown else PASS if all(v < PUSH_MAX_MS for _, v in shown) else FAIL,
                     _by_device([(d, v / 1000.0) for d, v in shown], " s"), notes))

    # 4. upload of a clip of at least 12 s
    client = {(e.get("sid"), e.get("clip")): e for e in ev if e["kind"] == "upload_client" and e.get("ok", True) and e.get("clip")}
    ups, short, server_only, short_s = [], 0, 0, []
    for u in (e for e in ev if e["kind"] == "upload"):
        dur = _num(u.get("duration_s")) or 0.0
        c = client.get((u.get("sid"), u.get("clip")))
        ms = _num(c.get("client_ms")) if c else None
        if dur < UPLOAD_MIN_CLIP_S:
            short += 1
            short_s.append((ms if ms is not None else _num(u.get("server_ms")) or 0.0) / 1000.0)
            continue
        if ms is None:
            ms, server_only = _num(u.get("server_ms")), server_only + 1
        if ms is not None:
            ups.append((u.get("device", "other"), ms / 1000.0))
    notes = []
    if short:
        notes.append(f"{short} upload(s) of clips under {UPLOAD_MIN_CLIP_S:.0f} s not counted (for information: {_spread(short_s, ' s')})")
    if server_only:
        notes.append(f"{server_only} time(s) are server-side receive time (the phone's own timing did not arrive)")
    rows.append(_row(4, "Clip upload", f"clip of {UPLOAD_MIN_CLIP_S:.0f} s or more uploads in under {UPLOAD_MAX_S:.0f} s",
                     NOT_RUN if not ups else PASS if all(v < UPLOAD_MAX_S for _, v in ups) else FAIL, _by_device(ups, " s"), notes))

    # 5. still connected after a screen lock: every phone that went hidden comes back as the same session
    vis: dict[str, list[dict]] = {}
    for e in ev:
        if e["kind"] == "visibility" and e.get("sid"):
            vis.setdefault(e["sid"], []).append(e)
    went, back_lines, bad = {}, [], []
    for sid, es in vis.items():
        hid = [e for e in es if e.get("state") == "hidden"]
        vis_ev = [e for e in es if e.get("state") == "visible"]
        lost = [e for e in vis_ev if (_num(e.get("hidden_ms")) or 0) > 0]
        if not hid and not lost:
            continue
        first_hidden = min((_ev_time(e) for e in hid), default=None)
        returned = [e for e in vis_ev if first_hidden is None or _ev_time(e) >= first_hidden]
        dev = (hid or lost)[0].get("device", "other")
        went[sid] = dev
        reopened = sum(1 for e in ev if e["kind"] == "ws_open" and e.get("sid") == sid and (_num(e.get("n")) or 0) > 1)
        if returned:
            r = returned[0]
            hs = (_num(r.get("hidden_ms")) or 0) / 1000.0
            back_lines.append(f"{sid} ({dev}): hidden {hs:.0f} s, connection back {(_num(r.get('ago_ms')) or 0) / 1000.0:.1f} s after unlock, reconnects {reopened}")
        else:
            bad.append(sid)
            back_lines.append(f"{sid} ({dev}): went hidden and never reported back")
    per = {"overall": f"{len(went) - len(bad)} of {len(went)} phone(s) that went hidden came back"}
    for d in DEVICES:
        n = [s for s, dv in went.items() if dv == d]
        if n:
            per[d] = f"{len([s for s in n if s not in bad])} of {len(n)} came back"
    rows.append(_row(5, "Still connected after screen lock", "every phone that went hidden came back as the same session",
                     NOT_RUN if not went else FAIL if bad else PASS, per, back_lines))

    # 6. the finished edit plays
    plays = [e for e in ev if e["kind"] == "edit_play"]
    played = {d for d in DEVICES if any(e.get("state") == "playing" and e.get("device") == d for e in plays)}
    errs = [e for e in plays if e.get("state") == "error"]
    ready = sum(1 for e in ev if e["kind"] == "edit_ready")
    notes = [f"{e.get('device', 'other')}: playback error, MediaError code {int(_num(e.get('code')) or 0)}" for e in errs]
    if not plays:
        notes.append(f"{ready} edit(s) were made but nobody played one" if ready else "no edit was made")
    rows.append(_row(6, "Edit plays on the phone", "at least 1 iPhone and 1 Android reported playing",
                     NOT_RUN if not plays else PASS if {"iphone", "android"} <= played else FAIL,
                     {"overall": f"{sum(1 for e in plays if e.get('state') == 'playing')} playing, {len(errs)} error(s)",
                      **{d: ("playing" if d in played else "not seen") for d in ("iphone", "android")}}, notes))

    # 7. right track matched, for clips uploaded while a sound-check track was playing
    results = {(e.get("sid"), e.get("clip")): e for e in ev if e["kind"] == "edit_ready"}
    failed_edits = {(e.get("sid"), e.get("clip")) for e in ev if e["kind"] == "edit_failed"}
    checked = [u for u in ev if u["kind"] == "upload" and u.get("soundcheck_track")]
    hit = 0
    lines = []
    for u in checked:
        key = (u.get("sid"), u.get("clip"))
        r = results.get(key)
        got = r.get("matched_track") if r else None
        good = got == u["soundcheck_track"]
        hit += good
        why = "edit failed" if key in failed_edits else "no result yet" if r is None else "no track matched" if got is None else ""
        lines.append(f"{u.get('device', 'other')}: playing {u['soundcheck_track']}, matched {got or 'none'}" + (f" ({why})" if why and not good else "")
                     + (f", confidence {r['confidence']}" if r and r.get("confidence") is not None else ""))
    n = len(checked)
    verdict = NOT_RUN if n == 0 else PASS if n >= MATCH_CLIPS and hit >= MATCH_SHARE * n else FAIL
    per = {"overall": f"{hit} of {n} clip(s) matched the track that was playing"}
    for d in DEVICES:
        dn = [u for u in checked if u.get("device") == d]
        if dn:
            per[d] = f"{sum(1 for u in dn if (results.get((u.get('sid'), u.get('clip'))) or {}).get('matched_track') == u['soundcheck_track'])} of {len(dn)}"
    if 0 < n < MATCH_CLIPS:
        lines.append(f"only {n} clip(s); {MATCH_CLIPS} are needed for this row to pass")
    rows.append(_row(7, "Right track matched", f"{int(MATCH_SHARE * MATCH_CLIPS)} of {MATCH_CLIPS} clips (at least {MATCH_CLIPS} clips, {int(MATCH_SHARE * 100)}% right)",
                     verdict, per, lines))

    return {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "events": len(events), "rows": rows,
            "all_passed": all(r["verdict"] == PASS for r in rows)}


def render(rep: dict) -> str:
    out = [f"PHONE TEST REPORT   {rep['generated']}   {rep['events']} events", "=" * 72]
    for r in rep["rows"]:
        out.append(f"[{r['verdict']}] {r['id']}. {r['name']}")
        out.append(f"      bar: {r['bar']}")
        for k, v in r["measured"].items():
            out.append(f"      {k:<8} {v}")
        for n in r["notes"]:
            out.append(f"      - {n}")
        out.append("")
    v = [r["verdict"] for r in rep["rows"]]
    out.append(f"RESULT: {v.count(PASS)} passed, {v.count(FAIL)} failed, {sum(1 for x in v if x == NOT_RUN)} not run (no data) of {len(v)} rows"
               + ("  ->  ALL PASSED" if rep["all_passed"] else ""))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "data" / "phone_test"))
    ap.add_argument("--all", action="store_true", help="include earlier server runs (default: only the newest run)")
    a = ap.parse_args(argv)
    d = Path(a.dir)
    events = load_events(d / "events.jsonl")
    if not a.all:
        events = latest_run(events)
    rep = build_report(events)
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(render(rep))
    return 0 if rep["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
