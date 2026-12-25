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


# ---- 実モデル: 兜は定理・関係・ポケットともクリーン。
# 履歴記録と局所関係の食い違いが1辺だけ残る（差し込みの折り目
# (50,0)-(100,50): 記録 V が正しく前川は満たす。関係側がその
# ヒンジ近傍で逆向きなのは既知の限界として固定する）
kabuto = final_state("kabuto")
result = check_state(kabuto)
assert result["crease_pattern"] == [], result
assert result["layer_relations"] == [], result
assert result["pocket_hinge_crossing"] == [], result
assert result["bent_hinges"] == [], result
assert len(result["assignment_disagreements"]) == 1, result
print("kabuto final: Maekawa/Kawasaki/layer/pocket clean, "
      "1 assignment disagreement (known)")

# 鶴・こうはくは最終状態まで前川・川崎クリーン（履歴からの山谷
# 割り当てと領域ごとの部分順序、こうはくは首行き先の正確な円上
# 座標。旧・全順序割り当てでは鶴6頂点、こうはく14頂点＋川崎8で
# 違反していた。SPEC section 19）。
# ポケットのヒンジ横切りは残る: 関係の遷移導出（局所スタックへの
# 挿入深さ）が、壁の間に来るはずのない面を壁の間に置く場所が
# あるためで、数値を既知の限界として固定する（検査は弱めない）。
crane_states, _ = panel_states(
    pathlib.Path("examples/crane.ori2").read_text())
pre_reverse = crane_states[-2]
assert check_crease_pattern(
    state_to_crease_pattern(pre_reverse)) == []
assert check_pocket_hinge_crossing(pre_reverse) == []
crane = final_state("crane")
assert check_maekawa_kawasaki(state_to_crease_pattern(crane)) == []
assert len(check_pocket_hinge_crossing(crane)) == 32
print("crane final: Maekawa/Kawasaki clean, "
      "32 pocket hinge crossings (known limitation)")

kohaku_states, _ = panel_states(
    pathlib.Path("examples/crane_kohaku.ori2").read_text())
assert check_crease_pattern(
    state_to_crease_pattern(kohaku_states[16])) == []
assert check_pocket_hinge_crossing(kohaku_states[16]) == []
kohaku = final_state("crane_kohaku")
assert check_maekawa_kawasaki(state_to_crease_pattern(kohaku)) == []
assert len(check_pocket_hinge_crossing(kohaku)) == 128
print("kohaku final: Maekawa/Kawasaki clean, "
      "128 pocket hinge crossings (known limitation)")

# 舟・コップ・閉じた沈め折りも最終状態クリーン。風船は口角
# 差し込みの曲がったヒンジ4辺に接する頂点で前川5・川崎4が残り、
# 中心頂点は waterbomb 崩しの層配置と履歴が食い違う（既知の
# 限界として数値を固定する。定理の前提である平らなヒンジが
# 崩れている頂点では違反が出て当然で、検査は弱めない）。
for name in ("boat", "cup2", "sink_closed"):
    result = check_state(final_state(name))
    assert all(not v for v in result.values()), (name, result)
    print(f"{name} final: all checks clean")
balloon = check_state(final_state("balloon"))
assert kinds(balloon["crease_pattern"]) == \
    {"maekawa": 5, "kawasaki": 4}, balloon
assert len(balloon["bent_hinges"]) == 4, balloon
assert len(balloon["pocket_hinge_crossing"]) == 4, balloon
print("balloon final: Maekawa 5 / Kawasaki 4 at bent-hinge "
      "vertices (known limitation)")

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
