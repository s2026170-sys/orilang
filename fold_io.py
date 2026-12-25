"""展開図（CP）と FOLD 形式の入出力。

FaceState（面グラフ: orig 多角形 + アフィン変換、faces は下→上の
全順序）から展開図を取り出し、FOLD 形式（JSON）で読み書きし、
読み戻して面グラフを復元する。既存エンジンには手を入れない。

展開図の作り方
--------------
- 頂点: 全面の orig 頂点を重複除去したもの。
- 辺: 面の辺を、その辺上に乗る頂点（T字接合）で分割した原子辺。
  原子辺はちょうど1面（紙の縁 = "B"）か2面（内部辺）に属する。
  3面以上に属する辺は orig 面が重なっているのでエラー。
- 面: orig 多角形（分割頂点を挿入し、反時計回りに正規化）。
- 山谷の割り当て（紙の表 = FRONT を見た向き）:
  共有辺の両面が折り位置で辺の反対側にある -> "F"（開いた折り目 /
  人工的な面分割）。同じ側に重なっている -> 折り目であり、
  上の面の見えている側が BACK なら "V"（谷: 表同士が向き合う）、
  FRONT なら "M"（山: 裏同士が向き合う）。
  この判定は FaceState の全順序（グローバルな重なり順）に依存する。
  他の層に隠れた折り目では、エンジンの全順序がその辺の近傍での
  局所的な上下と一致しないことがある（collapse_pocket /
  reverse_points の層グループ再配置で実際に起きる）。その場合
  割り当ては誤りうるが、crease_check の前川定理チェックが
  その不整合を検出できる。近似であることをここに明記する
  （SPEC §6-3）。履歴（どの折り目をどちらに折ったか）は
  FaceState に残っていないため、状態だけからは原理的に
  復元できない情報である。

FOLD 形式（仕様 1.2、https://edemaine.github.io/fold/doc/spec.html）
------------------------------------------------------------------
キーフレーム = 展開図（frame_classes: ["creasePattern"]）:
  vertices_coords / edges_vertices / edges_assignment (M/V/B/F) /
  edges_foldAngle (V=+180, M=-180, F/B=0) / edges_faces /
  faces_vertices / faces_edges / faceOrders（折り位置で重なる面の組。
  [f, g, s]: s=+1 は f が g の法線方向側にある、という仕様の符号）。
file_frames[0] = 折り位置（frame_classes: ["foldedForm"]、
  vertices_coords だけ差し替え、他は frame_inherit で継承）。
  頂点の折り位置は、その頂点を含む面の像の平均。曲がったヒンジ
  （共有辺の像が一致しない辺）では面ごとに像がずれるため、
  ずれの大きさを orilang:bent_vertices に記録する。
カスタム拡張（仕様のカスタムプロパティ規則どおりコロン付き）:
  orilang:sheet_size / orilang:layer_order（下→上の面番号）/
  orilang:face_transforms（面ごとの orig->折り位置アフィン変換）。
  これがあると FaceState を厳密に復元できる。無くても、
  foldedForm フレームから変換を、faceOrders から重なり順を
  復元でき、それも無ければ展開図の山谷割り当てだけから
  面グラフを平らに畳んで再構成する（crease_pattern_to_state）。
  ただし山谷だけからの再構成は、割り当てが平らに畳める場合に
  限る（閉路で変換が食い違えばエラー）し、重なり順は
  折り目に隣接する面同士の制約から決まる範囲までしか
  復元できない（重なっていない面同士の順序は不定）。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

from engine2 import Face, FaceState, apply, compose, reflect_mat

Pt = tuple[float, float]
TOL = 1e-7


@dataclass
class CreasePattern:
    """展開図: 頂点・原子辺・山谷割り当て・面（反時計回り）。"""
    vertices: list[Pt]
    edges: list[tuple[int, int]]
    assignments: list[str]           # "M" / "V" / "B" / "F" / "U"
    faces: list[list[int]]           # faces_vertices
    sheet_size: float | None = None
    diagnostics: dict = field(default_factory=dict)

    @property
    def edges_faces(self) -> list[list[int | None]]:
        """各辺について [左の面, 右の面]（辺の向き u->v に対して）。
        紙の縁では片方が None。FOLD 仕様の edges_faces と同じ。"""
        out: list[list[int | None]] = [[None, None] for _ in self.edges]
        index = {tuple(sorted(e)): i for i, e in enumerate(self.edges)}
        for fi, face in enumerate(self.faces):
            for k in range(len(face)):
                u, v = face[k], face[(k + 1) % len(face)]
                ei = index.get(tuple(sorted((u, v))))
                if ei is None:
                    continue
                # 反時計回りの面では内部は進行方向の左側
                side = 0 if self.edges[ei] == (u, v) else 1
                out[ei][side] = fi
        return out

    def adjacency(self) -> list[list[tuple[int, int, str]]]:
        """面グラフ: 面ごとに [(隣の面, 辺番号, 割り当て), ...]。"""
        adj: list[list[tuple[int, int, str]]] = [[] for _ in self.faces]
        for ei, (f, g) in enumerate(self.edges_faces):
            if f is not None and g is not None:
                adj[f].append((g, ei, self.assignments[ei]))
                adj[g].append((f, ei, self.assignments[ei]))
        return adj

    def face_polygon(self, fi: int) -> list[Pt]:
        return [self.vertices[v] for v in self.faces[fi]]


def _signed_area(poly) -> float:
    return sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
               - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly))) / 2


def _centroid(poly) -> Pt:
    return (sum(p[0] for p in poly) / len(poly),
            sum(p[1] for p in poly) / len(poly))


def _clip_convex(subject, clip_poly):
    """凸多角形 clip_poly で subject を切り取る（Sutherland-Hodgman）。"""
    pts = clip_poly if _signed_area(clip_poly) > 0 else clip_poly[::-1]
    out = list(subject)
    for i in range(len(pts)):
        if not out:
            break
        a, b = pts[i], pts[(i + 1) % len(pts)]
        e = (b[0] - a[0], b[1] - a[1])

        def side(p):
            return e[0] * (p[1] - a[1]) - e[1] * (p[0] - a[0])

        new = []
        for j in range(len(out)):
            cur, prev = out[j], out[j - 1]
            sc, sp = side(cur), side(prev)
            if sc >= -1e-12:
                if sp < -1e-12:
                    t = sp / (sp - sc)
                    new.append((prev[0] + t * (cur[0] - prev[0]),
                                prev[1] + t * (cur[1] - prev[1])))
                new.append(cur)
            elif sp >= -1e-12:
                t = sp / (sp - sc)
                new.append((prev[0] + t * (cur[0] - prev[0]),
                            prev[1] + t * (cur[1] - prev[1])))
        out = new
    return out


def overlap_area(poly_a, poly_b) -> float:
    """凸多角形同士の重なり面積（面は凸: シートを直線で切った断片）。"""
    inter = _clip_convex(poly_a, poly_b)
    return abs(_signed_area(inter)) if len(inter) >= 3 else 0.0


# ---------------------------------------------------------------- CP 抽出

def state_to_crease_pattern(state: FaceState) -> CreasePattern:
    """FaceState の展開図を取り出す。面の順序は state の下→上を保つ。"""
    # 頂点の重複除去
    vertices: list[Pt] = []

    def vid(p: Pt) -> int:
        for i, v in enumerate(vertices):
            if math.dist(p, v) < TOL:
                return i
        vertices.append((float(p[0]), float(p[1])))
        return len(vertices) - 1

    for face in state.faces:
        for p in face.orig:
            vid(p)

    # 各面の辺上に乗る頂点を挿入して面を正規化する
    faces: list[list[int]] = []
    for face in state.faces:
        poly = face.orig
        if _signed_area(poly) < 0:
            poly = poly[::-1]
        ring: list[int] = []
        for k in range(len(poly)):
            a, b = poly[k], poly[(k + 1) % len(poly)]
            on_edge = [a, b]
            d = (b[0] - a[0], b[1] - a[1])
            len2 = d[0] * d[0] + d[1] * d[1]
            if len2 > 0:
                for v in vertices:
                    t = ((v[0] - a[0]) * d[0] + (v[1] - a[1]) * d[1]) / len2
                    if 1e-9 < t < 1 - 1e-9 and math.hypot(
                            v[0] - (a[0] + t * d[0]),
                            v[1] - (a[1] + t * d[1])) < TOL:
                        on_edge.append(v)
            on_edge.sort(key=lambda p: math.dist(a, p))
            for p in on_edge[:-1]:       # 終点は次の辺の始点
                i = vid(p)
                if not ring or ring[-1] != i:
                    ring.append(i)
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring.pop()
        if len(ring) < 3:
            raise ValueError(f"degenerate face in state: {face.orig}")
        faces.append(ring)

    # 原子辺と、それに属する面
    edge_faces: dict[tuple[int, int], list[int]] = {}
    for fi, ring in enumerate(faces):
        for k in range(len(ring)):
            key = tuple(sorted((ring[k], ring[(k + 1) % len(ring)])))
            if key[0] == key[1]:
                continue
            edge_faces.setdefault(key, []).append(fi)

    edges: list[tuple[int, int]] = []
    assignments: list[str] = []
    bent_edges: list[dict] = []
    for (ia, ib), fl in sorted(edge_faces.items()):
        if len(fl) > 2:
            raise ValueError(
                f"edge {vertices[ia]}-{vertices[ib]} belongs to "
                f"{len(fl)} faces (orig faces overlap?)")
        edges.append((ia, ib))
        if len(fl) == 1:
            assignments.append("B")
            continue
        lo, hi = min(fl), max(fl)        # state の下→上順
        flo, fhi = state.faces[lo], state.faces[hi]
        a, b = vertices[ia], vertices[ib]
        # 折り位置で両面が共有辺のどちら側にあるか
        p, q = apply(flo.mat, a), apply(flo.mat, b)

        def side(pt):
            return (q[0] - p[0]) * (pt[1] - p[1]) \
                 - (q[1] - p[1]) * (pt[0] - p[0])

        s_lo = side(_centroid(flo.folded))
        s_hi = side(_centroid(fhi.folded))
        if abs(s_lo) < 1e-12 or abs(s_hi) < 1e-12:
            raise ValueError(f"face centroid on shared edge {a}-{b}")
        if s_lo * s_hi < 0:
            if flo.side != fhi.side:
                raise ValueError(
                    f"flat edge {a}-{b} joins faces of opposite side "
                    f"({flo.side}/{fhi.side}): inconsistent state")
            assignments.append("F")
        else:
            if flo.side == fhi.side:
                raise ValueError(
                    f"folded edge {a}-{b} joins faces of the same side "
                    f"({flo.side}): inconsistent state")
            # 上の面が見えている側が BACK = 表同士が向き合う = 谷
            assignments.append("V" if fhi.side == "BACK" else "M")
        # 曲がったヒンジ: 共有辺の像が面ごとに一致しない
        p2, q2 = apply(fhi.mat, a), apply(fhi.mat, b)
        gap = min(max(math.dist(p, p2), math.dist(q, q2)),
                  max(math.dist(p, q2), math.dist(q, p2)))
        if gap > 1e-6:
            bent_edges.append({"edge": [ia, ib], "faces": [lo, hi],
                               "gap": gap})

    return CreasePattern(vertices, edges, assignments, faces,
                         sheet_size=state.size,
                         diagnostics={"bent_edges": bent_edges})


# ---------------------------------------------------------------- FOLD 出力

def state_to_fold(state: FaceState, title: str | None = None) -> dict:
    """FaceState を FOLD 形式の辞書にする（キーフレーム=展開図）。"""
    cp = state_to_crease_pattern(state)
    edges_faces = cp.edges_faces
    edge_index = {tuple(sorted(e)): i for i, e in enumerate(cp.edges)}
    faces_edges = [[edge_index[tuple(sorted((ring[k],
                                              ring[(k + 1) % len(ring)])))]
                    for k in range(len(ring))] for ring in cp.faces]

    # faceOrders: 折り位置で重なる面の組だけ。
    # s=+1 は f が g の法線方向側。法線は表（FRONT）向きなので、
    # g が FRONT なら「f が上」= +1、g が BACK なら「f が上」= -1。
    face_orders = []
    folded = [f.folded for f in state.faces]
    for i in range(len(state.faces)):
        for j in range(i + 1, len(state.faces)):
            if overlap_area(folded[i], folded[j]) > 1e-7:
                # j が上（下→上順）。[j, i, s] と [i, j, t] のうち
                # [上の面, 下の面, s] を1つだけ書く。
                s = 1 if state.faces[i].side == "FRONT" else -1
                face_orders.append([j, i, s])

    # 折り位置の頂点座標: その頂点を含む面の像の平均。
    # 面ごとに像がずれる頂点（曲がったヒンジ）は記録する。
    images: list[list[Pt]] = [[] for _ in cp.vertices]
    for fi, ring in enumerate(cp.faces):
        for v in ring:
            images[v].append(apply(state.faces[fi].mat, cp.vertices[v]))
    folded_coords = []
    bent_vertices = []
    for v, pts in enumerate(images):
        folded_coords.append([sum(p[0] for p in pts) / len(pts),
                              sum(p[1] for p in pts) / len(pts)])
        spread = max((math.dist(p, q) for p in pts for q in pts),
                     default=0.0)
        if spread > 1e-6:
            bent_vertices.append({"vertex": v, "spread": spread})

    fold_angle = {"V": 180, "M": -180, "F": 0, "B": 0}
    data = {
        "file_spec": 1.2,
        "file_creator": "OriLang fold_io",
        "file_classes": ["singleModel"],
        "frame_classes": ["creasePattern"],
        "frame_attributes": ["2D", "manifold", "orientable",
                             "convexFaces", "noCuts", "noJoins"],
        "vertices_coords": [[x, y] for x, y in cp.vertices],
        "edges_vertices": [list(e) for e in cp.edges],
        "edges_assignment": list(cp.assignments),
        "edges_foldAngle": [fold_angle[a] for a in cp.assignments],
        "edges_faces": edges_faces,
        "faces_vertices": [list(ring) for ring in cp.faces],
        "faces_edges": faces_edges,
        "faceOrders": face_orders,
        "file_frames": [{
            "frame_classes": ["foldedForm"],
            "frame_attributes": ["2D", "manifold", "orientable",
                                 "convexFaces"],
            "frame_parent": 0,
            "frame_inherit": True,
            "vertices_coords": folded_coords,
            "faceOrders": face_orders,
        }],
        "orilang:sheet_size": state.size,
        "orilang:layer_order": list(range(len(state.faces))),
        "orilang:face_transforms": [list(f.mat) for f in state.faces],
        "orilang:bent_edges": cp.diagnostics["bent_edges"],
        "orilang:bent_vertices": bent_vertices,
        "orilang:assignment_note":
            "M/V derived from the global layer order; hidden creases "
            "may be misassigned if that order is locally wrong "
            "(see crease_check Maekawa check).",
    }
    if title:
        data["file_title"] = title
    return data


def write_fold(state: FaceState, path, title: str | None = None) -> dict:
    data = state_to_fold(state, title)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
        fh.write("\n")
    return data


# ---------------------------------------------------------------- FOLD 入力

def _require(cond, msg):
    if not cond:
        raise ValueError(f"invalid FOLD: {msg}")


def fold_to_crease_pattern(data: dict) -> CreasePattern:
    """FOLD 辞書のキーフレーム（展開図）を読む。"""
    _require(isinstance(data, dict), "top level must be an object")
    for key in ("vertices_coords", "edges_vertices", "faces_vertices"):
        _require(key in data, f"missing {key} "
                               "(face graph reconstruction needs faces)")
    vertices = [(float(c[0]), float(c[1]))
                for c in data["vertices_coords"]]
    edges = []
    for e in data["edges_vertices"]:
        _require(len(e) == 2, f"edge must have 2 vertices: {e}")
        u, v = int(e[0]), int(e[1])
        _require(0 <= u < len(vertices) and 0 <= v < len(vertices),
                 f"edge vertex out of range: {e}")
        _require(u != v, f"degenerate edge: {e}")
        edges.append((u, v))
    assignments = data.get("edges_assignment", ["U"] * len(edges))
    _require(len(assignments) == len(edges),
             "edges_assignment length != edges_vertices length")
    for a in assignments:
        _require(a in ("M", "V", "B", "F", "U"),
                 f"unsupported edges_assignment {a!r} "
                 "(C/J are not implemented)")
    faces = []
    for ring in data["faces_vertices"]:
        _require(len(ring) >= 3, f"face with <3 vertices: {ring}")
        ring = [int(v) for v in ring]
        _require(all(0 <= v < len(vertices) for v in ring),
                 f"face vertex out of range: {ring}")
        faces.append(ring)
    size = data.get("orilang:sheet_size")
    return CreasePattern(vertices, edges, list(assignments), faces,
                         sheet_size=float(size) if size else None)


def read_fold(path) -> CreasePattern:
    with open(path, encoding="utf-8") as fh:
        return fold_to_crease_pattern(json.load(fh))


def _topo_order(n: int, constraints) -> list[int]:
    """制約 (下, 上) を満たす下→上順。閉路があればエラー。"""
    adj: list[set[int]] = [set() for _ in range(n)]
    indeg = [0] * n
    for lo, hi in constraints:
        if hi not in adj[lo]:
            adj[lo].add(hi)
            indeg[hi] += 1
    ready = sorted(i for i in range(n) if indeg[i] == 0)
    order = []
    while ready:
        i = ready.pop(0)
        order.append(i)
        for j in sorted(adj[i]):
            indeg[j] -= 1
            if indeg[j] == 0:
                ready.append(j)
        ready.sort()
    if len(order) != n:
        rest = sorted(set(range(n)) - set(order))
        raise ValueError(f"layer order constraints have a cycle "
                         f"involving faces {rest}")
    return order


def crease_pattern_to_state(cp: CreasePattern) -> FaceState:
    """展開図の山谷割り当てだけから平らに畳んだ状態を再構成する。

    面0を orig 座標のまま置き、隣の面へ伝播する: "F" なら同じ変換、
    "M"/"V" なら折り位置の共有辺で反射した変換。閉路で変換が
    食い違えば、その割り当てでは平らに畳めない（または曲がった
    ヒンジがある）のでエラー。重なり順は折り目隣接面同士の
    上下制約（谷なら BACK の面が上、山なら FRONT の面が上）を
    位相ソートしたもの。全体の剛体運動ぶんだけ元の状態と
    ずれることがある。"""
    n = len(cp.faces)
    _require(n > 0, "no faces")
    adj = cp.adjacency()
    mats: list[tuple | None] = [None] * n
    mats[0] = (1, 0, 0, 1, 0, 0)
    queue = [0]
    while queue:
        i = queue.pop(0)
        for j, ei, assign in adj[i]:
            if assign == "U":
                raise ValueError(f"edge {ei} is unassigned (U); "
                                 "cannot reconstruct folded state")
            if assign == "F":
                want = mats[i]
            elif assign in ("M", "V"):
                u, v = cp.edges[ei]
                p = apply(mats[i], cp.vertices[u])
                q = apply(mats[i], cp.vertices[v])
                want = compose(reflect_mat(p, q), mats[i])
            else:
                raise ValueError(f"edge {ei} assignment {assign!r} "
                                 "between two faces")
            if mats[j] is None:
                mats[j] = want
                queue.append(j)
            elif max(abs(a - b) for a, b in zip(mats[j], want)) > 1e-6:
                raise ValueError(
                    f"face {j} reached with two different transforms "
                    f"(via face {i}, edge {ei}): crease pattern is not "
                    "flat-foldable as assigned, or has a bent hinge")
    if any(m is None for m in mats):
        raise ValueError("face graph is disconnected")

    def side(mat):
        return "FRONT" if mat[0] * mat[3] - mat[1] * mat[2] > 0 else "BACK"

    constraints = []
    for ei, (f, g) in enumerate(cp.edges_faces):
        assign = cp.assignments[ei]
        if f is None or g is None or assign not in ("M", "V"):
            continue
        if side(mats[f]) == side(mats[g]):
            raise ValueError(f"edge {ei} ({assign}) joins faces of the "
                             "same side after reconstruction")
        want_upper_side = "BACK" if assign == "V" else "FRONT"
        upper = f if side(mats[f]) == want_upper_side else g
        constraints.append((g if upper == f else f, upper))
    order = _topo_order(n, constraints)
    size = cp.sheet_size
    if size is None:
        xs = [v[0] for v in cp.vertices]
        ys = [v[1] for v in cp.vertices]
        size = max(max(xs) - min(xs), max(ys) - min(ys))
    faces = [Face(cp.face_polygon(i), mats[i]) for i in order]
    return FaceState(faces, size)


def _mat_from_polygons(src, dst):
    """orig 多角形 -> 折り位置多角形の剛体変換を求め、検証する。"""
    # 面積最大の三角形になる3頂点を選ぶ
    best = None
    for i in range(len(src)):
        for j in range(i + 1, len(src)):
            for k in range(j + 1, len(src)):
                a = abs(_signed_area([src[i], src[j], src[k]]))
                if best is None or a > best[0]:
                    best = (a, i, j, k)
    _require(best and best[0] > 1e-12, "degenerate face polygon")
    _, i, j, k = best
    (x1, y1), (x2, y2), (x3, y3) = src[i], src[j], src[k]
    (u1, v1), (u2, v2), (u3, v3) = dst[i], dst[j], dst[k]
    den = (x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1)
    a = ((u2 - u1) * (y3 - y1) - (u3 - u1) * (y2 - y1)) / den
    b = ((u3 - u1) * (x2 - x1) - (u2 - u1) * (x3 - x1)) / den
    c = ((v2 - v1) * (y3 - y1) - (v3 - v1) * (y2 - y1)) / den
    d = ((v3 - v1) * (x2 - x1) - (v2 - v1) * (x3 - x1)) / den
    mat = (a, b, c, d, u1 - a * x1 - b * y1, v1 - c * x1 - d * y1)
    if (abs(a * a + c * c - 1) > 1e-6 or abs(b * b + d * d - 1) > 1e-6
            or abs(a * b + c * d) > 1e-6):
        raise ValueError("foldedForm face is not congruent to the "
                         "crease-pattern face (not a rigid fold)")
    for p, q in zip(src, dst):
        if math.dist(apply(mat, p), q) > 1e-6:
            raise ValueError(
                "foldedForm vertices do not match a single rigid "
                "transform per face (bent hinge?); use the "
                "orilang:face_transforms extension for exact state")
    return mat


def fold_to_state(data: dict) -> FaceState:
    """FOLD 辞書から FaceState を復元する。

    優先順位: orilang 拡張（厳密）> foldedForm フレーム +
    faceOrders > 展開図の山谷だけからの再構成。"""
    cp = fold_to_crease_pattern(data)
    n = len(cp.faces)
    size = cp.sheet_size
    if size is None:
        xs = [v[0] for v in cp.vertices]
        ys = [v[1] for v in cp.vertices]
        size = max(max(xs) - min(xs), max(ys) - min(ys))

    transforms = data.get("orilang:face_transforms")
    if transforms is not None:
        _require(len(transforms) == n,
                 "orilang:face_transforms length != faces")
        order = data.get("orilang:layer_order", list(range(n)))
        _require(sorted(order) == list(range(n)),
                 "orilang:layer_order is not a permutation of faces")
        faces = [Face(cp.face_polygon(i), tuple(transforms[i]))
                 for i in order]
        return FaceState(faces, size)

    folded_frame = None
    for frame in data.get("file_frames", []):
        if "foldedForm" in frame.get("frame_classes", []):
            folded_frame = frame
            break
    if folded_frame is not None and "vertices_coords" in folded_frame:
        coords = [(float(c[0]), float(c[1]))
                  for c in folded_frame["vertices_coords"]]
        _require(len(coords) == len(cp.vertices),
                 "foldedForm vertices_coords length mismatch")
        mats = [_mat_from_polygons(cp.face_polygon(i),
                                   [coords[v] for v in cp.faces[i]])
                for i in range(n)]
        # faceOrders [f, g, s] -> 上下制約
        constraints = []
        for f, g, s in folded_frame.get("faceOrders",
                                        data.get("faceOrders", [])):
            if s == 0:
                continue
            g_front = mats[g][0] * mats[g][3] - mats[g][1] * mats[g][2] > 0
            f_above = (s > 0) == g_front
            constraints.append((g, f) if f_above else (f, g))
        order = _topo_order(n, constraints) if constraints \
            else list(range(n))
        return FaceState([Face(cp.face_polygon(i), mats[i])
                          for i in order], size)

    return crease_pattern_to_state(cp)


def read_fold_state(path) -> FaceState:
    with open(path, encoding="utf-8") as fh:
        return fold_to_state(json.load(fh))
