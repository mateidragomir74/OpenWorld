# Festival Quests (working title)

Team doc for HACKSTAGE 2026 (12–13 December, Bucharest). Challenge: Live & Festivals.
Last updated: 11 December 2026.

**Read this first.** Code was written before the event start, on 11 December, and is in this repo with its real commit dates: test scripts under `spikes/` and a working prototype under `app/`, `scripts/` and `tests/`. The official rules (Art. 5.2) say code written before the event for our challenge cannot be used in the project, and the jury gets read access to the submitted repo (Art. 5.5). The tag `pre-event` marks the last commit before Saturday 10:00. Whether Saturday's build reuses this code or rewrites it is the team's call to make with that rule in view; section 10 has the question to put to the organizers.

How the code is organised and what each part must do: [docs/CONTRACT.md](docs/CONTRACT.md). How to run it: section 14.

Labels used below:

- **Decided**: chosen in the team's discussion so far.
- **Proposed**: suggested, not yet confirmed by anyone.
- **Unconfirmed**: a fact we could not verify. Do not state it as fact on stage.

---

## 1. Open decisions

These need an answer before Saturday.



2. **Demo scope.** Section 7 proposes one path shown live and moves the rest to the pitch. Nobody has confirmed it, but the prototype in `app/` was built to that proposal, so changing the scope means changing the prototype. 25% of the score is whether things work live.
3. **Which filming quest is shown live.** Proposed: the dispersal angle, because the heatmap moves and a clip arrives in the same moment.
4. **Is the room-camera demo worth the risk?** It needs the organizer's permission (section 10).
5. **Project name.**
6. **Is this the repo we submit?** Jurors get read access to the submitted repo and would see these notes, including section 11. Recommended: keep this as the planning repo and create the submission repo on Saturday at 10:00.
7. **Real brands in the demo config (added 12 Dec).** Heineken and Coca-Cola are sponsors for ease of use while building: in `app/config/festival.json`, `app/fake_state.py` (`FAKE_SPONSORS`, "Two cans of Coca-Cola"), `scripts/demo_check.py`, `scripts/timed_pitch.py`, the tests (`test_engine.py`, `test_crowd.py`, `test_clips.py`, `test_server.py`), section 9 of this document and the design and plan in `docs/superpowers/`. `grep -ril "heineken\|coca"` finds them all. Art. 9.1 bars names or brands of third parties without permission: swap them for made-up names (or get permission) before anything is shown at the event.

---

## 2. The pitch

**Decided.** An AI-powered quest system for festival organizers:

- senses where people are from cameras, payments and app GPS
- disperses big crowds to quieter zones: an empty bar, an attraction, a smaller stage
- learns each fan's taste, so every quest is one they actually want to do
- every quest brings a reward: a perk, a surprise, something from a sponsor
- filming quests turn fans into creators, and artists get the best UGC the next morning

Organizers just approve and relax, while the festival gains a crowd that explores, enjoys and spends more.

Reference festival: Beach, Please!

**Proposed** one-liner candidates:

- "Reverse surge pricing for crowds."
- "Every queue is a sponsor slot nobody sold."

---

## 3. What the hackathon scores

Source: [official rules](https://hackstage.ai/rules), Art. 5 and 6.

| Criterion | Weight | What is judged |
|---|---|---|
| Impact | 30% | How much it grows audience, engagement or views, or improves service for artists, talents and clients |
| Functionality | 25% | How well the prototype works, shown in the live demo |
| Originality | 20% | Novelty of the idea and the approach |
| Applicability | 15% | How realistically it could be used in the industry |
| Presentation | 10% | Clarity of pitch and demo |

- Each juror scores 1 to 4 per criterion. Ties are broken by Impact, then Functionality.
- **The first gate is not the jury.** During the build, an evaluation team walks the room and picks at most 11 teams for the stage, using the same criteria. Teams not picked are not judged.
- Stage format: 4 minutes of live presentation, then up to 3 minutes of questions.
- Jury of note: the CEO of Beach, Please!, the Beach, Please! web developer, the Global Records CEO and head of marketing, a music producer, three people from Bible Chat (two co-founders and the chief creative officer), the Genezio CEO, and a Google executive. The site lists 14 names and the rules say the jury has 12 members. Full list on [hackstage.ai](https://hackstage.ai/).

### Fixed times

| What | When |
|---|---|
| Build starts | Saturday 12 Dec, 10:00 |
| Submission deadline (link to prototype, repo, presentation or demo video) | Sunday 13 Dec, 10:00 |
| Teams for the stage announced | Sunday 10:00 to 11:00 |
| Live demos | Sunday from 11:00 |

### Rules that bind us

- **No pre-built product** (Art. 5.2). Idea, sketches and research are allowed. Open-source libraries are allowed within their licences.
- **Disclosure** (Art. 5.2). The project description must list libraries, open-source components, datasets and AI tools, and which parts were AI-generated or AI-assisted. Section 12 is the running list.
- **AI use is required.**
- **Third-party material** (Art. 9.1). No music, images, names or brands of artists or third parties without permission. The exception is material the organizer indicates for the event, including content on official channels of Global Records artists, for the event only.
- **AI-made content must be marked as such** (Art. 9.2).
- **No personal data of real people in AI tools** (Art. 9.5). Tests use fictitious data.
- **Venue network** (Art. 5.8). Only participants' laptops may connect without the organizer's consent. Phones cannot be assumed to be on it.
- **The jackpot.** The site lists "Automated content for artists: UGC-style videos, made automatically for TikTok and Instagram" as a jackpot. The rules define no prize or scoring for it. What it is worth is unknown.

---

## 4. What we know about Beach, Please!

Two jurors run this festival. Anything wrong here will be noticed.

### Sourced

- Purchases at the festival are made only with a rechargeable wristband. Top-up is online, with a 3% fee. Source: [account.beach-please.ro](https://account.beach-please.ro/).
- The official app has the lineup, favourites, a personal schedule, notifications for favourited artists, a map, a timetable and a wallet page. No quests, rewards or loyalty features were found. Source: [App Store listing](https://apps.apple.com/us/app/-/id6517347898).

### Organizer figures (repeat them as "reported")

- 2025: over 500,000 visits in total and over 100,000 a day. 2026: "over 600,000 in 5 days" (headline only).
- Listed capacity is 99,000 ([Yourope](https://yourope.org/member/beach-please/)), which sits below the reported daily figure. Quote both if asked.
- Area about 21 hectares. 2025 infrastructure: 800 security staff, 100 surveillance cameras, 4 medical stations. Source: [Wikipedia](https://en.wikipedia.org/wiki/Beach,_Please!_Festival); the underlying citation was not opened.

### Unconfirmed

- Who the cashless provider is.
- Whether purchase data is available per terminal.
- Whether a wristband is linked to an app account.
- Whether the organizer stores fans' favourites on its servers. The surge prediction idea depends on this.
- Whether any crowd counting is already done on the cameras.

**How to say it on stage:** "the festival already has cameras, wristband payments and an app; we assume each payment terminal can be mapped to a zone, and we simulate that data here."

---

## 5. How the system works

### Sensing

| Signal | What it tells us | In the demo |
|---|---|---|
| Cameras | Where people are, per zone | Real counting of head-sized blobs per zone (our own code), run locally on the laptop's processor |
| Wristband taps at terminals | Which bars and stands are idle | Simulated |
| App location and favourites | Who is where, and what they like | Fictitious fan profiles |

A terminal sits at a fixed spot, so mapping terminal to zone is a one-time table. A falling tap rate at a bar means spare capacity. Taps measure spending, not headcount, so they complement the cameras and do not replace them.

### Quest lifecycle

**Decided** (walked through and agreed).

1. **Trigger.** A zone is crowded and somewhere nearby has spare room.
2. **Draft.** The AI picks the destination, reward, number of slots, time limit and audience: fans in the crowded zone, a short walk away, whose taste fits.
3. **Approve.** The organizer taps yes, or autopilot does it within the night's budget.
4. **Offer.** A first batch of fans receives it. Accepting reserves a slot with a countdown.
5. **Adjust.** If too few accept, the reward steps up or the offer widens. When the slots fill, it closes. We call this reverse surge pricing.
6. **Complete.** The fan taps their wristband at the destination and the reward is applied. For filming quests, the upload completes it.
7. **End.** Unclaimed slots are released at the timer. The quest also stops if the crowded zone has cleared or the destination is filling.
8. **Learn.** What each fan accepted or ignored shapes their next quest.

### Guardrails

- A fan has one active quest at a time, with a cooldown.
- Slots never exceed what the destination can hold.
- No quest points toward a zone that is filling.

### Who pays for rewards

**Decided.**

- **Sponsor supplies the reward.** "First 200 at the stand get a free can." The sponsor also pays the organizer a fee per verified visitor. Sponsors move from buying a spot on the map to buying counted visitors.
- **Sponsor funds someone else's reward.** "A free drink at Bar Nord, courtesy of the brand." The bar gets a sale and the brand gets the credit.
- **The bar funds it.** A discounted drink at an idle bar beats no sale.

There is no sourced figure for how many people follow a nudge or how much spend rises. Every number we show is simulated and must be labelled so.

### What we found on originality

Quest and scavenger-hunt features exist ([Coachella Quests](https://eventmarketer.com/article/coachella-quests-gamified-scavenger-hunts), [Appmiral](https://appmiral.com/features/gamification)). We found none that reacts to live crowd density or adjusts rewards until a zone clears. The closest thing is theme-park patents describing rewards in less crowded areas ([US10970725](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10970725)). Say "we found none", not "none exists".

---

## 6. Filming quests

### The four chosen quests

**Decided:** these four quests. **Proposed:** when each fires, who gets it and which reward fits.

| Quest | Fires when | Who gets it | Reward that fits |
|---|---|---|---|
| Drop your clip | A set ends | Fans who were in that zone | A chance at the big screen and an artist tag |
| Film the festival, not the stage | A quiet zone or sponsor wall is idle | Fans nearby whose taste fits | The sponsor's product |
| Dispersal angle | The front is packed and a side or back spot is empty | Fans in the packed zone | A drink at the quiet bar beside that spot |
| First-set crew | A small-stage set starts soon with a low expected crowd | About 30 fans who like similar artists | The front-rail spot, plus meeting the artist |

Three of these are ordinary location quests whose proof is an uploaded clip. Only "drop your clip" is a new mechanic: no travel, no slot limit, a submission window.

### Rewards

Raised in discussion: the finished edit alone may not motivate most fans. **Proposed:** the edit is a bonus on top of a real reward. Reward options, all proposed:

- the same perks as other quests (drink, merch, skip the line)
- the clip shown on the main stage screens between sets, with the fan's name
- a feature on the artist's official account, with the fan tagged
- access: a filming spot normal tickets do not reach, or a meet and greet for the best clip of the day
- a small guaranteed reward plus a judged prize for the best clip
- creator levels over the festival days that unlock better quests

**Proposed:** the system learns which kind of reward each fan responds to, not only which music they like.

### Auto-edit

**Decided** to include. **Proposed:** it applies to every uploaded clip and does the following:

- picks the strongest few seconds (steady picture, crowd energy, the drop)
- replaces distorted phone audio with clean sound
- cuts on the beat
- adds a caption (artist, song, festival day, a short hook) and an "AI-edited" tag
- outputs a vertical video

Outputs: the fan gets their clip back ready to post, and the artist gets finished edits in the morning pack.

**Caveat on clean sound.** A live set does not always match the released track, and a music producer is on the jury. The defensible version matches fan clips against the stage's own sound-desk recording. In the demo, a studio track stands in for that recording. Say so if asked.

### Morning pack for the artist

Clips sorted by song, ranked for steadiness, sound and crowd energy, with the ten best and a few finished edits. Before uploading, the fan ticks "The festival may post my clip" (the upload is refused without it). That does not cover other people visible in the clip, so the rights question is reduced, not closed. This screen is our link to the jackpot theme.

### Social pack (`/social`, organizer token)

The social team writes its filming quests and edit templates in `app/config/social.json` (10 templates to start). A clip that a fan uploads with the box ticked, that passes the quality score and that is filed under a timetable set comes out once per template, every edit tagged "AI-edited". The fan gets one of them back straight away ("Your clip made the selection."); the others render in the background.

`/social` shows the templates ranked, and on each clip the two edits to post: "Best so far" (the template with the best average so far) and "Testing it" (the one with the fewest results, so new formats get tried). The team ticks "Posted" and types the views after 24 hours; the ranking learns from them (a Bayesian average of the edit's virality note and log views). "Download today's pack" gives a zip with the originals, every edit, a `manifest.csv` with the proposed post text and a README. "Leave out" keeps a clip out of the pack (for example a close-up of someone who was not asked).

- **Views in the demo are simulated.** "Simulate 24h" makes up views from a hidden favourite template so the recommendation can be seen to move. They carry a SIM badge, the page shows "Views on this page are simulated.", the manifest marks them `SIM`, and "Clear simulated views" removes them.
- **Virality note.** The note is a local estimate (clip score times the loudness of the first 2 s), labelled "Local estimate". OpusClip is off: no fan clip is sent to it unless `opusclip.send` in `social.json` is `"all"` and an `OPUSCLIP_API_KEY` is set (Art. 9.5; only a person flips that). The OpusClip scorer itself is not built yet: it waits for a paid key.
- **What is kept.** Toggles, typed views and template averages survive a restart (`social_state.json` next to `clips.json`); the clip records themselves do not (known limit).

---

## 7. Demo scope

**Proposed.** Not confirmed.

### Shown live, as one path

1. A map of zones with a live camera count and simulated wristband taps. One zone is crowded and one bar is idle.
2. The AI drafts quests and the organizer approves.
3. Phones that joined by QR code receive different quests, by taste.
4. A fan accepts and completes. The simulated crowd on the map responds, and a before and after counter updates.
5. One filming quest: a clip is uploaded, the auto-edit comes back, and it appears in the artist's morning pack.
6. A sponsor receipt: visitors delivered, fee per visitor, total (simulated).

### Pitch only (one sentence each on stage, not built)

- **Surge prediction.** The app holds each fan's favourited artists and the timetable, so the system knows where the crowd will be in 20 minutes and sends quests before the headliner ends.
- **Clips on the stage screens.** Between sets, the main screens show the best fan clips of the last hour with the fan's name. This also reaches fans who never open the app.
- **Creator levels.** Good clips raise a fan's level over the festival days, and higher levels unlock better quests.
- **Safety mode.** Past a density threshold, quests stop pulling people toward that zone and security is alerted.
- **Spreading people over time.** Rewards for arriving early flatten the entry queue, and "stay 20 minutes" quests stagger the exit.
- **Squad quests.** Friends will not split up, so one accepts and the whole group gets the quest.
- **Discovery quests.** "You like X, Y starts on the small stage in 10 minutes, first 100 get merch." Fills small stages for emerging artists.
- **Budget autopilot.** The organizer sets a nightly reward budget and limits; the AI spends it and reports the return.

### Parked

- **The called moment.** The artist says "phones up" for one 20-second drop; the clips are synced by their audio into one cut from many angles.
- **Trend seeding.** A song has a dance or transition, the quest is to do it at a named spot, and the clips are stitched into one compilation.
- **Secret sets.** Completing a chain of quests reveals the location of a surprise performance.
- **Festival recap card.** A shareable summary of the quests a fan completed, for reach after the event.

### Room-camera idea

**Proposed.** Point a camera at the hackathon room, count the audience live, and issue a real quest so the jury watches a real crowd move. Stock footage is the fallback.

---

## 8. Tonight

Goal: remove the unknowns that could sink Saturday. Output: numbers and decisions written into section 9, and the test code in `spikes/`.

**Status, 11 December:** all five spikes were run and a working prototype of the section 7 path was built in `app/`. Results are in section 9; each spike folder has a `NOTES.md` with the detail.

### Setup (not project code, safe to do now)

- A working GPU environment. The build laptop has an RTX 4050 with 6 GB of memory, Python 3.14.6, ffmpeg 9.0 and Node 24.
- Model weights downloaded.
- Stock footage downloaded (candidates below, not yet watched).
- A test track we hold the rights to.
- A hosting option chosen and accounts created.
- API keys for the language model.
- One iPhone and one Android phone to hand.

**Decided:** spike code goes in `spikes/` in this repo, one folder per spike. Media files, model weights, virtual environments and keys stay out of git; `.gitignore` covers them.

### Spikes, in order of risk

**0. Environment gate.** Does PyTorch see the GPU on Python 3.14? If not, pin an older Python in a virtual environment. Everything else waits on this. *Outcome: we went straight to Python 3.12 in a virtual environment; 3.14 was not tested.*

**1. Crowd counting.** Two different situations, tested separately:

- *Room scale* (a webcam, 5 to 40 people): a person detector with zones drawn on the frame.
- *Dense aerial* (stock festival clips): a person detector against a density-estimation model. Detectors undercount dense crowds, so the question is whether zones still rank correctly.

Record: model, frame size, updates per second, memory used, error against a manual count, licence.

**2. Audio match and auto-edit.**

- Find where a noisy phone clip sits inside a clean track.
- One clip in, one 15-second vertical edit out, with clean sound, cuts on beats, a caption and the tag.
- Phone footage quirks to check: rotation, HEVC, variable frame rate, iPhone HDR.

**3. Phones over a public address.** Jurors' phones will be on mobile data, so the fan page needs a public HTTPS address. Check live updates through it and the time to upload a 15-second clip.

**4. Quest drafting, if time allows.** Does the language model return a valid quest for fictitious fan profiles, fast enough for a live demo?

Everything else (quest logic, the tap simulator, the crowd simulation, the dashboard) is plain logic with no unknowns. The plan was to write it on Saturday; it was written on 11 December as well, and is in `app/` with tests in `tests/`.

### Stock footage

Used by the prototype (Pexels licence): video 35386384, a daytime beach stage concert, is the camera feed. It was chosen because the crowd area stays in the same part of the picture. Its stage roof carries readable event text (an anniversary banner); check that this is acceptable before showing it to the jury. The stand-in fan clips come from Pexels videos 35340079, 12695733, 34059094, 19679435, 857173 and 8087044 with our own generated tracks mixed in as crowd-noise audio. Rejected: 17222825 (large drink and equipment brand logos), 41274289 (a street rally, not a festival), 18897331 at night (counting failed).

### Other candidates (Pexels, not all watched)

- [High angle shot of a music festival](https://www.pexels.com/video/high-angle-shot-of-a-music-festival-8087044/)
- [Aerial view of outdoor concert in city park](https://www.pexels.com/video/aerial-view-of-outdoor-concert-in-city-park-34004639/)
- [Aerial view of crowd at outdoor event](https://www.pexels.com/video/aerial-view-of-crowd-at-outdoor-event-41274289/)
- [Drone footage of people at the concert](https://www.pexels.com/video/a-drone-footage-of-people-at-the-concert-3941288/)
- [Night view of a crowd at a festival](https://www.pexels.com/video/a-night-view-of-a-crowd-of-people-at-a-festival-18897331/)

The Pexels licence does not allow showing identifiable people in a bad light or implying endorsement by a brand in shot.

---

## 9. Test plan

Pass bars below are proposed starting points; change them if a spike shows they are wrong.

"Scripted" means a test that runs on the laptop with no people involved. "Browser" means two browser windows side by side, one as organizer and one as a fan at phone size. "Phones" means real people with real devices.

### Tonight's spikes

| Spike | Check | Pass bar | Evidence to keep | Result |
|---|---|---|---|---|
| 0. Environment | PyTorch reports the GPU; a detector runs on one 1080p frame | Runs without a memory error | Console output | **Pass.** PyTorch 2.11 sees the RTX 4050 on Python 3.12. Python 3.14 was not tested |
| 1a. Room counting | Count against a manual count on 10 sampled frames | Within 2 people or 15%; busiest zone correct in 9 of 10; at least 5 updates a second | Frames with counts drawn on | **Pass, with limits.** 30 of 30 counts within the bar, busiest area right in 10 of 10, 18.7 updates a second live. One stock clip with 8 people, not our room. The "manual" count was made by the AI builder looking at the frames, not by a person |
| 1b. Dense counting | Zone ranking against a manual judgement on 10 frames | Ranking correct in 8 of 10; at least 1 update a second. Absolute error recorded, not gated | Frames with zone readings | **Mixed.** Daytime beach concert clip: 10 of 10, at 2 to 3 updates a second, but only after the "back" area was redrawn on those same frames, so it is tuned to this clip. Night clip: **fail** (2 of 10). The detector finds about 110 to 130 people where the picture shows several hundred, so it ranks areas and is not a headcount. Judged by the AI builder's eye, not a person's. Fixed-camera stock clips (11 Dec): seated stand 10 of 10; street crossing **fail** (exact order in 1 of 8 frames), because the far crowd there is 8 to 15 pixels tall and the detector found 0 of 45 people in that part. **Rendered festival crowd with exact known counts (11 Dec, `spikes/5-synthetic-crowd/NOTES.md`): fail.** 80 s at 4K from a fixed camera, front pen going from 224 to 560 people and back to 420. The detector found 18% of the people in the pen when it was calm and 4% when it was packed, so the reading went down as the pen filled (about 40 detections at 224 people, about 23 at 558). Fuller area ranked correctly in 47% of samples, 0% while packed; the reading never reached the crowded line. In a packed pen only the outer rows are detected |
| 1c. Stability | Reading on a static scene over 30 seconds | No flicker between adjacent levels after smoothing | Plot of reading over time | **Pass**, on stand-ins. Room clip: 0 reversals after smoothing, 16 before. Dense scene: one frame of the demo clip held still for 30 s with camera noise added; the raw reading crossed the "crowded" line 14 times and the smoothed reading 0 times. Real fixed-camera stock footage (11 Dec, `spikes/1-counting/NOTES.md`, last section): no free clip of a daylight festival crowd from a fixed raised camera of 30 s or more was found. The two closest were tested as they are: a seated stand, nearly fixed, 16 s, about 40 people: at most 1 crossing of a tight line after smoothing; a street crossing time-lapse, fixed, 20 s: the crowd itself changes, so its 7 to 8 crossings are not flicker. Rendered fixed-camera festival crowd with exact known counts (`spikes/5-synthetic-crowd/`): the smoothed reading did not cross the line in the 30 s packed phase, but only because it sat far below it, so this is not a pass. Our own camera at the venue: **not run** |
| 2a. Audio match, synthetic | 20 cuts at known offsets with added noise | 20 of 20 within 50 ms | Table of offsets | **Fail** on random cuts: 18, 16 and 15 of 20 at mild, loud and very loud noise. Most misses land on the other repeat of the chorus. Cuts from parts that do not repeat: 20, 19 and 18 of 20 |
| 2b. Audio match, real | 10 phone clips of a speaker in a noisy room, iPhone and Android | 8 of 10 within 2 video frames | Table, plus one overlaid clip | **Simulated only:** 9 of 10 within 67 ms on computer-made "phone" audio, including rotated, HEVC and variable-frame-rate files. Real phones: **not run**, but ready: the phone test below records whether each phone clip is matched to the track that was playing. **Through real air, laptop only: pass.** Tracks played from the laptop speakers and recorded by its own microphone in a quiet room (`spikes/2-audio-edit/spike_2b_acoustic.py`): 10 of 10 matched to the right track, all within 5 ms of the true position, half with crowd noise mixed in at the speaker. That is a real speaker, room and microphone, but not a phone and not a loud venue. A live set against a studio track: **not run** |
| 2c. Auto-edit | One clip in, one edit out | 1080×1920, 15 seconds, cuts within 50 ms of a beat, renders in under 30 seconds, plays on both phones | The output file | **Pass except phones.** 1080×1920, 15.0 s, cuts within 17 ms of a beat, 6 to 14 s to render. In the running app, upload to finished edit took 10 s for one clip and up to 38 s for the last of five uploaded together. Edits are 8 to 18 MB, heavy for mobile data. Playing on real phones: **not run** |
| 3. Phones | 5 phones on mobile data | Join by QR in under 10 seconds; a pushed quest appears within 2 seconds; a 15-second clip uploads in under 20 seconds; still connected after a screen lock | Screen recording | **Simulated only.** Five simulated phones on the build laptop, through a public Cloudflare address: join 1.8 s at worst, pushed quest in 0.7 s, 5 of 5 reconnected as the same fan. A 7.7 MB clip uploaded in 0.8 s on home broadband, which says nothing about mobile data. Real phones: **not run**, but ready: `scripts\phone_test.ps1` starts the app with a public address and the app then measures join time, push delay, upload time, reconnect after a screen lock and edit playback on every phone that joins, and prints pass or fail per row (section 14). Tried so far with one simulated iPhone in a headless browser only |
| 4. Quest drafting | 20 fictitious profiles | 20 of 20 valid; typical response under 3 seconds | Saved outputs | **Valid: pass** (20 of 20). **Speed: fail** (typical 12.5 s, 8 to 21 s, re-measured with the current prompt and nothing else running; none under 3 s). The app therefore shows a template quest at once and swaps in the model's wording when it arrives |

### Saturday's features

Results below are for the prototype built on 11 December. "Tests" means the automated tests in `tests/` (199 tests on 12 December, all passing; run them with `pytest -q`). "Walk-through" means `scripts/demo_check.py`, which drives the running app through the section 7 path with the camera and the language model on. `scripts/three_runs.sh` starts the app and runs it three times in a row: 27 of 27 steps passed each time, on two separate executions of the script.

| Feature | Check | Pass bar | How | Result, 11 December |
|---|---|---|---|---|
| Zone counting on the map | Replay a clip; compare the map with the frame | Crowded zone turns red within 3 seconds | Scripted, then by eye | **Pass for a simulated surge; not measured for the camera.** With the simulated crowd, the zone is flagged crowded in the same update as the surge (0.01 s, `scripts/timing_check.py`, 3 runs from a calm scene). With the camera, the two areas drive two map zones and the front shows as crowded (walk-through and on screen), but the delay from a change in the picture to the map was not measured; the smoothing looks at the last 7 readings at 2 to 3 a second, so expect 1 to 3 s. The first picture appears 5 to 32 s after start while the model loads |
| Idle bar detection | Feed simulated taps with one bar going quiet | Bar flagged idle within 10 seconds, no false flags in a steady feed | Scripted | **Fail against the 10-second bar.** From a busy bar, the idle flag took 17 to 21 real seconds at demo speed (`scripts/timing_check.py`, 3 runs). No false flags in a steady feed, and a quiet bar is flagged within 10 simulated minutes (tests). In the normal demo start Bar Nord is already idle, so nothing waits on this |
| Quest rules | 1,000 simulated runs with random fans | Zero rule violations (list below) | Scripted | **Pass.** 1,000 seeded runs, zero violations; the test was checked by removing a guard and watching it fail. The "AI-edited" tag has its own test: it is found in the first, middle and last frame of rendered edits, and the same check fails on a video without it |
| Quest drafting | Fictitious profiles and zone states | Valid quest every time; a template is used if the model fails | Scripted | **Pass.** Bad or missing model replies fall back to the template; the engine clamps whatever the model returns (tests). Live, the model rewrote a draft before approval in every walk-through run |
| The model chooses the walk quest (12 Dec) | Crowded area with several places and sponsors to choose from | The model picks only from what the rules allow; every limit still holds; the card says why | Scripted, then live with the model | **Pass in tests; checked live.** For a crowded area the engine lists every allowed place and who could pay (Heineken at the bars, Coca-Cola at its wall and the food court, the made-up Lumo Mobile, or the festival). The rules' pick shows at once with a reason ("Closest place with room: 3 min, 12% full. Heineken pays."). The model's pick replaces it while it is still a draft, tagged "AI pick" with its own reason; a pick that is not on the list is ignored. Six live runs: the first, before a prompt fix, had the festival pay and called that avoiding a sponsor fee (it read the fee as a cost). After the fix, 1 of 5 runs chose Bar Nord with Heineken and 4 the Coca-Cola Wall (emptiest, highest fee). The reasons used the numbers on screen, but one was cut off (fixed by asking for a shorter reason) and one was worded as if Coca-Cola earned the fee. Those runs were made before the model was told how crowded the stage is and how many people need to move (added afterwards). Re-run with that added: 3 of 3 picks chose Bar Nord with Heineken, the option with the most spots (182, with about 720 to 840 people over the line), which is also the rules' choice, each with its own reason ("Bar Nord: 3 min walk, 12% full, most spots (182), Heineken pays and festival earns 3 lei each."). The pick arrived 12 to 23 s after the rules' quest appeared, so wait for the "AI pick" tag before approving on stage: approving earlier keeps the rules' quest. The map route moves with the pick. Brands: see section 1, item 7 |
| Organizer flow | Approve, reject, edit a drafted quest | Each action reflected on the fan side within 2 seconds | Browser | **Pass in tests and in a browser.** Approve, reject, and edit before approving (title, message, number of spots, starting reward; the server clamps spots and length). The edited title reaches every phone (tests and walk-through). A pushed quest reached five simulated phones in 0.7 s. Typed text survives the screen's live updates (checked by hand with the camera and model on). The editor sends only the fields the organizer changed, so wording the model delivers while the editor is open is not undone (tests). Not checked: the refusal message shown in the card |
| Fan flow | Join, receive, accept, complete, see reward | Works at phone size with no reload | Browser, then phones | **Pass in a browser at phone size** (375×812): join, offer, accept, simulated tap, reward screen, no reload. Real phones: **not run** |
| Crowd simulation | Accept a quest; watch source and destination | Source density falls, destination never exceeds capacity, total people unchanged | Scripted | **Pass** (tests: source falls, destination stays under capacity, total unchanged). The headline tile now compares the crowded zone with and without the quest moves at the same instant, so the camera clip's own swing cancels out. After two approved quests (one walk, one film) it read 4.6 to 6.0 points lower with quests than without in the three walk-through runs (for example 92.4% without, 86.8% with, 226 people moved out). The moved people are simulated; the count they are subtracted from is the camera's |
| Clip upload and location check | Upload inside and outside the window and zone | Accepted inside, refused outside | Scripted, then phones | **Pass with a caveat.** Wrong zone, future timestamp, non-video, oversize and fake video files are refused (tests). A phone's position is whatever the app says it is: there is no GPS check. Real phones: **not run** |
| Auto-edit | As spike 2c, on clips filmed at the venue | Same pass bar | Scripted | **Pass on stand-in clips** (see 2c). Clips filmed at the venue: **not run** |
| Morning pack | 10 uploaded clips | Sorted by song, ranked, top clips and edits shown | Browser | **Pass on stand-in clips.** The 10 stand-in files, uploaded repeatedly (about 25 uploads across three tracks, as reported by the builder), were grouped under the right artist and ranked (tests and screenshots). The ranking score is simple (steady, sharp, sound, motion) and nobody has compared it with a person's taste |
| Sponsor receipt | Complete 5 sponsor quests | Visitor count and totals match the completions | Scripted | **Pass** (test compares the receipt with the engine's ledger). Every figure is simulated and labelled so |
| Full run | The 4-minute demo, start to finish | 3 clean runs in a row without touching code | Phones, timed | **Scripted: pass.** Three runs in a row with no code changes between them, 27 of 27 steps each, in 59, 47 and 45 seconds (a script does the tapping, so this says the path works, not that the pitch fits in 4 minutes). **Timed rehearsal with simulated people: pass.** A scripted presenter speaks a 454-word draft narration at 140 words a minute while three simulated fans act as slowly as the phone pass bars allow (10 s to join, 4 s to read and tap, 15 s to film, 20 s to upload). Three rehearsals in a row took 194.7, 194.6 and 194.9 s of the 240 allowed, with at most 0.2 s spent waiting for the app; the path still fits down to about 114 words a minute (`bash scripts/timed_pitch.sh`). The scene has to be on screen 14 to 29 s before the first word. The narration is a draft written to be timed, not the team's wording. With real people on stage and real phones: **not run** |

### Simulated payments and app GPS (12 Dec)

The crowd simulator in `sim/` now also produces wristband payments at the two bars and GPS positions from visitors' phones, with the exact truth beside them (`sim/tools/headless.mjs`; 11 simulated minutes in about 10 s). Scenario lengths are set per phase (calm, surge, hold, ...) and can be changed from the command line; pass bars live in benchmark files (`sim/bench/benchmarks/organizer.json` for what the organizer screen needs, `strict.json` tighter), set before the first scoring run. `python sim/bench/sensors.py matrix` scores 14 runs against both files (`sim/bench/SENSORS.md`). Every sensor figure (app share, phone accuracy, service time, amounts) is an assumption, not festival data. The app can replay the simulated evening into the organizer screen (`--sensors app/config/sensors.json`): bar idle flags then come from the simulated payments and each area shows a second, GPS-based estimate, all labelled simulated.

| Check | Pass bar (organizer file) | Result, 12 December |
|---|---|---|
| Idle bar from payments | Flagged within 90 s of the queue emptying; no idle flag while people queue | **Pass on the 11-minute evening:** flagged 33 s after the queue emptied (rule: 45 s without a sale), no false flags in the three runs with normal service (standard evening, a 10-minute packed hold, another random seed). **Fails when service is slow** (20 to 70 s per person instead of 6 to 14 gave 155 s of false idle flags): in payments a slow bar looks like an empty one. A rate rule instead of the 45 s gap is 99 s late. With the strict bars (within 45 s, 15 s grace) the flag is in time but stays on 3 s too long when a bar reopens (617 to 619 s), because it clears only at the first sale, 18 s after the queue forms. In the app at demo speed Bar Nord showed idle inside the expected window (468 to 619 simulated seconds) and cleared at the first sale after reopening (own capture: cleared at 621 s, sale at 619 s) |
| Headcount per area from app GPS | Fuller area named right 8 times in 10; front within 25% while packed; crowded flag within 30 s, no flicker | **Fail** at the assumed phone accuracy (5 m in the open, 15 m in a packed crowd): the front pen was read about 70% low, the fuller area named right 19% of the time, crowded never flagged. Fewer or more phones (10% or 50% app share instead of 30%), a shorter window or spreading each fix over its error circle did not help. With 3 m accuracy everywhere it passes 6 of 7; with 0.5 m, 7 of 7 (a control for the scoring; with the strict bars it passes every GPS bar and misses only the payments one above). The pen is 16 by 13 m and a typical fix is about 11 m off, so most phones in it are placed outside it. With the two estimators tried (each fix counted where it lands, or spread over its error circle) GPS follows big areas (the back area within 12 to 19%) and site totals, not a front pen; the camera stays the source for the front. An estimator that unmixes the blurred counts was not tried |

Run length and bar file change verdicts without any code change: the 45-second camera timeline has 3 to 5 sales per bar and no idle spell, so it cannot judge payments at all. Long runs also exposed three bar-queue faults in the simulator (a bar could stop serving for up to 5 minutes while people waited); they are fixed and tested, and older captures are reproduced with `--set initial.legacyRules=1` (`sim/README.md`).

### Quest rules to turn into tests

- Accepted slots never exceed the destination's capacity.
- A fan never holds two active quests, and the cooldown is respected.
- No quest targets a zone that is at its limit or filling.
- A reward never exceeds its budget, and stops rising once slots are full.
- Slots are released when the timer runs out.
- Nothing reaches a fan without approval unless autopilot is on.
- Completion needs proof from the destination: a tap at a terminal in that zone, or a clip uploaded from that zone inside the window.
- Every edited video carries the "AI-edited" tag.

**Counting does not follow a surge.** On footage where the true count is known, the person detector sees fewer people as a pen gets denser, because bodies hide each other. One scale factor per area therefore works only at the density it was set at (which is how the beach clip is used in the demo). A camera feed that has to notice a zone filling up needs a different measure for dense areas; none is in the app. A study of four hand-made measures (`spikes/6-dense-measure/NOTES.md`, 11 Dec) found that counting head-sized blobs follows the rendered surge (crowded line reached 1.3 s after the truth, no flicker while packed, error about 5%, calibrated on four counted frames) but does not see the dispersal clearly (the estimate fell 529 to 474 where the truth fell 560 to 420), ran at about 1 update a second, and on the real beach clip also marked sunlit sand, bunting and truss as crowd. **Since 11 Dec evening the app counts with head blobs** (`app/sensing/dense.py`, method `headblob` in `app/config/camera.json`; since 12 Dec the YOLO detector is removed from the app and is only the benchmark's baseline, `sim/bench/detector_baseline.py`). On the simulator benchmark at 4K and at the app's live rate (about 1.7 updates a second, smoothing over 3 readings; `sim/bench/live_rate.py`) it passes all three bars in clear weather (error in the packed phase 2.9%, crowded line reached 0.8 s early) and overcast (5.9%, 0.8 s late); in haze and rain it is unreliable (47% and 177% error when calibrated on slightly different frames), in fog it reads nothing. At night (4K) it ranks the zones right 98% of the time with 13 to 20% error while packed, but the crowded flag comes 8.5 s late and flickers; dusk nearly passes (5% error, 1.8 s, 2 flickers). Full tables: `sim/bench/RESULTS.md`. Run live in the app on the simulator's 4K videos (`sim/bench/LIVE_APP.md`, about 1 update a second) the numbers are less good: zone ranking right 95 to 100%, front error while packed 4 to 15%, but the crowded flag comes 1 to 6 s after the truth and usually crosses the line once while packed; only one of eight loops (overcast) passes all three bars. Counting the far, dense front pen at full 4K and the big back area at 1920 px (`headblob.area_max_side`) triples the update rate (about 3 a second) and brings the crowded flag to 0.5 to 2.2 s after the truth in clear, overcast and dusk, with no flicker once it is up; night stays about 4 s late. Not switched on in the app's configs (the beach clip has no truth to check it on). On the demo beach clip there is no truth, so its two anchors are a demo setting, and because the camera zooms while the areas stay fixed the back area reading climbs from about 36% to 79% over each 12 s loop. Real events use a trained density-map counter for this (section 13 sources to be added); the plan is to train one on footage from the real-time simulator in `sim/`, where every frame has exact counts. The rendered footage is computer-generated and simpler than real people, so the size of the effect on a real crowd is not known; the direction matches the real clips, where about 110 to 130 are found among several hundred.

**Rows that need people and devices.** Three things are still open because one laptop cannot do them: five real phones on mobile data (spike 3 and the phone part of 2b; about ten minutes with the phone test in section 14), our own camera over the real crowd at the venue, and the pitch with the team on stage. Stand-ins run on 11 December for each: the phone test with one simulated phone, a speaker-to-microphone audio test, fixed-camera stock clips plus a rendered crowd with known counts, and a timed rehearsal with simulated people.

Added while building: the last 5 slots of a quest are held for real phones (simulated fans cannot take them).

A quest stays open for 15 simulated minutes. At the demo speed of `--speed 10` that is 90 real seconds: a phone that joined 40 seconds after approval could still accept, one that joined 95 seconds after could not (the quest had expired). Approve quests after the jurors have joined, or run at a lower speed.

Known gaps in the prototype: two approved quests move the crowded area by about 5 to 6 points, which is honest but modest on screen; in `--fake` mode the "without quests" number is the fill at approval, not a same-instant comparison; the refusal message in the edit card was never seen on screen; the idle-bar flag takes about 20 seconds; right after a reset the camera-driven zones show their configured starting values for a moment (the back area reads 64%) until the next camera reading replaces them; clip records are not reloaded after a server restart; the fan page's swipe gesture and playback on iPhone Safari are untested; the camera clip jumps visibly when it loops.

### What the build laptop cannot verify

| Unknown | Fallback |
|---|---|
| Real phones, especially camera upload on iPhone | Test on the team's phones as early as possible |
| Mobile signal inside the venue | Team phones pre-joined as the crowd; a recorded backup video |
| A room-sized audience on camera | Stock footage |
| The stage screen or projector | Ask for a tech check; keep the layout readable at low resolution |
| The language model being reachable | Template quests |
| A live render finishing in time | A pre-rendered edit |

A backup video of the full demo is recorded before the submission deadline.

### Privacy

- Fan profiles are fictitious. Jurors join as anonymous sessions.
- Counting and clip ranking run locally. No footage of real people is sent to a hosted model.
- We film ourselves, not other participants, unless the organizer agrees.
- Counting is anonymous: it produces numbers per zone and identifies nobody.

---

## 10. Questions for the organizers and mentors

1. What is the jackpot worth, and how is it judged?
2. Will Beach, Please! footage, branding or data be provided? If not, may we name the festival in the pitch?
3. Which Global Records songs and materials may we use in the demo?
4. May we point a camera at the room and count people in it?
5. May phones join the venue network, or should we plan on mobile data only?
6. Who is the cashless provider, and is purchase data available per terminal?
7. Is a wristband linked to an app account?
8. Are fans' favourites stored on the festival's servers?
9. May code from pre-event research stay in the submitted repo, and may any of it be reused?
10. Where is Addendum no. 1 to the rules? The rules say it modifies them and that it is published on the site and emailed to registered teams. We could not find it on the site as a separate document. Check the team's email.

---

## 11. Questions the jury is likely to ask

| Question | Short answer |
|---|---|
| Don't you just move the crush somewhere else? | Slots are capped at what the destination holds, and no quest points to a filling zone |
| Who pays for all the rewards? | Sponsors pay per visitor; idle bars fund their own discounts |
| Most people ignore notifications | Rewards rise until enough accept; quests can also go on the stage screens |
| Is this surveillance? | It counts people per zone and identifies nobody; it runs on site |
| How accurate is the counting? | We give the measured error from section 9, and it only needs to rank zones correctly |
| Can fans fake a filming quest? | The clip must come from the zone inside the window, and its audio must match the set |
| Artists dislike phones in the air | Quests ask for short clips and unusual angles, not whole songs |
| Live sets don't match the studio track | Correct; production matching uses the sound-desk recording |
| How does this plug into Beach, Please!? | Cameras, wristband terminals and the app already exist; we state which data access we assume |

---

## 12. Disclosure log (required by Art. 5.2)

Keep this current. It is copied into the project description at submission.

| Item | Type | Licence or terms | Used for |
|---|---|---|---|
| Claude Code | AI tool | Own subscription | Research, this document, and the code in `spikes/`, `app/`, `scripts/` and `tests/` (AI-written, directed by the team). The running app also calls the local `claude` command to word quests |
| PyTorch 2.11, Ultralytics YOLO | Library and model weights | BSD-3-Clause; AGPL-3.0 | Not in the app since 12 Dec. Earlier people detector, kept only as the benchmark's comparison (`sim/bench/detector_baseline.py`) and in the dated `spikes/` |
| OpenCV, NumPy, SciPy, librosa, soundfile, Pillow | Libraries | Open source (Apache-2.0, BSD, ISC) | Video frames, audio matching, beat detection, captions |
| lwcc (DM-Count weights) | Library and model weights | Licence not verified | Tried once in spike 1 on the night clip. Not used by the app |
| httpx, pytest | Libraries | BSD / MIT | Tests and the walk-through script |
| FastAPI, Uvicorn, websockets, qrcode | Libraries | MIT / BSD | Web server, live updates, join code |
| ffmpeg | Tool | LGPL/GPL build | Reading and rendering video |
| cloudflared | Tool | Apache-2.0 | Temporary public address for phones |
| Pexels stock video | Footage | Pexels licence | Stand-in camera feed and stand-in fan clips (sources listed in the spike notes) |
| Generated music tracks | Audio | Made by our own script | Stand-in for the artist's track |

Licence notes found so far:

- Ultralytics YOLO is AGPL-3.0 ([repo](https://github.com/Ultralytics/Ultralytics)). It was removed from the app on 12 Dec (head blobs count better on the simulator and need no licence), so the app has no AGPL dependency; only the benchmark's comparison baseline uses it.
- Licences of crowd-density model weights and their training datasets are not yet verified.

---

## 13. Sources

- Hackathon: [hackstage.ai](https://hackstage.ai/), [official rules](https://hackstage.ai/rules)
- Festival payments: [account.beach-please.ro](https://account.beach-please.ro/)
- Festival app: [App Store listing](https://apps.apple.com/us/app/-/id6517347898)
- Festival scale: [Wikipedia](https://en.wikipedia.org/wiki/Beach,_Please!_Festival), [Yourope](https://yourope.org/member/beach-please/)
- Prior art: [Coachella Quests](https://eventmarketer.com/article/coachella-quests-gamified-scavenger-hunts), [Appmiral gamification](https://appmiral.com/features/gamification), [US10970725](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10970725)
- Stock footage licences: [Pexels](https://www.pexels.com/license/), [Pixabay](https://pixabay.com/service/faq/)

---

## 14. How to run it

Needs Windows, Python 3.12, ffmpeg on the PATH, and the `claude` command if you want the model to word the quests. Footage, tracks and model weights are not in git; `spikes/1-counting/NOTES.md` and `spikes/2-audio-edit/NOTES.md` say where they came from and how to regenerate them into `data/`.

Set up once:

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt
```

Run the tests (about 80 seconds):

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Start the app:

```powershell
.venv\Scripts\python.exe -m app.server --port 8765 --speed 10 --llm
```

At this speed a quest is open to phones for 90 seconds after approval. It prints two links: the organizer screen (keep it private, it carries a token) and the fan link that the QR code points to. Useful switches: `--site default` (the small synthetic festival; without it the app starts on the real Beach, Please! 2026 ground, `--site beachplease`; same as env `SITE`; `--fake` and `--sensors` use the default site), `--sensors app/config/sensors.json` (replays simulated wristband payments and app GPS from the crowd simulator into the organizer screen, labelled simulated; section 9), `--no-camera` (simulated crowd only), `--fake` (canned data for working on the screens), `--public-url <address>` (what the QR code should point to). Leave out `--llm` to use template wording only. The organizer screen has a "Demo controls" drawer for the staged events (surge at the main stage, a bar going idle, a set ending) and links to the artist pack and sponsor receipts.

Or let one script start the app and walk the path three times, timed (results in `data/work/three_runs.txt`):

```powershell
bash scripts/three_runs.sh
```

Check the whole path against an app you started yourself:

```powershell
.venv\Scripts\python.exe scripts\demo_check.py <organizer token> <join token> data\fan\fan01_pexels-35340079_nova_k_demo_mild_plain.mp4
```

**The phone test (needs 5 phones, at least one iPhone and one Android, about ten minutes).** One script starts the public address and the app in measuring mode, prints the steps to follow, and prints a pass or fail report when you press Ctrl+C:

```powershell
powershell -File scripts\phone_test.ps1
```

It records only the device family (iPhone, Android or other) and timings: no names, addresses or browser details. Results go to `data/phone_test/`; print the report again with `.venv\Scripts\python.exe scripts\phone_report.py`. Copy the result into the spike 3, 2b and fan flow rows of section 9.

The speaker-to-microphone audio test (unmute the laptop first; it plays the demo tracks out loud for about three minutes):

```powershell
.venv\Scripts\python.exe spikes\2-audio-edit\spike_2b_acoustic.py
```

To start the pieces by hand instead, give the laptop a public address and restart the app with it:

```powershell
tools\cloudflared.exe tunnel --no-autoupdate --url http://127.0.0.1:8765
```

`tools/` is not in git: download `cloudflared` for Windows from Cloudflare's releases page into it first. Use the `https://….trycloudflare.com` address it prints as `--public-url`. The address changes every time, and anyone with the fan link can join, so stop the tunnel when you are done.
