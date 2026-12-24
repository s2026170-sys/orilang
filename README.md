# Origami AI / OriLang

折り紙AIの第一歩として、折り紙の「言語」OriLang v0.1 と、それを動かす
幾何学エンジン・折図SVGレンダラー・学習データ生成器。

## OriLang v0.1

状態は「層（レイヤー）の重なり」として表す。各層は多角形＋表裏（FRONT/BACK）。
下から上へ Z 順に並ぶ。

```
<STATE step="1">
  L0 SIDE=FRONT Z=0 POLY=(0.0,100.0) (100.0,0.0) (100.0,100.0)
  L1 SIDE=BACK  Z=1 POLY=(100.0,100.0) (100.0,0.0) (0.0,100.0)
</STATE>
```

操作は5つだけ:

| コマンド | 意味 |
|---|---|
| `PAPER 100` | 100x100の正方形から開始 |
| `FOLD_P2P (0,0)->(100,100) TYPE=VALLEY` | 点と点を合わせて谷折り |
| `FOLD_LINE (0,50)-(100,50) MOVE=+ TYPE=MOUNTAIN` | 直線で山折り（MOVEは動かす側） |
| `TURN_OVER` | 裏返す |
| `ROTATE 90` | 回転する |

折ると、動いた部分は折り線で線対称に反転し、表裏が入れ替わり、
谷折りなら一番上、山折りなら一番下に入る。

## 使い方

```bash
python3 main.py examples/triangle.ori   # 状態を出力し output/triangle.svg を生成
python3 dataset_generator.py 100        # ランダム折りの学習データ output/dataset.jsonl
```

## 次のステップ

1. 基本形（鶴・兜・コップ等）をOriLangで書いて語彙を検証する
2. 中割り折り・かぶせ折り等のマクロ命令を追加する
3. 合成データで小型LLMをLoRA学習し、「状態→次の一手」「完成形→逆算」を覚えさせる
4. 折図に折り線・矢印（谷=破線、山=一点鎖線）を描く

## AI変換・検証エンジン (ai_runner.py)

AIはOriLangコードを書くだけでよい。`ai_runner.py` がAIの返事から
コードブロックを抜き出し、1行ずつ実行して次を検証する。

- 文法エラー・存在しない命令を、行番号つきで弾く
- 折り線が今の形を実際に切っているか（紙の外の座標で全体が
  テレポートするような折りを弾く）
- 各ステップで紙の総面積が保存されているか（100x100なら10000）
- 失敗したら「何ステップ目のどの行が、なぜダメか。そこだけ直して
  全体を再送せよ」という、AIが自己修正に使えるフィードバックを返す
- 成功・途中までの折図SVGを `output/<名前>_checked.svg` に描く

```bash
python3 ai_runner.py examples/cup.ori
echo 'PAPER 100' | python3 ai_runner.py -   # AI出力をそのまま流し込む
python3 ai_runner.py --json examples/cup.ori
```

### 分かった言語の不足（鶴への壁）

今のエンジンは折り線にかかる**全レイヤーを一緒に**折る。鶴の
花びら折り・袋を開く操作は「上の1枚だけ折る／ポケットを開く」が
必要なので、`LAYERS=TOP` のようなレイヤー選択と `OPEN_POCKET` 的な
マクロが次に要る。
