# Spike 4: quest drafting with a language model

Run on 11 December 2026. Script: `run.py`. Raw output: `results.json`.

## What was tested

20 situations taken from the real quest engine under random scenario events (crowded main stage, idle bar, a set ending, a small-stage set about to start). Each was sent once to the local `claude` command (model alias `haiku`, resolved to `claude-haiku-5-5`), with tools, plugins and connectors switched off and a clean environment. All data in the prompt is fictitious.

## Result

| Check | Pass bar | Measured | Verdict |
|---|---|---|---|
| Valid quest returned | 20 of 20 | 20 of 20 (all keys, lengths inside limits, a variant per taste, slots and tier in range) | Pass |
| Typical response time | Under 3 seconds | Median 12.8 s, fastest 10.2 s, slowest 20.1 s | Fail |

The timing was taken while three other builds were using the CPU and GPU. Earlier single calls on a quiet machine took 4 to 9 seconds, of which about 1.5 seconds was the model and the rest was the command starting up. Either way it misses the bar.

## Decision

- A draft appears at once with template wording. The model's wording replaces it when it arrives, as long as the organizer has not approved the quest yet.
- Rules choose the destination and the limits. The model writes the copy, the per-taste variants, the starting reward and the number of slots, and the engine clamps all of it.
- Any failure (no network, timeout, bad reply) leaves the template wording in place.
- Autopilot waits for a pending rewrite before approving.

## To get under 3 seconds

Call the model API directly with a key, which removes the command's start-up time. No key was available on the build laptop, and none was taken from the running assistant session.

## Weakness seen

In the first run the prompt named film quests only by their internal type, so some replies told fans to "get there" without saying to film. The prompt now states what the fan has to do. That change was made after this run and has not been re-measured.

## Re-measured, 11 December (current prompt, quiet machine)

The prompt was changed after the first run (it now describes what the fan does for each filming quest), so the test was run again with nothing else using the laptop. `results.json` holds this run.

| Check | Pass bar | Measured | Verdict |
|---|---|---|---|
| Valid replies | 20 of 20 | 20 of 20 usable, 20 strictly valid | Pass |
| Typical response time | Under 3 seconds | Median 12.5 s, fastest 8.2 s, slowest 20.7 s, none under 3 s | Fail |

So the slow first run was not caused by the other builds. With this prompt the local `claude` command takes 8 to 21 seconds per quest. The app's design (template at once, model wording swapped in later) stays.
