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

class FaceState:
    def __init__(self, faces: list[Face], size: float = 100.0):
        self.faces = faces  # bottom -> top
        self.size = size
    @classmethod
    def paper(cls, size=100.0):
        s = size
        return cls([Face([(0,0),(s,0),(s,s),(0,s)])], size)

    def _select(self, layers: str) -> set[int]:
        n = len(self.faces)
        if layers == "ALL": return set(range(n))
        if layers.startswith("TOP"): return set(range(max(0,n-int(layers[3:] or 1)), n))
        if layers.startswith("BOTTOM"): return set(range(min(n,int(layers[6:] or 1))))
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
        return FaceState(out, self.size)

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
        return FaceState(faces, self.size)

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
        return FaceState(faces, self.size)

    def squash_to(self, src_tri, dst_tri):
        """Squash a pocket flap: top layer triangle src_tri is mapped onto
        dst_tri (affine). Used when opening+squashing changes the flap
        shape in a way a single fold cannot express."""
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
        faces = list(self.faces); face = faces.pop(i)
        faces.append(Face(face.orig, compose((a,b,c,d,e,f), face.mat)))
        return FaceState(faces, self.size)

    def fold_p2p(self, src, dst, kind="VALLEY", layers="ALL", place="AUTO", allow_bend=False):
        mid = ((src[0]+dst[0])/2, (src[1]+dst[1])/2)
        d = (dst[0]-src[0], dst[1]-src[1])
        a = (mid[0]-d[1], mid[1]+d[0]); b = (mid[0]+d[1], mid[1]-d[0])
        return self.fold_line(a, b, side_of(src,a,b) > 0, kind, layers, place, allow_bend)

    def turn_over(self):
        s = self.size
        flip: Mat = (-1,0,0,1,s,0)
        return FaceState([Face(f.orig, compose(flip, f.mat)) for f in reversed(self.faces)], s)

    def rotate(self, deg):
        c = self.size/2; r = math.radians(deg)
        m: Mat = (math.cos(r),-math.sin(r),math.sin(r),math.cos(r),
                  c-c*math.cos(r)+c*math.sin(r), c-c*math.sin(r)-c*math.cos(r))
        return FaceState([Face(f.orig, compose(m, f.mat)) for f in self.faces], self.size)

    def to_layers(self) -> OrigamiState:
        return OrigamiState([Layer(f.folded, f.side) for f in self.faces], self.size)
