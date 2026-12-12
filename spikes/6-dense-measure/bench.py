"""Speed of the full pipeline on this GPU: the app's own _Detector (config of camera.json) + the dense measure (coverage + blobs, two areas)."""
import json, threading, time, subprocess
import torch
from common import *
from app.sensing.counter import _Detector
S = SETUPS["festival"]; areas, aj = build_areas(S); rm, sok = setup_masks(S, areas)
cap = cv2.VideoCapture(str(S["video"])); frames = []
for i in range(0, 600):
    cap.grab()
    if i % 30 == 0: frames.append(cap.retrieve()[1])
det = _Detector("yolo11n", "cuda", 960, True, 640, 0.25); det.detect(frames[0]); D.measure_frame(frames[0], areas, rm, sok, with_texture=False)
def t_det(): 
    t = time.time(); [det.detect(f) for f in frames]; torch.cuda.synchronize(); return (time.time() - t) / len(frames)
def t_dense(tex=False):
    t = time.time(); [D.measure_frame(f, areas, rm, sok, with_texture=tex) for f in frames]; return (time.time() - t) / len(frames)
res = {"frames": len(frames), "detector_s": t_det(), "dense_cov_blobs_s": t_dense(False), "dense_with_texture_s": t_dense(True)}
t = time.time(); [(det.detect(f), D.measure_frame(f, areas, rm, sok, with_texture=False)) for f in frames]; res["sequential_s"] = (time.time() - t) / len(frames)
# threaded: detector in its own thread (as the app does), dense measure in the main thread, both on the same frames
stop = threading.Event(); n_det = [0]
def loop():
    i = 0
    while not stop.is_set(): det.detect(frames[i % len(frames)]); n_det[0] += 1; i += 1
n_dec = [0]
def decode_loop():   # like the app's display thread: decode 4K at 15 fps, shrink to 960 px, JPEG-encode
    c = cv2.VideoCapture(str(S["video"])); nxt = time.time()
    while not stop.is_set():
        ok, f = c.read()
        if not ok: c.set(cv2.CAP_PROP_POS_FRAMES, 0); continue
        cv2.imencode(".jpg", cv2.resize(f, (960, 540), interpolation=cv2.INTER_AREA)); n_dec[0] += 1
        nxt += 1 / 15; time.sleep(max(0, nxt - time.time()))
th = threading.Thread(target=loop); th.start(); td = threading.Thread(target=decode_loop); td.start(); t = time.time(); n = 0
while time.time() - t < 20: D.measure_frame(frames[n % len(frames)], areas, rm, sok, with_texture=False); n += 1
el = time.time() - t; stop.set(); th.join(); td.join()
res["threaded"] = {"dense_updates_per_s": n / el, "detector_updates_per_s": n_det[0] / el, "display_fps": n_dec[0] / el}
res["torch_peak_mb"] = torch.cuda.max_memory_allocated() / 2**20
res["nvidia_smi_used_mb"] = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip()
res["updates_per_s_sequential"] = 1 / res["sequential_s"]
json.dump(res, open(HERE / "results_speed.json", "w"), indent=1); print(json.dumps(res, indent=1))
