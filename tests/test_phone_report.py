"""The phone-test report: pass, fail and no-data rows, and the exit code."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("phone_report", Path(__file__).resolve().parent.parent / "scripts" / "phone_report.py")
pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr)


def ev(kind, sid=None, device="iphone", t=1000.0, **f):
    e = {"t": t, "kind": kind, **f}
    if sid:
        e.update(sid=sid, device=device)
    return e


def verdicts(events):
    return {r["id"]: r["verdict"] for r in pr.build_report(events)["rows"]}


def test_no_data_is_not_run_and_exit_code_is_nonzero(tmp_path):
    assert set(verdicts([ev("run_start")]).values()) == {pr.NOT_RUN}
    assert pr.main(["--dir", str(tmp_path)]) == 1                                   # no events file at all
    rep = json.loads((tmp_path / "report.json").read_text())
    assert rep["all_passed"] is False and all(r["verdict"] == pr.NOT_RUN for r in rep["rows"])
    (tmp_path / "events.jsonl").write_text('{"t": 1, "kind": "run_start"}\nnot json\n{"kind": "join"}\n')
    assert pr.main(["--dir", str(tmp_path)]) == 1                                   # malformed lines are skipped


def good_run():
    e = [ev("run_start")]
    for i, d in enumerate(["iphone", "iphone", "android", "android", "other"]):
        s = f"s{i}"
        e += [ev("join", s, d), ev("join_client", s, d, total_ms=2500 + i * 100), ev("push", s, d, latency_ms=400 + i, shown=True)]
    for i in range(10):
        s, d = f"s{i % 5}", ["iphone", "iphone", "android", "android", "other"][i % 5]
        e += [ev("upload", s, d, clip=f"c{i}", duration_s=15.0, server_ms=3000, soundcheck_track="nova_k_demo"),
              ev("upload_client", s, d, clip=f"c{i}", client_ms=6000 + i, ok=True),
              ev("edit_ready", s, d, clip=f"c{i}", matched_track="nova_k_demo", confidence=0.9, secs=20)]
    for s, d in (("s0", "iphone"), ("s2", "android")):
        e += [ev("visibility", s, d, t=2000, state="hidden"), ev("visibility", s, d, t=2012, state="visible", hidden_ms=11000, ago_ms=900),
              ev("edit_play", s, d, state="playing")]
    return e


def test_a_complete_good_run_passes_every_row(tmp_path):
    v = verdicts(good_run())
    assert set(v.values()) == {pr.PASS}, v
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in good_run()))
    assert pr.main(["--dir", str(tmp_path)]) == 0


def test_each_row_can_fail_on_its_own():
    base = good_run()
    def without(kind): return [e for e in base if e["kind"] != kind]
    def tweak(kind, **f): return [{**e, **f} if e["kind"] == kind else e for e in base]
    assert verdicts([e for e in base if e.get("sid") != "s4"])[1] == pr.FAIL                       # 4 phones
    assert verdicts([e for e in base if e.get("device") != "android"])[1] == pr.FAIL              # no Android
    assert verdicts(tweak("join_client", total_ms=10500))[2] == pr.FAIL
    assert verdicts(tweak("push", latency_ms=2100))[3] == pr.FAIL
    assert verdicts(tweak("upload_client", client_ms=21000))[4] == pr.FAIL
    assert verdicts(tweak("upload", duration_s=8.0))[4] == pr.NOT_RUN                              # short clips are not the test
    lost = [e for e in base if not (e["kind"] == "visibility" and e["state"] == "visible" and e["sid"] == "s2")]
    assert verdicts(lost)[5] == pr.FAIL                                                            # went hidden, never came back
    assert verdicts([e for e in base if not (e["kind"] == "edit_play" and e["device"] == "android")])[6] == pr.FAIL
    assert verdicts(tweak("edit_ready", matched_track="miru_demo"))[7] == pr.FAIL
    assert verdicts(without("edit_ready"))[7] == pr.FAIL                                           # clips with no result are misses
    assert verdicts([e for e in base if e["kind"] != "upload"][:])[4] == pr.NOT_RUN


def test_track_match_needs_ten_clips_and_eighty_percent():
    base = [e for e in good_run() if e["kind"] not in ("upload", "upload_client", "edit_ready")]
    def clips(n, right):
        out = []
        for i in range(n):
            out += [ev("upload", "s0", clip=f"k{i}", duration_s=15, server_ms=1, soundcheck_track="nova_k_demo"),
                    ev("edit_ready", "s0", clip=f"k{i}", matched_track="nova_k_demo" if i < right else None, secs=1)]
        return out
    assert verdicts(base + clips(10, 8))[7] == pr.PASS
    assert verdicts(base + clips(10, 7))[7] == pr.FAIL
    assert verdicts(base + clips(5, 5))[7] == pr.FAIL                                              # right but too few clips
    row = pr.build_report(base + clips(5, 5))["rows"][6]
    assert "5 of 5" in row["measured"]["overall"] and any("only 5" in n for n in row["notes"])
    assert verdicts(base)[7] == pr.NOT_RUN                                                         # no clip under a sound-check track


def test_only_the_newest_run_counts_by_default():
    old = good_run()
    new = [ev("run_start", t=5000.0), ev("join", "n1", "iphone", t=5001.0)]
    assert verdicts(pr.latest_run(old + new))[1] == pr.FAIL and verdicts(pr.latest_run(old + new))[2] == pr.NOT_RUN
    assert pr.latest_run(old + new)[0]["t"] == 5000.0
