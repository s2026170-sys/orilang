"""Kabuto (traditional samurai helmet) test, reference steps 1-7.

11 panels: paired left/right moves get one panel each.  Operation
panel = pre-operation shape + arrows/crease; next panel = result.
Expected outlines are in internal sheet coordinates; the renderer
rotates every panel +45 degrees for display (panel 1 = diamond,
triangle point down, horns out, band across the front, flat
bottom).  Opening the pocket (3D shaping) is out of scope.
"""
import math
import pathlib

from compiler import run_source
from engine2 import Face
from kabuto_labels import LABELS, panel_label
from orilang import render_svg
from validate import (panel_states, poly_area, union_area, validate_arrow,
                      validate_source, validate_state)

SRC = pathlib.Path("examples/kabuto.ori2").read_text()

_H = 37.5               # horn crease endpoint coordinate
_X = 200 / 7            # horn edge crossing the diamond outline
OUTLINES = [
    [(0, 0), (100, 0), (100, 100), (0, 100)],        # 1 sheet
    [(0, 0), (100, 0), (0, 100)],                    # 2 triangle
    [(0, 0), (100, 0), (50, 50), (0, 50)],           # 3 left corner done
    [(0, 0), (50, 0), (50, 50), (0, 50)],            # 4 diamond
    [(0, 0), (50, 0), (50, 50), (0, 50)],            # 5 left flap up
    [(0, 0), (50, 0), (50, 50), (0, 50)],            # 6 both flaps up
    # 7 left horn protrudes past the diamond's upper edge
    [(0, 0), (50, 0), (50, 50), (_H, 50), (30, 60), (_X, 50), (0, 50)],
    # 8 both horns
    [(0, 0), (50, 0), (50, _X), (60, 30), (50, _H), (50, 50),
     (_H, 50), (30, 60), (_X, 50), (0, 50)],
    # 9 band first fold: outline unchanged (back point still down)
    [(0, 0), (50, 0), (50, _X), (60, 30), (50, _H), (50, 50),
     (_H, 50), (30, 60), (_X, 50), (0, 50)],
    # 10 band done: outline unchanged, back point still down
    [(0, 0), (50, 0), (50, _X), (60, 30), (50, _H), (50, 50),
     (_H, 50), (30, 60), (_X, 50), (0, 50)],
    # 11 tucked: bottom point gone, flat bottom edge (0,50)-(50,0)
    [(0, 50), (_X, 50), (30, 60), (_H, 50), (50, 50), (50, _H),
     (60, 30), (50, _X), (50, 0)],
]
EXPECTED_FOOTPRINT = [10000, 5000, 3750, 2500, 2500, 2500,
                      2500 + 625 / 14, 2500 + 625 / 7,
                      2500 + 625 / 7, 2500 + 625 / 7,
                      1250 + 625 / 7]
EXPECTED_FACES = [1, 2, 4, 6, 8, 10, 12, 14, 15, 16, 17]

problems = validate_source(SRC, outlines=OUTLINES)
assert not problems, problems

states, vm = panel_states(SRC)
assert len(states) == 11
for i, state in enumerate(states):
    faces = state.faces
    assert len(faces) == EXPECTED_FACES[i], (i, len(faces))
    total = sum(poly_area(f.folded) for f in faces)
    assert abs(total - 10000) < 1e-9, (i, total)
    footprint = union_area([f.folded for f in faces])
    assert abs(footprint - EXPECTED_FOOTPRINT[i]) < 1e-6, (i, footprint)
    print(f"panel {i+1}: faces={len(faces)} face-area={total:.1f} "
          f"footprint={footprint:.1f} outline-area={poly_area(OUTLINES[i]):.1f}")

# labels: auto-numbered 1-11, unique, reference steps in order
labels = [panel_label(i) for i in range(len(LABELS))]
assert len(set(labels)) == 11, labels
assert [int(l.split(".")[0]) for l in labels] == list(range(1, 12)), labels
assert [ref for ref, _ in LABELS] == [1, 2, 2, 3, 3, 4, 4, 5, 6, 7, 7]
print("panel labels unique, auto-numbered 1-11:", labels[-3:])

# panel semantics: every panel except the last is an operation panel
# carrying arrows on the pre-operation shape; the last is the result
for i, entry in enumerate(vm.history):
    if i < 10:
        assert entry[2], (i, entry)
    else:
        assert not entry[2], entry
# tuck arrow is a mountain fold (behind), all others valley
kinds = [a[2] for e in vm.history if e[2]
         for a in (e[2] if isinstance(e[2], list) else [e[2]])]
assert kinds == ["VALLEY"] * 9 + ["MOUNTAIN"], kinds
print("panel semantics OK: 10 operation panels + final result, "
      "tuck is mountain")

def _disp(pt):
    """Internal -> display coordinates (rotate +45 about centre)."""
    x, y = pt[0] - 50.0, pt[1] - 50.0
    c = math.sqrt(0.5)
    return (x * c - y * c, x * c + y * c)

# diamond after step 2 (panel 4): display top (0,0), sides
# (+-35.36,-35.36), bottom point (0,-70.71); 4 layers average
pts4 = [_disp(p) for f in states[3].faces for p in f.folded]
assert abs(max(p[1] for p in pts4) - 0) < 1e-9
assert abs(min(p[1] for p in pts4) + 70.71067811865476) < 1e-9
assert abs(max(abs(p[0]) for p in pts4) - 35.35533905932738) < 1e-9
print("diamond OK: top (0,0), sides +-35.36, bottom (0,-70.71)")

# step 3 layer selection: after the left flap folds up (panel 5)
# the two remaining faces underneath are still whole 2500-area
# squares -- the back layers were NOT folded with the front bundle
assert [round(poly_area(f.folded)) for f in states[4].faces[:2]] == [2500, 2500]
# step 5 band: after the front layer folds up (panel 9) the back
# remaining face is still a whole square pointing down
assert round(poly_area(states[8].faces[0].folded)) == 2500
assert any(math.dist(p, (0, 0)) < 1e-9 for p in states[8].faces[0].folded)
print("layer selection OK: front bundles / front band layer only, "
      "back layers stay")

# horns (panel 8): tips at display (+-21.21,-7.07), outside the
# diamond's upper edges (the lines from (0,0) to (+-35.36,-35.36),
# i.e. |x| + ... above the edge means y > -|x| on the left/right)
pts8 = [_disp(p) for f in states[7].faces for p in f.folded]
for tip in [(-21.213203435596427, -7.0710678118654755),
            (21.213203435596427, -7.0710678118654755)]:
    assert any(math.dist(p, tip) < 1e-6 for p in pts8), tip
    assert tip[1] > -abs(tip[0])  # outside the upper slanted edge
print("horns OK: tips (+-21.21,-7.07) outside the upper edges, above band")

# final panel: flat bottom at display y=-35.36 (nothing below it),
# top point (0,0) remains, band top edge at y=-17.68 spanning
# x=-17.68..17.68, horns still out
pts11 = [_disp(p) for f in states[10].faces for p in f.folded]
assert abs(min(p[1] for p in pts11) + 35.35533905932738) < 1e-9
assert abs(max(p[1] for p in pts11) - 0) < 1e-9
for pt in [(-35.35533905932738, -35.35533905932738),
           (35.35533905932738, -35.35533905932738),
           (-17.67766952966369, -17.67766952966369),
           (17.67766952966369, -17.67766952966369)]:
    assert any(math.dist(p, pt) < 1e-6 for p in pts11), pt
print("final outline OK: flat bottom y=-35.36, band top y=-17.68, "
      "width 70.71")

# layer order at the band centre (display (0,-25), internal
# (32.5,32.5)): the tucked back point lies INSIDE the pocket --
# above the body/horn faces, below the front band faces, which
# are the topmost faces there.  The tucked tip reaches the top
# point of the diamond (internal (50,50)) inside the stack.
def _covering(state, pt):
    from engine2 import FaceState
    return [i for i, f in enumerate(state.faces)
            if FaceState._contains(f.folded, pt)]

cover = _covering(states[10], (32.5, 32.5))
band = cover[-2:]
tuck = cover[-3]
assert tuck == 14 and band == [15, 16], cover
assert any(math.dist(p, (50, 50)) < 1e-9
           for p in states[10].faces[tuck].folded)
# band faces are the front remaining region (orig quadrant x>50,y>50)
for i in band:
    cx = sum(p[0] for p in states[10].faces[i].orig) / len(states[10].faces[i].orig)
    cy = sum(p[1] for p in states[10].faces[i].orig) / len(states[10].faces[i].orig)
    assert cx > 50 and cy > 50, (i, cx, cy)
print(f"tuck OK: face {tuck} inside pocket under band faces {band} "
      f"at band centre, tip at top point")

# renderer: fixed scale, layer edge lines, dashed valley +
# dash-dot mountain creases, arrowheads
svg = render_svg(vm.history, cols=3, cell=240, rotate_deg=45,
                 labels=labels)
n_arrows = sum(len(e[2]) if isinstance(e[2], list) else (1 if e[2] else 0)
               for e in vm.history)
assert svg.count("<polygon") == (sum(EXPECTED_FACES)
                                 + sum(f - 1 for f in EXPECTED_FACES)
                                 + n_arrows), svg.count("<polygon")
assert 'stroke-dasharray="6,4"' in svg       # valley dashed
assert 'stroke-dasharray="10,3,2,3"' in svg  # mountain dash-dot
print("renderer OK: layer lines, valley dashed, mountain dash-dot")

# --- deliberately wrong fixtures must be rejected ---
# folding ALL layers for the band (back point included) is a
# different, wrong model: its outline/footprint must not match
WRONG_BAND = SRC.replace('"AT(10, 10):TOP1"', '"ALL"')
assert validate_source(WRONG_BAND, outlines=OUTLINES), \
    "all-layers band was accepted"
# tucking on TOP of the front instead of inside the pocket:
# layer order at the band centre must differ from the correct one
WRONG_TUCK = SRC.replace('"UNDER_TOP2"', '"TOP"')
_, vm_wrong = panel_states(WRONG_TUCK)
cover_wrong = _covering(vm_wrong.state, (32.5, 32.5))
top_wrong = vm_wrong.state.faces[cover_wrong[-1]]
cx = sum(p[0] for p in top_wrong.orig) / len(top_wrong.orig)
cy = sum(p[1] for p in top_wrong.orig) / len(top_wrong.orig)
# on top at the band centre is now the tucked back point
# (orig quadrant x<50,y<50), not the front band -- wrong order
assert cx < 50 and cy < 50, (cx, cy)
# a stretched face is rejected
stretched = [Face([(0, 0), (100, 0), (100, 100), (0, 100)],
                  (1.2, 0, 0, 1, 0, 0))]
assert any("not rigid" in p for p in validate_state(stretched))
# a leftover flap sticking out of the final outline is rejected
leftover = states[10].faces + [Face([(0, 0), (50, 0), (50, 50)],
                                    (1, 0, 0, 1, -60, 60))]
assert validate_state(leftover, outline=OUTLINES[10])
# an arrow starting in empty space is rejected
assert validate_arrow(((200, 200), (25, 25), "VALLEY"), states[10].faces)
# fold_selected refuses bad selections instead of tearing paper
for bad in ['fold_flap([[(0, 0), (25, 25)]], (0, 25), (25, 0), '
            '"AT(150, 150):TOP1", "TOP", VALLEY);',
            'fold_flap([[(0, 0), (25, 25)]], (0, 25), (25, 0), '
            '"ORIG_RECT(200, 200, 300, 300)", "TOP", VALLEY);',
            'fold_flap([[(0, 0), (25, 25)]], (0, 25), (25, 0), '
            '"SIDEWAYS", "TOP", VALLEY);']:
    try:
        run_source("paper(100);\n" + bad)
        raise AssertionError(f"fold_flap accepted {bad}")
    except Exception as e:
        assert "fold_selected" in str(e), e
print("wrong fixtures rejected: all-layers band, tuck on top, "
      "stretched face, leftover flap, empty-space arrow, bad layers")
print("all kabuto tests passed (reference steps 1-7, 11 panels)")
