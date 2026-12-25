"""Region-wise partial layer order (SPEC section 19).

The physical layer order of a folded model is not a total order of
faces: which of two pieces of paper is on top is a fact about a
*place* in the folded plane.  A flap can lie over another flap in
one region and under it in another (weaving / interlacing), and a
single bottom->top list cannot say that -- whichever way the list
orders the pair, it is locally wrong somewhere, and every consumer
that trusts the list (mountain/valley assignment, pocket checks,
rendering) inherits the error.

So the authoritative layer state is a set of relations

    LayerRelation(above, below, region)

meaning: over the folded-plane polygon ``region`` (a subset of the
overlap of the two faces), face ``above`` lies on top of face
``below``.  The same pair of faces may carry several relations
with disjoint regions, in opposite directions: that is exactly a
woven state.  What is forbidden is a cycle *at a point*: relations
whose regions have a common point and whose above/below graph
cycles there (A>B>C>A over one place, or A>B and B>A over
overlapping regions).  A cycle spread over disjoint regions is
legal and is how weaving between groups of faces looks.

The old bottom->top face list is kept as a *view*: it drives
stack-position selectors (TOPn, TOP_HALF, ...) and is the
tie-break where relations are incomplete (hand-built or imported
states).  It is no longer the layer order itself.  See
FaceState._spawn in engine2.py for how relations are carried
through an operation: relations between faces that did not move
are preserved exactly, and a moved piece is inserted into the
local stack at each point of its landing region at the depth the
operation's placement specifies, instead of being compared
globally against every staying face by list position.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Pt = tuple[float, float]
EPS_AREA = 1e-7   # below this a polygon is a numeric sliver


@dataclass(frozen=True)
class LayerRelation:
    above: int
    below: int
    region: tuple[Pt, ...]      # folded-plane polygon, subset of overlap

    @property
    def area(self) -> float:
        return poly_area(self.region)


# ---------------------------------------------------------- polygons

def signed_area(poly) -> float:
    total = 0.0
    x0, y0 = poly[-1]
    for x1, y1 in poly:
        total += x0 * y1 - x1 * y0
        x0, y0 = x1, y1
    return total / 2


def poly_area(poly) -> float:
    return abs(signed_area(poly)) if len(poly) >= 3 else 0.0


def centroid(poly) -> Pt:
    return (sum(p[0] for p in poly) / len(poly),
            sum(p[1] for p in poly) / len(poly))


def bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def bbox_overlap(a, b, tol=1e-9) -> bool:
    return not (a[2] < b[0] - tol or b[2] < a[0] - tol
                or a[3] < b[1] - tol or b[3] < a[1] - tol)


def clean_poly(poly):
    out = []
    for p in poly:
        x, y = float(p[0]), float(p[1])
        if not out or (x - out[-1][0]) ** 2 + (y - out[-1][1]) ** 2 > 1e-20:
            out.append((x, y))
    if len(out) > 1 and (out[0][0] - out[-1][0]) ** 2 \
            + (out[0][1] - out[-1][1]) ** 2 <= 1e-20:
        out.pop()
    return out if len(out) >= 3 and poly_area(out) > EPS_AREA else []


def clip_halfplane(poly, a, b, keep_positive=True):
    """Sutherland-Hodgman clip against one side of line a->b.
    Works for a concave subject; the clip side is a half-plane."""
    if not poly:
        return []
    dx, dy = b[0] - a[0], b[1] - a[1]
    sides = [dx * (p[1] - a[1]) - dy * (p[0] - a[0]) for p in poly]
    # side units are length*distance; tolerance is a distance
    eps = 1e-9 * max(1.0, math.hypot(dx, dy))
    if keep_positive:
        inside = [v >= -eps for v in sides]
    else:
        inside = [v <= eps for v in sides]
    if all(inside):
        return clean_poly(poly)
    if not any(inside):
        # still may touch the line; clean_poly drops zero area
        return clean_poly([p for p, i in zip(poly, inside) if i])
    out = []
    prev, sp, ip = poly[-1], sides[-1], inside[-1]
    for cur, sc, ic in zip(poly, sides, inside):
        if ic != ip:
            t = sp / (sp - sc) if sp != sc else 0.0
            t = max(0.0, min(1.0, t))
            out.append((prev[0] + t * (cur[0] - prev[0]),
                        prev[1] + t * (cur[1] - prev[1])))
        if ic:
            out.append(cur)
        prev, sp, ip = cur, sc, ic
    return clean_poly(out)

def clip_convex(subject, region):
    """subject clipped to convex region (either winding)."""
    if not subject or not region:
        return []
    pts = region if signed_area(region) > 0 else region[::-1]
    out = list(subject)
    for i in range(len(pts)):
        out = clip_halfplane(out, pts[i], pts[(i + 1) % len(pts)], True)
        if not out:
            break
    return out


def intersection(a, b):
    """Intersection polygon of convex a and b (faces are convex:
    sheet pieces cut by straight lines)."""
    if not bbox_overlap(bbox(a), bbox(b)):
        return []
    return clip_convex(a, b)


def subtract_convex(subject, region):
    """subject minus convex region, as a list of polygons.

    P \\ Q = union over edges of Q of (P inside the previous edges
    and outside this edge); each piece is a half-plane clipping of
    P, so convex pieces stay convex."""
    if not subject:
        return []
    if not region or not bbox_overlap(bbox(subject), bbox(region)):
        return [list(subject)]
    pts = region if signed_area(region) > 0 else region[::-1]
    pieces = []
    rest = list(subject)
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        outside = clip_halfplane(rest, a, b, keep_positive=False)
        if outside:
            pieces.append(outside)
        rest = clip_halfplane(rest, a, b, keep_positive=True)
        if not rest:
            break
    return pieces


def point_in_poly(pt, poly, tol=1e-7) -> bool:
    """Inside or on boundary (ray casting, boundary within tol)."""
    x, y = pt
    inside = False
    x1, y1 = poly[-1]
    for x2, y2 in poly:
        dx, dy = x2 - x1, y2 - y1
        cross = dx * (y - y1) - dy * (x - x1)
        if abs(cross) <= tol * (abs(dx) + abs(dy)):
            if (min(x1, x2) - tol <= x <= max(x1, x2) + tol
                    and min(y1, y2) - tol <= y <= max(y1, y2) + tol):
                return True
        if (y1 > y) != (y2 > y) and x < dx * (y - y1) / dy + x1:
            inside = not inside
        x1, y1 = x2, y2
    return inside

# ---------------------------------------------------------- relations

def derive_relations_from_order(polys):
    """Complete relations for a bottom->top list of polygons:
    every overlapping pair, higher index above, region = overlap.
    This is the layer state of a hand-built / imported total-order
    state; engine operations refine it from there."""
    boxes = [bbox(p) for p in polys]
    out = []
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            if not bbox_overlap(boxes[i], boxes[j]):
                continue
            inter = intersection(polys[i], polys[j])
            if inter:
                out.append(LayerRelation(j, i, tuple(inter)))
    return tuple(out)


def relations_at(relations, pt):
    return [r for r in relations if point_in_poly(pt, r.region)]


def above_at(relations, a, b, pt):
    """True if a is above b at pt, False if below, None if the
    relations do not decide the pair there."""
    for r in relations:
        if r.above == a and r.below == b and point_in_poly(pt, r.region):
            return True
        if r.above == b and r.below == a and point_in_poly(pt, r.region):
            return False
    return None


def _covering_relations(relations, pt, rel_boxes=None):
    if rel_boxes is None:
        return [r for r in relations if point_in_poly(pt, r.region)]
    return [r for r, b in zip(relations, rel_boxes)
            if b[0] - 1e-9 <= pt[0] <= b[2] + 1e-9
            and b[1] - 1e-9 <= pt[1] <= b[3] + 1e-9
            and point_in_poly(pt, r.region)]


def cycle_at_point(polys, relations, pt, rel_boxes=None):
    """A directed cycle in the above/below graph of relations
    covering pt, as a list of face indices, or None."""
    adj: dict[int, list[int]] = {}
    for r in _covering_relations(relations, pt, rel_boxes):
            adj.setdefault(r.above, []).append(r.below)
            adj.setdefault(r.below, [])
    color: dict[int, int] = {}
    stack: list[int] = []

    def dfs(u):
        color[u] = 1
        stack.append(u)
        for w in adj.get(u, []):
            if color.get(w) == 1:
                return stack[stack.index(w):] + [w]
            if color.get(w, 0) == 0:
                found = dfs(w)
                if found:
                    return found
        stack.pop()
        color[u] = 2
        return None

    for start in list(adj):
        if color.get(start, 0) == 0:
            found = dfs(start)
            if found:
                return found
    return None


def _scc_faces(relations):
    """Faces in a nontrivial strongly connected component of the
    pair graph (ignoring regions): only there can a point cycle
    hide.  A woven state has such components spread over disjoint
    regions, which is legal; the region check decides."""
    adj: dict[int, set[int]] = {}
    radj: dict[int, set[int]] = {}
    for r in relations:
        adj.setdefault(r.above, set()).add(r.below)
        adj.setdefault(r.below, set())
        radj.setdefault(r.below, set()).add(r.above)
        radj.setdefault(r.above, set())
    seen, order = set(), []

    def dfs(u, graph, out):
        stack = [(u, iter(sorted(graph.get(u, ()))))]
        seen.add(u)
        while stack:
            node, it = stack[-1]
            advanced = False
            for w in it:
                if w not in seen:
                    seen.add(w)
                    stack.append((w, iter(sorted(graph.get(w, ())))))
                    advanced = True
                    break
            if not advanced:
                out.append(node)
                stack.pop()

    for u in list(adj):
        if u not in seen:
            dfs(u, adj, order)
    seen.clear()
    comps = []
    for u in reversed(order):
        if u not in seen:
            comp: list[int] = []
            dfs(u, radj, comp)
            if len(comp) > 1:
                comps.append(set(comp))
    return comps


def find_layer_cycle(polys, relations):
    """Find a point where the layer relations cycle, or None.

    Candidate points are relation-region centroids and centroids
    of pairwise intersections of regions inside a strongly
    connected component of the pair graph.  A cycle at a point
    lives in the intersection of its edge regions; that
    intersection contains the centroid of some pairwise
    intersection of those regions unless the common intersection
    is thinner than every pairwise one, in which case the
    pairwise centroid still lies in at least the two regions
    involved and the check is repeated there -- in practice the
    fixtures and imported states this guards are small, and
    engine-derived relations are acyclic by construction (see
    engine2._spawn).  Opposite relations over overlapping
    regions (the 2-cycle) are always checked exactly."""
    # exact 2-cycle check, grouped by pair
    by_pair: dict[tuple[int, int], list[LayerRelation]] = {}
    for r in relations:
        by_pair.setdefault(tuple(sorted((r.above, r.below))), []).append(r)
    for pair, rels in by_pair.items():
        for r in rels:
            for s in rels:
                if r.above == s.below and r.below == s.above:
                    inter = intersection(r.region, s.region)
                    if inter:
                        return centroid(inter), [r.above, r.below, r.above]
    comps = _scc_faces(relations)
    if not comps:
        return None
    in_scc = set().union(*comps)
    rels = [r for r in relations
            if r.above in in_scc and r.below in in_scc]
    candidates = [centroid(r.region) for r in rels]
    if len(rels) <= 300:
        boxes = [bbox(r.region) for r in rels]
        for i in range(len(rels)):
            for j in range(i + 1, len(rels)):
                if bbox_overlap(boxes[i], boxes[j]):
                    inter = intersection(rels[i].region, rels[j].region)
                    if inter:
                        candidates.append(centroid(inter))
    rel_boxes = [bbox(r.region) for r in relations]
    for pt in candidates:
        cycle = cycle_at_point(polys, relations, pt, rel_boxes)
        if cycle:
            return pt, cycle
    return None


def validate_relations(polys, relations):
    """Reject explicit relations that cannot be a physical layer
    state: bad indices, a face above itself, a region outside the
    overlap of its two faces, opposite relations over overlapping
    regions, or a cycle at a point.  Incompleteness is allowed
    (unknown pairs fall back to the list view)."""
    n = len(polys)
    for r in relations:
        if not (0 <= r.above < n and 0 <= r.below < n):
            raise ValueError(
                f"layer relation face index out of range: {r}")
        if r.above == r.below:
            raise ValueError(f"face {r.above} is above itself "
                             f"over region {r.region}")
        if poly_area(r.region) <= EPS_AREA:
            raise ValueError(f"layer relation region has no area: {r}")
        # faces are convex, so region vertices inside both faces
        # puts the whole region inside their overlap (a vertex
        # average centroid can fall outside a concave region)
        if not all(point_in_poly(v, polys[r.above], tol=1e-6)
                   and point_in_poly(v, polys[r.below], tol=1e-6)
                   for v in r.region):
            raise ValueError(
                f"layer relation region {r.region} is not inside "
                f"the overlap of faces {r.above} and {r.below}")
    found = find_layer_cycle(polys, relations)
    if found:
        pt, cycle = found
        raise ValueError(
            "layer order cycle at point "
            f"({pt[0]:.3f},{pt[1]:.3f}): "
            + " > ".join(str(c) for c in cycle)
            + " (relations over one place must be acyclic; "
              "weaving needs disjoint regions)")


def stack_at(polys, relations, pt, rel_boxes=None):
    """Faces covering pt, bottom -> top by the relations there.
    Pairs the relations do not decide keep list order (the view);
    a cycle at pt raises instead of inventing an order."""
    covering = [i for i, p in enumerate(polys) if point_in_poly(pt, p)]
    if len(covering) <= 1:
        return covering
    cycle = cycle_at_point(polys, relations, pt, rel_boxes)
    if cycle:
        raise ValueError(
            f"layer order cycle at ({pt[0]:.3f},{pt[1]:.3f}): "
            + " > ".join(str(c) for c in cycle))
    # topological order, list index as tie-break: repeatedly take
    # the lowest-index covering face that is not above any other
    # remaining covering face at pt
    above = {i: set() for i in covering}   # faces i is above
    for r in _covering_relations(relations, pt, rel_boxes):
        if r.above in above and r.below in above:
            above[r.above].add(r.below)
    remaining = list(covering)
    out = []
    while remaining:
        ready = [i for i in remaining
                 if not (above[i] & set(remaining))]
        if not ready:                      # cycle slipped through
            raise ValueError(f"layer order cycle at {pt}")
        i = min(ready)
        out.append(i)
        remaining.remove(i)
    return out


def topmost_at(polys, relations, pt):
    stack = stack_at(polys, relations, pt)
    return stack[-1] if stack else None


def transform_relations(relations, apply_pt, swap=False, index_map=None):
    """Relations carried through a rigid motion of the whole model
    (rotate: same direction; turn over: direction inverts)."""
    out = []
    for r in relations:
        above, below = (r.below, r.above) if swap else (r.above, r.below)
        if index_map is not None:
            above, below = index_map[above], index_map[below]
        region = tuple(apply_pt(p) for p in r.region)
        if poly_area(region) > EPS_AREA:
            out.append(LayerRelation(above, below, region))
    return tuple(out)


# ---------------------------------------------------------- rendering

def visible_pieces(polys, relations):
    """The visible part of each face: its polygon minus the
    regions where another face lies above it.  Returns a list of
    (face_index, piece_polygon, depth, has_below) where depth is
    the face's rank in the local stack at the piece centroid
    (0 = bottom of that stack, 1 = top) for shading, and
    has_below says another face lies under it there (so a layer
    edge line belongs inside the piece).  Pieces partition the
    footprint: drawing them in any order paints exactly the
    topmost face at every point, which a painter's algorithm over
    the total-order list cannot do for a woven state.

    Pairs the relations do not decide fall back to list order
    (higher index above), matching stack_at."""
    pair_regions: dict[tuple[int, int], list[LayerRelation]] = {}
    for r in relations:
        pair_regions.setdefault(
            tuple(sorted((r.above, r.below))), []).append(r)
    boxes = [bbox(p) for p in polys]
    rel_boxes = [bbox(r.region) for r in relations]
    out = []
    for i, poly in enumerate(polys):
        pieces = [list(poly)]
        # regions where another face is above i
        for r in relations:
            if r.below != i:
                continue
            pieces = [q for piece in pieces
                      for q in subtract_convex(piece, r.region)]
            if not pieces:
                break
        # unknown pairs: list order decides (higher index above i)
        if pieces:
            for j in range(i + 1, len(polys)):
                if not bbox_overlap(boxes[i], boxes[j]):
                    continue
                rels = pair_regions.get(tuple(sorted((i, j))), [])
                over = intersection(polys[i], polys[j])
                if not over:
                    continue
                # the part of the overlap not already decided
                # in i's favour is list-order territory
                unknown = [over]
                for r in rels:
                    if r.above == i:
                        unknown = [q for piece in unknown
                                   for q in subtract_convex(piece,
                                                           r.region)]
                for region in unknown:
                    pieces = [q for piece in pieces
                              for q in subtract_convex(piece, region)]
                    if not pieces:
                        break
                if not pieces:
                    break
        for piece in pieces:
            if poly_area(piece) <= EPS_AREA:
                continue
            c = centroid(piece)
            try:
                stack = stack_at(polys, relations, c, rel_boxes)
            except ValueError:
                stack = [k for k, p in enumerate(polys)
                         if point_in_poly(c, p)]
            if i in stack and len(stack) > 1:
                depth = stack.index(i) / (len(stack) - 1)
                has_below = stack.index(i) > 0
            else:
                depth, has_below = 1.0, False
            out.append((i, piece, depth, has_below))
    return out


def layer_depths(polys, relations=None):
    """Shading depth per face: rank among the faces covering its
    centroid in the local stack there, not its index in the whole
    list.  A flat precreased sheet shades uniformly (its
    subdivision faces are not layers); a buried face shades
    darker than the one on top of it at that place."""
    if relations is None:
        relations = derive_relations_from_order(polys)
    depths = []
    rel_boxes = [bbox(r.region) for r in relations]
    for i, poly in enumerate(polys):
        c = centroid(poly)
        try:
            stack = stack_at(polys, relations, c, rel_boxes)
        except ValueError:
            stack = [k for k, p in enumerate(polys)
                     if point_in_poly(c, p)]
        if i in stack and len(stack) > 1:
            depths.append(stack.index(i) / (len(stack) - 1))
        else:
            depths.append(1.0 if stack else 0.0)
    return depths
