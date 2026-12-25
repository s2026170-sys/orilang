"""Wani 2 (crocodile 2) steps 1-23 (17-18 combined), examples/wani.ori2.

Steps 4 and 5 are local pocket squashes written as refold.
They are the case that exposed the old refold layer-order
derivation: place TOP (step 4) / BOTTOM (step 5) orders the
moved faces against the staying faces and gives the reference
top colours, but the order *among* the moved faces was left
to a same-depth tie-break, which put the BACK component over
the FRONT component.  That made the step-4 diagonal fold
valley against its mountain precrease (Maekawa M=2 V=2 F=3
at orig vertex (75,75)) and left the folded-down top band
between the walls of the new diagonal hinge (pocket
crossing); step 5 likewise folded the y=75 segment mountain
against its valley precrease (M=4 V=0 F=3).

The derivation now orders moved faces by hinge contact
(SPEC section 22): bundle/wall rule, pocket axiom (a face
crossing a folded hinge segment cannot lie between its
walls, so the top band landing above the staying wall also
lands above the moved wall), depth inside the moved
assembly, then recorded crease contact for same-depth pairs
(the diagonal and the y=75 segment fold shut the way they
were precreased).  Every panel must pass every crease_check
item, and the result shown in the reference step-6 diagram
must have the left square and the top/bottom bands FRONT
(green) with the white square BACK.

Step 7 is not a petal fold of the outer+inner walls: the
side corner N=(50,75) is material orig (50,75), which
cannot land on the petal landing point M while the white
square stays (distance to the material point at (100,0)
would grow from 90.14 to 95.71), and the outer wall's B
corner orig (50,100) cannot land on the tip T either.  The
tip is the sheet corner orig (100,100): the under-layer
square orig (75,75)-(100,100) flips its central triangle
across the link line to T-Qup-Qlow, its side triangles
fold under the tip, and the outer/lower side triangles
they are hinged to fold in under the east half of the
kite -- four gusset triangles, everything else staying.
That is one refold with seven toggles, place BOTTOM, and
explicit above pairs naming the central halves over their
side gussets, the weave hinge-graph depth alone orders
the other way (SPEC sections 22-23).  The step-8 diagram
outline T-Qup-(100,75)-(100,0)-(25,0)-Qlow, green
point/bands and white east square are pinned below, as is
the uniqueness of BOTTOM+above for those colours.
"""
import pathlib

from crease_check import check_state
from validate import panel_records, validate_source

HERE = pathlib.Path(__file__).parent
src = (HERE / "examples" / "wani.ori2").read_text(encoding="utf-8")

assert validate_source(src) == []
panels, _vm = panel_records(src)
assert [p.name for p in panels] == [
    "PAPER", "GROUP", "FOLD_FLAP", "PRECREASE", "GROUP",
    "REFOLD", "GROUP", "GROUP", "GROUP", "GROUP",
    "FOLD_FLAP", "FOLD_FLAP", "PRECREASE", "GROUP",
    "GROUP", "FOLD_FLAP", "PRECREASE", "GROUP", "GROUP",
    "TURN_OVER", "FOLD_FLAP", "FOLD_FLAP",
    "TURN_OVER"], [p.name for p in panels]

# every panel, every check item, zero -- no exceptions pinned
for idx, panel in enumerate(panels):
    result = check_state(panel.state)
    bad = {k: [v.message for v in vs]
           for k, vs in result.items() if vs}
    assert not bad, f"panel {idx} ({panel.name}): {bad}"
print("wani steps 1-23: all panels, all crease_check items zero")


def top_side(state, pt):
    top = state.topmost_at(pt)
    assert top is not None, pt
    return state.faces[top].side


def stack_sides(state, pt):
    return [state.faces[i].side for i in state.stack_at(pt)]


# Step 4 result: the squashed square and the pointy flap to
# its left are FRONT on top (the diagonal folds mountain, as
# precreased, so the FRONT triangle stays over the BACK one),
# and the folded-down top band is the top layer of the square
# -- above both walls of the new diagonal hinge, not between
# them.
step4 = panels[4].state
assert top_side(step4, (12.5, 57)) == "FRONT"      # left flap
assert top_side(step4, (37.5, 68)) == "FRONT"      # square, upper
assert top_side(step4, (37.5, 57)) == "FRONT"      # square, lower
assert stack_sides(step4, (37.5, 57)) == [
    "BACK", "FRONT", "BACK", "FRONT"]
assert top_side(step4, (62.5, 62.5)) == "FRONT"    # top band
assert top_side(step4, (62.5, 37.5)) == "BACK"     # white square

# Step 5 result, as drawn in reference step 6: left square
# and top/bottom bands FRONT, white square BACK.  The flap
# folded back under the square keeps the y=75 segment valley
# as precreased: in the square's upper triangle the BACK
# triangle lies over the FRONT triangle that flipped under
# it, both under the staying layers.
step5 = panels[5].state
for pt in [(37.5, 68), (37.5, 57),          # left square
           (62.5, 62.5), (87.5, 62.5),      # top band
           (37.5, 37.5), (37.5, 12.5)]:     # bottom band / strip
    assert top_side(step5, pt) == "FRONT", pt
for pt in [(62.5, 37.5), (87.5, 37.5),
           (62.5, 12.5), (87.5, 12.5)]:     # white square
    assert top_side(step5, pt) == "BACK", pt
assert stack_sides(step5, (37.5, 68)) == [
    "FRONT", "BACK", "BACK", "FRONT"]
assert stack_sides(step5, (37.5, 57)) == [
    "BACK", "BACK", "FRONT", "FRONT"]
print("wani step 4/5: top colours and layer stacks match")

# The place combination is not decoration: TOP then BOTTOM is
# the only one of the four that gives both the reference
# colours and a clean crease check.  (The other three either
# show BACK on the left square / top band or break Maekawa
# at orig vertex (75,75) in the step-5 panel.)
for place4 in ("TOP", "BOTTOM"):
    for place5 in ("TOP", "BOTTOM"):
        if (place4, place5) == ("TOP", "BOTTOM"):
            continue
        variant = src.replace("VALLEY, TOP)", f"VALLEY, {place4})") \
                     .replace("VALLEY, BOTTOM)",
                              f"VALLEY, {place5})")
        vpanels, _ = panel_records(variant)
        vstate = vpanels[5].state
        colours_ok = (
            top_side(vstate, (37.5, 68)) == "FRONT"
            and top_side(vstate, (62.5, 62.5)) == "FRONT"
            and top_side(vstate, (62.5, 37.5)) == "BACK")
        clean = all(not vs for vs in check_state(vstate).values())
        assert not (colours_ok and clean), (place4, place5)
print("wani: TOP/BOTTOM is the unique clean place combination")

# Step 6: precrease the left square's outer+inner walls for
# the petal fold.  The arrows land on the step-5 panel (the
# pre-operation shape): both side corners fold to the axis
# landing point M, the drawn crease segments are the fan
# creases B-Qup / B-Qlow clipped to the named walls (they do
# not run on across the bands/white square), and the link
# crease Qlow-Qup is a CREASE-only annotation with no arrow
# along it.  The result panel is unchanged in outline and
# colours (precreases only split faces).
M = (32.32233047033631, 67.67766952966369)
Qup = (39.64466094067262, 75.0)
Qlow = (25.0, 60.35533905932738)
arrows6 = panels[5].arrow
assert [(a[0], a[1], a[2]) for a in arrows6] == [
    ((50.0, 75.0), M, "VALLEY"),
    ((25.0, 50.0), M, "VALLEY"),
    (Qup, Qlow, "CREASE")], arrows6
assert (arrows6[0][3], arrows6[0][4]) == (Qup, (50.0, 50.0))
assert (arrows6[1][3], arrows6[1][4]) == ((50.0, 50.0), Qlow)
step6 = panels[6].state
for pt in [(37.5, 68), (37.5, 57), (62.5, 62.5), (37.5, 37.5)]:
    assert top_side(step6, pt) == "FRONT", pt
for pt in [(62.5, 37.5), (87.5, 37.5)]:
    assert top_side(step6, pt) == "BACK", pt
print("wani step 6: precrease arrows/creases and colours match")

# Step 7 is not a petal fold of the walls, and that stays
# pinned: from the step-6 state, rewriting only the walls
# tears the hinge to the attached band/gusset faces.  The
# executable step 7 below is the gusset refold instead;
# weakening the tear or bent-hinge checks to make the petal
# form pass would not be acceptable (SPEC section 23).
src6 = src.split("# 7: open the pocket")[0]
petal7 = src6 + (
    "petal_fold((25, 75), (50, 50), (25, 50), (50, 75), walls);\n")
try:
    panel_records(petal7)
except Exception as exc:  # noqa: BLE001 - message is the point
    assert "would tear" in str(exc), exc
else:
    raise AssertionError(
        "step 7 petal_fold unexpectedly succeeded; "
        "update SPEC section 23 and this test")
print("wani step 7: petal_fold of the walls still tears "
      "(the gusset refold below is the real step)")

# Step 7 result, as drawn in reference step 8: outline
# T-Qup-(100,75)-(100,0)-(25,0)-Qlow, green (FRONT) point
# and bands, white (BACK) east square.  The arrow on the
# step-6 panel is the sheet corner orig (100,100), folded
# at B=(50,50) before the step, travelling to the tip T;
# the drawn crease is the link segment M-Qlow.
import math

T = (14.64466094067263, 85.35533905932738)
arrows7 = panels[6].arrow
assert [(a[0], a[1], a[2]) for a in arrows7] == [
    ((50.0, 50.0), T, "VALLEY")], arrows7
assert (arrows7[0][3], arrows7[0][4]) == (M, Qlow)
step7 = panels[7].state
OUTLINE = [T, Qup, (100, 75), (100, 0), (25, 0), Qlow]


def in_outline(pt):
    x, y = pt
    inside = False
    for i in range(len(OUTLINE)):
        x1, y1 = OUTLINE[i]
        x2, y2 = OUTLINE[(i + 1) % len(OUTLINE)]
        if (abs((x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)) < 1e-7
                and min(x1, x2) - 1e-7 <= x <= max(x1, x2) + 1e-7
                and min(y1, y2) - 1e-7 <= y <= max(y1, y2) + 1e-7):
            return True
        if (y1 > y) != (y2 > y) and \
                x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


# no face vertex outside the outline, the tip is attained,
# and a sample grid inside the outline is fully covered
verts = [v for f in step7.faces for v in f.folded]
assert all(in_outline(v) for v in verts)
assert any(math.dist(v, T) < 1e-9 for v in verts)
for gx in [i * 2.5 + 1.25 for i in range(40)]:
    for gy in [i * 2.5 + 1.25 for i in range(40)]:
        if in_outline((gx, gy)):
            assert step7.topmost_at((gx, gy)) is not None, (gx, gy)
for pt in [(20, 80), (26.4, 73.6), (38.2, 61.8),   # point / kite
           (45, 70), (30, 55),                    # side triangles
           (75, 62.5), (87.5, 62.5),              # north band
           (37.5, 37.5), (37.5, 12.5)]:           # south band
    assert top_side(step7, pt) == "FRONT", pt
for pt in [(62.5, 37.5), (87.5, 37.5),
           (62.5, 12.5), (87.5, 12.5)]:           # white square
    assert top_side(step7, pt) == "BACK", pt
# the tip's top face is the sheet corner orig (100,100),
# not a wall corner: its original polygon contains it
tip_top = step7.faces[step7.topmost_at((20, 80))]
assert any(math.dist(v, (100, 100)) < 1e-9
           for v in tip_top.orig), tip_top.orig
# side corners stay: every face incident to material
# orig (50,75) still maps it to N=(50,75), and every face
# incident to orig (75,50) still maps it to S=(25,50)
from engine2 import apply

for orig_pt, folded_pt in [((50, 75), (50, 75)),
                           ((75, 50), (25, 50))]:
    incident = [f for f in step7.faces
                if any(math.dist(v, orig_pt) < 1e-9
                       for v in f.orig)]
    assert incident, orig_pt
    for f in incident:
        assert math.dist(apply(f.mat, orig_pt),
                         folded_pt) < 1e-9, (orig_pt, f.orig)
print("wani step 7: outline, colours, tip material and "
      "staying side corners match reference step 8")

# BOTTOM + above is not decoration: TOP lands the gussets
# over the east kite half (BACK on top there), and without
# the above pairs hinge-graph depth puts the side gussets
# over the central tip (BACK on top at the tip).  Only the
# written combination gives both colours.
top7 = src.replace("VALLEY, BOTTOM,\n  [[(85.77",
                   "VALLEY, TOP,\n  [[(85.77")
assert top7 != src
vstate = panel_records(top7)[0][7].state
assert top_side(vstate, (38.2, 61.8)) == "BACK"
noabove7 = src.replace(
    ",\n  [[(85.77, 90.66), (83.33, 96.55)],"
    "\n   [(90.66, 85.77), (96.55, 83.33)]]", "")
assert noabove7 != src
vstate = panel_records(noabove7)[0][7].state
assert top_side(vstate, (20, 80)) == "BACK"
print("wani step 7: BOTTOM+above is the unique clean "
      "place/weave combination")

# Selector and above validation is strict: capturing more
# layers than the stack holds, naming a staying face in an
# above pair, or naming a point in no face is an error
# rather than a silent partial operation.
for bad in (
        "let too_many = bundle_at((37.5, 68), 99);\n",):
    try:
        panel_records(src + bad)
    except Exception:  # noqa: BLE001 - any rejection is fine
        pass
    else:
        raise AssertionError(f"bad selector accepted: {bad}")
for bad_above in ("[[(85.77, 90.66), (10, 10)]]",
                  "[[(85.77, 90.66), (200, 200)]]",
                  "[[(85.77, 90.66), (85.77, 90.66)]]"):
    variant = src.replace(
        "[[(85.77, 90.66), (83.33, 96.55)],"
        "\n   [(90.66, 85.77), (96.55, 83.33)]]", bad_above)
    assert variant != src
    try:
        panel_records(variant)
    except Exception:  # noqa: BLE001 - any rejection is fine
        pass
    else:
        raise AssertionError(f"bad above accepted: {bad_above}")
print("wani: bad selectors and above pairs are rejected")

# Steps 8-15.  Panel indices: 8=step8 result, ..., 15=step15
# result; arrows for a step sit on the previous panel.
def outline_ok(state, outline):
    def inside(pt):
        x, y = pt
        hit = False
        for i in range(len(outline)):
            x1, y1 = outline[i]
            x2, y2 = outline[(i + 1) % len(outline)]
            if (abs((x - x1) * (y2 - y1)
                    - (y - y1) * (x2 - x1)) < 1e-7
                    and min(x1, x2) - 1e-7 <= x <= max(x1, x2) + 1e-7
                    and min(y1, y2) - 1e-7 <= y <= max(y1, y2) + 1e-7):
                return True
            if (y1 > y) != (y2 > y) and \
                    x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                hit = not hit
        return hit
    verts = [v for f in state.faces for v in f.folded]
    assert all(inside(v) for v in verts)
    for gx in [i * 2.5 + 1.25 for i in range(40)]:
        for gy in [i * 2.5 + 1.25 for i in range(40)]:
            if inside((gx, gy)):
                assert state.topmost_at((gx, gy)) is not None, (gx, gy)


# Step 8: both vertices precreased to (62.5,37.5) on the
# axis, crease segments running into the white square as
# drawn; shape and colours unchanged.
assert [(a[0], a[1], a[2], a[3], a[4]) for a in panels[7].arrow] == [
    ((100.0, 75.0), (62.5, 37.5), "VALLEY", (62.5, 75.0), (100.0, 37.5)),
    ((25.0, 0.0), (62.5, 37.5), "VALLEY", (25.0, 37.5), (62.5, 0.0))]
outline_ok(panels[8].state, OUTLINE)
assert top_side(panels[8].state, (75, 62.5)) == "FRONT"
assert top_side(panels[8].state, (75, 37.5)) == "BACK"
print("wani step 8: precrease arrows/segments match")

# Step 9: lower pocket squash to the big green triangle
# (75,75)-(25,50)-(75,0); outline loses the bottom vertex,
# white square stays BACK at the east, upper band FRONT.
TRI9 = [T, Qup, (100, 75), (100, 0), (75, 0), (25, 50), Qlow]
assert [(a[0], a[1], a[2]) for a in panels[8].arrow] == [
    ((25.0, 0.0), (75.0, 50.0), "VALLEY")]
outline_ok(panels[9].state, TRI9)
for pt in [(60, 25), (50, 40), (65, 60), (35, 52),   # triangle
           (87.5, 62.5), (26, 73)]:                  # band/head
    assert top_side(panels[9].state, pt) == "FRONT", pt
for pt in [(87.5, 37.5), (87.5, 12.5)]:              # white square
    assert top_side(panels[9].state, pt) == "BACK", pt
# the apex (75,75) is attained and the bottom vertex
# material orig (75,0) now sits at (75,50)
verts9 = [v for f in panels[9].state.faces for v in f.folded]
assert any(math.dist(v, (75, 75)) < 1e-9 for v in verts9)
assert any(any(math.dist(v, (75, 0)) < 1e-9 for v in f.orig)
           and any(math.dist(v, (75, 50)) < 1e-9 for v in f.folded)
           for f in panels[9].state.faces)
# place=TOP is forced: BOTTOM leaves the triangle BACK-up
v9 = src.replace("(25, 0), (75, 50), VALLEY, TOP)",
                 "(25, 0), (75, 50), VALLEY, BOTTOM)")
assert v9 != src
assert top_side(panel_records(v9)[0][9].state, (60, 25)) == "BACK"
print("wani step 9: triangle outline/colours/material match")

# Step 10: big triangle folded down on the axis; white
# rectangle x=25..75,y=25..50, small green triangle below
# the base, outline gains the bottom vertex (25,25).
DOWN10 = [T, Qup, (100, 75), (100, 0), (75, 0), (50, 25),
          (25, 25), (25, 50), Qlow]
assert [(a[0], a[1], a[2], a[3], a[4]) for a in panels[9].arrow] == [
    ((75.0, 75.0), (25.0, 25.0), "VALLEY", (25.0, 75.0), (75.0, 25.0))]
outline_ok(panels[10].state, DOWN10)
for pt in [(40, 40), (60, 35), (35, 30)]:            # white rect
    assert top_side(panels[10].state, pt) == "BACK", pt
for pt in [(65, 15), (87.5, 62.5), (26, 73)]:        # green small/band/head
    assert top_side(panels[10].state, pt) == "FRONT", pt
assert top_side(panels[10].state, (87.5, 37.5)) == "BACK"
print("wani step 10: white rectangle and green small triangle match")

# Step 11: white bottom vertex folded up on x+y=75, only
# the outer-wall material; green flap / white small /
# green small triangles below the axis, outline back to TRI9.
assert [(a[0], a[1], a[2], a[3], a[4]) for a in panels[10].arrow] == [
    ((25.0, 25.0), (50.0, 50.0), "VALLEY", (25.0, 50.0), (50.0, 25.0))]
outline_ok(panels[11].state, TRI9)
assert top_side(panels[11].state, (40, 40)) == "FRONT"   # green flap
assert top_side(panels[11].state, (60, 35)) == "BACK"    # white small
assert top_side(panels[11].state, (65, 15)) == "FRONT"   # green small
# folding the whole bundle instead reverses the step-9
# diagonal crease against its record: not clean
v11 = src.replace("orig_rect(75, 0, 100, 50), TOP, VALLEY);\n# 12",
                  "orig_rect(25, 0, 100, 50), TOP, VALLEY);\n# 12")
assert v11 != src
res11 = check_state(panel_records(v11)[0][11].state)
assert res11["assignment_disagreements"], res11
print("wani step 11: flap triangles match, bundle fold is not clean")

# Step 12: flap tip precreased to (50,50), crease segment
# inside the white small triangle; shape/colours unchanged.
assert [(a[0], a[1], a[2], a[3], a[4]) for a in panels[11].arrow] == [
    ((50.0, 25.0), (50.0, 50.0), "VALLEY", (62.5, 37.5), (50.0, 37.5))]
outline_ok(panels[12].state, TRI9)
assert top_side(panels[12].state, (60, 35)) == "BACK"
print("wani step 12: precrease arrow/segment match")

# Step 13: small pocket squash; lower body is the green
# trapezoid, the white small triangle is covered.
assert [(a[0], a[1], a[2]) for a in panels[12].arrow] == [
    ((50.0, 25.0), (75.0, 50.0), "VALLEY")]
outline_ok(panels[13].state, TRI9)
for pt in [(40, 40), (60, 35), (65, 15), (55, 45), (35, 55)]:
    assert top_side(panels[13].state, pt) == "FRONT", pt
assert top_side(panels[13].state, (87.5, 37.5)) == "BACK"
assert top_side(panels[13].state, (87.5, 62.5)) == "FRONT"
# place=TOP is forced: BOTTOM leaves white showing in the body
v13 = src.replace("(50, 25), (75, 50), VALLEY, TOP)",
                  "(50, 25), (75, 50), VALLEY, BOTTOM)")
assert v13 != src
assert top_side(panel_records(v13)[0][13].state, (65, 40)) == "BACK"
print("wani step 13: green lower body matches")

# Step 14: upper repeat (net refold, one group panel);
# green body both sides, white diamond at the east.
BODY14 = [T, Qup, (50, 75), (100, 25), (100, 0), (75, 0),
          (25, 50), Qlow]
assert [(a[0], a[1], a[2]) for a in panels[13].arrow] == [
    ((100.0, 75.0), (50.0, 25.0), "VALLEY")]
outline_ok(panels[14].state, BODY14)
for pt in [(60, 65), (45, 60), (60, 35), (40, 40), (26, 73),
           (77, 47), (81, 31)]:          # east upper body
    assert top_side(panels[14].state, pt) == "FRONT", pt
for pt in [(87.5, 12.5), (93, 6)]:                   # white diamond
    assert top_side(panels[14].state, pt) == "BACK", pt
# The weave is forced: place=BOTTOM leaves the white
# diamond material covering the east upper body, place=TOP
# leaves part of the upper body BACK-up; only landing
# below the staying back wall gives both colours.
for place14 in ("BOTTOM", "TOP"):
    v14 = src.replace(
        "(100, 75), (50, 25), VALLEY,\n"
        "  below(back_at((62.5, 54), 1)));",
        f"(100, 75), (50, 25), VALLEY, {place14});")
    assert v14 != src
    vstate14 = panel_records(v14)[0][14].state
    assert any(top_side(vstate14, pt) == "BACK"
               for pt in [(77, 47), (60, 65), (75, 50)]), place14
print("wani step 14: green body and white diamond match")

# Step 15: white diamond right vertex folded left on
# x-y=87.5 to the diamond centre; white band remains and
# a small green triangle shows east of it (step-16 shape).
FOLD15 = [T, Qup, (50, 75), (100, 25), (100, 12.5),
          (87.5, 0), (75, 0), (25, 50), Qlow]
assert [(a[0], a[1], a[2], a[3], a[4]) for a in panels[14].arrow] == [
    ((100.0, 0.0), (87.5, 12.5), "VALLEY",
     (100.0, 12.5), (87.5, 0.0))]
outline_ok(panels[15].state, FOLD15)
assert top_side(panels[15].state, (93, 12)) == "FRONT"  # green tip
assert top_side(panels[15].state, (82, 12)) == "BACK"   # white band
assert top_side(panels[15].state, (60, 35)) == "FRONT"  # body
# the x-y=75 fold would leave no white band: pinned wrong
v15 = src.replace(
    "fold_flap([[(100, 0), (87.5, 12.5)]], (100, 12.5), (87.5, 0),",
    "fold_flap([[(100, 0), (75, 25)]], (100, 25), (75, 0),")
assert v15 != src
# truncate after step 15: the wrong fold breaks step 17's
# toggle coverage, which is not what this variant pins
v15 = v15.split("# 16:")[0]
assert top_side(panel_records(v15)[0][15].state, (82, 12)) == "FRONT"
print("wani step 15: white band and green tip match")


# Step 16: shallow diagonal precrease, shape unchanged.
outline_ok(panels[16].state, FOLD15)
assert top_side(panels[16].state, (82, 12)) == "BACK"
print("wani step 16: precrease shape/colour match")

# Steps 17-18 combined net refold: lower outline diagonal
# to the green tail point, upper white band remains.
SQUASH17 = [T, Qup, (50, 75), (100, 25), (100, 12.5),
            (91.66666666666667, 4.166666666666667),
            (87.5, 6.25), (50, 25), (25, 50), Qlow]
outline_ok(panels[17].state, SQUASH17)
assert top_side(panels[17].state, (84.25, 21.75)) == "BACK"  # white band
assert top_side(panels[17].state, (93, 6)) == "FRONT"   # tail point
assert top_side(panels[17].state, (60, 35)) == "FRONT"  # lower body
for place17 in ("TOP", "BOTTOM"):
    v17 = src.replace("below(back_at((85, 20), 1)))", f"{place17})")
    assert v17 != src
    vstate17 = panel_records(v17)[0][17].state
    assert any(vs for vs in check_state(vstate17).values()), place17
print("wani steps 17-18: squash outline/colours, weave forced")

# Step 19: upper repeat; symmetric outline, green tail.
# A small white patch remains east of centre (pinned as a
# known mismatch against the all-green reference).
BODY19 = [T, Qup, (50, 75), (75, 50), (93.75, 12.5),
          (95.83333333333333, 8.333333333333334),
          (91.66666666666667, 4.166666666666667),
          (87.5, 6.25), (50, 25), (25, 50), Qlow]
outline_ok(panels[18].state, BODY19)
for pt in [(60, 65), (60, 35), (93, 6), (40, 40)]:
    assert top_side(panels[18].state, pt) == "FRONT", pt
assert top_side(panels[18].state, (84.25, 21.75)) == "BACK"  # white patch
for place19 in ("TOP", "BOTTOM"):
    v19 = src.replace("below(orig_rect(0, 50, 25, 75)))", f"{place19})")
    assert v19 != src
    vstate19 = panel_records(v19)[0][18].state
    assert any(vs for vs in check_state(vstate19).values()), place19
print("wani step 19: symmetric body, weave forced, white patch pinned")

# Step 20: turn over keeps head west / tail east outline.
outline_ok(panels[19].state, BODY19)
assert top_side(panels[19].state, (60, 35)) == "FRONT"
print("wani step 20: turn over outline matches")

# Step 21: literal head fold.  The top four layers at
# (25,75) fold over the body on Qup-Qlow, leaving the
# green kite flap with east tip at the centre.  This
# replaces the former net refold that folded the head
# underneath and made step 22 impossible cleanly.
HEAD21 = [(25, 75), (50, 75), (75, 50), (93.75, 12.5),
          (95.83333333333333, 8.333333333333334),
          (91.66666666666667, 4.166666666666667),
          (87.5, 6.25), (50, 25), (25, 50)]
outline_ok(panels[20].state, HEAD21)
for pt in [(45, 55), (60, 65), (60, 35), (93, 6)]:
    assert top_side(panels[20].state, pt) == "FRONT", pt
print("wani step 21: literal head fold, green kite flap")

# Step 22: fold the kite tip back left on x-y=-17.68,
# top four layers at (45,55), place TOP.  Clean from
# the literal step-21 state.
outline_ok(panels[21].state, HEAD21)
for pt in [(45, 55), (60, 65), (60, 35), (93, 6)]:
    assert top_side(panels[21].state, pt) == "FRONT", pt
print("wani step 22: kite tip folded back, clean")

# Step 23: turn over, same outline, head west/tail east.
# The east white spot inherited from step 19 remains a
# known mismatch against the all-green reference.
outline_ok(panels[22].state, HEAD21)
assert top_side(panels[22].state, (60, 35)) == "FRONT"
assert top_side(panels[22].state, (84.25, 21.75)) == "BACK"
print("wani step 23: turn over, white spot pinned")

print("all wani tests passed")
