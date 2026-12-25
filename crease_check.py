"""前川・川崎定理と層順序（部分順序・ポケット）のチェック。

SPEC §19 の形式化。何を検査しているかの意味論を先に明記する。

前川・川崎（check_maekawa_kawasaki）
------------------------------------
対象は「平らに畳める展開図として主張された CP」である。すなわち
"M"/"V" の辺はすべてその向きに平らに畳まれ、"F" の辺は畳まれて
いない（開いた折り目・人工的な面分割）状態を表す CP に対して、
内部頂点（"B" 辺に接しない頂点）ごとに次を検査する:

- 前川定理: 平らな（"F"）辺が無い頂点では |山の数 - 谷の数| = 2。
  "F" 辺が f 本ある頂点では一般化した形
  |山 - 谷| <= f + 2 かつ (山 - 谷 + f) は偶数、を検査する。
  根拠: 前川定理は「すべての折り目が平らに畳まれた展開図」に
  対する定理である。開いた折り目はシート上の折り目としては
  存在するが現在は畳まれておらず、その両側の扇形は合体させても
  剛体な1枚の扇形にはならない（合体した扇形は畳まれた楔の
  どちら側でも異なる層位置を取りうる）ため、畳まれた折り目
  だけに |M-V|=2 を課すのは定理の誤適用である（舟の中心頂点は
  軸折り目2本が開いた状態で M3/V3、最終状態で M1/V5 となり、
  どちらも物理的に実現可能な状態である）。開いた折り目を
  どちら向きに畳んでも符号 ±1 を割り当てられ、割り当て後の
  合計が ±2 になることが必要条件であり、それと同値なのが
  上の不等式と偶奇条件である。"F" が無い場合は通常の前川定理
  そのもので、M2/V2 のような不正な頂点は依然弾かれる。
- 川崎定理: 頂点まわりの扇形角度を交互に足すと 180°（両方）

"F" 辺は山谷の数には数えず（上の一般化で本数だけ使う）、
川崎の扇形は "F" 辺では分けない。"U"（未割り当て）辺が内部頂点に接していたら
検査不能として違反に数える（allow_unassigned=True で許容）。

折り途中の状態から取り出した CP にそのまま適用してよいか:
その状態自体が「その CP の山谷どおりに平らに畳まれた状態」で
ある限り、定理は必要条件として成り立つはずである。山谷割り当て
は fold_io が折り目履歴（操作ごとに記録、シート表基準）から取り、
記録の無い辺だけヒンジ近傍の局所関係から導く（§19）。成り立た
ない場合は、(a) 履歴・関係のどちらかが局所的に誤っている、
(b) 曲がったヒンジ（共有辺の像が一致しない辺）があり、その
頂点では定理の前提（平らに畳まれた剛体面）が崩れている、
(c) そもそもその頂点は平らに畳める展開図の内部頂点ではない、
のいずれかを示す。鶴・こうはくの最終状態は履歴と部分順序で
前川・川崎ともクリーンになる（旧・全順序割り当てでは鶴6頂点、
こうはく14頂点＋川崎8で違反していた）。風船・舟の途中状態に
残る違反は曲がったヒンジに接する頂点のもので、数値をテストに
固定してある。逆に、定理を満たすことは平らに畳めることの十分
条件ではない（層順序の存在は別問題。下記）。

層順序（check_layer_relations / check_layer_transitivity）
----------------------------------------------------------
物理的な重なり順は点ごとの関係 λ であり、面同士の上下は重なる
領域ごとに決まる（織り込み: A が領域 X で B の上、領域 Y で B の
下、が許される）。FaceState.layer_relations はその領域つき関係
の集合で、禁止されるのは「同じ点で閉路になる」ことだけである:
同じ領域で A>B>C>A、あるいは重なる領域で A>B と B>A。
check_layer_relations はそれを検査する（関係の構築時に
FaceState も検査して弾く）。check_layer_transitivity は領域を
持たない外部の上下関係（FOLD の faceOrders の組など）に対する
従来の閉路検査で、織り込みを含む関係にそのまま適用しては
ならない（領域が違えば両向きが正しい）。

ポケット内外（check_pocket_hinge_crossing）
------------------------------------------
SPEC §4-5「袋の中の面は袋の外の面より上には来られない」の
形式化。ポケットは、折り目（ヒンジ）でつながり同じ側に重なった
2面（前壁・後壁）で定義する。ヒンジ近傍の点における局所的な
重なり順（layer_relations）で2壁の間にある面 X が、ヒンジ辺の
内点を含む（X の内部がヒンジ辺を横切る）ことは物理的に不可能
である。X はヒンジの両側に広がり、2壁をつなぐ折り返し部分を
貫通しなければならないからである。袋の中の面は口からしか
出入りできない。逆に口を横切ることは許される（差し込んだ先端が
口から出ている状態など）ので検査しない。2壁の両方より上（下）
にある面がヒンジ辺の延長を横切ることは違反ではない。

限界: 曲がったヒンジ（共有辺の像が一致しない辺）は対象外として
数え、報告する。関係が不完全な状態（CP だけから再構成した状態
など）では、局所順序はリスト順のタイブレークを含む。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from engine2 import FaceState, apply
from fold_io import CreasePattern, state_to_crease_pattern
from layer_order import (centroid as _centroid,
                         find_layer_cycle_exact as _find_cycle_exact,
                         intersection as _intersection,
                         validate_relations)


@dataclass
class Violation:
    kind: str                 # "maekawa" / "kawasaki" / "layer_cycle" /
                              # "pocket_hinge_crossing" / "structure" ...
    message: str
    vertex: int | None = None
    edge: int | None = None
    faces: tuple[int, ...] = ()
    data: dict = field(default_factory=dict)


# ---------------------------------------------------------- 前川・川崎

def check_maekawa_kawasaki(cp: CreasePattern,
                           angle_tol_deg: float = 1e-4,
                           allow_unassigned: bool = False
                           ) -> list[Violation]:
    """内部頂点ごとに前川・川崎定理を検査する（意味論は冒頭参照）。"""
    incident: list[list[tuple[int, int]]] = [[] for _ in cp.vertices]
    for ei, (u, v) in enumerate(cp.edges):
        incident[u].append((v, ei))
        incident[v].append((u, ei))

    violations = []
    for v, inc in enumerate(incident):
        assigns = [cp.assignments[ei] for _, ei in inc]
        if "B" in assigns:
            continue                      # 紙の縁の頂点は対象外
        if "U" in assigns and not allow_unassigned:
            violations.append(Violation(
                "unassigned",
                f"vertex {v} {cp.vertices[v]} has unassigned (U) "
                "edges; Maekawa/Kawasaki cannot be checked",
                vertex=v))
            continue
        mv = [(other, cp.assignments[ei]) for other, ei in inc
              if cp.assignments[ei] in ("M", "V")]
        if not mv:
            continue                      # 畳まれた折り目が無い頂点
        mountains = sum(a == "M" for _, a in mv)
        valleys = len(mv) - mountains
        flat = sum(a == "F" for a in assigns)
        diff = mountains - valleys
        if flat == 0:
            maekawa_ok = abs(diff) == 2
            requirement = "|M-V| must be 2"
        else:
            # Generalized Maekawa for a vertex with flat (open)
            # creases: see module docstring.  Assigning each flat
            # crease a sign must be able to make the total +-2.
            # |diff| == 2 also passes: an artificial F subdivision
            # (no crease record) does not change the vertex.
            maekawa_ok = (abs(diff) == 2
                          or (abs(diff) <= flat + 2
                              and (diff + flat) % 2 == 0))
            requirement = (f"|M-V| must be <= F+2 with matching "
                           f"parity (F={flat})")
        if not maekawa_ok:
            violations.append(Violation(
                "maekawa",
                f"vertex {v} {tuple(round(c, 3) for c in cp.vertices[v])}: "
                f"M={mountains} V={valleys}, {requirement}",
                vertex=v,
                data={"M": mountains, "V": valleys, "F": flat}))
        # 川崎: M/V 辺だけの扇形（F 辺では扇形を分けない）
        x, y = cp.vertices[v]
        angles = sorted(math.atan2(cp.vertices[o][1] - y,
                                   cp.vertices[o][0] - x) for o, _ in mv)
        sectors = [(angles[(i + 1) % len(angles)] - angles[i])
                   % (2 * math.pi) for i in range(len(angles))]
        alt = [math.degrees(sum(sectors[0::2])),
               math.degrees(sum(sectors[1::2]))]
        if (len(mv) % 2 == 1
                or abs(alt[0] - 180) > angle_tol_deg
                or abs(alt[1] - 180) > angle_tol_deg):
            violations.append(Violation(
                "kawasaki",
                f"vertex {v} {tuple(round(c, 3) for c in cp.vertices[v])}: "
                f"alternating sector sums {alt[0]:.3f}/{alt[1]:.3f} deg, "
                "both must be 180",
                vertex=v,
                data={"sectors_deg": [math.degrees(s) for s in sectors],
                      "alternating_deg": alt}))
    return violations


def check_crease_pattern_structure(cp: CreasePattern) -> list[Violation]:
    """CP の構造検査: 辺と面の対応、割り当ての整合、面積保存。"""
    violations = []
    for ei, (f, g) in enumerate(cp.edges_faces):
        assign = cp.assignments[ei]
        n_faces = (f is not None) + (g is not None)
        if n_faces == 0:
            violations.append(Violation(
                "structure", f"edge {ei} belongs to no face", edge=ei))
        elif n_faces == 1 and assign != "B":
            violations.append(Violation(
                "structure",
                f"edge {ei} has one face but assignment {assign!r} "
                "(must be B)", edge=ei))
        elif n_faces == 2 and assign == "B":
            violations.append(Violation(
                "structure",
                f"edge {ei} has two faces but assignment 'B'", edge=ei))
    sheet_area = None
    if cp.sheet_width and cp.sheet_height:
        sheet_area = cp.sheet_width * cp.sheet_height
    elif cp.sheet_size:
        sheet_area = cp.sheet_size ** 2
    if sheet_area:
        total = sum(abs(sum(
            cp.face_polygon(fi)[i][0]
            * cp.face_polygon(fi)[(i + 1) % len(cp.faces[fi])][1]
            - cp.face_polygon(fi)[(i + 1) % len(cp.faces[fi])][0]
            * cp.face_polygon(fi)[i][1]
            for i in range(len(cp.faces[fi])))) / 2
            for fi in range(len(cp.faces)))
        if abs(total - sheet_area) > 1e-6:
            violations.append(Violation(
                "structure",
                f"face area total {total} != sheet area "
                f"{sheet_area}"))
    return violations


def check_crease_pattern(cp: CreasePattern, **kw) -> list[Violation]:
    return (check_crease_pattern_structure(cp)
            + check_maekawa_kawasaki(cp, **kw))


# ---------------------------------------------------------- 層順序の推移律

def check_layer_transitivity(above_pairs, n_faces: int | None = None
                             ) -> list[Violation]:
    """上下関係 (上の面, 下の面) の集合に閉路が無いか検査する。

    A>B, B>C なら A>C でなければならない（推移律）。閉路
    A>B>C>A は、どの全順序とも両立しないので物理的に不可能。"""
    pairs = [(int(a), int(b)) for a, b in above_pairs]
    if n_faces is None:
        n_faces = 1 + max((max(a, b) for a, b in pairs), default=-1)
    adj: list[list[int]] = [[] for _ in range(n_faces)]
    for above, below in pairs:
        if above == below:
            return [Violation("layer_cycle",
                              f"face {above} is above itself",
                              faces=(above,))]
        adj[above].append(below)
    # DFS で閉路を探し、見つけたら閉路そのものを報告する
    WHITE, GRAY, BLACK = 0, 1, 2
    color = [WHITE] * n_faces
    stack: list[int] = []

    def dfs(u):
        color[u] = GRAY
        stack.append(u)
        for w in adj[u]:
            if color[w] == GRAY:
                cycle = stack[stack.index(w):] + [w]
                return cycle
            if color[w] == WHITE:
                found = dfs(w)
                if found:
                    return found
        stack.pop()
        color[u] = BLACK
        return None

    for start in range(n_faces):
        if color[start] == WHITE:
            cycle = dfs(start)
            if cycle:
                return [Violation(
                    "layer_cycle",
                    "layer order cycle (above relation): "
                    + " > ".join(str(c) for c in cycle),
                    faces=tuple(cycle), data={"cycle": cycle})]
    return []


def overlap_above_pairs(state: FaceState):
    """領域つき上下関係を (上の面, 下の面, 領域面積) の列で返す。

    同じ組が領域によって両向きに現れることがある（織り込み）。
    領域を持たない組の集合として閉路検査に使ってはならない。"""
    return [(r.above, r.below, r.area) for r in state.layer_relations]


def find_layer_cycle_exact(state: FaceState):
    """Exact layer-cycle detection by arrangement cells
    (layer_order.find_layer_cycle_exact, shared with
    validate_relations so construction/import and this checker
    reject exactly the same states, thin common intersections
    included).  Returns the cycle (face indices, first repeated
    at the end) or None."""
    found = _find_cycle_exact([f.folded for f in state.faces],
                              state.layer_relations)
    return found[1] if found else None


def check_layer_relations(state: FaceState) -> list[Violation]:
    """部分順序の検査: 同じ点での閉路・重なる領域での矛盾。

    織り込み（領域が違えば上下逆転）は違反ではない。
    validate_relations の閉路探索は配置セル方式で正確なので、
    薄い共通部分の閉路もここで弾かれる（構築時・インポート時と
    同じ判定）。"""
    polys = [f.folded for f in state.faces]
    try:
        validate_relations(polys, state.layer_relations)
    except ValueError as e:
        return [Violation("layer_cycle", str(e))]
    return []


# ---------------------------------------------------------- ポケット

def _clip_segment_convex(p, q, poly):
    """線分 p-q と凸多角形の交わりをパラメータ区間 (t0, t1) で返す。"""
    signed = sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
                 - poly[(i + 1) % len(poly)][0] * poly[i][1]
                 for i in range(len(poly)))
    pts = poly if signed > 0 else poly[::-1]
    d = (q[0] - p[0], q[1] - p[1])
    t0, t1 = 0.0, 1.0
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        e = (b[0] - a[0], b[1] - a[1])
        # CCW 多角形の内部: cross(e, x-a) >= 0
        num = e[0] * (p[1] - a[1]) - e[1] * (p[0] - a[0])
        den = e[0] * d[1] - e[1] * d[0]
        if abs(den) < 1e-12:
            if num < -1e-9:
                return None
            continue
        t = -num / den
        if den > 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return None
    return t0, t1


def _dist_to_boundary(pt, poly) -> float:
    best = math.inf
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        d = (b[0] - a[0], b[1] - a[1])
        len2 = d[0] * d[0] + d[1] * d[1]
        t = 0.0 if len2 == 0 else max(
            0.0, min(1.0, ((pt[0] - a[0]) * d[0]
                           + (pt[1] - a[1]) * d[1]) / len2))
        best = min(best, math.hypot(pt[0] - (a[0] + t * d[0]),
                                    pt[1] - (a[1] + t * d[1])))
    return best


def check_pocket_hinge_crossing(state: FaceState) -> list[Violation]:
    """袋の中の面がヒンジを横切っていないか検査する（冒頭参照）。

    ヒンジ近傍の局所順序で2壁の間にある面が、ヒンジ辺の内点を
    内部に含む場合を違反とする。曲がったヒンジは対象外。"""
    cp = state_to_crease_pattern(state)
    folded = [f.folded for f in state.faces]
    violations = []
    for ei, (f, g) in enumerate(cp.edges_faces):
        if cp.assignments[ei] not in ("M", "V") or f is None or g is None:
            continue
        u, v = cp.edges[ei]
        p = apply(state.faces[f].mat, cp.vertices[u])
        q = apply(state.faces[f].mat, cp.vertices[v])
        p2 = apply(state.faces[g].mat, cp.vertices[u])
        q2 = apply(state.faces[g].mat, cp.vertices[v])
        gap = min(max(math.dist(p, p2), math.dist(q, q2)),
                  max(math.dist(p, q2), math.dist(q, p2)))
        if gap > 1e-6:
            continue                      # 曲がったヒンジは対象外
        overlap = _intersection(folded[f], folded[g])
        if not overlap:
            continue
        cen = _centroid(overlap)
        mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        between = []
        for eps in (0.01, 0.001, 0.1):
            pt = (mid[0] + eps * (cen[0] - mid[0]),
                  mid[1] + eps * (cen[1] - mid[1]))
            try:
                stack = state.stack_at(pt)
            except ValueError:
                stack = []
            if f in stack and g in stack:
                lo, hi = sorted((stack.index(f), stack.index(g)))
                between = stack[lo + 1:hi]
                break
        length = math.dist(p, q)
        for x in between:
            seg = _clip_segment_convex(p, q, folded[x])
            if seg is None or (seg[1] - seg[0]) * length < 1e-7:
                continue
            tm = (seg[0] + seg[1]) / 2
            hmid = (p[0] + tm * (q[0] - p[0]),
                    p[1] + tm * (q[1] - p[1]))
            if _dist_to_boundary(hmid, folded[x]) < 1e-7:
                continue                  # X の境界がヒンジに沿うだけ
            if (FaceState._contains(folded[f], hmid)
                    and FaceState._contains(folded[g], hmid)):
                violations.append(Violation(
                    "pocket_hinge_crossing",
                    f"face {x} lies between pocket walls {f}/{g} "
                    f"in the local layer order at their hinge "
                    f"(edge {ei}, {cp.assignments[ei]}): a face inside "
                    "a pocket can only exit through the mouth, "
                    "not through the hinge",
                    edge=ei, faces=(f, x, g)))
    return violations

def check_state(state: FaceState) -> dict[str, list[Violation]]:
    """状態に対する全検査: CP の定理 + 部分順序 + ポケット。

    曲がったヒンジと、履歴記録と局所関係の食い違いは違反では
    なく診断として別キーに入れる（定理違反の理由付けに使う）。"""
    cp = state_to_crease_pattern(state)
    return {
        "crease_pattern": check_crease_pattern(cp),
        "layer_relations": check_layer_relations(state),
        "pocket_hinge_crossing": check_pocket_hinge_crossing(state),
        "bent_hinges": [Violation(
            "bent_hinge",
            f"edge {b['edge']} between faces {b['faces']}: shared "
            f"edge images are {b['gap']:.3g} apart (not a flat hinge)",
            faces=tuple(b["faces"]), data=b)
            for b in cp.diagnostics["bent_edges"]],
        "assignment_disagreements": [Violation(
            "assignment_disagreement",
            f"edge {d['edge']} between faces {d['faces']}: history "
            f"record {d['record']} vs local relation {d['relation']}",
            faces=tuple(d["faces"]), data=d)
            for d in cp.diagnostics["assignment_disagreements"]],
    }
