import sys
sys.path.insert(0, "spikes/1-counting")
import lib
m = lib.load("yolo11m")
for n, t in [("34004639",1),("34004639",4),("34004639",8),("18897331",5),("18897331",20),("14881072",10),("3941288",5),("3941288",30),("8087044",10),("41274289",20),("41274289",32)]:
    f = lib.grab(f"data/footage/pexels-{n}.mp4", t)
    r = [len(lib.detect_sliced(m, f, 960, 640, 0.2)[0]), len(lib.detect(m, f, 1920)[0])]
    print(n, t, f.shape[:2], "sliced960", r[0], "full1920", r[1], flush=True)
