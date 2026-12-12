# Personalized quests: where the plan stands, the holes, and a design (draft)

Date: 12 Dec 2026. Status: **proposed by Claude, not yet reviewed by Andrei.** Nothing here is built. Not committed.

## Intent

The pitch centres on an AI that suggests quests from two kinds of data: where everyone is, and what each person usually does. This note checks what the code does today against that claim, lists the holes, proposes one fix per hole, and describes how a personalized quest would work. A task-by-task plan follows once the open decisions at the end are answered.

## How it works today (from the code)

- **Where everyone is.** Zone headcounts come from the camera counter or the simulated crowd. A zone at or above the `crowded` threshold triggers a draft (`app/quests/engine.py:376`). These counts are anonymous.
- **Which quest.** The engine builds a menu of allowed destinations and funders; the template picks at once and the language model may switch the pick (`docs/superpowers/specs/2026-12-12-llm-quest-choice-design.md`).
- **Who gets it.** Fans in the crowded zone, not busy, not cooling down, with a matching taste, **chosen at random** (`rng.sample`, `engine.py:672`).
- **What is personal.** Only the wording: the copy variant for the fan's first matching taste (`engine.py:691`). The reward is the same for everyone on the quest.
- **What is learned.** `reward_pref` counts accepts and ignores per reward kind per fan (`engine.py:748`, `engine.py:278`). It orders the fan's own offer list (`app/ui_state.py:317`) and drives the simulated fans' accept odds (`app/sim/crowd.py:45`). It does not change who is offered a quest.

## Holes and fixes

| # | Hole | Evidence | Fix |
|---|---|---|---|
| 1 | The profile does not decide who gets a quest. The README's step 8 ("what each fan accepted or ignored shapes their next quest") is not true of selection. | `engine.py:672` | Replace the random pick with a ranked pick: score each candidate, offer to the highest. Random stays as the fallback and the tie-break. This is the slot the scorer plugs into. |
| 2 | There is no per-fan location. A phone fan is placed in `main_front` at join and only moves when a quest completes. | `ui_state.py:292`, `engine.py:797` | Split the claim in two. "Where everyone is" = cameras and terminals, anonymous. "Where this fan is" = the fan's last wristband tap or gate scan, plus a "You are at" check-in on the fan screen for the demo. |
| 3 | Phone GPS cannot place a fan in the packed pen, which is exactly where quests are aimed. | `sim/bench/SENSORS.md`: about 71% under-count in the front pen at realistic accuracy | Do not use GPS to pick the audience. Aim a quest at the crowded zone and its neighbours, anchored on last tap. Keep GPS as the second estimate it is today. |
| 4 | No spending history per fan. Payments keep time, terminal and amount; the simulator's `wristband_id` is dropped, and replayed payments share no id with the app's fans. | `app/sensing/payments.py`, `sim/src/sensors.js:97`, `app/sim/replay.py` | For the demo, generate a fictitious history on each fan: spend by stand type (bar, food, merch). For a real festival this needs the wristband linked to an app account (README question 7, Unconfirmed). |
| 5 | No item data, so "what the fan eats" is not available. | Payment rows have no item or category | Use stand type by terminal as the proxy. Say "what kind of stand", not "what they ate". |
| 6 | A new fan has nothing to score: two tastes and a flat `reward_pref`, so every score ties. | `app/core/world.py:93` | One more pick at join ("what would you walk for: a drink, merch, a better spot?"). Show ranked scores on simulated fans, which have history. |
| 7 | An offer the fan never saw counts as an ignore. | `engine.py:275-278` | Count an ignore only if the offer was delivered to the fan's screen (a "seen" flag set when the fan's state is fetched with the offer in it). |
| 8 | One quest per crowded zone, one reward for all. Personalization can choose who, not what. | `engine.py:79` (`_key`), one reward ladder per quest | First slice: rank who, and pick the copy variant. Later: two open options per crowded zone (for example a bar and a merch stand), each fan offered the one with the higher score. A per-fan reward is not proposed: it breaks the budget and sponsor accounting. |
| 9 | Scoring by a hosted model takes time and can fail; `tick()` must never wait on it. | The `revise_draft` pattern already solves this for the language model | Score in the background when a quest is approved, cache per quest, and use the local score until the hosted scores arrive, or for good if they never do. |
| 10 | At 150k people, one hosted call per fan per quest is wasteful. | Estimate: 10,000 candidates per quest | Score profile groups (fans with the same tastes, reward history band and spend band), then apply the group's score to each fan. A few hundred calls per quest instead of 10,000. |
| 11 | Privacy claims change. The current spec says the model "never sees personal data"; the README says counting "identifies nobody". | `2026-12-12-llm-quest-choice-design.md` non-goals, README section 9 | Send the scorer no name and no id, only the profile fields. Stage wording: "counting is anonymous; a profile exists only for fans who join quests, built from what they do in the app." Fictitious data only (Art. 9.5). |

## How a personalized quest would work

1. **Trigger and draft**: unchanged. A zone is crowded; the engine builds the menu; the language model picks the destination, funder and reward and writes a variant per taste. The organizer approves.
2. **Candidates**: fans whose last known zone is the crowded zone (or a neighbour), not busy, not cooling down.
3. **Score**: each candidate's profile plus the quest go to the scorer, which returns a fit score from 0 to 1.
   - Profile fields: tastes, accepts and ignores per reward kind, completed quests, spend by stand type, walk time to the destination.
   - Quest fields: kind, destination type, reward kind and label, walk time, time limit.
4. **Offer**: the highest-scoring fans get the offer first, in batches as today. If too few accept, the reward steps up and the next batch goes out (unchanged).
5. **Learn**: accept, ignore (only if seen) and completion update the profile, so the next score differs.
6. **Shown on screen**: the organizer card lists the top five candidates with their scores and one line on why ("took 3 of 3 drink offers"). The fan screen shows "Picked for you because…".

### The scorer

One interface, two implementations:

- `score(profiles: list[dict], quest: dict) -> list[float]`, one score per profile, each from 0 to 1.
- **Local scorer** (always available): arithmetic on `reward_pref`, taste match and walk time, close to what `accept_probability` in `app/sim/crowd.py` already computes.
- **Jev scorer** (hosted, optional): the same inputs sent to TypeSafe AI's Jev with the question "will this fan accept this quest?", returning a probability. Its call format, speed and rate limits are **Unconfirmed**: they come from search summaries, not from the vendor's documentation, and nobody on the team has confirmed access.
- The hosted server has no `claude` command, so `--llm` does not work there (AGENTS.md). A scorer reached over HTTP would be the only model that runs on the live site.
- The key is set in the server environment by Andrei, never in the repo.

### A number for the stage

The simulated fans have a hidden preference per reward kind (`app/sim/crowd.py:30`), so the simulator can compare "ranked offers" against "random offers" and report the accept rate of each. It must be labelled simulated: the simulated fans accept by our own formula.

## Non-goals

- No per-fan reward or price.
- No phone GPS in audience selection.
- No real personal data, no database for profiles (state stays in memory, as today).
- No change to triggers, limits, budgets or film quests.

## Constraints

- Ranked selection changes seeded outcomes in `tests/test_engine.py` and `scripts/three_runs.sh`; the local scorer must be deterministic, with the seeded random order as tie-break.
- Any new payload field goes into `app/fake_state.py`, `app/ui_state.py` and `docs/CONTRACT.md` together.
- Add Jev to README section 12 (AI tools) if it is used.
- No commits unless Andrei asks.

## Open decisions (these block the task plan)

1. **Does the team have Jev access?** If not, the first slice ships with the local scorer and Jev stays in the pitch as the next step.
2. **First slice.** Proposed: holes 1, 6 and 7 plus the top-five list on the organizer card, with the local scorer. Then Jev behind the same interface.
3. **Is fictitious spend history (hole 4) in the first slice or the second?**
