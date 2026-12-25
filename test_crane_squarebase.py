"""Crane reference steps 1-13 (square base + petal + narrow + reverse) test.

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

_T = 70.71067811865476   # lifted petal tip coordinate
_A = 20.71067811865476   # kite crease endpoint on the closed-side edge
OUTLINES = [
    [(0, 0), (100, 0), (100, 100), (0, 100)],          # 1 sheet
    [(0, 0), (100, 0), (0, 100)],                      # 2 half triangle
    [(0, 0), (0, 100), (50, 50)],                      # 3 quarter triangle
    [(0, 100), (50, 50), (50, 0), (0, 0)],             # 4 square + triangle
    [(100, 0), (50, 50), (0, 50), (0, 0)],             # 5 turned over
    [(0, 0), (50, 0), (50, 50), (0, 50)],              # 6 square base
    [(0, 0), (50, 0), (50, 50), (0, 50)],              # 7 kite precrease
    [(0, 0), (50, 0), (50, 50), (0, 50)],              # 8 lift point
    # 9 petal done: tip T, crease ends A/B, back flap square corners
    [(_T, _T), (_A, 50), (0, 50), (0, 0), (50, 0), (50, _A)],
    # 10 turned over (mirrored, rotated back to vertical working pose)
    [(_T, _T), (_A, 50), (0, 50), (0, 0), (50, 0), (50, _A)],
    # 11 bird base: both petals done, narrow kite tip/crease-ends/open
    [(_T, _T), (_A, 50), (0, 0), (50, _A)],
    # 12a front flaps done: outline still bird base (back flap still wide)
    [(_T, _T), (_A, 50), (0, 0), (50, _A)],
    # 12b turn over (symbol only, no fold arrows)
    [(_T, _T), (_A, 50), (0, 0), (50, _A)],
    # 12c back flaps to centre: SAME wide bird-base outline as 12b,
    # carrying the inward arrows (operation panel = pre-state)
    [(_T, _T), (_A, 50), (0, 0), (50, _A)],
    # 12d back-fold result / inside-reverse operation panel: the
    # lower point is narrowed AND the upper triangle's lower
    # corners have folded in with it (each crease ends on the upper
    # edge, display (+-13.44, -3.15)); only the central part of the
    # upper thick triangle stays.  Outline = tip, crease tops on
    # the upper edges, crease crossings of the side-corner line,
    # lower point.  The side corners themselves are gone (folded
    # onto the centre line).
    [(_T, _T), (38.26834323650898, 57.27262301542023),
     (28.32272486752608, 42.38795325112868), (0, 0),
     (42.38795325112868, 28.32272486752608),
     (57.27262301542023, 38.26834323650898)],
    # 13 neck & tail done: ALL lower-point layers inside-reversed
    # diagonally up/out; downward legs vanish, W/crown silhouette.
    # Exact union boundary is self-touching (slivers), so no outline
    # polygon here; the W shape is asserted numerically below instead.
    None,
]
EXPECTED_FOOTPRINT = [10000, 5000, 2500, 3750, 3750, 2500,
                      2500, 2500, 3106.601717798, 3106.601717798, 2071.067811865,
                      2071.067811865, 2071.067811865, 2071.067811865, 1343.8055103230593, 1118.5751340360814]
EXPECTED_FACES = [1, 2, 4, 6, 6, 8, 8, 8, 14, 14, 20, 30, 30, 30, 40, 56]

problems = validate_source(SRC, outlines=OUTLINES)
assert not problems, problems

states, vm = panel_states(SRC)
assert len(states) == 16
for i, state in enumerate(states):
    faces = state.faces
    assert len(faces) == EXPECTED_FACES[i], (i, len(faces))
    total = sum(poly_area(f.folded) for f in faces)
    assert abs(total - 10000) < 1e-9, (i, total)
    footprint = union_area([f.folded for f in faces])
    assert abs(footprint - EXPECTED_FOOTPRINT[i]) < 1e-6, (i, footprint)
    print(f"panel {i+1}: faces={len(faces)} face-area={total:.1f} "
          f"footprint={footprint:.1f} outline-area="
          f"{poly_area(OUTLINES[i]) if OUTLINES[i] else float('nan'):.1f}")

# final square base: side 50, diagonal 100/sqrt(2), 4 layers per half,
# top faces are the BACK (white) side, as expected starting FRONT up
final = states[5].faces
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
leftover = states[5].faces + [Face([(0, 0), (50, 0), (50, 50)],
                                    (1, 0, 0, 1, -60, 60))]
assert validate_state(leftover, outline=OUTLINES[5])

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

# bird base (panel 11): narrow kite, tip-to-open distance = sheet diagonal
bird = states[10].faces
pts = [p for f in bird for p in f.folded]
assert abs(max(math.dist(p, q) for p in pts for q in pts) - 100) < 1e-6
print("bird base: tip-to-open = 100 (sheet diagonal)")

# renderer: one fixed scale, panel 1 twice as wide as panel 6 on screen
svg = render_svg(vm.history, cols=3, cell=240, rotate_deg=45,
                 labels=[f"{i+1}" for i in range(16)])
# faces + inset layer-edge outlines + arrowhead triangles + turn symbols
n_arrows = sum(len(e[2]) if isinstance(e[2], list) else (1 if e[2] else 0)
               for e in vm.history)
n_turn = sum(1 for e in vm.history if e[0] == "TURN_OVER")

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
                                 + n_arrows + n_turn), svg.count("<polygon")
assert 'stroke-dasharray="6,4"' in svg  # valley creases dashed
from crane_labels import panel_label
labels = [panel_label(i) for i in range(16)]
assert len(set(labels)) == 16, labels
assert [int(l.split(".")[0]) for l in labels] == list(range(1, 17)), labels
print("panel labels unique, auto-numbered 1-16:", labels[-4:])
# panel semantics: operation panel = pre-state + arrows, next = result.
# Panel 13 (idx12) turn over: symbol panel, no fold arrows.
# Panel 14 (idx13) back flaps: same wide outline as 13, inward arrows.
# Panel 15 (idx14) inside reverse: narrow outline, outward arrows.
# Panel 16 (idx15) result: neck/tail tips outside panel-15 outline.
assert vm.history[12][0] == "TURN_OVER" and not vm.history[12][2], vm.history[12]
assert EXPECTED_FOOTPRINT[12] == EXPECTED_FOOTPRINT[13] > EXPECTED_FOOTPRINT[14]
assert vm.history[13][2] and vm.history[14][2]
# panel 15 is the inside-reverse OPERATION panel: it must show the
# pre-operation shape (step 12 done: thick upper triangle, narrow
# lower point still pointing DOWN to y=-70.7) carrying the arrows,
# NOT the finished neck/tail shape.  Panel 16 is the result.
# Panel 16 silhouette in display coords (rotate +45 about centre):
# downward legs gone, neck/tail tips at (+-28.68, +20.25) -- on the
# circle around the base hinge (0, -20.71) with radius 50 at 55
# degrees, so the crease sits at the base of the point and no
# dangling stump hangs under the body (lowest point y=-23.66, just
# below the body bottom edge y=-20.71; the old (+-32, +10)
# destinations put the crease below the base and left a ribbon of
# leftover polygons at y=-27.4).  The central part of the upper
# thick triangle stays (tip at y=29.3, widest at the crease tops
# (+-13.44, -3.15) on the upper edges; the side corners themselves
# folded onto the centre line in step 12), so the centre mountain
# is thick and the neck/tail mountains thin.
def _disp(pt):
    x, y = pt[0] - 50.0, pt[1] - 50.0
    c = math.sqrt(0.5)
    return (x * c - y * c, x * c + y * c)
pts15 = [_disp(p) for f in states[14].faces for p in f.folded]
pts16 = [_disp(p) for f in states[15].faces for p in f.folded]
# panel 15 = pre-state: lower point down, no neck/tail tips yet,
# outline/footprint identical to the step-12-done outline above
assert min(p[1] for p in pts15) < -70
# widest points are the crease tops on the upper edges (+-13.44),
# NOT the old side corners (+-20.71): those folded to the centre
assert 13 < max(abs(p[0]) for p in pts15) < 14
assert abs(EXPECTED_FOOTPRINT[14] - poly_area(OUTLINES[14])) < 1e-6
# its arrows start at the downward tip and sweep outward (bend -1),
# with explicit crease segments across the base of the point
for arrow in vm.history[14][2]:
    assert math.dist(_disp(arrow[0]), (0.0, -70.71067811865476)) < 1e-6
    assert arrow[5] == -1
    for end in (arrow[3], arrow[4]):
        ex, ey = _disp(end)
        assert -24 < ey < -16 and abs(ex) < 11, (ex, ey)
# panel 16 = result: legs gone, no garbage below the body bottom
assert -24 < min(p[1] for p in pts16) < -20.71, min(p[1] for p in pts16)
for tip in [(-28.678821817552308, 20.246924095794828),
            (28.678821817552308, 20.246924095794828)]:
    assert any(math.dist(p, tip) < 1e-6 for p in pts16), tip
    # tips on the hinge circle: |tip - (0,-20.71)| == |src - hinge|
    assert abs(math.dist(tip, (0.0, -20.71067811865476)) - 50.0) < 1e-6
assert max(p[0] for p in pts16) > 28 and min(p[0] for p in pts16) < -28
assert abs(max(p[1] for p in pts16) - 29.28932188134524) < 1e-6
# layer order: the topmost faces are the step-12 folded-in flap
# pieces (containing the landing point (0, -16.59) on the centre
# line), not the staying base pieces of the reversed points
# (those used to draw a bowtie/ribbon over the bottom of the body)
for f in states[15].faces[-2:]:
    assert any(math.dist(_disp(p), (0.0, -16.591068104035045)) < 1e-6
               for p in f.folded), f.folded
print("panels 15/16 OK: 15 pre-state legs-down + outward arrows, "
      "16 legs gone, tips (+-28.68,+20.25), lowest y=-23.66")

# --- step 12 geometry: upper half thick, lower half narrow ---
# Covered x-intervals of the union at a display height y.
def _intervals(state, y):
    iv = []
    for f in state.faces:
        poly = [_disp(p) for p in f.folded]
        xs = []
        for i in range(len(poly)):
            x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % len(poly)]
            if (y1 - y) * (y2 - y) < 0:
                xs.append(x1 + (x2 - x1) * (y - y1) / (y2 - y1))
        if len(xs) >= 2:
            iv.append((min(xs), max(xs)))
    iv.sort(); merged = []
    for a, b in iv:
        if merged and a <= merged[-1][1] + 1e-9:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged

# panel 15 (step 12 done): width in the upper thick triangle
# (y=-10) is still well over the width below (y=-30, narrowed
# lower point), even though the upper triangle's lower corners
# folded in with the flap.  The side corners (+-20.71, -20.71)
# are GONE from panels 15/16 (folded onto the centre line); the
# crease tops on the upper edges (+-13.44, -3.15) are the widest
# points instead.
w_upper = _intervals(states[14], -10)[0]
w_lower = _intervals(states[14], -30)[0]
assert abs((w_upper[1] - w_upper[0]) - 24.15) < 0.01, w_upper
assert abs((w_lower[1] - w_lower[0]) - 16.20) < 0.01, w_lower
assert (w_upper[1] - w_upper[0]) > 1.4 * (w_lower[1] - w_lower[0])
for corner in [(-20.71067811865476, -20.71067811865476),
               (20.71067811865476, -20.71067811865476)]:
    assert not any(math.dist(p, corner) < 1e-6 for p in pts15), corner
    assert not any(math.dist(p, corner) < 1e-6 for p in pts16), corner
for top in [(-13.438055103234525, -3.15301300080052),
            (13.438055103234525, -3.15301300080052)]:
    assert any(math.dist(p, top) < 1e-6 for p in pts15), top
    assert any(math.dist(p, top) < 1e-6 for p in pts16), top
print(f"step 12 OK: upper width {w_upper[1]-w_upper[0]:.2f} > "
      f"lower width {w_lower[1]-w_lower[0]:.2f}, side corners folded in, "
      f"crease tops (+-13.44,-3.15) widest")

# --- step 12 flap includes the red-marked pieces ---
# The user marked the small triangles just above the side-corner
# line: they fold in together with the lower point, because each
# crease ends on the UPPER edge, not on the side-corner line.
# (a) drawn creases on panels 11/14 run bottom -> upper edge,
#     crossing the side-corner line (display y=-20.71) and ending
#     at y=-3.15, well above it
for panel in (10, 13):
    for arrow in vm.history[panel][2]:
        ends = sorted((_disp(arrow[3]), _disp(arrow[4])),
                      key=lambda p: p[1])
        assert math.dist(ends[0], (0.0, -70.71067811865476)) < 1e-6, ends
        assert abs(abs(ends[1][0]) - 13.438055103234525) < 1e-6, ends
        assert abs(ends[1][1] - (-3.15301300080052)) < 1e-6, ends
# (b) after the front fold (panel 12), moved pieces containing the
#     landing point (0, -16.59) include pieces reaching up to the
#     crease tops (+-13.44, -3.15) -- the folded-in upper corners
#     -- and pieces through (+-11.73, -11.73), the folded-in small
#     triangles above the side-corner line.  If only the lower
#     faces moved (the old bug), no moved piece would reach above
#     y=-11.73.
moved12 = [f for f in states[11].faces
           if any(math.dist(_disp(p), (0.0, -16.591068104035045)) < 1e-6
                  for p in f.folded)]
assert len(moved12) == 10, len(moved12)
assert max(_disp(p)[1] for f in moved12 for p in f.folded) > -3.2
for pt in [(-13.438055103234525, -3.15301300080052),
           (13.438055103234525, -3.15301300080052),
           (-11.731656763, -11.731656763),
           (11.731656763, -11.731656763)]:
    assert any(math.dist(_disp(p), pt) < 1e-6
               for f in moved12 for p in f.folded), pt
print("step 12 flap OK: creases end on upper edges (y=-3.15), "
      "small triangles above side-corner line fold in with flap")

# panel 16: three mountains at y=0 -- thin neck, THICK centre body,
# thin tail.  The centre interval must be far wider than each side.
iv16 = _intervals(states[15], 0)
assert len(iv16) == 3, iv16
widths16 = [b - a for a, b in iv16]
assert widths16[1] > 4 * widths16[0] and widths16[1] > 4 * widths16[2], widths16
print(f"panel 16 three mountains OK: neck {widths16[0]:.2f}, "
      f"centre {widths16[1]:.2f}, tail {widths16[2]:.2f}")

# narrow_lower_point refuses non-bird-base geometry and re-narrowing
for bad_args in [((0, 50), (50, 20.71067811865476), (0, 0), (_T, _T), "FRONT"),
                 ((_A, 50), (50, _A), (0, 0), (_T, _T), "TOP_HALF"),
                 ((_A, 50), (50, _A), (0, 0), (_T, _T), "SIDEWAYS")]:
    try:
        states[10].narrow_lower_point(*bad_args)
        raise AssertionError(f"narrow_lower accepted {bad_args}")
    except ValueError:
        pass
try:
    states[14].narrow_lower_point((_A, 50), (50, _A), (0, 0), (_T, _T), "ALL")
    raise AssertionError("narrow_lower re-narrowed an already narrow point")
except ValueError:
    pass
print("narrow_lower_point rejects bad geometry / re-narrowing")
# reverse_points groups by point identity: two split points at the
# tip need exactly two destinations, and a point that does not
# exist is refused (no tearing a point in half by centroid side)
assert len(states[14].point_groups((0, 0))) == 2
for bad_dsts in [[(44.0, 84.6)], [(44.0, 84.6), (84.6, 44.0), (50.0, 90.0)]]:
    try:
        states[14].reverse_points((0, 0), bad_dsts)
        raise AssertionError(f"reverse_points accepted {bad_dsts}")
    except ValueError:
        pass
try:
    states[14].reverse_points((25, 25), [(44.0, 84.6), (84.6, 44.0)])
    raise AssertionError("reverse_points accepted a non-existent point")
except ValueError:
    pass
print("reverse_points rejects wrong destination count / missing point")
print("panel semantics OK: 13 turn-over only, 14 wide+inward, "
      "15 narrow+outward, 16 neck/tail done")
print("all crane tests passed (steps 1-13, 16 panels)")
