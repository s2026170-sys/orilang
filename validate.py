"""Diagram validator: tell a wrong diagram from a right one.

Checks per panel (state after each top-level statement):
- total face area == paper area (no paper created/destroyed)
- every face transform is an isometry (columns orthonormal, |det| = 1);
  an affine squash that stretches a face is rejected here even if some
  other path let it through
- hinge coincidence: faces sharing an edge in the original sheet must
  land that shared edge on the same folded segment (no torn pocket)
- footprint = area of the UNION of face polygons (not the bounding
  box: a diamond's bbox is twice its area) and must not exceed the
  sheet area
- arrow endpoints lie on the paper (inside the union, boundary OK);
  the crease (perpendicular bisector of the arrow) clipped to the
  paper must be a non-empty segment lying on the paper
- optional expected outline per panel: union area equals the outline
  area and every face vertex lies inside the outline, so no leftover
  flap sticks out and no part of the outline is missing
- layer relations (when the full FaceState is given): the
  region-wise partial order must be acyclic at every sampled point
  (face centroids); a cycle at a point, or opposite relations over
  one region, is a physically impossible layer state (SPEC
  section 19).  Weaving -- opposite directions over disjoint
  regions -- is allowed.

Checkpoint outlines are supplied by the caller (see
test_crane_squarebase.py for the crane reference steps 1-6).
"""
import math

from compiler import run_source
from engine2 import apply, shared_edge


def poly_area(poly):
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
                   - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly)))) / 2


def point_in_poly(pt, poly, tol=1e-7):
    """Inside or on boundary."""
    x, y = pt
    for i in range(len(poly)):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % len(poly)]
        dx, dy = bx - ax, by - ay
        t = 0 if dx == dy == 0 else max(
            0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        if math.hypot(x - (ax + t * dx), y - (ay + t * dy)) <= tol:
            return True
    inside = False
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def point_on_paper(pt, faces):
    return any(point_in_poly(pt, f.folded) for f in faces)


def union_area(polys):
    """Exact union area by slab decomposition: between consecutive
    critical x coordinates (vertices and edge crossings) the covered
    y-length is linear, so the midpoint rule on each slab is exact."""
    xs = [p[0] for poly in polys for p in poly]
    edges = [(poly[i], poly[(i + 1) % len(poly)])
             for poly in polys for i in range(len(poly))]
    for (a, b) in edges:
        for (c, d) in edges:
            den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
            if abs(den) < 1e-12:
                continue
            t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
            u = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den
            if 0 < t < 1 and 0 < u < 1:
                xs.append(a[0] + t * (b[0] - a[0]))
    xs = sorted(set(xs))
    total = 0.0
    for x0, x1 in zip(xs, xs[1:]):
        if x1 - x0 < 1e-12:
            continue
        xm = (x0 + x1) / 2
        spans = []
        for poly in polys:
            ys = []
            for i in range(len(poly)):
                ax, ay = poly[i]
                bx, by = poly[(i + 1) % len(poly)]
                if (ax - xm) * (bx - xm) < 0:
                    ys.append(ay + (by - ay) * (xm - ax) / (bx - ax))
            ys.sort()
            spans += list(zip(ys[::2], ys[1::2]))
        spans.sort()
        covered, cur0, cur1 = 0.0, None, None
        for s0, s1 in spans:
            if cur0 is None:
                cur0, cur1 = s0, s1
            elif s0 <= cur1:
                cur1 = max(cur1, s1)
            else:
                covered += cur1 - cur0
                cur0, cur1 = s0, s1
        if cur0 is not None:
            covered += cur1 - cur0
        total += covered * (x1 - x0)
    return total


def clip_segment_to_poly(p, q, poly):
    """Segment p-q clipped to a convex polygon (Cyrus-Beck), or None."""
    signed = sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
                 - poly[(i + 1) % len(poly)][0] * poly[i][1]
                 for i in range(len(poly)))
    pts = poly if signed > 0 else poly[::-1]
    d = (q[0] - p[0], q[1] - p[1])
    t0, t1 = 0.0, 1.0
    for i in range(len(pts)):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % len(pts)]
        e = (bx - ax, by - ay)
        num = e[0] * (p[1] - ay) - e[1] * (p[0] - ax)
        den = e[0] * d[1] - e[1] * d[0]
        if abs(den) < 1e-12:
            if num < -1e-9:
                return None
            continue
        t = -num / den
        if den > 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return ((p[0] + t0 * d[0], p[1] + t0 * d[1]),
            (p[0] + t1 * d[0], p[1] + t1 * d[1]))


def crease_segments_on_paper(src, dst, faces):
    """Crease = perpendicular bisector of src->dst, clipped to the union
    of face polygons. Returns the clipped segments (may overlap)."""
    mx, my = (src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2
    dx, dy = dst[0] - src[0], dst[1] - src[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = -dy / n, dx / n
    big = 1000.0
    p, q = (mx - big * ux, my - big * uy), (mx + big * ux, my + big * uy)
    segs = []
    for f in faces:
        seg = clip_segment_to_poly(p, q, f.folded)
        if seg and math.dist(*seg) > 1e-9:
            segs.append(seg)
    return segs


def validate_state(faces, paper_area=10000.0, outline=None,
                   state=None):
    """Problems with one panel's face state (empty list = OK).

    state, when given, is the full FaceState the faces came from;
    its layer relations are then checked for point cycles."""
    problems = []
    total = sum(poly_area(f.folded) for f in faces)
    if abs(total - paper_area) > 1e-6:
        problems.append(f"face area sum {total:.2f} != paper {paper_area:.2f}")
    for i, f in enumerate(faces):
        a, b, c, d, _, _ = f.mat
        if (abs(a * a + c * c - 1) > 1e-9 or abs(b * b + d * d - 1) > 1e-9
                or abs(a * b + c * d) > 1e-9 or abs(abs(a * d - b * c) - 1) > 1e-9):
            problems.append(f"face {i} transform is not rigid (paper stretched)")
        if poly_area(f.folded) < 1e-9:
            problems.append(f"face {i} is degenerate")
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            edge = shared_edge(faces[i], faces[j])
            if edge is None:
                continue
            p = [apply(faces[i].mat, edge[0]), apply(faces[i].mat, edge[1])]
            q = [apply(faces[j].mat, edge[0]), apply(faces[j].mat, edge[1])]
            dist = min(max(math.dist(p[0], q[0]), math.dist(p[1], q[1])),
                       max(math.dist(p[0], q[1]), math.dist(p[1], q[0])))
            # A bent hinge is allowed: pocket opening rotates a shared
            # edge about one fixed endpoint (lengths must match).
            bent = (min(math.dist(p[0], q[0]), math.dist(p[0], q[1]),
                        math.dist(p[1], q[0]), math.dist(p[1], q[1])) < 1e-6
                    and abs(math.dist(*p) - math.dist(*q)) < 1e-6)
            if dist > 1e-6 and not bent:
                problems.append(
                    f"hinge between faces {i} and {j} torn: shared edge "
                    f"lands {dist:.2f} apart")
    if state is not None:
        from layer_order import cycle_at_point, validate_relations
        polys = [f.folded for f in faces]
        try:
            validate_relations(polys, state.layer_relations)
        except ValueError as e:
            problems.append(f"layer relations invalid: {e}")
        else:
            for f in faces:
                cen = (sum(p[0] for p in f.folded) / len(f.folded),
                       sum(p[1] for p in f.folded) / len(f.folded))
                cycle = cycle_at_point(
                    polys, state.layer_relations, cen)
                if cycle:
                    problems.append(
                        "layer order cycle at "
                        f"({cen[0]:.2f},{cen[1]:.2f}): "
                        + " > ".join(str(c) for c in cycle))
                    break
    footprint = union_area([f.folded for f in faces])
    if footprint > paper_area + 1e-6:
        problems.append(f"footprint {footprint:.2f} larger than paper {paper_area:.2f}")
    if outline is not None:
        expected = poly_area(outline)
        if abs(footprint - expected) > 1e-6:
            problems.append(
                f"footprint {footprint:.2f} != expected outline area {expected:.2f}")
        for i, f in enumerate(faces):
            for pt in f.folded:
                if not point_in_poly(pt, outline, tol=1e-6):
                    problems.append(
                        f"face {i} vertex ({pt[0]:.2f},{pt[1]:.2f}) sticks out "
                        f"of the expected outline")
                    break
    return problems


def validate_arrow(arrow, faces, next_faces=None):
    """Arrow is (src, dst, kind) with crease = perpendicular bisector,
    or (src, dst, kind, crease_a, crease_b) with an explicit crease
    segment; a panel may carry a list of arrows."""
    if not arrow:
        return []
    if isinstance(arrow, list):
        problems = []
        for a in arrow:
            problems += validate_arrow(a, faces, next_faces)
        return problems
    src, dst, _kind = arrow[0], arrow[1], arrow[2]
    problems = []
    if not point_on_paper(src, faces):
        problems.append(f"arrow tail ({src[0]:.2f},{src[1]:.2f}) is outside the paper")
    # the head must land on paper: either already there, or on the
    # paper of the next panel (a point folded out beyond the outline)
    if not (point_on_paper(dst, faces)
            or (next_faces and point_on_paper(dst, next_faces))):
        problems.append(f"arrow head ({dst[0]:.2f},{dst[1]:.2f}) is outside the paper")
    if _kind in ("TUCK", "SINK"):
        # arrow head stops where the tip disappears inside (pocket
        # mouth for TUCK, sink crease for SINK); arrow[6] is the
        # hidden tip, which must land on the next panel's paper
        # (inside the model), and arrow[7] the visible crease segs
        if len(arrow) < 8:
            problems.append(f"{_kind.lower()} arrow lacks hidden tip "
                            "/ crease segments")
        else:
            hidden = arrow[6]
            if not (next_faces and point_on_paper(hidden, next_faces)):
                problems.append(
                    f"{_kind.lower()} hidden tip "
                    f"({hidden[0]:.2f},{hidden[1]:.2f}) "
                    f"is not inside the next panel's paper")
            for seg in arrow[7]:
                for pt in seg:
                    if not point_on_paper(pt, faces):
                        problems.append(
                            f"{_kind.lower()} crease end "
                            f"({pt[0]:.2f},{pt[1]:.2f}) "
                            f"is outside the paper")
    if len(arrow) >= 5:
        for label, pt in (("crease end", arrow[3]), ("crease end", arrow[4])):
            if not point_on_paper(pt, faces):
                problems.append(
                    f"{label} ({pt[0]:.2f},{pt[1]:.2f}) is outside the paper")
    elif not crease_segments_on_paper(src, dst, faces):
        problems.append("crease line does not lie on the paper")
    return problems


def panel_states(src):
    """Face state after each top-level statement line, plus the VM."""
    lines = [l for l in src.splitlines()
             if l.strip() and not l.strip().startswith("#")]
    states, acc = [], ""
    for line in lines:
        acc += line + "\n"
        states.append(run_source(acc).state)
    return states, run_source(src)


def validate_source(src, paper_area=10000.0, outlines=None):
    problems = []
    try:
        states, vm = panel_states(src)
    except Exception as e:
        return [f"execution failed: {e}"]
    if states:
        # paper area comes from the sheet itself (rectangle support);
        # the paper_area argument is only a fallback
        paper_area = sum(poly_area(f.folded) for f in states[0].faces)
    for step, state in enumerate(states):
        outline = outlines[step] if outlines and step < len(outlines) else None
        for p in validate_state(state.faces, paper_area, outline,
                                state=state):
            problems.append(f"panel {step + 1}: {p}")
        if step < len(vm.history):
            nxt = states[step + 1].faces if step + 1 < len(states) else None
            for p in validate_arrow(vm.history[step][2], state.faces, nxt):
                problems.append(f"panel {step + 1}: {p}")
    return problems


if __name__ == "__main__":
    import pathlib
    import sys
    src = pathlib.Path(sys.argv[1]).read_text()
    probs = validate_source(src)
    if probs:
        print("INVALID diagram:")
        for p in probs:
            print(" -", p)
        sys.exit(1)
    print("diagram OK")
