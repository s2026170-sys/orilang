"""こうはくつる1 (伝承・図:新宮文明) reference steps 1-14 (flat part).

White side up; right corners to the centre, left corners behind,
fold in half twice, squash both pockets, kite precrease, petal
both sides, narrow front/back, inside-reverse neck/tail, then the
head inside-reverse of step 14.  Spreading the wings and the
finished 3D crane (steps 14-15) are out of scope per user.
Colours are the existing blue (front) / white (back); the
reference pink is the front side.
"""
import pathlib

from compiler import run_source
from kohaku_labels import LABELS, panel_label
from validate import (panel_states, poly_area, union_area,
                      validate_arrow, validate_source)

SRC = pathlib.Path("examples/crane_kohaku.ori2").read_text()

_SQ = [(50, 50), (25, 25), (50, 0), (75, 25)]          # square base
_BIRD = [(50, 70.71067811865476), (35.35533905932738, 35.35533905932738),
         (50, 0), (64.64466094067262, 35.35533905932738)]
OUTLINES = [
    [(0, 0), (100, 0), (100, 100), (0, 100)],           # 1 sheet
    [(0, 0), (50, 0), (100, 50), (50, 100), (0, 100)],  # 2 right corners in
    [(50, 100), (100, 50), (50, 0), (0, 50)],           # 3 diamond
    [(0, 50), (100, 50), (50, 0)],                      # 4 half triangle
    [(50, 50), (100, 50), (50, 0)],                     # 5 preliminary
    None,                                               # 6 squash + triangle
    None,                                               # 7 turned over
    _SQ, _SQ, _SQ,                                      # 8-10 square base
    None,                                               # 11 petal one side
    None,                                               # 12 turned over
    _BIRD,                                              # 13 bird base
    _BIRD, _BIRD, _BIRD,                                # 14-16 front/back narrow
    None,                                               # 17 narrowed + reverse
    None,                                               # 18 neck/tail up
    None,                                               # 19 head reversed
]
EXPECTED_FOOTPRINT = [10000, 7500, 5000, 2500, 1250, 1875, 1875,
                      1250, 1250, 1250, 1553.3009, 1553.3009,
                      1035.5339, 1035.5339, 1035.5339, 1035.5339,
                      671.9028, 559.2949, 555.4942]
EXPECTED_FACES = [1, 3, 5, 6, 8, 12, 12, 16, 16, 16, 28, 28, 40,
                  60, 60, 60, 80, 112, 128]

problems = validate_source(SRC, outlines=OUTLINES)
assert not problems, problems

states, vm = panel_states(SRC)
assert len(states) == len(LABELS) == len(vm.history) == 19
for i, state in enumerate(states):
    faces = state.faces
    assert len(faces) == EXPECTED_FACES[i], (i, len(faces))
    total = sum(poly_area(f.folded) for f in faces)
    assert abs(total - 10000) < 1e-9, (i, total)
    footprint = union_area([f.folded for f in faces])
    assert abs(footprint - EXPECTED_FOOTPRINT[i]) < 1e-3, (i, footprint)
    print(f"panel {i+1}: {panel_label(i)} faces={len(faces)} "
          f"footprint={footprint:.1f} top={faces[-1].side}")

# colours: white side up at the start, front (blue) showing on the
# folded right corners, white square base front (reference 8),
# blue bird base front (reference 12 pink)
assert states[0].faces[-1].side == "BACK"
assert states[2].faces[-1].side == "FRONT"
assert states[7].faces[-1].side == "BACK"
# bird-base front: the visible top layer on the left half is
# FRONT (the right half shows BACK: the blintz colour pattern is
# asymmetric).  faces[-1] is only the list view, whose order
# changed when the petal/collapse bundle order was corrected.
_bird_stack = states[12].stack_at((45, 45))
assert states[12].faces[_bird_stack[-1]].side == "FRONT"

# panel semantics: turn-over symbol panels carry no fold arrows;
# operation panels carry the next operation's arrows
for i in (5, 10, 13):
    assert vm.history[i][0] == "TURN_OVER" and not vm.history[i][2], i
for i in (0, 1, 2, 3, 4, 6, 8, 9, 11, 12, 15, 16, 17):
    assert vm.history[i][2], i
print("panel semantics OK: turn-over symbol on pre-turn panels")

# neck/tail tips after step 13, head tip moved down/in at step 14.
# Destinations lie exactly on the circle around the base hinge
# (50, 35.35533905932738) with radius 25*sqrt(2), so the reverse
# crease passes through the hinge and connects to the existing
# crease network (off-circle destinations made sliver vertices
# and Kawasaki violations; SPEC section 19).
def has_vertex(state, pt):
    return any(abs(p[0] - pt[0]) < 1e-6 and abs(p[1] - pt[1]) < 1e-6
               for f in state.faces for p in f.folded)

assert has_vertex(states[17], (29.720094557980634, 64.3160958737263))
assert has_vertex(states[17], (70.27990544201937, 64.3160958737263))
assert not has_vertex(states[18], (29.720094557980634, 64.3160958737263))
# head: inside-reverse MIDWAY along the neck, not at the tip.
# The crease crosses the neck axis 14 units from the tip (neck
# length ~34.5, so about 40% down from the tip, y ~ 52 between
# tip y=64.3 and base y~34.3); the beak points down/outward.
head_tip = (25.145494315477553, 44.100818893034216)
assert has_vertex(states[18], head_tip)
assert head_tip[1] < 64.3160958737263          # below the neck tip
assert head_tip[0] < 29.720094557980634           # outward, left of neck
assert not has_vertex(states[18], (41.720094557980634, 52.3160958737263))
# panel 18 arrow points down/outward and its crease segment lies
# across the middle of the neck, well away from both tip and base
arrow = vm.history[17][2][0]
assert arrow[1][0] < arrow[0][0] and arrow[1][1] < arrow[0][1], arrow
crease_mid = ((arrow[3][0] + arrow[4][0]) / 2,
              (arrow[3][1] + arrow[4][1]) / 2)
assert 45 < crease_mid[1] < 58, crease_mid      # midway, not near tip
assert abs(crease_mid[1] - 52.1) < 1.0, crease_mid
# head length (tip to crease along the neck) is a substantial
# fraction of the neck, not a tiny tip fold
import math
neck_tip = (29.720094557980634, 64.3160958737263)
assert math.dist(neck_tip, crease_mid) > 10, crease_mid
assert head_tip[1] < crease_mid[1]              # beak below the crease
print("neck/tail up at 18, head reversed midway down the neck at 19")

# deliberately wrong fixtures must be rejected
try:
    run_source("paper(100, BACK); collapse_pocket((50,50),(100,50),(50,0));")
    raise AssertionError("collapse accepted without pocket faces")
except Exception as e:
    assert "collapse_pocket" in str(e), e
assert validate_arrow(((200, 200), (25, 25), "VALLEY"), states[7].faces)
bad = SRC.replace("[(29.720094557980634,64.3160958737263),"
                  "(70.27990544201937,64.3160958737263)]",
                  "[(29.720094557980634,64.3160958737263),"
                  "(70.27990544201937,64.3160958737263),(50,80)]")
assert validate_source(bad), "three neck/tail destinations accepted"
print("wrong fixtures rejected: collapse without pocket, empty-space "
      "arrow, three reverse destinations")
print("all kohaku crane tests passed (reference 1-14 flat, 19 panels)")
