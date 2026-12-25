"""diagram_edges: each boundary drawn once, classified.

Regression for 2026-12-26 "余計な線や二重線が多すぎて
わかりにくい" (wani panel 19): the old drawing stroked every
visible piece outline + an inset outline per piece + every
visible face edge, so one boundary appeared up to four times.
"""
import math
import pathlib

from compiler import run_source
from layer_order import visible_pieces
from orilang import diagram_edges, visible_face_edges


def kinds(edges):
    out = {}
    for a, b, k in edges:
        out[k] = out.get(k, 0) + math.dist(a, b)
    return out


def panel(name, idx):
    vm = run_source(pathlib.Path(f"examples/{name}.ori2").read_text())
    st = vm.history[idx][1]
    return ([l.poly for l in st.layers],
            [l.side for l in st.layers], st.relations)


# single sheet: silhouette only, no layer line (one layer deep)
polys, sides, rel = panel("crane", 0)
e = diagram_edges(polys, sides, rel)
assert set(k for _a, _b, k in e) == {"silhouette"}, e

# folded in half: silhouette + one offset layer line inside it
# (the double line that shows two layers, kept deliberately)
polys, sides, rel = panel("crane", 1)
e = diagram_edges(polys, sides, rel)
assert kinds(e).get("layer", 0) > 50, kinds(e)

# precreased flat sheet (wani panel 2): subdivision lines are
# faint "subdiv", not flap edges, and there is no layer line
polys, sides, rel = panel("wani", 1)
e = diagram_edges(polys, sides, rel)
assert kinds(e).get("subdiv", 0) > 100, kinds(e)
assert "layer" not in kinds(e) and "step" not in kinds(e), kinds(e)

# kabuto final panel: centre seam of the peak still drawn
polys, sides, rel = panel("kabuto", 10)
e = diagram_edges(polys, sides, rel)
assert any(k in ("seam", "step")
           and math.dist(a, (50, 50)) < 1e-6
           and math.dist(b, (37.5, 37.5)) < 1e-6
           or k in ("seam", "step")
           and math.dist(b, (50, 50)) < 1e-6
           and math.dist(a, (37.5, 37.5)) < 1e-6
           for a, b, k in e), e

# no duplicate segments, and total drawn length is far below
# the old method (piece outlines + inset outlines + visible
# face edges) on the panel the user complained about
for name, idx in [("wani", 18), ("wani", 22), ("crane", 11),
                  ("crane_kohaku", 18)]:
    polys, sides, rel = panel(name, idx)
    e = diagram_edges(polys, sides, rel)
    keys = [tuple(sorted(((round(a[0], 6), round(a[1], 6)),
                           (round(b[0], 6), round(b[1], 6)))))
            for a, b, _k in e]
    assert len(keys) == len(set(keys)), (name, idx, "duplicate line")
    new_len = sum(math.dist(a, b) for a, b, _k in e)
    old_len = sum(math.dist(a, b)
                  for a, b in visible_face_edges(polys, rel))
    for _i, piece, _d, below in visible_pieces(polys, rel):
        per = sum(math.dist(piece[k], piece[(k + 1) % len(piece)])
                  for k in range(len(piece)))
        old_len += per * (2 if below else 1)  # outline + inset
    assert new_len < 0.55 * old_len, (name, idx, new_len, old_len)
    print(f"{name} panel {idx + 1}: drawn length "
          f"{old_len:.0f} -> {new_len:.0f}, kinds "
          f"{ {k: round(v) for k, v in kinds(e).items()} }")

print("all diagram_edges tests passed")
