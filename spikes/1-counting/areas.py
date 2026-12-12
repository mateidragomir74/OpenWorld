"""Polygon areas in 0..1 frame coordinates per clip."""
AREAS = {
 "B": {  # 41274289, first 8 s: crowd arc around a plaza (oblique aerial, daytime)
    "arc_top": [[0.25,0.05],[0.72,0.05],[0.72,0.42],[0.25,0.42]],
    "left":    [[0.00,0.42],[0.40,0.42],[0.40,1.00],[0.00,1.00]],
    "right":   [[0.62,0.42],[1.00,0.42],[1.00,1.00],[0.62,1.00]],
    "plaza":   [[0.43,0.46],[0.60,0.46],[0.60,0.78],[0.43,0.78]],
 },
 "C": {  # 18897331 first 26 s: night, crowd ring below a lit arena (vertical)
    "ring_right": [[0.50,0.60],[1.00,0.60],[1.00,0.92],[0.50,0.92]],
    "ring_left":  [[0.00,0.52],[0.50,0.52],[0.50,0.78],[0.00,0.78]],
    "far_edge":   [[0.62,0.30],[1.00,0.30],[1.00,0.58],[0.62,0.58]],
    "arena":      [[0.05,0.30],[0.62,0.30],[0.62,0.50],[0.05,0.50]],
 },
 "R": {  # 3255274: top-down 8 people at a table
    "left":  [[0.00,0.00],[0.40,0.00],[0.40,1.00],[0.00,1.00]],
    "mid":   [[0.40,0.00],[0.70,0.00],[0.70,1.00],[0.40,1.00]],
    "right": [[0.70,0.00],[1.00,0.00],[1.00,1.00],[0.70,1.00]],
 },
 "CAM": {  # the two areas used in app/config/camera.json (clip B)
    "front": [[0.25,0.05],[0.72,0.05],[0.72,0.42],[0.25,0.42]],
    "back":  [[0.00,0.42],[0.40,0.42],[0.40,1.00],[0.00,1.00]],
 },
 "F1": {  # 35386384 beach stage (4K): dense fenced crowd vs sparse groups behind/around
    "front": [[0.20,0.30],[0.68,0.30],[0.68,0.80],[0.20,0.80]],
    "back":  [[0.68,0.62],[1.00,0.62],[1.00,1.00],[0.50,1.00],[0.50,0.80],[0.68,0.80]],   # revised after the first try (top strip counted ~120 distant beach walkers)
 },
 "F1_topstrip": {  # first-drawn back area, kept to document the failed variant
    "front": [[0.20,0.30],[0.68,0.30],[0.68,0.80],[0.20,0.80]],
    "back":  [[0.00,0.00],[0.75,0.00],[0.75,0.28],[0.00,0.28]],
 },
 "F2": {  # 17222825 DJ truck (1080p): dense crowd in the lower part vs the sparser band behind
    "front": [[0.00,0.55],[1.00,0.55],[1.00,1.00],[0.00,1.00]],
    "back":  [[0.00,0.30],[1.00,0.30],[1.00,0.55],[0.00,0.55]],
 },
}
