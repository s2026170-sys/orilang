"""OriLang v0.1 - a small language for origami states and actions.

State: ordered layers of polygons (bottom -> top), each FRONT or BACK.
Action: fold along a line; the moving part is reflected across the line,
its side flips, and it lands on top (VALLEY) or underneath (MOUNTAIN).
"""
from __future__ import annotations
import math, re
from dataclasses import dataclass, field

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
    layers: list[Layer] = field(default_factory=list)  # bottom -> top
    size: float = 100.0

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
        return OrigamiState(layers, s)

    def rotate(self, deg: float) -> "OrigamiState":
        c = self.size / 2; r = math.radians(deg)
        def rot(p):
            x, y = p[0]-c, p[1]-c
            return (c + x*math.cos(r) - y*math.sin(r), c + x*math.sin(r) + y*math.cos(r))
        return OrigamiState([Layer([rot(p) for p in l.poly], l.side) for l in self.layers], self.size)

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
def render_svg(history: list[tuple[str, OrigamiState]], cols: int = 4, cell: int = 200) -> str:
    rows = math.ceil(len(history) / cols)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{cols*cell}" height="{rows*cell}" '
             f'viewBox="0 0 {cols*cell} {rows*cell}" font-family="sans-serif">',
             f'<rect width="100%" height="100%" fill="#fafafa"/>',
             '<defs><marker id="arr" markerWidth="8" markerHeight="8" refX="6" refY="3" '
             'orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#111"/></marker></defs>']
    for i, entry in enumerate(history):
        name, st = entry[0], entry[1]
        arrow = entry[2] if len(entry) > 2 else None
        ox, oy = (i % cols) * cell, (i // cols) * cell
        # auto-fit: scale/offset from actual paper bounds in this panel
        allpts = [pt for layer in st.layers for pt in layer.poly]
        bx0 = min(pt[0] for pt in allpts); bx1 = max(pt[0] for pt in allpts)
        by0 = min(pt[1] for pt in allpts); by1 = max(pt[1] for pt in allpts)
        w = max(bx1-bx0, 1e-6); h = max(by1-by0, 1e-6)
        scale = (cell-40)/140.0  # fixed scale: folded paper must look smaller
        def T(p): return (ox + cell/2 + (p[0]-(bx0+bx1)/2)*scale,
                          oy + cell/2 + 10 - (p[1]-(by0+by1)/2)*scale)
        parts.append(f'<text x="{ox+20}" y="{oy+18}" font-size="13">{i}. {name}</text>')
        # shading: lower layers darker, each layer casts a soft offset shadow
        n = len(st.layers)
        for i, layer in enumerate(st.layers):
            pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in map(T, layer.poly))
            depth = i / max(1, n - 1)          # 0 bottom -> 1 top
            if layer.side == "FRONT":
                r = int(70 + 65 * depth); g = int(140 + 66 * depth); b = int(190 + 45 * depth)
            else:
                v = int(205 + 50 * depth); r = g = b = v
            fill = f"rgb({r},{g},{b})"
            shadow = " ".join(f"{x+3:.1f},{y+4:.1f}" for x, y in map(T, layer.poly))
            parts.append(f'<polygon points="{shadow}" fill="rgba(0,0,0,0.18)" stroke="none"/>')
            parts.append(f'<polygon points="{pts}" fill="{fill}" stroke="#222" stroke-width="1.2"/>')
        if arrow:
            # crease line + curved arrow src -> dst, standard symbols:
            # valley = blue dashed, mountain = red dash-dot
            src, dst, kind = arrow
            mx, my = (src[0]+dst[0])/2, (src[1]+dst[1])/2
            dx, dy = dst[0]-src[0], dst[1]-src[1]
            # crease is perpendicular bisector of src-dst
            c1 = (mx - dy/2, my + dx/2); c2 = (mx + dy/2, my - dx/2)
            dash = "6,4" if kind == "VALLEY" else "10,3,2,3"
            color = "#2563eb" if kind == "VALLEY" else "#dc2626"
            # clip crease segment to the paper's current bounding box
            allpts = [pt for layer in st.layers for pt in layer.poly]
            bx0 = min(pt[0] for pt in allpts); bx1 = max(pt[0] for pt in allpts)
            by0 = min(pt[1] for pt in allpts); by1 = max(pt[1] for pt in allpts)
            def clip(p, q):
                # Liang-Barsky against bbox
                dx, dy = q[0]-p[0], q[1]-p[1]
                t0, t1 = 0.0, 1.0
                for pp, qq in [(-dx, p[0]-bx0), (dx, bx1-p[0]),
                               (-dy, p[1]-by0), (dy, by1-p[1])]:
                    if abs(pp) < 1e-9:
                        if qq < 0: return None
                    else:
                        r = qq/pp
                        if pp < 0: t0 = max(t0, r)
                        else: t1 = min(t1, r)
                        if t0 > t1: return None
                return ((p[0]+t0*dx, p[1]+t0*dy), (p[0]+t1*dx, p[1]+t1*dy))
            clipped = clip(c1, c2)
            if clipped: c1, c2 = clipped
            # clamp arrow endpoints into paper bbox (no arrows from empty space)
            src = (min(max(src[0], bx0), bx1), min(max(src[1], by0), by1))
            dst = (min(max(dst[0], bx0), bx1), min(max(dst[1], by0), by1))
            x1, y1 = T(c1); x2, y2 = T(c2)
            parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                         f'stroke="{color}" stroke-width="1.6" stroke-dasharray="{dash}"/>')
            sx, sy = T(src); ex, ey = T(dst)
            cx, cy = (sx+ex)/2 - (ey-sy)*0.25, (sy+ey)/2 + (ex-sx)*0.25
            parts.append(f'<path d="M {sx:.1f} {sy:.1f} Q {cx:.1f} {cy:.1f} {ex:.1f} {ey:.1f}" '
                         f'fill="none" stroke="#111" stroke-width="2.2" marker-end="url(#arr)"/>')
            parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="3.5" fill="#111"/>')
    parts.append("</svg>")
    return "\n".join(parts)
