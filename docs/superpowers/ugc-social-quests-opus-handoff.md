<!-- One-file handoff for the implementing model (Opus 5.5). Part 1 is the implementation plan; Part 2 is the design it implements, verbatim. Follow Part 1 task by task; where the two differ, Part 1 "Gaps closed" wins. No git commits, no push. -->

# PART 1: IMPLEMENTATION PLAN

# UGC social quests: fan clips → template variants → social pack, learning from views. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A clip a fan uploads for a social-team filming quest comes out as several "AI-edited" variants (one per edit template), each with a virality note; `/social` shows which two to post and why, takes views back, and the recommendation moves with them.

**Architecture:** Build variant A of the spec: extend what exists. `autoedit.make_edit` takes a template; `ClipPipeline` renders the fan's variant first and queues the rest on its own one-thread priority queue; a new `app/social/` package holds config, learning, scoring, simulated views and the zip export; the server adds `/social` and `/api/social/*` behind the organizer token. OpusClip is one optional scorer behind an interface; the default is the local estimate.

**Tech Stack:** Python 3.13, FastAPI app in `app/`, ffmpeg, pytest (media generated in tests, never from `data/`), vanilla JS pages in `app/web/`.

**Spec:** `docs/superpowers/specs/2026-12-12-ugc-social-quests-design.md` (Romanian). Read it first. Where this plan and the spec differ, the "Gaps closed" table below wins: each row is a hole in the spec and the decision that fills it.

**Assumed answers to the spec's §8** (not yet confirmed by Matei; all three are cheap to flip): (1) variant A; (2) views are typed in on `/social`, plus "Simulate 24h" for the demo; (3) no OpusClip account yet, so everything ships on the local estimate and Task 9 is gated on a key.

## Gaps closed

| # | Hole in the spec (evidence) | Decision |
|---|---|---|
| G1 | §6.1 says social quests use the "existing mechanism". `drop_your_clip` only fires in the 10 min **after** a set ends, once per set, with drafter-written text (`engine.py:425`). "Film the chorus" must fire during the set; a zone-only quest has no trigger at all. | New trigger for social quests (Task 2). Text comes verbatim from config, the drafter is skipped. |
| G2 | "First 4 templates in config order" (§6.2) means the best or least-tested template may never be rendered for a clip, so §6.5 could recommend a file that does not exist. | Render order per clip comes from the learner: best, least tested, then config order. Recommendations are made only among rendered variants. |
| G3 | The fan waits for the whole pipeline (`server.py:958`); 4 renders × 6–14 s is too long, and the 2-worker pool is shared with new uploads. | The pipeline job renders one variant (the fan's) and returns. The rest go to one extra worker thread with a priority queue; background ones wait while clips are pending. |
| G4 | Consent as a form field would be silently dropped: the upload parser keeps only the file part (`server.py:853-880`). 14 existing callers post without consent. | Consent travels as `?consent=1`. Missing → 400 before the body is read. All callers updated. Records without the field count as no consent. |
| G5 | "Filter throws clips away" vs today: every clip is edited and a test expects the shaky clip to be `ready`. | A clip under the threshold still gets today's single edit for the fan; it is only kept out of variants and the pack. |
| G6 | §2.5 says "a clip with an artist on stage"; unmatched clips fall into "Festival moments", and `audio: clean` silently falls back to the clip's own sound there (`autoedit.py:242`), making two templates identical. | Only clips filed under a timetable set get variants. With no matched track, `clean` templates are skipped with reason `no_track`. |
| G7 | "Same scale" (§6.5) is undefined: note 0–99, `log10(views+1)` 0–6, local estimate 0–1. No tie-breaks; best may equal least-tested. | Formulas in Global Constraints. |
| G8 | "Simulate 24h" works on posted variants, but in a demo nothing is posted, so the button would do nothing. SIM and real numbers would mix. "Moves in 2–3 presses" is not guaranteed. | Simulate posts the recommended variants itself, flags every such observation `sim`, can be cleared, and its favourite is chosen so the move is visible. A seeded test pins 3 presses. |
| G9 | Nothing is persisted: `clips.json` is written but never loaded, and every push restarts the app. Learning would reset daily. | `social_state.json` next to `clips.json` holds toggles, observations and per-template note sums; loaded at start. Clip records themselves are still per-run (unchanged, known limit). |
| G10 | Template edge cases: 2 beats at 120 bpm = 1.0 s < `MIN_SHOT_S` 1.4; the own-audio path ignores beats; a 30 s edit from a 12 s clip. | Rules in Task 1. |
| G11 | The "no close-up faces of people who were not asked" anti-goal has no mechanism. | Per-clip "Leave out" toggle on `/social`, a `people_check` column and a README warning in the pack, and a line under the fan's consent box. No face detection. |
| G12 | The spec cites `docs/superpowers/plans/2026-12-11-jev-clip-scoring.md`; that file is not in the repo. | No dependency. If a clip record ever has `review == "needs_check"`, it is not eligible (reason `needs_check`). |
| G13 | Art. 9.5 gate for OpusClip is a sentence, not code. | `opusclip.send` in config, `"none"` by default; only `"all"` sends, and only a human sets it. Key from env `OPUSCLIP_API_KEY`, never in the repo. |
| G14 | "Proposed post text" in the manifest has no author. | `post_text` string per template with `{artist}`, `{song}`, `{festival}`; no model call. |
| G15 | Who may open `/social`; what the hosted server shows (no `data/`, no GPU, no key). | Organizer token, like `/artist`. The page loads and shows empty lists there; nothing in it needs `data/`. |
| G16 | Spec copy is Romanian, every screen in the app is English. | English copy (strings below). Folder is `Day-1/`. |
| G17 | Views can be typed twice, negative, or for a variant that was not recommended. | One observation per (clip, template); saving again replaces it. Integer 0…1 000 000 000. Any ready variant may be marked posted. |
| G19 | A zone-only social quest ("film the food court") has no artist, so by G6 its clips get the fan's edit but no variants and never reach the pack. | Accepted for now and said on the page ("No artist matched"). Use `set_id` quests when the clips are meant for the pack. |
| G18 | A whole day of originals in one zip does not fit in memory (80 MB per upload). | Zip is written to disk in a worker thread, `ZIP_STORED`, then served as a file. |

## Global Constraints

- **No git commits** (Andrei's rule: commit only when he asks). Ignore the skill's commit steps. Never push to `main`: a push restarts the live demo.
- Run tests with `.venv/Scripts/python.exe -m pytest -q`. The whole suite must pass after every task. Media tests are skipped without ffmpeg.
- Every variant carries the "AI-edited" tag for its whole length, whatever the template (Art. 9.2).
- No real artist music or imagery (Art. 9.1); no fan clip goes to a hosted AI unless `opusclip.send == "all"` (Art. 9.5). No keys, tokens or private addresses in the repo.
- Filter threshold: `score >= min_score` (`rank.score_clip`). `min_score` is a field of `social.json`, default `MIN_SOCIAL_SCORE = 0.35` (`app/social/config.py`), a number in 0…1, exposed as `SocialConfig.min_score`. It is in the config because the spec wants it calibrated on the test clips: measured on 12 Dec, the generated steady clip scores 0.82 and the deliberately shaky one 0.59 (steadiness 0.05), so 0.35 lets very shaky clips through. Leave 0.35 as shipped; say so in the final report.
- Eligible clip = `consent is True` **and** `scores.score >= min_score` **and** `set_id != "moments"` **and** `review != "needs_check"`. `reason` when not eligible, first that applies: `no_consent`, `below_threshold`, `no_artist`, `needs_check`.
- Learning (all on a 0–99 scale), `K = 3`:
  - `view_score(v) = min(99.0, 16.5 * log10(v + 1))` (1 000 000 views = 99).
  - `prior(t)` = mean of the notes of every rendered variant of template `t`; `50.0` when it has none.
  - `mean(t) = (K * prior(t) + Σ view_score) / (K + n)`, `n` = observations of `t` that are posted and have views.
  - Recommend, among the clip's variants that are `ready` and whose template is enabled: **best** = highest `mean` (tie → earlier in config); **testing** = lowest `n` among the others (tie → earlier in config). One candidate → one recommendation. `why` is `"best"` or `"testing"`.
  - Render order for a new clip: best, testing, then the remaining enabled templates in config order. The first is the fan's variant, the next 3 are "live", the rest are "background".
- Local estimate: `note = round(99 * clip_score * energy_2s)`, `energy_2s` = `rank.audio_energy(variant_path, max_s=2.0)`; `note_source = "local"`.
- Simulated views: `views = round(10 ** (2.5 + 2.5 * pref[t] + gauss(0, 0.15)))`; `pref` = 1.0 for the favourite (about 100 000 views, score 82), and for any other template `random.Random(f"{seed}:pref:{tid}").uniform(0.0, 0.3)` (about 300 to 1 800 views, score 41 to 54), `seed = 7`; the noise comes from `random.Random(f"{seed}:{clip_id}:{tid}")`. Nothing but the favourite is stored. The favourite is the "testing" pick of the first clip handled at the first press (the "best" pick if that clip has only one candidate): it is not the current leader, so the move is visible, and it gets its first views in that same press, so it can lead by the second. It is stored in the state. (A favourite chosen as "lowest mean" was worked through and rejected: with K = 3 and a low prior it cannot overtake in three presses.)
- UI copy (exact): fan checkbox "The festival may post my clip"; under it "Other people in your shot have not agreed. Avoid close-ups of faces."; fan result "Your clip made the selection."; reasons "Best so far" / "Testing it"; note sources "OpusClip" / "Local estimate"; buttons "Simulate 24h", "Clear simulated views", "Download today's pack", "Leave out"; badge "SIM"; banner while any simulated observation exists: "Views on this page are simulated."
- Limits copied from the spec: quest `title` ≤ 40 chars, `body` ≤ 140; template params only from §6.2's value lists; `hook_text` ≤ 40 chars.
- New code needs nothing from `data/` and no GPU to import or to serve `/social`.

## File map

| File | Responsibility |
|---|---|
| `app/config/social.json` (new) | The social team's quests, templates, `live_variants`, `opusclip` block |
| `app/social/__init__.py`, `config.py` (new) | Load and validate `social.json` |
| `app/social/learning.py` (new) | `SocialState` (persisted), means, recommendation, render order |
| `app/social/virality.py` (new) | Scorer interface, local estimate, OpusClip adapter slot |
| `app/social/sim.py` (new) | "Simulate 24h" |
| `app/social/export.py` (new) | The zip and its manifest |
| `app/media/autoedit.py`, `app/media/rank.py` | Template parameters; `audio_energy` |
| `app/clips.py` | Eligibility, variant rendering, the variant queue |
| `app/quests/engine.py`, `app/core/models.py`, `app/ui_state.py` | Social quest trigger, `Quest.social_id` |
| `app/server.py` | Consent, `mark_variant`, `/social`, `/api/social/*` |
| `app/web/social.html`, `assets/social.js`, `assets/social.css` (new); `fan.js`, `organizer.html`, `organizer.js` | Screens |
| `docs/CONTRACT.md`, `README.md` | Record fields, endpoints, consent |

## Review Focus

- A fan uploads without ticking the box (old cached page, or a script): 400 `consent_required`, no file left on disk, quest not completed (Task 3: `test_upload_without_consent_is_refused`).
- Views typed as `-5`, `"12k"`, `1.5` or for an unknown clip/template: 400, state unchanged; typing again replaces, never adds (Task 5: `test_views_validation_and_replace`).
- A template is switched off after some of its variants were rendered: it is never recommended and not rendered for new clips, its numbers stay on the page (Task 4: `test_disabled_template_is_not_recommended`).
- The app restarts mid-day: toggles, observations and means come back from `social_state.json`; a corrupt or missing file starts empty instead of crashing (Task 4: `test_state_survives_restart_and_bad_file`).
- `social.json` has a 60-char title, an unknown `set_id`, `beats_per_shot: 3` or two templates with the same id: that entry is dropped, the rest load, and the problem is listed on `/social` (Task 2: `test_bad_entries_are_dropped_and_reported`).

---

### Task 1: Templates in the edit

**Files:** Modify `app/media/autoedit.py`, `app/media/rank.py`; Test `tests/test_media.py`

**Interfaces — Produces:**
- `autoedit.make_edit(clip_paths, track_path, out_path, caption: dict, duration=15.0, template: dict | None = None) -> dict`. `template=None` must give today's output (existing tests untouched). With a template, `duration` is ignored and the result dict gains `"audio": "clean" | "own"`.
- `autoedit.TEMPLATE_DEFAULTS = {"duration_s": 15, "beats_per_shot": 4, "punch_in": 1.15, "audio": "clean", "caption_style": "bottom", "hook_text": "", "start_at": "drop"}`; missing keys take these.
- `autoedit.TemplateSkipped(Exception)` with `.reason` in `{"no_track", "clip_too_short"}`.
- `rank.audio_energy(path, max_s: float = MAX_S) -> float` (today's `_audio_energy`, made public with the limit as a parameter; keep `_audio_energy` as an alias).

Rules the tests pin:
- `beats_per_shot`: with a track, shot length = `beats × T`, doubled while under `0.8` s (templates only; `template=None` keeps `MIN_SHOT_S = 1.4`). Own audio: shot length `{2: 1.25, 4: 2.5, 8: 5.0}` s, at most 12 shots.
- `punch_in`: the zoom on odd shots; `1.0` = none.
- `audio: "clean"` with `track_path` None or no match → raise `TemplateSkipped("no_track")`. `audio: "own"` ignores the track entirely.
- `start_at: "start"`: with a track, the audio slice starts on the first beat at or after the clip's matched offset; own audio, shots run in clip order from 0. `"drop"` = today's choice.
- Clip shorter than `0.6 × duration_s` → `TemplateSkipped("clip_too_short")`.
- `caption_style`: `"bottom"` = today's block, with `hook_text` replacing `caption["hook"]` when not empty; `"top_hook"` = `hook_text` (or `caption["hook"]`) in bold 72 px inside a dark rounded box whose top is at y = 280, artist line alone at the bottom; `"none"` = tag only. `render_overlay(png_path, caption, style="bottom", hook_text="")`.

- [ ] **Step 1: Write the failing tests** in `tests/test_media.py` (reuse the `world` fixture and `_tag_coverage`)

```python
T = lambda **kw: {**autoedit.TEMPLATE_DEFAULTS, **kw}

def test_template_none_equals_defaults(world):
    a = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "d0.mp4", {"artist": "A"})
    b = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "d1.mp4", {"artist": "A"}, template=T())
    assert a["cuts"] == b["cuts"] and a["audio_start_s"] == b["audio_start_s"] and b["audio"] == "clean"

@pytest.mark.parametrize("dur", [7, 15])
def test_template_duration(world, dur):
    out = world["dir"] / f"dur{dur}.mp4"
    autoedit.make_edit([world["clip"]], world["track"], out, {}, template=T(duration_s=dur))
    assert abs(autoedit.probe(out)["duration"] - dur) <= 0.2

def test_template_beats_and_punch(world):
    r2 = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "b2.mp4", {}, template=T(beats_per_shot=2, punch_in=1.3))
    r8 = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "b8.mp4", {}, template=T(beats_per_shot=8, punch_in=1.0))
    assert len(r2["cuts"]) > len(r8["cuts"])                       # test track is 120 bpm: 1.0 s shots vs 4.0 s
    assert {s["zoom"] for s in r2["shots"]} == {1.0, 1.3} and {s["zoom"] for s in r8["shots"]} == {1.0}

def test_template_own_audio_and_skips(world):
    r = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "own.mp4", {}, template=T(audio="own"))
    assert r["audio"] == "own" and r["audio_start_s"] is None
    with pytest.raises(autoedit.TemplateSkipped) as e:
        autoedit.make_edit([world["clip"]], None, world["dir"] / "x.mp4", {}, template=T(audio="clean"))
    assert e.value.reason == "no_track"
    with pytest.raises(autoedit.TemplateSkipped) as e:
        autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "y.mp4", {}, template=T(duration_s=30))
    assert e.value.reason == "clip_too_short"                      # the fixture clip is 12 s; if it is not, make one with make_video

def test_template_start_at_start(world):
    r = autoedit.make_edit([world["clip"]], world["track"], world["dir"] / "st.mp4", {}, template=T(start_at="start", duration_s=7))
    assert 0 <= r["audio_start_s"] - r["offset_s"] < 0.6          # first beat at or after the matched offset

@pytest.mark.parametrize("style", ["bottom", "top_hook", "none"])
def test_tag_survives_every_caption_style(world, style):
    out = world["dir"] / f"cap_{style}.mp4"
    autoedit.make_edit([world["clip"]], world["track"], out, {"artist": "A", "hook": "h"}, template=T(caption_style=style, hook_text="Wait for the drop", duration_s=7))
    for t in (0.0, 3.5, 6.5):
        share, n = _tag_coverage(out, t, world["dir"])
        assert n > 400 and share >= 0.9, (style, t, share)

def test_audio_energy_window(world):
    assert 0.0 <= rank.audio_energy(world["clip"], max_s=2.0) <= 1.0
```

- [ ] **Step 2: Run them, see them fail:** `.venv/Scripts/python.exe -m pytest tests/test_media.py -q -k "template or caption_style or audio_energy"` → FAIL (`TEMPLATE_DEFAULTS` missing).
- [ ] **Step 3: Implement** the signature and rules above. Keep `top_hook`'s box clear of the tag (tag occupies y 150–226, x < 540).
- [ ] **Step 4: Run the whole file:** `.venv/Scripts/python.exe -m pytest tests/test_media.py -q` → all pass, including the untouched `test_make_edit` and tag tests.
- [ ] **Step 5: Look at it.** Render the three caption styles from the fixture clip into the scratch folder, grab one frame each with ffmpeg and view the three PNGs. Text must not overlap the tag or leave the frame. Report the three frames.

### Task 2: `social.json`, its loader, and social quests in the engine

**Files:** Create `app/config/social.json`, `app/social/__init__.py`, `app/social/config.py`; Modify `app/quests/engine.py`, `app/core/models.py`, `app/ui_state.py`, `app/server.py` (`build_real_backend`), `app/web/assets/organizer.js`; Test `tests/test_social_config.py`, `tests/test_engine.py`

**Interfaces — Produces:**
- `app.social.config.MIN_SOCIAL_SCORE = 0.35`, `SOCIAL_PATH`.
- `load_social(path=SOCIAL_PATH, festival: dict | None = None) -> SocialConfig`; `SocialConfig` is a dataclass: `quests: list[dict]`, `templates: list[dict]` (each `{"id","name","description","post_text","params"}` with `params` completed from `autoedit.TEMPLATE_DEFAULTS`), `live_variants: int` (default 4), `opusclip: dict` (default `{"send": "none"}`), `problems: list[str]`. A missing file gives an empty config with no problems. Never raises on bad content: the entry is dropped and one line goes into `problems` naming the entry id and the field. `festival` (the loaded `festival.json`) is used to check `set_id` / `zone_id`.
- `QuestEngine.social_quests: list[dict]` (default `[]`), set in `build_real_backend` from `load_social(social_path, festival=config).quests`.
- `create_app(..., social_path: str | os.PathLike | None = None)` and `build_real_backend(..., social_path=None)`: `None` means `SOCIAL_PATH`. Tests that must not see social quests pass a path to an empty file.
- `Quest.social_id: str | None = None`, also in `quest_public`. `drafted_by == "social"` for these.

`social.json` content (exact):

```json
{
  "live_variants": 4,
  "opusclip": {"send": "none"},
  "quests": [
    {"id": "sq_chorus_nova", "title": "Film the chorus at Main Stage", "body": "Hold your phone upright and film 15 seconds of the chorus. The best ones get posted by the festival.", "set_id": "set_nova"},
    {"id": "sq_miru_crowd", "title": "Show us the crowd for Miru", "body": "Turn around and film the crowd singing for 15 seconds. Upright, steady hands.", "set_id": "set_miru"},
    {"id": "sq_ilea_lights", "title": "Catch the lights for ILEA", "body": "Film the stage lights and the crowd in one 15 second shot.", "set_id": "set_ilea"}
  ],
  "templates": [
    {"id": "classic",      "name": "Classic",        "description": "15 s, a cut every 4 beats, caption at the bottom", "params": {}},
    {"id": "quick_hit",    "name": "Quick hit",      "description": "7 s, fast cuts, hook on top",   "params": {"duration_s": 7, "beats_per_shot": 2, "punch_in": 1.3, "caption_style": "top_hook", "hook_text": "Wait for the drop"}},
    {"id": "slow_burn",    "name": "Slow burn",      "description": "30 s from the start, long shots", "params": {"duration_s": 30, "beats_per_shot": 8, "punch_in": 1.0, "start_at": "start"}},
    {"id": "raw_crowd",    "name": "Raw crowd",      "description": "15 s with the clip's own sound, no caption", "params": {"punch_in": 1.0, "audio": "own", "caption_style": "none"}},
    {"id": "hook_first",   "name": "Hook first",     "description": "15 s, fast cuts, hook on top",  "params": {"beats_per_shot": 2, "caption_style": "top_hook", "hook_text": "You had to be there"}},
    {"id": "from_the_top", "name": "From the top",   "description": "15 s from where the clip starts", "params": {"start_at": "start"}},
    {"id": "raw_seven",    "name": "Raw seven",      "description": "7 s, own sound, hook on top",   "params": {"duration_s": 7, "beats_per_shot": 2, "audio": "own", "caption_style": "top_hook", "hook_text": "Sound on"}},
    {"id": "long_raw",     "name": "Long raw",       "description": "30 s, own sound, long shots",   "params": {"duration_s": 30, "beats_per_shot": 8, "punch_in": 1.0, "audio": "own", "start_at": "start"}},
    {"id": "punchy",       "name": "Punchy",         "description": "15 s, fast cuts, strong zoom, no caption", "params": {"beats_per_shot": 2, "punch_in": 1.3, "caption_style": "none"}},
    {"id": "wide_calm",    "name": "Wide and calm",  "description": "15 s, long shots, hook on top", "params": {"beats_per_shot": 8, "punch_in": 1.0, "caption_style": "top_hook", "hook_text": "One chorus, ten thousand voices", "start_at": "start"}}
  ]
}
```

`post_text` default when a template has none: `"{artist} live at {festival}. Filmed by fans, AI-edited."`

Engine rules:
- In `_triggers`, after the timetable block: for each social quest whose `("social", id)` is not in `_used_sets`: zone = the set's `zone_id` (or its own `zone_id`); it is due when it has a `set_id` and `start <= now <= end + DROP_WINDOW_S`, or it has only a `zone_id` (due from the first tick). If due and `free(self._key(zone, "film", "drop_your_clip"))` and `_dest_option(zone, zone, "drop_your_clip", "clip")` exists: add `("social", id)` to `_used_sets`, then draft. Do **not** mark `("drop_your_clip", set_id)`: the automatic after-set quest keeps working (the shipped config has a social quest for every set, so marking it would switch the automatic quest off for the whole night). A social quest for a set that is still a draft when the set ends is dropped the way stale set drafts are today, so the key is free for the after-set quest; an approved one runs its normal course.
- `_draft(..., social: dict | None = None)`: with `social`, call neither the drafter nor its `on_drafted` hook; `title`/`body` = `fit()` of the config text; `drafted_by="social"`, `social_id=social["id"]`, `reason="Written by the social team"`, no taste variants, slots `DROP_SLOTS`. `film_type` stays `"drop_your_clip"`, so slot ceiling, audience and expiry behave as today.
- Two social quests for one zone cannot be open together (same key): the second is drafted when the first closes. That is intended.
- Organizer card tag: "Social team" when `drafted_by == "social"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_social_config.py
def test_shipped_config_is_clean():
    cfg = load_social(festival=load_config())
    assert cfg.problems == [] and len(cfg.templates) == 10 and len(cfg.quests) == 3 and cfg.live_variants == 4
    assert cfg.templates[0]["id"] == "classic" and cfg.templates[0]["params"] == autoedit.TEMPLATE_DEFAULTS
    assert cfg.opusclip == {"send": "none"}

def test_bad_entries_are_dropped_and_reported(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"quests": [
        {"id": "ok", "title": "Film it", "body": "b", "set_id": "set_nova"},
        {"id": "long", "title": "x" * 60, "body": "b", "set_id": "set_nova"},
        {"id": "ghost", "title": "t", "body": "b", "set_id": "set_nope"},
        {"id": "nowhere", "title": "t", "body": "b"}],
      "templates": [
        {"id": "a", "name": "A", "description": "", "params": {}},
        {"id": "a", "name": "dup", "description": "", "params": {}},
        {"id": "b", "name": "B", "description": "", "params": {"beats_per_shot": 3}},
        {"id": "c", "name": "C", "description": "", "params": {"hook_text": "y" * 41}}]}), encoding="utf-8")
    cfg = load_social(p, festival=load_config())
    assert [q["id"] for q in cfg.quests] == ["ok"] and [t["id"] for t in cfg.templates] == ["a"]
    assert len(cfg.problems) == 6 and any("long" in s and "title" in s for s in cfg.problems)

def test_missing_file_is_empty(tmp_path):
    cfg = load_social(tmp_path / "none.json")
    assert cfg.quests == [] and cfg.templates == [] and cfg.problems == []
```

```python
# tests/test_engine.py  (use the file's own engine factory and tick helpers)
def test_social_quest_is_drafted_during_its_set_with_the_teams_words():
    e = engine()
    e.social_quests = [{"id": "sq1", "title": "Film the chorus at Main Stage", "body": "Fifteen seconds, upright.", "set_id": "set_nova"}]
    e.tick()                                                           # set_nova runs from minute 0
    q = next(q for q in e.world.quests.values() if q.social_id == "sq1")
    assert (q.title, q.body, q.drafted_by, q.film_type, q.proof) == ("Film the chorus at Main Stage", "Fifteen seconds, upright.", "social", "drop_your_clip", "clip")
    assert q.set_id == "set_nova" and q.dest_zone == "main_front" and q.status == "draft"
    for _ in range(5): e.tick()
    assert sum(1 for q in e.world.quests.values() if q.social_id == "sq1") == 1          # once only

def test_unapproved_social_draft_gives_way_to_the_after_set_quest():
    # same engine, sq1 never approved; advance past set_nova's end with the file's clock helper and tick
    # the sq1 draft is rejected/closed, and the automatic after-set quest for set_nova is drafted as it is today:
    auto = [q for q in e.world.quests.values() if q.set_id == "set_nova" and q.film_type == "drop_your_clip" and q.social_id is None]
    assert len(auto) == 1 and auto[0].status == "draft" and auto[0].drafted_by != "social"

def test_zone_only_social_quest_and_no_social_quests():
    # {"id": "sq2", "title": "Film the food court", "body": "b", "zone_id": "food_court"} is drafted on the first tick, set_id None
    # with social_quests == [] the engine drafts exactly what it drafted before (compare quest lists of two engines over 30 ticks)
```

- [ ] **Step 2: Run, see fail:** `.venv/Scripts/python.exe -m pytest tests/test_social_config.py tests/test_engine.py -q -k social` → FAIL (module missing).
- [ ] **Step 3: Implement** the loader, the config file, `Quest.social_id`, the trigger and `_draft(social=)`, the wiring in `build_real_backend`, the card tag.
- [ ] **Step 4: Run everything:** `.venv/Scripts/python.exe -m pytest -q` → all pass. The shipped social quests are drafted by every real app, and `tests/test_clips.py::drafts()` is keyed by `film_type`, so a second `drop_your_clip` draft would collide there. Make `real_app()` in `tests/test_clips.py` pass `social_path=<an empty JSON file>` by default; only the `social_night` fixture of Task 5 uses a social config (templates as shipped, `quests: []`). Do the same for any other server, crowd or script test that is not about social quests and now sees an extra draft. `scripts/demo_check.py:75` and `scripts/timed_pitch.py:205` fall back to "the first draft with `proof == "clip"`": check both still pick the quest they mean to against a running app, and make them skip drafts with `drafted_by == "social"` if not. Do not weaken any assert.

### Task 3: Consent on upload

**Files:** Modify `app/server.py` (`fan_clip_upload`, `fan_clip`), `app/clips.py` (`rights_note`), `app/web/assets/fan.js`, `app/web/assets/fan.css`, `scripts/demo_check.py`, `scripts/timed_pitch.py`, `spikes/3-phones/run.py`, `README.md`, `docs/CONTRACT.md`; Test `tests/test_server.py`, `tests/test_clips.py`

**Interfaces — Produces:** clip record fields `consent: bool` and `consent_at: float`; `POST /api/fan/{sid}/clip/{qid}?consent=1`.

Rules: the check sits right after the existing 401 (bad session) and 409 (no active quest) checks and before any byte of the body is read. Only the literal `consent=1` counts. Refusal: `err(400, "consent_required", "Tick the box to let the festival post your clip.")`. `rights_note` becomes: "Each uploader ticked 'The festival may post my clip'. That permission does not cover other people visible in the shot." Fan page: the checkbox and its fine print (copy in Global Constraints) sit above "Film 15 seconds"; the file input is disabled until it is ticked; the tick is remembered for the session only.

- [ ] **Step 1: Write the failing test** in `tests/test_server.py` (reuse the file's helpers that get a fan to an accepted clip quest)

```python
def test_upload_without_consent_is_refused(...):
    for url in (f"/api/fan/{sid}/clip/{qid}", f"/api/fan/{sid}/clip/{qid}?consent=0", f"/api/fan/{sid}/clip/{qid}?consent=true"):
        r = c.post(url, files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
        assert r.status_code == 400 and r.json()["error"] == "consent_required"      # same error shape err() gives elsewhere
    assert app.state.clips == {} and list(upload_dir.glob("*.mp4")) == [] and list(upload_dir.glob("*.part")) == []
    assert c.get(f"/api/fan/{sid}/state").json()["active"]["quest_id"] == qid          # quest still open for the fan
    r = c.post(f"/api/fan/{sid}/clip/{qid}?consent=1", files={"file": ("c.mp4", clip.read_bytes(), "video/mp4")})
    assert r.status_code == 200 and app.state.clips[r.json()["clip_id"]]["consent"] is True
```

- [ ] **Step 2: Run, see fail** (`-k consent`) → FAIL (200 instead of 400).
- [ ] **Step 3: Implement** server check, record fields, fan page checkbox.
- [ ] **Step 4: Add `?consent=1` to every existing caller** that expects the upload to get past the 409 check: `tests/test_clips.py:111,220`, `tests/test_server.py:267-296,320,472`, `scripts/demo_check.py:122`, `scripts/timed_pitch.py:165`, `spikes/3-phones/run.py:115,125`. Leave `tests/test_server.py:81` (401) and `:285` (unknown quest) as they are.
- [ ] **Step 5: Run everything** → all pass.
- [ ] **Step 6: Look at it.** Start the app in `--fake` mode through the preview tools, open the fan page at phone size, accept a film quest: screenshot with the box unticked (button disabled) and ticked. Report both.

### Task 4: Learning state and recommendation

**Files:** Create `app/social/learning.py`; Test `tests/test_social_learning.py`

**Interfaces — Produces** (pure Python, no media imports):

```python
K = 3
def view_score(views: int) -> float
class SocialState:
    def __init__(self, path: Path | None, template_ids: list[str])   # loads path if it holds valid JSON, else starts empty; path None = memory only
    def set_enabled(self, tid: str, on: bool) -> None
    def enabled(self) -> list[str]                                   # config order
    def add_note(self, tid: str, note: float) -> None                # a variant of tid was rendered and scored
    def set_obs(self, clip_id: str, tid: str, posted: bool, views: int | None, sim: bool = False) -> None   # replaces the (clip, tid) observation; posted False removes it
    def obs(self, clip_id: str, tid: str) -> dict | None             # {"posted", "views", "sim"}
    def clear_sim(self) -> int                                       # removes sim observations and the favourite, returns how many
    def has_sim(self) -> bool
    def stats(self) -> dict[str, dict]                               # tid -> {"prior", "mean", "n", "n_sim", "posts", "enabled"}
    def recommend(self, ready_tids: list[str]) -> list[dict]         # [{"template_id", "why": "best" | "testing"}], 0..2 items
    def render_order(self) -> list[str]                              # enabled templates: best, testing, then config order
    sim_favourite: str | None
```

Every mutating method saves atomically (temp file then replace, like `save_clips`) under one lock. Unknown template ids in a loaded file are kept but ignored.

- [ ] **Step 1: Write the failing tests**

```python
IDS = ["a", "b", "c", "d"]

def test_view_score_scale():
    assert view_score(0) == 0 and abs(view_score(999) - 49.5) < 0.01 and view_score(10**6 - 1) <= 99 and view_score(10**9) == 99.0

def test_prior_then_views_take_over():
    s = SocialState(None, IDS)
    assert s.stats()["a"]["prior"] == 50.0 and s.stats()["a"]["mean"] == 50.0
    s.add_note("a", 20); s.add_note("a", 40)
    assert s.stats()["a"]["prior"] == 30.0 and s.stats()["a"]["mean"] == 30.0
    s.set_obs("c1", "a", True, 9999)                                  # view_score = 66.0
    assert abs(s.stats()["a"]["mean"] - (3 * 30 + 66.0) / 4) < 0.01 and s.stats()["a"]["n"] == 1
    s.set_obs("c1", "a", True, 99)                                    # replaces, does not add
    assert s.stats()["a"]["n"] == 1 and abs(s.stats()["a"]["mean"] - (3 * 30 + 33.0) / 4) < 0.01
    s.set_obs("c1", "a", True, None)                                  # posted, views not in yet
    assert s.stats()["a"]["n"] == 0 and s.stats()["a"]["posts"] == 1

def test_recommend_best_and_least_tested_with_ties():
    s = SocialState(None, IDS)
    assert s.recommend(["a", "b", "c"]) == [{"template_id": "a", "why": "best"}, {"template_id": "b", "why": "testing"}]
    s.set_obs("c1", "c", True, 10**6); s.set_obs("c1", "b", True, 10)
    assert s.recommend(["a", "b", "c"]) == [{"template_id": "c", "why": "best"}, {"template_id": "a", "why": "testing"}]
    assert s.recommend(["c"]) == [{"template_id": "c", "why": "best"}] and s.recommend([]) == []
    assert s.render_order()[:2] == ["c", "a"] and sorted(s.render_order()) == IDS

def test_disabled_template_is_not_recommended():
    s = SocialState(None, IDS); s.set_obs("c1", "c", True, 10**6); s.set_enabled("c", False)
    assert "c" not in [r["template_id"] for r in s.recommend(IDS)] and "c" not in s.render_order()
    assert s.stats()["c"]["n"] == 1 and s.stats()["c"]["enabled"] is False

def test_state_survives_restart_and_bad_file(tmp_path):
    p = tmp_path / "social_state.json"
    s = SocialState(p, IDS); s.add_note("a", 80); s.set_obs("c1", "b", True, 500, sim=True); s.set_enabled("d", False)
    t = SocialState(p, IDS)
    assert t.stats() == s.stats() and t.has_sim() and t.enabled() == ["a", "b", "c"]
    assert t.clear_sim() == 1 and not SocialState(p, IDS).has_sim()
    p.write_text("{not json", encoding="utf-8")
    assert SocialState(p, IDS).stats()["a"]["mean"] == 50.0
```

- [ ] **Step 2: Run, see fail** → FAIL (module missing). **Step 3: Implement.** **Step 4: Run** `tests/test_social_learning.py` → pass.

### Task 5: Variants in the clip pipeline, scoring, and the social API

**Files:** Create `app/social/virality.py`; Modify `app/clips.py`, `app/server.py`, `docs/CONTRACT.md`; Test `tests/test_clips.py`, `tests/test_server.py`

**Interfaces — Consumes:** Task 1 `make_edit(template=)`, `TemplateSkipped`, `rank.audio_energy`; Task 2 `load_social`, `MIN_SOCIAL_SCORE`; Task 3 `consent`; Task 4 `SocialState`.

**Interfaces — Produces:**
- `virality.LocalScorer.score(variant_path, clip: dict) -> {"note": int, "source": "local", "components": None}` (formula in Global Constraints). `virality.make_scorer(cfg: SocialConfig) -> scorer`: `LocalScorer()` unless Task 9 says otherwise. A scorer never raises.
- `ClipPipeline(config, edits_dir, mark, tracks_dir=None, workers=2, social: SocialConfig | None = None, state: SocialState | None = None, mark_variant=None, scorer=None)`. `social=None` or no templates → today's behaviour exactly.
- `ClipPipeline.variants_idle() -> bool` (queue empty and nothing rendering), for tests and the page.
- Server: `S.mark_variant(clip_id, template_id, **fields)` (merges into `clips[clip_id]["variants"][template_id]` under the lock, then saves); `S.social`, `S.social_state` (file `clips_json.parent / "social_state.json"`).
- Clip record additions: `social: {"eligible": bool, "reason": str | None}`, `social_excluded: bool` (default False), `variants: {tid: {"status": "queued" | "rendering" | "ready" | "failed" | "skipped", "reason": str | None, "path": str | None, "audio": "clean" | "own" | None, "note": int | None, "note_source": str | None, "components": dict | None, "render_s": float | None}}`.
- Fan payload `clip` gains `selected: bool`; when the clip is ready and eligible its `message` is "Your clip made the selection."

Pipeline behaviour:
1. Match and score as today. Compute eligibility (Global Constraints); `consent` and `review` are read from the record through a `get_clip(clip_id) -> dict` callable the server passes (add it to the constructor as `get_clip=None`).
2. Not eligible, or no templates: today's single edit at `edits/<clip_id>.mp4`, nothing else.
3. Eligible: `order = state.render_order()`. Mark every template in `order` `queued`. Render `order[0]` inline to `edits/<clip_id>/<tid>.mp4`; if it is skipped or fails, try the next, and if none works fall back to step 2's edit. That file is the fan's `edit_path`; make the poster from it; return, so the fan's status turns `ready`.
4. The next `live_variants - 1` templates go to the variant queue with priority 0, the rest with priority 1. One daemon worker thread takes jobs by (priority, sequence); a priority-1 job waits (poll 0.5 s) while any clip job is queued or running in `executor`. Each job: `rendering` → `make_edit` → `ready` + scorer → `state.add_note(tid, note)`; `TemplateSkipped` → `skipped` with its reason; any other exception → `failed` with `reason` = the exception class name. The inline variant is scored the same way.
5. The caption is today's dict; `hook` stays `pick_hook(clip_id)`.

Server endpoints (all: `org_ok` else `deny_org()`; bodies are JSON objects):

| Route | Does |
|---|---|
| `GET /api/social/state` | `{"templates": [{"id","name","description","params","enabled","prior","mean","n","n_sim","posts"}], "clips": [{"clip_id","artist","song","fan_label","score","eligible","reason","excluded","poster_url","variants": [{"template_id","status","reason","note","note_source","recommended","why","posted","views","sim","url"}]}], "quests": [{"id","title","body","set_id","zone_id"}], "sim_active": bool, "problems": [str], "scorer": "local" \| "opusclip", "rendering": bool}`. `quests` is the config list, read-only. Clips newest first; only clips with `consent`. `recommended`/`why` come from `state.recommend(ready template ids of that clip)`, computed on every call. `fan_label` is `fan_name`; never `sid` or `fan_id`. |
| `POST /api/social/template/{tid}` `{"enabled": bool}` | toggles; 404 unknown id; 400 if `enabled` is not a bool |
| `POST /api/social/clip/{clip_id}` `{"excluded": bool}` | sets `social_excluded`; 404 / 400 likewise |
| `POST /api/social/views` `{"clip_id","template_id","posted": bool,"views": int \| null}` | `state.set_obs(..., sim=False)`. 400 unless the variant exists and is `ready`, `posted` is a bool, and `views` is null or an int (not bool) in 0…1 000 000 000 |
| `GET /api/social/variant/{clip_id}/{tid}` | the mp4 (inline), 404 unless `ready` and the file exists |

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_clips.py — a second module fixture `social_night`, built like `night` (same generated track and fan_match.mp4, a 12 s clip),
# plus fan_noise.mp4 uploaded for film_the_festival. Wait until both clips are ready/failed AND app.state.pipeline.variants_idle()
# before yielding, and again before the fixture undoes its monkeypatch (background renders must not outlive the cache patch).
@needs_ffmpeg
def test_eligible_clip_gets_variants_and_the_fan_gets_one(social_night):
    rec_ = social_night["app"].state.clips[social_night["ids"]["match"]]
    assert rec_["status"] == "ready" and rec_["consent"] is True and rec_["social"] == {"eligible": True, "reason": None}
    v = rec_["variants"]
    assert set(v) == {t["id"] for t in social_night["app"].state.social.templates}
    assert v["classic"]["status"] == "ready" and rec_["edit_path"] == v["classic"]["path"]          # cold start: config order, classic first
    assert v["slow_burn"]["status"] == "skipped" and v["slow_burn"]["reason"] == "clip_too_short"   # 30 s from a 12 s clip
    assert v["raw_crowd"]["status"] == "ready" and v["raw_crowd"]["audio"] == "own"
    for tid, x in v.items():
        if x["status"] == "ready":
            assert Path(x["path"]).is_file() and 0 <= x["note"] <= 99 and x["note_source"] == "local"
    assert probe(v["quick_hit"]["path"])[2] == pytest.approx(7.0, abs=0.3)
    assert social_night["first_ready_s"] < 80                                                       # the fan did not wait for the other variants
    st = social_night["c"].get(f"/api/fan/{social_night['a']}/state").json()["clip"]
    assert st["selected"] is True and st["message"] == "Your clip made the selection."

@needs_ffmpeg
def test_unmatched_clip_keeps_todays_single_edit(social_night):
    rec_ = social_night["app"].state.clips[social_night["ids"]["noise"]]
    assert rec_["status"] == "ready" and rec_["social"]["eligible"] is False and rec_["social"]["reason"] in ("below_threshold", "no_artist")
    assert rec_.get("variants") in (None, {}) and probe(rec_["edit_path"])[:2] == (1080, 1920)

@needs_ffmpeg
def test_social_state_recommends_two_ready_variants(social_night):
    c = social_night["c"]
    s = c.get("/api/social/state").json()
    clip = next(x for x in s["clips"] if x["clip_id"] == social_night["ids"]["match"])
    recs = [x for x in clip["variants"] if x["recommended"]]
    assert [x["why"] for x in recs] == ["best", "testing"] and all(x["status"] == "ready" for x in recs)
    assert s["scorer"] == "local" and s["sim_active"] is False and "sid" not in json.dumps(s) and "fan_id" not in json.dumps(s)
    assert c.get(recs[0]["url"]).status_code == 200

@needs_ffmpeg
def test_views_validation_and_replace(social_night):
    c, cid = social_night["c"], social_night["ids"]["match"]
    post = lambda **b: c.post("/api/social/views", json={"clip_id": cid, "template_id": "classic", "posted": True, **b})
    for bad in (-5, "12k", 1.5, True, 2 * 10**9):
        assert post(views=bad).status_code == 400
    assert c.post("/api/social/views", json={"clip_id": "nope", "template_id": "classic", "posted": True, "views": 5}).status_code == 400
    assert c.post("/api/social/views", json={"clip_id": cid, "template_id": "slow_burn", "posted": True, "views": 5}).status_code == 400   # skipped, not ready
    before = c.get("/api/social/state").json()
    assert next(t for t in before["templates"] if t["id"] == "classic")["n"] == 0
    assert post(views=1000).status_code == 200 and post(views=100000).status_code == 200
    t = next(t for t in c.get("/api/social/state").json()["templates"] if t["id"] == "classic")
    assert t["n"] == 1 and t["posts"] == 1

def test_social_api_needs_the_organizer_token(...):       # tests/test_server.py, fake app, no cookie
    for m, u in (("get", "/api/social/state"), ("post", "/api/social/views"), ("get", "/social")):
        assert getattr(c, m)(u).status_code == 401
```

Also keep the existing `night` tests green without edits beyond Task 3's `?consent=1`: its `set_nova` clip now also gets variants; `test_matched_clip_becomes_a_ready_edit` asserts the poster at `uploads/edits/<clip_id>.jpg`, a 15 s 1080×1920 edit and `night["secs"] < 80`. All three must still hold.

- [ ] **Step 2: Run, see fail** → FAIL (`social` key missing). **Step 3: Implement** scorer, pipeline, `mark_variant`, endpoints, fan payload. **Step 4: Run everything** → all pass. **Step 5:** add the record fields and routes to `docs/CONTRACT.md`.

### Task 6: Simulated views

**Files:** Create `app/social/sim.py`; Modify `app/server.py`; Test `tests/test_social_learning.py`, `tests/test_server.py`

**Interfaces — Produces:**
- `sim.simulate_24h(state: SocialState, clips: list[dict], seed: int = 7) -> int`: returns how many observations it wrote. `clips` are eligible, not excluded clip records. Clip by clip, oldest first: take `state.recommend(ready ids of the clip)`; for each recommended variant with no observation yet, `state.set_obs(clip_id, tid, True, views, sim=True)`. Stats are re-read after every clip, so exploration spreads over templates within one press. Real observations are never overwritten. Favourite and views per Global Constraints; the RNG is `random.Random(f"{seed}:{clip_id}:{tid}")` per observation so results do not depend on call order.
- `POST /api/social/simulate` → `{"ok": true, "added": n, "favourite": tid}`; `POST /api/social/clear_sim` → `{"ok": true, "removed": n}`. Organizer token.

- [ ] **Step 1: Write the failing test**

```python
def test_simulation_moves_the_recommendation_within_three_presses():
    ids = ["a", "b", "c", "d"]
    s = SocialState(None, ids)
    for tid, note in zip(ids, (60, 40, 30, 20)):          # the notes favour "a"; the favourite becomes "b", the first clip's "testing" pick
        s.add_note(tid, note)
    clips = [{"clip_id": f"c{i}", "created": i, "variants": {t: {"status": "ready"} for t in ids}} for i in range(3)]
    assert s.recommend(ids)[0]["template_id"] == "a"
    for _ in range(3):
        simulate_24h(s, clips)
    assert s.sim_favourite == "b" and s.recommend(ids)[0] == {"template_id": "b", "why": "best"}
    assert s.has_sim() and all(o["sim"] for o in (s.obs(c["clip_id"], t) for c in clips for t in ids) if o)

def test_simulation_keeps_real_views_and_can_be_cleared():
    s = SocialState(None, ["a", "b"]); s.set_obs("c0", "a", True, 123)
    simulate_24h(s, [{"clip_id": "c0", "created": 0, "variants": {"a": {"status": "ready"}, "b": {"status": "ready"}}}])
    assert s.obs("c0", "a") == {"posted": True, "views": 123, "sim": False} and s.obs("c0", "b")["sim"] is True
    s.clear_sim(); assert s.obs("c0", "b") is None and s.sim_favourite is None and s.obs("c0", "a")["views"] == 123
```

Plus, in `tests/test_server.py`: `/api/social/simulate` on an app with no clips returns `added == 0`, and `/api/social/state` then has `sim_active` False.

- [ ] **Step 2: Run, see fail. Step 3: Implement. Step 4: Run everything** → all pass. If the three-press test fails with the constants in Global Constraints, do not loosen the test: report the numbers back instead (the constants are the plan's, not yours to change silently).

### Task 7: The `/social` page

**Files:** Create `app/web/social.html`, `app/web/assets/social.js`, `app/web/assets/social.css`; Modify `app/server.py` (route `/social` with `keep_token`, like `/artist`), `app/web/organizer.html` (link "Social pack" in `#demo-links`), `app/web/assets/organizer.js` + the organizer payload (one more line in the clips counter: "N selected for social", N = eligible clips, flagged `simulated: false`); Test `tests/test_server.py`

Layout, top to bottom, in the organizer screen's style (reuse the tokens and components of `organizer.css`; no new fonts or colours):
1. Header: "Social pack · Day 1", the note source ("Local estimate" or "OpusClip"), "Download today's pack" (Task 8; until then the button is absent), "Simulate 24h", and "Clear simulated views" only while `sim_active`. The banner "Views on this page are simulated." shows while `sim_active`.
2. Config problems, if any, as a plain list.
3. **Templates**: one row each: on/off switch, name, description, a bar for `mean` (0–99), the number, "N posts", and "SIM" beside the number when `n_sim > 0`. Sorted by `mean`, highest first.
4. **Today's clips**: one card per clip: poster, artist · song, fan label, score, "Leave out" toggle. Not eligible clips are listed below the others, greyed, with the reason in words ("Too shaky or dark", "No artist matched", "Needs a check"). On a card, the two recommended variants first, each with a player, the note, the reason chip ("Best so far" / "Testing it"), a "Posted" checkbox and a "Views after 24h" number field that saves on change; a simulated number shows the "SIM" badge. "Show all variants" opens the rest with the same controls, including `queued`/`rendering`/`skipped` states in words.
5. **Filming quests**: the team's quests from the config, read-only: title, body, the set or place. One line under it: "Edit `app/config/social.json` to change quests and templates."
6. The page polls `GET /api/social/state` every 2 s and re-renders without losing focus in a field being typed in.

- [ ] **Step 1: Failing test:** `/social?k=<token>` sets the cookie and redirects like `/artist`; `/social` without a token is refused the same way `/artist` is; the snapshot payload has the new counter line. **Step 2: Run, see fail. Step 3: Build the page. Step 4: Run everything** → pass.
- [ ] **Step 5: Show it.** Run the real app locally (`python -m app.server --no-camera --speed 10`) through the preview tools, upload two generated test clips through the API (the helpers in `tests/test_clips.py` show how; never real fan footage), open `/social`, and capture: (a) the page with variants and both recommendation chips, (b) after one "Simulate 24h" press, with the banner and SIM badges, (c) after three presses, with the top template changed. Report the three captures and what moved. Check 1280 px and 390 px widths.

### Task 8: The pack

**Files:** Create `app/social/export.py`; Modify `app/server.py`, `app/web/assets/social.js`; Test `tests/test_social_export.py`, `tests/test_server.py`

**Interfaces — Produces:**
- `export.build_pack(records: list[dict], state: SocialState, social: SocialConfig, festival: str, out_zip: Path, day: str = "Day-1") -> dict` → `{"clips": n, "variants": m}`; raises `export.NothingToPack` when no clip qualifies. In the pack: clips with `consent is True`, `social.eligible`, not `social_excluded`, at least one `ready` variant.
- `GET /api/social/pack.zip` (organizer token): builds into `clips_json.parent / "packs" / "Day-1.zip"` with `asyncio.to_thread`, then `FileResponse(..., filename="Day-1.zip")`. 409 `nothing_to_pack` when empty.

Layout (`zipfile.ZIP_STORED`):

```
Day-1/README.txt
Day-1/manifest.csv
Day-1/<artist-slug>/<clip_id[:8]>/original<ext>
Day-1/<artist-slug>/<clip_id[:8]>/<template_id>.mp4
```

`artist-slug` = lowercase, every run of characters outside `a-z0-9` turned into `-`, trimmed, `"artist"` if empty. `manifest.csv`: `utf-8-sig`, one row per ready variant, columns in this order: `clip_id, fan, consent, set_id, artist, song, template_id, template_name, note, note_source, recommended, why, posted, views, views_source, post_text, file, people_check`. `fan` = `fan_name`; `consent` = `yes`; `recommended` = `yes`/`no`; `why` = `Best so far` / `Testing it` / empty; `views_source` = `SIM` / `real` / empty; `post_text` = the template's `post_text` formatted with artist, song, festival; `file` = path inside the zip; `people_check` = `Check before posting: other people in the shot have not agreed`. `README.txt` says, in plain sentences: what the folders are; that every edit is marked AI-edited and the post text says so; that each fan ticked "The festival may post my clip" and that this does not cover other people in the shot; that the two rows marked `recommended` per clip are the ones to post, and why there are two; how to give views back (open `/social`, tick "Posted", type the views after 24 h); and, when any SIM observation exists, that views marked SIM are simulated and are not real results.

- [ ] **Step 1: Write the failing tests** (`tests/test_social_export.py`, files are tiny fake mp4 bytes in `tmp_path`)

```python
def test_pack_layout_manifest_and_exclusions(tmp_path):
    # four records: ok (artist "NOVA K", variants classic ready + quick_hit ready + slow_burn skipped),
    # no consent, eligible but social_excluded, not eligible. state: obs(ok, classic) = posted, 1000 views, sim=True
    info = build_pack(records, state, social, "Demo Festival", tmp_path / "p.zip")
    names = set(zipfile.ZipFile(tmp_path / "p.zip").namelist())
    assert info == {"clips": 1, "variants": 2}
    assert names == {"Day-1/README.txt", "Day-1/manifest.csv", "Day-1/nova-k/okokokok/original.mp4",
                     "Day-1/nova-k/okokokok/classic.mp4", "Day-1/nova-k/okokokok/quick_hit.mp4"}
    rows = list(csv.DictReader(io.StringIO(zipfile.ZipFile(tmp_path / "p.zip").read("Day-1/manifest.csv").decode("utf-8-sig"))))
    assert len(rows) == 2 and list(rows[0]) == COLUMNS and {r["recommended"] for r in rows} == {"yes"}
    r = next(r for r in rows if r["template_id"] == "classic")
    assert (r["views"], r["views_source"], r["consent"], r["fan"]) == ("1000", "SIM", "yes", "Fan 12")
    assert "AI-edited" in r["post_text"] and "NOVA K" in r["post_text"] and r["file"] == "Day-1/nova-k/okokokok/classic.mp4"
    text = zipfile.ZipFile(tmp_path / "p.zip").read("Day-1/README.txt").decode("utf-8")
    assert "simulated" in text and "AI-edited" in text and "other people" in text
    assert "fan_id" not in json.dumps(rows) and "sid" not in list(rows[0])

def test_pack_refuses_when_nothing_qualifies(tmp_path):
    with pytest.raises(NothingToPack): build_pack([], state, social, "F", tmp_path / "e.zip")

def test_artist_slug():
    assert [slug(x) for x in ("NOVA K", "Țări / Mări!", "", "../../etc")] == ["nova-k", "ri-m-ri", "artist", "etc"]
```

Plus in `tests/test_clips.py` on `social_night`: `GET /api/social/pack.zip` is 200, opens as a zip, and holds the matched clip's `original.mp4` and `classic.mp4`; on a fresh app it is 409.

- [ ] **Step 2: Run, see fail. Step 3: Implement, add the button. Step 4: Run everything** → pass. **Step 5:** unzip one real pack from the Task 7 run into the scratch folder, play one variant, open the CSV, and report what is in it.

### Task 9 (gated on a key): OpusClip scorer

Do this task only when Andrei or Matei says a paid OpusClip key exists and puts it in the environment as `OPUSCLIP_API_KEY`. Without it, stop after Task 8: the product is complete on "Local estimate".

**Files:** Create `spikes/5-opusclip/probe.py`, `spikes/5-opusclip/NOTES.md`; Modify `app/social/virality.py`; Test `tests/test_social_virality.py`

**Interfaces — Produces:** `virality.OpusClipScorer(api_key: str, post=httpx.post, get=httpx.get, timeout_s: float = 20.0)` with the same `score()` as `LocalScorer`, returning `{"note": 0..99, "source": "opusclip", "components": {"hook": .., "flow": .., "trend": ..} | None}`. `make_scorer(cfg)` returns it only when `cfg.opusclip["send"] == "all"` **and** the env key is set; otherwise `LocalScorer`. On any error, timeout, non-2xx reply or a reply without a usable note, it returns the local estimate (`source: "local"`) for that variant.

- [ ] **Step 1: Probe by hand.** Read OpusClip's current API documentation (do not write endpoints from memory). `probe.py` sends **one generated test clip** (from `tests/test_media.make_video`, never fan footage) and prints the raw reply. Write to `NOTES.md`: the endpoint used, whether a score-only call exists on this plan, whether a 7 s and a 15 s clip are accepted, the reply shape, seconds per call, cost per call. If no usable note comes back, write that down and stop: the fallback stays.
- [ ] **Step 2: Failing tests** with injected `post`/`get` fakes: a reply in the shape recorded in `NOTES.md` gives `source == "opusclip"`; a timeout, a 402, and a reply without a note each give `source == "local"`; `make_scorer` with `send: "none"` returns `LocalScorer` even with the key set, and with `send: "all"` but no key also `LocalScorer`.
- [ ] **Step 3: Implement. Step 4: Run everything** → pass. Leave `social.json` at `"send": "none"`: switching it is a human decision under Art. 9.5.

## When all tasks are done

- [ ] `.venv/Scripts/python.exe -m pytest -q` → all pass.
- [ ] `python scripts/demo_check.py` against a locally running app → passes with the consent flag.
- [ ] README: a short "Social pack" section (what `/social` does, that views in the demo are simulated and labelled, that consent is a tick box, that OpusClip is off unless `send` is `"all"` and a key is set).
- [ ] Report: what was built, the three `/social` captures, and a "Not verified" line for anything not run (OpusClip, the hosted server, real phones).
- [ ] No commit, no push.


---

# PART 2: DESIGN (spec, verbatim, Romanian)

# Quest-uri UGC: clipuri ale fanilor → template-uri → folder pentru social, cu learning din vizualizări

Design, 12 decembrie 2026. Stare: **propus, așteaptă aprobarea**.
Marcaje: **(decis)** = spus de Matei; **(propunerea mea)** = ales de mine, se poate schimba.

## 1. De ce

Fanii filmează oricum concertele, dar clipurile rămân în galerii. Echipa de social a festivalului are nevoie de conținut nou zilnic și nu știe dinainte ce format prinde. Sistemul transformă quest-urile de filmare într-o sursă zilnică de clipuri gata de postat și învață din vizualizările reale ce format merită folosit.

Pentru juriu, legătura e directă. Criteriul Impact (30%) cere „mai multe vizualizări”. Site-ul numește „jackpot” exact acest subiect: „UGC-style videos, made automatically for TikTok and Instagram”.

## 2. Ce face (decis)

1. **Echipa de social scrie lista de quest-uri de filmare**, de exemplu „filmează refrenul de la Main Stage”.
2. **Echipa de social scrie lista de template-uri.** Un template e un fel de montaj: cadru, ritm, text, durată. Pornim cu în jur de 10.
3. **Fanul face quest-ul** și urcă clipul.
4. **Filtrul tehnic** aruncă clipurile care nu se pot folosi.
5. **Montajul:** un clip bun cu un artist pe scenă iese în mai multe variante, câte una pe template.
6. **OpusClip** dă fiecărei variante o notă de viralitate.
7. **Folderul** ajunge la echipa de social media.
8. **Learning-ul:** din numărul de vizualizări, sistemul învață ce template funcționează.

## 3. Obiective, non-obiective, anti-obiective

**Obiective**
- Un clip urcat de fan iese, fără intervenție umană, în mai multe variante gata de postat, toate marcate „AI-edited” (Art. 9.2).
- Echipa de social primește zilnic un folder ordonat, cu o recomandare clară: ce variantă să posteze.
- După ce echipa trece vizualizările, recomandarea se schimbă vizibil. În demo, asta se vede în câteva secunde, cu vizualizări simulate.

**Non-obiective (doar în pitch)**
- Postarea automată pe TikTok sau Instagram.
- Citirea automată a vizualizărilor din platforme (cere conturi business și aprobarea aplicației de către platforme).
- Detectarea automată a trendurilor de pe platforme.
- Template-uri care cer efecte noi de montaj în afară de cele de la §6.2.

**Anti-obiective** (ar fi un eșec chiar dacă tehnic merge)
- Să postăm sau să trimitem un clip fără acordul fanului.
- Să publicăm fețe în prim-plan ale unor oameni care n-au fost întrebați.
- Să arătăm pe scenă cifre de vizualizări ca reale când sunt simulate.
- Ca echipa de social să primească 10 variante pe clip, fără nicio recomandare. Asta ar fi muncă în plus, nu ajutor.

## 4. Constrângeri

- **Timp:** 24h de construcție, cu o echipă de 5–6 oameni. Felia trebuie să meargă live.
- **Regulament:**
  - Art. 9.5 interzice date personale ale oamenilor reali în uneltele AI. OpusClip e un AI găzduit, deci clipurile cu oameni reali nu i se trimit fără aprobarea organizatorilor. Până atunci, la OpusClip ajung doar clipuri de test și filmări ale echipei, cu acord.
  - Art. 9.1: nicio piesă sau imagine reală de artist fără permisiune.
  - Art. 9.2: tot ce e făcut cu AI e marcat.
- **OpusClip, neverificat:**
  - API-ul cere un plan plătit. Nota de viralitate (0–99, cu componentele hook, flow, trend) apare documentată doar pentru planurile Pro și Starter.
  - Un endpoint separat doar pentru notă apare pe blogul lor, nu l-am găsit în documentația API-ului.
  - OpusClip e gândit pentru video-uri lungi, iar variantele noastre au 7–30 s.
  - **Prima sarcină e un test cu cheia reală.** Fără acces, se folosește varianta de rezervă de la §6.4.
- **Serverul găzduit (AGENTS.md):**
  - Nu are GPU, deci randarea e lentă.
  - Nu are `data/` (filmări, piese).
  - Orice push pe `main` repornește aplicația și resetează demo-ul.
  - Randarea grea și demo-ul rulează pe laptopul cu GPU.
- **Viteza randării:** un montaj ia 6–14 s pe laptop. 10 variante × N clipuri e prea mult pentru un demo live, așa că se randează pe rând, în fundal (§6.2).

## 5. Variante de construcție

| | Cum | Avantaj | Dezavantaj |
|---|---|---|---|
| **A. Extindem ce există** (recomandat) | `ClipPipeline` primește lista de template-uri și randează variantele cu `autoedit.make_edit` parametrizat. Learning-ul și exportul sunt module noi. O pagină nouă `/social`. | Refolosește filtrul, potrivirea audio, montajul și eticheta, care sunt testate. Merge live în aplicația existentă. | Variantele nu pot face mai mult decât știe deja montajul nostru. |
| B. Lăsăm montajul pe OpusClip | Trimitem clipul la OpusClip și luăm înapoi clipurile tăiate, cu subtitrări și notă. | Arată „profesionist” și nu mai scriem noi montajul. | Depinde complet de un API neverificat și de Art. 9.5. Fără acces, nu avem nimic. Nici template-urile nu mai sunt ale echipei de social. |
| C. Job separat, dimineața | Un script rulează noaptea peste toate clipurile și scrie folderul. | Simplu, fără presiune de timp. | În demo nu se vede nimic live, iar Funcționalitatea (25%) se judecă pe live. |

**Recomand A.** E singura variantă care merge live chiar dacă OpusClip nu răspunde. Template-urile rămân ale echipei de social, iar OpusClip intră ca notă, nu ca fundație. **Așteaptă alegerea ta.**

## 6. Cum funcționează (varianta A)

### 6.1 Quest-urile și template-urile echipei de social

- Fișier nou `app/config/social.json`, cu două liste.
  - `quests[]`: `{id, title (≤40 caractere), body (≤140 caractere), set_id | zone_id}`. Intră în motor ca quest-uri de filmare `drop_your_clip` legate de setul sau zona respectivă (mecanism existent).
  - `templates[]`: `{id, name, description, params}`, cu parametrii de la §6.2.
- **(propunerea mea)** În 24h, echipa editează fișierul. Pagina `/social` le arată și permite pornirea sau oprirea unui template. Editarea completă din pagină rămâne pentru mai târziu.

### 6.2 Montajul pe template

`autoedit.make_edit` primește un `template` cu parametri pe care montajul îi știe deja sau aproape:

| Parametru | Valori | Există azi? |
|---|---|---|
| `duration_s` | 7, 15, 30 | da (`duration`) |
| `beats_per_shot` | 2, 4, 8 | aproape (azi e 4 sau 8, ales automat) |
| `punch_in` | 1.0, 1.15, 1.3 | aproape (azi e 1.15 fix, la cadrele impare) |
| `audio` | `clean` (piesa) / `own` (sunetul din clip) | da (cu piesă sau fără) |
| `caption_style` | `bottom` / `top_hook` / `none` | parțial (azi e doar jos) |
| `hook_text` | text scurt de deschidere, de la echipă | nu, e un câmp nou în overlay |
| `start_at` | `drop` (momentul cel mai puternic) / `start` | da (alege azi momentul cel mai puternic) |

Eticheta „AI-edited” rămâne pe toate variantele, oricare ar fi template-ul.

**(propunerea mea)** În config sunt 10 template-uri. Demo-ul live randează doar primele 4 pe clip, iar restul se randează în fundal, câte unul pe rând, după ce se termină clipurile noi.

### 6.3 Filtrul tehnic

Se folosește `rank.score_clip` (existent). Un clip trece dacă `score ≥ 0.35` **(propunerea mea; se calibrează pe clipurile de test)**. Dacă Jev e pornit (planul din `docs/superpowers/plans/2026-12-11-jev-clip-scoring.md`), clipurile marcate „de verificat” nu intră automat în folder.

### 6.4 Nota de viralitate

- **OpusClip** dă nota pentru fiecare variantă randată. Păstrăm nota totală (0–99) și componentele, dacă vin.
- **Rezerva:** dacă OpusClip nu răspunde sau nu avem acces, folosim o estimare locală (nota tehnică × energia sunetului în primele 2 s). Pe ecran apare „estimare locală”, nu „OpusClip”.
- Nota e doar punctul de plecare, înainte să existe vizualizări reale.

### 6.5 Recomandarea și learning-ul

- **Învățarea e pe template, nu pe clip.** Pentru fiecare template ținem o medie: la început, media notelor OpusClip; apoi, tot mai mult, vizualizările reale.
  - **(propunerea mea)** Media e Bayesiană: `(k × nota_medie + Σ log10(vizualizări+1)) / (k + n)`, pe aceeași scară și cu `k = 3`.
- **Pe fiecare clip recomandăm 2 variante:**
  - template-ul cu media cea mai bună;
  - template-ul cel mai puțin testat până acum, ca să testăm și template-urile noi.
- **Pe ecran** apare de ce s-a recomandat o variantă: „cel mai bun până acum” sau „îl testăm”.

### 6.6 Folderul pentru echipa de social

Pagina `/social` are un buton „Descarcă pachetul zilei”, care face un `.zip`:

```
Ziua-1/
  README.txt                          ce e în pachet, cum se trec vizualizările înapoi
  manifest.csv                        clip, fan (pseudonim), acord da/nu, set, artist, template, nota, sursa notei,
                                      recomandat (da/nu), motiv, text propus pentru postare
  <artist>/<clip_id>/
    original.mp4
    <template_id>.mp4                 fiecare variantă randată
```

În folder intră doar clipuri cu acord de folosire bifat la upload. **Acum nu există o bifă:** pagina fanului nu are niciuna, iar README spune doar că trimiterea clipului include permisiunea. **(propunerea mea)** Adăugăm pe pagina fanului o bifă explicită, „Festivalul poate posta clipul meu”. Upload-ul nu merge fără ea, iar câmpul `consent` se salvează în înregistrarea clipului. Trimiterea pe e-mail sau Drive rămâne doar în pitch.

### 6.7 Vizualizările înapoi (propunerea mea; confirmarea ta e încă deschisă)

- Pe `/social`, fiecare variantă recomandată are un rând: „postat? (da/nu)”, „vizualizări la 24h”.
- Când se salvează, learning-ul se actualizează pe loc.
- **În demo:** un buton „Simulează 24h” generează vizualizări pentru variantele postate, dintr-o „preferință ascunsă” a publicului pe template. Totul e marcat **SIM**. Recomandarea se mută vizibil spre template-ul preferat după 2–3 apăsări.

### 6.8 Ce vede fiecare

- **Fanul:** quest-ul, apoi „clipul tău a intrat în selecție”. Fanul primește înapoi o singură variantă, nu toate.
- **Organizatorul:** în panou, un rând nou în contorul de clipuri și un link spre `/social`.
- **Echipa de social:** pagina `/social` cu trei părți:
  1. **Template-uri:** pentru fiecare, media, numărul de postări și bara „cât de bine merge”.
  2. **Clipurile zilei:** variantele, nota și recomandarea.
  3. **Vizualizări:** câmpurile de completat, plus butonul de descărcare a pachetului.

## 7. Ce rămâne la alegerea celui care construiește

- Lista exactă și numele celor 10 template-uri (pornind de la parametrii de la §6.2).
- Pragul filtrului, calibrat pe cele 10 clipuri de test.
- Aspectul paginii `/social`, în stilul panoului organizatorului (deja restilizat).
- Ordinea randării în fundal.
- Formatul exact al răspunsului OpusClip, după testul cu cheia.

## 8. Întrebări deschise (ale tale)

1. Varianta de construcție: A (recomandat), B sau C?
2. Vizualizările înapoi: o pagină în care echipa le scrie, plus simulare în demo (propunerea mea)?
3. Avem un cont OpusClip plătit, sau îl cumpărăm? Fără el, demo-ul arată „estimare locală”.
