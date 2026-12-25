"""Region-wise partial layer order and crease-history tests
(SPEC section 19).

Item 5: layer order is a partial order over regions, so a woven
state -- A above B in one region, below B in another -- is
representable and checkable, where a total-order list cannot
represent it at all.  Item 6: mountain/valley assignment comes
from crease history recorded per operation (sheet-relative), not
from estimating it from a global list order.
"""
import pathlib

from compiler import run_source
from crease_check import check_layer_relations, check_maekawa_kawasaki
from engine2 import Face, FaceState, latest_crease_kind
from fold_io import (fold_to_state, state_to_crease_pattern,
                     state_to_fold)
from layer_order import (LayerRelation, above_at, stack_at,
                         validate_relations, visible_pieces)


def face_by_orig(state, x0, y0, x1, y1):
    hits = [i for i, f in enumerate(state.faces)
            if x0 < sum(p[0] for p in f.orig) / len(f.orig) < x1
            and y0 < sum(p[1] for p in f.orig) / len(f.orig) < y1]
    assert len(hits) == 1, hits
    return hits[0]


# ---- operational weaving: fold the right strip over the centre,
# precrease, then fold the left half over it at the top and under
# it at the bottom.  The left half is above the right strip in
# the top region and below it in the bottom region; no total
# order of the two halves describes this state.
s = FaceState.paper(100)
s = s.fold_p2p((100, 50), (50, 50), "VALLEY")       # right strip over
s = s.precrease_line((50, 0), (50, 100), "VALLEY")  # x=50
s = s.precrease_line((0, 50), (100, 50), "VALLEY")  # y=50
s = s.fold_p2p((0, 75), (100, 75), "VALLEY",
               ("SEL", "ORIG_RECT", (0, 50, 50, 100)),
               "TOP", allow_bend=True)               # left top over
s = s.fold_p2p((0, 25), (100, 25), "VALLEY",
               ("SEL", "ORIG_RECT", (0, 0, 50, 50)),
               "BOTTOM", allow_bend=True)            # left bottom under
left_top = face_by_orig(s, 0, 50, 50, 100)
left_bottom = face_by_orig(s, 0, 0, 50, 50)
right_top = face_by_orig(s, 75, 50, 100, 100)
right_bottom = face_by_orig(s, 75, 0, 100, 50)
assert s.above_at(left_top, right_top, (62, 75)) is True
assert s.above_at(left_bottom, right_bottom, (62, 25)) is False
assert s.topmost_at((62, 75)) == left_top
assert s.stack_at((62, 25))[0] == left_bottom
assert check_layer_relations(s) == []
# visible pieces: the topmost face differs by region
pieces = visible_pieces([f.folded for f in s.faces],
                        s.layer_relations)
from layer_order import point_in_poly
top_at = {}
for pt in [(62, 75), (62, 25)]:
    top_at[pt] = [i for i, piece, _d, _b in pieces
                  if point_in_poly(pt, piece)]
assert top_at[(62, 75)] == [left_top], top_at
assert top_at[(62, 25)] == [right_bottom], top_at
print("operational weaving: left half over right strip at top, "
      "under it at bottom; visible top face differs by region")

# turn-over inverts the weaving, rotate preserves direction
flipped = s.turn_over()
assert flipped.topmost_at((38, 75)) is not None
stack_flip = flipped.stack_at((38, 75))
assert stack_flip[-1] == len(s.faces) - 1 - s.stack_at((62, 75))[0]
rotated = s.rotate(90)
assert rotated.above_at(left_top, right_top, (25, 62)) is True
print("turn-over inverts relations, rotate preserves them")

# ---- hand-built same-pair weaving: one pair, opposite
# directions over disjoint regions, is a legal partial order
sq = [(0, 0), (100, 0), (100, 100), (0, 100)]
left_half = ((0, 0), (50, 0), (50, 100), (0, 100))
right_half = ((50, 0), (100, 0), (100, 100), (50, 100))
faces = [Face(sq), Face(sq), Face(sq)]
relations = (LayerRelation(0, 2, left_half),
             LayerRelation(1, 2, left_half),
             LayerRelation(1, 0, left_half),    # 1 > 0 > 2 left
             LayerRelation(0, 2, right_half),
             LayerRelation(1, 2, right_half),
             LayerRelation(0, 1, right_half))   # 0 > 1 > 2 right
woven = FaceState(faces, 100, layer_relations=relations)
assert woven.stack_at((25, 50)) == [2, 0, 1]
assert woven.stack_at((75, 50)) == [2, 1, 0]
assert above_at(woven.layer_relations, 0, 1, (25, 50)) is False
assert above_at(woven.layer_relations, 0, 1, (75, 50)) is True
assert check_layer_relations(woven) == []
print("hand-built weaving: same pair opposite directions over "
      "disjoint regions accepted, stacks differ by point")

# ---- invalid fixtures are rejected
def expect_reject(relations, needle):
    try:
        FaceState([Face(sq), Face(sq), Face(sq)], 100,
                  layer_relations=relations)
    except ValueError as e:
        assert needle in str(e), (needle, e)
        return
    raise AssertionError(f"invalid relations accepted: {relations}")


# cycle A>B>C>A over the same region
expect_reject((LayerRelation(0, 1, left_half),
               LayerRelation(1, 2, left_half),
               LayerRelation(2, 0, left_half)), "cycle")
# contradictory weaving: A>B and B>A over overlapping regions
expect_reject((LayerRelation(0, 1, left_half),
               LayerRelation(1, 0, ((25, 0), (75, 0),
                                     (75, 100), (25, 100)))),
              "cycle")
# face above itself
expect_reject((LayerRelation(0, 0, left_half),), "above itself")
# region outside the overlap of its faces
expect_reject((LayerRelation(0, 1, ((200, 200), (300, 200),
                                     (300, 300), (200, 300))),),
              "not inside the overlap")
# bad face index
expect_reject((LayerRelation(0, 9, left_half),), "out of range")
print("invalid layer relations rejected: point cycle, "
      "contradictory weaving, self, outside region, bad index")

# the same cycle inside a FOLD extension is rejected on restore:
# take three faces covering one point of the kabuto final state
# and write a cycle over a small triangle around that point
kabuto = run_source(pathlib.Path("examples/kabuto.ori2")
                    .read_text()).state
pt = (33.0, 43.0)
stack = kabuto.stack_at(pt)
assert len(stack) >= 3, stack
a, b, c = stack[-3], stack[-2], stack[-1]
assert all(point_in_poly(pt, kabuto.faces[i].folded)
           for i in (a, b, c))
tri = [[pt[0] - 0.1, pt[1] - 0.1], [pt[0] + 0.1, pt[1] - 0.1],
       [pt[0], pt[1] + 0.1]]
data = state_to_fold(kabuto)
data["orilang:layer_relations"] = [[a, b, tri], [b, c, tri],
                                   [c, a, tri]]
try:
    fold_to_state(data)
    raise AssertionError("FOLD layer cycle accepted")
except ValueError as e:
    assert "cycle" in str(e), e
print("invalid FOLD layer-relation cycle rejected")

# ---- crease history: sheet-relative kinds, latest record wins
# white (BACK) side up, valley fold seen by the viewer is a
# sheet MOUNTAIN
vm = run_source("paper(100, BACK);"
                "fold_p2p((100,100),(0,0),VALLEY);")
assert vm.state.creases
assert all(kind == "MOUNTAIN" for _a, _b, kind in vm.state.creases), \
    vm.state.creases
# a crease refolded the other way records again; latest wins
records = (((0, 0), (100, 100), "VALLEY"),
           ((0, 0), (100, 100), "MOUNTAIN"))
assert latest_crease_kind(((0, 0), (50, 50)), records) == "MOUNTAIN"
assert latest_crease_kind(((0, 0), (50, 50)), records[:1]) == "VALLEY"
# precrease then unfold: record remains, assignment is F (flat)
vm = run_source("paper(100); precrease((0,0),(100,100),VALLEY);")
cp = state_to_crease_pattern(vm.state)
assert vm.state.creases, "precrease record lost"
assert "F" in cp.assignments and "V" not in cp.assignments, \
    cp.assignments
print("crease history: sheet-relative kind, latest wins, "
      "precreased-but-flat edge assigns F")

# ---- item 6: crane and kohaku final states are clean, and
# every folded hinge assignment comes from history
for name in ("crane", "crane_kohaku"):
    state = run_source(pathlib.Path(f"examples/{name}.ori2")
                       .read_text()).state
    cp = state_to_crease_pattern(state)
    assert check_maekawa_kawasaki(cp) == [], name
    assert cp.diagnostics["bent_edges"] == [], name
    assert cp.diagnostics["assignment_disagreements"] == [], name
    sources = set(cp.diagnostics["assignment_sources"])
    assert sources <= {"history", "flat", "boundary"}, (name, sources)
    assert check_layer_relations(state) == [], name
    print(f"{name}: Maekawa/Kawasaki clean, assignments from "
          f"history ({cp.assignments.count('M')}M/"
          f"{cp.assignments.count('V')}V), relations acyclic")
# ---- exact cycle detection: a cycle over a thin common
# intersection that centroid candidates miss.  Three relations
# over a horizontal strip, a vertical strip, and a diagonal
# half-plane x+y>=101 share only the small triangle
# (50,51)/(51,50)/(51,51); every region centroid and pairwise
# intersection centroid lies outside the third region, so a
# centroid search finds nothing.  The arrangement-cell search
# in layer_order.validate_relations must reject it at
# construction time (not only in a later checker), on FOLD
# import, and in check_layer_relations for a state that
# bypassed construction validation.
_sq = [(0, 0), (100, 0), (100, 100), (0, 100)]
_thin_relations = [
    LayerRelation(0, 1, [(0, 49), (100, 49), (100, 51), (0, 51)]),
    LayerRelation(1, 2, [(49, 0), (51, 0), (51, 100), (49, 100)]),
    LayerRelation(2, 0, [(1, 100), (100, 100), (100, 1)]),
]
expect_reject(tuple(_thin_relations), "cycle")
_thin = FaceState([Face(_sq), Face(_sq), Face(_sq)],
                  layer_relations=_thin_relations,
                  _trusted_relations=True)
_v = check_layer_relations(_thin)
assert len(_v) == 1 and _v[0].kind == "layer_cycle", _v
# same thin cycle, scaled into the kabuto faces a/b/c above
# (all three cover the square [32,34]x[42,44] around pt)
_thin_data = state_to_fold(kabuto)
_thin_data["orilang:layer_relations"] = [
    [a, b, [[32, 42.9], [34, 42.9], [34, 43.1], [32, 43.1]]],
    [b, c, [[32.9, 42], [33.1, 42], [33.1, 44], [32.9, 44]]],
    [c, a, [[32.1, 44], [34, 44], [34, 42.1]]],
]
try:
    fold_to_state(_thin_data)
    raise AssertionError("thin FOLD layer cycle accepted on import")
except ValueError as e:
    assert "cycle" in str(e), e
print("thin common-intersection layer cycle rejected at "
      "construction, on FOLD import, and by the checker "
      "(exact arrangement search)")

# ---- T-junction auto-record: face B shares the segment
# (25,50)-(75,50) with face A, but that segment is a subsegment
# of A's top edge, so A and B share no original-sheet vertex.
# The hinge must still be auto-recorded when B folds over it.
_a = Face([(0, 0), (100, 0), (100, 50), (0, 50)])
_b_flat = Face([(25, 50), (75, 50), (75, 100), (25, 100)])
_before = FaceState([_a, _b_flat])
_b = Face([(25, 50), (75, 50), (75, 100), (25, 100)],
          (1, 0, 0, -1, 0, 100))
_overlap = [(25, 0), (75, 0), (75, 50), (25, 50)]
_auto = _before._auto_record_creases(
    [_a, _b], [_a.folded, _b.folded],
    [LayerRelation(1, 0, _overlap)], {(0, 1): _overlap}, [])
assert len(_auto) == 1 and _auto[0][2] == "VALLEY", _auto
assert {tuple(_auto[0][0]), tuple(_auto[0][1])} == {(25, 50), (75, 50)}
print("T-junction hinge auto-recorded")
print("test_layer_order: all OK")
