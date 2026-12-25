"""前川・川崎定理、層順序の推移律、ポケット内外チェックのテスト。

意味論（crease_check 冒頭）: 対象は「平らに畳める展開図として
主張された CP」。不正な展開図フィクスチャを弾けることと、
実モデルでどこが通ってどこが既知の問題として引っかかるかを
固定する。
"""
import math
import pathlib

from compiler import run_source
from crease_check import (check_crease_pattern, check_layer_transitivity,
                          check_maekawa_kawasaki,
                          check_pocket_hinge_crossing, check_state)
from engine2 import Face, FaceState
from fold_io import CreasePattern, state_to_crease_pattern
from validate import panel_states


def final_state(name):
    return run_source(pathlib.Path(f"examples/{name}.ori2")
                      .read_text()).state


def kinds(violations):
    from collections import Counter
    return Counter(v.kind for v in violations)


# ---- 実モデル: 兜は全検査クリーン
kabuto = final_state("kabuto")
result = check_state(kabuto)
assert result == {"crease_pattern": [], "layer_transitivity": [],
                  "pocket_hinge_crossing": []}, result
print("kabuto final: Maekawa/Kawasaki/layer/pocket all clean")

# 鶴は中割り（reverse_points）の直前パネルまでクリーン。
# 最終状態は層再配置で全順序が局所的に壊れ、前川定理に6頂点で
# 違反し（川崎は全て満たす）、ポケットのヒンジ横切りが72件出る。
# これはモデルの誤りではなく全順序表現の限界の検出である
# （crease_check 冒頭の意味論参照）。既知の問題として固定する。
crane_states, _ = panel_states(
    pathlib.Path("examples/crane.ori2").read_text())
pre_reverse = crane_states[-2]
assert check_crease_pattern(
    state_to_crease_pattern(pre_reverse)) == []
assert check_pocket_hinge_crossing(pre_reverse) == []
crane = final_state("crane")
crane_cp_violations = check_maekawa_kawasaki(
    state_to_crease_pattern(crane))
assert kinds(crane_cp_violations) == {"maekawa": 6}, crane_cp_violations
assert len(check_pocket_hinge_crossing(crane)) == 72
print("crane pre-reverse clean; final: 6 Maekawa violations "
      "(known layer-order issue), 0 Kawasaki, 72 hinge crossings")

# こうはくも中割り直前（panel 17）までクリーン、最終状態は
# 曲がったヒンジ（頭の中割り）も加わり前川14・川崎8・横切り296。
kohaku_states, _ = panel_states(
    pathlib.Path("examples/crane_kohaku.ori2").read_text())
assert check_crease_pattern(
    state_to_crease_pattern(kohaku_states[16])) == []
assert check_pocket_hinge_crossing(kohaku_states[16]) == []
kohaku = final_state("crane_kohaku")
kohaku_violations = check_maekawa_kawasaki(
    state_to_crease_pattern(kohaku))
assert kinds(kohaku_violations) == {"maekawa": 14, "kawasaki": 8}, \
    kohaku_violations
assert len(check_pocket_hinge_crossing(kohaku)) == 296
print("kohaku panel17 clean; final: 14 Maekawa + 8 Kawasaki "
      "(known layer-order/bent-hinge issue), 296 hinge crossings")


# ---- 手作りフィクスチャ: 扇形 CP（中心が唯一の内部頂点）
def fan_cp(angles_deg, assignments):
    """中心頂点から境界へ放射状の折り目がある CP。"""
    center = (50.0, 50.0)
    boundary = [(50 + 50 * math.cos(math.radians(a)),
                 50 + 50 * math.sin(math.radians(a)))
                for a in angles_deg]
    vertices = [center] + boundary
    n = len(boundary)
    edges = [(0, 1 + i) for i in range(n)] + \
            [(1 + i, 1 + (i + 1) % n) for i in range(n)]
    assigns = list(assignments) + ["B"] * n
    faces = [[0, 1 + i, 1 + (i + 1) % n] for i in range(n)]
    return CreasePattern(vertices, edges, assigns, faces)


# 正常: 90°×4、山1谷3（前川 |1-3|=2、川崎 90+90=180）
assert check_maekawa_kawasaki(fan_cp([0, 90, 180, 270],
                                     ["V", "V", "V", "M"])) == []
# 前川だけ違反: 山2谷2（川崎は満たす）
v = check_maekawa_kawasaki(fan_cp([0, 90, 180, 270],
                                  ["V", "V", "M", "M"]))
assert kinds(v) == {"maekawa": 1}, v
# 川崎だけ違反: 扇形 80/100/80/100、交互和 160/200（前川は満たす）
v = check_maekawa_kawasaki(fan_cp([0, 80, 180, 260],
                                  ["V", "V", "V", "M"]))
assert kinds(v) == {"kawasaki": 1}, v
# 次数3の内部頂点: 両方違反
v = check_maekawa_kawasaki(fan_cp([0, 120, 240], ["V", "V", "M"]))
assert kinds(v) == {"maekawa": 1, "kawasaki": 1}, v
# 直線の折り目上の分割点（谷2本が一直線）は正常
assert check_maekawa_kawasaki(fan_cp([0, 180], ["V", "V"])) == []
# 折り目が内部頂点で曲がる（谷2本が90°）は川崎違反
v = check_maekawa_kawasaki(fan_cp([0, 90], ["V", "V"]))
assert kinds(v) == {"kawasaki": 1}, v
# 未割り当て辺は検査不能として弾く
v = check_maekawa_kawasaki(fan_cp([0, 90, 180, 270],
                                  ["V", "V", "U", "M"]))
assert kinds(v) == {"unassigned": 1}, v
assert check_maekawa_kawasaki(
    fan_cp([0, 90, 180, 270], ["V", "V", "V", "M"]),
    allow_unassigned=True) == []
print("handmade Maekawa/Kawasaki fixtures: valid pass, invalid rejected")

# 構造違反: 2面に属する辺が B、1面だけの辺が V
cp = fan_cp([0, 90, 180, 270], ["V", "V", "V", "M"])
cp.assignments[0] = "B"
assert "structure" in kinds(check_crease_pattern(cp))
cp = fan_cp([0, 90, 180, 270], ["V", "V", "V", "M"])
cp.assignments[-1] = "V"
assert "structure" in kinds(check_crease_pattern(cp))
print("structural fixtures rejected")

# ---- 層順序の推移律: 閉路フィクスチャを弾く
assert check_layer_transitivity([(0, 1), (1, 2), (0, 2)]) == []
v = check_layer_transitivity([(0, 1), (1, 2), (2, 0)])
assert kinds(v) == {"layer_cycle": 1}, v
assert v[0].data["cycle"][0] == v[0].data["cycle"][-1]
v = check_layer_transitivity([(0, 0)])
assert kinds(v) == {"layer_cycle": 1}, v
print("layer-order transitivity: cycle fixtures rejected")

# ---- ポケット: 袋の中の面がヒンジを横切る合成フィクスチャ
# 下壁 A（下半分）、上壁 B（上半分を y=50 で折り返して A に重ねる）、
# その間の面 X。X がヒンジ y=50 を横切れば不可能、袋の中に
# 収まっていれば正常。
wall_a = Face([(0, 0), (100, 0), (100, 50), (0, 50)])
wall_b = Face([(0, 50), (100, 50), (100, 100), (0, 100)],
              (1, 0, 0, -1, 0, 100))          # y=50 で反射
crossing = Face([(40, 40), (60, 40), (60, 60), (40, 60)])
inside = Face([(40, 10), (60, 10), (60, 30), (40, 30)])
v = check_pocket_hinge_crossing(FaceState([wall_a, crossing, wall_b]))
assert kinds(v) == {"pocket_hinge_crossing": 1}, v
assert v[0].faces == (0, 1, 2), v
assert check_pocket_hinge_crossing(
    FaceState([wall_a, inside, wall_b])) == []
print("pocket hinge-crossing fixture: crossing rejected, inside OK")
print("test_crease_check: all OK")
