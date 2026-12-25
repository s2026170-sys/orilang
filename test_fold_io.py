"""展開図（CP）/ FOLD 入出力のテスト。

鶴・兜・こうはくの最終状態で往復（FaceState -> FOLD -> FaceState）
し、面グラフ（面・接続・山谷）と変換・重なり順が復元できることを
確かめる。拡張を外した場合の復元範囲（foldedForm / 山谷だけ）も
明記してテストする。
"""
import json
import math
import pathlib
import tempfile

from compiler import run_source
from engine2 import compose, invert
from fold_io import (crease_pattern_to_state, fold_to_crease_pattern,
                     fold_to_state, read_fold, read_fold_state,
                     state_to_crease_pattern, state_to_fold, write_fold)

MODELS = ["crane", "kabuto", "crane_kohaku", "balloon"]


def final_state(name):
    return run_source(pathlib.Path(f"examples/{name}.ori2")
                      .read_text()).state


def canonical_polygon(poly):
    """共線頂点を除き、開始点をそろえた多角形（往復比較用）。"""
    pts = [(round(x, 6), round(y, 6)) for x, y in poly]
    changed = True
    while changed and len(pts) > 3:
        changed = False
        for i in range(len(pts)):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            cross = ((b[0] - a[0]) * (c[1] - a[1])
                     - (b[1] - a[1]) * (c[0] - a[0]))
            if abs(cross) < 1e-9:
                pts.pop(i)
                changed = True
                break
    start = min(range(len(pts)), key=lambda i: pts[i])
    return pts[start:] + pts[:start]


for name in MODELS:
    state = final_state(name)
    cp = state_to_crease_pattern(state)
    data = state_to_fold(state, title=name)

    # FOLD の必須フィールドと割り当ての範囲
    for key in ("vertices_coords", "edges_vertices", "edges_assignment",
                "faces_vertices", "faces_edges", "edges_faces",
                "faceOrders", "file_frames"):
        assert key in data, (name, key)
    assert set(data["edges_assignment"]) <= {"M", "V", "B", "F"}, name
    assert len(data["faces_vertices"]) == len(state.faces), name
    assert data["frame_classes"] == ["creasePattern"], name
    assert data["file_frames"][0]["frame_classes"] == ["foldedForm"], name
    # 面は反時計回り（FOLD 仕様）
    for ring in data["faces_vertices"]:
        poly = [data["vertices_coords"][v] for v in ring]
        signed = sum(poly[i][0] * poly[(i + 1) % len(poly)][1]
                     - poly[(i + 1) % len(poly)][0] * poly[i][1]
                     for i in range(len(poly)))
        assert signed > 0, (name, ring)
    # 内部辺は2面、縁は1面。B は縁だけ
    for (f, g), assign in zip(data["edges_faces"],
                              data["edges_assignment"]):
        assert (assign == "B") == ((f is None) != (g is None)), \
            (name, f, g, assign)

    # JSON 文字列を経由した往復で面グラフ・変換・順序が復元できる
    restored = fold_to_state(json.loads(json.dumps(data)))
    assert len(restored.faces) == len(state.faces), name
    assert restored.size == state.size, name
    for orig_face, new_face in zip(state.faces, restored.faces):
        assert canonical_polygon(orig_face.orig) == \
            canonical_polygon(new_face.orig), name
        assert max(abs(a - b) for a, b in
                   zip(orig_face.mat, new_face.mat)) < 1e-9, name
        assert orig_face.side == new_face.side, name
    # 接続（面グラフ）と山谷割り当ても往復で不変
    cp2 = state_to_crease_pattern(restored)
    assert cp2.vertices == cp.vertices, name
    assert cp2.edges == cp.edges, name
    assert cp2.assignments == cp.assignments, name
    assert cp2.adjacency() == cp.adjacency(), name
    # partial order and crease history round-trip exactly
    assert restored.layer_relations == state.layer_relations, name
    assert restored.creases == state.creases, name
    # every folded hinge assignment comes from history, none from
    # a total-order estimate (SPEC section 19)
    sources = cp.diagnostics["assignment_sources"]
    assert set(sources) <= {"history", "flat", "boundary"}, \
        (name, set(sources))
    assert cp.diagnostics["assignment_disagreements"] == [] \
        or name == "kabuto", name
    print(f"{name}: faces={len(state.faces)} vertices={len(cp.vertices)} "
          f"edges={len(cp.edges)} "
          f"M={cp.assignments.count('M')} V={cp.assignments.count('V')} "
          f"F={cp.assignments.count('F')} B={cp.assignments.count('B')} "
          f"bent_edges={len(cp.diagnostics['bent_edges'])} round-trip OK")

    # ファイル経由の往復
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / f"{name}.fold"
        write_fold(state, path, title=name)
        assert read_fold(path).assignments == cp.assignments, name
        from_file = read_fold_state(path)
        assert len(from_file.faces) == len(state.faces), name

# 曲がったヒンジの診断: 鶴・兜・こうはく最終状態には無い
# （こうはくの首行き先を正確な円上に直したため、頭の中割りでも
# ヒンジは一致する。SPEC section 19）
for name in MODELS:
    assert state_to_crease_pattern(final_state(name)) \
        .diagnostics["bent_edges"] == [], name

# orilang 拡張を外しても foldedForm + faceOrders から復元できる
# （faceOrders は領域を持てないので、織り込みの組は面積の大きい
# 向きだけが残る。正確な関係は拡張経由でのみ往復する）
for name in MODELS:
    state = final_state(name)
    data = {k: v for k, v in state_to_fold(state).items()
            if not k.startswith("orilang:")}
    restored = fold_to_state(json.loads(json.dumps(data)))
    assert len(restored.faces) == len(state.faces), name
    print(f"{name}: foldedForm-only reconstruction OK")
# 山谷割り当てだけからの再構成: 変換は全体の剛体運動を除いて一致する。
# 重なり順は隣接面の制約から決まる範囲まで（兜では全ての重なり組の
# 順序は決まらない）ので、ここでは変換の一致だけを主張する。
for name in MODELS:
    state = final_state(name)
    cp = state_to_crease_pattern(state)
    rebuilt = crease_pattern_to_state(cp)
    assert len(rebuilt.faces) == len(state.faces), name
    # orig 重心で面を対応付ける（重心は全て異なる）
    def centroid(face):
        return (round(sum(p[0] for p in face.orig) / len(face.orig), 6),
                round(sum(p[1] for p in face.orig) / len(face.orig), 6))
    by_centroid = {centroid(f): f for f in state.faces}
    assert len(by_centroid) == len(state.faces), name
    first = rebuilt.faces[0]
    global_motion = compose(by_centroid[centroid(first)].mat,
                            invert(first.mat))
    for face in rebuilt.faces:
        want = compose(global_motion, face.mat)
        got = by_centroid[centroid(face)].mat
        assert max(abs(a - b) for a, b in zip(want, got)) < 1e-6, name
    print(f"{name}: crease-pattern-only reconstruction OK "
          "(transforms match up to rigid motion)")
# 風船も山谷だけから再構成できる（旧・曲がったヒンジは
# 不完全な差し込み束が原因で、束を2層に直して消えた。
# SPEC section 20）


# Woven pair: standard faceOrders must OMIT the pair (unknown),
# never assert one direction globally or both directions on a
# tie; exact regions round-trip via the extension.  A non-rigid
# extension transform is rejected.
from engine2 import Face, FaceState
from layer_order import LayerRelation
_woven = FaceState(
    [Face([(0, 0), (50, 0), (50, 100), (0, 100)]),
     Face([(50, 0), (100, 0), (100, 100), (50, 100)],
          (-1, 0, 0, 1, 100, 0))],
    100,
    layer_relations=(
        LayerRelation(0, 1, ((0, 0), (50, 0), (50, 50), (0, 50))),
        LayerRelation(1, 0, ((0, 50), (50, 50), (50, 100), (0, 100)))))
_fold = state_to_fold(_woven)
assert _fold["faceOrders"] == [], _fold["faceOrders"]
_back = fold_to_state(_fold)
assert _back.topmost_at((25, 25)) == 0
assert _back.topmost_at((25, 75)) == 1
_fold["orilang:face_transforms"][0] = [2, 0, 0, 1, 0, 0]
try:
    fold_to_state(_fold)
    raise AssertionError("non-rigid transform accepted")
except ValueError as e:
    assert "not rigid" in str(e), e
print("woven faceOrders omitted; extension exact; non-rigid rejected")

# 不正な FOLD フィクスチャは弾く
bad_fixtures = [
    {},                                                     # 必須欠落
    {"vertices_coords": [[0, 0]], "edges_vertices": [[0, 5]],
     "faces_vertices": [[0, 0, 0]]},                        # 範囲外
    {"vertices_coords": [[0, 0], [1, 0], [0, 1]],
     "edges_vertices": [[0, 1]], "edges_assignment": ["X"],
     "faces_vertices": [[0, 1, 2]]},                        # 不正な割り当て
    {"vertices_coords": [[0, 0], [1, 0], [0, 1]],
     "edges_vertices": [[0, 1]], "edges_assignment": ["C"],
     "faces_vertices": [[0, 1, 2]]},                        # 未実装の C
    {"vertices_coords": [[0, 0], [1, 0], [0, 1]],
     "edges_vertices": [[0, 1], [1, 2]],
     "edges_assignment": ["B"],
     "faces_vertices": [[0, 1, 2]]},                        # 長さ不一致
]
for bad in bad_fixtures:
    try:
        fold_to_crease_pattern(bad)
        raise AssertionError(f"bad FOLD accepted: {bad}")
    except ValueError:
        pass
print("invalid FOLD fixtures rejected:", len(bad_fixtures))

print("test_fold_io: all OK")
