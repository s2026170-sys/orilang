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
import re

from compiler import run_source
from engine2 import Face
from kabuto_labels import LABELS, panel_label
from orilang import render_svg, visible_face_edges
from validate import (panel_states, poly_area, union_area, validate_arrow,
                      validate_source, validate_state)

SRC = pathlib.Path("examples/kabuto.ori2").read_text()

_H = 100 / 3            # horn crease endpoint (1/3 down outer edge)
_X = 150 / 7            # horn edge crossing the diamond outline
OUTLINES = [
    [(0, 0), (100, 0), (100, 100), (0, 100)],        # 1 sheet
    [(0, 0), (100, 0), (0, 100)],                    # 2 triangle
    [(0, 0), (100, 0), (50, 50), (0, 50)],           # 3 left corner done
    [(0, 0), (50, 0), (50, 50), (0, 50)],            # 4 diamond
    [(0, 0), (50, 0), (50, 50), (0, 50)],            # 5 left flap up
    [(0, 0), (50, 0), (50, 50), (0, 50)],            # 6 both flaps up
    # 7 left horn (whole upper-quarter flap) protrudes past the
    # diamond's upper edge, tip internal (20,60)
    [(0, 0), (50, 0), (50, 50), (_H, 50), (20, 60), (_X, 50), (0, 50)],
    # 8 both horns, tips internal (20,60) and (60,20)
    [(0, 0), (50, 0), (50, _X), (60, 20), (50, _H), (50, 50),
     (_H, 50), (20, 60), (_X, 50), (0, 50)],
    # 9 band first fold: outline unchanged (back point still down)
    [(0, 0), (50, 0), (50, _X), (60, 20), (50, _H), (50, 50),
     (_H, 50), (20, 60), (_X, 50), (0, 50)],
    # 10 band done: outline unchanged, back point still down
    [(0, 0), (50, 0), (50, _X), (60, 20), (50, _H), (50, 50),
     (_H, 50), (20, 60), (_X, 50), (0, 50)],
    # 11 tucked: bottom point gone, flat bottom edge (0,50)-(50,0)
    [(0, 50), (_X, 50), (20, 60), (_H, 50), (50, 50), (50, _H),
     (60, 20), (50, _X), (50, 0)],
]
EXPECTED_FOOTPRINT = [10000, 5000, 3750, 2500, 2500, 2500,
                      2500 + 1250 / 21, 2500 + 2500 / 21,
                      2500 + 2500 / 21, 2500 + 2500 / 21,
                      1250 + 2500 / 21]
EXPECTED_FACES = [1, 2, 4, 6, 8, 10, 12, 14, 15, 17, 18]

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
# tuck arrow is a TUCK (head stops at the pocket mouth, hidden
# tip dashed inside), all others valley
kinds = [a[2] for e in vm.history if e[2]
         for a in (e[2] if isinstance(e[2], list) else [e[2]])]
assert kinds == ["VALLEY"] * 9 + ["TUCK"], kinds
tuck_arrow = vm.history[9][2][0]
# head at the pocket mouth (internal (25,25) = band bottom centre),
# NOT at the hidden tip (50,50); hidden tip carried separately
assert tuck_arrow[0] == (0.0, 0.0) and tuck_arrow[1] == (25.0, 25.0), tuck_arrow
assert tuck_arrow[6] == (50.0, 50.0), tuck_arrow
print("panel semantics OK: 10 operation panels + final result, "
      "tuck arrow stops at pocket mouth (25,25), hidden tip (50,50)")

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

# horns (panel 8): the whole upper-quarter flaps fold out, tips
# at display (+-28.28,-14.14) -- big horizontal triangles like
# the real model, outside the diamond's upper edges, tips wider
# than the band's top corners (+-26.52) and well above the band
pts8 = [_disp(p) for f in states[7].faces for p in f.folded]
for tip in [(-28.284271247461902, -14.142135623730951),
            (28.284271247461902, -14.142135623730951)]:
    assert any(math.dist(p, tip) < 1e-6 for p in pts8), tip
    assert tip[1] > -abs(tip[0])  # outside the upper slanted edge
    assert abs(tip[0]) > 26.51650429449553  # past band top corner
    assert abs(tip[0]) >= 0.8 * 35.35533905932738 - 1e-9  # near band ends
# each horn bundle is two 208.3-area faces (not a small tip)
assert [round(poly_area(f.folded), 1) for f in states[7].faces[-4:]] == \
    [208.3, 208.3, 208.3, 208.3]
print("horns OK: tips (+-28.28,-14.14), big triangles past the "
      "band top corners, above the band")

# final panel: flat bottom at display y=-35.36 (nothing below it),
# top point (0,0) remains, band top edge at y=-26.52 spanning
# x=-26.52..26.52, white centre triangle apex (0,-17.68) standing
# above the band, horns still out -- three mountains (left horn,
# centre peak, right horn) over a wide band, as in the photo
pts11 = [_disp(p) for f in states[10].faces for p in f.folded]
assert abs(min(p[1] for p in pts11) + 35.35533905932738) < 1e-9
assert abs(max(p[1] for p in pts11) - 0) < 1e-9
for pt in [(-35.35533905932738, -35.35533905932738),
           (35.35533905932738, -35.35533905932738),
           (-26.51650429449553, -26.51650429449553),
           (26.51650429449553, -26.51650429449553),
           (0.0, -17.67766952966369),
           (-28.284271247461902, -14.142135623730951),
           (28.284271247461902, -14.142135623730951)]:
    assert any(math.dist(p, pt) < 1e-6 for p in pts11), pt
print("final outline OK: flat bottom y=-35.36, band top y=-26.52, "
      "white triangle apex y=-17.68, width 70.71")

# colours (photo: blue body/horns, white band + white centre
# triangle): the sheet starts white side up (BACK), FRONT is the
# coloured side.  Sample the visible top face at display points.
assert states[0].faces[0].side == "BACK"
def _covering(state, pt):
    from engine2 import FaceState
    return [i for i, f in enumerate(state.faces)
            if FaceState._contains(f.folded, pt)]

def _top_side(dx, dy):
    r = math.sqrt(2)
    pt = (50 + (dx + dy) * r / 2, 50 + (dy - dx) * r / 2)
    cov = _covering(states[10], pt)
    assert cov, (dx, dy)
    return states[10].faces[cov[-1]].side

assert _top_side(0, -6) == "FRONT"      # centre peak: coloured
assert _top_side(-20, -18) == "FRONT"   # left horn: coloured
assert _top_side(20, -18) == "FRONT"    # right horn: coloured
assert _top_side(0, -20) == "BACK"      # white centre triangle
assert _top_side(0, -30) == "BACK"      # band: white
assert _top_side(-28, -33) == "BACK"    # band corner: white
print("colours OK: blue body/horns/peak, white band and centre "
      "triangle (white side up start)")

# layer order at the band centre (display (0,-30)): the tucked
# back point lies INSIDE the pocket -- below the white centre
# triangle and the band faces, which are topmost there, and
# immediately above the pocket back wall (face 1, the body face
# the band flap is hinged to in the original sheet).  It is also
# below the centre-peak faces (3-6): defining the back wall as
# the topmost face covering the pocket interior put the tucked
# piece in front of the peak and covered its centre seam, so
# the line that exists on the real model vanished from panel 11.
# The tucked tip reaches the top point of the diamond (internal
# (50,50)) inside the stack, behind the white triangle.
r = math.sqrt(2)
cover = _covering(states[10], (50 - 30 * r / 2, 50 - 30 * r / 2))
assert cover == [0, 1, 2, 3, 4, 5, 6, 15, 16, 17], cover
tuck, white_tri, band = cover[2], cover[-3], cover[-1]
assert tuck == 2 and cover[cover.index(tuck) - 1] == 1  # above back wall
assert all(i > tuck for i in (3, 4, 5, 6))  # peak faces in front

# REGRESSION (front parts must not go to the back): inserting the
# tucked piece immediately below the pocket front wall jumped it
# over the horn faces (below the band in stack order), covering
# the horns in the final panel.  The pocket-interior rule keeps
# every staying face above the back wall in front of the tucked
# piece: horns (panel-10 faces 10-13) are panel-11 faces 11-14,
# all above the tucked piece, and the staying faces keep their
# exact relative order (panel-11 faces 1 and 3-17 are panel-10
# faces 1-16, by side + orig centroid signature).
def _sig(f):
    return (f.side,
            round(sum(p[0] for p in f.orig) / len(f.orig), 6),
            round(sum(p[1] for p in f.orig) / len(f.orig), 6))
assert [_sig(f) for f in states[10].faces[1:2]] + \
       [_sig(f) for f in states[10].faces[3:]] == \
       [_sig(f) for f in states[9].faces[1:]]
horn_idx = [i for i, f in enumerate(states[10].faces)
            if any(math.dist(p, (20, 60)) < 1e-9 or
                   math.dist(p, (60, 20)) < 1e-9 for p in f.folded)]
assert horn_idx == [11, 12, 13, 14], horn_idx
assert all(i > tuck for i in horn_idx)
# where a horn overlaps the central body, the horn is the visible
# top face (coloured), not the tucked piece behind it
for dx in (-20, 20):
    pt = (50 + (dx - 18) * r / 2, 50 + (-18 - dx) * r / 2)
    cov = _covering(states[10], pt)
    assert cov[-1] in horn_idx, (dx, cov)
    assert states[10].faces[cov[-1]].side == "FRONT"
print("front stays front OK: horns above tucked piece, staying "
      "relative order unchanged, horns visible over central body")
assert any(math.dist(p, (50, 50)) < 1e-9
           for p in states[10].faces[tuck].folded)
# band/white-triangle faces are the front remaining region
# (orig quadrant x<50,y>50, white side up start)
for i in (white_tri, band):
    cx = sum(p[0] for p in states[10].faces[i].orig) / len(states[10].faces[i].orig)
    cy = sum(p[1] for p in states[10].faces[i].orig) / len(states[10].faces[i].orig)
    assert cx < 50 and cy > 50, (i, cx, cy)
print(f"tuck OK: face {tuck} inside pocket under white triangle "
      f"{white_tri} and band {band}, tip at top point")

# renderer: fixed scale, layer edge lines, dashed valley +
# dash-dot mountain creases, arrowheads
svg = render_svg(vm.history, cols=3, cell=240, rotate_deg=45,
                 labels=labels)
n_arrows = sum(len(e[2]) if isinstance(e[2], list) else (1 if e[2] else 0)
               for e in vm.history)

# visible pieces (partial order, SPEC section 19) partition each
# panel footprint; SVG polygons = pieces + inset layer lines +
# arrowheads (+ turn symbols where present)
from layer_order import poly_area as _piece_area, visible_pieces
_scale = (240 - 56) / 141.4213562373095
_n_pieces = _n_insets = 0
for _entry in vm.history:
    _st = _entry[1]
    _pieces = visible_pieces([l.poly for l in _st.layers],
                             _st.relations)
    _foot = union_area([l.poly for l in _st.layers])
    assert abs(sum(_piece_area(pc) for _i, pc, _d, _b in _pieces)
               - _foot) < 1e-6, (_entry[0], _foot)
    _n_pieces += len(_pieces)
    for _i, _pc, _d, _below in _pieces:
        if _below:
            _gx = sum(p[0] for p in _pc) / len(_pc)
            _gy = sum(p[1] for p in _pc) / len(_pc)
            if min(math.hypot(_gx - x, _gy - y)
                   for x, y in _pc) * _scale > 7.0:
                _n_insets += 1
assert svg.count("<polygon") == (_n_pieces + _n_insets
                                 + n_arrows), svg.count("<polygon")
assert 'stroke-dasharray="6,4"' in svg       # valley dashed
assert 'stroke-dasharray="10,3,2,3"' in svg  # mountain dash-dot
# REGRESSION (centre seam of the finished peak): panel 11 must
# show the vertical line down the middle of the blue peak, from
# the apex (display (0,0)) to the white triangle apex (display
# (0,-17.68)) -- internal segment (50,50)-(37.5,37.5).  It was
# missing because the tucked piece covered the peak faces, and
# because a higher face's fill can paint over a visible seam.
# The visible-edge pass must contain that segment, and the SVG
# must draw it as a vertical line in panel 11 (cell origin
# (240,720), centre x=360, scale=(240-56)/141.42, apex screen
# y=720+120+14-17.68*scale, white apex 17.68*scale lower).
segs = visible_face_edges([f.folded for f in states[10].faces],
                          states[10].layer_relations)
def _has_seg(p, q):
    return any((math.dist(s[0], p) < 1e-6 and math.dist(s[1], q) < 1e-6) or
               (math.dist(s[0], q) < 1e-6 and math.dist(s[1], p) < 1e-6)
               for s in segs)
assert _has_seg((50, 50), (37.5, 37.5)), segs
_scale = (240 - 56) / 141.4213562373095
_apex_y = 720 + 120 + 14 - 17.67766952966369 * _scale
_white_y = _apex_y + 17.67766952966369 * _scale
_lines = [(float(a), float(b), float(c), float(d)) for a, b, c, d in
          re.findall(r'<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" '
                     r'y2="([\d.]+)" stroke="#222"', svg)]
assert any(abs(x1 - 360) < 0.2 and abs(x2 - 360) < 0.2 and
           abs(min(y1, y2) - _apex_y) < 0.2 and
           abs(max(y1, y2) - _white_y) < 0.2
           for x1, y1, x2, y2 in _lines), _lines[-20:]
print("renderer OK: layer lines, valley dashed, mountain dash-dot, "
      "visible centre seam in panel 11")

# --- deliberately wrong fixtures must be rejected ---
# folding ALL layers for the band (back point included) is a
# different, wrong model: its outline/footprint must not match
WRONG_BAND = SRC.replace('front_at((10, 10), 1)', '"ALL"')
assert validate_source(WRONG_BAND, outlines=OUTLINES), \
    "all-layers band was accepted"
# tuck_into_pocket refuses nonsense instead of tucking into air:
# pocket = the moving region itself, dst not where the crease
# reflection puts the tip, and a pocket the path never enters
for wrong, why in [
        (SRC.replace('front_at((31.25, 31.25), 3)',
                     'orig_rect(50, 0, 100, 50)'), "pocket is moving part"),
        (SRC.replace("tuck_into_pocket((0, 0), (50, 50)",
                     "tuck_into_pocket((0, 0), (40, 40)"), "dst not reflection"),
        (SRC.replace('front_at((31.25, 31.25), 3)',
                     'front_at((20, 60), 1)'), "path misses pocket")]:
    try:
        run_source(wrong)
        raise AssertionError(f"tuck_into_pocket accepted: {why}")
    except Exception as e:
        assert "tuck_into_pocket" in str(e), (why, e)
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
print("wrong fixtures rejected: all-layers band, bad tuck, "
      "stretched face, leftover flap, empty-space arrow, bad layers, bad tuck")
print("all kabuto tests passed (reference steps 1-7, 11 panels)")
