# Spike 2: audio match and auto-edit

Everything below was measured on this laptop (RTX 4050, ffmpeg 9.0). Scripts: `make_tracks.py`, `make_fan_clips.py`, `spike_run.py` (2a, drift, ambiguity, wrong-song -> `results.json`), `spike_2b.py` (`results_2b.json`), `spike_2c.py` (`results_2c.json`, `evidence/`). **No real phones, no real songs, no sound-desk recording were used.** Tracks are synthetic; "phone" audio is simulated by `degrade_audio()` (reverb IR, crowd-ish noise at a set SNR, tanh clipping, 120-6500 Hz band-limit, optional +-0.3 % speed drift, AAC 48 kbit/s).

## Test material
- `data/tracks/{nova_k_demo 140 BPM, miru_demo 124, ilea_demo 100}.wav`, 44.1 kHz, 163-165 s. Sections intro / verse / chorus / verse 2 / chorus 2 / bridge / drop / outro. Chorus 2 is a sample-exact copy of chorus 1 (DAW copy-paste, worst case). Verse 2 has a different melody. The chorus melody is an 8-bar phrase repeated inside the chorus. Bridge has no kick.
- Stock footage (Pexels licence). Frames were extracted and looked at; all five are usable concert/crowd shots.

| file | source | shape |
|---|---|---|
| pexels-35340079 | https://www.pexels.com/video/vibrant-concert-crowd-with-cellphone-lights-35340079/ | 1080x1920 portrait, 9 s, 60 fps |
| pexels-12695733 | https://www.pexels.com/video/crowd-of-people-at-a-concert-12695733/ | 1920x1080, 21 s |
| pexels-34059094 | https://www.pexels.com/video/energetic-concert-crowd-under-vibrant-red-lights-34059094/ | 1920x1080, 11 s |
| pexels-19679435 | https://www.pexels.com/video/a-concert-stage-with-smoke-coming-out-of-it-19679435/ | 3840x2160, 33 s. **Large logo on the stage screen: do not show it publicly.** |
| pexels-857173 | https://www.pexels.com/video/rock-band-concert-857173/ | 1280x720, 18 s |

Pexels search pages sit behind a Cloudflare challenge (HTTP 403 to curl), which was not bypassed. IDs came from a web search instead. Downloads used the `/download/video/<id>/` URL as briefed.

## Method (app/media/audio_match.py)
- Decode with ffmpeg to mono 16 kHz (pipe, no temp file; handles rotation/HEVC/VFR because only audio is read).
- Features per 10 ms hop: 40-band log-mel (80 Hz-7.5 kHz, 32 ms window), each frame mean-centred across bands (loudness/gain invariant; this alone moved loud-show hits from 19/24 to 21/24 in a pilot). A 12-bin chroma block (2048 window) is stacked on it for song identity.
- Offset: normalised cross-correlation of the clip's mel block against every lag of the track (per-band FFT correlation, summed; local mean/variance by cumulative sums), parabolic sub-frame interpolation. For clips >= 9 s a drift fit re-locates three segments and extrapolates to t=0.
- `confidence` = NCC of mel+chroma at the chosen lag (0..1). `runner_up_ratio` = best mel NCC >= 1 s away from the best lag / best. Near 1.0 = the same material exists elsewhere in the track.
- Track features are cached in memory and in `data/cache`. A find_offset call takes 0.12-0.45 s (clip 8-20 s vs 163 s track), the first call per track adds ~1 s.
- `MATCH_THRESHOLD = 0.12` (see wrong-song).

## 2a synthetic (20 cuts, 10-20 s, 3 tracks, random offsets, bar: 20/20 within 50 ms)
Two sets. The **random** set is the one the bar asks for. The **unambiguous** set is a diagnostic only: cuts were drawn until the clean cut matched its own track with runner_up_ratio < 0.95, i.e. the passage does not occur twice.

| level (SNR music:noise, drive) | random cuts, within 50 ms | of the misses, on a repeated passage | unambiguous cuts, within 50 ms |
|---|---|---|---|
| mild (15 dB, 1.5) | 18/20 FAIL | 2 of 2 | 20/20 PASS |
| loud-show (5 dB, 3) | 16/20 FAIL | 4 of 4 | 19/20 FAIL |
| brutal (-3 dB, 6) | 15/20 FAIL | 2 of 5 | 18/20 FAIL |

- Misses on repeats are off by exactly the repeat distance (54.2/54.9 s chorus 1 vs 2, 48.0 s, ...). The one unambiguous loud miss was a lost match (error 48.9 s, confidence 0.03, i.e. noise), not a near repeat; it is in the 0.95-filter set because its clean ratio was 0.42. The two brutal misses had confidence 0.09 and 0.001.
- Hits are tight: median error 0.3-3 ms, max 16 ms.
- Drift +-0.3 %, loud, 20 clips (unambiguous cuts): 20/20 within 50 ms. Drift fit lowers median error 20 -> 9.5 ms, max stays 40 ms (so without the fit the bar would still hold at +-0.3 %, with little margin at 20 s).
- Verdict: **2a bar not met on random cuts at any level.** The cause is repetition in the material, not noise. Pass at mild on unambiguous cuts only.

## 2b SIMULATED phone audio (not real phones)
10 fan clips (stock video + degraded track cut + AAC 48 kbit/s muxed), including 2 rotation-metadata (display matrix 90), 2 HEVC, 2 VFR (ffprobe: frame intervals 33-67 ms), 2 drift (+-0.3 %), portrait and landscape sources, 7 loud, 2 mild, 1 brutal. Cuts drawn unambiguous. Bar: 8/10 within 67 ms.
**Result: 9/10 within 67 ms (SIMULATED).** Errors 0.3-4.8 ms. The miss is the brutal clip (confidence 0.019, below threshold, so `match_track` would return None, not a wrong match). One correct clip (fan06, loud, 0.174) is close to the threshold. Per-clip table: `results_2b.json`. Real phones: **NOT RUN.**

## Ambiguity (30 cuts of 12 s fully inside a chorus, 3 tracks)
| level | lands on the true chorus | lands on the other chorus | neither |
|---|---|---|---|
| mild | 18 | 11 | 1 |
| loud | 15 | 13 | 2 |
| brutal | 9 | 10 | 11 |

runner_up_ratio for these cuts: 0.975-1.0 (brutal: down to 0.90). For unambiguous loud cuts the mean is 0.80 but the max is 0.98, so the ratio is a flag, not a classifier: **ratio >= 0.97 means "position known only up to repeats"**; below 0.9 the position is unique in practice.
What this means for "the audio match proves the clip was filmed at that set": it identifies **the song** (see wrong-song), and the position only **up to repeats**. It proves the clip contains that audio, which a recording of the track played elsewhere also does. It does not prove time or place. Use the quest's location/time window for that. The edit stays correct on a repeat, since the clean audio is the same either way (the matched position only moves which chorus is laid under the picture).

## Wrong-song (clip from track A vs tracks B, C, vs true track A; 24 clips per level)
| level | right: min / p10 / median | wrong: max / p90 / median |
|---|---|---|
| mild | 0.47 / 0.52 / 0.69 | 0.196 / 0.087 / 0.018 |
| loud | 0.10 / 0.17 / 0.34 | 0.092 / 0.041 / 0.007 |
| brutal | 0.00 / 0.05 / 0.12 | 0.042 / 0.032 / 0.006 |

Threshold 0.12 (counts above/below it were not tallied, only the quantiles above): loud: right min 0.10, so a few right clips fall just under it; every wrong clip is under 0.092. Mild: every right clip is above; the worst wrong clip (0.196) is above it, so a false accept is possible when the true track is not in the list (p90 of wrong is 0.087). Brutal: about half of the right clips are rejected (median 0.117), no wrong one is accepted. There is no clean threshold at brutal. The three tracks share instrumentation and 4/4 drums, which is a harder wrong-song case than different real songs, but real songs were not tested. (Before chroma was added the wrong-song max was 0.44 at mild and 0.37 at loud, overlapping the right clips; the first threshold guess of 0.22 would have rejected correct matches.)

## 2c auto-edit (app/media/autoedit.py)
One clip in, one edit out; 3 clips (plain + VFR + HEVC, all nova) also run; no-track mode run; an HLG 10-bit clip ran through the HDR path with no error (SDR output) but its picture was not inspected.

| check | result |
|---|---|
| 1080x1920, H.264 + AAC, 30 fps, yuv420p, faststart | PASS on all runs (ffprobe; moov before mdat in tests) |
| duration 15.0 +-0.2 s | PASS, 15.0 s |
| every cut within 50 ms of a beat | PASS vs the **known beats of the synthetic track**: max 17.4 ms (1 frame quantisation). Independent librosa onset detection on the edit's audio gives 5-35 ms for kick-bearing sections, but 185-436 ms in the portrait run because 9 of its 15 s are nova's drumless bridge (no onset exists to find). librosa beat_track on the output gave 29-108 ms (it is itself irregular). Beat grid vs truth: 140.01/123.99/99.98 BPM, phase within 10 ms |
| cuts really exist in the picture, on the declared frame | PASS: frame difference at each declared cut is 3-39x the median frame difference; the portrait runs (largest 7 diffs) hit the declared frames exactly |
| clean audio aligned | the edit's audio equals the clean track at `audio_start_s` (cross-correlation lag 0.0-0.06 ms, r 0.93-0.99). Only shot 0 of the picture is time-synced to that audio; later shots are bar-phase-locked (jump cuts shifted by whole bars). `offset_s` is where the clip sits in the track; `audio_start_s` is where the audio slice starts |
| render time < 30 s | PASS: 11-14 s cold (includes importing librosa and beat-tracking the track, first use only), 6-8 s warm. h264_nvenc 6-8 s, libx264 8 s: encoder is not the bottleneck (decode, loudness and frame analysis are) |
| plays on both phones | **NOT RUN** |
| caption + AI-edited tag visible, not cropped | PASS by eye on 9 frames in `evidence/` (`portrait_*`, `landscape_hevc_*`, `landscape_rotated_meta_*`). Caption block is in the lower third above the bottom 300 px, tag top-left below the status band |
| landscape reframed sensibly | centre-crop to fill 9:16 (chosen over blurred-background fit); the sides are lost, the crowd and lights stay readable |

Design: strongest moment = 0.5 * clean-track loudness at the matched position + 0.5 * picture quality (steadiness, sharpness, motion) per 0.5 s; the audio slice starts on the beat nearest the best moment of clip 1. Cuts every 4th beat (8th if a shot would be < 1.4 s). With one clip the shots are **different moments of that clip** (bar-lattice positions, best score first, reuse is penalised), with a static 1.15x punch-in on alternate shots (this is on top of the choice, not instead of it). No-track mode keeps the clip's own audio and starts shots on its own onsets. Clips shorter than 15 s reuse moments.

## Known weaknesses
- Repeats (above). A runner_up_ratio flag exists but nothing in the app acts on it yet.
- **A live set differs from the studio track** (tempo drift, different arrangement, crowd singing). Measured only with a synthetic track that matches exactly; real performance mismatch is untested and will lower confidence in ways this spike cannot predict. Use the sound-desk recording.
- Brutal conditions (-3 dB SNR, heavy clipping) lose about 10-25 % of clips; confidences there are not separable from wrong songs.
- The clip's AAC priming delay and phone clock drift beyond +-0.3 % were not tested; drift fit is a straight-line model.
- The audio slice may cross into a drumless or quiet section (portrait case); the moment scorer does not penalise this.
- The beat grid assumes constant 4/4 tempo; librosa picks the tempo, and a half/double-time answer is normalised into 90-160 BPM. Not tested on real tracks.
- HDR: tone-mapped with `tonemap=hable`, one synthetic HLG clip, no visual check.
- Caption and the AI-edited tag are rendered in Arial; non-Latin text is untested.
- Scoring (`rank.py`) was tested on one synthetic pair (steady 0.82 vs shaky/blurred 0.40) and on fan clips only for range.
