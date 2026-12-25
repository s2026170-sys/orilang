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
# 関係から山谷を読むのはヒンジで実際に接している（局所スタックで
# 隣接する）面同士だけにしたため、履歴との食い違いも0件
# （SPEC section 20）
kabuto = final_state("kabuto")
result = check_state(kabuto)
assert result["crease_pattern"] == [], result
assert result["layer_relations"] == [], result
assert result["pocket_hinge_crossing"] == [], result
assert result["bent_hinges"] == [], result
assert result["assignment_disagreements"] == [], result
print("kabuto final: all checks clean")

# 鶴・こうはくは最終状態まで前川・川崎クリーン（履歴からの山谷
# 割り当てと領域ごとの部分順序、こうはくは首行き先の正確な円上
# 座標。旧・全順序割り当てでは鶴6頂点、こうはく14頂点＋川崎8で
# 違反していた。SPEC section 19）。
# ポケットのヒンジ横切りも0: reverse_points が stump を全て
# 最下層へ降格させ、束の挿入深さが中心から S/2 層ずれていた
# （鶴32・こうはく128）。留まった面を元の順序で保持して直した
# （SPEC section 20）。検査は弱めていない。
crane_states, _ = panel_states(
    pathlib.Path("examples/crane.ori2").read_text())
pre_reverse = crane_states[-2]
assert check_crease_pattern(
    state_to_crease_pattern(pre_reverse)) == []
assert check_pocket_hinge_crossing(pre_reverse) == []
crane = final_state("crane")
assert check_maekawa_kawasaki(state_to_crease_pattern(crane)) == []
assert check_pocket_hinge_crossing(crane) == []
print("crane final: all checks clean (pocket 32 -> 0)")

kohaku_states, _ = panel_states(
    pathlib.Path("examples/crane_kohaku.ori2").read_text())
assert check_crease_pattern(
    state_to_crease_pattern(kohaku_states[16])) == []
assert check_pocket_hinge_crossing(kohaku_states[16]) == []
kohaku = final_state("crane_kohaku")
assert check_maekawa_kawasaki(state_to_crease_pattern(kohaku)) == []
assert check_pocket_hinge_crossing(kohaku) == []
print("kohaku final: all checks clean (pocket 128 -> 0)")

# 舟・コップ・閉じた沈め折り・風船も最終状態クリーン。風船は
# waterbomb 崩しの層順序（big=外壁、small=内側で接する）と
# 口角差し込みの束（2層）を直したことで、前川5・川崎4・
# ポケット4・曲がったヒンジ4が全て0になった（SPEC section 20。
# 旧状態は定理の適用外ではなく物理的に不可能な層順序と
# 不完全な束だった）。
for name in ("cup2", "sink_closed", "balloon"):
    result = check_state(final_state(name))
    assert all(not v for v in result.values()), (name, result)
    print(f"{name} final: all checks clean")

# 舟の最終状態もクリーン: 中心頂点 (50,75) で軸折り目2本が
# 平らに開いた状態（F）であり、畳まれた折り目だけでは M1 V5 に
# なる。前川定理は全折り目が畳まれた展開図に対する定理なので、
# 開いた折り目を含む頂点では一般化した形
# |M-V| <= F+2（偶奇一致）を適用する（crease_check 冒頭参照）。
# 旧固定値「前川1件」はこの定理適用形の誤りと、open_pocket_squash
# の束順序・軸折り目記録の誤りによるものだった。
boat = check_state(final_state("boat"))
assert all(not v for v in boat.values()), boat
print("boat final: all checks clean")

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
# 一般化前川: 平らに開いた折り目 F を含む頂点。舟中心のように
# M3/V3/F2 や M1/V5/F2 は実現可能で通るが、|M-V| > F+2 や
# 偶奇不一致は弾く。F が無い M2/V2 は上のとおり依然弾く。
_angles = [0, 45, 90, 135, 180, 225, 270, 315]
assert check_maekawa_kawasaki(fan_cp(
    _angles, ["F", "M", "M", "M", "F", "V", "V", "V"])) == []
assert check_maekawa_kawasaki(fan_cp(
    _angles, ["F", "M", "V", "V", "F", "V", "V", "V"])) == []
v = check_maekawa_kawasaki(fan_cp(
    _angles, ["F", "M", "M", "M", "F", "M", "M", "M"]))
assert kinds(v) == {"maekawa": 1}, v          # M6/V0/F2: 6 > 2+2
v = check_maekawa_kawasaki(fan_cp(
    [45, 90, 135, 180, 225, 270, 315],
    ["M", "M", "M", "F", "V", "V", "V"]))
assert kinds(v) == {"maekawa": 1}, v          # M3/V3/F1: 偶奇不一致
print("generalized Maekawa (flat creases): valid pass, invalid rejected")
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
