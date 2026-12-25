"""前川・川崎定理と層順序（推移律・ポケット）のチェック。

SPEC §4-5〜8 の形式化。何を検査しているかの意味論を先に明記する。

前川・川崎（check_maekawa_kawasaki）
------------------------------------
対象は「平らに畳める展開図として主張された CP」である。すなわち
"M"/"V" の辺はすべてその向きに平らに畳まれ、"F" の辺は畳まれて
いない（開いた折り目・人工的な面分割）状態を表す CP に対して、
内部頂点（"B" 辺に接しない頂点）ごとに次を検査する:

- 前川定理: |山の数 - 谷の数| = 2
- 川崎定理: 頂点まわりの扇形角度を交互に足すと 180°（両方）

"F" 辺は数えず、その両側の扇形は合体させる（畳まれていない辺は
扇形を分けない）。"U"（未割り当て）辺が内部頂点に接していたら
検査不能として違反に数える（allow_unassigned=True で許容）。

折り途中の状態から取り出した CP にそのまま適用してよいか:
その状態自体が「その CP の山谷どおりに平らに畳まれた状態」で
ある限り、定理は必要条件として成り立つはずである。成り立たない
場合は、(a) 山谷割り当てが誤っている（fold_io は全順序から
割り当てるため、隠れた折り目で局所的な上下と食い違うと誤る）、
(b) 曲がったヒンジ・非剛体な変形がある、のどちらかを示す。
実際に鶴の最終状態は前川定理に6頂点で違反する（川崎は全て
満たす）。これは reverse_points の層再配置が全順序を局所的に
壊すためで、モデル自体が折れないという意味ではない。
逆に、定理を満たすことは平らに畳めることの十分条件ではない
（層順序の存在は別問題。下記）。

層順序の推移律（check_layer_transitivity / overlap 関係）
----------------------------------------------------------
物理的な重なり順は点ごとの関係 λ であり、面同士の上下は
重なる領域ごとに決まる。ここでは面の組に対する上下関係
(上の面, 下の面) の集合を受け取り、推移律と矛盾する閉路
（A>B>C>A）を検出する。FaceState の全順序から作った関係は
構成上つねに無閉路なので、意味があるのは外部から与えた関係
（FOLD の faceOrders、山谷割り当てから導いた隣接面の上下、
手書きの制約）を検査する場合である。

ポケット内外（check_pocket_hinge_crossing）
------------------------------------------
SPEC §4-5「袋の中の面は袋の外の面より上には来られない」の
形式化の試み。ポケットは、折り目（ヒンジ）でつながり同じ側に
重なった2面（前壁・後壁）で定義する。2壁の重なり領域が袋の
内側の footprint、ヒンジ辺が袋の閉じた側、残りの境界が口である。
このとき次は物理的に不可能である:

  全順序で2壁の間にある面 X が、ヒンジ辺の内点を含む
  （X の内部がヒンジ辺を横切る）。

なぜなら X はヒンジの両側に広がり、2壁をつなぐ折り返し部分を
貫通しなければならないからである。袋の中の面は口からしか
出入りできない。逆に口を横切ることは許される（差し込んだ先端が
口から出ている状態など）ので検査しない。

限界: (1) 全順序を前提にする。全順序自体が局所的に誤っている
状態（鶴の最終状態など）では大量に違反が出るが、それは
「全順序が物理的な層順序として使えない」ことの検出であり、
モデルの誤りとは限らない。(2) 2壁が重なる領域の外で X が
前壁の上に来るかどうかは、全順序では自動的に決まってしまい
検査にならない。点ごとの λ を持つ表現に移行しない限り、
ポケット内外の完全な形式化はできない。(3) 曲がったヒンジ
（共有辺の像が一致しない辺）は対象外として数え、報告する。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from engine2 import FaceState, apply
from fold_io import CreasePattern, overlap_area, state_to_crease_pattern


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
        if abs(mountains - valleys) != 2:
            violations.append(Violation(
                "maekawa",
                f"vertex {v} {tuple(round(c, 3) for c in cp.vertices[v])}: "
                f"M={mountains} V={valleys}, |M-V| must be 2",
                vertex=v, data={"M": mountains, "V": valleys}))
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
    if cp.sheet_size:
        total = sum(abs(sum(
            cp.face_polygon(fi)[i][0]
            * cp.face_polygon(fi)[(i + 1) % len(cp.faces[fi])][1]
            - cp.face_polygon(fi)[(i + 1) % len(cp.faces[fi])][0]
            * cp.face_polygon(fi)[i][1]
            for i in range(len(cp.faces[fi])))) / 2
            for fi in range(len(cp.faces)))
        if abs(total - cp.sheet_size ** 2) > 1e-6:
            violations.append(Violation(
                "structure",
                f"face area total {total} != sheet area "
                f"{cp.sheet_size ** 2}"))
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
    """折り位置で重なる面の組について (上の面, 下の面, 重なり面積)。"""
    folded = [f.folded for f in state.faces]
    out = []
    for i in range(len(state.faces)):
        for j in range(i + 1, len(state.faces)):
            area = overlap_area(folded[i], folded[j])
            if area > 1e-7:
                out.append((j, i, area))   # faces は下→上順
    return out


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

    折り目でつながる2壁の間（全順序）にあり、ヒンジ辺の内点を
    内部に含む面を違反とする。曲がったヒンジは対象外。"""
    cp = state_to_crease_pattern(state)
    folded = [f.folded for f in state.faces]
    violations = []
    for ei, (f, g) in enumerate(cp.edges_faces):
        if cp.assignments[ei] not in ("M", "V") or f is None or g is None:
            continue
        lo, hi = min(f, g), max(f, g)
        if hi - lo < 2:
            continue
        u, v = cp.edges[ei]
        p = apply(state.faces[lo].mat, cp.vertices[u])
        q = apply(state.faces[lo].mat, cp.vertices[v])
        p2 = apply(state.faces[hi].mat, cp.vertices[u])
        q2 = apply(state.faces[hi].mat, cp.vertices[v])
        gap = min(max(math.dist(p, p2), math.dist(q, q2)),
                  max(math.dist(p, q2), math.dist(q, p2)))
        if gap > 1e-6:
            continue                      # 曲がったヒンジは対象外
        length = math.dist(p, q)
        for x in range(lo + 1, hi):
            seg = _clip_segment_convex(p, q, folded[x])
            if seg is None or (seg[1] - seg[0]) * length < 1e-7:
                continue
            tm = (seg[0] + seg[1]) / 2
            mid = (p[0] + tm * (q[0] - p[0]), p[1] + tm * (q[1] - p[1]))
            if _dist_to_boundary(mid, folded[x]) < 1e-7:
                continue                  # X の境界がヒンジに沿うだけ
            if (FaceState._contains(folded[lo], mid)
                    and FaceState._contains(folded[hi], mid)):
                violations.append(Violation(
                    "pocket_hinge_crossing",
                    f"face {x} lies between pocket walls {lo}/{hi} "
                    f"in layer order but crosses their hinge "
                    f"(edge {ei}, {cp.assignments[ei]}): a face inside "
                    "a pocket can only exit through the mouth, "
                    "not through the hinge",
                    edge=ei, faces=(lo, x, hi)))
    return violations


def check_state(state: FaceState) -> dict[str, list[Violation]]:
    """状態に対する全検査: CP の定理 + 層順序 + ポケット。"""
    cp = state_to_crease_pattern(state)
    return {
        "crease_pattern": check_crease_pattern(cp),
        "layer_transitivity": check_layer_transitivity(
            [(a, b) for a, b, _ in overlap_above_pairs(state)],
            n_faces=len(state.faces)),
        "pocket_hinge_crossing": check_pocket_hinge_crossing(state),
    }
