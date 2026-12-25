"""Face-graph origami engine.

Paper is a subdivision into faces (cells). Each face knows its polygon in
the ORIGINAL sheet and an affine transform to its folded position.
Faces sharing an edge in the original sheet are physically connected.
A fold is rejected if it would tear a connection: any connected pair
split by the fold must share an edge lying exactly on the crease line.
This catches pocket/layer impossibilities a plain layer stack cannot.

Layer order is a region-wise partial order, not the bottom->top
face list (SPEC section 19, layer_order.py): FaceState.layer_relations
holds (above, below, region) facts over folded-plane regions, so a
woven state -- A over B here, under B there -- is representable.
The face list remains only as a view / tie-break; layer
selectors name faces by place or sheet identity (front_at,
orig_region, union), never by global list position.
Mountain/valley history is likewise state: FaceState.creases records
(original-sheet segment, kind) with the kind relative to the FRONT
side of the sheet, appended by every operation that folds a crease,
so the crease pattern assignment comes from history, not from
estimating local order out of a global list.
"""
from __future__ import annotations
import math
from dataclasses import dataclass
from layer_order import (LayerRelation, above_at as _above_at,
                         bbox as _bbox, bbox_overlap as _bbox_overlap,
                         centroid as _centroid,
                         derive_relations_from_order,
                         intersection as _intersection,
                         point_in_poly as _point_in_poly,
                         poly_area as _poly_area,
                         stack_at as _stack_at,
                         subtract_convex as _subtract_convex,
                         transform_relations, validate_relations)
from orilang import clip, reflect, side_of, area, Layer, OrigamiState

Pt = tuple[float, float]
Mat = tuple[float, float, float, float, float, float]  # a,b,c,d,e,f: x'=ax+by+e y'=cx+dy+f
IDENT: Mat = (1,0,0,1,0,0)

def apply(m: Mat, p: Pt) -> Pt:
    a,b,c,d,e,f = m
    return (a*p[0]+b*p[1]+e, c*p[0]+d*p[1]+f)

def compose(m2: Mat, m1: Mat) -> Mat:
    a2,b2,c2,d2,e2,f2 = m2; a1,b1,c1,d1,e1,f1 = m1
    return (a2*a1+b2*c1, a2*b1+b2*d1, c2*a1+d2*c1, c2*b1+d2*d1,
            a2*e1+b2*f1+e2, c2*e1+d2*f1+f2)

def reflect_mat(a: Pt, b: Pt) -> Mat:
    # reflection across line a->b as affine matrix, via basis
    o = reflect((0.0,0.0), a, b)
    x = reflect((1.0,0.0), a, b); y = reflect((0.0,1.0), a, b)
    return (x[0]-o[0], y[0]-o[0], x[1]-o[1], y[1]-o[1], o[0], o[1])

def invert(m: Mat) -> Mat:
    a,b,c,d,e,f = m; det = a*d-b*c
    ia, ib, ic, idd = d/det, -b/det, -c/det, a/det
    return (ia, ib, ic, idd, -(ia*e+ib*f), -(ic*e+idd*f))

@dataclass
class Face:
    orig: list[Pt]      # polygon in original sheet
    mat: Mat = IDENT    # orig -> folded
    @property
    def folded(self) -> list[Pt]:
        return [apply(self.mat, p) for p in self.orig]
    @property
    def side(self) -> str:
        return "FRONT" if self.mat[0]*self.mat[3]-self.mat[1]*self.mat[2] > 0 else "BACK"

def shared_edge(f1: Face, f2: Face):
    """Shared segment in original sheet, or None."""
    pts = []
    for p in f1.orig:
        for q in f2.orig:
            if math.dist(p, q) < 1e-7: pts.append(p)
    # also vertices of one lying on edge of other
    def on_seg(p, a, b):
        return abs(side_of(p, a, b)) < 1e-7 and min(a[0],b[0])-1e-7 <= p[0] <= max(a[0],b[0])+1e-7 \
               and min(a[1],b[1])-1e-7 <= p[1] <= max(a[1],b[1])+1e-7
    for p in f1.orig:
        for i in range(len(f2.orig)):
            if on_seg(p, f2.orig[i], f2.orig[(i+1)%len(f2.orig)]): pts.append(p)
    for p in f2.orig:
        for i in range(len(f1.orig)):
            if on_seg(p, f1.orig[i], f1.orig[(i+1)%len(f1.orig)]): pts.append(p)
    uniq = []
    for p in pts:
        if not any(math.dist(p, u) < 1e-7 for u in uniq): uniq.append(p)
    if len(uniq) >= 2:
        # farthest pair
        best = max(((math.dist(p,q), p, q) for p in uniq for q in uniq), default=None)
        if best and best[0] > 1e-7: return (best[1], best[2])
    return None

def _affine_map(src, dst):
    """Rigid affine map sending triangle src to triangle dst."""
    (x1, y1), (x2, y2), (x3, y3) = src
    (u1, v1), (u2, v2), (u3, v3) = dst
    den = (x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1)
    if abs(den) < 1e-12:
        raise ValueError("degenerate source triangle")
    a = ((u2 - u1) * (y3 - y1) - (u3 - u1) * (y2 - y1)) / den
    b = ((u3 - u1) * (x2 - x1) - (u2 - u1) * (x3 - x1)) / den
    c = ((v2 - v1) * (y3 - y1) - (v3 - v1) * (y2 - y1)) / den
    d = ((v3 - v1) * (x2 - x1) - (v2 - v1) * (x3 - x1)) / den
    if (abs(a * a + c * c - 1) > 1e-9 or abs(b * b + d * d - 1) > 1e-9
            or abs(a * b + c * d) > 1e-9
            or abs(abs(a * d - b * c) - 1) > 1e-9):
        raise ValueError("piece map is not rigid (would stretch paper)")
    return (a, b, c, d, u1 - a * x1 - b * y1, v1 - c * x1 - d * y1)


def _clip_poly(poly, region):
    signed = sum(region[i][0] * region[(i + 1) % len(region)][1]
                 - region[(i + 1) % len(region)][0] * region[i][1]
                 for i in range(len(region)))
    pts = region if signed > 0 else region[::-1]
    out = poly
    for i in range(len(pts)):
        out = clip(out, pts[i], pts[(i + 1) % len(pts)], True)
        if not out:
            break
    return out


def _piece(face, region, dst_tri):
    """The part of face inside folded region, rigidly mapped so
    region lands on dst_tri (identity when dst_tri == region)."""
    pf = _clip_poly(face.folded, region)
    if not pf or area(pf) < 1e-9:
        return None
    inv = invert(face.mat)
    po = [apply(inv, p) for p in pf]
    return Face(po, compose(_affine_map(region[:3], dst_tri), face.mat))


def _check_state(faces, size, what):
    total = sum(area(f.folded) for f in faces)
    if abs(total - size * size) > 1e-6:
        raise ValueError(f"{what}: face area {total} != sheet area")
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            edge = shared_edge(faces[i], faces[j])
            if edge is None:
                continue
            p = [apply(faces[i].mat, edge[0]), apply(faces[i].mat, edge[1])]
            q = [apply(faces[j].mat, edge[0]), apply(faces[j].mat, edge[1])]
            dist = min(max(math.dist(p[0], q[0]), math.dist(p[1], q[1])),
                       max(math.dist(p[0], q[1]), math.dist(p[1], q[0])))
            bent = (min(math.dist(p[0], q[0]), math.dist(p[0], q[1]),
                        math.dist(p[1], q[0]), math.dist(p[1], q[1])) < 1e-6
                    and abs(math.dist(*p) - math.dist(*q)) < 1e-6)
            if dist > 1e-6 and not bent:
                raise ValueError(
                    f"{what}: hinge between faces {i} and {j} would tear "
                    f"(shared edge lands {dist:.3f} apart)")


def _union_area(polys):
    """Exact union area by slab decomposition (same algorithm as
    validate.union_area; duplicated here because validate imports
    the compiler, which imports this module)."""
    xs = [p[0] for poly in polys for p in poly]
    edges = [(poly[i], poly[(i + 1) % len(poly)])
             for poly in polys for i in range(len(poly))]
    for (a, b) in edges:
        for (c, d) in edges:
            den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
            if abs(den) < 1e-12:
                continue
            t = ((c[0] - a[0]) * (d[1] - c[1])
                 - (c[1] - a[1]) * (d[0] - c[0])) / den
            u = ((c[0] - a[0]) * (b[1] - a[1])
                 - (c[1] - a[1]) * (b[0] - a[0])) / den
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


def _segment_covered(seg, recorded, kind):
    """True if recorded crease segments of the given kind cover seg
    (collinear overlapping intervals cover the whole segment)."""
    a, b = seg
    d = (b[0] - a[0], b[1] - a[1])
    length = math.hypot(*d)
    if length < 1e-9:
        return False
    u = (d[0] / length, d[1] / length)
    intervals = []
    for p, q, k in recorded:
        if k != kind:
            continue
        # both endpoints on the line through seg?
        if (abs((p[0] - a[0]) * u[1] - (p[1] - a[1]) * u[0]) > 1e-6
                or abs((q[0] - a[0]) * u[1] - (q[1] - a[1]) * u[0]) > 1e-6):
            continue
        t0 = (p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1]
        t1 = (q[0] - a[0]) * u[0] + (q[1] - a[1]) * u[1]
        intervals.append((min(t0, t1), max(t0, t1)))
    covered = 0.0
    for t0, t1 in sorted(intervals):
        if t0 > covered + 1e-6:
            return False
        covered = max(covered, t1)
    return covered >= length - 1e-6


def flip_kind(kind):
    return "MOUNTAIN" if kind == "VALLEY" else "VALLEY"


def sheet_kind(viewer_kind, face_side):
    """Crease kind relative to the FRONT side of the sheet, from
    the kind as seen by the viewer folding a face whose showing
    side is face_side.  Valley as seen looking at the back of the
    sheet is mountain from the front.  Crease records store the
    sheet-relative kind, so they stay meaningful after turn_over
    and can be read straight into a crease pattern (whose
    assignment convention is front-side)."""
    return viewer_kind if face_side == "FRONT" else flip_kind(viewer_kind)


def _point_on_segment(pt, a, b, tol=1e-5):
    d = (b[0] - a[0], b[1] - a[1])
    length = math.hypot(*d)
    if length < 1e-12:
        return math.dist(pt, a) <= tol
    if abs((pt[0] - a[0]) * d[1] - (pt[1] - a[1]) * d[0]) / length > tol:
        return False
    t = ((pt[0] - a[0]) * d[0] + (pt[1] - a[1]) * d[1]) / (length * length)
    return -1e-9 <= t <= 1 + 1e-9


def latest_crease_kind(seg, recorded):
    """Kind of the most recent recorded crease covering the
    midpoint of seg (original-sheet coordinates), or None.
    Records are chronological: a crease folded valley, unfolded
    and refolded mountain carries both records and the latest
    one is the current assignment."""
    mid = ((seg[0][0] + seg[1][0]) / 2, (seg[0][1] + seg[1][1]) / 2)
    for p, q, kind in reversed(recorded):
        if _point_on_segment(mid, p, q):
            return kind
    return None


def _latest_kind_covers(seg, recorded, kind):
    """True if every part of seg's latest recorded kind is kind
    (a segment precreased valley then refolded mountain is
    mountain, even though valley records still cover it)."""
    a, b = seg
    d = (b[0] - a[0], b[1] - a[1])
    length = math.hypot(*d)
    if length < 1e-9:
        return False
    ts = [0.0, 1.0]
    for p, q, _k in recorded:
        for pt in (p, q):
            if _point_on_segment(pt, a, b, tol=1e-6):
                ts.append(((pt[0] - a[0]) * d[0]
                           + (pt[1] - a[1]) * d[1]) / (length * length))
    ts = sorted(set(round(t, 12) for t in ts))
    for t0, t1 in zip(ts, ts[1:]):
        if t1 - t0 < 1e-12:
            continue
        tm = (t0 + t1) / 2
        sub = ((a[0] + t0 * d[0], a[1] + t0 * d[1]),
               (a[0] + t1 * d[0], a[1] + t1 * d[1]))
        if latest_crease_kind(sub, recorded) != kind:
            return False
    return True


def _top_group(faces, target_area, what):
    """Split faces into (rest, top group) where the top group is the
    smallest suffix whose total area is target_area.  Layer groups
    are identified by area, not face count, so the same operation
    works whether the flap is two quarter-sheet faces (crane) or
    four eighth-sheet faces (kohaku crane, folded in half twice
    before the squash)."""
    total = 0.0
    for k in range(len(faces) - 1, -1, -1):
        total += area(faces[k].folded)
        if abs(total - target_area) < 1e-6:
            return faces[:k], faces[k:]
        if total > target_area + 1e-6:
            break
    raise ValueError(f"{what}: no top layer group of area {target_area}")


def narrow_lower_geometry(left, right, bottom, axis):
    """Geometry of folding the two lower edges of a bird base to its
    centre line (crane reference step 12).

    left/right are the side corners, bottom the lower point, axis a
    point on the centre line above bottom (the upper tip).  The
    lower edges bottom->left and bottom->right fold onto the centre
    line, so each side corner lands at dst on the axis at distance
    |bottom-left| from bottom.  Each crease is the angle bisector at
    bottom; it does NOT stop at the left-right line -- it runs on
    into the upper triangle and ends where it meets the upper edge
    left->axis (resp. right->axis).  The flap that folds therefore
    includes the lower corner of the upper triangle on each side
    (the small triangles just above the left-right line move with
    the flap); only the central part of the upper thick triangle
    stays.  Returns (dst, crease_left_top, crease_right_top), the
    crease tops lying on the upper edges.
    Raises if the four points do not form that symmetric kite."""
    L, R, B, A = (tuple(map(float, p)) for p in (left, right, bottom, axis))
    if abs(math.dist(B, L) - math.dist(B, R)) > 1e-6:
        raise ValueError("narrow_lower: side corners not equidistant from bottom")
    ax = (A[0] - B[0], A[1] - B[1])
    n = math.hypot(*ax)
    if n < 1e-9:
        raise ValueError("narrow_lower: axis point coincides with bottom")
    u = (ax[0] / n, ax[1] / n)
    mid = ((L[0] + R[0]) / 2, (L[1] + R[1]) / 2)
    # midpoint of left/right must lie on the axis, left-right across it
    if abs((mid[0] - B[0]) * u[1] - (mid[1] - B[1]) * u[0]) > 1e-6:
        raise ValueError("narrow_lower: left/right midpoint is not on the axis")
    if abs((R[0] - L[0]) * u[0] + (R[1] - L[1]) * u[1]) > 1e-6:
        raise ValueError("narrow_lower: left-right is not perpendicular to the axis")
    if (mid[0] - B[0]) * u[0] + (mid[1] - B[1]) * u[1] <= 0:
        raise ValueError("narrow_lower: side corners are not above the bottom point")
    d = math.dist(B, L)
    dst = (B[0] + u[0] * d, B[1] + u[1] * d)

    def crease_top(corner):
        v = ((corner[0] - B[0]) / d, (corner[1] - B[1]) / d)
        direction = (u[0] + v[0], u[1] + v[1])  # angle bisector at bottom
        # intersect B + t*direction with the upper edge corner->axis:
        # the crease crosses the left-right line and ends on the
        # upper edge, so the flap includes the upper triangle's
        # lower corner on this side
        e = (A[0] - corner[0], A[1] - corner[1])
        den = direction[0] * e[1] - direction[1] * e[0]
        if abs(den) < 1e-12:
            raise ValueError("narrow_lower: crease does not meet the upper edge")
        t = ((corner[0] - B[0]) * e[1] - (corner[1] - B[1]) * e[0]) / den
        s = ((corner[0] - B[0]) * direction[1]
             - (corner[1] - B[1]) * direction[0]) / den
        if t <= 0 or not (0 < s < 1):
            raise ValueError("narrow_lower: crease top is not on the upper edge")
        return (B[0] + t * direction[0], B[1] + t * direction[1])

    return dst, crease_top(L), crease_top(R)


def _mat_close(a, b, tol=1e-6):
    return max(abs(x - y) for x, y in zip(a, b)) <= tol


def _edge_overlap(p1, p2, q1, q2):
    """Collinear overlap segment of edges p1-p2 and q1-q2 in the
    original sheet, or None.  This is the exact shared segment of
    two orig faces along those edges: a T-junction (one face's
    edge is a subsegment of another's) overlaps partially, and
    faces that only meet at a point do not overlap."""
    d = (p2[0] - p1[0], p2[1] - p1[1])
    length = math.hypot(*d)
    if length < 1e-12 or math.dist(q1, q2) < 1e-12:
        return None
    u = (d[0] / length, d[1] / length)
    for q in (q1, q2):
        if abs(u[0] * (q[1] - p1[1]) - u[1] * (q[0] - p1[0])) > 1e-7:
            return None
    ts = [u[0] * (q[0] - p1[0]) + u[1] * (q[1] - p1[1])
          for q in (q1, q2)]
    lo, hi = max(0.0, min(ts)), min(length, max(ts))
    if hi - lo <= 1e-9:
        return None
    return ((p1[0] + u[0] * lo, p1[1] + u[1] * lo),
            (p1[0] + u[0] * hi, p1[1] + u[1] * hi))


def _hinge_segments(faces):
    """Every hinge of the face graph: (i, j, seg) for faces i, j
    sharing the original-sheet segment seg.  A pair of faces can
    share more than one disjoint segment (non-convex pieces);
    each is its own hinge.  Collinear contiguous pieces of one
    shared edge (an edge subdivided by a vertex on one side) are
    merged into one segment."""
    boxes = [_bbox(f.orig) for f in faces]
    hinges = []
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            if not _bbox_overlap(boxes[i], boxes[j], tol=1e-7):
                continue
            segs = []
            fi, fj = faces[i].orig, faces[j].orig
            for a in range(len(fi)):
                for b in range(len(fj)):
                    ov = _edge_overlap(fi[a], fi[(a + 1) % len(fi)],
                                       fj[b], fj[(b + 1) % len(fj)])
                    if ov is not None:
                        segs.append(ov)
            merged = []
            for seg in segs:
                for k, old in enumerate(merged):
                    d = (old[1][0] - old[0][0], old[1][1] - old[0][1])
                    n = math.hypot(*d)
                    u = (d[0] / n, d[1] / n)
                    if any(abs(u[0] * (p[1] - old[0][1])
                               - u[1] * (p[0] - old[0][0])) > 1e-7
                           for p in seg):
                        continue
                    ts = [u[0] * (p[0] - old[0][0])
                          + u[1] * (p[1] - old[0][1])
                          for p in (old[0], old[1], seg[0], seg[1])]
                    if min(ts[2:]) > max(ts[:2]) + 1e-7 \
                            or min(ts[:2]) > max(ts[2:]) + 1e-7:
                        continue        # disjoint: separate hinge
                    pts = [old[0], old[1], seg[0], seg[1]]
                    merged[k] = (pts[ts.index(min(ts))],
                                 pts[ts.index(max(ts))])
                    break
                else:
                    merged.append(seg)
            for seg in merged:
                hinges.append((i, j, seg))
    return hinges


class FaceState:
    def __init__(self, faces: list[Face], size: float = 100.0,
                 width=None, height=None, creases=(),
                 layer_relations=None, _trusted_relations=False):
        # faces is the bottom->top LIST VIEW (stack-position
        # selectors, rendering tie-break).  The layer order itself
        # is layer_relations, a region-wise partial order; see
        # layer_order.py and SPEC section 19.
        self.faces = faces
        self.size = size
        self.width = size if width is None else width
        self.height = size if height is None else height
        # Crease history: (orig_a, orig_b, kind) segments in
        # original-sheet coordinates, kind relative to the FRONT
        # side of the sheet (sheet_kind), in chronological order.
        # A crease is not just a drawn line: precrease() splits
        # faces along it, so the subdivision (and this record)
        # survives unfolding and later operations, and every
        # operation that folds a crease appends its record, so the
        # mountain/valley assignment of the crease pattern is read
        # from history instead of estimated from a global layer
        # list.  collapse_waterbomb checks these records instead
        # of trusting that the sheet was precreased.  Orig
        # coordinates make the record independent of where the
        # model currently sits in the plane.
        self.creases = tuple(creases)
        if layer_relations is None:
            # Hand-built / imported total-order state: the list is
            # all the layer information there is, so derive the
            # complete relations it implies.
            layer_relations = derive_relations_from_order(
                [f.folded for f in faces])
        elif not _trusted_relations:
            validate_relations([f.folded for f in faces],
                               layer_relations)
        self.layer_relations = tuple(layer_relations)
        self._rel_boxes = None

    @property
    def area(self):
        return self.width * self.height

    # --- layer-order queries (partial order, not the list view) --
    def layer_order_view(self):
        """Bottom->top face indices of the list view.  This is a
        view for stack-position selectors and tie-breaking, NOT
        the layer order: in a woven state no total order agrees
        with the relations everywhere."""
        return list(range(len(self.faces)))

    def stack_at(self, pt):
        """Faces covering pt, bottom -> top in the local stack
        there (relations at pt; list order breaks ties)."""
        if self._rel_boxes is None:
            self._rel_boxes = [_bbox(r.region)
                               for r in self.layer_relations]
        return _stack_at([f.folded for f in self.faces],
                         self.layer_relations, tuple(pt),
                         self._rel_boxes)

    def topmost_at(self, pt):
        stack = self.stack_at(pt)
        return stack[-1] if stack else None

    def above_at(self, a, b, pt):
        """True/False if face a is above/below face b at pt,
        None if the relations do not decide the pair there."""
        return _above_at(self.layer_relations, a, b, tuple(pt))

    def _spawn(self, faces, creases=None, layer_relations=None,
               _rigid=None):
        """Next state with these faces.  Unless relations are given
        explicitly or the whole model moved rigidly (_rigid =
        (apply_pt, swap_direction, index_map), turn_over/rotate),
        relations and crease history are carried through the
        transition by _transition_relations: staying faces keep
        their relations exactly, moved pieces are inserted into
        the local stack at their landing place, and folded hinges
        whose mountain/valley kind is new or flipped are recorded.
        """
        new_creases = (self.creases if creases is None
                       else tuple(creases))
        if layer_relations is not None:
            relations = tuple(layer_relations)
        elif _rigid is not None:
            apply_pt, swap, index_map = _rigid
            relations = transform_relations(
                self.layer_relations, apply_pt, swap=swap,
                index_map=index_map)
        else:
            relations, auto = self._transition_relations(
                faces, new_creases)
            new_creases = new_creases + tuple(auto)
        return FaceState(faces, self.size, self.width, self.height,
                         new_creases, layer_relations=relations,
                         _trusted_relations=True)

    def _transition_relations(self, faces, new_creases):
        """Relations + auto-recorded creases for a state reached
        by an operation from self.

        Lineage: every new face's orig polygon is a piece of one
        old face's orig polygon (operations only subdivide), so
        its ancestor is the old face containing its orig centroid.
        A piece whose transform is unchanged stayed; the rest
        moved.  Then, per overlapping pair of new faces:

        - both stayed: the old relation between their ancestors,
          clipped to the pieces' overlap.  This is the fix for
          reverse_points: the stump and the body do not move, so
          their local order is whatever it was, even though the
          operation rewrites the global list around them.
        - both moved: list order over the overlap (a bundle that
          flips over reverses its internal order, which is what
          the operation's list placement says).
        - one moved (M), one stayed (S): M is inserted into the
          local stack of staying faces at each point of the
          overlap, at depth t = the number of staying faces
          covering that point that sit below M in the operation's
          list placement.  TOP placement is t = all of them,
          BOTTOM is t = 0, INSIDE/tuck/sink placements land in
          the middle of the *local* stack -- below the front
          wall and above the back wall at that place, whatever
          unrelated faces the global list interleaves.  The
          overlap is subdivided by the staying faces whose
          coverage can change the comparison, so the direction
          is exact per sub-region, not sampled.

        Acyclicity at a point follows by induction: staying faces
        keep their (acyclic) local order, moved pieces keep list
        order among themselves, and each moved piece's insertion
        depth is monotone in its list position, so assigning
        staying faces their local rank and moved pieces depth
        minus a list-order epsilon is a strict key for every
        relation at that point.

        Crease auto-recording: a folded hinge (adjacent faces
        overlapping on the same side of their shared edge) whose
        kind -- from the local relation at the hinge: upper face
        showing BACK is valley, FRONT is mountain -- is not the
        latest recorded kind for that segment gets a record.
        Operations that know their crease kind record it
        explicitly before spawning and win over this derivation
        (the operation knows its fold direction; a relation that
        disagrees at that hinge is reported by fold_io as an
        assignment disagreement, not silently obeyed);
        rewrites with no single crease line (collapse_pocket,
        petal_fold, open_pocket_squash, collapse_waterbomb) get
        their new/flipped hinges recorded here, from the local
        relation at the hinge rather than the global list.
        Bent hinges (shared edge images apart) are skipped: their
        kind is whatever history already recorded, and fold_io
        falls back to the local relation if there is none."""
        old_polys = [f.folded for f in self.faces]
        new_polys = [f.folded for f in faces]
        old_orig_boxes = [_bbox(f.orig) for f in self.faces]
        ancestor, stayed = [], []
        for face in faces:
            cen = _centroid(face.orig)
            anc = None
            for i, old in enumerate(self.faces):
                b = old_orig_boxes[i]
                if (b[0] - 1e-9 <= cen[0] <= b[2] + 1e-9
                        and b[1] - 1e-9 <= cen[1] <= b[3] + 1e-9
                        and _point_in_poly(cen, old.orig)):
                    anc = i
                    break
            ancestor.append(anc)
            stayed.append(
                anc is not None and max(
                    abs(a - b) for a, b in zip(
                        face.mat, self.faces[anc].mat)) < 1e-7)
        old_by_pair: dict[tuple[int, int], list] = {}
        for r in self.layer_relations:
            old_by_pair.setdefault(
                tuple(sorted((r.above, r.below))), []).append(
                    (r, _bbox(r.region)))
        # spatial index of old relation regions, for direction()
        rel_index: dict[tuple[int, int], list] = {}
        for r in self.layer_relations:
            rb = _bbox(r.region)
            for gx in range(int(rb[0] // 10), int(rb[2] // 10) + 1):
                for gy in range(int(rb[1] // 10),
                                int(rb[3] // 10) + 1):
                    rel_index.setdefault((gx, gy), []).append((r, rb))
        new_boxes = [_bbox(p) for p in new_polys]
        relations: list[LayerRelation] = []
        pair_overlap: dict[tuple[int, int], list] = {}
        for i in range(len(faces)):
            for j in range(i + 1, len(faces)):
                if not _bbox_overlap(new_boxes[i], new_boxes[j]):
                    continue
                inter = _intersection(new_polys[i], new_polys[j])
                if not inter:
                    continue
                pair_overlap[(i, j)] = inter
                if stayed[i] and stayed[j]:
                    if ancestor[i] == ancestor[j]:
                        continue
                    rels = old_by_pair.get(tuple(sorted(
                        (ancestor[i], ancestor[j]))), [])
                    for r, _rb in rels:
                        clipped = _intersection(r.region, inter)
                        if clipped:
                            above = i if r.above == ancestor[i] else j
                            below = j if above == i else i
                            relations.append(LayerRelation(
                                above, below, tuple(clipped)))
                    # No old relation: the pair was undecided
                    # before and neither face moved, so it stays
                    # undecided (list view breaks the tie).
                elif stayed[i] != stayed[j]:
                    moved, stay = (j, i) if stayed[i] else (i, j)
                    relations.extend(self._moved_staying_relations(
                        faces, new_polys, ancestor, stayed,
                        old_by_pair, moved, stay, inter, rel_index))
                else:
                    relations.append(LayerRelation(j, i, tuple(inter)))
        auto = self._auto_record_creases(
            faces, new_polys, relations, pair_overlap, new_creases,
            stayed=stayed)
        return tuple(relations), auto

    def _moved_staying_relations(self, faces, new_polys, ancestor,
                                 stayed, old_by_pair, moved, stay,
                                 overlap, rel_index=None):
        """Relations between a moved piece and a staying face over
        their overlap, by local-stack insertion (see
        _transition_relations)."""
        staying = [k for k in range(len(faces)) if stayed[k]]
        if staying and moved > max(staying):
            return [LayerRelation(moved, stay, tuple(overlap))]
        if staying and moved < min(staying):
            return [LayerRelation(stay, moved, tuple(overlap))]
        ob = _bbox(overlap)
        stay_boxes = {k: _bbox(new_polys[k]) for k in staying}
        staying = [k for k in staying
                   if _bbox_overlap(stay_boxes[k], ob)]

        def direction(pt):
            # Local stack of the staying faces covering pt, bottom
            # -> top, respecting the old relations there (list
            # order breaks ties where relations are undecided).
            # rank = stay's position in that stack; t = how many
            # covering staying faces sit below the moved piece in
            # list placement, i.e. the depth at which the operation
            # inserts it into the local stack.  Moved is above stay
            # iff rank < t.  Counting only decided-below faces for
            # rank would be inconsistent when relations are
            # incomplete (a face above stay could count fewer
            # below-faces than stay), which produced point cycles
            # in the crane's reverse step; the topological stack
            # rank cannot.
            covering = [k for k in staying
                        if stay_boxes[k][0] - 1e-9 <= pt[0]
                        <= stay_boxes[k][2] + 1e-9
                        and stay_boxes[k][1] - 1e-9 <= pt[1]
                        <= stay_boxes[k][3] + 1e-9
                        and _point_in_poly(pt, new_polys[k])]
            if stay not in covering:
                covering.append(stay)
            below_count = {k: 0 for k in covering}
            above_of = {k: [] for k in covering}
            by_ancestor: dict[int, list[int]] = {}
            for k in covering:
                by_ancestor.setdefault(ancestor[k], []).append(k)
            if rel_index is not None:
                candidates = rel_index.get(
                    (int(pt[0] // 10), int(pt[1] // 10)), [])
            else:
                candidates = [(r, _bbox(r.region))
                              for r in self.layer_relations]
            seen_edges = set()
            for r, rb in candidates:
                if r.above not in by_ancestor \
                        or r.below not in by_ancestor:
                    continue
                if not (rb[0] - 1e-9 <= pt[0] <= rb[2] + 1e-9
                        and rb[1] - 1e-9 <= pt[1] <= rb[3] + 1e-9):
                    continue
                if not _point_in_poly(pt, r.region):
                    continue
                for lo in by_ancestor[r.below]:
                    for hi in by_ancestor[r.above]:
                        if lo != hi and (lo, hi) not in seen_edges:
                            seen_edges.add((lo, hi))
                            below_count[hi] += 1
                            above_of[lo].append(hi)
            stack = []
            ready = sorted(k for k in covering
                           if below_count[k] == 0)
            while ready:
                k = ready.pop(0)
                stack.append(k)
                for hi in above_of[k]:
                    below_count[hi] -= 1
                    if below_count[hi] == 0:
                        ready.append(hi)
                ready.sort()
            if len(stack) != len(covering):
                # old relations cycle at pt (should not happen for
                # engine-derived states): fall back to list order
                stack = sorted(covering)
            rank = stack.index(stay)
            t = sum(1 for k in covering if k < moved)
            return moved if rank < t else stay
        # Staying faces whose coverage can change the comparison:
        # those overlapping the region where list position relative
        # to the moved piece disagrees with local order relative
        # to the staying face somewhere.  Subdivide by them (and
        # by the old relation regions that decide that order).
        splitters = []
        for k in staying:
            if k == stay:
                continue
            inter_k = _intersection(overlap, new_polys[k])
            if not inter_k:
                continue
            rels = []
            if ancestor[k] != ancestor[stay]:
                rels = [r for r, rb in old_by_pair.get(tuple(sorted(
                    (ancestor[k], ancestor[stay]))), [])
                    if _bbox_overlap(rb, _bbox(inter_k))
                    and _intersection(r.region, inter_k)]
            below_possible = any(r.below == ancestor[k] for r in rels)
            above_possible = any(r.above == ancestor[k] for r in rels)
            if k < moved and not above_possible and rels:
                continue        # always counted in both t and rank
            if k > moved and not below_possible:
                continue        # counted in neither
            splitters.append(new_polys[k])
            splitters.extend(r.region for r in rels)
        cells = [overlap]
        for poly in splitters:
            pb = _bbox(poly)
            split = []
            for cell in cells:
                if not _bbox_overlap(_bbox(cell), pb) or all(
                        _point_in_poly(v, poly) for v in cell):
                    split.append(cell)
                    continue
                inside = _intersection(cell, poly)
                if not inside:
                    split.append(cell)
                    continue
                outside = _subtract_convex(cell, poly)
                if not outside:
                    split.append(cell)
                    continue
                split.append(inside)
                split.extend(outside)
            cells = split
            if len(cells) > 4096:
                # Degenerate arrangement; fall back to one region
                # decided at the overlap centroid rather than
                # exploding.  Not reached by the shipped models.
                cells = [overlap]
                break
        out = []
        for cell in cells:
            if _poly_area(cell) <= 1e-9:
                continue
            above = direction(_centroid(cell))
            below = stay if above == moved else moved
            out.append(LayerRelation(above, below, tuple(cell)))
        return out

    def _auto_record_creases(self, faces, new_polys, relations,
                             pair_overlap, new_creases, stayed=None):
        explicit = (new_creases[len(self.creases):]
                    if new_creases[:len(self.creases)] == self.creases
                    else ())
        # Candidate hinge pairs share an original-sheet vertex,
        # or share a collinear overlapping original edge segment
        # (T-junction: a face whose edge is a subsegment of a
        # longer edge of another face, sharing no vertex with it).
        by_vertex: dict[tuple[int, int], list[int]] = {}
        for i, face in enumerate(faces):
            for p in face.orig:
                key = (round(p[0], 6), round(p[1], 6))
                if i not in by_vertex.setdefault(key, []):
                    by_vertex[key].append(i)
        candidates = set()
        for idxs in by_vertex.values():
            for a in idxs:
                for b in idxs:
                    if a < b:
                        candidates.add((a, b))
        by_line: dict[tuple, list[tuple[int, float, float]]] = {}
        for i, face in enumerate(faces):
            for k in range(len(face.orig)):
                p0 = face.orig[k]
                p1 = face.orig[(k + 1) % len(face.orig)]
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                norm = math.hypot(dx, dy)
                if norm < 1e-12:
                    continue
                dx, dy = dx / norm, dy / norm
                if dx < -1e-12 or (abs(dx) <= 1e-12 and dy < 0):
                    dx, dy = -dx, -dy
                offset = -dy * p0[0] + dx * p0[1]
                key = (round(dx, 6), round(dy, 6), round(offset, 6))
                t0 = dx * p0[0] + dy * p0[1]
                t1 = dx * p1[0] + dy * p1[1]
                by_line.setdefault(key, []).append(
                    (i, min(t0, t1), max(t0, t1)))
        for segs in by_line.values():
            for a in range(len(segs)):
                for b in range(a + 1, len(segs)):
                    i, lo_i, hi_i = segs[a]
                    j, lo_j, hi_j = segs[b]
                    if i != j and min(hi_i, hi_j) - max(lo_i, lo_j) > 1e-9:
                        candidates.add((min(i, j), max(i, j)))
        auto = []
        recorded = list(new_creases)
        for i, j in sorted(candidates):
            if stayed is not None and stayed[i] and stayed[j]:
                # Neither face moved in this operation, so their
                # hinge cannot have flipped; recording a kind
                # guessed from derived relations here overwrites
                # correct history (kohaku head step flipped the
                # neck creases and broke Maekawa).  A genuine
                # disagreement is reported by fold_io instead.
                continue
            inter = pair_overlap.get((i, j))
            if not inter:
                continue        # flat or disjoint: no folded hinge
            seg = shared_edge(faces[i], faces[j])
            if seg is None:
                continue
            p, q = (apply(faces[i].mat, seg[0]),
                    apply(faces[i].mat, seg[1]))
            p2, q2 = (apply(faces[j].mat, seg[0]),
                      apply(faces[j].mat, seg[1]))
            gap = min(max(math.dist(p, p2), math.dist(q, q2)),
                      max(math.dist(p, q2), math.dist(q, p2)))
            if gap > 1e-6:
                continue        # bent hinge: history already spoke
            ci, cj = _centroid(new_polys[i]), _centroid(new_polys[j])
            si, sj = side_of(ci, p, q), side_of(cj, p, q)
            if si * sj <= 0:
                continue        # flat hinge (or centroid on edge)
            cen = _centroid(inter)
            hmid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            sample = (hmid[0] + 0.01 * (cen[0] - hmid[0]),
                      hmid[1] + 0.01 * (cen[1] - hmid[1]))
            above = _above_at(relations, i, j, sample)
            upper = j if above is None else (i if above else j)
            kind = ("VALLEY" if faces[upper].side == "BACK"
                    else "MOUNTAIN")
            if latest_crease_kind(seg, recorded) == kind:
                continue
            mid = ((seg[0][0] + seg[1][0]) / 2,
                   (seg[0][1] + seg[1][1]) / 2)
            if any(_point_on_segment(mid, a, b)
                   for a, b, _k in explicit):
                continue        # operation recorded it explicitly
            auto.append((seg[0], seg[1], kind))
            recorded.append(auto[-1])
        return auto
    @classmethod
    def paper(cls, size=100.0):
        s = size
        return cls([Face([(0,0),(s,0),(s,s),(0,s)])], size)
    @classmethod
    def paper_rect(cls, width, height):
        """Rectangular sheet (boat starts from a rectangle, not a
        square -- on a square the strip below the triangle has
        height zero and the hat cannot form)."""
        if width <= 0 or height <= 0:
            raise ValueError("paper_rect: width/height must be positive")
        return cls([Face([(0,0),(width,0),(width,height),(0,height)])],
                   max(width, height), width, height)

    def _select(self, layers) -> set[int]:
        n = len(self.faces)
        if isinstance(layers, tuple):
            return self._select_layers(layers)
        if layers == "ALL": return set(range(n))
        if isinstance(layers, str) and layers.startswith(
                ("TOP", "BOTTOM")):
            # Global stack selectors are abolished, not renamed:
            # in a partial order two disjoint faces are both
            # topmost where they lie, and any definition of "the
            # top half / top n faces" from local stacks alone is
            # symmetric in them, so it must take both or neither
            # -- it cannot select exactly half / n of them.  The
            # old list-order meaning depended on face subdivision
            # and tie-breaking, i.e. on representation, not paper.
            # Name the faces by place or identity instead.
            raise ValueError(
                f"{layers}: global stack selectors are abolished "
                "(a partial layer order has no top half / top n "
                "faces; disjoint faces are both topmost).  Name "
                "the bundle by place or identity: front_at(pt, n), "
                "back_at(pt, n), union(...), orig_rect(...)")
        if layers.startswith("AT"):
            px, py = (float(v) for v in layers[3:-1].split(","))
            # topmost in the local stack there (partial order),
            # not the highest list index covering the point
            stack = self.stack_at((px, py))
            if not stack: raise ValueError(f"no layer at ({px},{py})")
            return {stack[-1]}
        raise ValueError(f"bad LAYERS={layers}")

    @staticmethod
    def _contains(poly, pt) -> bool:
        """Point inside polygon or on its boundary."""
        x, y = pt
        for i in range(len(poly)):
            ax, ay = poly[i]; bx, by = poly[(i + 1) % len(poly)]
            dx, dy = bx - ax, by - ay
            t = 0 if dx == dy == 0 else max(
                0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
            if math.hypot(x - (ax + t * dx), y - (ay + t * dy)) < 1e-7:
                return True
        inside = False
        for i in range(len(poly)):
            x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % len(poly)]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
        return inside

    # --- face-relative addressing -------------------------------------
    # Selectors are values, not magic strings: front_at(pt, n) is the
    # front bundle at a folded point, orig_region(poly) is a physical
    # region of the sheet (face identity: the pieces of that region,
    # however often split since), face_at(pt) captures the region of
    # the face currently on top at pt so later steps can name THAT
    # piece of paper even after it moves or is split.  String specs
    # ("AT(x,y):TOP2", "ORIG_RECT(...)") remain as legacy syntax.
    def vertices(self):
        seen = {}
        for f in self.faces:
            for v in f.folded:
                seen[(round(v[0], 6), round(v[1], 6))] = v
        return list(seen.values())

    def vertex_near(self, pt, tol=2.0):
        """Snap pt to the nearest folded vertex; error if none is
        within tol (a crease endpoint must be a real vertex, not a
        free absolute coordinate that drifts off the paper)."""
        vs = self.vertices()
        if not vs: raise ValueError("vertex: no paper yet")
        v = min(vs, key=lambda v: math.dist(v, pt))
        if math.dist(v, pt) > tol:
            raise ValueError(f"vertex: no vertex within {tol} of {pt} "
                             f"(nearest {v})")
        return v

    def tip(self, dx, dy):
        """Extreme folded vertex in direction (dx, dy): the model's
        point in that direction, named relative to the current
        shape instead of by absolute coordinates."""
        if dx == dy == 0: raise ValueError("tip: zero direction")
        return max(self.vertices(),
                   key=lambda v: (v[0]*dx + v[1]*dy, v[0]*dy - v[1]*dx))

    def face_region_at(self, pt, which="TOP"):
        stack = self.stack_at(pt)
        if not stack: raise ValueError(f"face_at: no face at {pt}")
        i = stack[-1] if which == "TOP" else stack[0]
        return ("SEL", "ORIG_REGION", [list(p) for p in self.faces[i].orig])

    def bundle_region_at(self, pt, n=1):
        """Capture the top n faces at pt as a selector value.

        Unlike front_at(pt, n), which is evaluated by place every
        time it is used (so after a precrease splits the bundle,
        the same expression names only the pieces still covering
        pt), bundle_at captures the sheet identity of the bundle
        NOW: the union of the original-sheet regions of the top
        n faces at pt.  The captured selector therefore keeps
        naming exactly that piece of paper -- all of its pieces,
        however often later creases split it, and wherever it
        moves.  This is face_at generalised from one face to a
        bundle, and is how a local flap's walls are named once
        and then precreased and folded (wani steps 6-7)."""
        if int(n) != n or int(n) < 1:
            raise ValueError(f"bundle_at: count must be >= 1, got {n}")
        n = int(n)
        stack = self.stack_at(pt)
        if not stack:
            raise ValueError(f"bundle_at: no layer at {pt}")
        if n > len(stack):
            raise ValueError(
                f"bundle_at: only {len(stack)} layers at {pt}, "
                f"asked {n}")
        sels = [("SEL", "ORIG_REGION",
                 [list(p) for p in self.faces[i].orig])
                for i in stack[-n:]]
        if len(sels) == 1:
            return sels[0]
        return ("SEL", "UNION", sels)

    def _select_layers(self, layers) -> set[int]:
        """Layer selection for fold_selected.

        - "ALL": every face.  Global "TOPn"/"BOTTOMn"/"TOP_HALF"
          selectors are abolished (see _select): a partial order
          has no global top.
        - front_at(pt, n) / back_at(pt, n), and their union(...)
          over several points (a wall covering two halves of a
          pocket is named at a point in each half).
        - "AT(x,y):TOPn" / "AT(x,y):BOTTOMn": the top/bottom n faces
          covering the folded point (x, y) -- e.g. the front bundle
          at a point, leaving the layers under it in place.
        - "ORIG(x,y)": every face whose ORIGINAL-sheet polygon
          contains (x, y).
        - "ORIG_RECT(x1,y1,x2,y2)": every face whose original-sheet
          centroid lies in the rectangle.  Orig polygons partition
          the sheet, so a rectangle matching one region of the
          sheet (e.g. a quadrant) selects exactly the pieces of
          that physical region (face identity), however often it
          was split -- including small pieces that no longer
          contain any single chosen point.
        """
        if isinstance(layers, tuple):
            if len(layers) != 3 or layers[0] != "SEL":
                raise ValueError(f"bad selector {layers!r}")
            kind, data = layers[1], layers[2]
            if kind == "ALL": return set(range(len(self.faces)))
            if kind in ("FRONT_AT", "BACK_AT"):
                pt, n = tuple(data[0]), int(data[1])
                # the front/back bundle in the LOCAL stack at pt
                # (partial order), not by global list position:
                # in a woven state the list order at this point
                # can be the reverse of the physical order
                if n < 1:
                    raise ValueError(f"{kind.lower()}: count must be >= 1, got {n}")
                cand = self.stack_at(pt)
                if not cand: raise ValueError(f"no layer at {pt}")
                if n > len(cand):
                    raise ValueError(f"only {len(cand)} layers at {pt}, asked {n}")
                return set(cand[-n:]) if kind == "FRONT_AT" else set(cand[:n])
            if kind == "ORIG_REGION":
                poly = [tuple(p) for p in data]
                sel = set()
                for i, f in enumerate(self.faces):
                    cx = sum(p[0] for p in f.orig) / len(f.orig)
                    cy = sum(p[1] for p in f.orig) / len(f.orig)
                    if not self._contains(poly, (cx, cy)):
                        continue
                    inside = [self._contains(poly, v) for v in f.orig]
                    if all(inside):
                        sel.add(i)
                    else:
                        # centroid selection could silently take a
                        # face mostly outside the named region;
                        # exact region identity requires the face
                        # to be split along the region boundary
                        raise ValueError(
                            "orig_region: a face crosses the region "
                            "boundary; split it along the boundary "
                            "first (exact sheet-region identity)")
                if not sel:
                    raise ValueError("orig_region: no face in that sheet region")
                return sel
            if kind == "UNION":
                if not data:
                    raise ValueError("union: no selectors given")
                sel = set()
                for sub in data:
                    sel |= self._select_layers(sub)
                if not sel:
                    raise ValueError("union: selects no faces")
                return sel
            if kind == "ORIG_RECT":
                x1, y1, x2, y2 = data
                return self._select_layers(f"ORIG_RECT({x1},{y1},{x2},{y2})")
            raise ValueError(f"bad selector kind {kind!r}")
        if layers == "ALL" or layers.startswith(("TOP", "BOTTOM")):
            return self._select(layers)
        if layers.startswith("AT(") and "):" in layers:
            pt = tuple(float(v) for v in layers[3:layers.index("):")].split(","))
            rest = layers[layers.index("):") + 2:]
            cand = self.stack_at(pt)
            if not cand:
                raise ValueError(f"fold_selected: no layer at {pt}")
            if rest.startswith("TOP"):
                n = int(rest[3:] or 1)
                if n < 1: raise ValueError("fold_selected: count must be >= 1")
                if n > len(cand):
                    raise ValueError(f"fold_selected: only {len(cand)} layers at {pt}")
                return set(cand[-n:])
            if rest.startswith("BOTTOM"):
                n = int(rest[6:] or 1)
                if n < 1: raise ValueError("fold_selected: count must be >= 1")
                if n > len(cand):
                    raise ValueError(f"fold_selected: only {len(cand)} layers at {pt}")
                return set(cand[:n])
            raise ValueError(f"fold_selected: bad layer spec {layers!r}")
        if layers.startswith("ORIG_RECT(") and layers.endswith(")"):
            x1, y1, x2, y2 = (float(v) for v in layers[10:-1].split(","))
            # centroid selection: faces are not in general split
            # along the rectangle boundary (kabuto quadrant), so
            # exact containment would reject valid programs.
            # The selection is a naming device only; operations
            # validate the named set physically (tear / exact
            # hinge / wall-seed checks), which is what rejects
            # a wrong region (see open_pocket_squash).
            sel = set()
            for i, f in enumerate(self.faces):
                cx = sum(p[0] for p in f.orig) / len(f.orig)
                cy = sum(p[1] for p in f.orig) / len(f.orig)
                if x1 < cx < x2 and y1 < cy < y2:
                    sel.add(i)
            if not sel:
                raise ValueError(f"fold_selected: no face with orig centroid "
                                 f"in rect {(x1, y1, x2, y2)}")
            return sel
        if layers.startswith("ORIG(") and layers.endswith(")"):
            pt = tuple(float(v) for v in layers[5:-1].split(","))
            sel = {i for i, f in enumerate(self.faces)
                   if self._contains(f.orig, pt)}
            if not sel:
                raise ValueError(f"fold_selected: no face contains orig point {pt}")
            return sel
        raise ValueError(f"fold_selected: bad layer spec {layers!r}")

    def _creases_with(self, sel, a, b, kind, base=None):
        """Crease record plus the segment of line a-b inside each
        selected face, in original-sheet coordinates.  kind is the
        viewer-relative kind of the fold; the record stores the
        sheet-relative kind per face (sheet_kind), because the
        same viewer valley is a sheet mountain on a face showing
        its back.  Folds record their crease so undo (unfold)
        keeps it; see with_creases_from."""
        recorded = list(self.creases if base is None else base)
        for i in sorted(sel):
            face = self.faces[i]
            poly = face.folded
            hits = []
            for j in range(len(poly)):
                e0, e1 = poly[j], poly[(j + 1) % len(poly)]
                d0, d1 = side_of(e0, a, b), side_of(e1, a, b)
                if abs(d0) < 1e-9:
                    hits.append(e0)
                if d0 * d1 < 0:
                    t = d0 / (d0 - d1)
                    hits.append((e0[0] + t * (e1[0] - e0[0]),
                                 e0[1] + t * (e1[1] - e0[1])))
            uniq = []
            for p in hits:
                if not any(math.dist(p, q) < 1e-7 for q in uniq):
                    uniq.append(p)
            d = (b[0] - a[0], b[1] - a[1])
            uniq.sort(key=lambda p: (p[0] - a[0]) * d[0]
                      + (p[1] - a[1]) * d[1])
            inv = invert(face.mat)
            for p, q in zip(uniq, uniq[1:]):
                mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                if math.dist(p, q) > 1e-9 and self._contains(poly, mid):
                    seg = (apply(inv, p), apply(inv, q),
                           sheet_kind(kind, face.side))
                    # append unless this is already the latest
                    # recorded kind for the segment (a crease
                    # refolded the other way must record again)
                    if latest_crease_kind(seg, recorded) != seg[2]:
                        recorded.append(seg)
        return tuple(recorded)

    def fold_selected(self, a, b, src, kind="VALLEY", layers="ALL",
                      place="TOP", insert_below=None, insert_above=None,
                      record_crease=True):
        """Fold only the selected layers across crease a-b.

        The moving side is the side containing src.  Selected faces
        are split by the crease (preimage in the original sheet) and
        the src-side pieces reflect rigidly; unselected faces and
        the staying pieces do not move, so a front bundle can fold
        while the layers under it stay (kabuto flaps, horns, band).
        Placement: "TOP"/"BOTTOM" put the moved pieces above /
        below every staying face (well-defined in a partial
        order); below(selector) / above(selector) insert them
        below / above the named staying faces, e.g. below the
        front wall of a pocket.  A numeric stack depth
        ("INSIDE", "UNDER_TOPn") is abolished: the top n staying
        faces in list order need not cover the landing place, so
        depth in the global list is not a physical place.

        Unlike fold_line(allow_bend=True) this never skips the tear
        check: every orig-shared edge split by the fold must either
        land on the same folded segment or be a bent hinge (one
        endpoint fixed, length preserved -- a pocket opening).
        Anything else raises instead of tearing the paper.
        """
        a, b, src = (tuple(map(float, p)) for p in (a, b, src))
        if math.dist(a, b) < 1e-9:
            raise ValueError("fold_selected: degenerate crease")
        if abs(side_of(src, a, b)) < 1e-9:
            raise ValueError("fold_selected: src lies on the crease")
        sel = self._select_layers(layers)
        if isinstance(place, tuple):
            if len(place) != 3 or place[0] != "PLACE" \
                    or place[1] not in ("BELOW", "ABOVE"):
                raise ValueError(f"fold_selected: bad place {place!r}")
            named = self._select_layers(place[2])
            if insert_below is not None or insert_above is not None:
                raise ValueError("fold_selected: place selector "
                                 "with insert_below/insert_above")
            if place[1] == "BELOW":
                insert_below = named
            else:
                insert_below = set(range(len(self.faces)))
                insert_above = named
            place = "TOP"      # handled by insert_below below
        move_positive = side_of(src, a, b) > 0
        pieces: list[tuple[Face, bool, int]] = []
        for i, face in enumerate(self.faces):
            if i not in sel:
                pieces.append((face, False, i)); continue
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part: continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded) / len(part),
                       sum(p[1] for p in nf.folded) / len(part))
                pieces.append((nf, (side_of(cen, a, b) > 0) == move_positive, i))
        if not any(m for _, m, _ in pieces):
            raise ValueError("fold_selected: fold moves nothing "
                             "(selected layers are not on the src side)")
        for i in range(len(pieces)):
            for j in range(i + 1, len(pieces)):
                fi, mi, _oi = pieces[i]; fj, mj, _oj = pieces[j]
                if mi == mj: continue
                edge = shared_edge(fi, fj)
                if edge is None: continue
                p = [apply(fi.mat, edge[0]), apply(fi.mat, edge[1])]
                q = [apply(fj.mat, edge[0]), apply(fj.mat, edge[1])]
                dist = min(max(math.dist(p[0], q[0]), math.dist(p[1], q[1])),
                           max(math.dist(p[0], q[1]), math.dist(p[1], q[0])))
                bent = (min(math.dist(p[0], q[0]), math.dist(p[0], q[1]),
                            math.dist(p[1], q[0]), math.dist(p[1], q[1])) < 1e-6
                        and abs(math.dist(*p) - math.dist(*q)) < 1e-6)
                if dist > 1e-6 and not bent:
                    raise ValueError(
                        f"fold_selected: hinge between pieces {i} and {j} "
                        f"would tear (shared edge lands {dist:.3f} apart); "
                        f"the selected layers are attached elsewhere")
        refl = reflect_mat(a, b)
        stay = [f for f, m, _ in pieces if not m]
        moved = [Face(f.orig, compose(refl, f.mat)) for f, m, _ in pieces if m]
        if insert_below is not None:
            # Insert moved pieces below the lowest staying piece that
            # came from one of the insert_below original faces, and
            # (when insert_above is given) immediately above that
            # original face's staying piece.  The staying pieces keep
            # their relative order exactly; only the moved bundle
            # changes position.  insert_above is how tuck_into_pocket
            # puts the tip in the pocket INTERIOR (above the pocket
            # back wall) instead of immediately below the pocket
            # front wall -- the latter would jump the moved piece
            # over unrelated front faces that happen to sit below
            # the front wall in the global stack (kabuto horns,
            # which ended up behind the tucked point).
            stay_orig = [o for _, m, o in pieces if not m]
            idx = [k for k, o in enumerate(stay_orig) if o in insert_below]
            if not idx:
                raise ValueError("fold_selected: insert_below faces do not stay")
            k = min(idx)
            if insert_above is not None:
                above_faces = (insert_above
                               if isinstance(insert_above, (set, list))
                               else {insert_above})
                above = [k2 for k2, o in enumerate(stay_orig)
                         if o in above_faces]
                if not above:
                    raise ValueError(
                        "fold_selected: insert_above face does not stay")
                k = max(above) + 1
                if k > min(idx):
                    raise ValueError(
                        "fold_selected: insert_above is not below "
                        "insert_below (no pocket interior there)")
            faces = stay[:k] + moved[::-1] + stay[k:]
        elif place == "TOP":
            faces = stay + moved[::-1]
        elif place == "BOTTOM":
            faces = moved + stay
        elif place == "INSIDE" or (isinstance(place, str)
                                   and place.startswith("UNDER_TOP")):
            raise ValueError(
                f"fold_selected: place {place!r} is abolished "
                "(numeric depth in the global list is not a "
                "physical place); use below(front_at(pt, n)) to "
                "name the wall the pieces go under, or "
                "tuck_into_pocket")
        else:
            raise ValueError(f"fold_selected: bad place {place!r}")
        total = sum(area(f.folded) for f in faces)
        if abs(total - self.area) > 1e-6:
            raise ValueError(f"fold_selected: face area {total} != sheet area")
        creases = (self._creases_with(sel, a, b, kind)
                   if record_crease else None)
        return self._spawn(faces, creases=creases)

    def tuck_into_pocket(self, a, b, src, dst, layers, pocket,
                         kind="MOUNTAIN"):
        """Tuck a point into a pocket: fold the selected layers across
        crease a-b so src lands on dst, INSIDE the pocket formed by
        the pocket-selected faces (kabuto step 7: back point into the
        band).  This is a language primitive, not a fold with a magic
        stack depth: the pocket is named, and the engine checks that
        (1) dst is exactly where the crease reflection puts src,
        (2) pocket faces are not part of the moving selection,
        (3) the src->dst path enters the pocket union at a mouth
            point strictly between src and dst, and travels inside
            the pocket for a stretch after the mouth -- OR the
            mouth-corner case below,
        (4) dst ends up hidden under staying faces (inside the
            model), not exposed on top of the front.

        Mouth-corner tuck (balloon: the top flap tip folds to the
        centre, which is a corner of the side-flap pocket, and
        stops there): dst coincides with a vertex of the pocket
        polygon, the path reaches the pocket only at dst, and the
        folded piece shares exactly the pocket edge incident to
        dst (the mouth edge) while lying on the opposite side of
        that edge from the pocket interior.  The tip locks under
        the pocket wall at its corner instead of travelling
        inside.  The back wall is then the topmost face below the
        pocket wall that is hinged to a pocket face and covers a
        point just inside the pocket near dst; it may be the
        staying piece of the moving face itself (balloon: the
        pocket interior is between the side flap and the staying
        part of the top flap).  The arrow head stops at the
        midpoint of the mouth edge and the hidden dashed line runs
        along the mouth edge to dst, so the diagram reads as
        inserting under that edge to its corner.
        Moved pieces are inserted into the pocket INTERIOR: below
        the pocket front-wall faces and immediately above the
        pocket back wall.  The back wall is the face the pocket
        flap is hinged to -- a non-pocket, non-moving face sharing
        an original-sheet edge with a pocket face and covering a
        point just inside the mouth (kabuto: the band flap is
        hinged to the body face behind it, and the pocket interior
        is between the two).  Defining it instead as the topmost
        face covering that point was a language bug: that face can
        be an unrelated front face (the kabuto centre peak), and
        the tucked piece then landed in front of it and covered
        its centre seam, so a line that exists on the real model
        vanished from the final panel.  Inserting immediately
        below the front wall was the earlier form of the same bug
        (the tucked piece jumped over the horns).  With the hinge
        rule every staying face above the back wall -- peak and
        horns included -- stays in front of the tucked piece, and
        staying faces keep their relative order exactly.
        Returns (new_state, info) where info has the
        mouth point (where the arrow head belongs: the tip itself
        disappears inside, so an arrow to dst would lie), the hidden
        dst, and the crease segments still visible (the part of the
        crease covered by the pocket faces is not drawn across the
        band).  Anything else raises instead of tucking into air."""
        a, b, src, dst = (tuple(map(float, p)) for p in (a, b, src, dst))
        landed = reflect(src, a, b)
        if math.dist(landed, dst) > 1e-6:
            raise ValueError(
                f"tuck_into_pocket: crease reflection puts src at "
                f"{landed}, not dst {dst}")
        sel = self._select_layers(layers)
        pocket_sel = self._select_layers(pocket)
        if sel & pocket_sel:
            raise ValueError("tuck_into_pocket: pocket faces are part "
                             "of the moving selection")
        pocket_polys = [self.faces[i].folded for i in sorted(pocket_sel)]
        def in_pocket(pt):
            return any(self._contains(poly, pt) for poly in pocket_polys)
        if in_pocket(src):
            raise ValueError("tuck_into_pocket: src is already inside "
                             "the pocket")
        # candidate parameters where src->dst crosses a pocket edge
        d = (dst[0] - src[0], dst[1] - src[1])
        ts = [0.0, 1.0]
        for poly in pocket_polys:
            for i in range(len(poly)):
                e0, e1 = poly[i], poly[(i + 1) % len(poly)]
                e = (e1[0] - e0[0], e1[1] - e0[1])
                den = d[0] * e[1] - d[1] * e[0]
                if abs(den) < 1e-12:
                    continue
                t = ((e0[0] - src[0]) * e[1] - (e0[1] - src[1]) * e[0]) / den
                u = ((e0[0] - src[0]) * d[1] - (e0[1] - src[1]) * d[0]) / den
                if 0 < t < 1 and 0 <= u <= 1:
                    ts.append(t)
        ts = sorted(set(round(t, 12) for t in ts))
        mouth_t = None
        for t0, t1 in zip(ts, ts[1:]):
            tm = (t0 + t1) / 2
            if in_pocket((src[0] + tm * d[0], src[1] + tm * d[1])):
                mouth_t = t0
                break
        # visible crease: parts of a-b not covered by pocket faces
        cd = (b[0] - a[0], b[1] - a[1])
        cts = [0.0, 1.0]
        for poly in pocket_polys:
            for i in range(len(poly)):
                e0, e1 = poly[i], poly[(i + 1) % len(poly)]
                e = (e1[0] - e0[0], e1[1] - e0[1])
                den = cd[0] * e[1] - cd[1] * e[0]
                if abs(den) < 1e-12:
                    continue
                t = ((e0[0] - a[0]) * e[1] - (e0[1] - a[1]) * e[0]) / den
                u = ((e0[0] - a[0]) * cd[1] - (e0[1] - a[1]) * cd[0]) / den
                if 0 < t < 1 and 0 <= u <= 1:
                    cts.append(t)
        cts = sorted(set(round(t, 12) for t in cts))
        crease_segments = []
        for t0, t1 in zip(cts, cts[1:]):
            tm = (t0 + t1) / 2
            if not in_pocket((a[0] + tm * cd[0], a[1] + tm * cd[1])):
                crease_segments.append(
                    ((a[0] + t0 * cd[0], a[1] + t0 * cd[1]),
                     (a[0] + t1 * cd[0], a[1] + t1 * cd[1])))
        if mouth_t is None or not (0 < mouth_t < 1):
            return self._tuck_mouth_corner(
                a, b, src, dst, layers, sel, pocket_sel, pocket_polys,
                crease_segments, kind)
        mouth = (src[0] + mouth_t * d[0], src[1] + mouth_t * d[1])
        # pocket back wall: the face the pocket flap is hinged
        # to -- a non-pocket, non-moving face sharing an
        # original-sheet edge with a pocket face and covering a
        # point just inside the mouth along src->dst.  The tucked
        # pieces go immediately above it (pocket interior), below
        # every front face above it.  (Topmost covering face is
        # wrong: it can be an unrelated front face, and the tucked
        # piece then covers it -- kabuto centre seam.)
        t_in = mouth_t + 0.25 * (1 - mouth_t)
        inside_pt = (src[0] + t_in * d[0], src[1] + t_in * d[1])
        # among hinged candidates, the highest in the LOCAL stack
        # inside the mouth (partial order), not the last in list
        stack = self.stack_at(inside_pt)
        candidates = [i for i, f in enumerate(self.faces)
                      if i not in pocket_sel and i not in sel
                      and self._contains(f.folded, inside_pt)
                      and any(shared_edge(f, self.faces[j]) is not None
                              for j in pocket_sel)]
        back_wall = (max(candidates, key=lambda i: stack.index(i)
                         if i in stack else -1)
                     if candidates else None)
        if back_wall is None:
            raise ValueError("tuck_into_pocket: no pocket back wall "
                             "inside the mouth (pocket flap is not "
                             "hinged to a face covering the interior)")
        state = self.fold_selected(a, b, src, kind, layers,
                                   insert_below=pocket_sel,
                                   insert_above=back_wall)
        # dst must be hidden: some staying face above the tucked
        # pieces covers it (the tip is inside the model)
        covering = [i for i, f in enumerate(state.faces)
                    if self._contains(f.folded, dst)]
        tucked = [i for i, f in enumerate(state.faces)
                  if any(math.dist(p, dst) < 1e-6 for p in f.folded)
                  and i not in covering[-1:]]
        if not covering or max(covering) <= min(tucked or [10 ** 9]):
            raise ValueError("tuck_into_pocket: dst is not hidden "
                             "inside the model after the tuck")
        info = {"mouth": mouth, "hidden_dst": dst,
                "crease_segments": crease_segments}
        return state, info

    def _tuck_mouth_corner(self, a, b, src, dst, layers, sel,
                           pocket_sel, pocket_polys, crease_segments,
                           kind="MOUNTAIN"):
        """Mouth-corner case of tuck_into_pocket (see its docstring):
        dst is a pocket vertex, the folded piece shares the mouth
        edge incident to dst and lies opposite the pocket interior
        across it.  Anything else is the old error: no pocket
        mouth, tucking into air."""
        def fail(why):
            raise ValueError(
                "tuck_into_pocket: src->dst path never enters the "
                f"pocket (no pocket mouth); mouth-corner tuck also "
                f"fails: {why}")
        # dst must be a vertex of a pocket polygon
        pocket_at_dst = [poly for poly in pocket_polys
                         if any(math.dist(p, dst) < 1e-6 for p in poly)]
        if not pocket_at_dst:
            fail("dst is not a corner of the pocket")
        # folded moved pieces: split selected faces by the crease
        # and reflect the src-side pieces, as fold_selected does
        refl = reflect_mat(a, b)
        moved_polys = []
        for i in sorted(sel):
            face = self.faces[i]
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part:
                    continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded) / len(part),
                       sum(p[1] for p in nf.folded) / len(part))
                if (side_of(cen, a, b) > 0) == (side_of(src, a, b) > 0):
                    moved_polys.append(
                        Face(part, compose(refl, face.mat)).folded)
        if not moved_polys:
            fail("fold moves nothing")
        if not any(any(math.dist(p, dst) < 1e-6 for p in poly)
                   for poly in moved_polys):
            fail("folded piece does not reach dst")
        # mouth edge: a pocket edge incident to dst that is also an
        # edge of a folded moved piece, with the pocket interior
        # and the moved piece on opposite sides of it
        mouth_edge = None
        for poly in pocket_at_dst:
            cen_p = (sum(p[0] for p in poly) / len(poly),
                     sum(p[1] for p in poly) / len(poly))
            for i in range(len(poly)):
                e0, e1 = poly[i], poly[(i + 1) % len(poly)]
                if min(math.dist(e0, dst), math.dist(e1, dst)) > 1e-6:
                    continue
                if math.dist(e0, e1) < 1e-9:
                    continue
                for mp in moved_polys:
                    cen_m = (sum(p[0] for p in mp) / len(mp),
                             sum(p[1] for p in mp) / len(mp))
                    shared = all(
                        any(math.dist(p, q) < 1e-6 for q in mp)
                        for p in (e0, e1))
                    if not shared:
                        continue
                    if side_of(cen_p, e0, e1) * side_of(cen_m, e0, e1) < 0:
                        if (mouth_edge is None
                                or math.dist(e0, e1)
                                > math.dist(*mouth_edge)):
                            mouth_edge = (e0, e1)
        if mouth_edge is None:
            fail("folded piece shares no mouth edge with the pocket "
                 "at dst (tip does not lock under the pocket wall)")
        # back wall: topmost face below the pocket wall, hinged to
        # a pocket face, covering a point just inside the pocket
        # near dst.  The moving face's staying piece counts: the
        # pocket interior can be between the pocket wall and it.
        poly = pocket_at_dst[0]
        cen_p = (sum(p[0] for p in poly) / len(poly),
                 sum(p[1] for p in poly) / len(poly))
        inside_pt = (dst[0] + 0.1 * (cen_p[0] - dst[0]),
                     dst[1] + 0.1 * (cen_p[1] - dst[1]))
        stack = self.stack_at(inside_pt)
        candidates = [i for i, f in enumerate(self.faces)
                      if i not in pocket_sel and i < min(pocket_sel)
                      and self._contains(f.folded, inside_pt)
                      and any(shared_edge(f, self.faces[j]) is not None
                              for j in pocket_sel)]
        back_wall = (max(candidates, key=lambda i: stack.index(i)
                         if i in stack else -1)
                     if candidates else None)
        if back_wall is None:
            fail("no pocket back wall hinged to the pocket wall "
                 "below it near dst")
        state = self.fold_selected(a, b, src, kind, layers,
                                   insert_below=pocket_sel,
                                   insert_above=back_wall)
        # the pocket wall must end up in front of the tucked piece:
        # tucked pieces are the ones with a vertex at dst that are
        # not pocket faces; identify them by orig polygons of the
        # moved pieces computed above
        moved_orig = []
        for i in sorted(sel):
            face = self.faces[i]
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part:
                    continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded) / len(part),
                       sum(p[1] for p in nf.folded) / len(part))
                if (side_of(cen, a, b) > 0) == (side_of(src, a, b) > 0):
                    moved_orig.append(part)
        tucked_idx = [i for i, f in enumerate(state.faces)
                      if any(len(f.orig) == len(part) and all(
                          any(math.dist(p, q) < 1e-6 for q in part)
                          for p in f.orig) for part in moved_orig)]
        pocket_orig = [self.faces[j].orig for j in pocket_sel]
        pocket_idx = [i for i, f in enumerate(state.faces)
                      if any(len(f.orig) == len(part) and all(
                          any(math.dist(p, q) < 1e-6 for q in part)
                          for p in f.orig) for part in pocket_orig)]
        if not tucked_idx or not pocket_idx or \
                max(tucked_idx) > min(pocket_idx):
            fail("pocket wall does not cover the tucked piece "
                 "after insertion")
        # The tucked bundle must be complete: if a layer attached
        # to the tucked piece stayed behind, their shared edge
        # lands in two places (a bent hinge whose gap is the
        # segment length) and one physical point sits in two
        # places at once.  Balloon with a 1-layer bundle did
        # exactly this; the flap is 2 layers.  Mouth-corner tuck
        # only: bent hinges elsewhere are legitimate pocket
        # openings (boat), here the tip locks flat under the wall.
        for i in tucked_idx:
            for j, other in enumerate(state.faces):
                if j == i:
                    continue
                seg = shared_edge(state.faces[i], other)
                if seg is None:
                    continue
                p = [apply(state.faces[i].mat, seg[0]),
                     apply(state.faces[i].mat, seg[1])]
                q = [apply(other.mat, seg[0]),
                     apply(other.mat, seg[1])]
                gap = min(max(math.dist(p[0], q[0]),
                              math.dist(p[1], q[1])),
                          max(math.dist(p[0], q[1]),
                              math.dist(p[1], q[0])))
                if gap > 1e-6:
                    fail("tucked bundle is incomplete: a layer "
                         "attached to the tucked piece stayed "
                         f"behind (shared edge lands {gap:.3f} "
                         "apart); select the whole flap bundle")
        mouth = ((mouth_edge[0][0] + mouth_edge[1][0]) / 2,
                 (mouth_edge[0][1] + mouth_edge[1][1]) / 2)
        info = {"mouth": mouth, "hidden_dst": dst,
                "crease_segments": crease_segments,
                "mouth_edge": mouth_edge}
        return state, info

    def split_line(self, a, b, layers="ALL"):
        """Split faces along a line without moving anything (crease)."""
        sel = self._select(layers)
        out = []
        for i, face in enumerate(self.faces):
            if i not in sel:
                out.append(face); continue
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if part: out.append(Face(part, face.mat))
        return self._spawn(out)

    def line_segment_on_paper(self, a, b, layers=None):
        """Farthest pair of points where line a-b meets the paper
        union: the crease segment to draw for a precrease.  With
        layers, only the named faces count: a crease made in one
        local flap must be drawn on that flap, not extended along
        its line across the rest of the model (wani step 6 fan
        creases end at the square's open corner, they do not run
        across the white square)."""
        a, b = tuple(map(float, a)), tuple(map(float, b))
        if layers is None or layers == "ALL":
            faces = self.faces
        else:
            sel = self._select_layers(layers)
            faces = [self.faces[i] for i in sorted(sel)]
        pts = []
        for face in faces:
            poly = face.folded
            for i in range(len(poly)):
                e0, e1 = poly[i], poly[(i + 1) % len(poly)]
                if abs(side_of(e0, a, b)) < 1e-9:
                    pts.append(e0)
                d0, d1 = side_of(e0, a, b), side_of(e1, a, b)
                if d0 * d1 < 0:
                    t = d0 / (d0 - d1)
                    pts.append((e0[0] + t * (e1[0] - e0[0]),
                                e0[1] + t * (e1[1] - e0[1])))
        if len(pts) < 2:
            raise ValueError("crease line does not lie on the paper")
        p, q = max(((p, q) for p in pts for q in pts),
                   key=lambda pq: math.dist(*pq))
        if math.dist(p, q) < 1e-9:
            raise ValueError("crease line does not lie on the paper")
        return p, q

    def precrease_line(self, a, b, kind="VALLEY", layers="ALL"):
        """Make a crease along line a-b and unfold: the shape does
        not change, but faces are split along the crease and the
        crease (original-sheet segment + valley/mountain kind) is
        recorded in the state.  The subdivision and the record
        survive later operations, so a collapse that needs the
        crease can check it instead of trusting the program.
        This is the semantics the old fold-then-undo lacked: undo
        restored the pre-fold state and the crease vanished."""
        if kind not in ("VALLEY", "MOUNTAIN"):
            raise ValueError(f"precrease: kind must be VALLEY or "
                             f"MOUNTAIN, got {kind!r}")
        a, b = tuple(map(float, a)), tuple(map(float, b))
        if math.dist(a, b) < 1e-9:
            raise ValueError("precrease: degenerate crease line")
        # crease must lie on the paper it is made in: with a layer
        # selector, on the named faces (a crease that misses the
        # named flap entirely is an error, not a silent no-op)
        self.line_segment_on_paper(a, b, layers)
        sel = self._select_layers(layers)
        out, recorded = [], list(self.creases)
        for i, face in enumerate(self.faces):
            if i not in sel:
                out.append(face)
                continue
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if part and area(part) > 1e-9:
                    out.append(Face(part, face.mat))
            # record the crease segment inside this face, in
            # original-sheet coordinates
            poly = face.folded
            hits = []
            for j in range(len(poly)):
                e0, e1 = poly[j], poly[(j + 1) % len(poly)]
                d0, d1 = side_of(e0, a, b), side_of(e1, a, b)
                if abs(d0) < 1e-9:
                    hits.append(e0)
                if d0 * d1 < 0:
                    t = d0 / (d0 - d1)
                    hits.append((e0[0] + t * (e1[0] - e0[0]),
                                 e0[1] + t * (e1[1] - e0[1])))
            uniq = []
            for p in hits:
                if not any(math.dist(p, q) < 1e-7 for q in uniq):
                    uniq.append(p)
            d = (b[0] - a[0], b[1] - a[1])
            uniq.sort(key=lambda p: (p[0] - a[0]) * d[0]
                      + (p[1] - a[1]) * d[1])
            for p, q in zip(uniq, uniq[1:]):
                mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                if math.dist(p, q) > 1e-9 and self._contains(poly, mid):
                    seg = (apply(inv, p), apply(inv, q),
                           sheet_kind(kind, face.side))
                    # append unless this is already the latest
                    # recorded kind for the segment (a crease
                    # refolded the other way must record again)
                    if latest_crease_kind(seg, recorded) != seg[2]:
                        recorded.append(seg)
        total = sum(area(f.folded) for f in out)
        if abs(total - self.area) > 1e-6:
            raise ValueError(f"precrease: face area {total} != sheet area")
        return self._spawn(out, creases=tuple(recorded))

    def precrease(self, src, dst, kind="VALLEY", layers="ALL"):
        """Fold src to dst to make the crease, then unfold (one
        diagram step).  State afterwards is the same shape with
        faces split along the crease and the crease recorded;
        see precrease_line."""
        src, dst = tuple(map(float, src)), tuple(map(float, dst))
        if math.dist(src, dst) < 1e-9:
            raise ValueError("precrease: src and dst coincide")
        for label, pt in (("src", src), ("dst", dst)):
            if not any(self._contains(f.folded, pt) for f in self.faces):
                raise ValueError(f"precrease: {label} {pt} is not "
                                 "on the paper")
        mid = ((src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2)
        d = (dst[0] - src[0], dst[1] - src[1])
        a = (mid[0] - d[1], mid[1] + d[0])
        b = (mid[0] + d[1], mid[1] - d[0])
        return self.precrease_line(a, b, kind, layers)

    def with_creases_from(self, other):
        """This state, but with faces split along the crease lines
        recorded in other (original-sheet lines) and those creases
        merged into the record.  undo() uses this so unfolding a
        fold keeps the creases the fold made, as face subdivision,
        instead of restoring a crease-free sheet.  Splitting is by
        the infinite crease line: for a full-width precrease that
        is exact; a partial crease may subdivide extra faces along
        its line extension, which changes no geometry but can
        change later face-count layer selections."""
        faces = list(self.faces)
        for oa, ob, _kind in other.creases:
            out = []
            for face in faces:
                for keep_pos in (True, False):
                    part = clip(face.orig, oa, ob, keep_pos)
                    if part and area(part) > 1e-9:
                        out.append(Face(part, face.mat))
            faces = out
        recorded = list(self.creases)
        for seg in other.creases:
            if seg not in recorded:
                recorded.append(seg)
        return self._spawn(faces, creases=tuple(recorded))

    def collapse_waterbomb(self, apex, left, right):
        """Collapse a precreased square sheet into the waterbomb
        base (balloon): apex is the sheet centre, left/right are
        two adjacent sheet corners (the base corners of the
        resulting triangle), the other two corners fold down to
        left/right and the side midpoints meet at the base
        midpoint.  Face-graph rewrite, not an outline morph:

        - The current state must be the flat square sheet (one
          layer, all faces with the same transform), subdivided
          by both diagonals and the midline parallel to the base
          into the six regions below; a face crossing a region
          boundary means a precrease is missing and raises.
        - Recorded creases must cover both diagonals with one
          kind and the midline with the opposite kind (Maekawa at
          the centre: 4 diagonal segments against 2 midline
          segments).  Diagonals VALLEY + midline MOUNTAIN (as
          seen by the viewer) puts the far-side group in front;
          the opposite assignment puts the base-side group in
          front.
        - Each region maps rigidly: the two big triangles
          (base-side and far-side) onto the whole waterbomb
          triangle, the four small triangles onto its left/right
          halves.  Layer order bottom->top: back big triangle,
          back small triangles, front small triangles, front big
          triangle -- big triangles are the outer walls and the
          small triangles meet inside, as hinge contact forces
          (SPEC section 20).  Each front flap (front big corner
          over the front small triangle) folds up first.
        Area, rigidity and hinge coincidence/bending are checked;
        a torn hinge raises instead of producing a plausible
        triangle."""
        apex, left, right = (tuple(map(float, p))
                             for p in (apex, left, right))
        s = math.dist(left, right)
        if s <= 0 or abs(self.area - s * s) > 1e-6:
            raise ValueError("collapse_waterbomb: base left-right "
                             "must be the side of the square sheet")
        base_mid = ((left[0] + right[0]) / 2, (left[1] + right[1]) / 2)
        if abs(math.dist(apex, base_mid) - s / 2) > 1e-6 or \
                abs(math.dist(apex, left) - s / math.sqrt(2)) > 1e-6 or \
                abs(math.dist(apex, right) - s / math.sqrt(2)) > 1e-6:
            raise ValueError("collapse_waterbomb: apex must be the "
                             "sheet centre (distance side/2 from the "
                             "base midpoint, side/sqrt(2) from the "
                             "base corners)")
        far_left = (left[0] + 2 * (apex[0] - base_mid[0]),
                    left[1] + 2 * (apex[1] - base_mid[1]))
        far_right = (right[0] + 2 * (apex[0] - base_mid[0]),
                     right[1] + 2 * (apex[1] - base_mid[1]))
        mid_left = ((left[0] + far_left[0]) / 2,
                    (left[1] + far_left[1]) / 2)
        mid_right = ((right[0] + far_right[0]) / 2,
                     (right[1] + far_right[1]) / 2)
        if any(max(abs(f.mat[k] - self.faces[0].mat[k])
                   for k in range(6)) > 1e-9 for f in self.faces):
            raise ValueError("collapse_waterbomb: sheet is not flat "
                             "(faces do not share one transform); "
                             "precrease and unfold first")
        # crease kinds, converted to original-sheet segments via
        # the common flat transform
        inv = invert(self.faces[0].mat)
        def orig_seg(p, q):
            return (apply(inv, p), apply(inv, q))
        diag_segs = [orig_seg(apex, c) for c in
                     (left, right, far_left, far_right)]
        mid_segs = [orig_seg(mid_left, apex), orig_seg(apex, mid_right)]
        # records are sheet-relative; covering_kind returns the
        # sheet kind, converted to viewer kind below for the
        # front-group decision and the diagram arrow
        def covering_kind(segs):
            for kind in ("VALLEY", "MOUNTAIN"):
                if all(_latest_kind_covers(seg, self.creases, kind)
                       for seg in segs):
                    return kind
            return None
        diag_kind = covering_kind(diag_segs)
        mid_kind = covering_kind(mid_segs)
        if diag_kind is None:
            raise ValueError("collapse_waterbomb: both diagonals "
                             "must be precreased with one kind "
                             "(precrease() them first)")
        if mid_kind is None:
            raise ValueError("collapse_waterbomb: the midline "
                             "parallel to the base must be "
                             "precreased (precrease() it first)")
        if diag_kind == mid_kind:
            raise ValueError("collapse_waterbomb: diagonals and "
                             "midline must have opposite kinds "
                             f"(both are {diag_kind}); that crease "
                             "pattern does not collapse flat")
        side = self.faces[0].side
        diag_viewer = sheet_kind(diag_kind, side)
        mid_viewer = sheet_kind(mid_kind, side)
        front_group = "far" if diag_viewer == "VALLEY" else "base"
        # (group, category, region triangle, target triangle)
        regions = [
            ("base", "big", [apex, left, right],
             [apex, left, right]),
            ("far", "big", [apex, far_left, far_right],
             [apex, left, right]),
            ("base", "small", [apex, mid_left, left],
             [apex, base_mid, left]),
            ("base", "small", [apex, right, mid_right],
             [apex, right, base_mid]),
            ("far", "small", [apex, far_left, mid_left],
             [apex, left, base_mid]),
            ("far", "small", [apex, mid_right, far_right],
             [apex, base_mid, right]),
        ]
        buckets = {(g, c): [] for g in ("base", "far")
                   for c in ("big", "small")}
        region_area = [0.0] * len(regions)
        for face in self.faces:
            cen = (sum(p[0] for p in face.folded) / len(face.folded),
                   sum(p[1] for p in face.folded) / len(face.folded))
            hit = None
            for ri, (_g, _c, tri, _t) in enumerate(regions):
                if self._contains(tri, cen):
                    hit = ri
                    break
            if hit is None:
                raise ValueError("collapse_waterbomb: face outside "
                                 "the square sheet")
            group, cat, tri, target = regions[hit]
            if not all(self._contains(tri, p) for p in face.folded):
                raise ValueError(
                    "collapse_waterbomb: a face crosses a diagonal "
                    "or midline boundary; precrease both diagonals "
                    "and the midline before collapsing")
            region_area[hit] += area(face.folded)
            buckets[(group, cat)].append(
                Face(face.orig,
                     compose(_affine_map(tri, target), face.mat)))
        for ri, (_g, cat, _tri, _t) in enumerate(regions):
            expected = s * s / 4 if cat == "big" else s * s / 8
            if abs(region_area[ri] - expected) > 1e-6:
                raise ValueError(
                    "collapse_waterbomb: precrease regions do not "
                    f"cover the sheet (region {ri} area "
                    f"{region_area[ri]} != {expected})")
        back_group = "far" if front_group == "base" else "base"
        # Big triangles are the outer walls, small triangles
        # meet inside: hinge contact forces this order (diagonal
        # mountain = back sides touch, midline valley = front
        # sides touch; see SPEC section 20).  The reverse order
        # put the midline hinge faces at the two ends of the
        # stack with the big triangles between them -- a pocket
        # hinge crossing and an inverted centre assignment.
        faces = (buckets[(back_group, "big")]
                 + buckets[(back_group, "small")]
                 + buckets[(front_group, "small")]
                 + buckets[(front_group, "big")])
        _check_state(faces, math.sqrt(self.area),
                     "collapse_waterbomb")
        info = {"far_left": far_left, "far_right": far_right,
                "mid_left": mid_left, "mid_right": mid_right,
                "base_mid": base_mid, "midline_kind": mid_viewer,
                "diagonal_kind": diag_viewer}
        return self._spawn(faces), info

    def open_pocket_squash(self, apex, left, right, front_wall):
        """Open a pocket and squash it flat into a square (boat:
        hat -> square, then triangle -> smaller square).  The
        pocket outline is the right-isosceles triangle
        apex/left/right (right angle at apex); opening it brings
        left and right together at the new bottom point B on the
        apex->base-midpoint axis at distance |apex-left| from
        apex, and the base midpoint splits to the square's side
        points NL/NR.  This is the general operation
        collapse_pocket is not: that one squashes one flap of a
        preliminary base, this one opens the whole pocket, whose
        two walls each fold in half along the axis and land on
        opposite halves of the square.

        front_wall names the front wall group with a
        face-relative layer selector (front_at at a point in the
        wall, union(...) over points in each half of the wall,
        orig_rect for a sheet region).  There is no "top half of
        the stack" selector: in a partial order the wall is
        physical information the program must name by place.
        which faces form which wall is physical information the
        outline does not carry -- hinge coincidence alone does
        not determine it, because several hinges land on the same
        segment whichever half their face goes to -- so the
        program names the wall, as tuck_into_pocket names the
        pocket, and the engine checks it: the front wall must be
        exactly half the sheet area, every face is split by the
        axis and mapped rigidly (front wall to the NR half, back
        wall to the NL half), every resulting vertex lies in the
        square, and area/hinge checks pass or it raises.

        Layer order: right-side pieces first (reverse stack
        order), then left-side pieces (reverse stack order), so
        the left-side pieces form the front flap that folds up
        next and the right-side pieces the back flap.  Returns
        (new_state, info) with B/NL/NR for the diagram arrows
        (left and right corners travel to B)."""
        apex, left, right = (tuple(map(float, p))
                             for p in (apex, left, right))
        L = math.dist(apex, left)
        if L <= 0 or abs(math.dist(apex, right) - L) > 1e-6 or \
                abs(math.dist(left, right) - L * math.sqrt(2)) > 1e-6:
            raise ValueError("open_pocket_squash: apex/left/right "
                             "must form a right-isosceles triangle "
                             "(right angle at apex)")
        for label, pt in (("apex", apex), ("left", left),
                          ("right", right)):
            if not any(math.dist(p, pt) < 1e-6
                       for f in self.faces for p in f.folded):
                raise ValueError(f"open_pocket_squash: {label} {pt} "
                                 "is not a vertex of the model")
        M = ((left[0] + right[0]) / 2, (left[1] + right[1]) / 2)
        u = (M[0] - apex[0], M[1] - apex[1])
        n = math.hypot(*u)
        u = (u[0] / n, u[1] / n)
        B = (apex[0] + u[0] * L, apex[1] + u[1] * L)
        mid = ((apex[0] + B[0]) / 2, (apex[1] + B[1]) / 2)
        perp = (-u[1], u[0])
        if (right[0] - mid[0]) * perp[0] + \
                (right[1] - mid[1]) * perp[1] < 0:
            perp = (-perp[0], -perp[1])
        NR = (mid[0] + perp[0] * L / 2, mid[1] + perp[1] * L / 2)
        NL = (mid[0] - perp[0] * L / 2, mid[1] - perp[1] * L / 2)
        front_sel = self._select_layers(front_wall)
        total = sum(area(self.faces[i].folded) for i in front_sel)
        if abs(total - self.area / 2) > 1e-6:
            raise ValueError(
                "open_pocket_squash: front wall must be exactly "
                f"half the sheet area (got {total} of "
                f"{self.area}); name the whole pocket wall")
        # Wall identity seed: the front wall is the wall whose
        # exterior faces the viewer, so at the pocket centroid
        # the topmost face belongs to it and the bottommost does
        # not.  This rejects naming the complement (back) wall;
        # the exact-hinge check below rejects the rest
        # (44/44 half-area subsets passed before these checks).
        cen = ((apex[0] + left[0] + right[0]) / 3,
               (apex[1] + left[1] + right[1]) / 3)
        stack = self.stack_at(cen)
        if stack and (stack[-1] not in front_sel
                      or stack[0] in front_sel):
            raise ValueError(
                "open_pocket_squash: named front wall is not the "
                "front wall (topmost face at the pocket centre "
                "is not in it, or the bottommost is)")
        maps = {}
        for is_front, X in ((True, NR), (False, NL)):
            maps[(is_front, "L")] = _affine_map(
                [apex, left, M], [apex, B, X])
            maps[(is_front, "R")] = _affine_map(
                [apex, right, M], [apex, B, X])
        left_pieces, right_pieces = [], []  # (is_front, piece)
        sides_by_face: dict[int, set] = {}
        for i, face in enumerate(self.faces):
            inv = invert(face.mat)
            la, lb = apply(inv, apex), apply(inv, M)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part or area(part) < 1e-9:
                    continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded) / len(part),
                       sum(p[1] for p in nf.folded) / len(part))
                s = (cen[0] - apex[0]) * u[1] - (cen[1] - apex[1]) * u[0]
                sl = (left[0] - apex[0]) * u[1] - \
                    (left[1] - apex[1]) * u[0]
                if abs(s) < 1e-9:
                    continue
                side = "L" if s * sl > 0 else "R"
                sides_by_face.setdefault(i, set()).add(side)
                piece = Face(part, compose(
                    maps[(i in front_sel, side)], face.mat))
                (left_pieces if side == "L"
                 else right_pieces).append((i in front_sel, piece))
        # Bundle order: left-side pieces below right-side pieces.
        # Within a side, the front-wall subgroup sits below the
        # back-wall subgroup, and a subgroup whose map flips it
        # over (orientation-reversing: front-right and back-left)
        # reverses its internal stack order, exactly as a bundle
        # flipping over must.  The old whole-group reversal
        # reversed subgroups that only rotate in the plane,
        # putting the wall layers in an impossible order.
        def _ordered(pieces, side):
            out = []
            for is_front in (True, False):
                sub = [pc for f, pc in pieces if f == is_front]
                m = maps[(is_front, side)]
                if m[0] * m[3] - m[1] * m[2] < 0:
                    sub.reverse()
                out.extend(sub)
            return out
        faces = _ordered(left_pieces, "L") + _ordered(right_pieces, "R")
        square = [apex, NR, B, NL]
        for f in faces:
            for p in f.folded:
                if not self._contains(square, p):
                    raise ValueError(
                        "open_pocket_squash: a piece lands outside "
                        "the square; the named front wall is not a "
                        "pocket wall of this triangle")
        _check_state(faces, math.sqrt(self.area),
                     "open_pocket_squash")
        # Exact hinge coincidence, no bent-hinge allowance: the
        # squashed square is a flat state, so every shared edge
        # must land on itself.  A wrong wall assignment tears
        # hinges by a full segment (boat hat: gap 50) while the
        # bent allowance (one endpoint pivots) let it pass.
        for i in range(len(faces)):
            for j in range(i + 1, len(faces)):
                edge = shared_edge(faces[i], faces[j])
                if edge is None:
                    continue
                p_ = [apply(faces[i].mat, edge[0]),
                      apply(faces[i].mat, edge[1])]
                q_ = [apply(faces[j].mat, edge[0]),
                      apply(faces[j].mat, edge[1])]
                dist = min(max(math.dist(p_[0], q_[0]),
                               math.dist(p_[1], q_[1])),
                           max(math.dist(p_[0], q_[1]),
                               math.dist(p_[1], q_[0])))
                if dist > 1e-6:
                    raise ValueError(
                        "open_pocket_squash: named front wall is "
                        f"not a pocket wall (hinge between pieces "
                        f"{i} and {j} would tear, landing "
                        f"{dist:.3f} apart)")
        info = {"bottom": B, "left_point": NL, "right_point": NR,
                "base_mid": M}
        # Record the axis crease explicitly for faces containing
        # the apex.  Front wall folds along the axis as
        # a viewer valley, back wall as a viewer mountain
        # (sheet kind per face).  Auto-record guessing from
        # derived relations broke Maekawa on the boat square
        # (centre vertex M3 V3).
        creases = self.creases
        for is_front, kind in ((True, "VALLEY"),
                               (False, "MOUNTAIN")):
            # Only faces the axis actually cuts through (vertices
            # strictly on both sides of the axis line): a face
            # that merely has a pre-existing edge lying on the
            # axis line would otherwise get that crease's record
            # overwritten with the axis kind.
            sel = {i for i, f in enumerate(self.faces)
                   if (i in front_sel) == is_front
                   and any(math.dist(p, apex) < 1e-6
                           for p in f.folded)
                   and any(side_of(p, apex, M) > 1e-9
                           for p in f.folded)
                   and any(side_of(p, apex, M) < -1e-9
                           for p in f.folded)}
            creases = self._creases_with(sel, apex, M, kind,
                                         base=creases)
        return self._spawn(faces, creases=creases), info

    def refold(self, fixed, toggles, place="TOP", src=None, dst=None,
               above=()):
        """General local squash/refold: flip the folded/open state
        of named hinges, holding named faces fixed (SPEC 22).

        fixed is a face selector (front_at / back_at / union /
        orig_rect / ...): those faces keep their current
        transform exactly.  toggles is a list of original-sheet
        segments [[a, b], ...]; each segment must be exactly a
        union of whole hinges (shared edges of adjacent faces),
        so faces must already be split along it (precrease) --
        a toggle crossing an unsplit face, ending in the middle
        of a hinge, or matching no hinge is an error, never
        silently ignored.

        Every hinge of a flat state is either flat (the two faces
        have the same transform) or folded (the neighbour's
        transform is this face's composed with reflection across
        the shared segment in the original sheet).  A bent hinge
        (neither) is not a flat state and is rejected.  The new
        transform of every face is derived by BFS over the hinge
        graph from the fixed faces: across a hinge that ends up
        flat the neighbour takes the same transform, across one
        that ends up folded it takes the reflection composition,
        where toggled hinges flip their state and the rest keep
        it.  Two paths assigning different transforms to one face
        (tearing), a fixed face being forced to move, or a face
        unreachable from the fixed faces are all errors.  Area
        conservation, hinge coincidence, rigidity, and the
        flipped/kept status of every hinge are checked explicitly
        on the result, not merely trusted from the construction.

        Layer order: staying faces (transform unchanged, fixed or
        not) keep their relations exactly; moved faces land above
        every staying face (place="TOP"), below every staying
        face (place="BOTTOM"), or inserted into the staying
        stack below/above the staying faces a selector names
        (place=below(selector) / above(selector), as in
        fold_flap: a squash whose moved paper weaves between
        staying layers, e.g. wani step 14, where the upper body
        lands over the white diamond material but under the
        staying faces above it).  The named faces must all stay;
        naming a moved face or no face is an error.  This is
        expressed by list order through _transition_relations.
        Place says nothing about the
        order among moved faces themselves, and that order is
        where a local squash weaves: part of the moved paper can
        end up over another moved part while both land on the
        same side of the staying paper.  It is derived from
        hinge-contact constraints, in priority order, then
        topologically sorted:

        1. Bundle/wall rule.  Moved faces joined by non-toggled
           hinges form components.  A component hanging off a
           single toggled hinge line moves as a rigid bundle:
           its internal mountain/valley kinds are preserved, so
           a pair that overlapped before reverses iff it flips
           over.  A component attached along several hinge lines
           cannot move rigidly -- its internal hinges open
           during the refold and refold the other way (a pocket
           wall opening), flipping their kinds, so the pair
           reverses iff it does not flip over.
        2. Pocket axiom.  A face whose interior crosses the
           segment of a hinge that ends up folded cannot lie
           between that hinge's two walls near the crossing
           (it would pierce the fold).  If place, the old
           staying order, or rule 1 already puts the crossing
           face above (below) one wall, it is above (below)
           the other wall too; that derived constraint can
           order a same-depth moved pair that no other rule
           touches.  A crossing face forced between the walls
           by rules 1-2 and place is rejected, not silently
           ordered wrong.  If neither wall relation is known,
           the crossing face goes on the place side of both
           walls, adjusted by hinge-graph depth (a shallower
           crossing face is the underside of the moved bundle).
        3. Depth.  A pair that newly overlaps at different
           hinge-graph depths puts the face farther from the
           staying faces on top of the nearer one, whichever
           side of the staying paper the moved paper lands
           on: place governs moved-vs-staying, but inside the
           moved assembly the farther face is the one that
           folds over the nearer (wani step 5 lands BOTTOM
           yet its deeper triangle stays over the shallower
           one that flips under it).  A rigid bundle flipping
           behind the staying paper is rule 1's case, not
           this one: its internal order reverses there.
           These constraints yield to rules 1-2 and are
           dropped if they would put a face between pocket
           walls.
        4. Recorded crease contact.  A toggled hinge that folds
           shut (flat -> folded) between two moved faces at
           the same depth, where rule 3 is silent, brings
           together the sheet surfaces its recorded kind names:
           valley sheet = FRONT surfaces touch, so the face
           showing BACK is uppermost; mountain sheet = BACK
           surfaces touch, so the face showing FRONT is
           uppermost.  This is the precrease direction doing
           the work in a squash (wani step 4's diagonal, step
           5's y=75 segment).  It yields to rules 1-3: the
           preliminary-base squash folds its midline shut
           against its recorded kind because the deeper flap
           folds over the shallower one, and a component that
           opens can likewise refold a crease the other way;
           the reversal is then auto-recorded.  A shut hinge
           against a staying face is governed by place instead
           (folding a bundle behind the staying paper reverses
           its crease on purpose).  Same-depth pairs with no
           hinge contact are left to the topological tie-break
           (old list order).

        A cycle in the mandatory constraints is a woven moved
        bundle, which list order cannot express; it is rejected
        instead of silently ordering one region wrong.  The
        motion path is not fully determined by the toggle set,
        so the rigid-bundle vs opening-wall rule is the stated
        convention for the two cases.

        above is an optional list of (orig_pt, orig_pt) pairs
        naming, by original-sheet points inside the two faces,
        a moved face that must land above another moved face
        where they overlap.  The toggle set does not determine
        the motion path, and the depth convention above chooses
        the wrong weave when a gusset folds under a nearer face
        that flips over it (wani step 7: the side gussets land
        under the central tip they are hinged to, although they
        are deeper in the hinge graph).  An explicit above pair
        is therefore a mandatory constraint, checked against
        the bundle rule and the pocket axiom (a conflict is an
        error, never silently dropped); the soft depth and
        recorded-contact rules yield to it.  Naming a staying
        face, a point in no face or on a face boundary, or a
        pair that does not overlap in the new state is an
        error: place already governs moved-vs-staying, and a
        constraint that orders nothing must not pass silently.

        src/dst, when given, are the diagram arrow: src must be a
        material point of a moved face and dst where that point
        lands.  Returns (new_state, info); info["crease"] is the
        current image of the hinge segment at the start of the
        first toggle (the crease to draw), info["moved"] /
        info["staying"] the old face indices, info["depth"] the
        hinge-graph distance of each moved face from the staying
        faces, info["toggled"] the toggled (i, j, seg) hinges."""
        place_sel = None
        if isinstance(place, tuple):
            if len(place) != 3 or place[0] != "PLACE" \
                    or place[1] not in ("BELOW", "ABOVE"):
                raise ValueError(f"refold: bad place {place!r}")
            place_sel = place
            place = "TOP" if place[1] == "ABOVE" else "BOTTOM"
        elif place not in ("TOP", "BOTTOM"):
            raise ValueError(f"refold: place must be TOP, BOTTOM, "
                             f"below(selector) or above(selector), "
                             f"got {place!r}")
        try:
            fixed_sel = self._select_layers(fixed)
        except ValueError as e:
            raise ValueError(f"refold fixed: {e}") from e
        if not fixed_sel:
            raise ValueError("refold: fixed selector selects no faces; "
                             "name the faces that stay put")
        if not toggles:
            raise ValueError("refold: no toggles given; name the "
                             "hinge segments whose folded/open "
                             "state flips")
        toggle_segs = []
        for t in toggles:
            try:
                a, b = (tuple(map(float, p)) for p in t)
            except (TypeError, ValueError) as e:
                raise ValueError(f"refold: toggle {t!r} is not a "
                                 "segment [[x, y], [x, y]] in "
                                 "original-sheet coordinates") from e
            if len(a) != 2 or len(b) != 2:
                raise ValueError(f"refold: toggle {t!r} is not a "
                                 "segment [[x, y], [x, y]] in "
                                 "original-sheet coordinates")
            if math.dist(a, b) < 1e-9:
                raise ValueError(f"refold: degenerate toggle {t!r}")
            toggle_segs.append((a, b))

        hinges = _hinge_segments(self.faces)

        def hinge_status(mats, i, j, seg):
            if _mat_close(mats[i], mats[j]):
                return "flat"
            if _mat_close(mats[j],
                          compose(mats[i], reflect_mat(seg[0], seg[1]))):
                return "folded"
            return None

        old_mats = [f.mat for f in self.faces]
        status_old = []
        for i, j, seg in hinges:
            st = hinge_status(old_mats, i, j, seg)
            if st is None:
                raise ValueError(
                    f"refold: hinge between faces {i} and {j} along "
                    f"{seg} is neither flat nor folded (bent hinge); "
                    "refold needs a flat state")
            status_old.append(st)

        # Match toggles to hinges: a toggle must be covered by
        # whole hinges, and must not cut a hinge in two.
        toggled = set()
        first_hinge = None
        for a, b in toggle_segs:
            d = (b[0] - a[0], b[1] - a[1])
            length = math.hypot(*d)
            u = (d[0] / length, d[1] / length)
            intervals, matched = [], []
            for hi, (i, j, seg) in enumerate(hinges):
                if any(abs(u[0] * (p[1] - a[1])
                           - u[1] * (p[0] - a[0])) > 1e-6
                       for p in seg):
                    continue
                ts = [u[0] * (p[0] - a[0]) + u[1] * (p[1] - a[1])
                      for p in seg]
                lo, hi_t = max(0.0, min(ts)), min(length, max(ts))
                if hi_t - lo <= 1e-9:
                    continue
                if min(ts) < -1e-6 or max(ts) > length + 1e-6:
                    raise ValueError(
                        f"refold: toggle {(a, b)} cuts the hinge "
                        f"{seg} between faces {i} and {j}; split "
                        "the faces at the toggle endpoints first "
                        "(precrease)")
                intervals.append((lo, hi_t))
                matched.append(hi)
            if not matched:
                raise ValueError(
                    f"refold: toggle {(a, b)} does not match any "
                    "hinge; faces must be split along it first "
                    "(precrease), in original-sheet coordinates")
            covered = 0.0
            for lo, hi_t in sorted(intervals):
                if lo > covered + 1e-6:
                    raise ValueError(
                        f"refold: toggle {(a, b)} is not covered "
                        "by hinges (gap in the middle); faces "
                        "must be split along the whole toggle "
                        "first (precrease)")
                covered = max(covered, hi_t)
            if covered < length - 1e-6:
                raise ValueError(
                    f"refold: toggle {(a, b)} is not covered by "
                    "hinges (an end lies inside a face); faces "
                    "must be split along the whole toggle first "
                    "(precrease)")
            for hi in matched:
                if hi in toggled:
                    i, j, seg = hinges[hi]
                    raise ValueError(
                        f"refold: hinge {seg} between faces {i} "
                        f"and {j} is toggled more than once")
                toggled.add(hi)
            if first_hinge is None:
                # the hinge covering the start of the first toggle:
                # its current image is the crease drawn for the arrow
                start = [hi for hi, (lo, _h) in zip(matched, intervals)
                         if lo <= 1e-6]
                first_hinge = start[0] if start else matched[0]

        # BFS from the fixed faces over the hinge graph.
        adjacency = [[] for _ in self.faces]
        for hi, (i, j, seg) in enumerate(hinges):
            new_status = status_old[hi]
            if hi in toggled:
                new_status = ("folded" if new_status == "flat"
                              else "flat")
            adjacency[i].append((j, seg, new_status))
            adjacency[j].append((i, seg, new_status))
        new_mats = [None] * len(self.faces)
        queue = []
        for i in sorted(fixed_sel):
            new_mats[i] = old_mats[i]
            queue.append(i)
        while queue:
            i = queue.pop(0)
            for j, seg, new_status in adjacency[i]:
                cand = (new_mats[i] if new_status == "flat" else
                        compose(new_mats[i],
                                reflect_mat(seg[0], seg[1])))
                if new_mats[j] is None:
                    new_mats[j] = cand
                    queue.append(j)
                elif not _mat_close(new_mats[j], cand):
                    raise ValueError(
                        f"refold: inconsistent toggles: face {j} "
                        "would need two different positions "
                        f"(reached across hinge {seg}); the toggle "
                        "set tears the paper or forces a fixed "
                        "face to move")
        unreached = [i for i, m in enumerate(new_mats) if m is None]
        if unreached:
            raise ValueError(
                f"refold: faces {unreached} are not reached from "
                "the fixed faces through hinges")
        moved = [i for i in range(len(self.faces))
                 if not _mat_close(new_mats[i], old_mats[i])]
        staying = [i for i in range(len(self.faces))
                   if i not in set(moved)]
        # Insertion position of the moved block in the staying
        # stack (list order): TOP = above all staying, BOTTOM =
        # below all, below/above(selector) = just below the
        # lowest / above the highest named staying face.
        staying_pos = {face: idx for idx, face in enumerate(staying)}
        if place_sel is None:
            insert_pos = len(staying) if place == "TOP" else 0
        else:
            try:
                named = self._select_layers(place_sel[2])
            except ValueError as e:
                raise ValueError(f"refold place: {e}") from e
            if not named:
                raise ValueError("refold place: selector selects "
                                 "no faces")
            bad = sorted(named & set(moved))
            if bad:
                raise ValueError(
                    f"refold place: selector names moved faces "
                    f"{bad}; below/above must name staying faces "
                    "the moved paper lands under/over")
            positions = [staying_pos[i] for i in named]
            insert_pos = (min(positions) if place_sel[1] == "BELOW"
                          else max(positions) + 1)
        if not moved:
            raise ValueError("refold: toggles move nothing")

        # Explicit checks on the constructed state.
        new_faces_by_old = [Face(f.orig, new_mats[i])
                            for i, f in enumerate(self.faces)]
        total = sum(area(f.folded) for f in new_faces_by_old)
        if abs(total - self.area) > 1e-6:
            raise ValueError(f"refold: face area {total} != sheet "
                             f"area {self.area}")
        for i, f in enumerate(new_faces_by_old):
            a_, b_, c_, d_, _e, _f = f.mat
            if (abs(a_ * a_ + c_ * c_ - 1) > 1e-6
                    or abs(b_ * b_ + d_ * d_ - 1) > 1e-6
                    or abs(a_ * b_ + c_ * d_) > 1e-6
                    or abs(abs(a_ * d_ - b_ * c_) - 1) > 1e-6):
                raise ValueError(f"refold: face {i} transform is "
                                 "not rigid (paper stretched)")
        for hi, (i, j, seg) in enumerate(hinges):
            p = [apply(new_mats[i], seg[0]), apply(new_mats[i], seg[1])]
            q = [apply(new_mats[j], seg[0]), apply(new_mats[j], seg[1])]
            gap = min(max(math.dist(p[0], q[0]), math.dist(p[1], q[1])),
                      max(math.dist(p[0], q[1]), math.dist(p[1], q[0])))
            if gap > 1e-6:
                raise ValueError(
                    f"refold: hinge between faces {i} and {j} "
                    f"would tear (shared edge lands {gap:.3f} apart)")
            expect = status_old[hi]
            if hi in toggled:
                expect = "folded" if expect == "flat" else "flat"
            if hinge_status(new_mats, i, j, seg) != expect:
                raise ValueError(
                    f"refold: hinge between faces {i} and {j} did "
                    f"not end up {expect}")

        if (src is None) != (dst is None):
            raise ValueError("refold: src and dst must be given "
                             "together (the arrow)")
        if src is not None:
            src = tuple(map(float, src))
            dst = tuple(map(float, dst))
            if math.dist(src, dst) < 1e-9:
                raise ValueError("refold: arrow src and dst coincide")
            lands = any(
                self._contains(self.faces[i].folded, src)
                and math.dist(
                    apply(compose(new_mats[i], invert(old_mats[i])),
                          src), dst) <= 1e-4
                for i in moved)
            if not lands:
                raise ValueError(
                    f"refold: arrow {src} -> {dst} is not a "
                    "material point of a moved face landing at "
                    "dst; name a point that actually travels there")

        # Layer order among moved faces: constraints + topo sort.
        depth = {i: 0 for i in staying}
        frontier = list(staying)
        while frontier:
            nxt = []
            for i in frontier:
                for j, _seg, _st in adjacency[i]:
                    if j not in depth:
                        depth[j] = depth[i] + 1
                        nxt.append(j)
            frontier = nxt
        old_polys = [f.folded for f in self.faces]
        new_polys = [f.folded for f in new_faces_by_old]
        hinge_by_pair = {}
        for hi, (i, j, seg) in enumerate(hinges):
            hinge_by_pair.setdefault((i, j), []).append(hi)

        def det_sign(m):
            return 1 if m[0] * m[3] - m[1] * m[2] > 0 else -1

        # Components of moved faces joined by non-toggled hinges,
        # and how many distinct toggled hinge lines attach each
        # component to the rest of the model.  One line: the
        # component can swing as a rigid bundle, internal kinds
        # preserved.  Several lines: it must open during the
        # refold (pocket wall), internal kinds flip.
        comp_adj = {i: [] for i in moved}
        for hi, (i, j, _seg) in enumerate(hinges):
            if hi not in toggled and i in comp_adj and j in comp_adj:
                comp_adj[i].append(j)
                comp_adj[j].append(i)
        comp = {}
        for start in moved:
            if start in comp:
                continue
            cid = len(set(comp.values()))
            stack = [start]
            comp[start] = cid
            while stack:
                i = stack.pop()
                for j in comp_adj[i]:
                    if j not in comp:
                        comp[j] = cid
                        stack.append(j)
        attach_lines = {}
        for hi in toggled:
            i, j, seg = hinges[hi]
            for f in (i, j):
                if f not in comp:
                    continue
                d = (seg[1][0] - seg[0][0], seg[1][1] - seg[0][1])
                n = math.hypot(*d)
                u = (d[0] / n, d[1] / n)
                if u[0] < -1e-12 or (abs(u[0]) <= 1e-12 and u[1] < 0):
                    u = (-u[0], -u[1])
                offset = -u[1] * seg[0][0] + u[0] * seg[0][1]
                key = (round(u[0], 6), round(u[1], 6),
                       round(offset, 6))
                attach_lines.setdefault(comp[f], set()).add(key)

        def bundle_top(i, j, sample):
            # Top face of the pair before, from the region-wise
            # relations at sample (list order breaks undecided
            # ties).  The top identity changes iff exactly one
            # of (the pair flips over, its mountain/valley kind
            # flips) happens; the kind flips iff the component
            # is attached along several hinge lines and must
            # open during the refold.
            above = self.above_at(i, j, sample)
            top = max(i, j) if above is None else (i if above else j)
            flips_over = det_sign(new_mats[top]) \
                != det_sign(old_mats[top])
            kind_flips = len(attach_lines.get(comp[i], ())) != 1
            if flips_over != kind_flips:
                top = j if top == i else i
            return top

        below_of = {i: set() for i in moved}   # faces below i
        above_of = {i: set() for i in moved}   # faces above i

        def reaches(src, dst):
            seen, stack = set(), [src]
            while stack:
                cur = stack.pop()
                if cur == dst:
                    return True
                if cur in seen:
                    continue
                seen.add(cur)
                stack.extend(above_of[cur])
            return False

        def add_constraint(below, above, mandatory):
            if below in below_of[above]:
                return False
            if reaches(above, below):
                if mandatory:
                    raise ValueError(
                        f"refold: moved faces {below} and {above} "
                        "have a cyclic layer order (woven bundle); "
                        "place TOP/BOTTOM list order cannot "
                        "express it -- split the refold or name "
                        "the weave with a more specific operation")
                return False  # soft rule yields to mandatory rules
            below_of[above].add(below)
            above_of[below].add(above)
            return True

        def snapshot_constraints():
            return ({i: set(s) for i, s in below_of.items()},
                    {i: set(s) for i, s in above_of.items()})

        def restore_constraints(snap):
            below_of.clear()
            below_of.update({i: set(s) for i, s in snap[0].items()})
            above_of.clear()
            above_of.update({i: set(s) for i, s in snap[1].items()})

        moved_set, staying_set = set(moved), set(staying)

        # Pocket triples: (wall_i, wall_j, crossing_k, seg,
        # sample) for every hinge that ends up folded and every
        # face k whose interior crosses that hinge's segment in
        # the new state.  Such a k cannot lie between the walls
        # near the crossing.  The sample point sits just inside
        # the walls' overlap, inside k, next to the crossing.
        def crossing_midpoint(p, q, poly):
            d = (q[0] - p[0], q[1] - p[1])
            seg_len = math.hypot(*d)
            ts = [0.0, 1.0]
            for a in range(len(poly)):
                b = poly[(a + 1) % len(poly)]
                e = (b[0] - poly[a][0], b[1] - poly[a][1])
                den = d[0] * e[1] - d[1] * e[0]
                if abs(den) < 1e-12:
                    continue
                t = ((poly[a][0] - p[0]) * e[1]
                     - (poly[a][1] - p[1]) * e[0]) / den
                u = ((poly[a][0] - p[0]) * d[1]
                     - (poly[a][1] - p[1]) * d[0]) / den
                if 0.0 < t < 1.0 and -1e-9 <= u <= 1.0 + 1e-9:
                    ts.append(t)
            best = None
            for t0, t1 in zip(sorted(set(ts)), sorted(set(ts))[1:]):
                if (t1 - t0) * seg_len <= 1e-7:
                    continue
                tm = (t0 + t1) / 2
                mid = (p[0] + tm * d[0], p[1] + tm * d[1])
                if not _point_in_poly(mid, poly):
                    continue
                # interior crossing, not the segment running
                # along k's boundary (a wall edge, not a pierce)
                dist_b = min(
                    abs((poly[a + 1 if a + 1 < len(poly) else 0][0]
                         - poly[a][0]) * (mid[1] - poly[a][1])
                        - (poly[a + 1 if a + 1 < len(poly) else 0][1]
                           - poly[a][1]) * (mid[0] - poly[a][0]))
                    / max(math.dist(
                        poly[a],
                        poly[a + 1 if a + 1 < len(poly) else 0]),
                        1e-12)
                    for a in range(len(poly)))
                if dist_b <= 1e-7:
                    continue
                if best is None or (t1 - t0) > best[0]:
                    best = (t1 - t0, mid)
            return best[1] if best else None

        pocket_triples = []
        for hi, (i, j, seg) in enumerate(hinges):
            new_status = status_old[hi]
            if hi in toggled:
                new_status = ("folded" if new_status == "flat"
                              else "flat")
            if new_status != "folded":
                continue
            inter = _intersection(new_polys[i], new_polys[j])
            if not inter or _poly_area(inter) <= 1e-9:
                continue
            p = apply(new_mats[i], seg[0])
            q = apply(new_mats[i], seg[1])
            cen = _centroid(inter)
            for k in range(len(self.faces)):
                if k in (i, j):
                    continue
                m = crossing_midpoint(p, q, new_polys[k])
                if m is None:
                    continue
                sample = m
                for frac in (0.01, 0.001, 0.1, 0.0001):
                    cand = (m[0] + frac * (cen[0] - m[0]),
                            m[1] + frac * (cen[1] - m[1]))
                    if all(_point_in_poly(cand, new_polys[t])
                           for t in (i, j, k)):
                        sample = cand
                        break
                pocket_triples.append((i, j, k, seg, sample))

        def known_above(a, b, sample):
            """True/False if the constraints so far (bundle,
            pocket derivations, recorded contact, depth) plus
            place (moved vs staying) plus the old relations
            (staying vs staying) already order a above/below b
            at sample; None if undecided."""
            if a == b:
                return None
            a_moved, b_moved = a in moved_set, b in moved_set
            if a_moved and b_moved:
                if reaches(b, a):
                    return True
                if reaches(a, b):
                    return False
                return None
            if a_moved != b_moved:
                stay = b if a_moved else a
                moved_above = staying_pos[stay] < insert_pos
                return moved_above if a_moved else not moved_above
            return self.above_at(a, b, sample)

        def propagate_pocket():
            """Derive moved/moved orders from the pocket axiom
            until fixpoint; raise if a crossing face is forced
            between the walls by what is already known."""
            changed = True
            while changed:
                changed = False
                for i, j, k, seg, sample in pocket_triples:
                    ki = known_above(k, i, sample)
                    kj = known_above(k, j, sample)
                    if ki is not None and kj is not None:
                        if ki != kj:
                            raise ValueError(
                                f"refold: face {k} would lie "
                                f"between pocket walls {i} and {j} "
                                f"at hinge {seg}, crossing the "
                                "fold; place, the staying order, "
                                "and the bundle/contact rules "
                                "force it there -- split the "
                                "refold or change place")
                        continue
                    # k is on a known side of one wall, so it is
                    # on the same side of the other wall.  Only
                    # a moved/moved pair can still be undecided
                    # here (place and the old relations decide
                    # the rest), and that is the derivation
                    # place alone could not make.
                    for wall, known, other in ((i, ki, j),
                                               (j, kj, i)):
                        if known is None or k not in moved_set \
                                or other not in moved_set:
                            continue
                        if known:
                            changed |= add_constraint(other, k, True)
                        else:
                            changed |= add_constraint(k, other, True)

        depth_constraints = []
        for x in range(len(moved)):
            for y in range(x + 1, len(moved)):
                i, j = moved[x], moved[y]
                inter_new = _intersection(new_polys[i], new_polys[j])
                if not inter_new or _poly_area(inter_new) <= 1e-9:
                    continue
                pair = (min(i, j), max(i, j))
                his = hinge_by_pair.get(pair, [])
                folded_hinge = [hi for hi in his
                                if hinge_status(new_mats, i, j,
                                                hinges[hi][2])
                                == "folded"]
                inter_old = _intersection(old_polys[i], old_polys[j])
                old_overlap = bool(inter_old) \
                    and _poly_area(inter_old) > 1e-9
                if folded_hinge and not any(hi in toggled
                                             for hi in folded_hinge):
                    # Hinge stays folded.  Sample the old top
                    # face near the hinge, inside the old overlap.
                    seg = hinges[folded_hinge[0]][2]
                    hmid = apply(old_mats[i],
                                 ((seg[0][0] + seg[1][0]) / 2,
                                  (seg[0][1] + seg[1][1]) / 2))
                    cen = _centroid(inter_old) if old_overlap else hmid
                    sample = (hmid[0] + 0.01 * (cen[0] - hmid[0]),
                              hmid[1] + 0.01 * (cen[1] - hmid[1]))
                    top = bundle_top(i, j, sample)
                    add_constraint(j if top == i else i, top, True)
                elif old_overlap and comp[i] == comp[j] \
                        and _mat_close(
                            compose(invert(old_mats[i]), old_mats[j]),
                            compose(invert(new_mats[i]),
                                    new_mats[j])):
                    # Overlapped before, same component, relative
                    # transform unchanged: bundle/wall rule.
                    top = bundle_top(i, j, _centroid(inter_old))
                    add_constraint(j if top == i else i, top, True)
                elif depth[i] != depth[j]:
                    # Newly overlapping pair: the face farther
                    # from the staying faces folds over the
                    # nearer one inside the moved assembly,
                    # whichever side of the staying paper the
                    # assembly lands on (place is moved-vs-
                    # staying only; a rigid bundle flipping
                    # behind is the bundle rule above, whose
                    # internal order reverses).  Same-depth
                    # pairs get no depth constraint; recorded
                    # crease contact below orders them.
                    deeper = i if depth[i] > depth[j] else j
                    shallower = j if deeper == i else i
                    top, below = deeper, shallower
                    # a toggled hinge folding shut is a stronger
                    # depth signal than a plain new overlap
                    strength = abs(depth[i] - depth[j]) \
                        + (10 if folded_hinge else 0)
                    depth_constraints.append(
                        (-strength, i, j, below, top))
        # Rule 2 (pocket axiom) on top of rule 1 (bundle/wall,
        # added in the pair loop above) and place: this orders
        # moved pairs that share a depth and no hinge, e.g. the
        # wani step-4 top band over the squashed triangle --
        # the band lands above the staying wall (place TOP),
        # so it cannot sit under the moved wall either.
        propagate_pocket()
        # Explicit above pairs: mandatory weave constraints the
        # program names because the toggle set does not
        # determine the motion path (see the docstring).  They
        # are checked against rules 1-2 above -- a conflict
        # raises through add_constraint/propagate_pocket --
        # and the soft depth/recorded rules below yield to
        # them.  Each point must lie strictly inside exactly
        # one moved face's original polygon, and the pair must
        # overlap in the new state, so a constraint that
        # orders nothing cannot pass silently.
        for pair in above or ():
            try:
                pt_above, pt_below = (tuple(map(float, p))
                                      for p in pair)
            except (TypeError, ValueError):
                raise ValueError(
                    f"refold: above pair {pair!r} is not "
                    "[(x, y), (x, y)] original-sheet points")
            named = []
            for pt in (pt_above, pt_below):
                hits = []
                for i, f in enumerate(self.faces):
                    if not self._contains(f.orig, pt):
                        continue
                    # strictly inside: not on a face boundary,
                    # where the point would name several faces
                    on_edge = False
                    for a in range(len(f.orig)):
                        p, q = f.orig[a], f.orig[
                            (a + 1) % len(f.orig)]
                        d = (q[0] - p[0], q[1] - p[1])
                        t = max(0.0, min(1.0, (
                            (pt[0] - p[0]) * d[0]
                            + (pt[1] - p[1]) * d[1])
                            / max(d[0] * d[0] + d[1] * d[1],
                                  1e-18)))
                        if math.hypot(pt[0] - (p[0] + t * d[0]),
                                      pt[1] - (p[1] + t * d[1])
                                      ) < 1e-7:
                            on_edge = True
                            break
                    if not on_edge:
                        hits.append(i)
                if len(hits) != 1:
                    raise ValueError(
                        f"refold: above point {pt} lies in "
                        f"{len(hits)} faces; name a point "
                        "strictly inside one original-sheet face")
                named.append(hits[0])
            upper, lower = named
            if upper == lower:
                raise ValueError(
                    "refold: above pair names the same face "
                    f"twice ({pt_above}, {pt_below})")
            for i, pt in ((upper, pt_above), (lower, pt_below)):
                if i not in moved_set:
                    raise ValueError(
                        f"refold: above point {pt} names face "
                        f"{i}, which does not move; place "
                        "already governs moved-vs-staying order")
            inter = _intersection(new_polys[upper],
                                  new_polys[lower])
            if not inter or _poly_area(inter) <= 1e-9:
                raise ValueError(
                    f"refold: above pair ({pt_above}, "
                    f"{pt_below}) faces do not overlap in the "
                    "new state; the constraint would order "
                    "nothing")
            add_constraint(lower, upper, True)
            propagate_pocket()
        # Rule 3 (depth): a newly overlapping pair at different
        # hinge-graph depths is ordered by which face folds
        # over which inside the moved assembly -- the farther
        # face over the nearer, whichever side of the staying
        # paper the assembly lands on.  Dropped where it would
        # put a face between pocket walls.
        # This outranks recorded crease contact below: the
        # preliminary-base squash folds its midline hinge shut
        # the opposite way from its recorded kind, because the
        # deeper flap folds over the shallower one and the
        # crease reverses (auto-recording appends that).
        for _s, _i, _j, below, top in sorted(depth_constraints):
            snap = snapshot_constraints()
            if add_constraint(below, top, False):
                try:
                    propagate_pocket()
                except ValueError:
                    restore_constraints(snap)
        # Rule 4 (recorded crease contact): a toggled hinge
        # folding shut between two moved faces at the same
        # depth -- where rule 3 is silent -- brings together
        # the surfaces its recorded kind names.  Soft against
        # rules 1-3: if they already force the opposite order,
        # the crease refolds the other way and auto-recording
        # appends the reversal.
        for hi in sorted(toggled):
            if status_old[hi] != "flat":
                continue            # only hinges folding shut
            i, j, seg = hinges[hi]
            if i not in moved_set or j not in moved_set:
                continue            # place governs vs staying
            hist = latest_crease_kind(seg, self.creases)
            if hist is None:
                continue            # new crease: kind is free
            want_side = "BACK" if hist == "VALLEY" else "FRONT"
            if new_faces_by_old[i].side == want_side:
                upper, lower = i, j
            elif new_faces_by_old[j].side == want_side:
                upper, lower = j, i
            else:
                continue            # cannot happen folded; be safe
            snap = snapshot_constraints()
            if add_constraint(lower, upper, False):
                try:
                    propagate_pocket()
                except ValueError:
                    restore_constraints(snap)
        # Crossing faces still undecided against both walls:
        # put them on one side of both (pocket axiom), choosing
        # the side by depth/place, trying the other side if the
        # first forces a different crossing face between walls.
        for i, j, k, seg, sample in pocket_triples:
            if k not in moved_set or i not in moved_set \
                    or j not in moved_set:
                continue
            if known_above(k, i, sample) is not None \
                    or known_above(k, j, sample) is not None:
                continue
            if depth[k] > max(depth[i], depth[j]):
                above_both = True       # deeper folds over both
            elif depth[k] < min(depth[i], depth[j]):
                above_both = False      # shallower under both
            else:
                above_both = place == "TOP"
            for side in (above_both, not above_both):
                snap = snapshot_constraints()
                try:
                    if side:
                        add_constraint(i, k, True)
                        add_constraint(j, k, True)
                    else:
                        add_constraint(k, i, True)
                        add_constraint(k, j, True)
                    propagate_pocket()
                    break
                except ValueError:
                    restore_constraints(snap)
            else:
                raise ValueError(
                    f"refold: face {k} crossing hinge {seg} "
                    f"between walls {i} and {j} cannot be placed "
                    "on either side of the pocket; split the "
                    "refold or name the weave with a more "
                    "specific operation")
        moved_order = []
        remaining = set(moved)
        while remaining:
            ready = [i for i in remaining
                     if not (below_of[i] & remaining)]
            if not ready:
                raise ValueError(
                    f"refold: moved faces {sorted(remaining)} "
                    "have a cyclic layer order (woven bundle); "
                    "place TOP/BOTTOM list order cannot express "
                    "it -- split the refold or name the weave "
                    "with a more specific operation")
            if place == "TOP":
                pick = min(ready, key=lambda i: (depth[i], i))
            else:
                pick = min(ready, key=lambda i: (-depth[i], -i))
            moved_order.append(pick)
            remaining.remove(pick)

        # Final pocket check on the order actually chosen
        # (tie-breaks included): never emit a state with a face
        # between pocket walls at a hinge it crosses.
        pos = {face: idx for idx, face in enumerate(moved_order)}

        def final_above(a, b, sample):
            a_moved, b_moved = a in moved_set, b in moved_set
            if a_moved and b_moved:
                return pos[a] > pos[b]
            if a_moved != b_moved:
                stay = b if a_moved else a
                moved_above = staying_pos[stay] < insert_pos
                return moved_above if a_moved else not moved_above
            above = self.above_at(a, b, sample)
            # undecided staying pair: list order breaks the tie,
            # and staying faces keep their old relative order
            return a > b if above is None else above

        for i, j, k, seg, sample in pocket_triples:
            if final_above(k, i, sample) != final_above(k, j, sample):
                raise ValueError(
                    f"refold: face {k} would lie between pocket "
                    f"walls {i} and {j} at hinge {seg}, crossing "
                    "the fold; split the refold or change place")

        order = (staying[:insert_pos] + moved_order
                 + staying[insert_pos:])
        faces = [new_faces_by_old[i] for i in order]
        fi, fj, fseg = hinges[first_hinge]
        info = {
            "crease": (apply(old_mats[fi], fseg[0]),
                       apply(old_mats[fi], fseg[1])),
            "moved": moved,
            "staying": staying,
            "depth": {i: depth[i] for i in moved},
            "toggled": [hinges[hi] for hi in sorted(toggled)],
        }
        return self._spawn(faces), info

    def fold_line(self, a, b, move_positive, kind="VALLEY", layers="ALL", place="AUTO", allow_bend=False):
        sel = self._select(layers)
        # split selected faces by crease (in folded space; preimage in orig)
        pieces: list[tuple[Face, bool]] = []  # (face, moves?)
        for i, face in enumerate(self.faces):
            if i not in sel:
                pieces.append((face, False)); continue
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            # which orig side corresponds to folded move side?
            test = apply(face.mat, face.orig[0])
            # split orig poly both ways, classify by folded centroid
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part: continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded)/len(part),
                       sum(p[1] for p in nf.folded)/len(part))
                moves = (side_of(cen, a, b) > 0) == move_positive
                pieces.append((nf, moves))
        if not any(m for _, m in pieces):
            raise ValueError("fold moves nothing")
        # TEAR CHECK: connected faces split by fold must hinge on crease
        for i in range(len(pieces)):
            for j in range(i+1, len(pieces)):
                fi, mi = pieces[i]; fj, mj = pieces[j]
                if mi == mj: continue
                edge = shared_edge(fi, fj)
                if edge is None: continue
                # shared edge in folded space (use staying face transform;
                # both transforms agree on a true hinge)
                e1, e2 = apply(fi.mat, edge[0]), apply(fi.mat, edge[1])
                d = max(abs(side_of(e1,a,b)), abs(side_of(e2,a,b))) / math.dist(a,b)
                if d > 1e-6 and not allow_bend:
                    raise ValueError(
                        f"impossible fold: it would tear the paper. Two connected "
                        f"faces (sharing an edge in the sheet) are split by this "
                        f"fold, but their shared edge is not on the crease line "
                        f"(distance {d:.1f}). This is the pocket/layer problem: "
                        f"the part you want to move is attached elsewhere.")
        refl = reflect_mat(a, b)
        stay = [f for f, m in pieces if not m]
        moved = [Face(f.orig, compose(refl, f.mat)) for f, m in pieces if m]
        if place == "TOP": faces = stay + moved[::-1]
        elif place == "BOTTOM": faces = moved + stay
        elif place == "AUTO":
            faces = (stay + moved[::-1] if kind == "VALLEY"
                     else moved + stay)
        elif place == "INSIDE":
            raise ValueError(
                "fold_line: place 'INSIDE' is abolished (numeric "
                "depth in the global list is not a physical "
                "place); use fold_flap with below(front_at(pt, n)) "
                "or tuck_into_pocket")
        else:
            raise ValueError(f"fold_line: bad place {place!r}")
        return self._spawn(faces,
                           creases=self._creases_with(sel, a, b, kind))

    def squash_pocket(self, apex, corner, inside):
        """Open a pocket flap and squash it flat: the top layer of the flap
        reflects across the apex-corner edge, spreading the pocket into a
        square. The layer underneath stays where it was."""
        mid = ((apex[0]+corner[0]+inside[0])/3, (apex[1]+corner[1]+inside[1])/3)
        idx = self._select(f"AT({mid[0]},{mid[1]})")
        if not idx: raise ValueError("squash: no flap at that point")
        i = max(idx)
        refl = reflect_mat(apex, corner)
        faces = list(self.faces)
        f = faces.pop(i)
        faces.append(Face(f.orig, compose(refl, f.mat)))
        return self._spawn(faces)

    def collapse_pocket(self, apex, corner, base):
        """Open the top pocket flap of a folded triangle and squash it flat.

        This is the square-base (preliminary base) collapse, defined as a
        face-graph rewrite, not a hand-drawn outline:

        - The current outline must be the right-isosceles triangle
          apex/corner/base (|apex-corner| = |apex-base| = L,
          |corner-base| = L*sqrt(2)).  The top layer group of area
          half the sheet is the pocket flap: two walls (lower half of
          the group, upper half), each wall covering the triangle.
          The remaining faces stay where they are.  L is the half
          diagonal (crane) or a quarter of it (kohaku crane, whose
          preliminary base is folded in half again before squashing);
          the operation is scale-free.
        - Each wall is split by the crease apex -> M, M the midpoint
          of corner-base.  The corner piece maps apex/corner/M onto
          apex/base/side and the base piece maps apex/M/base onto
          apex/side/base, where side is M for the lower wall (it keeps
          the half it already occupies) and X = apex+base-M for the
          upper wall (it spreads to the other half).  The corner
          therefore lands exactly on base, and the two walls form the
          square apex/M/base/X of side L/sqrt(2).
        - Every piece map is checked rigid, total area is conserved,
          and every orig-shared edge must land on the same folded
          segment (or bend about one fixed endpoint); otherwise the
          operation raises instead of producing a plausible outline.

        Layer order: staying faces keep their order at the bottom;
        lower-wall pieces come next, then upper-wall pieces (they fold
        down over the lower wall).
        """
        apex, corner, base = (tuple(map(float, p)) for p in (apex, corner, base))
        L = math.dist(apex, corner)
        if L <= 0 or abs(math.dist(apex, base) - L) > 1e-6:
            raise ValueError("collapse_pocket: apex must be equidistant from corner and base")
        if abs(math.dist(corner, base) - L * math.sqrt(2)) > 1e-6:
            raise ValueError("collapse_pocket: corner-base must be L*sqrt(2)")
        mid = ((corner[0] + base[0]) / 2, (corner[1] + base[1]) / 2)
        far = (apex[0] + base[0] - mid[0], apex[1] + base[1] - mid[1])
        for p, q in [(apex, mid), (mid, base), (base, far), (far, apex)]:
            if abs(math.dist(p, q) - L / math.sqrt(2)) > 1e-6:
                raise ValueError("collapse_pocket: derived target is not a square")
        stay, flap = _top_group(self.faces, self.area / 2,
                                "collapse_pocket")
        if not stay:
            raise ValueError("collapse_pocket: need a pocket flap over a staying flap")
        lower, upper = _top_group(flap, self.area / 4,
                                  "collapse_pocket")
        # lower is the bottom half of the flap, upper the top half
        walls = [(lower, mid), (upper, far)]
        # Layer order: base pieces of both walls first, then corner
        # pieces of both walls (the corner folds down over the base
        # halves).  Grouping by wall instead would put both halves
        # of one side of the square on top, and the next operation
        # (petal fold) would find no outer wall on the other side.
        base_pieces, corner_pieces = [], []
        def _flips(src, dst):
            def sa(t):
                return ((t[1][0] - t[0][0]) * (t[2][1] - t[0][1])
                        - (t[1][1] - t[0][1]) * (t[2][0] - t[0][0]))
            return sa(src) * sa(dst) < 0
        for wall, side in walls:
            # Collect each wall's pieces separately: a subgroup
            # whose map flips it over reverses its internal stack
            # order (a flipping bundle must), a rotating subgroup
            # keeps it.  Appending both walls in list order put
            # the quarter-vertex sectors in the impossible
            # B,F,F,B stack (kohaku Maekawa M2/V2).
            wall_base, wall_corner = [], []
            for face in wall:
                if not _clip_poly(face.folded, [apex, corner, base]):
                    raise ValueError("collapse_pocket: flap face outside the triangle")
                pc = _piece(face, [apex, corner, mid], [apex, base, side])
                if pc:
                    wall_corner.append(pc)
                pc = _piece(face, [apex, mid, base], [apex, side, base])
                if pc:
                    wall_base.append(pc)
            if _flips([apex, corner, mid], [apex, base, side]):
                wall_corner.reverse()
            if _flips([apex, mid, base], [apex, side, base]):
                wall_base.reverse()
            base_pieces.extend(wall_base)
            corner_pieces.extend(wall_corner)
        faces = list(stay) + base_pieces + corner_pieces
        _check_state(faces, math.sqrt(self.area), "collapse_pocket")
        return self._spawn(faces)

    def _petal_walls(self, layers, square, s):
        """Split a named local flap into (stay, inner, outer).

        layers is a face selector naming exactly the two walls of
        the pocket (outer + inner), e.g. a bundle_at capture or a
        union of them over the two halves of the square.  The
        selector is the physical information the outline does not
        carry -- which layers form this flap, in a model where the
        flap is only part of the sheet and the walls are not a
        fixed fraction of it -- so the program names it and the
        engine checks it:

        - every named face lies inside the square, the named area
          is exactly two squares (two walls of area s^2 each);
        - at every point of every named face (arrangement cells
          against all other faces, so no region is sampled away)
          the named faces are the top two layers of the local
          stack: the outer wall is topmost everywhere on it, the
          inner wall second everywhere on it.  A wall buried under
          another layer, a staying layer interleaved between the
          walls, or a face woven across the outer/inner interface
          is rejected instead of being assigned by list position;
        - each wall covers the square exactly once (area s^2 and
          union area s^2, so no overlap within a wall and no hole).

        Faces keep list order within each wall; the staying faces
        keep theirs.  Returns face lists (stay, inner, outer)."""
        sel = self._select_layers(layers)
        if not sel:
            raise ValueError("petal_fold: layers selector names no faces")
        stay = [f for i, f in enumerate(self.faces) if i not in sel]
        if not stay:
            raise ValueError(
                "petal_fold: layers names the whole model; a petal "
                "fold needs a staying back flap / rest of model")
        total = sum(area(self.faces[i].folded) for i in sel)
        if abs(total - 2 * s * s) > 1e-6:
            raise ValueError(
                f"petal_fold: named walls must be exactly two "
                f"squares of area {s * s} (outer + inner = "
                f"{2 * s * s}), got {total}; name the whole pocket "
                f"walls and nothing else")
        for i in sorted(sel):
            for p in self.faces[i].folded:
                if not self._contains(square, p):
                    raise ValueError(
                        "petal_fold: named wall face outside the "
                        f"square {square}: vertex {p}")
        outer_idx, inner_idx = [], []
        for i in sorted(sel):
            # arrangement cells of this face against every other
            # face: on each cell the covering stack is constant
            cells = [self.faces[i].folded]
            for j, other in enumerate(self.faces):
                if j == i:
                    continue
                poly = other.folded
                if not _bbox_overlap(_bbox(self.faces[i].folded),
                                     _bbox(poly)):
                    continue
                split = []
                for cell in cells:
                    if not _bbox_overlap(_bbox(cell), _bbox(poly)):
                        split.append(cell)
                        continue
                    inside = _intersection(cell, poly)
                    if not inside:
                        split.append(cell)
                        continue
                    outside = _subtract_convex(cell, poly)
                    if not outside:
                        split.append(cell)
                        continue
                    split.append(inside)
                    split.extend(outside)
                cells = split
                if len(cells) > 4096:
                    raise ValueError(
                        "petal_fold: wall arrangement too complex; "
                        "cannot identify outer/inner walls")
            ranks = set()
            for cell in cells:
                if _poly_area(cell) <= 1e-9:
                    continue
                cen = _centroid(cell)
                stack = self.stack_at(cen)
                if i not in stack:
                    continue
                rank = len(stack) - 1 - stack.index(i)
                if rank > 1 or len(stack) < 2 \
                        or stack[-1] not in sel \
                        or stack[-2] not in sel:
                    raise ValueError(
                        "petal_fold: named walls are not the top "
                        f"two layers over the square (at {cen} the "
                        f"local stack is {stack}); a buried or "
                        "interleaved wall cannot be petal-folded "
                        "without moving what covers it")
                ranks.add(rank)
            if len(ranks) != 1:
                raise ValueError(
                    "petal_fold: a named wall face is outer wall "
                    "in one region and inner wall in another "
                    "(woven across the wall interface); it has no "
                    "single wall")
            (outer_idx if ranks == {0} else inner_idx).append(i)
        walls = []
        for label, idx in (("outer", outer_idx), ("inner", inner_idx)):
            faces = [self.faces[i] for i in idx]
            wall_area = sum(area(f.folded) for f in faces)
            if abs(wall_area - s * s) > 1e-6:
                raise ValueError(
                    f"petal_fold: {label} wall area {wall_area} "
                    f"!= square area {s * s}")
            if abs(_union_area([f.folded for f in faces])
                   - s * s) > 1e-6:
                raise ValueError(
                    f"petal_fold: {label} wall does not cover the "
                    "square exactly once (overlap or hole)")
            walls.append(faces)
        return stay, walls[1], walls[0]

    def petal_fold(self, closed, open_pt, left, right, layers=None):
        """Petal fold of the front flap of a square base (bird base half).

        Geometry (folded square closed/open/left/right, side s):
        kite creases open->A and open->B, where A,B lie on the
        closed-left / closed-right edges at fraction sqrt(2)-1 from
        left/right; M is the point on open->closed at distance s from
        open (left and right land on M); T is open reflected across
        line A-B (the lifted tip, beyond closed).  Scale-free: s is
        read from the geometry (crane square side 50, kohaku 35.36).

        Face-graph rewrite, not an outline morph.  Without layers,
        the layer groups are identified by area (outer wall = top
        quarter of the sheet, inner wall = next quarter, back flap
        = the rest), so the same operation works with quarter-sheet
        faces or with the eighth-sheet faces of the kohaku
        preliminary base.  With layers -- a face selector naming
        exactly the outer + inner walls of a local flap, e.g.
        union(bundle_at(pt1, 2), bundle_at(pt2, 2)) over the two
        halves of the square -- the flap may be any part of a
        larger model: each wall has area s^2 (not a fixed fraction
        of the sheet), outer/inner are split by the local stack
        over the square, and every un-named face stays (see
        _petal_walls for the checks).  Either way:
        - outer wall faces: split by the kite creases and hinge A-B
          into side pieces open-left-A / open-right-B, which land on
          T-M-A / T-M-B; central pieces land on T-A-B; the closed-side
          pieces A-closed-B stay.
        - inner wall faces: the left/right corner pieces
          left-A-open / right-B-open reflect across creases A-open /
          B-open onto M-A-open / M-B-open (their corner lands on M,
          sharing the moved edge M-A / M-B with the outer wall);
          the rest stays, so the diagonal hinge to the back flap
          never moves.
        - back flap / staying faces stay.
        Every piece map is checked rigid, total area conserved, and
        every orig-shared edge must land on the same folded segment
        (or bend about one endpoint); otherwise the fold raises.
        """
        C, O, L, R = (tuple(map(float, p)) for p in (closed, open_pt, left, right))
        s = math.dist(O, L)
        if s <= 0:
            raise ValueError("petal_fold: degenerate square base")
        for p, q, d in [(O, R, s), (L, C, s), (R, C, s), (O, C, s * math.sqrt(2))]:
            if abs(math.dist(p, q) - d) > 1e-6:
                raise ValueError("petal_fold: points do not form a square base")
        frac = math.sqrt(2) - 1
        A = (L[0] + (C[0] - L[0]) * frac, L[1] + (C[1] - L[1]) * frac)
        B = (R[0] + (C[0] - R[0]) * frac, R[1] + (C[1] - R[1]) * frac)
        M = (O[0] + (C[0] - O[0]) / math.sqrt(2),
             O[1] + (C[1] - O[1]) / math.sqrt(2))
        T = (O[0] + (C[0] - O[0]) * math.sqrt(2),
             O[1] + (C[1] - O[1]) * math.sqrt(2))
        if layers is None:
            quarter = self.area / 4
            rest, outer = _top_group(self.faces, quarter, "petal_fold")
            stay, inner = _top_group(rest, quarter, "petal_fold")
            if not stay:
                raise ValueError("petal_fold: need a square base (front and back flaps)")
            for face in outer + inner:
                if not _clip_poly(face.folded, [O, L, C, R]):
                    raise ValueError("petal_fold: wall face outside the square base")
        else:
            stay, inner, outer = self._petal_walls(
                layers, [O, L, C, R], s)

        regions = [([O, L, A], [T, M, A]), ([O, R, B], [T, M, B]),
                   ([O, A, B], [T, A, B]), ([A, C, B], [A, C, B])]
        outer_by_region = {0: [], 1: [], 2: [], 3: []}
        for face in outer:
            for ri, (src, dst) in enumerate(regions):
                pc = _piece(face, src, dst)
                if pc:
                    outer_by_region[ri].append(pc)
        # inner wall: assign each face to the left or right half by
        # which side corner it contains, else by centroid side
        axis = (C[0] - O[0], C[1] - O[1])
        def is_left(face):
            has_l = any(math.dist(p, L) < 1e-6 for p in face.folded)
            has_r = any(math.dist(p, R) < 1e-6 for p in face.folded)
            if has_l != has_r:
                return has_l
            cen = (sum(p[0] for p in face.folded) / len(face.folded),
                   sum(p[1] for p in face.folded) / len(face.folded))
            return ((cen[0] - O[0]) * axis[1] - (cen[1] - O[1]) * axis[0]) * \
                   ((L[0] - O[0]) * axis[1] - (L[1] - O[1]) * axis[0]) > 0
        inner_rest, inner_moved = [], []
        inner_moved_by_side = {True: [], False: []}
        for face in inner:
            left_side = is_left(face)
            if left_side:
                src_piece, dst_piece, rest_region = [L, A, O], [M, A, O], [O, C, A]
            else:
                src_piece, dst_piece, rest_region = [R, B, O], [M, B, O], [O, C, B]
            moved = _piece(face, src_piece, dst_piece)
            stayed = _piece(face, rest_region, rest_region)
            if moved:
                inner_moved_by_side[left_side].append(moved)
            if stayed:
                inner_rest.append(stayed)
        # Inner moved pieces reflect across the kite creases:
        # each side bundle flips over, reversing its internal
        # stack order.  Without this the quarter vertices land
        # in the impossible interleaved stack (M2/V2).
        inner_moved = (inner_moved_by_side[True][::-1]
                       + inner_moved_by_side[False][::-1])
        if not inner_moved:
            raise ValueError("petal_fold: inner wall does not split as expected")
        faces = (list(stay) + inner_rest + outer_by_region[3] + inner_moved
                 + outer_by_region[2] + outer_by_region[0] + outer_by_region[1])
        _check_state(faces, math.sqrt(self.area), "petal_fold")
        return self._spawn(faces)

    def squash_to(self, src_tri, dst_tri):
        """DEPRECATED: map top layer triangle src_tri onto dst_tri.

        Kept only so old programs fail loudly: the affine map must be a
        rigid motion.  The crane's old squash_to calls stretched faces
        (target diagonal longer than the sheet) and are now rejected.
        Use collapse_pocket for a real pocket squash."""
        # pick topmost face whose folded polygon matches src_tri
        def matches(face):
            pts = face.folded
            return len(pts) == 3 and all(
                any(abs(p[0]-q[0])<1e-6 and abs(p[1]-q[1])<1e-6 for q in pts)
                for p in src_tri)
        cand = [i for i, f in enumerate(self.faces) if matches(f)]
        if not cand: raise ValueError("squash_to: no face matches source triangle")
        i = max(cand)
        # affine map src_tri -> dst_tri
        (x1,y1),(x2,y2),(x3,y3) = src_tri
        (u1,v1),(u2,v2),(u3,v3) = dst_tri
        den = (x2-x1)*(y3-y1)-(x3-x1)*(y2-y1)
        a = ((u2-u1)*(y3-y1)-(u3-u1)*(y2-y1))/den
        b = ((u3-u1)*(x2-x1)-(u2-u1)*(x3-x1))/den
        c = ((v2-v1)*(y3-y1)-(v3-v1)*(y2-y1))/den
        d = ((v3-v1)*(x2-x1)-(v2-v1)*(x3-x1))/den
        e = u1-a*x1-b*y1; f = v1-c*x1-d*y1
        if (abs(a*a+c*c-1) > 1e-9 or abs(b*b+d*d-1) > 1e-9
                or abs(a*b+c*d) > 1e-9 or abs(abs(a*d-b*c)-1) > 1e-9):
            raise ValueError(
                "squash_to: target triangle is not congruent to the source "
                "(affine map would stretch paper); use collapse_pocket")
        faces = list(self.faces); face = faces.pop(i)
        faces.append(Face(face.orig, compose((a,b,c,d,e,f), face.mat)))
        return self._spawn(faces)

    def fold_p2p(self, src, dst, kind="VALLEY", layers="ALL", place="AUTO", allow_bend=False):
        mid = ((src[0]+dst[0])/2, (src[1]+dst[1])/2)
        d = (dst[0]-src[0], dst[1]-src[1])
        a = (mid[0]-d[1], mid[1]+d[0]); b = (mid[0]+d[1], mid[1]-d[0])
        return self.fold_line(a, b, side_of(src,a,b) > 0, kind, layers, place, allow_bend)

    def reverse_point(self, src, dst, skip=0, take=8):
        """Inside-reverse the point at src up to dst: only the middle
        layers that actually form the neck/tail points move; they are
        split by the crease (perpendicular bisector of src->dst),
        reflected, and tucked inside the stack. Other layers sharing
        the point (wings) stay put."""
        cand = [i for i, f in enumerate(self.faces)
                if any(math.dist(p, src) < 1e-6 for p in f.folded)]
        if len(cand) <= skip:
            raise ValueError("reverse_point: no point layers at src")
        sel = set(cand[skip:skip+take])
        mid = ((src[0]+dst[0])/2, (src[1]+dst[1])/2)
        d = (dst[0]-src[0], dst[1]-src[1])
        a = (mid[0]-d[1], mid[1]+d[0]); b = (mid[0]+d[1], mid[1]-d[0])
        refl = reflect_mat(a, b)
        stay, moved = [], []
        for i, face in enumerate(self.faces):
            if i not in sel:
                stay.append(face); continue
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part: continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded)/len(part),
                       sum(p[1] for p in nf.folded)/len(part))
                if (side_of(cen, a, b) > 0) == (side_of(src, a, b) > 0):
                    moved.append(Face(part, compose(refl, face.mat)))
                else:
                    stay.append(nf)
        if not moved:
            raise ValueError("reverse_point: nothing moved")
        # tuck inside: middle of the stack; the crease is a
        # viewer valley on each point face (sheet kind per face)
        k = len(stay)//2
        return self._spawn(stay[:k] + moved[::-1] + stay[k:],
                           creases=self._creases_with(sel, a, b,
                                                      "VALLEY"))

    def _front_back_groups(self, wide, what):
        """Split wide faces into front/back groups by local stack.

        A wide face is FRONT if, at every point of its polygon,
        it lies in the upper half of the local stack of wide
        faces covering that point, and BACK if it always lies in
        the lower half.  The polygon is subdivided by every other
        wide face (arrangement cells, on which the covering set
        is constant), and the relations must decide the face
        against every other wide face covering each cell: list
        order is never consulted.  A face that is upper-half in
        one region and lower-half in another (woven across the
        interface), or a cell whose wide stack is odd (the
        interface would run through a middle layer), has no
        front/back group and raises instead of being assigned by
        list position.  When the split exists it is a partition
        and each group has exactly half the wide area: integrate
        the covering count over the plane -- at each point half
        the covering wide faces are front."""
        wide_set = set(wide)
        groups = {"FRONT": set(), "BACK": set()}
        for i in wide:
            cells = [self.faces[i].folded]
            for j in wide:
                if j == i:
                    continue
                poly = self.faces[j].folded
                if not _bbox_overlap(_bbox(self.faces[i].folded),
                                     _bbox(poly)):
                    continue
                split = []
                for cell in cells:
                    if not _bbox_overlap(_bbox(cell), _bbox(poly)):
                        split.append(cell)
                        continue
                    inside = _intersection(cell, poly)
                    if not inside:
                        split.append(cell)
                        continue
                    outside = _subtract_convex(cell, poly)
                    if not outside:
                        split.append(cell)
                        continue
                    split.append(inside)
                    split.extend(outside)
                cells = split
                if len(cells) > 4096:
                    raise ValueError(
                        f"{what}: front/back arrangement too "
                        "complex; cannot identify the groups")
            kinds = set()
            for cell in cells:
                if _poly_area(cell) <= 1e-9:
                    continue
                cen = _centroid(cell)
                stack = [k for k in self.stack_at(cen)
                         if k in wide_set]
                if i not in stack:
                    continue
                if len(stack) % 2:
                    raise ValueError(
                        f"{what}: odd local stack of {len(stack)} "
                        f"wide faces at {cen}; the front/back "
                        "interface would run through a middle layer")
                for j in stack:
                    if j != i and self.above_at(i, j, cen) is None:
                        raise ValueError(
                            f"{what}: layer relations do not decide "
                            f"faces {i} and {j} at {cen}; cannot "
                            "identify front/back groups from the "
                            "partial order")
                kinds.add("FRONT" if stack.index(i) >= len(stack) // 2
                          else "BACK")
            if len(kinds) != 1:
                raise ValueError(
                    f"{what}: face {i} is in the upper half of its "
                    "local stack in one region and the lower half "
                    "in another (woven across the front/back "
                    "interface); it has no front/back group")
            groups[kinds.pop()].add(i)
        front_area = sum(area(self.faces[i].folded)
                         for i in groups["FRONT"])
        back_area = sum(area(self.faces[i].folded)
                        for i in groups["BACK"])
        if abs(front_area - back_area) > 1e-6:
            raise ValueError(
                f"{what}: front/back groups have unequal area "
                f"({front_area} vs {back_area}); not a bird-base "
                "front/back split")
        return groups

    def narrow_lower_point(self, left, right, bottom, axis, which="FRONT"):
        """Fold the lower edges of a bird base to the centre line
        (crane reference step 12).  The central part of the upper
        thick triangle stays wide, but the flap is NOT only the
        lower split half: each crease (the angle bisector at the
        bottom point) runs past the left-right line and ends on
        the upper edge, so the lower corner of the upper triangle
        on each side -- including the small triangles just above
        the left-right line -- folds in together with the lower
        point.  Leaving those pieces behind would tear/bend the
        hinges joining them to the lower faces.

        Face-graph rewrite: a flap group is every face containing
        a side corner (lower-point faces, the small triangles above
        the left-right line, and the upper-triangle halves alike;
        each such face contains exactly one side corner).  Each
        selected face is split by its side's crease line (bottom ->
        crease top on the upper edge) and the side-corner piece is
        reflected rigidly onto the centre line; the rest stays.
        which selects the layer group by local stack, not by
        list position: "FRONT" folds the wide faces that lie in
        the upper half of the local wide-face stack everywhere on
        their polygon (first side; see _front_back_groups),
        "BACK" the lower-half faces, and "ALL" every remaining
        wide side-corner face (the back half, after turning over;
        the already-folded front pieces no longer contain a side
        corner, so they are not selected again).  The old
        "TOP_HALF" (upper half of the face list) is abolished:
        list position is representation, not paper.
        Moved pieces land on top (valley fold).  Area conservation
        and hinge coincidence/bending are checked; a torn hinge
        raises instead of producing a plausible outline."""
        L, R, B = (tuple(map(float, p)) for p in (left, right, bottom))
        dst, crease_l, crease_r = narrow_lower_geometry(L, R, B, axis)
        wide = [i for i, f in enumerate(self.faces)
                if any(math.dist(p, L) < 1e-6 or math.dist(p, R) < 1e-6
                        for p in f.folded)]
        if not wide:
            raise ValueError("narrow_lower: no wide side-corner faces "
                             "(already narrowed, or not a bird base)")
        if which in ("FRONT", "BACK"):
            sel = self._front_back_groups(wide, "narrow_lower")[which]
        elif which == "ALL":
            sel = set(wide)
        elif which in ("TOP_HALF", "BOTTOM_HALF"):
            raise ValueError(
                f"narrow_lower: which={which!r} is abolished "
                "(global list half); use FRONT or BACK, defined "
                "by the local stack at each point")
        else:
            raise ValueError(f"narrow_lower: bad which={which!r} "
                             "(use FRONT, BACK or ALL)")
        for i in sel:
            has_l = any(math.dist(p, L) < 1e-6 for p in self.faces[i].folded)
            has_r = any(math.dist(p, R) < 1e-6 for p in self.faces[i].folded)
            if has_l == has_r:
                raise ValueError("narrow_lower: flap face must contain "
                                 "exactly one side corner")
        stay, moved = [], []
        for i, face in enumerate(self.faces):
            if i not in sel:
                stay.append(face)
                continue
            src = L if any(math.dist(p, L) < 1e-6 for p in face.folded) else R
            mid = ((src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2)
            d = (dst[0] - src[0], dst[1] - src[1])
            a = (mid[0] - d[1], mid[1] + d[0])
            b = (mid[0] + d[1], mid[1] - d[0])
            refl = reflect_mat(a, b)
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part:
                    continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded) / len(part),
                       sum(p[1] for p in nf.folded) / len(part))
                if (side_of(cen, a, b) > 0) == (side_of(src, a, b) > 0):
                    moved.append(Face(part, compose(refl, face.mat)))
                else:
                    stay.append(nf)
        if not moved:
            raise ValueError("narrow_lower: nothing moved")
        faces = stay + moved[::-1]
        total = sum(area(f.folded) for f in faces)
        if abs(total - self.area) > 1e-6:
            raise ValueError(f"narrow_lower: face area {total} != sheet area")
        for i in range(len(faces)):
            for j in range(i + 1, len(faces)):
                edge = shared_edge(faces[i], faces[j])
                if edge is None:
                    continue
                p = [apply(faces[i].mat, edge[0]), apply(faces[i].mat, edge[1])]
                q = [apply(faces[j].mat, edge[0]), apply(faces[j].mat, edge[1])]
                dist = min(max(math.dist(p[0], q[0]), math.dist(p[1], q[1])),
                           max(math.dist(p[0], q[1]), math.dist(p[1], q[0])))
                # bent hinge: pocket opening rotates a shared edge
                # about one fixed endpoint, length preserved
                bent = (min(math.dist(p[0], q[0]), math.dist(p[0], q[1]),
                            math.dist(p[1], q[0]), math.dist(p[1], q[1])) < 1e-6
                        and abs(math.dist(*p) - math.dist(*q)) < 1e-6)
                if dist > 1e-6 and not bent:
                    raise ValueError(
                        f"narrow_lower: hinge between faces {i} and {j} "
                        f"would tear (shared edge lands {dist:.3f} apart)")
        # record both creases: viewer valley folds to the centre
        # line (sheet kind per face, so the back side after
        # turn_over records the opposite sheet kind)
        sel_l = {i for i in sel if any(
            math.dist(p, L) < 1e-6 for p in self.faces[i].folded)}
        sel_r = sel - sel_l
        creases = self._creases_with(sel_l, B, crease_l, "VALLEY")
        creases = self._creases_with(sel_r, B, crease_r, "VALLEY",
                                     base=creases)
        return self._spawn(faces, creases=creases)

    def point_groups(self, src):
        """Faces forming each distinct point whose tip is at src,
        grouped by point identity: the original-sheet vertex that
        lands on src.  Two split points can share one folded tip
        (crane neck and tail); each group is ONE physical point and
        must move as a whole.  Grouping by folded centroid instead
        would tear each point in half, sending its left half one
        way and its right half the other."""
        groups = {}
        for i, face in enumerate(self.faces):
            for ov, fv in zip(face.orig, face.folded):
                if math.dist(fv, src) < 1e-6:
                    key = (round(ov[0], 6), round(ov[1], 6))
                    groups.setdefault(key, []).append(i)
                    break
        return groups

    def point_crease_segment(self, src, dst):
        """Crease segment for reversing the point(s) at src to dst:
        the perpendicular bisector of src->dst clipped to the faces
        that form the point, so the drawn dashed crease lies across
        the base of the point only -- not extended across the body
        faces the line happens to pass through."""
        mid = ((src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2)
        d = (dst[0] - src[0], dst[1] - src[1])
        n = math.hypot(*d) or 1.0
        u = (-d[1] / n, d[0] / n)          # crease direction
        ts = []
        cand = [i for g in self.point_groups(src).values() for i in g]
        for i in cand:
            poly = self.faces[i].folded
            hits = []
            for j in range(len(poly)):
                a, b = poly[j], poly[(j + 1) % len(poly)]
                # signed distance of a and b from the crease line
                da = (a[0] - mid[0]) * d[0] + (a[1] - mid[1]) * d[1]
                db = (b[0] - mid[0]) * d[0] + (b[1] - mid[1]) * d[1]
                if abs(da) < 1e-9:
                    hits.append((a[0] - mid[0]) * u[0] + (a[1] - mid[1]) * u[1])
                if da * db < 0:
                    t = da / (da - db)
                    px, py = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
                    hits.append((px - mid[0]) * u[0] + (py - mid[1]) * u[1])
            if hits:
                ts.append((min(hits), max(hits)))
        if not ts:
            raise ValueError("point_crease_segment: crease misses the point")
        lo, hi = min(t[0] for t in ts), max(t[1] for t in ts)
        return ((mid[0] + lo * u[0], mid[1] + lo * u[1]),
                (mid[0] + hi * u[0], mid[1] + hi * u[1]))

    def reverse_points(self, src, dsts, place="INSIDE"):
        """Inside-reverse the split points sharing the tip at src
        (crane neck and tail, reference step 13).

        Each distinct point (grouped by original-sheet identity,
        see point_groups) is split by its own crease -- the
        perpendicular bisector of src->dst -- and the tip piece is
        reflected rigidly to its destination.  dsts are assigned to
        points in sorted original-vertex order.  For the crease to
        sit at the BASE of the point, dst must lie on the circle
        around the base hinge with radius |src - hinge|; a dst
        inside that circle puts the crease below the base and
        leaves a dangling stump under the body.

        Layer order: in the list view the staying base pieces go
        behind the unmoved body faces and the moved neck/tail
        pieces into the middle of the unmoved stack, but the
        relations are what matter (SPEC section 19): stump and
        body faces do not move, so their local relations are
        preserved exactly, and the moved pieces are inserted into
        the local stack at their landing place -- between the
        front and back wing layers there, as an inside reverse
        requires.  The crease is recorded per point face (viewer
        valley for INSIDE, mountain for OUTSIDE; sheet kind per
        face).  No face
        is stretched; area conservation and hinge coincidence /
        bending are checked and a torn hinge raises."""
        groups = self.point_groups(src)
        if not groups:
            raise ValueError("reverse_points: no point layers at src")
        assign = {}
        if len(groups) == len(dsts):
            for key, dst in zip(sorted(groups), dsts):
                for i in groups[key]:
                    assign[i] = dst
        elif len(dsts) == 2:
            # Finer face subdivision (e.g. kohaku eighth-sheet faces,
            # or a squash split in folded space) can split one
            # physical point across several original-sheet vertices,
            # so corner identity alone over-counts the points.  The
            # two split points are the front and back halves of the
            # stack at src; assign whole faces by stack half.  The
            # hinge check below still rejects a wrong assignment.
            cand = sorted(i for g in groups.values() for i in g)
            if len(cand) % 2:
                raise ValueError(
                    "reverse_points: odd number of point layers at src, "
                    "cannot split front/back points")
            half = len(cand) // 2
            for i in cand[:half]:
                assign[i] = dsts[0]
            for i in cand[half:]:
                assign[i] = dsts[1]
        else:
            raise ValueError(
                f"reverse_points: {len(groups)} distinct point(s) at src "
                f"but {len(dsts)} destination(s) given")
        # Staying faces (body + stump) keep their original list
        # order, interleaved.  Demoting every stump face below
        # the body (the old stump + body[:k] + moved + body[k:])
        # made the insertion depth t = S + B/2 instead of the
        # centre (S+B)/2 -- the bundle landed S/2 layers too
        # high, between pocket walls it should not be between
        # (crane 32 / kohaku 128 pocket hinge crossings).
        stay, moved = [], []
        for i, face in enumerate(self.faces):
            if i not in assign:
                stay.append(face); continue
            dst = assign[i]
            mid = ((src[0]+dst[0])/2, (src[1]+dst[1])/2)
            d = (dst[0]-src[0], dst[1]-src[1])
            a = (mid[0]-d[1], mid[1]+d[0]); b = (mid[0]+d[1], mid[1]-d[0])
            refl = reflect_mat(a, b)
            inv = invert(face.mat)
            la, lb = apply(inv, a), apply(inv, b)
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part: continue
                nf = Face(part, face.mat)
                c2 = (sum(p[0] for p in nf.folded)/len(part),
                      sum(p[1] for p in nf.folded)/len(part))
                if (side_of(c2, a, b) > 0) == (side_of(src, a, b) > 0):
                    moved.append(Face(part, compose(refl, face.mat)))
                else:
                    stay.append(nf)
        if not moved:
            raise ValueError("reverse_points: nothing moved")
        if place == "INSIDE":
            k = len(stay)//2
            faces = stay[:k] + moved[::-1] + stay[k:]
        elif place == "OUTSIDE":
            # Outside reverse: the point wraps around the outside
            # of the stack and lands on top of it (front).  Same
            # crease/reflection, opposite layer semantics -- the
            # two must not be conflated.
            faces = stay + moved[::-1]
        elif place == "OUTSIDE_BACK":
            faces = moved + stay
        else:
            raise ValueError(f"reverse_points: bad place {place!r}")
        total = sum(area(f.folded) for f in faces)
        if abs(total - self.area) > 1e-6:
            raise ValueError(f"reverse_points: face area {total} != sheet area")
        for i in range(len(faces)):
            for j in range(i + 1, len(faces)):
                edge = shared_edge(faces[i], faces[j])
                if edge is None:
                    continue
                p = [apply(faces[i].mat, edge[0]), apply(faces[i].mat, edge[1])]
                q = [apply(faces[j].mat, edge[0]), apply(faces[j].mat, edge[1])]
                dist = min(max(math.dist(p[0], q[0]), math.dist(p[1], q[1])),
                           max(math.dist(p[0], q[1]), math.dist(p[1], q[0])))
                bent = (min(math.dist(p[0], q[0]), math.dist(p[0], q[1]),
                            math.dist(p[1], q[0]), math.dist(p[1], q[1])) < 1e-6
                        and abs(math.dist(*p) - math.dist(*q)) < 1e-6)
                if dist > 1e-6 and not bent:
                    raise ValueError(
                        f"reverse_points: hinge between faces {i} and {j} "
                        f"would tear (shared edge lands {dist:.3f} apart)")
        kind = "VALLEY" if place == "INSIDE" else "MOUNTAIN"
        creases = self.creases
        for dst in dict.fromkeys(assign.values()):
            sel = {i for i, d in assign.items() if d == dst}
            mid = ((src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2)
            d = (dst[0] - src[0], dst[1] - src[1])
            a = (mid[0] - d[1], mid[1] + d[0])
            b = (mid[0] + d[1], mid[1] - d[0])
            creases = self._creases_with(sel, a, b, kind,
                                         base=creases)
        return self._spawn(faces, creases=creases)

    def _sink_walls(self, staying, sunk, tip, dst, A, B, tip_orig):
        """Identify the front/back pocket walls for a closed sink
        from layer relations and hinge connections, not from area.

        staying / sunk are (ancestor face index, piece) lists in
        pre-sink order (sunk pieces carry their pre-reflection
        polygon).  The sunk bundle must lie above every back-wall
        piece and below every front-wall piece wherever it lands
        (the landing triangle A-B-dst).  That condition, plus the
        physical identity of the walls, is a constraint system
        over FRONT/BACK per staying piece:

        - Order: if staying piece X is above Y over a positive
          area (pre-sink relations, clipped to the pieces), Y
          front implies X front and X back implies Y back -- no
          back piece may lie above a front piece, or the bundle
          could not pass between them there.  Relations must
          decide every staying pair overlapping the landing
          triangle; an undecided pair there means the partial
          order does not determine where the bundle goes.
        - Mouth hinges: a folded hinge on the tip->dst line
          between staying pieces that overlap on the same side of
          it, are adjacent in the local stack over the landing
          triangle, show FRONT side over BACK side (a viewer
          mountain, invariant under turn_over), and whose shared
          sheet edge lies on a line through a tip vertex, is the
          pocket mouth: its upper piece is front wall, its lower
          piece back wall.  (The tip-line condition is what
          distinguishes the mouth from an unrelated folded flap
          elsewhere; a line, not an endpoint, because marking
          the sink crease subdivides the mouth hinge and the
          staying subsegment no longer ends at the tip vertex.)
        - Flat hinges: staying pieces sharing a folded hinge and
          lying on opposite sides of it are coplanar parts of one
          wall sheet, so they take the same wall.  This carries
          the identification from the landing triangle out to the
          rest of each wall through precrease subdivisions.
        - Exterior: a staying piece that is topmost somewhere
          over the landing triangle is front wall there; bottom-
          most somewhere, back wall.  A piece that is both would
          leave the bundle exposed on one side and is rejected.

        The implications and seeds must determine every piece
        uniquely (reachability in the implication graph: a value
        is impossible if it forces both values of some piece or
        the opposite of a seed).  If a piece is free, the walls
        are not identified by the paper's relations and hinges
        and the sink is rejected rather than guessed -- area
        equality was only ever a proxy for this identification,
        and it fails exactly when the walls are unequal (a flap
        of back-wall material folded over the front exterior
        before sinking).  Both walls must cover the landing
        triangle, and the sunk bundle must not be woven against
        its own stack order over the cap."""
        landing = [A, B, dst]
        # relations between staying pieces, clipped to the pieces
        rels = []
        for ai, (anc_i, fi) in enumerate(staying):
            for bi, (anc_j, fj) in enumerate(staying):
                if ai == bi:
                    continue
                overlap = _intersection(fi.folded, fj.folded)
                if not overlap:
                    continue
                for r in self.layer_relations:
                    if r.above == anc_i and r.below == anc_j:
                        reg = _intersection(r.region, overlap)
                        if reg and _poly_area(reg) > 1e-7:
                            rels.append((ai, bi, reg))
        # relations must decide staying pairs over the landing
        for ai in range(len(staying)):
            for bi in range(ai + 1, len(staying)):
                overlap = _intersection(staying[ai][1].folded,
                                        staying[bi][1].folded)
                if not overlap:
                    continue
                overlap = _intersection(overlap, landing)
                if not overlap or _poly_area(overlap) <= 1e-7:
                    continue
                pieces = [overlap]
                for x, y, reg in rels:
                    if {x, y} == {ai, bi}:
                        pieces = [q for piece in pieces
                                  for q in _subtract_convex(piece, reg)]
                if sum(_poly_area(q) for q in pieces) > 1e-6:
                    raise ValueError(
                        "sink_closed: layer relations do not decide "
                        f"staying pieces of faces {staying[ai][0]} "
                        f"and {staying[bi][0]} over the landing "
                        "triangle; where the sunk bundle passes "
                        "between the walls is not determined")
        # the sunk bundle must keep its stack order over the cap
        for pi in range(len(sunk)):
            for pj in range(pi + 1, len(sunk)):
                anc_i, cap_i = sunk[pi]
                anc_j, cap_j = sunk[pj]
                overlap = _intersection(cap_i, cap_j)
                if not overlap or _poly_area(overlap) <= 1e-7:
                    continue
                for r in self.layer_relations:
                    if r.above == anc_i and r.below == anc_j:
                        reg = _intersection(r.region, overlap)
                        if reg and _poly_area(reg) > 1e-7:
                            raise ValueError(
                                "sink_closed: sunk bundle is woven "
                                f"against its stack order (face "
                                f"{anc_i} is above face {anc_j} over "
                                "part of the cap but below it in the "
                                "bundle); a closed sink keeps the "
                                "bundle overlapped as it was")
        implications = set()
        seeds = {}

        def imply(a, b):
            implications.add((a, b))

        def seed(idx, value):
            seeds.setdefault(idx, set()).add(value)

        for x, y, _reg in rels:
            imply((y, 1), (x, 1))
            imply((x, 0), (y, 0))
        # hinges between staying pieces
        for ai in range(len(staying)):
            for bi in range(ai + 1, len(staying)):
                fi, fj = staying[ai][1], staying[bi][1]
                seg = shared_edge(fi, fj)
                if not seg:
                    continue
                p = [apply(fi.mat, seg[0]), apply(fi.mat, seg[1])]
                q = [apply(fj.mat, seg[0]), apply(fj.mat, seg[1])]
                gap = min(max(math.dist(p[0], q[0]),
                              math.dist(p[1], q[1])),
                          max(math.dist(p[0], q[1]),
                              math.dist(p[1], q[0])))
                if gap > 1e-6:
                    continue
                ci = _centroid(fi.folded)
                cj = _centroid(fj.folded)
                si = side_of(ci, p[0], p[1])
                sj = side_of(cj, p[0], p[1])
                if si * sj < 0:
                    # flat hinge: one wall sheet
                    imply((ai, 1), (bi, 1))
                    imply((bi, 1), (ai, 1))
                    imply((ai, 0), (bi, 0))
                    imply((bi, 0), (ai, 0))
                    continue
                if si * sj <= 0:
                    continue
                # mouth hinge: on the tip->dst line, shared sheet
                # edge ending at a tip vertex, FRONT over BACK,
                # adjacent in the local stack over the landing
                d = (dst[0] - tip[0], dst[1] - tip[1])
                n = math.hypot(*d)

                def on_line(pt):
                    return abs((pt[0] - tip[0]) * d[1]
                               - (pt[1] - tip[1]) * d[0]) / n < 1e-6

                if not (on_line(p[0]) and on_line(p[1])):
                    continue
                edge = (seg[1][0] - seg[0][0],
                        seg[1][1] - seg[0][1])
                edge_len = math.hypot(*edge)
                if not edge_len or not any(
                        abs((t[0] - seg[0][0]) * edge[1]
                            - (t[1] - seg[0][1]) * edge[0])
                        / edge_len < 1e-6 for t in tip_orig):
                    continue
                overlap = _intersection(fi.folded, fj.folded)
                if not overlap:
                    continue
                overlap = _intersection(overlap, landing)
                if not overlap or _poly_area(overlap) <= 1e-7:
                    continue
                above = None
                for x, y, reg in rels:
                    if {x, y} == {ai, bi} and _intersection(reg, overlap):
                        above = x
                if above is None:
                    continue
                below = bi if above == ai else ai
                if not (staying[above][1].side == "FRONT"
                        and staying[below][1].side == "BACK"):
                    continue
                # adjacent somewhere over the landing triangle:
                # subdivide the overlap by every other staying
                # piece and test cell centroids
                cells = [overlap]
                for k, (_anc, fk) in enumerate(staying):
                    if k in (ai, bi):
                        continue
                    split = []
                    for cell in cells:
                        inside = _intersection(cell, fk.folded)
                        if not inside:
                            split.append(cell)
                            continue
                        outside = _subtract_convex(cell, fk.folded)
                        if not outside:
                            split.append(cell)
                            continue
                        split.append(inside)
                        split.extend(outside)
                    cells = split
                    if len(cells) > 4096:
                        break
                adjacent = False
                for cell in cells:
                    if _poly_area(cell) <= 1e-9:
                        continue
                    cen = _centroid(cell)
                    stack = self.stack_at(cen)
                    covering = [k for k, (anc, fk) in enumerate(staying)
                                if _point_in_poly(cen, fk.folded)]
                    covering.sort(
                        key=lambda k: stack.index(staying[k][0])
                        if staying[k][0] in stack else len(stack))
                    if ai in covering and bi in covering and \
                            abs(covering.index(ai)
                                - covering.index(bi)) == 1:
                        adjacent = True
                        break
                if adjacent:
                    seed(above, 1)
                    seed(below, 0)
        # exterior seeds over the landing triangle
        for ai, (_anc, fi) in enumerate(staying):
            inside = _intersection(fi.folded, landing)
            if not inside or _poly_area(inside) <= 1e-7:
                continue
            for value, others in (
                    (1, [(x, reg) for x, y, reg in rels if y == ai]),
                    (0, [(y, reg) for x, y, reg in rels if x == ai])):
                pieces = [inside]
                for _other, reg in others:
                    pieces = [q for piece in pieces
                              for q in _subtract_convex(piece, reg)]
                if sum(_poly_area(q) for q in pieces) > 1e-6:
                    seed(ai, value)
        for idx, values in seeds.items():
            if len(values) > 1:
                raise ValueError(
                    "sink_closed: staying piece of face "
                    f"{staying[idx][0]} is both topmost and "
                    "bottommost over the landing triangle; the "
                    "sunk bundle would be exposed on one side, "
                    "so there are no two walls to sink between")
        # exact uniqueness by implication reachability
        adjacency = {}
        for a, b in implications:
            adjacency.setdefault(a, set()).add(b)
        reach = {}
        for i in range(len(staying)):
            for v in (0, 1):
                seen, stack = set(), [(i, v)]
                while stack:
                    cur = stack.pop()
                    if cur in seen:
                        continue
                    seen.add(cur)
                    stack.extend(adjacency.get(cur, set()) - seen)
                reach[(i, v)] = seen
        assignment = {}
        for i in range(len(staying)):
            possible = []
            for v in (0, 1):
                forced = reach[(i, v)]
                if any((j, 0) in forced and (j, 1) in forced
                       for j in range(len(staying))):
                    continue
                if any((j, 1 - sv) in forced
                       for j, values in seeds.items()
                       for sv in values):
                    continue
                possible.append(v)
            if len(possible) != 1:
                raise ValueError(
                    "sink_closed: pocket walls cannot be identified "
                    f"uniquely from layer relations and hinges "
                    f"(staying piece of face {staying[i][0]} could "
                    f"be {'either wall' if possible else 'neither wall'}); "
                    "refusing to guess the wall split")
            assignment[i] = possible[0]
        back = [i for i, v in assignment.items() if v == 0]
        front = [i for i, v in assignment.items() if v == 1]
        if not back or not front:
            raise ValueError(
                "sink_closed: staying pieces form only one wall; "
                "there is no pocket to sink into")
        for label, group in (("back", back), ("front", front)):
            covered = _union_area(
                [_intersection(staying[i][1].folded, landing)
                 for i in group
                 if _intersection(staying[i][1].folded, landing)])
            if abs(covered - _poly_area(landing)) > 1e-6:
                raise ValueError(
                    f"sink_closed: {label} wall does not cover the "
                    "landing triangle; the sunk tip would not be "
                    "hidden between the walls")
        return back, front

    def sink_closed(self, tip, dst):
        """Closed sink: push a closed point inside the model without
        opening the layers, so they stay overlapped and locked.

        Reference form (preliminary-base sink, the textbook closed
        sink): the closed corner of the square base -- the sheet
        centre, where every face meets -- is pushed inside to the
        open corner along the crease joining the two side points.
        The crease is marked first (fold the corner down, unfold),
        then the corner is pushed in without opening it; the layers
        remain overlapped and cannot be reopened, unlike the open
        sink, where the layers are spread so they do not overlap
        and the point can be reopened.

        Face-graph rewrite, with the conditions that make it
        *closed* checked instead of trusted:

        - tip is a closed point: every original-sheet vertex
          landing at tip is interior to the sheet (preliminary
          base: the centre; a face subdivision may have replaced
          part of the point by another interior vertex, and that
          split point is still closed), the face angles at tip
          sum to 360 degrees, and the tip faces are connected by
          hinges locally around the cap/landing region.  The
          angle sum alone is not enough: two separate pockets
          coincident at one place also sum to 360 degrees but
          would separate when pushed, so local hinge connection
          is required.  (Radiating hinges alone can never connect
          two original vertices -- a shared radiating edge has
          the same sheet endpoint in both faces -- so a split
          point connects through bent hinges and the wall faces
          around the cap.)  An open point (sheet corners meeting,
          e.g. the square base's open corner) or a sheet corner
          is rejected: sinking those is an inside reverse / open
          sink, not a closed sink.
        - dst is an existing vertex on the paper.  The sink crease
          is the perpendicular bisector of tip->dst; its endpoints
          A, B (extreme intersections with the edges incident to
          tip) must both be existing vertices, so the new crease
          connects to the existing edge/crease network at both
          ends and the layers lock.  A shallower sink whose crease
          ends in the middle of the tip edges does not connect:
          that is an open sink and is rejected here.
        - The cap edges tip-A and tip-B lie on the outline, no
          body face (one not containing tip) crosses to the tip
          side of the crease, and the footprint afterwards is
          exactly the footprint before minus the cap triangle
          tip-A-B: the sunk tip disappears inside and the rest of
          the outline neither spreads nor grows.
        - Layer order is the locked one: the staying pieces are
          identified as back and front walls from the layer
          relations and hinge connections (see _sink_walls; the
          walls need not have equal area -- back-wall material
          folded over the front exterior before sinking makes
          the front wall larger), and the sunk pieces go between
          them as one bundle in their original stack order --
          overlapped exactly as before, front sunk piece just
          under the front wall, back sunk piece just over the
          back wall.  (Open sink spreads the layers so they do
          not overlap; that interleaving is a different state and
          is not produced here.)  If the relations and hinges do
          not identify the walls uniquely, the sink is rejected
          rather than guessed.
        - Area, rigidity and hinge coincidence/bending are
          checked (_check_state); the sunk tip must end hidden,
          covered by both walls, and no longer a vertex of the
          outline.  The new crease is recorded (MOUNTAIN: from the
          front the sunk cap folds back under the crease).

        Returns (new_state, info) with the crease endpoints, its
        midpoint (where the push arrow head belongs), the hidden
        dst, the wall areas and the original vertices at the tip.  Anything else raises instead of sinking a
        point that is not closed, along a crease that does not
        connect, or into a shape with a different outline."""
        tip, dst = (tuple(map(float, p)) for p in (tip, dst))
        if math.dist(tip, dst) < 1e-9:
            raise ValueError("sink_closed: tip and dst coincide")
        groups = self.point_groups(tip)
        if not groups:
            raise ValueError(f"sink_closed: no point at {tip}")
        for orig_tip in groups:
            if not (1e-9 < orig_tip[0] < self.width - 1e-9
                    and 1e-9 < orig_tip[1] < self.height - 1e-9):
                raise ValueError(
                    "sink_closed: tip is not a closed point (sheet "
                    f"vertex {orig_tip} landing there is on the "
                    "sheet boundary, not an interior vertex of a "
                    "closed pocket; an open point sinks open / "
                    "inside-reverses, it does not closed-sink)")
        sunk_sel = sorted({i for faces_at in groups.values()
                           for i in faces_at})
        if len(sunk_sel) < 4:
            raise ValueError(
                "sink_closed: tip is not a closed point "
                f"(only {len(sunk_sel)} faces meet there)")
        # closed pocket: face angles at tip sum to a full turn
        total_angle = 0.0
        for i in sunk_sel:
            poly = self.faces[i].folded
            k = min(range(len(poly)),
                    key=lambda j: math.dist(poly[j], tip))
            v1 = poly[k - 1]
            v2 = poly[(k + 1) % len(poly)]
            a1 = math.atan2(v1[1] - tip[1], v1[0] - tip[0])
            a2 = math.atan2(v2[1] - tip[1], v2[0] - tip[0])
            total_angle += abs((a2 - a1 + math.pi) % (2 * math.pi)
                               - math.pi)
        if abs(total_angle - 2 * math.pi) > 1e-6:
            raise ValueError(
                "sink_closed: tip is not a closed point (face "
                f"angles there sum to {math.degrees(total_angle):.1f} "
                "degrees, not 360: the pocket around it is open)")
        vertices = self.vertices()
        if not any(math.dist(v, dst) < 1e-6 for v in vertices):
            raise ValueError(
                f"sink_closed: dst {dst} is not an existing vertex "
                "on the paper; a closed sink lands the tip on an "
                "existing vertex inside the outline (a dst in empty "
                "space would change the outline)")
        # sink crease: perpendicular bisector of tip->dst
        mid = ((tip[0] + dst[0]) / 2, (tip[1] + dst[1]) / 2)
        d = (dst[0] - tip[0], dst[1] - tip[1])
        n = math.hypot(*d)
        u = (-d[1] / n, d[0] / n)          # crease direction
        ca = (mid[0] - u[0], mid[1] - u[1])
        cb = (mid[0] + u[0], mid[1] + u[1])
        # intersections of the crease line with edges incident to tip
        hits = []
        for i in sunk_sel:
            poly = self.faces[i].folded
            k = min(range(len(poly)),
                    key=lambda j: math.dist(poly[j], tip))
            for v in (poly[k - 1], poly[(k + 1) % len(poly)]):
                e = (v[0] - tip[0], v[1] - tip[1])
                # signed distance along tip->dst direction
                s_tip = ((tip[0] - mid[0]) * d[0]
                         + (tip[1] - mid[1]) * d[1]) / n
                s_v = ((v[0] - mid[0]) * d[0]
                       + (v[1] - mid[1]) * d[1]) / n
                if s_tip * s_v > 1e-9:
                    continue
                t = s_tip / (s_tip - s_v) if s_tip != s_v else 0.0
                p = (tip[0] + t * e[0], tip[1] + t * e[1])
                if not any(math.dist(p, q) < 1e-7 for q in hits):
                    hits.append(p)
        if len(hits) < 2:
            raise ValueError("sink_closed: sink crease does not "
                             "cross the point")
        hits.sort(key=lambda p: (p[0] - mid[0]) * u[0]
                  + (p[1] - mid[1]) * u[1])
        A, B = hits[0], hits[-1]
        for label, pt in (("A", A), ("B", B)):
            if not any(math.dist(v, pt) < 1e-6 for v in vertices):
                raise ValueError(
                    "sink_closed: sink crease does not connect to "
                    f"an existing vertex at end {label} {pt} (it ends "
                    "in the middle of an edge); that crease does not "
                    "lock the layers -- it is an open sink, use "
                    "sink(..., \"OPEN\")")
            if math.dist(pt, tip) < 1e-6 or math.dist(pt, dst) < 1e-6:
                raise ValueError(
                    "sink_closed: sink crease endpoint coincides "
                    "with tip or dst")
        # local hinge connection: tip faces must be connected by
        # hinges around the cap/landing region (through wall
        # faces there).  Two coincident but separate pockets sum
        # to 360 degrees at tip yet would separate when pushed.
        cap_tri = [tip, A, B]
        landing_tri = [A, B, dst]

        def touches_region(face):
            for tri in (cap_tri, landing_tri):
                inter = _intersection(face.folded, tri)
                if inter and _poly_area(inter) > 1e-9:
                    return True
                if any(_point_in_poly(v, tri) for v in face.folded):
                    return True
                if any(_point_in_poly(v, face.folded) for v in tri):
                    return True
            return False

        def segment_touches_region(p, q):
            for tri in (cap_tri, landing_tri):
                if _point_in_poly(p, tri) or _point_in_poly(q, tri):
                    return True
                for i in range(3):
                    r, t = tri[i], tri[(i + 1) % 3]
                    d1 = (q[0] - p[0], q[1] - p[1])
                    d2 = (t[0] - r[0], t[1] - r[1])
                    den = d1[0] * d2[1] - d1[1] * d2[0]
                    if abs(den) < 1e-12:
                        continue
                    u = ((r[0] - p[0]) * d2[1]
                         - (r[1] - p[1]) * d2[0]) / den
                    v = ((r[0] - p[0]) * d1[1]
                         - (r[1] - p[1]) * d1[0]) / den
                    if 0.0 <= u <= 1.0 and 0.0 <= v <= 1.0:
                        return True
            return False

        local = [i for i, f in enumerate(self.faces)
                 if i in sunk_sel or touches_region(f)]
        adjacency = {i: set() for i in local}
        for x in range(len(local)):
            for y in range(x + 1, len(local)):
                i, j = local[x], local[y]
                seg = shared_edge(self.faces[i], self.faces[j])
                if not seg:
                    continue
                p = [apply(self.faces[i].mat, seg[0]),
                     apply(self.faces[i].mat, seg[1])]
                q = [apply(self.faces[j].mat, seg[0]),
                     apply(self.faces[j].mat, seg[1])]
                gap = min(max(math.dist(p[0], q[0]),
                              math.dist(p[1], q[1])),
                          max(math.dist(p[0], q[1]),
                              math.dist(p[1], q[0])))
                bent = (min(math.dist(p[0], q[0]),
                            math.dist(p[0], q[1]),
                            math.dist(p[1], q[0]),
                            math.dist(p[1], q[1])) < 1e-6
                        and abs(math.dist(*p) - math.dist(*q)) < 1e-6)
                if gap > 1e-6 and not bent:
                    continue
                if segment_touches_region(p[0], p[1]) or \
                        segment_touches_region(q[0], q[1]):
                    adjacency[i].add(j)
                    adjacency[j].add(i)
        reached, stack = set(), [sunk_sel[0]]
        while stack:
            cur = stack.pop()
            if cur in reached:
                continue
            reached.add(cur)
            stack.extend(adjacency.get(cur, set()) - reached)
        if not set(sunk_sel) <= reached:
            raise ValueError(
                "sink_closed: tip is not a closed point (the faces "
                "there are not connected by hinges around the cap; "
                "coincident separate pockets would separate when "
                "pushed)")
        # cap edges tip-A / tip-B must lie on the outline: a point
        # just outside the cap across each edge is off the paper
        cap_cen = ((tip[0] + A[0] + B[0]) / 3,
                   (tip[1] + A[1] + B[1]) / 3)
        for X in (A, B):
            outside = reflect(cap_cen, tip, X)
            probe = (cap_cen[0] + 1.01 * (outside[0] - cap_cen[0]),
                     cap_cen[1] + 1.01 * (outside[1] - cap_cen[1]))
            if any(self._contains(f.folded, probe)
                   for f in self.faces):
                raise ValueError(
                    "sink_closed: cap edge tip->"
                    f"{X} is not on the outline (paper lies outside "
                    "it); sinking would change the outline")
        # split sunk faces by the crease; body faces must not cross
        refl = reflect_mat(ca, cb)
        tip_positive = side_of(tip, ca, cb) > 0
        staying, sunk = [], []
        for i, face in enumerate(self.faces):
            if i not in sunk_sel:
                for p in face.folded:
                    if (side_of(p, ca, cb) > 1e-7) == tip_positive and \
                            abs(side_of(p, ca, cb)) > 1e-7:
                        raise ValueError(
                            "sink_closed: a body face crosses the "
                            "sink crease to the tip side; sinking "
                            "would cut the body / change the outline")
                staying.append((i, face))
                continue
            inv = invert(face.mat)
            la, lb = apply(inv, ca), apply(inv, cb)
            moved_here = False
            for keep_pos in (True, False):
                part = clip(face.orig, la, lb, keep_pos)
                if not part or area(part) < 1e-9:
                    continue
                nf = Face(part, face.mat)
                cen = (sum(p[0] for p in nf.folded) / len(part),
                       sum(p[1] for p in nf.folded) / len(part))
                if (side_of(cen, ca, cb) > 0) == tip_positive:
                    sunk.append((i, nf.folded,
                                 Face(part, compose(refl, face.mat))))
                    moved_here = True
                else:
                    staying.append((i, nf))
            if not moved_here:
                raise ValueError(
                    "sink_closed: a face at the tip has no cap piece "
                    "on the tip side of the crease")
        if not sunk or not staying:
            raise ValueError("sink_closed: nothing sinks or nothing "
                             "stays to form the pocket walls")
        # locked layer order: sunk bundle, original order, between
        # the back and front walls identified from layer relations
        # and hinges (walls need not have equal area)
        back_idx, front_idx = self._sink_walls(
            staying, [(anc, cap) for anc, cap, _f in sunk],
            tip, dst, A, B, list(groups))
        back_wall = [staying[i][1] for i in back_idx]
        front_wall = [staying[i][1] for i in front_idx]
        faces = back_wall + [f for _anc, _cap, f in sunk] + front_wall
        _check_state(faces, math.sqrt(self.area), "sink_closed")
        # outline: footprint shrinks by exactly the cap, nothing
        # lands outside the old outline, no old vertex but tip is
        # lost, and the tip itself is gone from the outline
        before = _union_area([f.folded for f in self.faces])
        after = _union_area([f.folded for f in faces])
        cap_area = area([tip, A, B])
        if abs((before - after) - cap_area) > 1e-6:
            raise ValueError(
                "sink_closed: outline would change beyond removing "
                f"the sunk cap (footprint {before:.2f} -> "
                f"{after:.2f}, cap area {cap_area:.2f})")
        for f in faces:
            for p in f.folded:
                if not any(self._contains(g.folded, p)
                           for g in self.faces):
                    raise ValueError(
                        "sink_closed: a sunk piece lands outside "
                        "the original outline")
                if math.dist(p, tip) < 1e-6:
                    raise ValueError(
                        "sink_closed: tip is still a vertex after "
                        "sinking")
        for v in vertices:
            if math.dist(v, tip) < 1e-6:
                continue
            if not any(self._contains(f.folded, v) for f in faces):
                raise ValueError(
                    f"sink_closed: outline vertex {v} is lost")
        # sunk tip hidden between the walls
        if not (any(self._contains(f.folded, dst) for f in front_wall)
                and any(self._contains(f.folded, dst)
                        for f in back_wall)):
            raise ValueError(
                "sink_closed: sunk tip is not hidden between the "
                "front and back walls")
        # viewer VALLEY, the marking fold's direction: the cap
        # folds in along the crease as marked, so each segment's
        # sheet assignment matches the precrease record (the
        # diagram still draws the mountain dash-dot across the
        # front, where the cap disappears behind the wall)
        creases = self._creases_with(set(sunk_sel), A, B, "VALLEY")
        info = {"crease_a": A, "crease_b": B,
                "crease_mid": ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2),
                "hidden_dst": dst,
                "back_wall_area": sum(area(f.folded)
                                      for f in back_wall),
                "front_wall_area": sum(area(f.folded)
                                       for f in front_wall),
                "tip_orig_vertices": sorted(groups)}
        return self._spawn(faces, creases=creases), info

    def turn_over(self, rotate_deg=0.0):
        """Flip the model over, optionally rotating it in the plane to
        the working orientation for the next step (one diagram panel).
        Relations invert direction and mirror their regions (a woven
        state stays woven, inside-out); crease history is
        sheet-relative and does not change."""
        flip: Mat = (-1,0,0,1,self.width,0)
        n = len(self.faces)
        state = self._spawn(
            [Face(f.orig, compose(flip, f.mat))
             for f in reversed(self.faces)],
            _rigid=(lambda p: apply(flip, p), True,
                    {i: n - 1 - i for i in range(n)}))
        return state.rotate(rotate_deg) if rotate_deg else state

    def rotate(self, deg):
        cx, cy = self.width/2, self.height/2; r = math.radians(deg)
        m: Mat = (math.cos(r),-math.sin(r),math.sin(r),math.cos(r),
                  cx-cx*math.cos(r)+cy*math.sin(r),
                  cy-cx*math.sin(r)-cy*math.cos(r))
        return self._spawn(
            [Face(f.orig, compose(m, f.mat)) for f in self.faces],
            _rigid=(lambda p: apply(m, p), False, None))

    def to_layers(self) -> OrigamiState:
        return OrigamiState(
            [Layer(f.folded, f.side) for f in self.faces], self.size,
            relations=self.layer_relations)
