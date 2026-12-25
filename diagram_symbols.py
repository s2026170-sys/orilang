"""Origami diagram symbols missing from orilang.render_svg /
diagram_render: magnified inset, rotate-in-plane, repeat, open/pull
(hollow) and push (solid) arrows, hidden lines, per-panel scale
badge, and circled step numbers with Japanese labels.

Design (so the parent can integrate without rewriting either
renderer):

* Every symbol exists twice with the same geometry:
  ``svg_*`` returns an SVG fragment string (no <svg> wrapper, no
  <defs> except the inset's own clipPath), and ``png_*`` draws on a
  PIL ``ImageDraw`` (the inset also needs the ``Image`` to paste a
  circular mask).  Shared point/arc/dash helpers below feed both, so
  the SVG and the PNG preview cannot drift apart the way the
  hand-duplicated turn-over symbol in diagram_render.py could.
* Coordinates are *screen* points (pixels in the panel grid) unless
  a ``transform`` callable is passed, in which case the points are
  model coordinates and ``transform`` maps them to screen.  In
  render_svg the caller passes ``lambda p: T(R(p))``; in
  diagram_render the same composition exists as ``T(R(...))``.
  Sizes (radius, width, font) are always screen pixels.
* Nothing here knows about panels, history or the VM.  The caller
  decides *where* a symbol goes and *when* (e.g. rotate symbol on
  the panel before a reorient(), scale badge only on a panel whose
  scale differs from the fixed diagram scale).

Conventions (documented here because the reference diagrams use
them implicitly; keep them consistent across panels):

* 開く / 引く (open a pocket, pull a point out): hollow (white
  filled, black outline) fat arrow.  It must not be confused with
  the ordinary fold arrow (thin shaft, dot tail, filled head).
* 押す (push / press flat, e.g. squash): solid black fat, short
  arrow, optionally with motion ticks behind the tail.
* 回す (rotate the model in the plane, reorient): arc arrow around
  a centre with the angle labelled, e.g. "90°回す".  This is NOT
  裏返す (turn over), which flips around an axis; ``*_turn_over_symbol``
  draws that one too (dashed flip axis + arc over it) so the two
  can be told apart and the duplicated corner symbol in
  orilang/diagram_render can be replaced by one implementation.
* 繰り返し (repeat the same step, e.g. on the other side): two
  arc arrows chasing each other, with a "×n" / label pill.
* 隠れ線 (hidden edge/crease under covering layers): grey dashed
  (3,4), matching the existing TUCK hidden continuation.  A hidden
  valley/mountain crease keeps its blue/red colour but thinner.
* 倍率: a panel drawn at a different scale from the rest of the
  diagram (typically only the finished model) carries a pill badge
  "完成形 ×2" etc.  Unlabelled scale changes are what the
  validator/skill forbids; the badge is the label.
* 工程番号: circled number drawn as circle + numeral (not the
  ①.. unicode glyphs, whose size/availability varies by font),
  followed by the Japanese label, wrapped by character count.
"""
import itertools
import math
from dataclasses import dataclass
from xml.sax.saxutils import escape as _xml_escape

__all__ = [
    "SymbolStyle", "DEFAULT_STYLE",
    "circled_number", "format_scale", "scale_factor",
    "wrap_label", "estimate_text_width", "get_font",
    "hidden_face_edges",
    "svg_step_label", "png_step_label",
    "svg_scale_badge", "png_scale_badge",
    "svg_rotate_symbol", "png_rotate_symbol",
    "svg_turn_over_symbol", "png_turn_over_symbol",
    "svg_repeat_symbol", "png_repeat_symbol",
    "svg_pull_arrow", "png_pull_arrow",
    "svg_open_arrows", "png_open_arrows",
    "svg_push_arrow", "png_push_arrow",
    "svg_hidden_line", "png_hidden_line",
    "svg_hidden_polyline", "png_hidden_polyline",
    "inset_transform", "svg_magnified_inset", "png_magnified_inset",
]

Point = tuple  # (x, y)


@dataclass(frozen=True)
class SymbolStyle:
    ink: str = "#111111"
    ink_rgb: tuple = (17, 17, 17)
    paper: str = "#ffffff"
    paper_rgb: tuple = (255, 255, 255)
    hidden: str = "#666666"
    hidden_rgb: tuple = (102, 102, 102)
    valley: str = "#2563eb"
    valley_rgb: tuple = (37, 99, 235)
    mountain: str = "#dc2626"
    mountain_rgb: tuple = (220, 38, 38)
    font_family: str = "Noto Sans CJK JP,sans-serif"
    font_size: float = 14.0
    stroke_width: float = 2.6


DEFAULT_STYLE = SymbolStyle()
_clip_counter = itertools.count(1)


# ------------------------------------------------------------------
# small shared geometry
# ------------------------------------------------------------------

def _pt(p, transform):
    q = transform(p) if transform is not None else p
    return (float(q[0]), float(q[1]))


def _unit(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    if n < 1e-9:
        raise ValueError(f"zero-length direction {a} -> {b}")
    return (dx / n, dy / n), n


def _arc_points(center, radius, start_deg, sweep_deg, steps=None):
    """Screen-space arc.  Angles are screen angles (y down), so a
    positive sweep goes clockwise as seen by the reader."""
    if radius <= 0:
        raise ValueError("radius must be positive")
    if steps is None:
        steps = max(8, int(abs(sweep_deg) / 6))
    return [
        (center[0] + radius * math.cos(math.radians(start_deg + sweep_deg * k / steps)),
         center[1] + radius * math.sin(math.radians(start_deg + sweep_deg * k / steps)))
        for k in range(steps + 1)
    ]


def _arrowhead(tip, tangent, length=12.0, half_width=5.5):
    """Filled-triangle head polygon, same proportions as render_svg."""
    tx, ty = tangent
    bx, by = tip[0] - tx * length, tip[1] - ty * length
    return [tip, (bx - ty * half_width, by + tx * half_width),
            (bx + ty * half_width, by - tx * half_width)]


def _head_tangent(pts):
    (tx, ty), _ = _unit(pts[-3], pts[-1])
    return (tx, ty)


def _fat_arrow_polygon(src, dst, shaft_half, head_half, head_len):
    """Outline of a fat straight arrow src->dst (hollow or solid)."""
    (ux, uy), length = _unit(src, dst)
    if length <= head_len:
        raise ValueError("arrow shorter than its head; lengthen it or shrink head_len")
    px, py = -uy, ux
    neck = (dst[0] - ux * head_len, dst[1] - uy * head_len)
    return [
        (src[0] + px * shaft_half, src[1] + py * shaft_half),
        (neck[0] + px * shaft_half, neck[1] + py * shaft_half),
        (neck[0] + px * head_half, neck[1] + py * head_half),
        dst,
        (neck[0] - px * head_half, neck[1] - py * head_half),
        (neck[0] - px * shaft_half, neck[1] - py * shaft_half),
        (src[0] - px * shaft_half, src[1] - py * shaft_half),
    ]


def _dash_segments(a, b, pattern):
    """Yield visible (p, q) sub-segments of a-b for a dash pattern
    like [3, 4] (on, off) or [10, 3, 2, 3] (dash-dot)."""
    (ux, uy), length = _unit(a, b)
    pos, i = 0.0, 0
    while pos < length:
        seg = min(pattern[i % len(pattern)], length - pos)
        if i % 2 == 0 and seg > 0:
            yield ((a[0] + ux * pos, a[1] + uy * pos),
                   (a[0] + ux * (pos + seg), a[1] + uy * (pos + seg)))
        pos += seg
        i += 1


def _fmt(p):
    return f"{p[0]:.1f},{p[1]:.1f}"


def _svg_polyline(pts, style, width=None, color=None, dash=None, fill="none"):
    d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<path d="{d}" fill="{fill}" stroke="{color or style.ink}" '
            f'stroke-width="{width or style.stroke_width}" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash_attr}/>')


def _svg_polygon(pts, fill, stroke=None, width=1.0):
    points = " ".join(_fmt(p) for p in pts)
    stroke_attr = (f' stroke="{stroke}" stroke-width="{width}" '
                   f'stroke-linejoin="round"') if stroke else ""
    return f'<polygon points="{points}" fill="{fill}"{stroke_attr}/>'


def _svg_text(pos, text, style, size=None, anchor="start", bold=False,
              fill=None):
    weight = ' font-weight="bold"' if bold else ""
    return (f'<text x="{pos[0]:.1f}" y="{pos[1]:.1f}" '
            f'font-family="{style.font_family}" '
            f'font-size="{size or style.font_size}" text-anchor="{anchor}"'
            f'{weight} fill="{fill or style.ink}">{_xml_escape(text)}</text>')


def _svg_pill(pos, text, style, size=None, anchor="start"):
    """Rounded label pill; pos is its left-centre (anchor=start) or
    centre (anchor=middle).  Returns (fragment, width, height)."""
    size = size or style.font_size
    w = estimate_text_width(text, size) + 16
    h = size + 10
    x = pos[0] - w / 2 if anchor == "middle" else pos[0]
    frag = (f'<rect x="{x:.1f}" y="{pos[1] - h / 2:.1f}" width="{w:.1f}" '
            f'height="{h:.1f}" rx="{h / 2:.1f}" fill="{style.paper}" '
            f'stroke="{style.ink}" stroke-width="1.6"/>'
            + _svg_text((x + w / 2, pos[1] + size * 0.36), text, style,
                        size=size, anchor="middle", bold=True))
    return frag, w, h


_FONT_PATHS = (
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", True),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", False),
)
_font_cache = {}


def get_font(size, bold=False):
    """PIL CJK font at size, or None (PIL default, Latin only)."""
    key = (int(round(size)), bold)
    if key in _font_cache:
        return _font_cache[key]
    font = None
    from PIL import ImageFont
    for path, is_bold in sorted(_FONT_PATHS, key=lambda t: t[1] != bold):
        try:
            font = ImageFont.truetype(path, key[0])
            break
        except OSError:
            continue
    _font_cache[key] = font
    return font


def _png_text(draw, pos, text, style, size=None, anchor="la", bold=False,
              fill=None):
    draw.text(pos, text, fill=fill or style.ink_rgb,
              font=get_font(size or style.font_size, bold), anchor=anchor)


def _png_pill(draw, pos, text, style, size=None, anchor="start"):
    size = size or style.font_size
    w = estimate_text_width(text, size) + 16
    h = size + 10
    x = pos[0] - w / 2 if anchor == "middle" else pos[0]
    draw.rounded_rectangle([x, pos[1] - h / 2, x + w, pos[1] + h / 2],
                           radius=h / 2, fill=style.paper_rgb,
                           outline=style.ink_rgb, width=2)
    _png_text(draw, (x + w / 2, pos[1]), text, style, size=size,
              anchor="mm", bold=True)
    return w, h


def _png_dashed(draw, a, b, pattern, fill, width=2):
    for p, q in _dash_segments(a, b, pattern):
        draw.line([p, q], fill=fill, width=width)


# ------------------------------------------------------------------
# text helpers: circled numbers, scale, wrapping
# ------------------------------------------------------------------

_CIRCLED_RANGES = ((1, 0x2460), (21, 0x3251), (36, 0x32B1))  # ① ㉑ ㊱


def circled_number(n):
    """Unicode circled numeral for plain-text contexts (labels in
    logs, alt text).  For drawing, svg/png_step_label draw the
    circle themselves so 2-digit numbers stay legible."""
    if not isinstance(n, int) or n < 1:
        raise ValueError(f"step number must be a positive int, got {n!r}")
    for start, base in reversed(_CIRCLED_RANGES):
        if start <= n < start + 20:
            return chr(base + n - start)
    return f"({n})"


def format_scale(factor):
    """1.5 -> '×1.5', 2.0 -> '×2', 0.5 -> '×0.5'."""
    if factor <= 0:
        raise ValueError(f"scale factor must be positive, got {factor}")
    text = f"{factor:.2f}".rstrip("0").rstrip(".")
    return f"×{text}"


def scale_factor(base_scale, panel_scale):
    """Factor to badge on a panel drawn at panel_scale when the rest
    of the diagram uses base_scale (render_svg's fixed scale)."""
    if base_scale <= 0 or panel_scale <= 0:
        raise ValueError("scales must be positive")
    return panel_scale / base_scale


def wrap_label(text, max_chars):
    """Wrap a Japanese label by character count (no spaces to break
    on).  ASCII runs are kept whole when they fit on a line."""
    if max_chars < 1:
        raise ValueError("max_chars must be >= 1")
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        # kinsoku: never start a line with closing punctuation,
        # never end one with an opening bracket
        if len(cur) >= max_chars and ch not in "）」』、。・ー" and not (
                cur and cur[-1].isascii() and ch.isascii() and ch != " "):
            if cur and cur[-1] in "（「『" and len(cur) > 1:
                lines.append(cur[:-1].rstrip())
                cur = cur[-1] + ch
            else:
                lines.append(cur.rstrip())
                cur = "" if ch == " " else ch
        else:
            cur += ch
    if cur or not lines:
        lines.append(cur)
    return lines


def estimate_text_width(text, size):
    """Rough advance width: full-width glyphs ~1em, ASCII ~0.55em.
    Only used to size pills / reserve label space, never to clip."""
    return sum(size if ord(ch) > 0x2E7F else size * 0.55 for ch in text)


# ------------------------------------------------------------------
# step label: circled number + Japanese text
# ------------------------------------------------------------------

def _step_label_layout(pos, number, text, style, size, max_chars, ref):
    if not isinstance(number, int) or number < 1:
        raise ValueError(f"step number must be a positive int, got {number!r}")
    size = size or style.font_size
    r = max(11.0, size * 0.85, estimate_text_width(str(number), size) / 2 + 5)
    lines = wrap_label(text, max_chars) if max_chars else [text]
    if ref is not None:  # keep （図n） whole, appended to the last line
        lines[-1] = f"{lines[-1]}（図{ref}）"
    return r, size, lines


def svg_step_label(pos, number, text, style=DEFAULT_STYLE, size=None,
                   max_chars=None, ref=None):
    """Circled step number at pos (circle centre) + label to its
    right, wrapped to max_chars per line.  ref adds （図n） for the
    reference-diagram step, matching crane_labels' "(ref n)"."""
    r, size, lines = _step_label_layout(pos, number, text, style, size,
                                        max_chars, ref)
    num_size = size if number < 100 else size * 0.8
    parts = [
        f'<circle cx="{pos[0]:.1f}" cy="{pos[1]:.1f}" r="{r:.1f}" '
        f'fill="{style.paper}" stroke="{style.ink}" stroke-width="2"/>',
        _svg_text((pos[0], pos[1] + num_size * 0.36), str(number), style,
                  size=num_size, anchor="middle", bold=True),
    ]
    line_h = size * 1.35
    y0 = pos[1] + size * 0.36 - (len(lines) - 1) * line_h / 2
    for i, line in enumerate(lines):
        parts.append(_svg_text((pos[0] + r + 7, y0 + i * line_h), line,
                               style, size=size, bold=True))
    return "".join(parts)


def png_step_label(draw, pos, number, text, style=DEFAULT_STYLE, size=None,
                   max_chars=None, ref=None):
    r, size, lines = _step_label_layout(pos, number, text, style, size,
                                        max_chars, ref)
    draw.ellipse([pos[0] - r, pos[1] - r, pos[0] + r, pos[1] + r],
                 fill=style.paper_rgb, outline=style.ink_rgb, width=2)
    _png_text(draw, pos, str(number), style,
              size=size if number < 100 else size * 0.8,
              anchor="mm", bold=True)
    line_h = size * 1.35
    y0 = pos[1] - (len(lines) - 1) * line_h / 2
    for i, line in enumerate(lines):
        _png_text(draw, (pos[0] + r + 7, y0 + i * line_h), line, style,
                  size=size, anchor="lm", bold=True)


# ------------------------------------------------------------------
# scale badge (only the finished model drawn bigger, etc.)
# ------------------------------------------------------------------

def svg_scale_badge(pos, factor, style=DEFAULT_STYLE, label="完成形",
                    size=None, anchor="start"):
    """Pill like 「完成形 ×2」.  pos is left-centre (or centre with
    anchor='middle').  Caller must only badge panels whose scale
    really differs; factor == 1 is rejected so a badge cannot lie."""
    if abs(factor - 1.0) < 1e-9:
        raise ValueError("scale badge with factor 1 would be a lie; omit it")
    text = f"{label} {format_scale(factor)}" if label else format_scale(factor)
    frag, _w, _h = _svg_pill(pos, text, style, size=size, anchor=anchor)
    return frag


def png_scale_badge(draw, pos, factor, style=DEFAULT_STYLE, label="完成形",
                    size=None, anchor="start"):
    if abs(factor - 1.0) < 1e-9:
        raise ValueError("scale badge with factor 1 would be a lie; omit it")
    text = f"{label} {format_scale(factor)}" if label else format_scale(factor)
    _png_pill(draw, pos, text, style, size=size, anchor=anchor)


# ------------------------------------------------------------------
# rotate in plane / turn over / repeat
# ------------------------------------------------------------------

def _rotate_geometry(center, radius, angle_deg, direction):
    if direction not in ("cw", "ccw"):
        raise ValueError(f"direction must be 'cw' or 'ccw', got {direction!r}")
    if angle_deg == 0:
        raise ValueError("rotate angle must be non-zero")
    sweep = max(210.0, min(abs(angle_deg), 300.0)) * (1 if direction == "cw" else -1)
    # start at the top, slightly before it, so the head lands near top
    start = -90 - sweep / 2
    return _arc_points(center, radius, start, sweep)


def _rotate_label(angle_deg, label):
    if label is not None:
        return label
    deg = f"{abs(angle_deg):g}°"
    return f"{deg}回す"


def svg_rotate_symbol(center, radius=18, angle_deg=90, direction="cw",
                      style=DEFAULT_STYLE, label=None, label_pos="below"):
    """回す: arc arrow + 「90°回す」.  For reorient() between panels;
    draw it on the panel before the rotation (or in its corner)."""
    pts = _rotate_geometry(center, radius, angle_deg, direction)
    parts = [_svg_polyline(pts, style),
             _svg_polygon(_arrowhead(pts[-1], _head_tangent(pts)), style.ink)]
    text = _rotate_label(angle_deg, label)
    if text:
        y = center[1] + radius + style.font_size + 4
        if label_pos == "center":
            y = center[1] + style.font_size * 0.36
        parts.append(_svg_text((center[0], y), text, style,
                               anchor="middle", bold=True))
    return "".join(parts)


def png_rotate_symbol(draw, center, radius=18, angle_deg=90, direction="cw",
                      style=DEFAULT_STYLE, label=None, label_pos="below"):
    pts = _rotate_geometry(center, radius, angle_deg, direction)
    draw.line(pts, fill=style.ink_rgb, width=3, joint="curve")
    draw.polygon(_arrowhead(pts[-1], _head_tangent(pts)), fill=style.ink_rgb)
    text = _rotate_label(angle_deg, label)
    if text:
        if label_pos == "center":
            _png_text(draw, center, text, style, anchor="mm", bold=True)
        else:
            _png_text(draw, (center[0], center[1] + radius + 4), text,
                      style, anchor="ma", bold=True)


def _turn_over_geometry(center, radius, axis_deg):
    """Dashed flip axis through centre + arc over it (like turning a
    page).  axis_deg is the screen angle of the axis line."""
    a = math.radians(axis_deg)
    axis = [(center[0] - radius * 1.25 * math.cos(a),
             center[1] - radius * 1.25 * math.sin(a)),
            (center[0] + radius * 1.25 * math.cos(a),
             center[1] + radius * 1.25 * math.sin(a))]
    # arc from one side of the axis to the other, over the top
    arc = _arc_points(center, radius, axis_deg + 180, 180)
    return axis, arc


def svg_turn_over_symbol(center, radius=18, axis_deg=0,
                         style=DEFAULT_STYLE, label="裏返す"):
    """裏返す: dashed axis + semicircular arrow over it.  Distinct
    from 回す (no axis, angle labelled).  Replaces the duplicated
    corner arc in orilang.render_svg / diagram_render."""
    axis, arc = _turn_over_geometry(center, radius, axis_deg)
    parts = [_svg_polyline(axis, style, width=1.8, dash="5,4"),
             _svg_polyline(arc, style),
             _svg_polygon(_arrowhead(arc[-1], _head_tangent(arc)), style.ink)]
    if label:
        parts.append(_svg_text(
            (center[0], center[1] + radius + style.font_size + 4), label,
            style, anchor="middle", bold=True))
    return "".join(parts)


def png_turn_over_symbol(draw, center, radius=18, axis_deg=0,
                         style=DEFAULT_STYLE, label="裏返す"):
    axis, arc = _turn_over_geometry(center, radius, axis_deg)
    _png_dashed(draw, axis[0], axis[1], [5, 4], style.ink_rgb, width=2)
    draw.line(arc, fill=style.ink_rgb, width=3, joint="curve")
    draw.polygon(_arrowhead(arc[-1], _head_tangent(arc)), fill=style.ink_rgb)
    if label:
        _png_text(draw, (center[0], center[1] + radius + 4), label, style,
                  anchor="ma", bold=True)


def _repeat_geometry(center, radius):
    """Two 140-degree arcs chasing each other (top arc goes right,
    bottom arc goes left), each with its own head."""
    top = _arc_points(center, radius, 200, 140)    # over the top, cw
    bottom = _arc_points(center, radius, 20, 140)  # under the bottom, cw
    return top, bottom


def svg_repeat_symbol(center, radius=18, count=None, style=DEFAULT_STYLE,
                      label="反対側も同じ"):
    """繰り返し: cycle arrows + pill (「反対側も同じ」 or 「×4」 when
    count is given and label is None)."""
    top, bottom = _repeat_geometry(center, radius)
    parts = []
    for pts in (top, bottom):
        parts.append(_svg_polyline(pts, style))
        parts.append(_svg_polygon(
            _arrowhead(pts[-1], _head_tangent(pts), length=11), style.ink))
    text = label if label is not None else (f"×{count}" if count else "")
    if count and label:
        text = f"{label} ×{count}"
    if text:
        frag, _w, _h = _svg_pill(
            (center[0], center[1] + radius + style.font_size * 1.25), text,
            style, anchor="middle")
        parts.append(frag)
    return "".join(parts)


def png_repeat_symbol(draw, center, radius=18, count=None,
                      style=DEFAULT_STYLE, label="反対側も同じ"):
    top, bottom = _repeat_geometry(center, radius)
    for pts in (top, bottom):
        draw.line(pts, fill=style.ink_rgb, width=3, joint="curve")
        draw.polygon(_arrowhead(pts[-1], _head_tangent(pts), length=11),
                     fill=style.ink_rgb)
    text = label if label is not None else (f"×{count}" if count else "")
    if count and label:
        text = f"{label} ×{count}"
    if text:
        _png_pill(draw, (center[0], center[1] + radius + style.font_size * 1.25),
                  text, style, anchor="middle")


# ------------------------------------------------------------------
# open / pull (hollow) and push (solid) arrows
# ------------------------------------------------------------------

def svg_pull_arrow(src, dst, style=DEFAULT_STYLE, transform=None,
                   shaft_half=5.0, head_half=11.0, head_len=20.0,
                   dot_tail=True):
    """引く: hollow fat arrow from the point being pulled toward
    where it goes.  dot_tail marks the grabbed point, like the
    ordinary fold arrow's tail."""
    a, b = _pt(src, transform), _pt(dst, transform)
    poly = _fat_arrow_polygon(a, b, shaft_half, head_half, head_len)
    parts = [_svg_polygon(poly, style.paper, stroke=style.ink, width=2.2)]
    if dot_tail:
        parts.append(f'<circle cx="{a[0]:.1f}" cy="{a[1]:.1f}" r="3.5" '
                     f'fill="{style.ink}"/>')
    return "".join(parts)


def png_pull_arrow(draw, src, dst, style=DEFAULT_STYLE, transform=None,
                   shaft_half=5.0, head_half=11.0, head_len=20.0,
                   dot_tail=True):
    a, b = _pt(src, transform), _pt(dst, transform)
    poly = _fat_arrow_polygon(a, b, shaft_half, head_half, head_len)
    draw.polygon(poly, fill=style.paper_rgb, outline=style.ink_rgb, width=2)
    if dot_tail:
        draw.ellipse([a[0] - 3.5, a[1] - 3.5, a[0] + 3.5, a[1] + 3.5],
                     fill=style.ink_rgb)


def _open_arrow_ends(mouth, direction_deg, length, spread_deg):
    """Two hollow arrows diverging from a pocket mouth: starts just
    inside the mouth, tips spread apart (the pocket opening)."""
    ends = []
    for sign in (-1, 1):
        ang = math.radians(direction_deg + sign * spread_deg)
        start_ang = math.radians(direction_deg + sign * spread_deg * 0.25)
        src = (mouth[0] + 6 * math.cos(start_ang),
               mouth[1] + 6 * math.sin(start_ang))
        dst = (mouth[0] + length * math.cos(ang),
               mouth[1] + length * math.sin(ang))
        ends.append((src, dst))
    return ends


def svg_open_arrows(mouth, direction_deg=-90, length=52, spread_deg=32,
                    style=DEFAULT_STYLE, transform=None):
    """開く: pair of hollow arrows spreading from a pocket mouth.
    direction_deg is the screen direction the pocket opens toward
    (-90 = up).  mouth may be a model point if transform is given;
    direction/length stay screen-space (display rotation is the
    caller's to account for, as with the existing arrows)."""
    m = _pt(mouth, transform)
    return "".join(
        svg_pull_arrow(a, b, style=style, shaft_half=4.5, head_half=10,
                       head_len=18, dot_tail=False)
        for a, b in _open_arrow_ends(m, direction_deg, length, spread_deg))


def png_open_arrows(draw, mouth, direction_deg=-90, length=52, spread_deg=32,
                    style=DEFAULT_STYLE, transform=None):
    m = _pt(mouth, transform)
    for a, b in _open_arrow_ends(m, direction_deg, length, spread_deg):
        png_pull_arrow(draw, a, b, style=style, shaft_half=4.5,
                       head_half=10, head_len=18, dot_tail=False)


def _push_ticks(src, dst, shaft_half):
    """Three short motion ticks behind a push arrow's tail."""
    (ux, uy), _ = _unit(src, dst)
    px, py = -uy, ux
    ticks = []
    for back, half in ((5, shaft_half * 1.1), (10, shaft_half * 0.85),
                       (15, shaft_half * 0.55)):
        c = (src[0] - ux * back, src[1] - uy * back)
        ticks.append([(c[0] + px * half, c[1] + py * half),
                      (c[0] - px * half, c[1] - py * half)])
    return ticks


def svg_push_arrow(src, dst, style=DEFAULT_STYLE, transform=None,
                   shaft_half=7.0, head_half=14.0, head_len=20.0,
                   ticks=True):
    """押す: solid fat short arrow pressing in the dst direction
    (squash flat, push a point in).  Keep it short: it shows force,
    not travel, so dst is where the pressure lands, not a landing
    point for a vertex."""
    a, b = _pt(src, transform), _pt(dst, transform)
    poly = _fat_arrow_polygon(a, b, shaft_half, head_half, head_len)
    parts = [_svg_polygon(poly, style.ink)]
    if ticks:
        for tick in _push_ticks(a, b, shaft_half):
            parts.append(_svg_polyline(tick, style, width=2.2))
    return "".join(parts)


def png_push_arrow(draw, src, dst, style=DEFAULT_STYLE, transform=None,
                   shaft_half=7.0, head_half=14.0, head_len=20.0,
                   ticks=True):
    a, b = _pt(src, transform), _pt(dst, transform)
    draw.polygon(_fat_arrow_polygon(a, b, shaft_half, head_half, head_len),
                 fill=style.ink_rgb)
    if ticks:
        for tick in _push_ticks(a, b, shaft_half):
            draw.line(tick, fill=style.ink_rgb, width=2)


# ------------------------------------------------------------------
# hidden lines
# ------------------------------------------------------------------

_HIDDEN_KINDS = {
    # kind: (svg colour attr, rgb attr, dash pattern, width)
    "edge": ("hidden", "hidden_rgb", [3, 4], 1.8),
    "valley": ("valley", "valley_rgb", [6, 4], 1.4),
    "mountain": ("mountain", "mountain_rgb", [10, 3, 2, 3], 1.4),
}


def _hidden_spec(kind, style):
    if kind not in _HIDDEN_KINDS:
        raise ValueError(f"hidden kind must be one of {sorted(_HIDDEN_KINDS)}, "
                         f"got {kind!r}")
    color_attr, rgb_attr, pattern, width = _HIDDEN_KINDS[kind]
    return getattr(style, color_attr), getattr(style, rgb_attr), pattern, width


def svg_hidden_line(a, b, style=DEFAULT_STYLE, transform=None, kind="edge"):
    """隠れ線: an edge/crease hidden under covering layers.
    kind='edge' grey dashed (same as the TUCK continuation);
    'valley'/'mountain' keep the crease colour, thinner."""
    color, _rgb, pattern, width = _hidden_spec(kind, style)
    dash = ",".join(str(v) for v in pattern)
    return _svg_polyline([_pt(a, transform), _pt(b, transform)], style,
                         width=width, color=color, dash=dash)


def png_hidden_line(draw, a, b, style=DEFAULT_STYLE, transform=None,
                    kind="edge"):
    _color, rgb, pattern, width = _hidden_spec(kind, style)
    _png_dashed(draw, _pt(a, transform), _pt(b, transform), pattern, rgb,
                width=max(1, round(width)))


def svg_hidden_polyline(points, style=DEFAULT_STYLE, transform=None,
                        kind="edge", closed=False):
    pts = [_pt(p, transform) for p in points]
    if closed and pts:
        pts = pts + [pts[0]]
    return "".join(svg_hidden_line(a, b, style=style, kind=kind)
                   for a, b in zip(pts, pts[1:]))


def png_hidden_polyline(draw, points, style=DEFAULT_STYLE, transform=None,
                        kind="edge", closed=False):
    pts = [_pt(p, transform) for p in points]
    if closed and pts:
        pts = pts + [pts[0]]
    for a, b in zip(pts, pts[1:]):
        png_hidden_line(draw, a, b, style=style, kind=kind)


def _point_in_poly(pt, poly):
    x, y = pt
    inside = False
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def hidden_face_edges(polys, relations=None):
    """Complement of orilang.visible_face_edges: edge sub-segments
    covered on BOTH sides by higher faces, i.e. the parts a diagram
    may optionally show as 隠れ線 (e.g. where a tucked tip lies, or
    the far wall of a pocket in a squash inset).  Same splitting
    rule as visible_face_edges, opposite keep-test, deduplicated.
    polys are model-coordinate face polygons in list-view order;
    relations, when given, are the region-wise partial order
    (SPEC section 19) and decide which face is on top at a point,
    which can differ from list order in woven states."""
    edges = []
    for i, poly in enumerate(polys):
        for k in range(len(poly)):
            a, b = poly[k], poly[(k + 1) % len(poly)]
            if math.dist(a, b) > 1e-9:
                edges.append((i, a, b))

    rel_boxes = None
    if relations is not None:
        from layer_order import bbox as _bbox
        from layer_order import point_in_poly as _rel_in
        rel_boxes = [_bbox(r.region) for r in relations]

    def topmost(pt):
        covering = [i for i, poly in enumerate(polys)
                    if _point_in_poly(pt, poly)]
        if not covering:
            return None
        if relations is None:
            return covering[-1]
        below = {i: set() for i in covering}
        for r, rb in zip(relations, rel_boxes):
            if (r.above in below and r.below in below
                    and rb[0] - 1e-9 <= pt[0] <= rb[2] + 1e-9
                    and rb[1] - 1e-9 <= pt[1] <= rb[3] + 1e-9
                    and _rel_in(pt, r.region)):
                below[r.above].add(r.below)
        maximal = [i for i in covering
                   if not any(i in below[j] for j in covering)]
        return max(maximal) if maximal else covering[-1]

    seen, out = set(), []
    for i, a, b in edges:
        d = (b[0] - a[0], b[1] - a[1])
        length = math.hypot(*d)
        ts = [0.0, 1.0]
        for _j, c, e in edges:
            if (max(c[0], e[0]) < min(a[0], b[0]) - 1e-9 or
                    min(c[0], e[0]) > max(a[0], b[0]) + 1e-9 or
                    max(c[1], e[1]) < min(a[1], b[1]) - 1e-9 or
                    min(c[1], e[1]) > max(a[1], b[1]) + 1e-9):
                continue
            f = (e[0] - c[0], e[1] - c[1])
            den = d[0] * f[1] - d[1] * f[0]
            if abs(den) < 1e-12:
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
            if (topmost((mx + nx * eps, my + ny * eps)) == i or
                    topmost((mx - nx * eps, my - ny * eps)) == i):
                continue  # visible on at least one side: not hidden
            seg = ((a[0] + t0 * d[0], a[1] + t0 * d[1]),
                   (a[0] + t1 * d[0], a[1] + t1 * d[1]))
            key = tuple(sorted(((round(seg[0][0], 6), round(seg[0][1], 6)),
                                (round(seg[1][0], 6), round(seg[1][1], 6)))))
            if key in seen:
                continue
            seen.add(key)
            out.append(seg)
    return out


# ------------------------------------------------------------------
# magnified inset (拡大図, e.g. 「つぶしているところ」)
# ------------------------------------------------------------------

def inset_transform(src_center, src_radius, dst_center, dst_radius,
                    transform):
    """Transform for redrawing panel content enlarged inside the
    inset circle.  src_center/src_radius are model coordinates,
    dst_center/dst_radius screen pixels, transform is the panel's
    model->screen map.  Returns (inset_transform, magnification):
    inset_transform maps model points to inset screen points, and
    magnification is relative to the panel's own scale (so a badge
    can say 拡大 ×2.5).  Assumes transform is a similarity
    (rotation+uniform scale+translation, possibly mirrored), which
    render_svg's T∘R is."""
    if src_radius <= 0 or dst_radius <= 0:
        raise ValueError("inset radii must be positive")
    c_screen = _pt(src_center, transform)
    # panel scale: screen px per model unit, from a unit probe
    probe = _pt((src_center[0] + 1.0, src_center[1]), transform)
    panel_scale = math.dist(c_screen, probe)
    if panel_scale < 1e-9:
        raise ValueError("transform collapses space; cannot magnify")
    magnification = dst_radius / (src_radius * panel_scale)

    def to_inset(p):
        q = _pt(p, transform)
        return (dst_center[0] + (q[0] - c_screen[0]) * magnification,
                dst_center[1] + (q[1] - c_screen[1]) * magnification)

    return to_inset, magnification


def _leader_lines(src_center, src_radius_px, dst_center, dst_radius):
    """Two outer tangent lines between the source circle (on the
    panel) and the inset circle, trimmed to the circles."""
    (ux, uy), dist = _unit(src_center, dst_center)
    if dist <= abs(dst_radius - src_radius_px):
        return []  # one circle inside the other: leaders would cross
    # tangent points via the standard homothety construction
    lines = []
    for sign in (-1, 1):
        # angle between centre line and line to tangent point
        cos_a = (src_radius_px - dst_radius) / dist
        cos_a = max(-1.0, min(1.0, cos_a))
        base = math.atan2(uy, ux)
        ang = base + sign * math.acos(cos_a)
        # normal direction of the tangent line
        nx, ny = math.cos(ang), math.sin(ang)
        p = (src_center[0] + src_radius_px * nx,
             src_center[1] + src_radius_px * ny)
        q = (dst_center[0] + dst_radius * nx,
             dst_center[1] + dst_radius * ny)
        lines.append((p, q))
    return lines


def _inset_frame_geometry(src_center, src_radius, dst_center, dst_radius,
                          transform):
    to_inset, magnification = inset_transform(
        src_center, src_radius, dst_center, dst_radius, transform)
    c_screen = _pt(src_center, transform)
    probe = _pt((src_center[0] + src_radius, src_center[1]), transform)
    src_r_px = math.dist(c_screen, probe)
    leaders = _leader_lines(c_screen, src_r_px, dst_center, dst_radius)
    return to_inset, magnification, c_screen, src_r_px, leaders


def svg_magnified_inset(src_center, src_radius, dst_center, dst_radius,
                        transform, draw_content, style=DEFAULT_STYLE,
                        uid=None, label=None, show_magnification=True):
    """拡大図: dashed source circle on the panel, leader lines, and
    a circular inset at dst_center redrawing the same content
    enlarged.  draw_content(to_inset) must return the SVG fragment
    for the panel content drawn with the inset transform (the same
    faces/arrows code, re-run with a different transform -- that is
    the integration point).  Returns (fragment, magnification)."""
    to_inset, mag, c_screen, src_r_px, leaders = _inset_frame_geometry(
        src_center, src_radius, dst_center, dst_radius, transform)
    clip_id = f"inset-clip-{uid if uid is not None else next(_clip_counter)}"
    parts = [f'<defs><clipPath id="{clip_id}"><circle '
             f'cx="{dst_center[0]:.1f}" cy="{dst_center[1]:.1f}" '
             f'r="{dst_radius:.1f}"/></clipPath></defs>']
    for p, q in leaders:
        parts.append(_svg_polyline([p, q], style, width=1.2,
                                   color=style.hidden))
    parts.append(f'<circle cx="{c_screen[0]:.1f}" cy="{c_screen[1]:.1f}" '
                 f'r="{src_r_px:.1f}" fill="none" stroke="{style.ink}" '
                 f'stroke-width="1.6" stroke-dasharray="5,4"/>')
    parts.append(f'<circle cx="{dst_center[0]:.1f}" cy="{dst_center[1]:.1f}" '
                 f'r="{dst_radius:.1f}" fill="{style.paper}"/>')
    parts.append(f'<g clip-path="url(#{clip_id})">{draw_content(to_inset)}</g>')
    parts.append(f'<circle cx="{dst_center[0]:.1f}" cy="{dst_center[1]:.1f}" '
                 f'r="{dst_radius:.1f}" fill="none" stroke="{style.ink}" '
                 f'stroke-width="2.2"/>')
    text = label
    if text is None and show_magnification:
        text = f"拡大 {format_scale(mag)}"
    elif text and show_magnification:
        text = f"{text} {format_scale(mag)}"
    if text:
        frag, _w, _h = _svg_pill(
            (dst_center[0], dst_center[1] + dst_radius + style.font_size * 1.25),
            text, style, anchor="middle")
        parts.append(frag)
    return "".join(parts), mag


def png_magnified_inset(img, draw, src_center, src_radius, dst_center,
                        dst_radius, transform, draw_content,
                        style=DEFAULT_STYLE, label=None,
                        show_magnification=True):
    """PNG twin of svg_magnified_inset.  draw_content(overlay_draw,
    to_inset) draws the panel content on a transparent overlay,
    which is then masked to the inset circle and pasted.  Returns
    magnification."""
    from PIL import Image, ImageDraw
    to_inset, mag, c_screen, src_r_px, leaders = _inset_frame_geometry(
        src_center, src_radius, dst_center, dst_radius, transform)
    for p, q in leaders:
        draw.line([p, q], fill=style.hidden_rgb, width=1)
    # dashed source circle
    ring = _arc_points(c_screen, src_r_px, 0, 360, steps=72)
    pos = 0.0
    for a, b in zip(ring, ring[1:]):
        seg = math.dist(a, b)
        if int(pos // 5) % 2 == 0:
            draw.line([a, b], fill=style.ink_rgb, width=2)
        pos += seg
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.ellipse([dst_center[0] - dst_radius, dst_center[1] - dst_radius,
                   dst_center[0] + dst_radius, dst_center[1] + dst_radius],
                  fill=style.paper_rgb + (255,))
    draw_content(odraw, to_inset)
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse(
        [dst_center[0] - dst_radius, dst_center[1] - dst_radius,
         dst_center[0] + dst_radius, dst_center[1] + dst_radius], fill=255)
    img.paste(overlay, (0, 0), mask)
    draw.ellipse([dst_center[0] - dst_radius, dst_center[1] - dst_radius,
                  dst_center[0] + dst_radius, dst_center[1] + dst_radius],
                 outline=style.ink_rgb, width=2)
    text = label
    if text is None and show_magnification:
        text = f"拡大 {format_scale(mag)}"
    elif text and show_magnification:
        text = f"{text} {format_scale(mag)}"
    if text:
        _png_pill(draw, (dst_center[0],
                         dst_center[1] + dst_radius + style.font_size * 1.25),
                  text, style, anchor="middle")
    return mag
