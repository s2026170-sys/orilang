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
# bundle_at(点, 枚数) は束を原シート同一性で捕捉し、分割後も全片を指す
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

## パッケージとして使う

フラット構成のまま配布する（テスト群が `engine2` / `compiler` /
`validate` 等を直接importするため、srcレイアウトへは移さない。
配布物は `pyproject.toml` の `py-modules` に挙げたライブラリ
モジュールのみで、テスト・ラベル/描画スクリプト・`ai_runner.py`
等はリポジトリ側に残る）。

```bash
pip install .                # orilang コマンドが入る
pip install '.[png]'         # PNG描画用に Pillow も入れる
python3 -m pip wheel . --no-build-isolation -w /tmp/dist   # wheel作成
```

```bash
orilang run examples/crane.ori2 --svg crane.svg --png crane.png --rotate 45
orilang validate examples/*.ori2          # 全コマ検証（複数ファイル可）
orilang render examples/kabuto.ori2       # 検証して kabuto.svg を書く
orilang export-fold examples/crane.ori2 crane.fold   # 最終状態をFOLDへ
orilang import-fold crane.fold --svg crane_fold.svg  # FOLDを読んで検査・描画
orilang examples/cup.ori2                 # run の省略形
```

`run` / `render` / `export-fold` は既定で先に検証し、不正な折図
では出力を作らない（`--no-validate` で省略可）。終了コードは
0=正常、1=プログラム/折図が不正、2=使い方・入出力・Pillow不足。

検証のコマの意味論: 1コマ = 状態を変える組み込み
（`fold_*` / `collapse_*` / `tuck_*` / `turn_over` / `show` 等）
の1回の実行で、実行順に並ぶ。`while` / `for` / 関数の中の操作も
実行された回数だけコマになるので、複数行ブロックのプログラム
（`examples/accordion.ori2`、`examples/cup.ori2`）も検証できる。
`let` / `print` 等の計算はコマを作らない。`reorient()` はコマを
作らずに状態を変えるので、次に `show()` で新しい向きのコマを
作ること（しないと矢印が古い向きのコマに描かれるため検証で弾く）。

Pythonから使う場合:

```python
from validate import validate_source, panel_records
problems = validate_source(open("examples/accordion.ori2").read())
panels, vm = panel_records(open("examples/cup.ori2").read())
# panels[i].name / .line / .state / .arrow
```

## ブラウザで実行して画像をダウンロード

自分の手元でプログラムを実行し、折図画像をダウンロードできる
ローカルWeb画面（Python標準ライブラリのみ、PNG描画だけ Pillow
があれば使う。無ければSVGのみ）:

```bash
python3 orilang_server.py            # http://127.0.0.1:8765 を開く
python3 orilang_server.py --port 9000
```

例を選ぶかコードを貼って「実行」すると、検証を通った場合だけ
折図が表示され、PNG / SVG をダウンロードできる。検証を通らない
プログラムは画像を作らず、エラーを表示する（CLIの既定動作と同じ）。
127.0.0.1 のみにバインドするので外部には公開されない。

Colabでも実行できる: GitHubで `orilang_colab.ipynb` を開き、
「Open in Colab」ボタン（無ければ colab.research.google.com の
「ファイル → ノートブックを開く → GitHub」でこのリポジトリを指定）
から開いて、上から順にセルを実行する。例の実行・自分のコードの
実行・PNG/SVGダウンロードまでできる。

## ライセンス

MIT（[LICENSE](LICENSE)）。
