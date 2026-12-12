# The model chooses the quest (short design)

Date: 12 Dec 2026. Status: approved by Andrei on 12 Dec with real brands for now ("switch them in for real brands right now for our ease of use, we'll change them out later"). Not committed.

## Intent

For the jury. Today the rules choose everything about a quest and the model only writes the wording, which a juror can rightly call "a template would do". After this change the model makes the judgement call, which place to send people to, which sponsor pays and with which reward, and says why in one line on the organizer's card. The fixed rules still keep people safe and the budget intact. On stage the answer to "why is there an LLM?" becomes: "the rules keep people safe and the budget intact; the model makes the judgement call and explains it".

## Approaches (picked: 3)

1. Rules only: safe and testable, but no visible AI (AI use is required by the rules, Art. 5).
2. The model writes the wording only (today): weak on stage.
3. **The model picks from a menu the rules allow, and gives a reason.** Picked by Andrei on 12 Dec.
4. The model runs everything, including when quests start: unsafe, slow, hard to test. Dropped.

## Goals

- First slice: the crowded-area walk quest ("go" quest) only. Film quests stay as they are.
- The engine builds a **menu** each time it drafts: every destination with room within walking distance, crossed with every way of paying for it: each sponsor that funds that kind of place (its reward, fee per visitor, budget left, how many spots it can still afford) and the venue's own rewards. Only options that pass today's checks are on the menu.
- The model gets the situation (crowded area and how full, artist on stage, music tastes in the crowd, each option's fill, walk time, reward, fee and budget left) and returns: which option, number of spots, starting reward, a one-line reason (at most about 120 characters), and the wording as today.
- The engine checks the reply against the menu. Anything not on the menu, or a broken reply, is ignored and the template's choice stays. Spots and reward are clamped as today.
- The template quest still appears at once; the model's pick replaces destination, sponsor, reward and wording when it arrives, only while the quest is still a draft (today `revise_draft` never changes the destination; that changes).
- The card shows "AI pick" and a "Why:" line. A template quest also gets a rules-written reason (for example "Closest place with room"), so every card has one.
- Sponsors: **Heineken** funds the two bars, **Coca-Cola** takes the sponsor wall (replacing the made-up Fizzo Soda), **Lumo Mobile** (made up) stays as a non-brand option for bars and food. Each has a different reward, fee and budget so the choice is visible.

## Non-goals

- The model does not decide when a quest starts, does not set any limit, and never sees personal data.
- No organizer instruction box ("push Lumo tonight"); offered as a later step.
- No change to film quests, payments or GPS replay.

## Anti-goals (a failure even if it works)

- A slow or failed model call visible on stage.
- The model sending people to a full or filling place, past a sponsor's budget, or offering a reward or sponsor that is not on the menu.
- A reason that states something not in the situation.

## Constraints

- Local `claude` command with the current model (haiku), measured 8 to 21 s per call; never blocks the engine.
- Fans are fictitious (Art. 9.5). AI-made text is marked (Art. 9.2): the existing "AI draft" tag becomes "AI pick".
- **Art. 9.1 forbids names or brands of third parties without permission.** Andrei chose Heineken and Coca-Cola for now after the rule was pointed out, to be swapped out later. The names are in `app/config/festival.json`, `app/fake_state.py`, two scripts, four test files and the docs; README section 1 item 7 lists them and carries the reminder to swap them before the event. The drafting prompt's "do not name real brands" changes to "name only the sponsors on the menu".
- Heineken's reward is redeemed at the bar, where ID is checked as for any beer (my call: the fans have no age in the data).

## Done means

- Tests: the menu holds only allowed options; an off-menu or broken reply keeps the template; budgets, capacity and slot ceilings still hold after a model pick; a pick arriving after approval changes nothing; the template reason is present.
- `pytest` passes; `scripts/three_runs.sh` 27 of 27 three times (template path).
- Live with `--llm`: own 1920x1080 capture of a crowded-area quest card showing the model's pick and reason; the picks from three runs listed (they may differ).

## Left to the builder

- Exact fees, budgets and reward costs for the three sponsors; the reason text for template quests; where on the card the "Why:" line sits (it must not push the buttons off the card at 1920x1080).
