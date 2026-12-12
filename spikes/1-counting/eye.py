"""Ground truth written BY THE AI BUILDER BY EYE (not by a human), BEFORE looking at any detector output.
R: people counted per area in each of the 10 sampled frames (centre of body inside the polygon).
B, C: by-eye ranking of areas, densest -> emptiest, per sampled frame. C's two ring areas are a near toss-up."""
R_COUNTS = {i: {"left": 2, "mid": 4, "right": 2} for i in range(10)}   # 8 people at a table in every frame
B_RANK = {i: ["arc_top", "left", "right", "plaza"] for i in range(10)}
C_RANK = {i: (["ring_left", "ring_right", "far_edge", "arena"] if i <= 2 else ["ring_right", "ring_left", "far_edge", "arena"]) for i in range(10)}
C_CLOSE_CALL = {0, 1, 3, 5, 6, 7, 8, 9}   # frames where ring_left vs ring_right is within my own noise
