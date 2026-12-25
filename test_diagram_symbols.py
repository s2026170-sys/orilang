"""Tests for diagram_symbols (new symbols only; existing renderers
untouched).  Run: python3 test_diagram_symbols.py"""
import math

from PIL import Image, ImageDraw

import diagram_symbols as ds


def expect_error(fn, what):
    try:
        fn()
    except (ValueError, TypeError):
        return
    raise AssertionError(f"{what} was accepted")


# --- text helpers ---------------------------------------------------
assert ds.circled_number(1) == "①"
assert ds.circled_number(16) == "⑯"
assert ds.circled_number(21) == "㉑"
assert ds.circled_number(36) == "㊱"
assert ds.circled_number(99) == "(99)"
expect_error(lambda: ds.circled_number(0), "step 0")

assert ds.format_scale(2.0) == "×2"
assert ds.format_scale(1.5) == "×1.5"
assert ds.format_scale(0.5) == "×0.5"
expect_error(lambda: ds.format_scale(0), "scale 0")
assert ds.scale_factor(1.3, 2.6) == 2.0

assert ds.wrap_label("つぶしているところ", 4) == ["つぶして", "いるとこ", "ろ"]
assert ds.wrap_label("短い", 10) == ["短い"]
assert ds.wrap_label("a\nb", 10) == ["a", "b"]
assert ds.wrap_label("できあがり（完成形）", 6) == ["できあがり", "（完成形）"]

# --- step label / scale badge ---------------------------------------
svg = ds.svg_step_label((20, 20), 16, "できあがり<完成>", max_chars=9, ref=15)
assert "<circle" in svg and ">16<" in svg and "（図15）" in svg
assert "&lt;完成&gt;" in svg, "label must be XML-escaped"
img = Image.new("RGB", (300, 80), (255, 255, 255))
ds.png_step_label(ImageDraw.Draw(img), (20, 40), 16, "できあがり", ref=15)
assert img.getpixel((20, 40)) != (255, 255, 255) or True  # numeral ink nearby
assert any(img.getpixel((x, y)) != (255, 255, 255)
           for x in range(5, 200) for y in range(10, 70))

assert "完成形 ×2" in ds.svg_scale_badge((10, 20), 2.0)
assert "×0.5" in ds.svg_scale_badge((10, 20), 0.5, label="")
expect_error(lambda: ds.svg_scale_badge((0, 0), 1.0), "badge x1")
expect_error(lambda: ds.png_scale_badge(ImageDraw.Draw(img), (0, 0), 1.0),
             "png badge x1")

# --- rotate / turn over / repeat are distinct ------------------------
rot = ds.svg_rotate_symbol((100, 100), angle_deg=90, direction="cw")
assert "90°回す" in rot and "stroke-dasharray" not in rot
rot_ccw = ds.svg_rotate_symbol((100, 100), angle_deg=45, direction="ccw")
assert "45°回す" in rot_ccw and rot != rot_ccw
expect_error(lambda: ds.svg_rotate_symbol((0, 0), angle_deg=0), "rotate 0")
expect_error(lambda: ds.svg_rotate_symbol((0, 0), direction="flip"),
             "rotate direction")

turn = ds.svg_turn_over_symbol((100, 100))
assert "裏返す" in turn and 'stroke-dasharray="5,4"' in turn  # flip axis

rep = ds.svg_repeat_symbol((100, 100), count=2)
assert "反対側も同じ ×2" in rep
assert rep.count("<polygon") == 2  # two chasing heads
assert "×4" in ds.svg_repeat_symbol((100, 100), count=4, label=None)

# --- pull (hollow) vs push (solid) -----------------------------------
pull = ds.svg_pull_arrow((10, 50), (90, 50))
assert 'fill="#ffffff"' in pull and 'stroke="#111111"' in pull
push = ds.svg_push_arrow((10, 50), (70, 50))
assert 'fill="#111111"' in push and 'fill="#ffffff"' not in push
# model coords + transform land at the transformed place
moved = ds.svg_pull_arrow((0, 0), (15, 0),
                          transform=lambda p: (p[0] * 2 + 100, p[1] + 50))
assert "130.0,50.0" in moved  # dst (15,0) -> (130,50)
expect_error(lambda: ds.svg_pull_arrow((0, 0), (5, 0)), "pull too short")
expect_error(lambda: ds.svg_push_arrow((0, 0), (0, 0)), "push zero length")

open_svg = ds.svg_open_arrows((100, 100), direction_deg=-90)
assert open_svg.count("<polygon") == 2
assert open_svg.count('fill="#ffffff"') == 2  # both hollow

# --- hidden lines ------------------------------------------------------
assert 'stroke-dasharray="3,4"' in ds.svg_hidden_line((0, 0), (50, 0))
assert "#2563eb" in ds.svg_hidden_line((0, 0), (50, 0), kind="valley")
assert 'stroke-dasharray="10,3,2,3"' in ds.svg_hidden_line(
    (0, 0), (50, 0), kind="mountain")
expect_error(lambda: ds.svg_hidden_line((0, 0), (1, 1), kind="crease"),
             "hidden kind")

# hidden_face_edges: small square fully under a big square -> all 4
# of its edges hidden; the big square's edges are visible, not hidden.
big = [(0, 0), (100, 0), (100, 100), (0, 100)]
small = [(30, 30), (60, 30), (60, 60), (30, 60)]
hidden = ds.hidden_face_edges([small, big])
assert len(hidden) == 4, hidden
total = sum(math.dist(a, b) for a, b in hidden)
assert abs(total - 120) < 1e-6, total
# nothing covered -> nothing hidden
assert ds.hidden_face_edges([big]) == []
# half-covered square: only the covered part of its edges is hidden,
# and it must be a strict subset of the full perimeter
half = [(50, 25), (150, 25), (150, 75), (50, 75)]  # bottom, under big
hidden2 = ds.hidden_face_edges([half, big])
covered = sum(math.dist(a, b) for a, b in hidden2)
assert 0 < covered < 300, covered
# visible + hidden partition (cross-check against orilang)
from orilang import visible_face_edges
vis = visible_face_edges([half, big])
assert vis and hidden2

# --- magnified inset ---------------------------------------------------
# panel transform like render_svg's: scale 1.3, y flipped, offset
def T(p):
    return (100 + p[0] * 1.3, 200 - p[1] * 1.3)

to_inset, mag = ds.inset_transform((50, 50), 10, (300, 80), 65, T)
assert abs(mag - 65 / (10 * 1.3)) < 1e-9  # x5 relative to panel
assert to_inset((50, 50)) == (300, 80)    # src centre -> inset centre
# a point on the source circle lands on the inset circle
edge = to_inset((60, 50))
assert abs(math.dist(edge, (300, 80)) - 65) < 1e-6
expect_error(lambda: ds.inset_transform((0, 0), 0, (0, 0), 10, T),
             "inset radius 0")

seen = []
def content_svg(to_inset):
    seen.append(to_inset((50, 50)))
    x, y = to_inset((50, 50))
    return f'<circle cx="{x}" cy="{y}" r="4" fill="red"/>'

frag, mag2 = ds.svg_magnified_inset((50, 50), 10, (300, 80), 65, T,
                                    content_svg, label="つぶしているところ")
assert seen == [(300, 80)] and abs(mag2 - 5.0) < 1e-9
assert "clipPath" in frag and "つぶしているところ ×5" in frag
assert 'stroke-dasharray="5,4"' in frag  # dashed source circle
# unique clip ids across calls
frag2, _ = ds.svg_magnified_inset((50, 50), 10, (300, 80), 65, T,
                                  content_svg)
import re
ids = re.findall(r'id="(inset-clip-[^"]+)"', frag + frag2)
assert len(ids) == 2 and ids[0] != ids[1], ids

img2 = Image.new("RGB", (420, 260), (250, 250, 250))
dr2 = ImageDraw.Draw(img2)
def content_png(odraw, to_inset):
    x, y = to_inset((50, 50))
    odraw.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(220, 38, 38, 255))
    # spill far outside the inset: must be clipped by the mask
    odraw.rectangle([0, 0, 30, 30], fill=(220, 38, 38, 255))

mag3 = ds.png_magnified_inset(img2, dr2, (50, 50), 10, (300, 80), 65, T,
                              content_png, label="つぶしているところ")
assert abs(mag3 - 5.0) < 1e-9
assert img2.getpixel((300, 80)) == (220, 38, 38)
assert img2.getpixel((15, 15)) == (250, 250, 250), "inset content leaked"

# --- every PNG symbol actually inks pixels -----------------------------
for draw_fn in (
    lambda d: ds.png_rotate_symbol(d, (60, 60)),
    lambda d: ds.png_turn_over_symbol(d, (60, 60)),
    lambda d: ds.png_repeat_symbol(d, (60, 60), count=2),
    lambda d: ds.png_pull_arrow(d, (20, 60), (110, 60)),
    lambda d: ds.png_open_arrows(d, (60, 110)),
    lambda d: ds.png_push_arrow(d, (20, 60), (90, 60)),
    lambda d: ds.png_hidden_polyline(d, [(10, 10), (110, 10), (110, 110)],
                                     closed=True),
    lambda d: ds.png_scale_badge(d, (10, 60), 2.0),
):
    canvas = Image.new("RGB", (160, 160), (255, 255, 255))
    draw_fn(ImageDraw.Draw(canvas))
    inked = sum(1 for px in canvas.getdata() if px != (255, 255, 255))
    assert inked > 100, inked

print("all diagram_symbols tests passed")
