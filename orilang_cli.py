"""orilang command line interface.

  orilang run FILE.ori2 [--svg OUT] [--png OUT] [--no-validate]
  orilang validate FILE.ori2 [FILE.ori2 ...]
  orilang render FILE.ori2 [--svg OUT] [--png OUT]
  orilang export-fold FILE.ori2 OUT.fold
  orilang import-fold IN.fold [--svg OUT] [--png OUT]
  orilang FILE.ori2            (same as `run`)

`run`/`render`/`export-fold` validate the diagram first and
refuse to produce output for an invalid one, unless
--no-validate is given.  Exit status: 0 = OK, 1 = the program
or diagram is invalid, 2 = usage / I/O / missing optional
dependency (PNG rendering needs Pillow: pip install 'orilang[png]').
"""
from __future__ import annotations

import argparse
import math
import pathlib
import sys

from orilang import (DIAGRAM_EDGE_STYLE, diagram_edges,
                     render_svg, shade_fill)
from validate import (clip_segment_to_poly, panel_records,
                      validate_panels, validate_state)

COMMANDS = ("run", "validate", "render", "export-fold", "import-fold")


def _read(path):
    return pathlib.Path(path).read_text(encoding="utf-8")


def _load_program(path, validate=True):
    """Run a .ori2 program; return the VM, or None after printing
    why not (validation problems or the execution error)."""
    src = _read(path)
    try:
        panels, vm = panel_records(src)
    except Exception as e:
        print(f"execution failed: {path}: {e}")
        return None
    if validate:
        problems = validate_panels(panels, vm)
        if problems:
            print(f"INVALID diagram: {path}")
            for p in problems:
                print(" -", p)
            return None
    return vm


def _write_svg(history, out, cols, rotate):
    pathlib.Path(out).write_text(
        render_svg(history, cols=cols, rotate_deg=rotate),
        encoding="utf-8")
    print(f"wrote {out} ({len(history)} panels)")


def _dashed(draw, p, q, fill, width=2, dash=(6, 4)):
    length = math.dist(p, q)
    if length < 1e-9:
        return
    ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
    t, on = 0.0, True
    while t < length:
        step = dash[0] if on else dash[1]
        t2 = min(length, t + step)
        if on:
            draw.line([(p[0] + ux * t, p[1] + uy * t),
                       (p[0] + ux * t2, p[1] + uy * t2)],
                      fill=fill, width=width)
        t, on = t2, not on


def _write_png(history, out, cols, rotate, cell=240):
    """Raster version of render_svg's panel grid: visible pieces
    shaded by local layer depth, valley/mountain creases dashed,
    dot-tail/triangle-head arrows, turn-over symbol.  One fixed
    scale for every panel, same as the SVG."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("PNG rendering needs Pillow: pip install 'orilang[png]'",
              file=sys.stderr)
        return False
    from layer_order import visible_pieces

    rows = math.ceil(len(history) / cols) or 1
    img = Image.new("RGB", (cols * cell, rows * cell), (250, 250, 250))
    draw = ImageDraw.Draw(img)
    scale = (cell - 56) / 141.4213562373095
    th = math.radians(rotate)
    ct, st = math.cos(th), math.sin(th)

    def R(p):
        x, y = p[0] - 50.0, p[1] - 50.0
        return (x * ct - y * st, x * st + y * ct)

    for idx, entry in enumerate(history):
        name, state = entry[0], entry[1]
        arrow = entry[2] if len(entry) > 2 else None
        ox, oy = (idx % cols) * cell, (idx // cols) * cell
        polys = [layer.poly for layer in state.layers]
        allpts = [R(pt) for poly in polys for pt in poly]
        cx = (min(p[0] for p in allpts) + max(p[0] for p in allpts)) / 2
        cy = (min(p[1] for p in allpts) + max(p[1] for p in allpts)) / 2

        def T(p, ox=ox, oy=oy, cx=cx, cy=cy):
            return (ox + cell / 2 + (p[0] - cx) * scale,
                    oy + cell / 2 + 14 - (p[1] - cy) * scale)

        draw.text((ox + 10, oy + 8), f"{idx + 1}. {name}", fill=(0, 0, 0))
        # fills only; boundaries once, classified (diagram_edges)
        for i, piece, depth, _below in visible_pieces(polys, state.relations):
            pts = [T(R(pt)) for pt in piece]
            fill = shade_fill(state.layers[i].side, depth)
            draw.polygon(pts, fill=fill, outline=fill)
        for a, b, kind in diagram_edges(
                polys, [layer.side for layer in state.layers],
                state.relations, scale=scale):
            color, width = DIAGRAM_EDGE_STYLE[kind]
            rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)) \
                if len(color) == 7 else tuple(
                    int(color[i] * 2, 16) for i in (1, 2, 3))
            draw.line([T(R(a)), T(R(b))], fill=rgb,
                      width=max(1, round(width)))
        arrows = arrow if isinstance(arrow, list) else ([arrow] if arrow else [])
        for a in arrows:
            src, dst, kind = a[0], a[1], a[2]
            crease_kind = a[8] if len(a) >= 9 else kind
            color = (37, 99, 235) if crease_kind == "VALLEY" else (220, 38, 38)
            dash = (6, 4) if crease_kind == "VALLEY" else (10, 3)
            if len(a) >= 5:
                p, q = a[3], a[4]
            else:
                mx, my = (src[0] + dst[0]) / 2, (src[1] + dst[1]) / 2
                dx, dy = dst[0] - src[0], dst[1] - src[1]
                norm = math.hypot(dx, dy) or 1.0
                ux, uy = -dy / norm, dx / norm
                p = (mx - 1000 * ux, my - 1000 * uy)
                q = (mx + 1000 * ux, my + 1000 * uy)
            drawn = set()
            for poly in polys:
                seg = clip_segment_to_poly(p, q, poly)
                if not seg or math.dist(*seg) < 1e-9:
                    continue
                key = tuple(sorted((tuple(round(c, 6) for c in seg[0]),
                                    tuple(round(c, 6) for c in seg[1]))))
                if key in drawn:
                    continue
                drawn.add(key)
                _dashed(draw, T(R(seg[0])), T(R(seg[1])), color, 2, dash)
            if kind == "CREASE":
                # crease-only annotation (precrease_line)
                continue
            # curved arrow, dot tail, triangular head (as render_svg)
            rs, rd = R(src), R(dst)
            gc = (sum(pt[0] for pt in allpts) / len(allpts),
                  sum(pt[1] for pt in allpts) / len(allpts))
            mxr, myr = (rs[0] + rd[0]) / 2, (rs[1] + rd[1]) / 2
            ddx, ddy = rd[0] - rs[0], rd[1] - rs[1]
            nn = math.hypot(ddx, ddy) or 1.0
            px, py = -ddy / nn, ddx / nn
            off = 0.22 * nn
            cand = [(mxr + px * off, myr + py * off),
                    (mxr - px * off, myr - py * off)]
            bend = a[5] if len(a) >= 6 else 1
            ctrl = (min if bend >= 0 else max)(
                cand, key=lambda c: math.dist(c, gc))
            s_pt, e_pt, c_pt = T(rs), T(rd), T(ctrl)
            curve = []
            for k in range(25):
                t = k / 24
                curve.append(((1 - t) ** 2 * s_pt[0]
                              + 2 * (1 - t) * t * c_pt[0] + t * t * e_pt[0],
                              (1 - t) ** 2 * s_pt[1]
                              + 2 * (1 - t) * t * c_pt[1] + t * t * e_pt[1]))
            draw.line(curve, fill=(17, 17, 17), width=2)
            tx, ty = e_pt[0] - c_pt[0], e_pt[1] - c_pt[1]
            tn = math.hypot(tx, ty) or 1.0
            tx, ty = tx / tn, ty / tn
            bx, by = e_pt[0] - tx * 13, e_pt[1] - ty * 13
            draw.polygon([e_pt, (bx - ty * 5.5, by + tx * 5.5),
                          (bx + ty * 5.5, by - tx * 5.5)], fill=(17, 17, 17))
            draw.ellipse([s_pt[0] - 3.5, s_pt[1] - 3.5,
                          s_pt[0] + 3.5, s_pt[1] + 3.5], fill=(17, 17, 17))
            if kind in ("TUCK", "SINK") and len(a) >= 7:
                _dashed(draw, e_pt, T(R(a[6])), (102, 102, 102), 2, (3, 4))
        if name == "TURN_OVER":
            ccx, ccy, rr = ox + cell - 34, oy + 36, 15
            arc = [(ccx + rr * math.cos(math.radians(-60 + 300 * k / 24)),
                    ccy + rr * math.sin(math.radians(-60 + 300 * k / 24)))
                   for k in range(25)]
            draw.line(arc, fill=(17, 17, 17), width=3)
            ex, ey = arc[-1]
            tx, ty = ex - arc[-3][0], ey - arc[-3][1]
            tn = math.hypot(tx, ty) or 1.0
            tx, ty = tx / tn, ty / tn
            bx, by = ex - tx * 12, ey - ty * 12
            draw.polygon([(ex, ey), (bx - ty * 5, by + tx * 5),
                          (bx + ty * 5, by - tx * 5)], fill=(17, 17, 17))
    img.save(out)
    print(f"wrote {out} ({len(history)} panels)")
    return True


def _render(history, args):
    ok = True
    if args.svg:
        _write_svg(history, args.svg, args.cols, args.rotate)
    if args.png:
        ok = _write_png(history, args.png, args.cols, args.rotate) and ok
    return 0 if ok else 2


def _add_render_args(parser):
    parser.add_argument("--svg", metavar="OUT", help="write SVG diagram")
    parser.add_argument("--png", metavar="OUT",
                        help="write PNG diagram (needs Pillow)")
    parser.add_argument("--cols", type=int, default=3,
                        help="panels per row (default 3)")
    parser.add_argument("--rotate", type=float, default=0.0,
                        help="display rotation in degrees (default 0)")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in COMMANDS and not argv[0].startswith("-"):
        argv = ["run"] + argv
    parser = argparse.ArgumentParser(
        prog="orilang",
        description="OriLang: executable, validated origami diagrams")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="execute a .ori2 program")
    p.add_argument("file")
    p.add_argument("--no-validate", action="store_true",
                   help="skip diagram validation")
    p.add_argument("--check-creases", action="store_true",
                   help="also report Maekawa/Kawasaki/layer checks "
                        "on the final state")
    _add_render_args(p)

    p = sub.add_parser("validate", help="validate .ori2 diagrams")
    p.add_argument("files", nargs="+")

    p = sub.add_parser("render", help="validate and render a diagram")
    p.add_argument("file")
    p.add_argument("--no-validate", action="store_true",
                   help="skip diagram validation")
    _add_render_args(p)

    p = sub.add_parser("export-fold",
                       help="run a program, write final state as FOLD")
    p.add_argument("file")
    p.add_argument("out")
    p.add_argument("--no-validate", action="store_true",
                   help="skip diagram validation")

    p = sub.add_parser("import-fold",
                       help="read a FOLD file, check and summarise it")
    p.add_argument("file")
    _add_render_args(p)

    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            status = 0
            for path in args.files:
                try:
                    panels, vm = panel_records(_read(path))
                    problems = validate_panels(panels, vm)
                except Exception as e:
                    problems = [f"execution failed: {e}"]
                if problems:
                    status = 1
                    print(f"INVALID diagram: {path}")
                    for prob in problems:
                        print(" -", prob)
                else:
                    print(f"diagram OK: {path} ({len(panels)} panels)")
            return status

        if args.command in ("run", "render"):
            vm = _load_program(args.file, validate=not args.no_validate)
            if vm is None:
                return 1
            if args.command == "render" and not (args.svg or args.png):
                args.svg = str(pathlib.Path(args.file).with_suffix(".svg"))
            status = _render(vm.history, args)
            print(f"OK {args.file}: {len(vm.history)} panels, "
                  f"{len(vm.state.faces)} faces")
            if getattr(args, "check_creases", False):
                from crease_check import check_state
                bad = {k: v for k, v in check_state(vm.state).items() if v}
                if bad:
                    for kind, violations in bad.items():
                        for v in violations:
                            print(f"crease check {kind}: {v}")
                    return 1
                print("crease checks: clean")
            return status

        if args.command == "export-fold":
            vm = _load_program(args.file, validate=not args.no_validate)
            if vm is None:
                return 1
            from fold_io import write_fold
            write_fold(vm.state, args.out,
                       title=pathlib.Path(args.file).stem)
            print(f"wrote {args.out} ({len(vm.state.faces)} faces)")
            return 0

        if args.command == "import-fold":
            from fold_io import read_fold_state
            state = read_fold_state(args.file)
            problems = validate_state(
                state.faces, paper_area=state.width * state.height,
                state=state)
            if problems:
                print(f"INVALID folded state: {args.file}")
                for prob in problems:
                    print(" -", prob)
                return 1
            print(f"FOLD OK: {args.file} ({len(state.faces)} faces, "
                  f"sheet {state.width:g}x{state.height:g})")
            return _render([("FOLD", state.to_layers(), None)], args)
    except OSError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
