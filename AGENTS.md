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
