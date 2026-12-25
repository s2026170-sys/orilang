"""refold (general local squash) and begin_group/end_group
(composite diagram step) tests, SPEC section 22.

refold must reproduce known squashes exactly -- preliminary-base
pocket squash (collapse_pocket) and waterbomb collapse
(collapse_waterbomb) -- geometry and layer order, face identity
by original-sheet polygon.  A two-layer flap bundle folding over
and behind checks the rigid-bundle layer rule.  Invalid toggle
sets (inconsistent, no hinge, cutting a hinge, duplicate), a
fixed selector naming nothing, a bent hinge, and a non-material
arrow must all be rejected.  Groups must gather arrows on the
pre-group panel, record one result panel, and reject nesting,
unmatched/empty groups, and arrows after a turn inside a group.
"""
import math

from compiler import run_source
from validate import panel_records, validate_source


def expect_error(src, needle):
    try:
        run_source(src)
    except Exception as e:
        assert needle in str(e), (needle, e)
        return str(e)
    raise AssertionError(
        f"accepted, expected error containing {needle!r}: {src}")


def identity(state):
    """Map original-sheet polygon -> face index (face identity)."""
    return {tuple(sorted((round(x, 6), round(y, 6))
                          for x, y in f.orig)): i
            for i, f in enumerate(state.faces)}


def assert_same_state(state_a, state_b, sample_points):
    """Same faces (by orig identity), same folded geometry and
    side, same layer stack at every sample point."""
    map_a, map_b = identity(state_a), identity(state_b)
    assert set(map_a) == set(map_b), (set(map_a) ^ set(map_b))
    for key, ia in map_a.items():
        fa, fb = state_a.faces[ia], state_b.faces[map_b[key]]
        assert fa.side == fb.side, (key, fa.side, fb.side)
        assert max(abs(x - y) for x, y in zip(fa.mat, fb.mat)) < 1e-6, \
            (key, fa.mat, fb.mat)
    # stack comparison by identity: relabel b's stack with a's ids
    inv_b = {ib: map_a[key] for key, ib in map_b.items()}
    for pt in sample_points:
        stack_a = state_a.stack_at(pt)
        stack_b = [inv_b[i] for i in state_b.stack_at(pt)]
        assert stack_a == stack_b, (pt, stack_a, stack_b)


# --- preliminary-base pocket squash == collapse_pocket ---
prelim = """
paper(100);
fold_p2p((100,100),(0,0),VALLEY);
fold_p2p((100,0),(0,100),VALLEY);
"""
collapse = run_source(
    prelim + "collapse_pocket((50,50),(0,100),(0,0));").state
refold_src = prelim + """
precrease_line((50,50),(0,50),VALLEY,front_at((25,25),2));
refold(back_at((25,25),2),
  [[(50,50),(100,50)],[(0,0),(50,50)],[(50,50),(100,0)],
   [(50,0),(50,50)]],
  (0,100),(0,0),VALLEY,TOP);
"""
assert validate_source(refold_src) == []
# sample points off the diagonals (boundary stacks are ambiguous)
assert_same_state(
    collapse, run_source(refold_src).state,
    [(12.5, 37.5), (37.5, 12.5), (10, 30), (30, 10), (25, 40),
     (40, 25), (5, 60), (20, 20.5)])
panels, _vm = panel_records(refold_src)
assert panels[-1].name == "REFOLD"
arrow = panels[-2].arrow[-1]
assert arrow[0] == (0.0, 100.0) and arrow[1] == (0.0, 0.0)
# crease drawn = current image of first toggle's hinge (the axis)
assert math.dist(arrow[3], (50, 50)) < 1e-6
assert math.dist(arrow[4], (0, 50)) < 1e-6
print("refold == collapse_pocket: geometry, sides, layer stacks")

# --- waterbomb collapse == collapse_waterbomb ---
wb_pre = """
paper(100,BACK);
precrease((0,0),(100,100),VALLEY);
precrease((100,0),(0,100),VALLEY);
precrease((0,100),(0,0),MOUNTAIN);
"""
waterbomb = run_source(
    wb_pre + "collapse_waterbomb((50,50),(0,0),(100,0));").state
wb_refold_src = wb_pre + """
refold(orig_rect(40,0,60,30),
  [[(50,50),(0,50)],[(50,50),(100,0)],[(50,50),(0,0)],
   [(50,50),(100,50)],[(50,50),(100,100)],[(50,50),(0,100)]],
  (0,100),(0,0),MOUNTAIN,TOP);
"""
assert validate_source(wb_refold_src) == []
assert_same_state(
    waterbomb, run_source(wb_refold_src).state,
    [(50, 16.7), (33.3, 16.7), (66.7, 16.7), (40, 10), (60, 10),
     (50, 30), (25, 20), (75, 20)])
print("refold == collapse_waterbomb: geometry, sides, layer stacks")

# --- two-layer bundle folds over (TOP) and behind (BOTTOM) ---
strip = """
paper(90);
precrease_line((30,0),(30,90),VALLEY);
precrease_line((60,0),(60,90),VALLEY);
fold_flap([[(90,45),(30,45)]], (60,0), (60,90),
          front_at((75,45),1), TOP, VALLEY);
"""
# orig centroids name the strips: A x=15, B x=45, C x=75
def strip_stack(src):
    state = run_source(src).state
    cents = [sum(p[0] for p in state.faces[i].orig)
             / len(state.faces[i].orig)
             for i in state.stack_at((15, 45))]
    return cents

top_src = strip + """
refold(front_at((15,45),1), [[(30,0),(30,90)]],
       (60,45),(0,45),VALLEY,TOP);
"""
assert validate_source(top_src) == []
assert strip_stack(top_src) == [15, 75, 45]   # A, C, B: bundle flips
bottom_src = strip + """
refold(front_at((15,45),1), [[(30,0),(30,90)]],
       (60,45),(0,45),MOUNTAIN,BOTTOM);
"""
assert validate_source(bottom_src) == []
assert strip_stack(bottom_src) == [75, 45, 15]  # C, B, A behind
print("refold bundle: TOP [A,C,B], BOTTOM [C,B,A]")

# --- invalid refolds are rejected, never silently ignored ---
precreased = prelim + \
    "precrease_line((50,50),(0,50),VALLEY,front_at((25,25),2));\n"
# inconsistent: toggling one hinge of the pocket tears it
expect_error(
    precreased + "refold(back_at((25,25),2), [[(0,0),(50,50)]],"
                 " (0,100),(0,0),VALLEY,TOP);",
    "inconsistent toggles")
# inconsistent: every face fixed, a toggle forces one to move
expect_error(
    precreased + "refold(ALL, [[(50,50),(100,50)]],"
                 " (0,100),(0,0),VALLEY,TOP);",
    "inconsistent toggles")
# toggle matching no hinge (inside an unsplit face)
expect_error(
    "paper(100); refold(front_at((50,50),1), [[(0,0),(100,100)]],"
    " (100,100),(0,0),VALLEY,TOP);",
    "does not match any hinge")
expect_error(
    precreased + "refold(back_at((25,25),2), [[(10,20),(30,20)]],"
                 " (0,100),(0,0),VALLEY,TOP);",
    "does not match any hinge")
# toggle ending in the middle of a hinge (face not split there)
expect_error(
    precreased + "refold(back_at((25,25),2), [[(50,50),(75,50)]],"
                 " (0,100),(0,0),VALLEY,TOP);",
    "cuts the hinge")
# toggle extending past the hinge into a face
expect_error(
    precreased + "refold(back_at((25,25),2), [[(25,50),(100,50)]],"
                 " (0,100),(0,0),VALLEY,TOP);",
    "not covered by hinges")
# duplicate toggle
expect_error(
    precreased + "refold(back_at((25,25),2),"
                 " [[(50,50),(100,50)],[(100,50),(50,50)]],"
                 " (0,100),(0,0),VALLEY,TOP);",
    "toggled more than once")
# no toggles / fixed selector naming nothing / bad place
expect_error(
    precreased + "refold(back_at((25,25),2), [],"
                 " (0,100),(0,0),VALLEY,TOP);",
    "no toggles")
expect_error(
    precreased + "refold(orig_rect(200,200,300,300),"
                 " [[(50,50),(100,50)]], (0,100),(0,0),VALLEY,TOP);",
    "refold fixed")
expect_error(
    precreased + "refold(back_at((25,25),2), [[(50,50),(100,50)]],"
                 " (0,100),(0,0),VALLEY,\"INSIDE\");",
    "place must be TOP, BOTTOM")
# below/above place must name staying faces, not moved/none
expect_error(
    precreased + "refold(back_at((25,25),2),"
                 " [[(50,50),(100,50)],[(0,0),(50,50)],"
                 "  [(50,50),(100,0)],[(50,0),(50,50)]],"
                 " (0,100),(0,0),VALLEY,"
                 " below(orig_rect(0,0,100,50)));",
    "names moved faces")
expect_error(
    precreased + "refold(back_at((25,25),2),"
                 " [[(50,50),(100,50)],[(0,0),(50,50)],"
                 "  [(50,50),(100,0)],[(50,0),(50,50)]],"
                 " (0,100),(0,0),VALLEY,"
                 " above(orig_rect(200,200,300,300)));",
    "refold place")
# arrow that is not a material point travelling to dst
expect_error(
    precreased + "refold(back_at((25,25),2),"
                 " [[(50,50),(100,50)],[(0,0),(50,50)],"
                 "  [(50,50),(100,0)],[(50,0),(50,50)]],"
                 " (0,100),(0,50),VALLEY,TOP);",
    "material point")
# bent hinge: hand-built state, one face rotated about a hinge
# endpoint -- not a flat state, refold must refuse
from engine2 import Face, FaceState
ang = math.radians(30)
rot = (math.cos(ang), -math.sin(ang), math.sin(ang), math.cos(ang),
       100 - 100 * math.cos(ang), -100 * math.sin(ang))
bent = FaceState([
    Face([(0, 0), (100, 0), (0, 100)]),
    Face([(100, 0), (100, 100), (0, 100)], rot),
])
try:
    bent.refold("ALL", [[(100, 0), (0, 100)]], "TOP")
    raise AssertionError("bent hinge accepted")
except ValueError as e:
    assert "bent hinge" in str(e), e
print("invalid refolds rejected: inconsistent/no-hinge/cut/"
      "uncovered/duplicate/empty-fixed/bad-place/arrow/bent")

# --- composite step: begin_group/end_group ---
group_src = """
paper(100);
begin_group();
fold_p2p((100,100),(0,0),VALLEY);
fold_p2p((100,0),(0,100),VALLEY);
end_group();
"""
assert validate_source(group_src) == []
panels, vm = panel_records(group_src)
assert [p.name for p in panels] == ["PAPER", "GROUP"], \
    [p.name for p in panels]
# both arrows gathered on the pre-group panel
assert len(panels[0].arrow) == 2
assert panels[0].arrow[0][:2] == ((100.0, 100.0), (0.0, 0.0))
assert panels[0].arrow[1][:2] == ((100.0, 0.0), (0.0, 100.0))
# result state equals the sequential program's
seq = run_source("""
paper(100);
fold_p2p((100,100),(0,0),VALLEY);
fold_p2p((100,0),(0,100),VALLEY);
""").state
assert_same_state(seq, vm.state, [(25, 25), (10, 50), (40, 60)])
# group inside a loop / function: one result panel per execution
panels, _vm = panel_records("""
paper(100);
fn both() {
  begin_group();
  fold_p2p((100,100),(0,0),VALLEY);
  fold_p2p((100,0),(0,100),VALLEY);
  end_group();
}
both();
""")
assert [p.name for p in panels] == ["PAPER", "GROUP"]
# refold inside a group: arrow on pre-group panel, one result
group_refold = prelim + """
precrease_line((50,50),(0,50),VALLEY,front_at((25,25),2));
begin_group();
refold(back_at((25,25),2),
  [[(50,50),(100,50)],[(0,0),(50,50)],[(50,50),(100,0)],
   [(50,0),(50,50)]],
  (0,100),(0,0),VALLEY,TOP);
end_group();
"""
assert validate_source(group_refold) == []
panels, vm = panel_records(group_refold)
assert panels[-1].name == "GROUP"
assert panels[-2].arrow[-1][:2] == ((0.0, 100.0), (0.0, 0.0))
assert_same_state(collapse, vm.state, [(12.5, 37.5), (37.5, 12.5)])
# turn_over at the end of a group, symbol on the pre-group panel
turn_src = """
paper(100);
begin_group();
fold_p2p((100,100),(0,0),VALLEY);
mark_turn_over();
turn_over(0,0);
end_group();
"""
assert validate_source(turn_src) == []
panels, _vm = panel_records(turn_src)
assert [p.name for p in panels] == ["TURN_OVER", "GROUP"]
assert len(panels[0].arrow) == 1
# undo after a group undoes the whole group
panels, vm = panel_records(group_src + "undo();\n")
assert panels[-1].name == "UNDO"
# back to the flat sheet (faces split along the creases undo
# keeps, but one layer everywhere on the square)
assert len(vm.state.stack_at((25, 20))) == 1
assert len(vm.state.stack_at((75, 80))) == 1
print("group: arrows gathered, one result panel, turn at end, "
      "undo undoes group")

# --- invalid groups are rejected ---
expect_error("paper(100); begin_group(); begin_group();",
             "groups do not nest")
expect_error("paper(100); end_group();", "no group is open")
expect_error("paper(100); begin_group();"
             " fold_p2p((100,100),(0,0),VALLEY);",
             "never closed")
expect_error("paper(100); begin_group(); end_group();",
             "empty group")
expect_error("begin_group();", "no paper yet")
expect_error(group_src.replace("end_group();", "undo(); end_group();"),
             "cannot undo inside a group")
expect_error("paper(100); begin_group(); reorient(45);"
             " fold_p2p((100,100),(0,0),VALLEY); end_group();",
             "cannot reorient inside a group")
expect_error("paper(100); begin_group(); paper(50); end_group();",
             "inside a group")
# arrow after a turn inside the group cannot be drawn on the
# pre-group panel
expect_error("""
paper(100);
begin_group();
turn_over();
fold_p2p((100,100),(0,0),VALLEY);
end_group();
""", "arrow after turn_over/rotate inside a group")
print("invalid groups rejected: nest/unmatched/unclosed/empty/"
      "undo/reorient/paper/arrow-after-turn")

print("all refold/group tests passed")
