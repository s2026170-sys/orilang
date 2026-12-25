"""Shared diagram rendering: validate, then write SVG + PNG preview.

The PNG is drawn with PIL from the same geometry/transform as the
SVG (fixed scale across panels, display rotation, layer edge lines,
valley dashed / mountain dash-dot creases clipped per face, arrows
with dot tail and triangular head, turn-over symbol), for visual
inspection.  Refuses to render if the validator finds a problem.
"""
import math
import pathlib
import sys

from compiler import run_source
from layer_order import visible_pieces
from orilang import render_svg, visible_face_edges
from validate import validate_source


def render_diagram(src, labels, outlines, out, rotate_deg=45, cols=3,
                   cell=240):
    """Validate src against expected outlines and write out (SVG)
    plus a same-name PNG.  Returns the VM.  Exits if invalid."""
    out = pathlib.Path(out)
    problems = validate_source(src, outlines=outlines)
    if problems:
        print("INVALID diagram, not rendering:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    vm = run_source(src)
    if len(vm.history) != len(labels):
        print(f"INVALID diagram: {len(vm.history)} panels but "
              f"{len(labels)} labels")
        sys.exit(1)
    svg = render_svg(vm.history, cols=cols, cell=cell,
                     rotate_deg=rotate_deg, labels=labels)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg)
    print(f"wrote {out} (validator: OK, fixed scale, "
          f"+{rotate_deg}deg display)")

    # PNG preview with the same transform as render_svg
    from PIL import Image, ImageDraw
    rows = math.ceil(len(vm.history) / cols)
    scale = (cell - 56) / 141.4213562373095
    img = Image.new("RGB", (cols * cell, rows * cell), (250, 250, 250))
    dr = ImageDraw.Draw(img)
    th = math.radians(rotate_deg)
    ct, st = math.cos(th), math.sin(th)

    def R(p):
        x, y = p[0] - 50.0, p[1] - 50.0
        return (x * ct - y * st, x * st + y * ct)

    for idx, entry in enumerate(vm.history):
        _name, state, arrow = entry[0], entry[1], entry[2]
        ox, oy = (idx % cols) * cell, (idx // cols) * cell
        polys = [[R(pt) for pt in layer.poly] for layer in state.layers]
        allpts = [pt for poly in polys for pt in poly]
        cx = (min(p[0] for p in allpts) + max(p[0] for p in allpts)) / 2
        cy = (min(p[1] for p in allpts) + max(p[1] for p in allpts)) / 2

        def T(p, ox=ox, oy=oy, cx=cx, cy=cy):
            return (ox + cell / 2 + (p[0] - cx) * scale,
                    oy + cell / 2 + 14 - (p[1] - cy) * scale)

        # Japanese labels need a CJK font; PIL's default is Latin only
        label = labels[idx]
        font = None
        if any(ord(ch) > 127 for ch in label):
            from PIL import ImageFont
            for path in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",):
                try:
                    font = ImageFont.truetype(path, 13)
                    break
                except OSError:
                    pass
        dr.text((ox + 10, oy + 8), label, fill=(0, 0, 0), font=font)
        # visible pieces by the region-wise partial order, same
        # as the SVG (not a painter's algorithm over the list
        # view, which is locally wrong in woven states)
        for i, piece, depth, has_below in visible_pieces(
                [layer.poly for layer in state.layers],
                state.relations):
            layer = state.layers[i]
            if layer.side == "FRONT":
                fill = (int(70 + 65 * depth), int(140 + 66 * depth),
                        int(190 + 45 * depth))
            else:
                v = int(205 + 45 * depth)
                fill = (v, v, v)
            screen = [T(R(pt)) for pt in piece]
            dr.polygon(screen, fill=fill, outline=(34, 34, 34))
            if has_below:
                # layer edge line: inset outline inside a visible
                # piece with another layer under it there
                gx = sum(pt[0] for pt in screen) / len(screen)
                gy = sum(pt[1] for pt in screen) / len(screen)
                if min(math.hypot(gx - x, gy - y)
                       for x, y in screen) > 7.0:
                    inset = []
                    for x, y in screen:
                        d = math.hypot(gx - x, gy - y) or 1.0
                        inset.append((x + (gx - x) / d * 4.0,
                                      y + (gy - y) / d * 4.0))
                    dr.polygon(inset, outline=(68, 68, 68))
        # visible face boundaries on top of all fills (same rule
        # as the SVG: seams between showing faces must not be
        # painted over, hidden edges stay hidden)
        for seg in visible_face_edges(
                [layer.poly for layer in state.layers],
                state.relations):
            dr.line([T(R(seg[0])), T(R(seg[1]))],
                    fill=(34, 34, 34), width=1)
        arrows = arrow if isinstance(arrow, list) else ([arrow] if arrow else [])
        for arrow in arrows:
            srcp, dstp, kind = arrow[0], arrow[1], arrow[2]
            # crease clipped per face; valley dashed, mountain dash-dot
            from orilang import _clip_segment_convex
            if len(arrow) >= 5:
                p, q = arrow[3], arrow[4]
            else:
                mx, my = (srcp[0] + dstp[0]) / 2, (srcp[1] + dstp[1]) / 2
                dx, dy = dstp[0] - srcp[0], dstp[1] - srcp[1]
                norm = math.hypot(dx, dy) or 1.0
                ux, uy = -dy / norm, dx / norm
                p = (mx - 1000 * ux, my - 1000 * uy)
                q = (mx + 1000 * ux, my + 1000 * uy)
            crease_kind = arrow[8] if len(arrow) >= 9 else kind
            dash = [6, 4] if crease_kind == "VALLEY" else [10, 3, 2, 3]
            color = (37, 99, 235) if crease_kind == "VALLEY" else (220, 38, 38)
            drawn = set()
            for layer in state.layers:
                seg = _clip_segment_convex(p, q, layer.poly)
                if not seg or math.dist(*seg) < 1e-9:
                    continue
                key = tuple(sorted(((round(seg[0][0], 6), round(seg[0][1], 6)),
                                    (round(seg[1][0], 6), round(seg[1][1], 6)))))
                if key in drawn:
                    continue
                drawn.add(key)
                a, b = T(R(seg[0])), T(R(seg[1]))
                length = math.dist(a, b)
                if length < 1e-9:
                    continue
                ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
                pos, di = 0.0, 0
                while pos < length:
                    seglen = min(dash[di % len(dash)], length - pos)
                    if di % 2 == 0:
                        dr.line([(a[0] + ux * pos, a[1] + uy * pos),
                                 (a[0] + ux * (pos + seglen),
                                  a[1] + uy * (pos + seglen))],
                                fill=color, width=2)
                    pos += seglen
                    di += 1
            rs, rd = R(srcp), R(dstp)
            gc = (sum(pt[0] for pt in allpts) / len(allpts),
                  sum(pt[1] for pt in allpts) / len(allpts))
            mxr, myr = (rs[0] + rd[0]) / 2, (rs[1] + rd[1]) / 2
            ddx, ddy = rd[0] - rs[0], rd[1] - rs[1]
            nn = math.hypot(ddx, ddy) or 1.0
            px, py = -ddy / nn, ddx / nn
            off = 0.22 * nn
            cand = [(mxr + px * off, myr + py * off),
                    (mxr - px * off, myr - py * off)]
            bend = arrow[5] if len(arrow) >= 6 else 1
            ctrl = (min if bend >= 0 else max)(
                cand, key=lambda c: math.dist(c, gc))
            pts = []
            for k in range(33):
                t = k / 32
                x = (1 - t) ** 2 * rs[0] + 2 * (1 - t) * t * ctrl[0] + t ** 2 * rd[0]
                y = (1 - t) ** 2 * rs[1] + 2 * (1 - t) * t * ctrl[1] + t ** 2 * rd[1]
                pts.append(T((x, y)))
            dr.line(pts, fill=(17, 17, 17), width=3)
            # arrowhead triangle at the end, dot at the tail
            ex, ey = pts[-1]
            tx, ty = ex - pts[-4][0], ey - pts[-4][1]
            tn = math.hypot(tx, ty) or 1.0
            tx, ty = tx / tn, ty / tn
            bx, by = ex - tx * 13, ey - ty * 13
            dr.polygon([(ex, ey), (bx - ty * 5.5, by + tx * 5.5),
                        (bx + ty * 5.5, by - tx * 5.5)], fill=(17, 17, 17))
            sx, sy = pts[0]
            dr.ellipse([sx - 4, sy - 4, sx + 4, sy + 4], fill=(17, 17, 17))
            if kind in ("TUCK", "SINK") and len(arrow) >= 7:
                # hidden continuation into the pocket (dashed grey)
                hx, hy = T(R(arrow[6]))
                length = math.dist((ex, ey), (hx, hy)) or 1.0
                ux, uy = (hx - ex) / length, (hy - ey) / length
                pos = 0.0
                while pos < length:
                    seglen = min(3.0, length - pos)
                    dr.line([(ex + ux * pos, ey + uy * pos),
                             (ex + ux * (pos + seglen),
                              ey + uy * (pos + seglen))],
                            fill=(102, 102, 102), width=2)
                    pos += seglen + 4.0
        if entry[0] == "TURN_OVER":
            # turn-over symbol: circular arrow in the panel corner
            ccx, ccy, rr = ox + cell - 34, oy + 36, 15
            arc = [(ccx + rr * math.cos(math.radians(-60 + 300 * k / 24)),
                    ccy + rr * math.sin(math.radians(-60 + 300 * k / 24)))
                   for k in range(25)]
            dr.line(arc, fill=(17, 17, 17), width=3)
            ex, ey = arc[-1]
            tx, ty = ex - arc[-3][0], ey - arc[-3][1]
            tn = math.hypot(tx, ty) or 1.0
            tx, ty = tx / tn, ty / tn
            bx, by = ex - tx * 12, ey - ty * 12
            dr.polygon([(ex, ey), (bx - ty * 5.5, by + tx * 5.5),
                        (bx + ty * 5.5, by - tx * 5.5)], fill=(17, 17, 17))
    png = out.with_suffix(".png")
    img.save(png)
    print(f"wrote {png}")
    return vm
