# hackstage: guide for agents and devs (hosting and deploy)

The team has a **web server** that deploys `main` automatically and a **PocketBase database**. This file is what an agent needs to ship to them. For how the code is organised, read [docs/CONTRACT.md](docs/CONTRACT.md); for how to run it locally, README section 14.

| | |
|---|---|
| Live site | https://hackstage.andreidobrin.com (public, no site password; the organizer screen and its API still need the organizer token) |
| Organizer screen | the site address + `/?k=<organizer token>` |
| Organizer token, database credentials, server logs | ask Andrei, privately. Never put them in an issue, commit, log or chat export |

Never write passwords, tokens or private network addresses into this repo. Jurors may get read access to it.

## 1. Deploy: push to `main`, nothing else

The server checks `main` every minute. When `main` has a new commit it builds and starts it. It is usually live **1 to 3 minutes** after the push, longer when `requirements.txt` changed. Only `main` is deployed. Other branches and pull requests are never built or run.

What the server does with a new commit, in this order:

1. **Build**, in a separate folder, so a failure changes nothing:
   - `deploy/build.sh` if it exists, otherwise
   - `npm ci && npm run build --if-present` if there is a `package.json`.
2. **Python deps**: if `requirements.txt` exists, into a virtualenv at `.venv/`, which is kept between deploys. The server has **no GPU**, so CPU-only `torch`/`torchvision` are installed first, then `requirements.txt`. Don't pin CUDA wheels or a `--index-url` for CUDA in `requirements.txt`.
3. **Run** the first of these that applies, under pm2 (restarted on crash and on reboot):
   - `deploy/start.sh` if it exists (`bash deploy/start.sh`), otherwise
   - `python -m app.server --host $HOST --port $PORT $APP_ARGS` if `app/server.py` exists (today's path; the server sets `APP_ARGS=--no-camera --speed 10`), otherwise
   - `npm start` if `package.json` has a `start` script, otherwise
   - a static file server for the first of `dist/`, `build/`, `public/`, `site/` that has an `index.html`. Never the repo root: the app folder holds `.env.local` with the server's secrets.
   - Nothing applies: the site shows a placeholder page.

**The app must listen on `$HOST:$PORT`** (`127.0.0.1:3000`). In front of it, nginx adds HTTPS (through Cloudflare), WebSockets and uploads up to 200 MB.

Environment the app gets. Values are set on the server, not in the repo; they are also written to `.env.local` in the app folder.

| Name | What |
|---|---|
| `PORT`, `HOST` | where to listen (`3000`, `127.0.0.1`) |
| `APP_ARGS` | extra flags for `app.server` (`--no-camera --speed 10`) |
| `ORG_TOKEN`, `JOIN_TOKEN` | fixed organizer and fan tokens, so links and the QR code survive redeploys |
| `PUBLIC_URL` | `https://hackstage.andreidobrin.com`, what the fan QR code points to |
| `PB_URL` | the database, for **server code** (a private address) |

Rules for deploying:

- **A failed build changes nothing.** The previous version keeps running and that commit is not retried, so push a fix. If the build passes but the app never answers on the port within 90 s, the site is down until the next good push. Run it locally first.
- **Every deploy restarts the app**, and the app keeps quests and joined fans in memory. A push during a live demo resets the demo. Don't push to `main` while the demo is running.
- **Server software**: Debian 13, Python 3.13 (+ venv, build tools), ffmpeg, Node 24, npm. 3 GB RAM, about 20 GB free disk, 2 CPU cores.
- **No local data.** `data/` (footage, tracks, model weights) is gitignored, so it is not on the server. Code that needs it must degrade gracefully or download what it needs at start. The `claude` command is not installed, so `--llm` does not work there.
- **Network**: from the server the app can reach the database and the public internet. Every other address on the home network is blocked on purpose.
- **Visitor IP**: the app receives the real visitor address in `X-Forwarded-For` (one entry, set by the server; clients cannot spoof it). Per-IP limits can rely on it.
- **How to tell your commit is live**: the server records the deployed commit. Ask Andrei, or check that your change shows on the site in a private window. Not there after 5 minutes means the build or start most likely failed. Run the same steps locally, or ask Andrei for the log.
- **Anyone who can push to `main` runs code on the server.** Treat `main` as production: no experiments, no secrets in commits.

## 2. Database: PocketBase

PocketBase stores records in **collections** (tables). Every record has an automatic 15-character `id`. API rules on each collection decide who may list, view, create, update and delete: `""` means anyone, `null` means superusers only, or a filter such as `@request.auth.id != ""`.

- It is **not public**. Only the web server (through `PB_URL`) and the home network reach it. Browser code cannot call it directly; go through the app's own API.
- The app does not use it yet. There is one demo collection, `notes` (anyone can read, superusers write).
- Superuser credentials: ask Andrei. To add collections, ask Andrei, or use a migration in a `pb_migrations` folder he installs. Pushes don't change the database schema.
- API reference: https://pocketbase.io/docs/api-records/ . Health check: `GET $PB_URL/api/health`.

Example from server code (Python, `httpx` is already in `requirements.txt`):

```python
import os, httpx
pb = os.environ["PB_URL"]
notes = httpx.get(f"{pb}/api/collections/notes/records").json()["items"]
```

## 3. Working fast in this repo (for agents)

**Check a change in this order; stop at the first one that covers it.**

| What | Command | Time |
|---|---|---|
| Fast tests | `.venv/Scripts/python.exe -m pytest -q -m "not slow"` | about 15 s |
| One area | `... -m pytest -q tests/test_feed.py tests/test_site_beachplease.py` (feed, site), `-k "organizer or server"` (page, routes) | a few s |
| Simulator logic (no browser) | `node sim/tools/test_feed.mjs`, `node sim/tools/test_quest.mjs`, `node sim/tools/test_crowd.mjs` (30 s) | seconds |
| Default simulator crowd unchanged | `node sim/tools/site_baseline.mjs --check sim/tools/site_baseline.json` | 20 s |
| Look at a page change | `node sim/tools/app_check.mjs --shots-only` (add `--site default` for the test ground) | 45 s (20 s) |
| The whole loop, with screenshots | `node sim/tools/app_check.mjs` (camera -> crowded -> quest -> people walk; PASS/FAIL lines, exit code) | 2.5 min |
| The demo-video loop in a browser (press area -> Disperse -> Approve -> test phone `/phonesim` Accept -> tap -> reward; clip upload; Reward raised) | `node sim/tools/phone_flow_check.mjs` (`--feed 0` / `--feed 1` / `--feed raise` for one run; screenshots in `data/work/phone_flow/`) | 3 min |
| Everything, before `main` | `.venv/Scripts/python.exe -m pytest -q` | 2.5 min |

`app_check.mjs` starts its own app and headless Edge on its own ports, saves screenshots to `data/work/app_check/` (git-ignored) and stops what it started. Read the PNGs it saves instead of writing a new browser driver. Run anything over 2 minutes in the background.

**Where things are.**

| Area | Files |
|---|---|
| App server, routes, start-up flags | `app/server.py` |
| Zones, people, occupancy | `app/core/world.py`, `app/core/models.py` |
| Quests: when, to whom, rewards | `app/quests/engine.py`, drafts in `app/quests/drafting.py` |
| What the organizer page receives | `app/ui_state.py` (snapshot), demo data in `app/fake_state.py` |
| Simulator as the festival (frames, bar payments, beacons, groups) | contract `docs/FEED.md`; app side `app/feed.py`; simulator side `sim/src/feed.js`, `sim/src/feed_core.js` |
| Head counter on camera frames | `app/sensing/counter.py`, settings `app/config/camera*.json`, numbers in `sim/bench/BP_FEEDCAM.md` |
| Sites | `app/config/festival.json` (test ground), `app/config/festival.beachplease.json` (generated: edit `app/config/make_beachplease.py` and run it, never the JSON) |
| Organizer page | `app/web/organizer.html`, `app/web/assets/organizer.js`, `organizer.css`, 3D heat map `heatmap3d.js` |
| Simulator | `sim/src/crowd.js` (people), `site.js` + `site_bp_data.js` (ground), `main.js` (page), three.js in `sim/vendor/` |
| Rules between modules | `docs/CONTRACT.md` |

**Things that cost time if you do not know them.**

- Windows machine: stop a server by PID (`netstat -ano | grep ":PORT .*LISTENING"`, then `taskkill //PID <pid> //F`). Never `taskkill /IM python.exe`: other sessions run Python too.
- Many source lines are very long. Search with `grep -n ... | cut -c1-200`, and read with `sed -n 'A,Bp' file | cut -c1-240`, not whole files.
- The command line starts the Beach, Please! site; `create_app()` and the tests use the test ground. Pass `--site default` for the old demo scripts.
- The simulator's default-site crowd must stay bit-identical (the baseline check above); new crowd behaviour is switched on per site in `sim/src/site.js`.
- The feed simulator (`?feed=1`) keeps sending camera frames when its window is hidden, minimised or covered (a Web Worker clock drives the step, about 8 renders/s, see docs/FEED.md); it can still stop if the browser discards or freezes the tab or the OS suspends the browser. Only one simulator page can feed an app at a time (the second gets 409 `feed_busy`).
- After changing how the Beach, Please! crowd stands or how the fixed camera sees it, re-run `app_check.mjs`: the camera thresholds were tuned on the rendered crowd (`sim/bench/BP_FEEDCAM.md`).
- Pushing to `main` restarts the live demo. Check a commit the way the server runs it first: a clean clone, `python -m app.server --host 127.0.0.1 --port 3000 --no-camera --speed 10`, no `data/` folder.
