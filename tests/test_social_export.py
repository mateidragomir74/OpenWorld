"""The daily pack: layout, manifest, README, exclusions. Files are tiny fake bytes in tmp_path."""
import csv
import io
import json
import zipfile

import pytest

from app.social.config import SocialConfig
from app.social.export import COLUMNS, NothingToPack, build_pack, slug
from app.social.learning import SocialState

TPLS = [{"id": t, "name": n, "description": "", "post_text": "{artist} live at {festival}. Filmed by fans, AI-edited.", "params": {}}
        for t, n in (("classic", "Classic"), ("quick_hit", "Quick hit"), ("slow_burn", "Slow burn"))]


def _rec(tmp_path, cid, consent=True, eligible=True, excluded=False):
    orig = tmp_path / f"{cid}.mp4"
    orig.write_bytes(b"original-" + cid.encode())
    variants = {}
    for tid, status in (("classic", "ready"), ("quick_hit", "ready"), ("slow_burn", "skipped")):
        p = tmp_path / f"{cid}_{tid}.mp4"
        if status == "ready":
            p.write_bytes(f"{cid}-{tid}".encode())
        variants[tid] = {"status": status, "path": str(p) if status == "ready" else None, "note": 61, "note_source": "local"}
    return {"clip_id": cid, "fan_id": "fan-secret", "sid": "sid-secret", "fan_name": "Fan 12", "consent": consent, "set_id": "set_nova",
            "artist": "NOVA K", "song": "Neon Tide", "path": str(orig), "social": {"eligible": eligible, "reason": None if eligible else "no_artist"},
            "social_excluded": excluded, "variants": variants, "created": 1.0}


@pytest.fixture
def setup(tmp_path):
    records = [_rec(tmp_path, "okokokok" + "1" * 24), _rec(tmp_path, "noconsent" + "2" * 23, consent=False),
               _rec(tmp_path, "excluded" + "3" * 24, excluded=True), _rec(tmp_path, "inelig" + "4" * 26, eligible=False)]
    state = SocialState(None, [t["id"] for t in TPLS])
    state.set_obs(records[0]["clip_id"], "classic", True, 1000, sim=True)
    return records, state, SocialConfig(templates=TPLS)


def test_pack_layout_manifest_and_exclusions(tmp_path, setup):
    records, state, social = setup
    info = build_pack(records, state, social, "Demo Festival", tmp_path / "p.zip")
    z = zipfile.ZipFile(tmp_path / "p.zip")
    names = set(z.namelist())
    assert info == {"clips": 1, "variants": 2}
    assert names == {"Day-1/README.txt", "Day-1/manifest.csv", "Day-1/nova-k/okokokok/original.mp4",
                     "Day-1/nova-k/okokokok/classic.mp4", "Day-1/nova-k/okokokok/quick_hit.mp4"}
    assert all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist())
    assert z.read("Day-1/nova-k/okokokok/classic.mp4") == f"{records[0]['clip_id']}-classic".encode()
    rows = list(csv.DictReader(io.StringIO(z.read("Day-1/manifest.csv").decode("utf-8-sig"))))
    assert len(rows) == 2 and list(rows[0]) == COLUMNS and {r["recommended"] for r in rows} == {"yes"}
    r = next(r for r in rows if r["template_id"] == "classic")
    assert (r["views"], r["views_source"], r["consent"], r["fan"]) == ("1000", "SIM", "yes", "Fan 12")
    assert "AI-edited" in r["post_text"] and "NOVA K" in r["post_text"] and "Demo Festival" in r["post_text"]
    assert r["file"] == "Day-1/nova-k/okokokok/classic.mp4" and r["people_check"].startswith("Check before posting")
    assert {x["why"] for x in rows} == {"Best so far", "Testing it"}
    text = z.read("Day-1/README.txt").decode("utf-8")
    assert "simulated" in text and "AI-edited" in text and "other people" in text
    blob = z.read("Day-1/manifest.csv").decode("utf-8-sig") + text
    assert "fan-secret" not in blob and "sid-secret" not in blob and "sid" not in list(rows[0])


def test_readme_without_simulation_does_not_mention_it(tmp_path, setup):
    records, _, social = setup
    state = SocialState(None, [t["id"] for t in TPLS])
    build_pack(records, state, social, "F", tmp_path / "p.zip")
    text = zipfile.ZipFile(tmp_path / "p.zip").read("Day-1/README.txt").decode("utf-8")
    assert "simulated" not in text.lower()


def test_pack_refuses_when_nothing_qualifies(tmp_path, setup):
    _, state, social = setup
    with pytest.raises(NothingToPack):
        build_pack([], state, social, "F", tmp_path / "e.zip")


def test_artist_slug():
    assert [slug(x) for x in ("NOVA K", "Țări / Mări!", "", "../../etc")] == ["nova-k", "ri-m-ri", "artist", "etc"]
