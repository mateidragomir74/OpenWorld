# Where each fan is: phone location signals in the simulation (plan, draft)

Date: 12 Dec 2026. Status: **proposed by Claude, not yet approved by Andrei. Nothing here is built.** The open questions at the end block the task-by-task plan.

## Intent

Quests are offered to "the fans standing in the crowded zone". Today the program does not know which fans those are: a fan's zone is a bookkeeping field that is set at join and changes only when a quest completes (`app/core/world.py:92`, `app/ui_state.py:292`, `app/quests/engine.py:798`).

The product direction (Andrei, 12 Dec): a **native phone app**, not a web page, that knows the fan's zone without the fan doing anything, using:

- **Bluetooth beacons**: small transmitters mounted in each zone; the phone hears them and works out its own zone.
- **Zone events (geofences)**: the phone's operating system wakes the app when the phone crosses a large circle on the map.
- **GPS** as a fallback while the app is open.

Before any of that is built for real, the simulation should produce these signals with realistic flaws (Andrei: "accurate real world factors like not all phones doing that and stuff, be thorough"), so we can measure how many fans a quest can actually reach and how often it reaches the wrong ones.

## What the code does today

- **3D crowd simulator** (`sim/src/sensors.js`): people with true positions in metres. It already simulates app GPS: an app-install share (30%), a location-permission share (70%), a report every 15 s, error that grows with crowd density (5 m open, 15 m dense), 2% far outliers, and phones dropping out. `sim/tools/headless.mjs` writes `gps.csv` (what the server would receive) and `gps_truth.csv` (for scoring only).
- **Benchmark** (`sim/bench/sensors.py`, results in `sim/bench/SENSORS.md`): scores the app's own estimators against exact truth, with pass marks fixed before the first run.
- **App** (`app/core/world.py`, `app/quests/engine.py`): each fan has one `zone_id`, used both as "where the fan is" and "where we think the fan is". Offers go to a random sample of that zone's fans (`engine.py:651`).
- **The two worlds do not share people.** Simulator phones (`D-…`) and app fans (`s00001`, `p0001`) have different ids. The replay (`app/sim/replay.py`) passes payments and a GPS headcount across, never individuals.

## Finding: GPS cannot place a fan in a pen or at a bar

From the existing `evening` run (`data/sim/evening/gps_truth.csv`, 11,768 fixes), each fix checked against the zone the person really stood in:

| Person really in | Zone size | GPS places them in that zone | Median error |
|---|---|---|---|
| Front pen | 16 x 13 m | 31% | 9.7 m |
| Back area | 32 x 20 m | 67% | 5.5 m |
| Bar 1 | 9 x 4 m | 20% | 5.6 m |
| Bar 2 | 7 x 5 m | 16% | 6.2 m |

GPS works for zones much larger than its error ("on site", "in the main arena"). It does not work for a pen or a bar at this scale. This agrees with `SENSORS.md` (front-pen headcount about 71% low) and with the draft personalized-quests spec ("no phone GPS in audience selection"). It is the reason for beacons.

Caveat: the default simulator site is small (about 108 x 67 m). Real main-stage areas are larger, so GPS does better there. See open question 2.

## Goals

1. The simulator produces beacon and zone-event signals per phone, with the flaws listed below, next to the GPS it already produces.
2. A per-fan location tracker turns those signals into "last known zone, how old, from which source".
3. A benchmark reports, against exact truth: how many people in a crowded zone we can reach, how many offers land on the wrong people, and how stale the position is.
4. Every flaw is a named setting with a low, base and high value, swept in the benchmark matrix.
5. Later slice: the app's quest engine offers by last known zone instead of the bookkeeping zone.

## Non-goals

- No native app is written. This is simulation and server-side logic only.
- No real beacons or other hardware.
- No real personal data. Every phone and fan is fictitious.
- No change to how zones are counted (cameras, payments) or to quest triggers.
- No change to existing simulator runs: with the new signals switched off, crowd hashes, `gps.csv` and `payments.csv` stay bit-identical (the sensors already use their own random streams for this reason).

## What would make this a failure even if it runs

- Flattering numbers: a base case that assumes everyone has the app, allows everything and never loses signal.
- Measured-looking numbers that are really guesses. Every setting below is an **assumption** unless a source is given, and the report must say so.
- The tracker being scored on the same information it was given (the tracker never sees a phone's true profile or true zone).

## Approach

Three ways to generate the signals were considered:

- **A. In the 3D crowd simulator.** Beacons have coordinates; signal strength comes from distance and the bodies in between; results are scored against exact truth. Physically grounded. Does not change who gets quests in the app.
- **B. On the app's fans.** Each fan gets a phone profile and a separate "last known zone". Offers use it, so quests visibly miss people. No geometry, so error rates must be assumed.
- **C. Both, A first.** A measures error and delay; B uses A's measured figures as its settings.

**This plan assumes C (Claude's recommendation, not yet chosen by Andrei: open question 1).** Phase A is sections 1 to 5 below, Phase B is section 6.

## Real-world factors

Each becomes a setting under `sensors.app`, `sensors.beacons`, `sensors.geofence` or `sensors.uplink` in a scenario file, overridable with `--set` like the existing ones. Values are low / base / high.

### Who has a working phone

| Setting | Low / base / high | Basis |
|---|---|---|
| App installed | 30 / 60 / 85% | Simulator uses 30% today. Industry blogs claim 80 to 87% of festival-goers install the official app; unverified. See open question 3 |
| iPhone share (rest Android) | 20 / 30 / 45% | Assumption for a Romanian audience; no source found |
| Location: always allowed | 20 / 35 / 50% | Reports that background opt-in is "often under 50%" |
| Location: only while the app is open | about 35% | Foursquare 2020: 65% chose "while using" in its apps |
| Location: denied | remainder | |
| Location set to approximate (not precise) | 5 / 15 / 30% of those allowed | Assumption; the option exists on both systems |
| Bluetooth switched on | 60 / 80 / 95% | No data found |
| Push notifications allowed | 45 / 55 / 67% | 2025 vendor benchmarks: iPhone 44 to 56%, Android 50 to 67% |
| Android battery saver kills the app | 10 / 25 / 40% of Android phones | Known problem on several makers; no figure found |
| Phone dead by the end of the night | 5 / 10 / 20%, rising through the run | No data found |
| App open on screen at a given moment | 3 / 8 / 20% of the time, higher right after a set ends | Assumption |

Shares are decided per person id with the existing stable hash, so a larger share keeps the same phones and adds more (as `app_share` does today). App users are **not** a random sample: a setting skews installation by taste group (base: no skew; high: one taste group twice as likely).

### Beacons (the phone hears a transmitter)

| Setting | Low / base / high | Basis |
|---|---|---|
| Beacons per zone | 1 / 2 / 4 | Design choice, see open question 5 |
| Mounting height | 2.5 / 4 / 6 m | Higher clears more heads |
| Broadcast interval | 1 s / 300 ms / 100 ms | Typical beacon settings |
| Loss from the carrier's own body and pocket | 0 / 10 / 20 dB, redrawn as the person turns | Measured: about 20 dB swing with a pocketed phone at 1 m |
| Loss from the crowd in between | grows with people per m2 along the path, less for a higher beacon | Assumption; no per-person crowd figure found |
| Random fading | 4 / 6 / 8 dB | Typical for 2.4 GHz outdoors; assumption |
| Detection delay, app open | about 1 s | |
| Detection delay, iPhone in background | 2 / 10 / 30 s to enter, 30 / 45 / 90 s to exit | Developer reports of about 20 s; exit figure is an assumption |
| iPhone wake limit | one wake per 3 to 5 min when events come back to back | Apple engineer, developer forum |
| Detection delay, Android in background **with** a permanent notification | 10 / 30 / 60 s | Assumption |
| Detection delay, Android in background **without** it | 5 / 15 / 30 min | Reports that background scans are throttled to about 30 min |

The phone decides its zone from the strongest beacon, smoothed over several scans, and must hold a new zone for a set time before it reports a change. This stops flapping where two zones' beacons overlap; the hold time is a setting (5 / 15 / 30 s).

### Zone events (operating-system geofences)

| Setting | Low / base / high | Basis |
|---|---|---|
| Minimum useful circle radius | 100 m | Android guide recommends at least 100 m |
| Event lag in background | 20 s / 2 min / 6 min | Android docs: "every couple of minutes"; up to 6 min after standing still |
| Circles per app | 20 on iPhone, 100 on Android | Apple and Android limits |
| Missed crossings | 0 / 5 / 15% | Assumption |

On the default site (108 x 67 m) a 100 m circle covers the whole ground, so geofences can only say "on site / off site" there. They can separate broad areas only on the larger Beach, Please! ground.

### Getting the report to the server

| Setting | Low / base / high | Basis |
|---|---|---|
| Normal upload delay | 0.2 / 1 / 3 s | Assumption |
| Congested periods | none / 2 min after each set ends / whole peak hour | Operators report dense-crowd congestion at festivals; no delay figures found |
| Delay while congested | 10 / 60 / 300 s | Assumption |
| Reports lost for good | 0 / 5 / 20% while congested | Assumption |
| Phone clock wrong | 0 / 1 / 5 s | Assumption |

The app queues reports and sends them late with their original time, so the server receives some out of order. Both the time the phone made the report and the time the server got it are recorded.

### GPS (already built, unchanged)

Kept as it is in `sensors.js`. Only phones with location allowed and the app open, or "always" allowed, produce fixes; that link to the new phone profile is the one change.

## The design

### 1. Phone profiles (simulator)

Each visitor gets a fixed profile from the settings above: has the app or not, iPhone or Android, location permission level, precise or approximate, Bluetooth on, push allowed, battery-saver victim, and a time of battery death (if any). A per-step state adds whether the app is open. Written to `phones.csv` for scoring only.

### 2. Beacon and zone-event signals (simulator)

- Beacons are listed per site in the scenario: id, zone, position, height, power, interval.
- For each phone that can hear (app installed, Bluetooth on, alive, not killed), at each scan the simulator computes the received strength from each beacon and applies the detection delay for that phone's system and app state.
- The phone-side rule (strongest beacon, smoothing, hold time) produces enter and leave events.
- Geofence circles are listed per site; crossings produce events after the lag.
- Every event then goes through the upload model.

Output files, next to the existing ones:

| File | Contents | Seen by the tracker? |
|---|---|---|
| `zone_events.csv` | time made, time received, device, source (beacon, geofence, gps), zone, enter or leave | Yes: this is what the server would receive |
| `phones.csv` | device, true profile | No, scoring only |
| `presence_truth.csv` | per second, per device: true zone | No, scoring only |

### 3. Location tracker (Python, `app/sensing/presence.py`)

Keeps, per device: last known zone, when it was last confirmed, and the source. Rules:

- A newer report replaces an older one by the time the phone made it, not the time it arrived.
- Sources rank beacon above GPS above geofence when they disagree within a short window.
- A position older than a limit (setting, base 120 s) counts as unknown.
- It answers two questions: "which devices do we believe are in zone Z right now" and "how old is each belief".

It follows the pattern of `GpsZoneEstimator` and `BarActivity`: plain Python, no clock of its own, deterministic.

### 4. Benchmark (`sim/bench/`, results in `sim/bench/PRESENCE.md`)

Measures, each against exact truth, each reported for GPS only, geofence only, beacons only, and all combined:

| Measure | Meaning |
|---|---|
| Reach | Of the people truly in the crowded zone, the share the tracker lists there **and** who can be notified (push allowed, or app open) |
| Precision | Of the people the tracker lists in the zone, the share truly there |
| Staleness | Age of the position when an offer would go out (median and worst 10%) |
| Change lag | Time from a person entering a zone to the tracker knowing |
| Flapping | Zone changes reported per person per minute while standing still |

Pass marks are written into `sim/bench/benchmarks/*.json` **before** the first scored run, as the existing benches do. Proposed marks are in open question 6.

The matrix sweeps each factor low, base, high around the base case, plus a pessimistic case (everything low) and an optimistic case (everything high), so the report shows which factors matter most.

### 5. Does the reach clear the zone? (simulator)

The 3D crowd already has quests (`crowd.quest` in `sim/src/crowd.js`: offered people decide by appeal, taste and walk distance; 10% of yeses never show). A new option offers only to people the tracker believes are in the zone and who can be notified. The run then reports whether the zone drops back under its limit, compared with today's "offer to anyone truly in the zone".

This is the number that matters for the pitch: with realistic phones, how many offers does it take to move enough people.

### 6. Phase B: the app's quest engine uses last known zone

Only after Phase A has numbers.

- Each fan gets a phone profile and three new fields: last known zone, when, and source. The existing `zone_id` stays as the true zone.
- Simulated fans' last known zone lags and errs at the rates Phase A measured (read from a settings file produced by the benchmark, not typed in by hand).
- `_offers` picks fans by last known zone, skipping positions that are too old. Completion still checks the true zone.
- A fan without push only sees an offer when the app is open.
- Phone fans (people who scan the QR code in the demo) keep working as today.

What this touches: seeded outcomes in `tests/test_engine.py` and `scripts/three_runs.sh`; the organizer payload (`app/ui_state.py`, `app/fake_state.py`, `docs/CONTRACT.md` together); the draft personalized-quests spec, whose holes 2 and 3 this replaces.

## Order of work (each slice ends with a table or capture to review)

1. Phone profiles, plus beacons for the front pen only. Deliverable: the GPS table above with a beacon column beside it.
2. Beacons for all zones, the iPhone and Android background rules, and the upload model.
3. Geofences.
4. Tracker and benchmark matrix, `PRESENCE.md`.
5. Quests in the 3D crowd offered by tracked position.
6. Phase B in the app.

## Constraints

- Existing runs stay bit-identical with the new signals off (`node sim/tools/site_baseline.mjs --check`, crowd hashes, `tests/test_headless.py`).
- New random draws use their own streams, never the crowd's.
- No network calls; nothing leaves the machine.
- The hosted site has no `data/` folder, so anything that needs a run folder must degrade as the replay does today.
- Timing: the hackathon submission is Sunday 13 Dec 10:00. Slices 1 to 4 are simulator and bench only and cannot break the demo. Slice 6 changes demo behaviour. See open question 8.

## Related, not in this plan

- A "set ended" trigger that sends different taste groups to different idle bars (Andrei's idea, 12 Dec). It uses the timetable and payments, which already exist, and would benefit from this plan's last known zone. It needs its own short design.
- Scoring fans with Jev (draft personalized-quests spec).
- Wristband options (passive RFID, coin-cell Bluetooth). Researched on 12 Dec and set aside in favour of the phone app.

## Open questions for Andrei

Each one changes what gets built. My recommendation is given where I have one.

1. **Where are the signals generated?** In the 3D crowd simulator, on the app's fans, or both with the simulator first. *Recommended: both, simulator first.* The plan above assumes this.
2. **Which ground is the headline result on?** The default small site (pen 16 x 13 m) or the Beach, Please! ground at real scale. GPS and geofences look much worse on the small site. *Recommended: run both, quote Beach, Please!.*
3. **Is the app also the ticket or the cashless wallet?** If fans need it to get in or to pay, nearly everyone has it and the base install share should be about 85%. If it is optional, 30 to 60%. This is the factor with the largest effect on reach.
4. **May the Android app show a permanent notification during the festival** ("Festival Quests is active")? With it, Android phones notice a zone change in under a minute; without it, in 5 to 30 minutes.
5. **How many beacons per zone, and how high?** *Recommended: sweep 1, 2 and 4 per zone at 4 m, and report the smallest number that passes.*
6. **Pass marks.** *Proposed: precision at least 85%; median staleness at most 60 s; change lag at most 90 s for 80% of phones; flapping under 0.2 changes per minute standing still.* For reach I have no principled mark: it is capped by how many people have a usable phone. Proposed: report reach, and judge slice 5 instead (does the zone clear).
7. **Is a wristband payment also a location source?** A tap at a bar places the fan exactly. It needs the wristband linked to the app account, which the README lists as unconfirmed. *Recommended: leave out until the link is confirmed.*
8. **Does Phase B (the app's offers change) go in before Sunday's demo?** *Recommended: no. Slices 1 to 5 give the numbers for the pitch without touching the demo.*
9. **What is stored about a fan's position?** *Recommended: zone, time and source only; never coordinates or raw beacon readings.* This wording would go on the consent screen and in the pitch.
10. **Is taste skew in who installs the app worth modelling now?** *Recommended: keep the setting, leave it off in the base case.*

## Sources for the factor values

- Android geofencing guide (radius, background lag): https://developer.android.com/training/location/geofencing
- Android location best practices (lag up to 6 min): https://docs.mapp.com/docs/location-management-best-practices-android
- Apple region monitoring and iBeacon: https://developer.apple.com/Library/ios/documentation/UserExperience/Conceptual/LocationAwarenessPG/RegionMonitoring/RegionMonitoring.html
- Apple developer forum, wake limit after beacon region events: https://developer.apple.com/forums/thread/815618
- Android background Bluetooth guide: https://developer.android.com/develop/connectivity/bluetooth/ble/background
- Android background scan throttling (developer report): https://proandroiddev.com/android-restrictions-you-may-encounter-during-development-process-c39ede513813
- Bluetooth signal strength and body orientation, measured: https://arxiv.org/pdf/2006.06822
- Human bodies blocking Bluetooth links: https://pmc.ncbi.nlm.nih.gov/articles/PMC7085643
- Location opt-in rates (Foursquare, 2020): https://foursquare.com/resources/blog/uncategorized/ios-14-heres-how-the-new-privacy-permissions-could-impact-apps/
- Push opt-in benchmarks 2025: https://www.pushwoosh.com/blog/increase-push-notifications-opt-in/
- Push benchmarks 2026: https://www.airship.com/mobile-app-push-notification-benchmarks-for-2026/
- Festival app install claims (unverified): https://www.ticketfairy.com/blog/festival-mobile-app-development-engaging-attendees-on-their-phones
- Mobile network performance at Glastonbury 2025: https://www.gsma.com/get-involved/gsma-membership/gsma_resources/uk-mobile-operators-throw-spectrum-and-sites-at-glastonbury-2025-chasing-5g-performance-leadership/
