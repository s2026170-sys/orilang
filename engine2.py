"""Face-graph origami engine.

Paper is a subdivision into faces (cells). Each face knows its polygon in
the ORIGINAL sheet and an affine transform to its folded position.
Faces sharing an edge in the original sheet are physically connected.
A fold is rejected if it would tear a connection: any connected pair
split by the fold must share an edge lying exactly on the crease line.
This catches pocket/layer impossibilities a plain layer stack cannot.
"""
from __future__ import annotations
import math
from dataclasses import dataclass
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


class FaceState:
    def __init__(self, faces: list[Face], size: float = 100.0,
                 width=None, height=None):
        self.faces = faces  # bottom -> top
        self.size = size
        self.width = size if width is None else width
        self.height = size if height is None else height
    @property
    def area(self):
        return self.width * self.height
    def _spawn(self, faces):
        return FaceState(faces, self.size, self.width, self.height)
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
        if layers.startswith("TOP"):
            k = int(layers[3:] or 1)
            if k > n: raise ValueError(f"TOP{k}: only {n} faces in the stack")
            return set(range(n-k, n))
        if layers.startswith("BOTTOM"):
            k = int(layers[6:] or 1)
            if k > n: raise ValueError(f"BOTTOM{k}: only {n} faces in the stack")
            return set(range(k))
        if layers.startswith("AT"):
            px, py = (float(v) for v in layers[3:-1].split(","))
            def contains(poly):
                inside = False
                for i in range(len(poly)):
                    x1,y1 = poly[i]; x2,y2 = poly[(i+1)%len(poly)]
                    if (y1>py)!=(y2>py) and px < (x2-x1)*(py-y1)/(y2-y1)+x1: inside = not inside
                return inside
            cand = [i for i,f in enumerate(self.faces) if contains(f.folded)]
            if not cand: raise ValueError(f"no layer at ({px},{py})")
            return {max(cand)}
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
        cand = [i for i, f in enumerate(self.faces)
                if self._contains(f.folded, pt)]
        if not cand: raise ValueError(f"face_at: no face at {pt}")
        i = max(cand) if which == "TOP" else min(cand)
        return ("SEL", "ORIG_REGION", [list(p) for p in self.faces[i].orig])

    def _select_layers(self, layers) -> set[int]:
        """Layer selection for fold_selected.

        - "ALL", "TOPn", "BOTTOMn": stack position over all faces.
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
                cand = [i for i, f in enumerate(self.faces)
                        if self._contains(f.folded, pt)]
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
                    if self._contains(poly, (cx, cy)):
                        sel.add(i)
                if not sel:
                    raise ValueError("orig_region: no face in that sheet region")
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
            cand = [i for i, f in enumerate(self.faces)
                    if self._contains(f.folded, pt)]
            if not cand:
                raise ValueError(f"fold_selected: no layer at {pt}")
            if rest.startswith("TOP"):
                n = int(rest[3:] or 1)
                if n > len(cand):
                    raise ValueError(f"fold_selected: only {len(cand)} layers at {pt}")
                return set(cand[-n:])
            if rest.startswith("BOTTOM"):
                n = int(rest[6:] or 1)
                if n > len(cand):
                    raise ValueError(f"fold_selected: only {len(cand)} layers at {pt}")
                return set(cand[:n])
            raise ValueError(f"fold_selected: bad layer spec {layers!r}")
        if layers.startswith("ORIG_RECT(") and layers.endswith(")"):
            x1, y1, x2, y2 = (float(v) for v in layers[10:-1].split(","))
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

    def fold_selected(self, a, b, src, kind="VALLEY", layers="ALL",
                      place="TOP", insert_below=None, insert_above=None):
        """Fold only the selected layers across crease a-b.

        The moving side is the side containing src.  Selected faces
        are split by the crease (preimage in the original sheet) and
        the src-side pieces reflect rigidly; unselected faces and
        the staying pieces do not move, so a front bundle can fold
        while the layers under it stay (kabuto flaps, horns, band),
        and a point can tuck inside the stack (place="UNDER_TOPn"
        inserts the moved pieces below the top n staying faces;
        "TOP"/"BOTTOM" put them on top of / under the whole stack).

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
                above = [k2 for k2, o in enumerate(stay_orig)
                         if o == insert_above]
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
        elif place == "INSIDE" or place.startswith("UNDER_TOP"):
            n = 1 if place == "INSIDE" else int(place[9:] or 1)
            if n > len(stay):
                raise ValueError(f"fold_selected: place {place} deeper than stack")
            faces = stay[:-n] + moved[::-1] + stay[-n:] if n else stay + moved[::-1]
        else:
            raise ValueError(f"fold_selected: bad place {place!r}")
        total = sum(area(f.folded) for f in faces)
        if abs(total - self.area) > 1e-6:
            raise ValueError(f"fold_selected: face area {total} != sheet area")
        return self._spawn(faces)

    def tuck_into_pocket(self, a, b, src, dst, layers, pocket):
        """Tuck a point into a pocket: fold the selected layers across
        crease a-b so src lands on dst, INSIDE the pocket formed by
        the pocket-selected faces (kabuto step 7: back point into the
        band).  This is a language primitive, not a fold with a magic
        stack depth: the pocket is named, and the engine checks that
        (1) dst is exactly where the crease reflection puts src,
        (2) pocket faces are not part of the moving selection,
        (3) the src->dst path enters the pocket union at a mouth
            point strictly between src and dst, and travels inside
            the pocket for a stretch after the mouth,
        (4) dst ends up hidden under staying faces (inside the
            model), not exposed on top of the front.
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
        if mouth_t is None or not (0 < mouth_t < 1):
            raise ValueError("tuck_into_pocket: src->dst path never "
                             "enters the pocket (no pocket mouth)")
        mouth = (src[0] + mouth_t * d[0], src[1] + mouth_t * d[1])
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
        back_wall = None
        for i, f in enumerate(self.faces):
            if i in pocket_sel or i in sel:
                continue
            if not self._contains(f.folded, inside_pt):
                continue
            if any(shared_edge(f, self.faces[j]) is not None
                   for j in pocket_sel):
                back_wall = i
        if back_wall is None:
            raise ValueError("tuck_into_pocket: no pocket back wall "
                             "inside the mouth (pocket flap is not "
                             "hinged to a face covering the interior)")
        state = self.fold_selected(a, b, src, "MOUNTAIN", layers,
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
        elif place == "INSIDE": faces = stay[:-1] + moved[::-1] + stay[-1:] if stay else moved
        elif kind == "VALLEY": faces = stay + moved[::-1]
        else: faces = moved + stay
        return self._spawn(faces)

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
        for wall, side in walls:
            for face in wall:
                if not _clip_poly(face.folded, [apex, corner, base]):
                    raise ValueError("collapse_pocket: flap face outside the triangle")
                pc = _piece(face, [apex, corner, mid], [apex, base, side])
                if pc:
                    corner_pieces.append(pc)
                pc = _piece(face, [apex, mid, base], [apex, side, base])
                if pc:
                    base_pieces.append(pc)
        faces = list(stay) + base_pieces + corner_pieces
        _check_state(faces, math.sqrt(self.area), "collapse_pocket")
        return self._spawn(faces)

    def petal_fold(self, closed, open_pt, left, right):
        """Petal fold of the front flap of a square base (bird base half).

        Geometry (folded square closed/open/left/right, side s):
        kite creases open->A and open->B, where A,B lie on the
        closed-left / closed-right edges at fraction sqrt(2)-1 from
        left/right; M is the point on open->closed at distance s from
        open (left and right land on M); T is open reflected across
        line A-B (the lifted tip, beyond closed).  Scale-free: s is
        read from the geometry (crane square side 50, kohaku 35.36).

        Face-graph rewrite, not an outline morph.  Layer groups are
        identified by area (outer wall = top quarter of the sheet,
        inner wall = next quarter, back flap = the rest), so the
        same operation works with quarter-sheet faces or with the
        eighth-sheet faces of the kohaku preliminary base:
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
        - back flap faces stay.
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
        quarter = self.area / 4
        rest, outer = _top_group(self.faces, quarter, "petal_fold")
        stay, inner = _top_group(rest, quarter, "petal_fold")
        if not stay:
            raise ValueError("petal_fold: need a square base (front and back flaps)")
        for face in outer + inner:
            if not _clip_poly(face.folded, [O, L, C, R]):
                raise ValueError("petal_fold: wall face outside the square base")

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
        for face in inner:
            if is_left(face):
                src_piece, dst_piece, rest_region = [L, A, O], [M, A, O], [O, C, A]
            else:
                src_piece, dst_piece, rest_region = [R, B, O], [M, B, O], [O, C, B]
            moved = _piece(face, src_piece, dst_piece)
            stayed = _piece(face, rest_region, rest_region)
            if moved:
                inner_moved.append(moved)
            if stayed:
                inner_rest.append(stayed)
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
        # tuck inside: middle of the stack
        k = len(stay)//2
        return self._spawn(stay[:k] + moved[::-1] + stay[k:])

    def narrow_lower_point(self, left, right, bottom, axis, which="TOP_HALF"):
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
        which selects the layer group: "TOP_HALF" folds the front
        half of the side-corner stack (first side), "ALL" folds
        every remaining wide side-corner face (the back half, after
        turning over; the already-folded front pieces no longer
        contain a side corner, so they are not selected again).
        Moved pieces land on top (valley fold).  Area conservation
        and hinge coincidence/bending are checked; a torn hinge
        raises instead of producing a plausible outline."""
        L, R, B = (tuple(map(float, p)) for p in (left, right, bottom))
        dst, _, _ = narrow_lower_geometry(L, R, B, axis)
        wide = [i for i, f in enumerate(self.faces)
                if any(math.dist(p, L) < 1e-6 or math.dist(p, R) < 1e-6
                        for p in f.folded)]
        if not wide:
            raise ValueError("narrow_lower: no wide side-corner faces "
                             "(already narrowed, or not a bird base)")
        if which == "TOP_HALF":
            if len(wide) % 2:
                raise ValueError("narrow_lower: odd number of flap faces, "
                                 "cannot split front/back halves")
            sel = set(wide[len(wide) // 2:])
        elif which == "ALL":
            sel = set(wide)
        else:
            raise ValueError(f"narrow_lower: bad which={which!r} "
                             "(use TOP_HALF or ALL)")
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
        return self._spawn(faces)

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

        Layer order: the staying base pieces go behind the unmoved
        body faces (the point base folds inside the body, so its
        outline must not draw over the wing triangle), and the
        moved neck/tail pieces are tucked into the middle of the
        unmoved stack, i.e. between the front and back wing layers
        -- inside the body, as an inside reverse requires.  No face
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
        body, stump, moved = [], [], []
        for i, face in enumerate(self.faces):
            if i not in assign:
                body.append(face); continue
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
                    stump.append(nf)
        if not moved:
            raise ValueError("reverse_points: nothing moved")
        if place == "INSIDE":
            k = len(body)//2
            faces = stump + body[:k] + moved[::-1] + body[k:]
        elif place == "OUTSIDE":
            # Outside reverse: the point wraps around the outside of
            # the stack and lands on top of it (front), stump stays
            # behind the body.  Same crease/reflection, opposite
            # layer semantics -- the two must not be conflated.
            faces = stump + body + moved[::-1]
        elif place == "OUTSIDE_BACK":
            faces = moved + stump + body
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
        return self._spawn(faces)

    def turn_over(self, rotate_deg=0.0):
        """Flip the model over, optionally rotating it in the plane to
        the working orientation for the next step (one diagram panel)."""
        flip: Mat = (-1,0,0,1,self.width,0)
        state = self._spawn([Face(f.orig, compose(flip, f.mat))
                             for f in reversed(self.faces)])
        return state.rotate(rotate_deg) if rotate_deg else state

    def rotate(self, deg):
        cx, cy = self.width/2, self.height/2; r = math.radians(deg)
        m: Mat = (math.cos(r),-math.sin(r),math.sin(r),math.cos(r),
                  cx-cx*math.cos(r)+cy*math.sin(r),
                  cy-cx*math.sin(r)-cy*math.cos(r))
        return self._spawn([Face(f.orig, compose(m, f.mat)) for f in self.faces])

    def to_layers(self) -> OrigamiState:
        return OrigamiState([Layer(f.folded, f.side) for f in self.faces], self.size)
