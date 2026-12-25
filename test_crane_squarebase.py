"""Crane reference steps 1-6 (square base) acceptance test.

Expected outlines are in internal sheet coordinates; the renderer
rotates every panel +45 degrees for display (panel 1 = reference
diamond).  Panel 4 is the first squash completed (reference step 5
shape; reference step 4 is the mid-motion instant) and panel 6 is
the finished square base (reference step 7 shape; step 6 is the
second squash move shown by panel 5's arrow).
"""
import math
import pathlib

from compiler import run_source
from engine2 import Face
from orilang import render_svg
from validate import (panel_states, poly_area, union_area, validate_arrow,
                      validate_source, validate_state)

SRC = pathlib.Path("examples/crane.ori2").read_text()

OUTLINES = [
    [(0, 0), (100, 0), (100, 100), (0, 100)],          # 1 sheet
    [(0, 0), (100, 0), (0, 100)],                      # 2 half triangle
    [(0, 0), (0, 100), (50, 50)],                      # 3 quarter triangle
    [(0, 100), (50, 50), (50, 0), (0, 0)],             # 4 square + triangle
    [(100, 0), (50, 50), (0, 50), (0, 0)],             # 5 turned over
    [(0, 0), (50, 0), (50, 50), (0, 50)],              # 6 square base
]
EXPECTED_FOOTPRINT = [10000, 5000, 2500, 3750, 3750, 2500]
EXPECTED_FACES = [1, 2, 4, 6, 6, 8]

problems = validate_source(SRC, outlines=OUTLINES)
assert not problems, problems

states, vm = panel_states(SRC)
assert len(states) == 6
for i, state in enumerate(states):
    faces = state.faces
    assert len(faces) == EXPECTED_FACES[i], (i, len(faces))
    total = sum(poly_area(f.folded) for f in faces)
    assert abs(total - 10000) < 1e-9, (i, total)
    footprint = union_area([f.folded for f in faces])
    assert abs(footprint - EXPECTED_FOOTPRINT[i]) < 1e-9, (i, footprint)
    print(f"panel {i+1}: faces={len(faces)} face-area={total:.1f} "
          f"footprint={footprint:.1f} outline-area={poly_area(OUTLINES[i]):.1f}")

# final square base: side 50, diagonal 100/sqrt(2), 4 layers per half,
# top faces are the BACK (white) side, as expected starting FRONT up
final = states[-1].faces
xs = [p[0] for f in final for p in f.folded]
ys = [p[1] for f in final for p in f.folded]
assert all(abs(a-b) < 1e-9 for a, b in zip((min(xs), max(xs), min(ys), max(ys)), (0, 50, 0, 50)))
diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
assert abs(diag - 100 / math.sqrt(2)) < 1e-9, diag
assert [f.side for f in final[-2:]] == ["BACK", "BACK"]
print(f"square base: side=50 diagonal={diag:.4f} top sides=BACK,BACK")

# first squash: diamond half already in place, triangle still attached,
# top faces BACK; no vertex outside the panel-4 outline (checked above)
assert [f.side for f in states[3].faces[-2:]] == ["BACK", "BACK"]

# --- deliberately wrong fixtures must be rejected ---
OLD_WRONG = """
paper(100);
fold_p2p((0, 0), (100, 100), VALLEY);
fold_p2p((100, 0), (0, 100), VALLEY);
split_line((50, 50), (50, 100));
squash_to((50,50),(100,100),(50,100),(50,110.36),(50,39.64),(85.36,75));
squash_to((50,50),(0,100),(50,100),(50,110.36),(50,39.64),(14.64,75));
"""
probs = validate_source(OLD_WRONG)
assert probs, "old wrong crane sequence was accepted"
print("old wrong sequence rejected:", probs[0])

# a stretched face (affine squash) is rejected by the state validator
stretched = [Face([(0, 0), (100, 0), (100, 100), (0, 100)],
                  (1.2, 0, 0, 1, 0, 0))]
assert any("not rigid" in p for p in validate_state(stretched))

# a leftover flap sticking out of the expected outline is rejected
leftover = states[-1].faces + [Face([(0, 0), (50, 0), (50, 50)],
                                    (1, 0, 0, 1, -60, 60))]
assert validate_state(leftover, outline=OUTLINES[-1])

# an arrow starting in empty space is rejected
assert validate_arrow(((200, 200), (25, 25), "VALLEY"), final)
# a crease that misses the paper is rejected
assert validate_arrow(((200, 0), (200, 100), "VALLEY"), final)

# collapse_pocket refuses a triangle that is not a pocket of this sheet
try:
    run_source("paper(100); fold_p2p((100,100),(0,0),VALLEY);"
               "collapse_pocket((50,50),(0,100),(0,0));")
    raise AssertionError("collapse accepted without pocket faces")
except Exception as e:
    assert "collapse_pocket" in str(e), e

# renderer: one fixed scale, panel 1 twice as wide as panel 6 on screen
svg = render_svg(vm.history, cols=3, cell=240, rotate_deg=45,
                 labels=[f"{i+1}" for i in range(6)])
# faces + one inset layer-edge outline per non-top layer
assert svg.count("<polygon") == sum(EXPECTED_FACES) + sum(f-1 for f in EXPECTED_FACES)
print("all crane square-base tests passed")
