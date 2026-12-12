"""Spike 3: the fan side through a public HTTPS address.

Simulates N phone clients FROM THIS LAPTOP through the public tunnel (not real phones, not mobile data).

Usage (server running locally, tunnel running):
  .venv/Scripts/python.exe spikes/3-phones/run.py <public_url> <join_token> <organizer_token> [clip.mp4] [n]
Organizer actions go to the local address; everything a phone would do goes through the public address.
"""
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

import httpx
import websockets

PUBLIC, JOIN, ORG = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
CLIP = Path(sys.argv[4]) if len(sys.argv) > 4 else None
N = int(sys.argv[5]) if len(sys.argv) > 5 else 5
LOCAL = "http://127.0.0.1:8765"
WS = PUBLIC.replace("https://", "wss://").replace("http://", "ws://")


def offers(msg):
    state = msg.get("state", msg)
    return state.get("offers") or []


async def phone(i, results, approved_at, stop):
    async with httpx.AsyncClient(timeout=60) as c:
        t0 = time.perf_counter()
        page = await c.get(f"{PUBLIC}/fan", params={"j": JOIN})
        cfg = await c.get(f"{PUBLIC}/api/fan/config", params={"j": JOIN})
        joined = await c.post(f"{PUBLIC}/api/fan/join", json={"token": JOIN, "tastes": [["trap", "pop", "house", "rock", "manele"][i % 5]]})
        sid = joined.json()["sid"]
        row = {"phone": i, "page_status": page.status_code, "join_status": joined.status_code,
               "page_bytes": len(page.content), "join_s": round(time.perf_counter() - t0, 2), "sid": sid}
    async with websockets.connect(f"{WS}/ws/fan/{sid}") as ws:
        first = json.loads(await ws.recv())
        row["ws_first_message"] = first.get("type")
        results.append(row)
        while not stop.is_set():
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1))
            except asyncio.TimeoutError:
                continue
            if approved_at[0] and offers(msg) and "push_s" not in row:
                row["push_s"] = round(time.perf_counter() - approved_at[0], 2)
                row["offer_title"] = offers(msg)[0].get("title")
    # screen lock: the socket is gone; reconnect with the same session id
    t1 = time.perf_counter()
    async with websockets.connect(f"{WS}/ws/fan/{sid}") as ws:
        again = json.loads(await ws.recv())
        row["reconnect_s"] = round(time.perf_counter() - t1, 2)
        state = again.get("state", again)
        row["reconnect_same_fan"] = bool(state.get("fan"))


async def main():
    out = {"public": PUBLIC, "phones": N, "note": "clients run on the build laptop over its home connection, through the public tunnel; not real phones, not mobile data"}
    org = httpx.AsyncClient(timeout=30, cookies={}, params={"k": ORG})
    await org.post(f"{LOCAL}/api/scenario/reset")
    results, approved_at, stop = [], [0.0], asyncio.Event()
    tasks = [asyncio.create_task(phone(i, results, approved_at, stop)) for i in range(N)]
    while len(results) < N:
        await asyncio.sleep(0.2)
        for t in tasks:
            if t.done() and t.exception():
                raise t.exception()
    await org.post(f"{LOCAL}/api/scenario/surge_main")
    qid = None
    for _ in range(40):
        await asyncio.sleep(0.5)
        snap = (await org.get(f"{LOCAL}/api/snapshot")).json()
        drafts = [q for q in snap["quests"]["drafts"] if q.get("proof") == "tap"]
        if drafts:
            qid = drafts[0]["id"]
            break
    out["draft_found"] = bool(qid)
    approved_at[0] = time.perf_counter()
    await org.post(f"{LOCAL}/api/quests/{qid}/approve")
    for _ in range(40):
        await asyncio.sleep(0.25)
        if all("push_s" in r for r in results):
            break
    stop.set()
    await asyncio.gather(*tasks)
    out["rows"] = sorted(results, key=lambda r: r["phone"])
    joins = [r["join_s"] for r in results]
    pushes = [r["push_s"] for r in results if "push_s" in r]
    out["join_s"] = {"max": max(joins), "median": statistics.median(joins)}
    out["push_received"] = f"{len(pushes)} of {N}"
    if pushes:
        out["push_s"] = {"max": max(pushes), "median": statistics.median(pushes)}
    out["reconnect_ok"] = f"{sum(1 for r in results if r.get('reconnect_same_fan'))} of {N}"

    if CLIP:  # upload a clip for a film quest through the public address
        snap = (await org.get(f"{LOCAL}/api/snapshot")).json()
        film = next((q for q in snap["quests"]["drafts"] + snap["quests"]["active"] if q.get("proof") == "clip"), None)
        out["film_quest_found"] = bool(film)
        if film:
            if film in snap["quests"]["drafts"]:
                await org.post(f"{LOCAL}/api/quests/{film['id']}/approve")
            sid = results[0]["sid"]
            async with httpx.AsyncClient(timeout=180) as c:
                for _ in range(20):
                    acc = await c.post(f"{PUBLIC}/api/fan/{sid}/accept/{film['id']}")
                    if acc.status_code == 200 and acc.json().get("ok", True):
                        break
                    await asyncio.sleep(0.5)
                data = CLIP.read_bytes()
                t0 = time.perf_counter()
                up = await c.post(f"{PUBLIC}/api/fan/{sid}/clip/{film['id']}?consent=1", files={"file": (CLIP.name, data, "video/mp4")})
                out["upload"] = {"file": CLIP.name, "mb": round(len(data) / 1e6, 1), "status": up.status_code,
                                 "seconds": round(time.perf_counter() - t0, 2), "accept_status": acc.status_code,
                                 "reply": up.text[:200]}
        # security probes through the public address
        async with httpx.AsyncClient(timeout=30) as c:
            out["public_organizer_without_token"] = (await c.get(f"{PUBLIC}/")).status_code
            out["public_snapshot_without_token"] = (await c.get(f"{PUBLIC}/api/snapshot")).status_code
            out["public_join_bad_token"] = (await c.post(f"{PUBLIC}/api/fan/join", json={"token": "wrong", "tastes": []})).status_code
            sid = results[0]["sid"]
            out["public_upload_not_video"] = (await c.post(f"{PUBLIC}/api/fan/{sid}/clip/nope", files={"file": ("a.txt", b"hi", "text/plain")})).status_code
    await org.aclose()
    Path(__file__).with_name("results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    for r in out["rows"]:
        print({k: v for k, v in r.items() if k != "sid"})


asyncio.run(main())
