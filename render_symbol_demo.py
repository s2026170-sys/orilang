"""Demo sheet for diagram_symbols: every new symbol on a mock paper
shape, SVG + PNG from the same layout.  Not a real model -- the
shapes are stand-ins so each symbol can be judged on its own.

Run: python3 render_symbol_demo.py [output_stem]
Default output: output/symbols_demo_20251225_v3.svg/.png
Give a new stem for every revision (reused names show stale images).
"""
import math
import pathlib
import sys

import diagram_symbols as ds

CELL = 300
COLS, ROWS = 3, 3
FRONT, FRONT_RGB = "rgb(110,180,225)", (110, 180, 225)
FRONT2, FRONT2_RGB = "rgb(80,150,205)", (80, 150, 205)
BACK, BACK_RGB = "rgb(235,235,235)", (235, 235, 235)

# mock shapes in model coords (sheet 100x100, y up)
DIAMOND = [(50, 95), (95, 50), (50, 5), (5, 50)]            # square base
FLAP_L = [(50, 95), (50, 5), (5, 50)]
FLAP_R = [(50, 95), (95, 50), (50, 5)]
KITE = [(50, 98), (82, 42), (50, 8), (18, 42)]
KITE_FLAP = [(50, 98), (82, 42), (50, 42)]
POCKET = [(15, 15), (85, 15), (50, 80)]
POCKET_IN = [(32, 15), (68, 15), (50, 62)]


def panel_transform(ox, oy, scale=1.55, cx=50, cy=50):
    """Model -> screen like render_svg's T (y flipped), centred."""
    return lambda p: (ox + CELL / 2 + (p[0] - cx) * scale,
                      oy + CELL / 2 + 26 - (p[1] - cy) * scale)


def faces_svg(faces, T):
    out = []
    for poly, fill, _rgb in faces:
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in map(T, poly))
        out.append(f'<polygon points="{pts}" fill="{fill}" stroke="#222" '
                   f'stroke-width="1.6" stroke-linejoin="round"/>')
    return "".join(out)


def faces_png(draw, faces, T):
    for poly, _fill, rgb in faces:
        draw.polygon([T(p) for p in poly], fill=rgb, outline=(34, 34, 34),
                     width=2)


def squash_faces():
    return [(DIAMOND, BACK, BACK_RGB), (FLAP_L, FRONT, FRONT_RGB),
            (FLAP_R, FRONT2, FRONT2_RGB)]


def squash_detail_svg(T):
    """Content redrawn inside the inset: faces + valley crease +
    hidden far edge of the pocket."""
    return (faces_svg(squash_faces(), T)
            + ds.svg_hidden_line((50, 72), (50, 22), transform=T)
            + '<line x1="{:.1f}" y1="{:.1f}" x2="{:.1f}" y2="{:.1f}" '
              'stroke="#2563eb" stroke-width="2" '
              'stroke-dasharray="7,5"/>'.format(*T((28, 50)), *T((72, 50))))


def squash_detail_png(draw, T):
    faces_png(draw, squash_faces(), T)
    ds.png_hidden_line(draw, (50, 72), (50, 22), transform=T)
    a, b = T((28, 50)), T((72, 50))
    for p, q in ds._dash_segments(a, b, [7, 5]):
        draw.line([p, q], fill=(37, 99, 235), width=2)


PANELS = [
    (3, "拡大図：つぶしているところ", None),
    (7, "模型を回す", None),
    (10, "裏返す（回すと区別）", None),
    (11, "同じ工程を繰り返す", None),
    (3, "袋を開く", None),
    (13, "先を引く", None),
    (3, "押してつぶす", None),
    (7, "隠れ線（下の層の縁）", None),
    (16, "できあがり（完成形拡大）", 15),
]


def panel_origin(idx):
    return (idx % COLS) * CELL, (idx // COLS) * CELL


def render_svg_demo():
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{COLS*CELL}" '
             f'height="{ROWS*CELL}" viewBox="0 0 {COLS*CELL} {ROWS*CELL}" '
             f'font-family="Noto Sans CJK JP,sans-serif">',
             '<rect width="100%" height="100%" fill="#fafafa"/>']
    for idx, (num, label, ref) in enumerate(PANELS):
        ox, oy = panel_origin(idx)
        parts.append(f'<rect x="{ox}" y="{oy}" width="{CELL}" height="{CELL}" '
                     f'fill="none" stroke="#dddddd"/>')
        parts.append(ds.svg_step_label((ox + 26, oy + 26), num, label,
                                       max_chars=13, ref=ref))
        T = panel_transform(ox, oy)
        if idx == 0:  # magnified inset over the squash point
            T = panel_transform(ox, oy, scale=1.4, cx=56)
            parts.append(squash_detail_svg(T))
            frag, _mag = ds.svg_magnified_inset(
                (50, 42), 15, (ox + 218, oy + 112), 63, T,
                squash_detail_svg, label="つぶしているところ")
            parts.append(frag)
            parts.append(ds.svg_push_arrow(T((50, 78)), T((50, 52))))
        elif idx == 1:  # rotate in plane; dashed = after 90 deg cw
            rot = lambda p: (50 + (p[1] - 50), 50 - (p[0] - 50))
            dashed = " ".join(f"{x:.1f},{y:.1f}"
                              for x, y in map(T, map(rot, KITE)))
            parts.append(f'<polygon points="{dashed}" fill="none" '
                         f'stroke="#999" stroke-width="1.6" '
                         f'stroke-dasharray="5,4"/>')
            parts.append(faces_svg([(KITE, FRONT, FRONT_RGB),
                                    (KITE_FLAP, FRONT2, FRONT2_RGB)], T))
            parts.append(ds.svg_rotate_symbol((ox + 240, oy + 88), radius=26,
                                              angle_deg=90, direction="cw"))
        elif idx == 2:  # turn over (flip axis), dashed = mirrored
            mir = lambda p: (100 - p[0], p[1])
            dashed = " ".join(f"{x:.1f},{y:.1f}"
                              for x, y in map(T, map(mir, KITE)))
            parts.append(f'<polygon points="{dashed}" fill="none" '
                         f'stroke="#999" stroke-width="1.6" '
                         f'stroke-dasharray="5,4"/>')
            parts.append(faces_svg([(KITE, FRONT, FRONT_RGB),
                                    (KITE_FLAP, BACK, BACK_RGB)], T))
            parts.append(ds.svg_turn_over_symbol((ox + 240, oy + 88),
                                                 radius=24))
        elif idx == 3:  # repeat on the other side
            parts.append(faces_svg([(KITE, BACK, BACK_RGB),
                                    (KITE_FLAP, FRONT, FRONT_RGB)], T))
            parts.append(ds.svg_repeat_symbol((ox + 228, oy + 88), radius=24,
                                              count=2))
        elif idx == 4:  # open pocket
            parts.append(faces_svg([(POCKET, FRONT, FRONT_RGB),
                                    (POCKET_IN, BACK, BACK_RGB)], T))
            parts.append(ds.svg_open_arrows(T((50, 58)), direction_deg=-90,
                                            length=66))
        elif idx == 5:  # pull a point out
            parts.append(faces_svg([(DIAMOND, FRONT, FRONT_RGB),
                                    (FLAP_R, FRONT2, FRONT2_RGB)], T))
            parts.append(ds.svg_pull_arrow(T((50, 30)), T((88, 6))))
        elif idx == 6:  # push / press flat
            parts.append(squash_detail_svg(T))
            parts.append(ds.svg_push_arrow(T((50, 92)), T((50, 58))))
        elif idx == 7:  # hidden edges computed, not hand-placed
            under = [(20, 20), (72, 20), (72, 72), (20, 72)]
            over = [(42, 38), (88, 38), (88, 88), (42, 88)]
            parts.append(faces_svg([(under, FRONT, FRONT_RGB),
                                    (over, BACK, BACK_RGB)], T))
            for a, b in ds.hidden_face_edges([under, over]):
                parts.append(ds.svg_hidden_line(a, b, transform=T))
        elif idx == 8:  # finished model at x2, badge says so
            bird = [(20, 30), (48, 62), (58, 88), (66, 64), (88, 78),
                    (70, 48), (78, 24), (52, 38), (34, 16)]
            parts.append(faces_svg([(bird, FRONT, FRONT_RGB)],
                                   panel_transform(ox, oy, scale=2.1)))
            parts.append(ds.svg_scale_badge((ox + 22, oy + CELL - 30), 2.0))
    parts.append("</svg>")
    return "\n".join(parts)


def render_png_demo(path):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (COLS * CELL, ROWS * CELL), (250, 250, 250))
    draw = ImageDraw.Draw(img)
    for idx, (num, label, ref) in enumerate(PANELS):
        ox, oy = panel_origin(idx)
        draw.rectangle([ox, oy, ox + CELL - 1, oy + CELL - 1],
                       outline=(221, 221, 221))
        ds.png_step_label(draw, (ox + 26, oy + 26), num, label,
                          max_chars=13, ref=ref)
        T = panel_transform(ox, oy)
        if idx == 0:
            T = panel_transform(ox, oy, scale=1.4, cx=56)
            squash_detail_png(draw, T)
            ds.png_magnified_inset(img, draw, (50, 42), 15,
                                   (ox + 218, oy + 112), 63, T,
                                   squash_detail_png,
                                   label="つぶしているところ")
            ds.png_push_arrow(draw, T((50, 78)), T((50, 52)))
        elif idx == 1:
            rot = lambda p: (50 + (p[1] - 50), 50 - (p[0] - 50))
            pts = [T(p) for p in map(rot, KITE)]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                for p, q in ds._dash_segments(a, b, [5, 4]):
                    draw.line([p, q], fill=(153, 153, 153), width=2)
            faces_png(draw, [(KITE, FRONT, FRONT_RGB),
                             (KITE_FLAP, FRONT2, FRONT2_RGB)], T)
            ds.png_rotate_symbol(draw, (ox + 240, oy + 88), radius=26,
                                 angle_deg=90, direction="cw")
        elif idx == 2:
            mir = lambda p: (100 - p[0], p[1])
            pts = [T(p) for p in map(mir, KITE)]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                for p, q in ds._dash_segments(a, b, [5, 4]):
                    draw.line([p, q], fill=(153, 153, 153), width=2)
            faces_png(draw, [(KITE, FRONT, FRONT_RGB),
                             (KITE_FLAP, BACK, BACK_RGB)], T)
            ds.png_turn_over_symbol(draw, (ox + 240, oy + 88), radius=24)
        elif idx == 3:
            faces_png(draw, [(KITE, BACK, BACK_RGB),
                             (KITE_FLAP, FRONT, FRONT_RGB)], T)
            ds.png_repeat_symbol(draw, (ox + 228, oy + 88), radius=24, count=2)
        elif idx == 4:
            faces_png(draw, [(POCKET, FRONT, FRONT_RGB),
                             (POCKET_IN, BACK, BACK_RGB)], T)
            ds.png_open_arrows(draw, T((50, 58)), direction_deg=-90, length=66)
        elif idx == 5:
            faces_png(draw, [(DIAMOND, FRONT, FRONT_RGB),
                             (FLAP_R, FRONT2, FRONT2_RGB)], T)
            ds.png_pull_arrow(draw, T((50, 30)), T((88, 6)))
        elif idx == 6:
            squash_detail_png(draw, T)
            ds.png_push_arrow(draw, T((50, 92)), T((50, 58)))
        elif idx == 7:
            under = [(20, 20), (72, 20), (72, 72), (20, 72)]
            over = [(42, 38), (88, 38), (88, 88), (42, 88)]
            faces_png(draw, [(under, FRONT, FRONT_RGB),
                             (over, BACK, BACK_RGB)], T)
            for a, b in ds.hidden_face_edges([under, over]):
                ds.png_hidden_line(draw, a, b, transform=T)
        elif idx == 8:
            bird = [(20, 30), (48, 62), (58, 88), (66, 64), (88, 78),
                    (70, 48), (78, 24), (52, 38), (34, 16)]
            faces_png(draw, [(bird, FRONT, FRONT_RGB)],
                      panel_transform(ox, oy, scale=2.1))
            ds.png_scale_badge(draw, (ox + 22, oy + CELL - 30), 2.0)
    img.save(path)
    return path


def main():
    stem = sys.argv[1] if len(sys.argv) > 1 else "output/symbols_demo_20251225_v3"
    out = pathlib.Path(stem)
    out.parent.mkdir(parents=True, exist_ok=True)
    svg_path = out.with_suffix(".svg")
    svg_path.write_text(render_svg_demo())
    png_path = render_png_demo(out.with_suffix(".png"))
    print(f"wrote {svg_path} and {png_path}")


if __name__ == "__main__":
    main()
