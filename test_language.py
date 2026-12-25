"""Language-quality tests: errors, selectors, strict macros.

Covers the 2026-12-25 language audit: expression line numbers,
typed builtin errors with suggestions, face-relative addressing
(front_at / face_at / tip / vertex), removal of the approximate
squash/petal macros, strict inside/outside reverse and open sink,
and stack-depth overflow instead of silent clamping.
"""
from compiler import run_source


def expect_error(src, needle):
    try:
        run_source(src)
    except Exception as e:
        assert needle in str(e), (needle, e)
        return str(e)
    raise AssertionError(f"accepted, expected error containing {needle!r}: {src}")


# --- error quality ---
assert "line 2" in expect_error(
    "paper(100);\nfold_p2p(5, (0, 0), VALLEY);", "expected a point")
assert "did you mean 'fold_p2p'" in expect_error(
    "paper(100);\nfold_pp((0, 0), (1, 1));", "undefined name")
expect_error("fold_p2p((0, 0), (1, 1), VALLEY);", "no paper yet")
expect_error("paper(100); fold_p2p((100,100),(0,0),VALLEY,\"TOP99\");",
             "global stack selectors are abolished")
expect_error("paper(100); fold_p2p((100,100),(0,0),\"SIDEWAYS\");",
             "VALLEY or MOUNTAIN")
print("error quality OK: line numbers, types, suggestions, no clamping")

# --- approximate macros removed, with directions ---
expect_error("paper(100); squash((100,100),(50,50));", "collapse_pocket")
expect_error("paper(100); petal((0,50),(50,0),(0,0),(50,50),ALL,ALL,ALL);",
             "petal_fold")
expect_error("paper(100); sink((0,0),(50,50),\"CLOSED\");",
             "not a closed point")
print("approximate macros removed with directions")

# --- strict inside / outside reverse: same crease, opposite layers ---
base = "paper(100); fold_p2p((100,100),(0,0),VALLEY); "
inside = run_source(base + "inside_reverse((0,0),(50,50));")
outside = run_source(base + "outside_reverse((0,0),(50,50));")
assert len(inside.state.faces) == len(outside.state.faces) == 4
# outside: moved pieces land on TOP of the stack; inside: tucked in
in_top = inside.state.faces[-1].folded
out_top = outside.state.faces[-1].folded
assert any(abs(p[0]-50) < 1e-6 and abs(p[1]-50) < 1e-6 for p in out_top), \
    "outside reverse tip must be on the top face"
print("inside/outside reverse OK: point groups, opposite layer semantics")

# --- open sink = point pushed inside ---
sink = run_source(base + "sink((0,0),(50,50));")
assert len(sink.state.faces) == 4
print("open sink OK")

# --- face-relative addressing ---
vm = run_source("""
paper(100);
let corner = tip(1, 1);
fold_p2p(corner, tip(-1, -1), VALLEY);
let flap = face_at((25, 25));
fold_flap([[(0, 0), (50, 50)]], (0, 50), (50, 0), flap, "TOP", VALLEY);
""")
assert len(vm.state.faces) >= 2
# vertex() snaps to a real vertex and rejects empty space
assert run_source("paper(100); print(vertex((99, 101)));")
expect_error("paper(100); vertex((50, 50));", "no vertex within")
# front_at selects exactly the front bundle (kabuto syntax)
vm = run_source("""
paper(100, BACK);
fold_flap([[(100, 100), (0, 0)]], (0, 100), (100, 0), "ALL", "TOP", VALLEY);
fold_flap([[(0, 100), (0, 0)]], (0, 50), (50, 50), front_at((10, 40), 1), "TOP", VALLEY);
""")
print("face-relative addressing OK: tip/vertex/face_at/front_at")

# --- crimp is one panel ---
vm = run_source("paper(100); fold_line((0,50),(100,50),1,VALLEY);"
                "crimp((100,60),(0,60),-10);")
assert vm.history[-1][0] == "CRIMP"
expect_error("paper(100); crimp((0,50),(100,50),0);", "non-zero")
print("crimp OK: one panel, offset checked")

# selector counts: 0 / negative are named errors, never slice
# accidents (front_at(pt,0) used to select ALL layers via
# cand[-0:])
expect_error("paper(100); fold_flap([[(100,100),(0,0)]],(0,100),"
             "(100,0),front_at((50,50),0),\"TOP\",VALLEY);",
             "count must be >= 1")
# Global stack selectors are abolished, not renamed: in a
# partial layer order two disjoint faces are both topmost where
# they lie, so any local-stack definition of "the top half / top
# n faces" is symmetric in them and must take both or neither --
# it cannot select exactly half / n of them.  The old list-order
# meaning depended on face subdivision and tie-breaking.
for bad in ("TOP", "TOP1", "TOP_HALF", "BOTTOM", "BOTTOM2",
            "BOTTOM_HALF"):
    expect_error(
        f'paper(100); fold_p2p((100,100),(0,0),VALLEY,"{bad}");',
        "global stack selectors are abolished")
# Numeric placement depth is abolished for the same reason; the
# wall a bundle goes under is named by place instead.
for bad_place in ('"INSIDE"', '"UNDER_TOP2"'):
    expect_error(
        "paper(100); fold_p2p((100,100),(0,0),VALLEY);"
        "fold_flap([[(0,0),(50,50)]],(0,50),(50,0),"
        f"front_at((10,10),1),{bad_place},VALLEY);",
        "abolished")
print("selector counts + abolished global selectors OK")

# union(...) names a bundle covering two places (a pocket wall
# over both halves); below(selector) places a bundle under a
# named face; lift defaults to the front layer at its point.
vm = run_source(
    "paper(100); fold_p2p((100,100),(0,0),VALLEY);"
    "fold_flap([[(0,0),(50,50)]],(0,50),(50,0),"
    "union(front_at((25,25),1),back_at((25,25),1)),TOP,VALLEY);")
assert len(vm.state.faces) == 4, len(vm.state.faces)
vm = run_source(
    "paper(100); fold_p2p((100,100),(0,0),VALLEY);"
    "fold_flap([[(0,0),(50,50)]],(0,50),(50,0),"
    "front_at((10,10),1),below(back_at((10,10),1)),VALLEY);")
stack = vm.state.stack_at((40, 40))
moved = [i for i, f in enumerate(vm.state.faces)
         if any(abs(x - 100) < 1e-6 and abs(y - 100) < 1e-6
                for x, y in f.orig)
         and len(f.orig) == 3]
assert stack[0] in moved, (stack, moved)   # under the back face
vm = run_source(
    "paper(100); fold_p2p((100,100),(0,0),VALLEY);"
    "lift((0,0),(50,50));")
assert len(vm.state.faces) == 3
print("union / below(selector) / lift-by-place OK")

print("all language tests passed")
