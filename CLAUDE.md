# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 最初に

- **`HANDOFF.md` がマスター文書**。仕様、バランス目標、公開方針、次のタスク、「やらないと決めたこと」（9章）はそこにある。仕様や決定を変えたら HANDOFF.md も更新する。
- コメント・文書は日本語。

## コマンド

Windows では Python に **`PYTHONUTF8=1` が必須**。付けないとテストが cp932 で読もうとして `t_difficulty_curve` が `UnicodeDecodeError` で落ちる（コードの不具合ではない）。

```bash
# 開発サーバー（テストにも必要。file:// では fetch が効かず音が鳴らない）
python -m http.server 8765 --bind 127.0.0.1 -d src

# 全テスト（上のサーバーを起動したまま。45/45 が通ること）
PYTHONUTF8=1 python tests/test_game.py

# 公開用ビルド（dist/ に両モード版・classic・fever の3フォルダと zip）
python tools/build_release.py v1

# ランキングサーバー（worker/ で。初回は npm install）
npm run dev       # 手元のサーバー（8787番）。本番のデータには触れない
npm run deploy    # 本番へ（D1 のマイグレーションも適用）

# ランキングの通しテスト（8765番と 8787番の両方を起動したまま。約2分）
PYTHONUTF8=1 python tests/test_ranking.py
```

初回のみ: `pip install playwright` → `playwright install chromium`、`tests/` で `npm install`。

**1件だけテストする**: `test_game.py` は pytest ではなく自前ランナーで、絞り込みの引数はない。一時スクリプトで `test_game` を import し、`results` を絞ってから `main()` を呼ぶ:

```python
import sys; sys.path.insert(0, 'tests')
import test_game as t
t.results[:] = [f for f in t.results if 'single_clear' in f.__name__]
t.main()
```

**静的チェック**: `src/index.html` の `<script>` の中身を `tests/game.js` に抜き出し、`tests/` で `node --check game.js` と `npx eslint game.js`（抜き出し方は HANDOFF.md 5章）。`npm test` はダミー。

**バランス測定**（難易度の定数を変えたら実行し、HANDOFF.md 3章の目標と比べる。8765番のサーバーが必要）:

```bash
# クラシック: [[名前, PRESSURE.perLevel, AUTO.minRows]] 局数 手数上限
PYTHONUTF8=1 python tests/run_exp.py '[["base",0.15,4]]' 20 400
# フィーバー: [[名前, 1手の思考時間ms, FEVERの上書き(省略可)]] 局数
PYTHONUTF8=1 python tests/fever_exp.py '[["base",800]]' 10
```

`run_exp.py` は3つ目を省くと minRows=2 で測る。ゲームの現在値は4なので必ず指定する。

## 構造

ゲーム本体は `src/index.html` 1ファイル（HTML＋CSS＋1つの IIFE、外部ライブラリなし。外部通信はランキングだけ）。状態は IIFE 内の `let` 変数に置かれ、`loop()` が毎フレーム `update(dt)`（ロジック）→ `draw(t)`（canvas 描画）を呼ぶ。

**状態機械**（`update()`）: `idle` →（`beginMove`）→ `fall` → `anim` → `check` → そろっていれば `flash` → `applyClear` → `fall` に戻って連鎖。そろっていなければ `endSettle()` が、せり上がり（`rise`）・ゲームオーバー（`over`）・`idle` に分ける。COMBO、追加のせり上がり、自動せり上がり、セーブはすべて `endSettle()` に集まっている。

**2モードの違いは `mode` 変数の分岐**で、盤面ロジックは共通:
- classic: `endSettle()` の中で1手ごとにせり上がる。レベルは割った列数で決まる（`levelFor(lines)`）。
- fever: `update()` の中で `riseClock` によってせり上がる。レベルは経過時間で決まる。COMBO は使わない。
- COMBO の段階名（`TIERS` の「FEVER」）と、フィーバーモードのフィーバー状態（`FEVER` 定数、`feverOn`）は別物。

**状態変数を足すとき**: `snap()`/`restoreSnap()`（盤面）か `saveGame()`/`tryResume()` の `x`（時計・ゲージ類）の両側と、`reset()` に追加する。互換性が崩れるなら `SAVE_VER` を上げる。localStorage の `woodslide-best` は旧名のままが正しい（改名するとベストスコアが消える）。

**テスト用フック `window.__ws`**: テストと測定用AIは、`freeze`（ループ停止）→ `seed` → `setBars`/`setNext` → `move` → `run`（落ち着くまで同期で進める）→ `get` の流れで検証する。行は 0 が一番上、9 が一番下。ゲームの抽選は `Math.random` でなく `rnd()`/`ri()` を使う（seed で再現するため。演出の粒子は `Math.random` でよい）。

**ランキング**（仕様と不正対策は HANDOFF.md 10章）: サーバーは点数を受け取らず、種（サーバーが署名つきで配る「券」）と操作の記録 `rec.ev` からゲームを再現して点数を計算する。再現エンジン `worker/src/engine.gen.js` は `worker/build-engine.mjs` が `src/index.html` から生成する。このため:

- 盤面や点数を変える操作を足したら、`logEv()` で記録し、`build-engine.mjs` の `replay` にも足す。抽選に `Math.random` を使うと再現がずれる。
- フィーバーは `advance()` が `STEP`（8ms）固定刻みで `update()` を呼ぶ。`update()` の時計の計算を変えたら、同じ計算をしている `build-engine.mjs` の `skipIdle` も直す。
- 点数・盤面に影響する変更では `RULES_VER` を上げてサーバーもデプロイし、`test_ranking.py` を通す。
- localhost で開いたゲームは本番につながず、🏆も出ない。手元のサーバーにつなぐには、コンソールで `localStorage.setItem('glassslide-api','http://127.0.0.1:8787')` を実行して読み直す。

## ソースの文字列に依存しているもの

次は文字列一致で動くので、該当箇所を書き換えたら両方を直し、ビルドとテストを実行する:

- `tools/build_release.py` は `src/index.html` を正規表現で書き換えて単体版を作る。依存先は、`// ---- テスト用フック…` のコメント行と末尾の `resize();rankUI();reset(true);tryResume();`（この間を削除する）、`<title>`、`<h1>`、`h1 b{…}` の CSS、`#bmode` ボタン、`mode=localStorage…` の行、`modeUI` 周辺、`.tip` 内の `<p>` がちょうど4つで順番も固定であること。
- `worker/build-engine.mjs` は `<script>` の先頭、`// ---- テスト用フック` の行、表示だけの関数の名前（`NOOP`）、`update()` 内の飾りの行を目印にする。見つからなければエラーで止まる。
- `test_game.py` の `t_difficulty_curve` と `knobs.py` は `curve.py` の、`curve2.py` は `knobs.py` のソースを切り出して使う。

`dist/` は生成物なので直接編集しない。

## 日本語と英語

表示はブラウザの言語が日本語なら日本語、それ以外は英語。ヘッダーの `#blang` で切り替え、`glassslide-lang` に保存する。

- HTML の固定文は `<span lang="ja">…</span><span lang="en">…</span>` を並べ、`<html lang>` に応じて CSS で片方を隠す。aria-label は `data-en` に英語を書く。
- JS で作る文は `tx('日本語','English')` を通す。RANKS・SKINS は `en`、LEVELS の紹介文は `en` に英語を持つ。切替時に再描画する関数は `$('blang').onclick` に並んでいる。
- サーバーのエラーは `{error, error_en}` で返す（`fail(status, 日本語, 英語)`）。
- テストのブラウザは `locale='ja-JP'` で開く（日本語の文字列を調べるテストがあるため）。英語は `t_english` が、見えている文に日本語が残らないことを調べる。

## 音

- BGM 4層（`bgm`, `bgm_l1`〜`l3`）は同時再生して音量だけ変えるため、**サンプル数の完全一致が必須**。音程のある効果音はCメジャー・ペンタトニックでそろえる。
- `audio-gen/make_audio.py`（numpy・scipy・ffmpeg）は同じフォルダに出力するので、できた mp3 を `src/audio/` にコピーする。`verify` 引数で検証だけ行う。
