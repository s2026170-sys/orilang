# OriLang

折り紙の折図を、実行可能かどうか検証できる形で書く言語。
マークアップではなく、字句解析 → 構文解析 → バイトコード →
スタックVMで動く本格的なプログラミング言語（変数・関数・ループ・
条件分岐・日本語識別子）。紙は「層の重なり」ではなく、元のシートで
辺を共有してつながった**面グラフ**として表すので、袋状・ポケット・
重なりの区別がつき、実行できない折りはエンジンが弾く。層順序は
全順序リストではなく領域ごとの部分順序で持ち、織り込み（領域に
よって上下が入れ替わる状態）を表現できる。山谷割り当ては操作ごとの
折り目履歴（シート表基準）から導き、鶴・こうはくの最終状態は
前川・川崎定理を満たす（SPEC §19）。

仕様は [SPEC.md](SPEC.md)。設計原則: 実行できない折図は書けない、
近似は近似と明記する、立体化（羽を広げる等）は対象外で平らな
工程までを対象にする。

## 例

```python
paper(100, BACK);                       # 白面を上にして開始
fold_flap([[(100, 100), (0, 0)]], (0, 100), (100, 0), "ALL", "TOP", VALLEY);
# 層は面相対に指せる: front_at(点, 枚数) / face_at(点) / orig_rect(...)
# 点も相対に指せる: tip(1, 1) / vertex((99, 101)) / midpoint(a, b)
tuck_into_pocket((0, 0), (50, 50), (0, 50), (50, 0),
                 orig_rect(50, 0, 100, 50), front_at((31.25, 31.25), 3));
```

主な組み込み: `fold_p2p` / `fold_line` / `fold_flap`（層選択付き折り）、
`collapse_pocket`（つぶし折り）、`petal_fold`（花弁折り）、
`inside_reverse` / `outside_reverse`（中割り/かぶせ）、
`sink`（開いた沈め折り）/ `sink_closed`（閉じた沈め折り）、
`crimp`（段折り）、
`tuck_into_pocket`（ポケットへ差し込む）、`turn_over` / `show` /
`mark_turn_over`（裏返し記号は裏返す前のコマに）。

操作コマには必ず操作前の図形＋矢印（始点黒丸・終点矢じり、
谷折り青破線・山折り赤一点鎖線・重なり線・見えている境界線）、
次コマに操作後の図形。全コマ同じ倍率。

## 検証済みモデル

- 鶴 16コマ（`examples/crane.ori2`）
- 兜 11コマ（`examples/kabuto.ori2`）
- こうはくつる1 再現 19コマ（`examples/crane_kohaku.ori2`）

## 使い方

```bash
python3 compiler.py examples/crane.ori2     # 実行してSVGを生成
python3 validate.py examples/crane.ori2     # 折図として検証
python3 ai_runner.py examples/kabuto.ori2   # AI出力の抽出・実行・検証
python3 dataset_generator.py 100            # ランダム折りデータ (JSONL)
for t in test_*.py; do python3 $t; done     # 全テスト
```
