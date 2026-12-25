"""OriLang v0.1 - a small language for origami states and actions.

State: ordered layers of polygons (bottom -> top), each FRONT or BACK.
Action: fold along a line; the moving part is reflected across the line,
its side flips, and it lands on top (VALLEY) or underneath (MOUNTAIN).
"""
from __future__ import annotations
import math, re
from dataclasses import dataclass, field

from layer_order import (derive_relations_from_order,
                         layer_depths as _relation_depths,
                         point_in_poly as _rel_point_in_poly,
                         transform_relations, visible_pieces)

Pt = tuple[float, float]

def reflect(p: Pt, a: Pt, b: Pt) -> Pt:
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    return (2 * (ax + t * dx) - px, 2 * (ay + t * dy) - py)

def side_of(p: Pt, a: Pt, b: Pt) -> float:
    return (b[0]-a[0]) * (p[1]-a[1]) - (b[1]-a[1]) * (p[0]-a[0])

def clip(poly: list[Pt], a: Pt, b: Pt, keep_positive: bool) -> list[Pt]:
    """Sutherland-Hodgman clip against the half-plane of line a->b."""
    if not poly: return []
    def inside(p): 
        s = side_of(p, a, b)
        return s >= -1e-9 if keep_positive else s <= 1e-9
    def intersect(p, q):
        sp, sq = side_of(p, a, b), side_of(q, a, b)
        t = sp / (sp - sq) if sp != sq else 0.0
        return (p[0] + t*(q[0]-p[0]), p[1] + t*(q[1]-p[1]))
    out, prev = [], poly[-1]
    for cur in poly:
        if inside(cur):
            if not inside(prev): out.append(intersect(prev, cur))
            out.append(cur)
        elif inside(prev):
            out.append(intersect(prev, cur))
        prev = cur
    # drop consecutive duplicates
    clean = []
    for p in out:
        if not clean or math.dist(p, clean[-1]) > 1e-7: clean.append(p)
    if len(clean) > 1 and math.dist(clean[0], clean[-1]) <= 1e-7: clean.pop()
    return clean if len(clean) >= 3 else []

def area(poly: list[Pt]) -> float:
    return abs(sum(poly[i][0]*poly[(i+1)%len(poly)][1] - poly[(i+1)%len(poly)][0]*poly[i][1]
                   for i in range(len(poly)))) / 2

@dataclass
class Layer:
    poly: list[Pt]
    side: str = "FRONT"   # FRONT = colored, BACK = white

@dataclass
class OrigamiState:
    layers: list[Layer] = field(default_factory=list)  # bottom -> top view
    size: float = 100.0
    # Region-wise partial layer order (layer_order.py, SPEC
    # section 19).  None derives the complete relations implied
    # by the list view; the face-graph engine passes its real
    # relations, which can weave where no total order can.
    relations: tuple | None = None

    def __post_init__(self):
        if self.relations is None:
            self.relations = derive_relations_from_order(
                [layer.poly for layer in self.layers])

    @classmethod
    def paper(cls, size: float = 100.0) -> "OrigamiState":
        s = size
        return cls([Layer([(0,0),(s,0),(s,s),(0,s)])], size)

    def fold_line(self, a: Pt, b: Pt, move_positive: bool, kind: str = "VALLEY",
                  layers: str = "ALL", place: str = "AUTO") -> "OrigamiState":
        # layers: ALL, TOP (topmost layer only), TOP2, BOTTOM, BOTTOM2
        n = len(self.layers)
        if layers == "ALL": sel = set(range(n))
        elif layers.startswith("TOP"): sel = set(range(max(0, n - int(layers[3:] or 1)), n))
        elif layers.startswith("BOTTOM"): sel = set(range(min(n, int(layers[6:] or 1))))
        elif layers.startswith("AT"):
            # LAYERS=AT(x,y): topmost layer containing that point
            px, py = (float(v) for v in layers[3:-1].split(","))
            def contains(poly):
                inside = False
                for i in range(len(poly)):
                    x1, y1 = poly[i]; x2, y2 = poly[(i+1) % len(poly)]
                    if (y1 > py) != (y2 > py) and px < (x2-x1)*(py-y1)/(y2-y1)+x1:
                        inside = not inside
                return inside
            sel = {max(i for i, l in enumerate(self.layers) if contains(l.poly))}
        else: raise ValueError(f"bad LAYERS={layers}")
        stay, moved = [], []
        for i, layer in enumerate(self.layers):
            if i not in sel:
                stay.append(layer); continue
            keep = clip(layer.poly, a, b, keep_positive=not move_positive)
            mv = clip(layer.poly, a, b, keep_positive=move_positive)
            if mv and not keep:
                # Whole layer moves: physically possible only if it is hinged
                # on the crease line (some edge/vertex touches the line).
                import math as _m
                d = min(abs(side_of(v, a, b)) / _m.dist(a, b) for v in layer.poly)
                if d > 1e-6:
                    raise ValueError(
                        "layer would teleport: it moves as a whole but does not "
                        "touch the fold line (no hinge). In real paper this fold "
                        "is impossible; pick a crease that cuts the layer or a "
                        "different LAYERS selection")
            if keep: stay.append(Layer(keep, layer.side))
            if mv:
                flipped = [reflect(p, a, b) for p in mv]
                moved.append(Layer(flipped, "BACK" if layer.side == "FRONT" else "FRONT"))
        if not moved or sum(area(l.poly) for l in moved) < 1e-6:
            raise ValueError(f"fold moves nothing: {a}-{b}")
        # VALLEY: moved part lands on top. MOUNTAIN: underneath.
        # PLACE overrides: TOP / BOTTOM / INSIDE (just under the top staying layer,
        # i.e. tucked into a pocket - inside reverse fold).
        if place == "TOP": layers = stay + moved[::-1]
        elif place == "BOTTOM": layers = moved + stay
        elif place == "INSIDE": layers = stay[:-1] + moved[::-1] + stay[-1:] if stay else moved
        elif kind == "VALLEY": layers = stay + moved[::-1]
        else: layers = moved + stay
        return OrigamiState(layers, self.size)

    def fold_p2p(self, src: Pt, dst: Pt, kind: str = "VALLEY", layers: str = "ALL", place: str = "AUTO") -> "OrigamiState":
        mid = ((src[0]+dst[0])/2, (src[1]+dst[1])/2)
        d = (dst[0]-src[0], dst[1]-src[1])
        a = (mid[0]-d[1], mid[1]+d[0]); b = (mid[0]+d[1], mid[1]-d[0])
        return self.fold_line(a, b, move_positive=side_of(src, a, b) > 0, kind=kind, layers=layers, place=place)

    def turn_over(self) -> "OrigamiState":
        s = self.size
        layers = [Layer([(s-x, y) for x, y in l.poly],
                        "BACK" if l.side == "FRONT" else "FRONT")
                  for l in reversed(self.layers)]
        n = len(self.layers)
        relations = transform_relations(
            self.relations, lambda p: (s - p[0], p[1]), swap=True,
            index_map={i: n - 1 - i for i in range(n)})
        return OrigamiState(layers, s, relations=relations)

    def rotate(self, deg: float) -> "OrigamiState":
        c = self.size / 2; r = math.radians(deg)
        def rot(p):
            x, y = p[0]-c, p[1]-c
            return (c + x*math.cos(r) - y*math.sin(r), c + x*math.sin(r) + y*math.cos(r))
        return OrigamiState(
            [Layer([rot(p) for p in l.poly], l.side)
             for l in self.layers], self.size,
            relations=transform_relations(self.relations, rot))

    def to_orilang(self, step: int) -> str:
        lines = [f'<STATE step="{step}">']
        for i, l in enumerate(self.layers):
            pts = " ".join(f"({x:.1f},{y:.1f})" for x, y in l.poly)
            lines.append(f"  L{i} SIDE={l.side} Z={i} POLY={pts}")
        lines.append("</STATE>")
        return "\n".join(lines)

# ---------- parser ----------
NUM = r"(-?\d+(?:\.\d+)?)"
def parse_program(text: str) -> list[tuple[str, tuple]]:
    cmds = []
    for raw in text.splitlines():
        line = raw.split("#")[0].strip()
        if not line: continue
        m = re.match(rf"PAPER\s+{NUM}$", line)
        if m: cmds.append(("PAPER", (float(m.group(1)),))); continue
        m = re.match(rf"FOLD_LINE\s+\({NUM},{NUM}\)-\({NUM},{NUM}\)\s+MOVE=([+-])\s+TYPE=(VALLEY|MOUNTAIN)(?:\s+LAYERS=(ALL|TOP\d*|BOTTOM\d*|AT\([\d.]+,[\d.]+\)))?(?:\s+PLACE=(TOP|BOTTOM|INSIDE))?$", line)
        if m:
            g = m.groups()
            cmds.append(("FOLD_LINE", ((float(g[0]),float(g[1])),(float(g[2]),float(g[3])), g[4]=="+", g[5], g[6] or "ALL", g[7] or "AUTO"))); continue
        m = re.match(rf"FOLD_P2P\s+\({NUM},{NUM}\)->\({NUM},{NUM}\)\s+TYPE=(VALLEY|MOUNTAIN)(?:\s+LAYERS=(ALL|TOP\d*|BOTTOM\d*|AT\([\d.]+,[\d.]+\)))?(?:\s+PLACE=(TOP|BOTTOM|INSIDE))?$", line)
        if m:
            g = m.groups()
            cmds.append(("FOLD_P2P", ((float(g[0]),float(g[1])),(float(g[2]),float(g[3])), g[4], g[5] or "ALL", g[6] or "AUTO"))); continue
        if line == "TURN_OVER": cmds.append(("TURN_OVER", ())); continue
        if line == "UNDO": cmds.append(("UNDO", ())); continue
        # Macros (expanded to primitive folds):
        # INSIDE_REVERSE (x,y)->(x,y) : fold tip and tuck it inside the pocket
        m = re.match(rf"INSIDE_REVERSE\s+\({NUM},{NUM}\)->\({NUM},{NUM}\)$", line)
        if m:
            g = m.groups()
            cmds.append(("FOLD_P2P", ((float(g[0]),float(g[1])),(float(g[2]),float(g[3])), "VALLEY", "TOP", "INSIDE"))); continue
        # OUTSIDE_REVERSE (x,y)->(x,y) : fold tip around the outside
        m = re.match(rf"OUTSIDE_REVERSE\s+\({NUM},{NUM}\)->\({NUM},{NUM}\)$", line)
        if m:
            g = m.groups()
            cmds.append(("FOLD_P2P", ((float(g[0]),float(g[1])),(float(g[2]),float(g[3])), "MOUNTAIN", "TOP2", "BOTTOM"))); continue
        m = re.match(rf"ROTATE\s+{NUM}$", line)
        if m: cmds.append(("ROTATE", (float(m.group(1)),))); continue
        raise SyntaxError(f"unknown OriLang command: {raw!r}")
    return cmds

def run(text: str) -> list[tuple[str, OrigamiState]]:
    """Returns [(command_text, state_after)] starting with PAPER."""
    state, history = None, []
    for name, args in parse_program(text):
        if name == "PAPER": state = OrigamiState.paper(args[0])
        elif name == "FOLD_LINE": state = state.fold_line(*args)
        elif name == "FOLD_P2P": state = state.fold_p2p(*args)
        elif name == "TURN_OVER": state = state.turn_over()
        elif name == "ROTATE": state = state.rotate(args[0])
        elif name == "UNDO":
            history.pop(); state = history[-1][1]; continue
        history.append((name, state))
    return history

# ---------- SVG renderer ----------
def _point_in_poly(pt, poly):
    x, y = pt
    inside = False
    for i in range(len(poly)):
        x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % len(poly)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside

def visible_face_edges(polys, relations=None):
    """Edges of faces where the face is actually visible.

    Drawing each polygon's outline as it is filled is not enough:
    a later (higher) face's fill paints over the outline of a face
    below it, so a boundary between two visible faces can vanish
    even though both faces show (kabuto final panel: the centre
    seam of the peak).  Conversely, drawing every face edge on top
    would show hidden edges through covering faces.  So split each
    edge at every crossing with another face's edge, and keep a
    subsegment only if its own face is the topmost face covering
    a point just to one side of it -- i.e. the boundary is on the
    visible surface.  Shared edges are returned once.

    "Topmost" is by the region-wise partial order when relations
    are given (SPEC section 19): in a woven state the highest
    list index covering a point can be the face underneath there.
    Without relations the list order is the order (legacy states).
    """
    edges = []  # (face index, a, b)
    for i, poly in enumerate(polys):
        for k in range(len(poly)):
            a, b = poly[k], poly[(k + 1) % len(poly)]
            if math.dist(a, b) > 1e-9:
                edges.append((i, a, b))
    rel_boxes = None
    if relations is not None:
        from layer_order import bbox as _rel_bbox
        rel_boxes = [_rel_bbox(r.region) for r in relations]

    def topmost(pt):
        covering = [i for i, poly in enumerate(polys)
                    if _point_in_poly(pt, poly)]
        if not covering:
            return None
        if relations is None:
            return covering[-1]
        # maximal covering faces under the relations at pt;
        # list index breaks ties (incomplete relations)
        below = {i: set() for i in covering}
        for r, rb in zip(relations, rel_boxes):
            if (r.above in below and r.below in below
                    and rb[0] - 1e-9 <= pt[0] <= rb[2] + 1e-9
                    and rb[1] - 1e-9 <= pt[1] <= rb[3] + 1e-9
                    and _rel_point_in_poly(pt, r.region)):
                below[r.above].add(r.below)
        maximal = [i for i in covering
                   if not any(i in below[j] for j in covering)]
        return max(maximal) if maximal else covering[-1]
    seen = set()
    out = []
    for i, a, b in edges:
        d = (b[0] - a[0], b[1] - a[1])
        length = math.hypot(*d)
        ts = [0.0, 1.0]
        for _j, c, e in edges:
            # cheap bbox reject
            if (max(c[0], e[0]) < min(a[0], b[0]) - 1e-9 or
                    min(c[0], e[0]) > max(a[0], b[0]) + 1e-9 or
                    max(c[1], e[1]) < min(a[1], b[1]) - 1e-9 or
                    min(c[1], e[1]) > max(a[1], b[1]) + 1e-9):
                continue
            f = (e[0] - c[0], e[1] - c[1])
            den = d[0] * f[1] - d[1] * f[0]
            if abs(den) < 1e-12:
                # parallel: collinear overlap endpoints split the edge
                if abs(d[0] * (c[1] - a[1]) - d[1] * (c[0] - a[0])) < 1e-9:
                    for p in (c, e):
                        t = ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) \
                            / (length * length)
                        if 0 < t < 1:
                            ts.append(t)
                continue
            t = ((c[0] - a[0]) * f[1] - (c[1] - a[1]) * f[0]) / den
            u = ((c[0] - a[0]) * d[1] - (c[1] - a[1]) * d[0]) / den
            if 0 < t < 1 and 0 <= u <= 1:
                ts.append(t)
        ts = sorted(set(round(t, 9) for t in ts))
        nx, ny = -d[1] / length, d[0] / length
        eps = 0.02
        for t0, t1 in zip(ts, ts[1:]):
            if t1 - t0 < 1e-9:
                continue
            tm = (t0 + t1) / 2
            mx, my = a[0] + tm * d[0], a[1] + tm * d[1]
            if (topmost((mx + nx * eps, my + ny * eps)) != i and
                    topmost((mx - nx * eps, my - ny * eps)) != i):
                continue  # covered on both sides: hidden edge
            seg = ((a[0] + t0 * d[0], a[1] + t0 * d[1]),
                   (a[0] + t1 * d[0], a[1] + t1 * d[1]))
            key = tuple(sorted(((round(seg[0][0], 6), round(seg[0][1], 6)),
                                (round(seg[1][0], 6), round(seg[1][1], 6)))))
            if key in seen:
                continue
            seen.add(key)
            out.append(seg)
    return out

def _merge_collinear(segs):
    """Merge touching/overlapping collinear segments (same kind).

    segs: [(a, b, kind)].  A boundary split into fragments by
    every vertex that touches it is one line in a printed
    diagram; drawing the fragments separately only adds joints.
    """
    groups = {}
    for a, b, kind in segs:
        d = (b[0] - a[0], b[1] - a[1])
        length = math.hypot(*d)
        if length < 1e-9:
            continue
        ux, uy = d[0] / length, d[1] / length
        if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0):
            ux, uy = -ux, -uy
        # line identity: direction + signed offset from origin
        off = -uy * a[0] + ux * a[1]
        key = (kind, round(ux, 6), round(uy, 6), round(off, 4))
        t0, t1 = ux * a[0] + uy * a[1], ux * b[0] + uy * b[1]
        groups.setdefault(key, (ux, uy, off, []))[3].append(
            (min(t0, t1), max(t0, t1)))
    out = []
    for (kind, _ux, _uy, _off), (ux, uy, off, ivs) in groups.items():
        ivs.sort()
        merged = []
        for t0, t1 in ivs:
            if merged and t0 <= merged[-1][1] + 1e-6:
                merged[-1][1] = max(merged[-1][1], t1)
            else:
                merged.append([t0, t1])
        for t0, t1 in merged:
            if t1 - t0 < 1e-9:
                continue
            # point at projection t on the line: t*u + off*n,
            # n = (-uy, ux)
            out.append(((t0 * ux - off * uy, t0 * uy + off * ux),
                        (t1 * ux - off * uy, t1 * uy + off * ux),
                        kind))
    return out


def diagram_edges(polys, sides, relations=None, scale=1.3):
    """The lines of one diagram panel, each drawn exactly once.

    Returns [(a, b, kind)] in model coordinates, kind one of
    "silhouette", "step", "seam", "subdiv", "layer".

    Why this exists (2026-12-26, wani panel 19 unreadable):
    the old drawing stroked every visible piece's outline,
    then an inset outline inside every piece with a layer
    under it, then every visible face edge on top.  One real
    boundary was drawn up to four times, and the inset of a
    small subdivision fragment put a parallel double line
    inside it, so a many-layer panel filled with rectangles
    that mean nothing.  A printed diagram draws each boundary
    once, at a weight that says what it is:

    - silhouette: footprint boundary (thickest);
    - step: a flap edge -- the top face on one side continues
      underneath the top face on the other, so paper overlaps
      there (medium);
    - seam: two visible faces abut with different stacks or
      different sides showing -- a fold line on the surface,
      e.g. the kabuto peak centre seam (thin);
    - subdiv: abutting fragments of the same layer (same side,
      same stack below): a flat crease / subdivision line,
      drawn faint so precrease patterns stay visible without
      competing with flap edges;
    - layer: ONE offset line inside a step or silhouette edge
      where the stack there is at least two deep, showing the
      layer under the edge (the double line of a folded edge
      in printed diagrams).  It is suppressed when another
      drawn line already runs near-parallel within a few px,
      which is what turned into meaningless double/triple
      lines before.

    Boundaries with the same top face on both sides (the
    visible piece was only split by something underneath)
    are not drawn at all.  Collinear fragments merge into
    single segments.  `scale` is screen px per model unit,
    used only for the layer-line offset and suppression.
    """
    from layer_order import stack_at
    if relations is None:
        relations = derive_relations_from_order(polys)
    pieces = visible_pieces(polys, relations)
    cand = []
    for _i, piece, _depth, _below in pieces:
        for k in range(len(piece)):
            a, b = piece[k], piece[(k + 1) % len(piece)]
            if math.dist(a, b) > 1e-9:
                cand.append((a, b))
    raw = []          # (a, b, kind) before merging
    layer_cand = []   # offset segments, model coordinates
    offset = 3.2 / scale          # px -> model units
    seen = set()
    for a, b in cand:
        d = (b[0] - a[0], b[1] - a[1])
        length = math.hypot(*d)
        ts = [0.0, 1.0]
        for c, e in cand:
            if (max(c[0], e[0]) < min(a[0], b[0]) - 1e-9 or
                    min(c[0], e[0]) > max(a[0], b[0]) + 1e-9 or
                    max(c[1], e[1]) < min(a[1], b[1]) - 1e-9 or
                    min(c[1], e[1]) > max(a[1], b[1]) + 1e-9):
                continue
            f = (e[0] - c[0], e[1] - c[1])
            den = d[0] * f[1] - d[1] * f[0]
            if abs(den) < 1e-12:
                if abs(d[0] * (c[1] - a[1])
                       - d[1] * (c[0] - a[0])) < 1e-9:
                    for p in (c, e):
                        t = ((p[0] - a[0]) * d[0]
                             + (p[1] - a[1]) * d[1]) / (length * length)
                        if 0 < t < 1:
                            ts.append(t)
                continue
            t = ((c[0] - a[0]) * f[1] - (c[1] - a[1]) * f[0]) / den
            u = ((c[0] - a[0]) * d[1] - (c[1] - a[1]) * d[0]) / den
            if 0 < t < 1 and 0 <= u <= 1:
                ts.append(t)
        ts = sorted(set(round(t, 9) for t in ts))
        nx, ny = -d[1] / length, d[0] / length
        eps = 0.03
        for t0, t1 in zip(ts, ts[1:]):
            if t1 - t0 < 1e-9:
                continue
            seg = ((a[0] + t0 * d[0], a[1] + t0 * d[1]),
                   (a[0] + t1 * d[0], a[1] + t1 * d[1]))
            key = tuple(sorted(
                ((round(seg[0][0], 6), round(seg[0][1], 6)),
                 (round(seg[1][0], 6), round(seg[1][1], 6)))))
            if key in seen:
                continue
            seen.add(key)
            tm = (t0 + t1) / 2
            mx, my = a[0] + tm * d[0], a[1] + tm * d[1]
            try:
                s_pos = stack_at(polys, relations,
                                 (mx + nx * eps, my + ny * eps))
                s_neg = stack_at(polys, relations,
                                 (mx - nx * eps, my - ny * eps))
            except ValueError:
                continue
            if not s_pos or not s_neg:
                kind = "silhouette"
                inside, sign = (s_pos, 1) if s_pos else (s_neg, -1)
                if len(inside) >= 2:
                    layer_cand.append(
                        ((seg[0][0] + sign * nx * offset,
                          seg[0][1] + sign * ny * offset),
                         (seg[1][0] + sign * nx * offset,
                          seg[1][1] + sign * ny * offset),
                         "layer"))
            elif s_pos[-1] == s_neg[-1]:
                continue      # split only by something underneath
            elif s_pos[-1] in s_neg or s_neg[-1] in s_pos:
                kind = "step"
                # offset into the flap that lies on top: if the
                # pos top continues under the neg top, the flap
                # is on the neg side, and vice versa
                sign = -1 if s_pos[-1] in s_neg else 1
                layer_cand.append(
                    ((seg[0][0] + sign * nx * offset,
                      seg[0][1] + sign * ny * offset),
                     (seg[1][0] + sign * nx * offset,
                      seg[1][1] + sign * ny * offset),
                     "layer"))
            elif (sides[s_pos[-1]] == sides[s_neg[-1]]
                    and s_pos[:-1] == s_neg[:-1]):
                kind = "subdiv"
            else:
                kind = "seam"
            raw.append((seg[0], seg[1], kind))
    edges = _merge_collinear(raw)
    # layer lines: merge fragments, drop short ones, and drop
    # any that would run near-parallel a few px from a real
    # boundary (that is the meaningless double line)
    min_len = 13.0 / scale
    near = 9.0 / scale
    for a, b, _kind in _merge_collinear(layer_cand):
        if math.dist(a, b) < min_len:
            continue
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        suppressed = False
        for c, e, kind in edges:
            if kind == "subdiv":
                continue
            # distance from mid to segment c-e
            f = (e[0] - c[0], e[1] - c[1])
            fl = math.hypot(*f) or 1.0
            t = max(0.0, min(1.0, ((mid[0] - c[0]) * f[0]
                                    + (mid[1] - c[1]) * f[1])
                             / (fl * fl)))
            dist = math.dist(mid, (c[0] + t * f[0], c[1] + t * f[1]))
            if dist >= near:
                continue
            dang = abs((ang - math.atan2(f[1], f[0]) + math.pi)
                       % math.pi)
            if dang < 0.18 or dang > math.pi - 0.18:
                # near-parallel neighbour: but the edge this
                # layer line belongs to is `offset` away, which
                # is < near; only suppress for a DIFFERENT line
                # closer than the parent offset would explain
                if dist < offset - 0.5 / scale or \
                        dist > offset + 0.5 / scale:
                    suppressed = True
                    break
        if not suppressed:
            # trim the ends a little so corners stay clean
            d = (b[0] - a[0], b[1] - a[1])
            length = math.hypot(*d)
            trim = min(0.18, 3.0 / scale / length)
            edges.append(((a[0] + d[0] * trim, a[1] + d[1] * trim),
                          (b[0] - d[0] * trim, b[1] - d[1] * trim),
                          "layer"))
    return edges


# stroke per diagram_edges kind: (colour, width px)
DIAGRAM_EDGE_STYLE = {
    "silhouette": ("#111", 2.2),
    "step": ("#222", 1.3),
    "seam": ("#222", 1.0),
    "subdiv": ("#8fb0c0", 0.7),
    "layer": ("#555", 0.9),
}


def shade_fill(side, depth):
    """Fill colour for a visible piece, depth quantised to
    three tones: continuous depth painted a many-layer panel
    in a patchwork of blues that read as extra structure."""
    q = round(depth * 2) / 2
    if side == "FRONT":
        return (int(70 + 65 * q), int(140 + 66 * q),
                int(190 + 45 * q))
    v = int(205 + 45 * q)
    return (v, v, v)


def _clip_segment_convex(p, q, poly):
    """Segment p-q clipped to a convex polygon, or None (Cyrus-Beck)."""
    signed = sum(poly[i][0]*poly[(i+1)%len(poly)][1]
                 - poly[(i+1)%len(poly)][0]*poly[i][1] for i in range(len(poly)))
    pts = poly if signed > 0 else poly[::-1]
    d = (q[0]-p[0], q[1]-p[1]); t0, t1 = 0.0, 1.0
    for i in range(len(pts)):
        ax, ay = pts[i]; bx, by = pts[(i+1) % len(pts)]
        e = (bx-ax, by-ay)
        num = e[0]*(p[1]-ay) - e[1]*(p[0]-ax)
        den = e[0]*d[1] - e[1]*d[0]
        if abs(den) < 1e-12:
            if num < -1e-9: return None
            continue
        t = -num/den
        if den > 0: t0 = max(t0, t)
        else: t1 = min(t1, t)
        if t0 > t1: return None
    return ((p[0]+t0*d[0], p[1]+t0*d[1]), (p[0]+t1*d[0], p[1]+t1*d[1]))

def layer_depths(polys, relations=None):
    """Shading depth per face: rank among the faces covering its
    centroid in the LOCAL stack there (partial order when
    relations are given), not its index in the whole list.
    Index-based shading paints a flat precreased sheet in two
    tones (its subdivision faces are not layers); local rank
    gives every face of a single-layer sheet the same depth,
    while a face buried in a stack still shades darker than the
    one on top of it at that place."""
    return _relation_depths(polys, relations)


def render_svg(history, cols=3, cell=240, rotate_deg=0.0, labels=None,
               scale=None):
    """Fixed-scale panel diagram.

    One scale for every panel (default: sheet diagonal 141.4 fits the
    cell), so folded paper visibly shrinks.  rotate_deg rotates every
    panel by the same display angle (crane: +45 makes panel 1 the
    reference diamond).  Creases are clipped to the actual face
    polygons, not the bounding box; arrow endpoints are drawn where
    they are (never clamped into the paper -- validate.py rejects
    arrows that start or end outside it).  The arrow bends toward the
    paper centroid so it stays over the paper.
    """
    rows = math.ceil(len(history) / cols)
    if scale is None:
        scale = (cell - 56) / 141.4213562373095
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{cols*cell}" height="{rows*cell}" '
             f'viewBox="0 0 {cols*cell} {rows*cell}" font-family="Noto Sans CJK JP,sans-serif">',
             '<rect width="100%" height="100%" fill="#fafafa"/>',
             '<defs><marker id="arr" markerWidth="8" markerHeight="8" refX="6" refY="3" '
             'orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#111"/></marker></defs>']
    th = math.radians(rotate_deg)
    ct, st_ = math.cos(th), math.sin(th)
    def R(p):
        x, y = p[0] - 50.0, p[1] - 50.0
        return (x*ct - y*st_, x*st_ + y*ct)
    for idx, entry in enumerate(history):
        name, st = entry[0], entry[1]
        arrow = entry[2] if len(entry) > 2 else None
        ox, oy = (idx % cols) * cell, (idx // cols) * cell
        polys = [[R(pt) for pt in layer.poly] for layer in st.layers]
        allpts = [pt for poly in polys for pt in poly]
        cx = (min(p[0] for p in allpts) + max(p[0] for p in allpts)) / 2
        cy = (min(p[1] for p in allpts) + max(p[1] for p in allpts)) / 2
        def T(p, ox=ox, oy=oy, cx=cx, cy=cy):
            return (ox + cell/2 + (p[0]-cx)*scale,
                    oy + cell/2 + 14 - (p[1]-cy)*scale)
        label = labels[idx] if labels and idx < len(labels) else f"{idx+1}. {name}"
        parts.append(f'<text x="{ox+14}" y="{oy+22}" font-size="14" '
                     f'font-weight="bold">{label}</text>')
        # Draw the VISIBLE part of each face (its polygon minus
        # the regions where another face lies above it in the
        # partial order), not a painter's algorithm over the list
        # view: in a woven state the list order is locally wrong
        # somewhere and would paint the under-face over the top
        # face there.  Visible pieces partition the footprint, so
        # every point gets its topmost face's colour and shading
        # depth in the local stack.
        # Fills only, no outline: boundaries are drawn once,
        # classified, by diagram_edges below.  Stroking every
        # piece outline (plus an inset outline per piece, plus
        # every visible face edge) drew one boundary up to four
        # times and filled many-layer panels with meaningless
        # double lines (wani panel 19, 2026-12-26).
        for i, piece, depth, _below in visible_pieces(
                [layer.poly for layer in st.layers], st.relations):
            layer = st.layers[i]
            screen = [T(R(pt)) for pt in piece]
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in screen)
            r, g, b = shade_fill(layer.side, depth)
            parts.append(f'<polygon points="{pts}" fill="rgb({r},{g},{b})" '
                         f'stroke="rgb({r},{g},{b})" stroke-width="1" '
                         f'stroke-linejoin="round"/>')
        # classified boundaries on top of all fills: silhouette
        # thick, flap step medium, surface seam thin, flat
        # subdivision faint, one offset layer line where the
        # stack is at least two deep (diagram_edges)
        for a, b, kind in diagram_edges(
                [layer.poly for layer in st.layers],
                [layer.side for layer in st.layers],
                st.relations, scale=scale):
            color, width = DIAGRAM_EDGE_STYLE[kind]
            x1, y1 = T(R(a)); x2, y2 = T(R(b))
            parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" '
                         f'y2="{y2:.1f}" stroke="{color}" '
                         f'stroke-width="{width}" stroke-linecap="round"/>')
        arrows = arrow if isinstance(arrow, list) else ([arrow] if arrow else [])
        for arrow in arrows:
            src, dst, kind = arrow[0], arrow[1], arrow[2]
            # valley = blue dashed, mountain = red dash-dot
            # TUCK arrow[8] carries its crease kind (mountain for
            # kabuto's behind-the-band tuck, valley for balloon's)
            crease_kind = arrow[8] if len(arrow) >= 9 else kind
            dash = "6,4" if crease_kind == "VALLEY" else "10,3,2,3"
            color = "#2563eb" if crease_kind == "VALLEY" else "#dc2626"
            if len(arrow) >= 5:
                # explicit crease segment, clipped per face
                p, q = arrow[3], arrow[4]
            else:
                # crease: perpendicular bisector of src->dst, clipped per face
                mx, my = (src[0]+dst[0])/2, (src[1]+dst[1])/2
                dx, dy = dst[0]-src[0], dst[1]-src[1]
                norm = math.hypot(dx, dy) or 1.0
                ux, uy = -dy/norm, dx/norm
                p = (mx - 1000*ux, my - 1000*uy); q = (mx + 1000*ux, my + 1000*uy)
            drawn = set()
            for layer in st.layers:
                seg = _clip_segment_convex(p, q, layer.poly)
                if not seg or math.dist(*seg) < 1e-9:
                    continue
                key = tuple(sorted(((round(seg[0][0], 6), round(seg[0][1], 6)),
                                    (round(seg[1][0], 6), round(seg[1][1], 6)))))
                if key in drawn:
                    continue
                drawn.add(key)
                x1, y1 = T(R(seg[0])); x2, y2 = T(R(seg[1]))
                parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                             f'stroke="{color}" stroke-width="1.8" stroke-dasharray="{dash}"/>')
            if kind == "CREASE":
                # crease-only annotation (precrease_line): the
                # dashed segment above is the whole instruction,
                # no curved arrow along it
                continue
            # curved arrow src -> dst, bending toward the paper
            # centroid by default; arrow[5] = -1 bends it outward,
            # away from the centroid (inside-reverse arrows sweep
            # around the outside of the body instead of crossing it,
            # so the still-downward point stays visible).
            # Tail is a dot, head is a filled triangle polygon
            rs, rd = R(src), R(dst)
            sx, sy = T(rs); ex, ey = T(rd)
            gc = (sum(pt[0] for pt in allpts)/len(allpts),
                  sum(pt[1] for pt in allpts)/len(allpts))
            mxr, myr = (rs[0]+rd[0])/2, (rs[1]+rd[1])/2
            ddx, ddy = rd[0]-rs[0], rd[1]-rs[1]
            nn = math.hypot(ddx, ddy) or 1.0
            px, py = -ddy/nn, ddx/nn
            off = 0.22 * nn
            cand = [(mxr+px*off, myr+py*off), (mxr-px*off, myr-py*off)]
            bend = arrow[5] if len(arrow) >= 6 else 1
            ctrl = (min if bend >= 0 else max)(
                cand, key=lambda c: math.dist(c, gc))
            ctrlx, ctrly = T(ctrl)
            parts.append(f'<path d="M {sx:.1f} {sy:.1f} Q {ctrlx:.1f} {ctrly:.1f} '
                         f'{ex:.1f} {ey:.1f}" fill="none" stroke="#111" '
                         f'stroke-width="2.4"/>')
            # arrowhead triangle along the end tangent (ctrl -> end)
            tx, ty = ex - ctrlx, ey - ctrly
            tn = math.hypot(tx, ty) or 1.0
            tx, ty = tx/tn, ty/tn
            head_len, head_w = 13.0, 5.5
            bx, by = ex - tx*head_len, ey - ty*head_len
            h1 = (bx - ty*head_w, by + tx*head_w)
            h2 = (bx + ty*head_w, by - tx*head_w)
            parts.append(f'<polygon points="{ex:.1f},{ey:.1f} '
                         f'{h1[0]:.1f},{h1[1]:.1f} {h2[0]:.1f},{h2[1]:.1f}" '
                         f'fill="#111"/>')
            parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="3.5" fill="#111"/>')
            if kind in ("TUCK", "SINK") and len(arrow) >= 7:
                # hidden continuation: tip disappears into the pocket
                # at the arrow head (mouth); dashed grey to hidden dst
                hx, hy = T(R(arrow[6]))
                parts.append(f'<line x1="{ex:.1f}" y1="{ey:.1f}" x2="{hx:.1f}" '
                             f'y2="{hy:.1f}" stroke="#666" stroke-width="1.8" '
                             f'stroke-dasharray="3,4"/>')
        if name == "TURN_OVER":
            # turn-over symbol: circular arrow in the panel corner, so
            # the mirrored state is not mistaken for a new shape
            ccx, ccy, rr = ox + cell - 34, oy + 36, 15
            arc_pts = []
            for k in range(25):
                ang = math.radians(-60 + 300 * k / 24)
                arc_pts.append((ccx + rr*math.cos(ang), ccy + rr*math.sin(ang)))
            d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in arc_pts)
            parts.append(f'<path d="{d}" fill="none" stroke="#111" '
                         f'stroke-width="2.6"/>')
            (ex, ey), (px_, py_) = arc_pts[-1], arc_pts[-3]
            tx, ty = ex - px_, ey - py_
            tn = math.hypot(tx, ty) or 1.0
            tx, ty = tx/tn, ty/tn
            bx, by = ex - tx*12, ey - ty*12
            h1 = (bx - ty*5.5, by + tx*5.5)
            h2 = (bx + ty*5.5, by - tx*5.5)
            parts.append(f'<polygon points="{ex:.1f},{ey:.1f} '
                         f'{h1[0]:.1f},{h1[1]:.1f} {h2[0]:.1f},{h2[1]:.1f}" '
                         f'fill="#111"/>')
    parts.append("</svg>")
    return "\n".join(parts)
