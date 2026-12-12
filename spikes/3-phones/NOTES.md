# Spike 3: the fan page over a public address

Run on 11 December 2026. Script: `run.py`. Raw output: `results.json`.

## What was tested

The server ran on the build laptop. A temporary Cloudflare quick tunnel (`cloudflared tunnel --url http://127.0.0.1:8765`, no account needed) gave it a public HTTPS address. Five simulated phone clients then did everything a phone would do through that public address: load the fan page, join, hold a live connection, receive a quest, reconnect, and upload a clip.

**The clients ran on the build laptop over its home connection. No real phone and no mobile data was involved.** The fan page was also opened through the public address in a desktop browser set to phone size (375×812), where the join screen rendered correctly.

## Result

| Check | Pass bar | Measured | Verdict |
|---|---|---|---|
| Join by link | Under 10 seconds | Slowest 1.8 s, median 1.3 s (page, config and join together) | Pass, simulated clients |
| Pushed quest appears | Within 2 seconds of approval | 5 of 5 received it, 0.7 s | Pass, simulated clients |
| Clip upload | 15-second clip in under 20 seconds | 7.7 MB (9 s clip) in 0.8 s on home broadband | Not comparable: not mobile data, and the clip is smaller than a real phone clip |
| Still connected after a screen lock | Reconnects as the same fan | 5 of 5 reconnected as the same fan in 0.3 s | Pass for a dropped connection; a real screen lock was not tested |
| Five real phones on mobile data | 5 phones | Not run | Not run |

Access checks through the public address:

| Request | Expected | Got |
|---|---|---|
| Organizer screen without the token | Refused | 401 |
| State snapshot without the token | Refused | 401 |
| Join with a wrong token | Refused | 403 |
| Upload that is not a video | Refused | 409 |

## Decision

Use a Cloudflare quick tunnel for the demo. Start it after the server, set `PUBLIC_URL` to the address it prints so the QR code points there, and stop it when the demo ends.

## Still to do with real devices

- One iPhone and one Android phone on mobile data: join by QR, receive a quest, lock and unlock the screen, film and upload a 15-second clip, play the finished edit.
- Mobile signal inside the venue.
- A quick tunnel's address changes every time it starts, and the service has no uptime guarantee. Have a second option ready (a phone hotspot the jurors do not need, with team phones as the crowd).
