# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Festival organizers running crowd safety and bar revenue during a live festival night. The surface that matters most right now is the organizer dashboard shown to a hackathon jury on a projector (confirmed by Andrei, 12 Dec 2026): read from a few metres away, a few big things must be obvious at a glance.

## Product Purpose
Festival Quests sees where a festival is crowded (camera head count, wristband beacons, bar payments) and moves people on purpose: it proposes small quests (go to a quiet bar, film from another spot), the organizer approves them, whole groups of friends get the offer on their phones and walk. Success: a crowded area thins and idle bars sell.

## Positioning
The crowd is steered with rewards people choose to accept, decided from measured density, not with barriers or announcements.

## Operating Context
The organizer dashboard (`app/web/organizer.html`) is one screen: what the computer measures, a map of the ground with how full each area is, and the quests waiting for approval or running. In the demo a 3D simulator plays the festival and feeds the camera picture, beacons and payments (docs/FEED.md). The first thing the screen must make obvious is where it is crowded now (confirmed by Andrei).

## Capabilities and Constraints
- Pages are plain HTML, CSS and JS with no build step; three.js is vendored under `sim/vendor/`.
- Any number that does not come from the camera or a real phone action is marked as simulated on screen.
- Area labels show the fill percentage large and the people count small next to it.
- The site shown is the Beach, Please! 2026 ground (main-stage field and the NIBIRU Arena section).

## Brand Commitments
Open decision: how closely the dashboard follows the real Beach, Please! festival look. Andrei asked for three mockup versions to choose from: inspired by the festival with our own look, a neutral product where the festival is only the current site, and as close as possible to the festival's own look.

## Evidence on Hand
Real: live organizer page and its screenshots in `.claude/proof/`, simulator renders in `sim/evidence/`, the ground plan picture `sim/assets/bp_ground.png`. Not available: official Beach, Please! logo or brand assets, real festival footage on the server, real revenue figures (revenue on screen is simulated).

## Product Principles
1. Show the measurement before the decision: what the computer sees, then what it proposes.
2. The crowded place is always the loudest thing on screen.
3. The organizer approves; the system never moves people silently unless autopilot is on.
4. Never present simulated numbers as real.
