# The model chooses the quest: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** For the crowded-area walk quest, the language model picks the destination, the sponsor (or the festival) and the reward from a menu the engine builds, and a one-line reason shows on the organizer's card.

**Architecture:** The engine lists every allowed (destination × funding) option for a crowded source. The template picks one at once (today's rule) and writes a rules reason; the model's reply, arriving 8 to 21 s later, may switch the draft to another option on the menu (re-checked at arrival) with its own reason. Film quests are unchanged.

**Tech Stack:** Python 3.12, FastAPI app in `app/`, pytest, vanilla JS organizer screen, local `claude` command (haiku).

**Spec:** `docs/superpowers/specs/2026-12-12-llm-quest-choice-design.md`

## Global Constraints

- **No git commits** (Andrei's rule: commit only when he asks; a commit moves the `pre-event` tag). Ignore the skill's commit steps.
- Sponsors in `app/config/festival.json`, in this order (exact values):
  - `heineken`: name "Heineken", `zone_id` null, `funds_kinds` ["bar"], `fee_per_visitor` 3.0, `fee_per_clip` 0.0, `budget` 4000.0, reward {kind "perk", label "A Heineken at the bar, ID checked", cost 12.0}
  - `cocacola`: name "Coca-Cola", `zone_id` "sponsor_wall", `funds_kinds` ["food"], `fee_per_visitor` 4.0, `fee_per_clip` 6.0, `budget` 5000.0, reward {kind "merch", label "A free Coca-Cola", cost 2.5}
  - `lumo`: name "Lumo Mobile", `zone_id` null, `funds_kinds` ["bar", "food"], `fee_per_visitor` 2.0, `fee_per_clip` 0.0, `budget` 3000.0, reward {kind "perk", label "A free soft drink, courtesy of Lumo", cost 6.0}
  - Zone `sponsor_wall` is renamed "Coca-Cola Wall". The made-up `fizzo` sponsor is removed.
- Funding rule: sponsor `s` funds destination `z` when `s["zone_id"] == z.id` or `z.kind in s["funds_kinds"]`.
- `option_id` = `f"{zone_id}:{sponsor_id or 'venue'}"`. `REASON_MAX = 120` (in `app/quests/drafting.py`).
- Card tags: "AI pick" for a model-picked go quest, "AI draft" for a model-worded film quest, "Template" otherwise.
- Model call unchanged: local `claude`, haiku, 25 s timeout, never blocks the engine.
- Everything shown stays labelled simulated; fans are fictitious.

## Review Focus

- The model's pick arrives after the chosen place filled or the sponsor's budget shrank: re-check against a fresh menu; refuse or clamp (Task 3: `test_model_pick_respects_sponsor_budget`).
- The reply's `option_id` is not a string, or has spaces around it: non-strings are off-menu, surrounding spaces are stripped (Task 3: `test_model_pick_off_menu_is_refused`).
- The organizer has the edit box open when the pick swaps the destination, then approves with a typed title: the quest keeps the model's destination and the organizer's title (Task 3: `test_approve_with_edits_after_model_pick`).
- A sponsor runs out of budget during the night: its options vanish and the template picks the next one (Task 2: `test_go_menu_drops_exhausted_sponsor`).
- The model picks a valid option but leaves `reason` empty: keep the pick, use the rules reason for that option (Task 3: `test_model_pick_without_reason_gets_rules_reason`).

---

### Task 1: Real-brand sponsors and the funding rule

**Files:**
- Modify: `app/config/festival.json` (sponsors, `sponsor_wall` name)
- Modify: `app/quests/engine.py` (`_sponsor_for`, add `_funds`)
- Modify: `tests/test_engine.py`, `tests/test_crowd.py`, `tests/test_clips.py`, `tests/test_server.py`, `scripts/demo_check.py`, `scripts/timed_pitch.py` (sponsor ids and values)
- Not this task: `app/fake_state.py` (Task 4 owns it)

**Interfaces:**
- Produces: `QuestEngine._funds(self, s: dict, dest_id: str) -> bool` (the Global Constraints rule); `_sponsor_for` uses it and keeps returning the first funding sponsor in config order with at least `MIN_SPONSOR_SLOTS` affordable.

- [ ] **Step 1: Write the failing test** in `tests/test_engine.py`

```python
def test_sponsor_funding_rule():
    e = engine()  # the file's existing factory
    funds = {sid: {z for z in e.world.zones if e._funds(s, z)} for sid, s in e.world.sponsors.items()}
    assert funds["heineken"] == {"bar_nord", "bar_sud"}
    assert funds["cocacola"] == {"sponsor_wall", "food_court"}
    assert funds["lumo"] == {"bar_nord", "bar_sud", "food_court"}
    assert e.world.zones["sponsor_wall"].name == "Coca-Cola Wall"
```

- [ ] **Step 2: Run it and see it fail:** `.venv/Scripts/python.exe -m pytest tests/test_engine.py::test_sponsor_funding_rule -q` → FAIL (`_funds` missing / KeyError "heineken").
- [ ] **Step 3: Change the config and add `_funds`** as in Global Constraints.
- [ ] **Step 4: Update the existing tests and scripts to the new sponsors.** Bar-funded go quests are now Heineken with the same numbers Lumo had (fee 3.0, reward cost 12.0), so those asserts only change ids and names (`"lumo"` → `"heineken"`, `"sponsor:lumo"` → `"sponsor:heineken"`). Fizzo asserts become Coca-Cola (`"fizzo"` → `"cocacola"`, same fee 4.0 / clip fee 6.0). Every `e.world.sponsors["lumo"]["budget"] = 0` that forces venue tiers becomes a helper `no_bar_sponsors(e)` in `tests/test_engine.py` (and its own copy in `tests/test_crowd.py`) that zeroes the budgets of `heineken` and `lumo`. Receipt checks in `test_clips.py`, `test_server.py`, `demo_check.py`, `timed_pitch.py` use `("heineken", "cocacola")`.
- [ ] **Step 5: Run everything:** `.venv/Scripts/python.exe -m pytest -q` → all pass.

### Task 2: The menu, option ids and the template's reason

**Files:**
- Modify: `app/quests/engine.py` (`_dest_option`, new `_go_menu`, `_triggers` go branch, `_draft`)
- Modify: `app/quests/drafting.py` (`REASON_MAX`, `TemplateDrafter.draft`)
- Modify: `app/core/models.py` (`Quest.reason`, `Quest.option_id`, `quest_public`)
- Test: `tests/test_engine.py`

**Interfaces:**
- Consumes: `_funds` (Task 1).
- Produces:
  - `Quest.reason: str = ""`, `Quest.option_id: str | None = None`; `quest_public(q)` adds `"reason"` and `"option_id"`.
  - `QuestEngine._dest_option(self, dest_id, source_id, film_type, proof, funding: str = "auto") -> dict | None`. `funding` is `"auto"` (today's behaviour, used by film quests), `"venue"`, or a sponsor id. The dict keeps today's keys and adds `"option_id": str`, `"sponsor_name": str | None`, `"fee_per_visitor": float`, `"sponsor_budget_left": float | None`.
  - `QuestEngine._go_menu(self, source_id: str, exclude: Quest | None = None) -> list[dict]`: for each destination today's go branch accepts (kind in `GO_KINDS`, has terminals, walk ≤ `max_walk_min`, below `dest_limit`, available or idle bar), one option per funding sponsor (in config order, only if it can afford `MIN_SPONSOR_SLOTS`) and one `"venue"` option when the festival has rewards for that kind. `exclude` is a quest that must not count against capacity or budgets (the draft being revised).
  - `TemplateDrafter.draft(options)` also returns `"option_id"` and `"reason"`. Choice: closest destination by `(walk_min, fill, zone_id)` as today, then that destination's first option (sponsors in config order, then venue). Go-quest reason, exact: `f"Closest place with room: {walk} min, {pct}% full. {funder} pays."` with `funder` the sponsor name or `"The festival"`. Film quests get a short non-empty reason of the builder's wording (≤ `REASON_MAX`).
  - `_draft` picks the option by `out["option_id"]`, falling back to the first option whose `zone_id == out["dest_zone"]`; reward tiers and sponsor come from the chosen option's `"tiers"` and `"sponsor_id"`; sets `reason` (trimmed with `fit(..., REASON_MAX)`) and `option_id`.

- [ ] **Step 1: Write the failing tests** (set fills explicitly with `world.set_base` so the menu is known: `main_front` at 95%, `bar_nord` 20%, `bar_sud` 20%, `food_court` 30%, `sponsor_wall` 10%)

```python
def test_go_menu_lists_every_funding_option():
    ids = {o["option_id"] for o in e._go_menu("main_front")}
    assert {"bar_nord:heineken", "bar_nord:lumo", "bar_nord:venue", "bar_sud:heineken",
            "food_court:cocacola", "food_court:lumo", "food_court:venue", "sponsor_wall:cocacola"} <= ids
    assert not any(i.startswith(("main_back:", "side_deck:", "gate:")) for i in ids)

def test_go_menu_skips_full_destination():   # bar_sud at 90% (above dest_limit 0.85)
    assert not any(o["zone_id"] == "bar_sud" for o in e._go_menu("main_front"))

def test_template_picks_closest_and_first_sponsor_with_reason():
    q = drafted_go_quest(e)   # helper: tick until the go draft for main_front exists
    assert q.option_id == "bar_nord:heineken" and q.sponsor_id == "heineken"
    assert q.reason == "Closest place with room: 3 min, 20% full. Heineken pays."
    assert quest_public(q)["reason"] == q.reason and quest_public(q)["option_id"] == "bar_nord:heineken"

def test_go_menu_drops_exhausted_sponsor():
    e.world.sponsors["heineken"]["budget"] = 0
    assert "bar_nord:heineken" not in {o["option_id"] for o in e._go_menu("main_front")}
    assert drafted_go_quest(e).option_id == "bar_nord:lumo"
```

- [ ] **Step 2: Run them and see them fail:** `.venv/Scripts/python.exe -m pytest tests/test_engine.py -q -k "go_menu or template_picks"` → FAIL.
- [ ] **Step 3: Implement** the Interfaces above. The go branch of `_triggers` calls `draft("go", None, "tap", src, self._go_menu(src), excess, trig)`.
- [ ] **Step 4: Run everything:** `.venv/Scripts/python.exe -m pytest -q` → all pass (film-quest tests unchanged).

### Task 3: The model's pick replaces the template's while still a draft

**Files:**
- Modify: `app/quests/drafting.py` (`PROMPT`/`build_prompt` for go quests)
- Modify: `app/quests/engine.py` (`revise_draft`)
- Test: `tests/test_engine.py`, `tests/test_drafting.py` (create if absent; otherwise the existing drafting test file)

**Interfaces:**
- Consumes: `_go_menu`, option dict keys, `Quest.reason` / `option_id` (Task 2).
- Produces:
  - `build_prompt(options)` for a go quest puts the menu into the situation as `"options"`: one entry per option with `option_id`, `place`, `kind`, `percent_full`, `walk_minutes`, `rewards_cheapest_first` (label and cost in lei), `paid_by` (sponsor name or "the festival"), `sponsor_fee_per_visitor_lei`, `spots_affordable` (= `slot_ceiling`). It asks for two extra keys: `"option_id"` (exactly one of the listed ids, chosen for the situation) and `"reason"` (one sentence, at most 120 characters, only facts from the situation, may name the paying sponsor). "Do not name real artists or brands" becomes "Do not name artists or brands other than the sponsors listed in the situation". `"slots"` is bounded by the chosen option's `spots_affordable`. Film-quest prompts are unchanged and contain no `option_id`.
  - `revise_draft(quest_id, out)`: when `q.kind == "go"` and `"option_id"` is in `out`: a non-string, or an id not in `self._go_menu(q.source_zone, exclude=q)` (after stripping spaces), returns `self._refuse("off_menu")` and changes nothing. A valid id switches `dest_zone`, `sponsor_id`, `fee_per_visitor`, `reward_tiers` (from the option), clamps `tier_index` and `slots` to the option (`slot_ceiling`), sets `option_id`, `reason` (trimmed; if empty, the template-style rules reason for that option) and the copy, `drafted_by = "llm"`. Replies without `option_id` behave as today. Non-draft quests are refused as today (`not_draft`).

- [ ] **Step 1: Write the failing tests**

```python
PICK = {"option_id": "food_court:cocacola", "title": "Food Court, on Coca-Cola",
        "body": "Four minutes away and a third full. Tap your wristband at the Food Court.",
        "reason": "Food Court has the most room and Coca-Cola's fee beats the festival paying.", "slots": 99999, "tier_index": 7}

def test_model_pick_switches_option_while_draft():
    q = drafted_go_quest(e); res = e.revise_draft(q.id, dict(PICK))
    assert res["ok"] and q.dest_zone == "food_court" and q.sponsor_id == "cocacola" and q.fee_per_visitor == 4.0
    assert [t.label for t in q.reward_tiers] == ["A free Coca-Cola"] and q.tier_index == 0
    assert q.option_id == "food_court:cocacola" and q.drafted_by == "llm" and q.reason == PICK["reason"]
    opt = next(o for o in e._go_menu("main_front", exclude=q) if o["option_id"] == "food_court:cocacola")
    assert 1 <= q.slots <= opt["slot_ceiling"]

def test_model_pick_off_menu_is_refused():
    q = drafted_go_quest(e); before = (q.dest_zone, q.sponsor_id, q.title, q.reason)
    for bad in ("main_back:heineken", "nowhere:x", 42, None):
        assert e.revise_draft(q.id, {**PICK, "option_id": bad})["reason"] == "off_menu"
    assert (q.dest_zone, q.sponsor_id, q.title, q.reason) == before
    assert e.revise_draft(q.id, {**PICK, "option_id": " food_court:cocacola "})["ok"]

def test_model_pick_respects_sponsor_budget():   # Coca-Cola can afford exactly 6 visitors (unit 6.5 lei)
    e.world.sponsors["cocacola"]["budget"] = 6 * 6.5
    q = drafted_go_quest(e); assert e.revise_draft(q.id, dict(PICK))["ok"] and q.slots <= 6

def test_model_pick_without_reason_gets_rules_reason():
    q = drafted_go_quest(e); e.revise_draft(q.id, {**PICK, "reason": ""})
    assert q.reason == "Food Court: 4 min, 30% full. Coca-Cola pays."

def test_model_pick_after_approval_changes_nothing():
    q = drafted_go_quest(e); e.approve(q.id)
    assert e.revise_draft(q.id, dict(PICK))["reason"] == "not_draft" and q.dest_zone == "bar_nord"

def test_approve_with_edits_after_model_pick():
    q = drafted_go_quest(e); e.revise_draft(q.id, dict(PICK)); e.approve(q.id, edits={"title": "Typed by the organizer"})
    assert q.status == "active" and q.dest_zone == "food_court" and q.title == "Typed by the organizer"

def test_build_prompt_lists_menu_for_go_quests():   # in the drafting test file
    p = build_prompt(go_options)       # options as _draft passes them for a go quest (menu of 3+ options)
    assert all(o["option_id"] in p for o in go_options["destinations"]) and '"option_id"' in p and '"reason"' in p
    assert "option_id" not in build_prompt(film_options)
```

The rules reason for a picked option (no "Closest" because the model chose it): `f"{name}: {walk} min, {pct}% full. {funder} pays."`.

- [ ] **Step 2: Run them and see them fail:** `.venv/Scripts/python.exe -m pytest -q tests/test_engine.py tests/test_drafting.py -k "model_pick or approve_with_edits or build_prompt"` → FAIL.
- [ ] **Step 3: Implement** `build_prompt` and `revise_draft` per Interfaces.
- [ ] **Step 4: Run everything:** `.venv/Scripts/python.exe -m pytest -q` → all pass.

### Task 4: "AI pick" and the "Why:" line on the organizer's card

**Files:**
- Modify: `app/web/assets/organizer.js` (`draftTag`, `draftCard`), `app/web/assets/organizer.css` (`.why`)
- Modify: `app/ui_state.py` (pass `reason` and `option_id` into each quest view the snapshot sends)
- Modify: `app/fake_state.py` (Fizzo → Coca-Cola / Heineken names and ids; every fake draft gets a `reason` and `option_id`)
- Modify: `docs/CONTRACT.md` (quest fields `reason`, `option_id`; the three tags)
- Test: `tests/test_quest_card.py` (new; Task 1 owns `tests/test_server.py`)

**Interfaces:**
- Consumes: `quest_public(q)["reason"]`, `["option_id"]`, `["drafted_by"]`, `["kind"]` (Task 2).
- Produces: snapshot quest dicts carry `reason: str` and `option_id: str | None`.

- [ ] **Step 1: Write the failing test** (`tests/test_quest_card.py`): the fake backend's snapshot has at least one draft go quest with a non-empty `reason` ≤ 120 characters and an `option_id`, and no sponsor named "Fizzo" anywhere in the snapshot JSON; and with the real backend after one go draft, the snapshot quest has the same `reason` as the engine's quest.
- [ ] **Step 2: Run it and see it fail:** `.venv/Scripts/python.exe -m pytest tests/test_quest_card.py -q` → FAIL.
- [ ] **Step 3: Implement.** `draftTag`: `drafted_by === 'llm' && kind === 'go'` → "AI pick"; `drafted_by === 'llm'` → "AI draft"; else "Template". `draftCard` shows `<div class="why"><b>Why:</b> …</div>` (escaped) right under the title/body in both the full and the short form, only when `reason` is non-empty. `.why`: dim text, 0.84rem, at most 2 lines (`-webkit-line-clamp: 2`), so the buttons stay on the card at 1920×1080.
- [ ] **Step 4: Run everything:** `.venv/Scripts/python.exe -m pytest -q` → all pass.
- [ ] **Step 5: Check it on screen:** run the app with `--fake` on a spare port, open the organizer link at 1920×1080, confirm the "Why:" line shows on draft cards, does not overlap, and the Approve/Edit/Reject buttons stay inside the card. Save a capture to `data/work/organizer_ai_pick_fake.jpg`.

---

## After all tasks (orchestrator)

- Full `pytest -q`; `bash scripts/three_runs.sh` → "failed runs: 0 of 3".
- Live with `--llm` (camera on, organizer at 1920×1080): trigger the main-stage surge, wait for the go draft to turn "AI pick", capture the card with its reason; repeat three times and list the three picks and reasons. Check that each reason names only the chosen sponsor and facts on the menu.
- Update README section 9 (one row) and section 14 if a switch changed; refresh `.claude/session-state.md`.
