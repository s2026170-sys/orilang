"""Render + validate the crane square-base diagram (reference 1-6).

Usage: python3 render_crane.py [output.svg]
Writes the SVG and a same-name PNG preview (drawn with PIL from the
same geometry/transform, for visual inspection).  Refuses to render
if the validator finds a problem.
"""
import math
import pathlib
import sys

from compiler import run_source
from orilang import render_svg
from test_crane_squarebase import OUTLINES
from validate import validate_source

LABELS = [
    "1. fold in half",
    "2. fold in half",
    "3. open pocket, squash",
    "4. first squash done",
    "5. turn over, squash other",
    "6. square base done",
]


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "output/crane_squarebase.svg")
    src = pathlib.Path("examples/crane.ori2").read_text()
    problems = validate_source(src, outlines=OUTLINES)
    if problems:
        print("INVALID diagram, not rendering:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    vm = run_source(src)
    svg = render_svg(vm.history, cols=3, cell=240, rotate_deg=45,
                     labels=LABELS)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg)
    print(f"wrote {out} (validator: OK, fixed scale, +45deg display)")

    # PNG preview with the same transform as render_svg
    from PIL import Image, ImageDraw
    cell, cols = 240, 3
    rows = math.ceil(len(vm.history) / cols)
    scale = (cell - 56) / 141.4213562373095
    img = Image.new("RGB", (cols * cell, rows * cell), (250, 250, 250))
    dr = ImageDraw.Draw(img)
    th = math.radians(45)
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

        dr.text((ox + 14, oy + 10), LABELS[idx], fill=(0, 0, 0))
        n = len(state.layers)
        for i, layer in enumerate(state.layers):
            depth = i / max(1, n - 1)
            if layer.side == "FRONT":
                fill = (int(70 + 65 * depth), int(140 + 66 * depth),
                        int(190 + 45 * depth))
            else:
                v = int(205 + 45 * depth)
                fill = (v, v, v)
            dr.polygon([T(p) for p in polys[i]], fill=fill, outline=(34, 34, 34))
            if i < n - 1:
                screen = [T(p) for p in polys[i]]
                gx = sum(pt[0] for pt in screen)/len(screen)
                gy = sum(pt[1] for pt in screen)/len(screen)
                inset = []
                for x, y in screen:
                    d = math.hypot(gx-x, gy-y) or 1.0
                    inset.append((x + (gx-x)/d*4.0, y + (gy-y)/d*4.0))
                dr.polygon(inset, outline=(68, 68, 68))
        if arrow:
            srcp, dstp, _kind = arrow
            # crease clipped per face (same rule as the SVG renderer)
            from orilang import _clip_segment_convex
            mx, my = (srcp[0] + dstp[0]) / 2, (srcp[1] + dstp[1]) / 2
            dx, dy = dstp[0] - srcp[0], dstp[1] - srcp[1]
            norm = math.hypot(dx, dy) or 1.0
            ux, uy = -dy / norm, dx / norm
            p = (mx - 1000 * ux, my - 1000 * uy)
            q = (mx + 1000 * ux, my + 1000 * uy)
            for layer in state.layers:
                seg = _clip_segment_convex(p, q, layer.poly)
                if seg and math.dist(*seg) > 1e-9:
                    dr.line([T(R(seg[0])), T(R(seg[1]))],
                            fill=(37, 99, 235), width=2)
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
            ctrl = min(cand, key=lambda c: math.dist(c, gc))
            pts = []
            for k in range(33):
                t = k / 32
                x = (1 - t) ** 2 * rs[0] + 2 * (1 - t) * t * ctrl[0] + t ** 2 * rd[0]
                y = (1 - t) ** 2 * rs[1] + 2 * (1 - t) * t * ctrl[1] + t ** 2 * rd[1]
                pts.append(T((x, y)))
            dr.line(pts, fill=(17, 17, 17), width=3)
            ex, ey = pts[-1]
            dr.ellipse([ex - 5, ey - 5, ex + 5, ey + 5], fill=(17, 17, 17))
            sx, sy = pts[0]
            dr.ellipse([sx - 4, sy - 4, sx + 4, sy + 4], fill=(17, 17, 17))
    png = out.with_suffix(".png")
    img.save(png)
    print(f"wrote {png}")


if __name__ == "__main__":
    main()
