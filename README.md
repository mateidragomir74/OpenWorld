# OpenWorld · Festival Quests

The front pen at Stage A is filling up. BAR 12 is a short walk away, and its tills are quiet. With OpenWorld, the organizer can offer fans in the pen a reward for making that walk. Fans decide whether to go. The dashboard shows how many accepted, how many arrived and how the crowd changed.

**HACKSTAGE 2026 · Live & Festivals · Bucharest**

[Run locally](#run-locally) · [Try a quest](#try-a-quest) · [Camera benchmark](#how-well-does-the-camera-count) · [Technical docs](#technical-docs)

![Simulated crowd facing Stage A at Beach, Please!, with colored rings marking fans involved in a quest](sim/evidence/feed_view_highlight.jpg)

*Stage A at Beach, Please! 2026 in Costinești. The rings mark fans involved in a quest. The crowd, wristband signals and bar transactions in the demo are simulated.* [Aerial view of the site](sim/evidence/bp_aerial.jpg)

## What happens during a quest

| Who | What they see and do |
| --- | --- |
| **Organizer** | Compare camera estimates, wristband sightings and bar activity on the crowd map. Select an area to draw people in or disperse a crowd. Review the destination, walk time, reward and slot count before approving a draft. |
| **Fan** | Join from a QR code, pick interests and receive offers on a phone. Accept a quest, then tap a demo wristband at the destination or upload a clip for a filming quest. In the 3D crowd, groups of friends decide and walk together. |
| **Artist** | Open the morning pack to review ranked fan clips by set. The editor makes a 15-second vertical cut, matches against available reference tracks and keeps the recording’s own audio when it cannot identify a track. |
| **Sponsor** | See which quests delivered visits or clips, what the rewards cost and how much budget remains. The statement reports simulated amounts in lei. |
| **Social team** | Open `/social` to see each consented fan clip cut into every edit template, each edit tagged "AI-edited". The page suggests which edit to post next and learns from the views the team types in. A download gives the day's pack with the post text. |

The quest engine limits offers by walking distance, free space and budget. If take-up is slow, it can raise the reward or widen the audience. The organizer can edit a draft or enable autopilot within the evening’s budget. Drafting uses templates by default. With `--llm` and the local Claude CLI, the model can choose from eligible destinations and rewards.

## Run locally

Use Python 3.12 and a WebGL2-capable browser. Install FFmpeg, including `ffprobe`, for clip uploads and video editing. The crowd demo runs with the assets in this repository.

```sh
git clone https://github.com/mateidragomir74/OpenWorld.git
cd OpenWorld
```

Create and activate a virtual environment using the commands for your shell.

| macOS / Linux | Windows PowerShell |
| --- | --- |
| `python3.12 -m venv .venv` | `py -3.12 -m venv .venv` |
| `source .venv/bin/activate` | `.\.venv\Scripts\Activate.ps1` |

```sh
python -m pip install -r requirements.txt
python -m app.server --no-camera --speed 10
```

Open the **organizer** link printed in the terminal and keep it private. The app starts on the Beach, Please! site. The `--no-camera` flag skips a local camera device. The simulator still supplies frames to the counter.

## Try a quest

1. On the dashboard, select **Start the festival simulation**. Leave the simulator window open. The dashboard starts showing camera estimates for the front pen and field, beacon counts and taps per minute at the bars.
2. Select **More → Demo controls → Surge at main stage**. Watch the front pen fill in the simulator and compare the camera estimate with the wristband count.
3. In the same browser, open [the local test phone](http://127.0.0.1:8765/phone) in another tab. Under **Stand this phone in**, choose **Stage A · Front pen**.
4. On the organizer map, select the front pen and choose **Disperse this crowd**, or use the draft already waiting for that area. Select **Approve** on a quest that sends fans to a bar. On the test phone, select **Accept quest**, then **Tap wristband** to simulate arrival. Watch the **arrived** count on the organizer’s quest card.

To try a physical phone, restart the server with `--host 0.0.0.0`, connect both devices to the same network and scan **More → Join as a fan**. For a filming quest, the fan can upload a video up to 80 MiB and two minutes long. Reference tracks for audio matching belong in `data/tracks/`. [Demo track generator](spikes/2-audio-edit/make_tracks.py)

## How well does the camera count?

The simulator knows how many people stand inside each zone, so the team can compare its ground truth with what OpenCV estimates from a fixed camera image. Across the recalibrated Beach, Please! run, the reported error was about **28% in the front pen** and **24% on the field behind it**. People crossing the field were the hardest to count. These figures describe a synthetic scene with one camera in clear weather. [Calibration, plots and live observations](sim/bench/BP_FEEDCAM.md)

## Technical docs

| Topic | Where to look |
| --- | --- |
| FastAPI server, WebSocket messages and quest rules | [Build contract](docs/CONTRACT.md) |
| How frames, beacons, payments and quest decisions move between the browser and the server | [Festival feed protocol](docs/FEED.md) |
| Three.js crowd model, site geometry and repeatable scenarios | [Simulator guide](sim/README.md) |
| Local checks, hosting and deployment | [Developer guide](AGENTS.md) |

## Project credits and provenance

The team developed research scripts and a working prototype before the event on 11 December 2026. The original project notes record that work, the open question about its eligibility for submission, and the sources of the stand-in footage and generated music. Claude Code assisted with research and generated prototype code under team direction. OpenAI Codex assisted with this README. [Original planning notes and disclosure log](https://github.com/mateidragomir74/OpenWorld/blob/0f96d3ebb08ecfad7ddbf287b6b147641353c3d1/README.md#12-disclosure-log-required-by-art-52)

The web app uses FastAPI and Uvicorn. OpenCV and NumPy process camera frames, and SciPy, librosa, SoundFile, Pillow and FFmpeg support the media pipeline. The browser simulator ships with Three.js. [Python dependencies](requirements.txt) · [Three.js license](sim/vendor/LICENSE-three)
