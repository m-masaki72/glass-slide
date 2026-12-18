# グラススライド（GLASS SLIDE）引き継ぎ

最終更新: 2026-12-18
作者: 森（m-masaki72）

この文書が引き継ぎのマスター。公開手順の細かい操作は `docs/公開手順.md` にある。

---

## 1. いまの状態（ひとことで）

- ゲーム本体は完成。2モード（クラシック／フィーバー）、効果音・BGM、自動セーブまで入っている。
- 日本語と英語に対応（2026-12-18。ブラウザの言語で選び、ヘッダーのボタンで切り替え）。
- 公開用の zip は `tools/build_release.py` で作れる（両モード版＋モード別の単体版2つ）。
- ランキングサーバーは公開済み（2026-12-18、10章）。
- 公開ページ（itch.io、2026-12-18 公開）: https://mementomori72.itch.io/glass-slide-classic 、 https://mementomori72.itch.io/glass-slide-fever 。掲載文は `docs/itch掲載文.md`。次にやることは「8. 次にやること」を参照。

## 2. フォルダ構成

```
HANDOFF.md            この文書（マスター）
CLAUDE.md             Claude Code 向けの短い指示
src/index.html        ゲーム本体（開発版。テスト用フック window.__ws 入り）
src/audio/*.mp3       BGM 4本＋効果音18本（すべて合成した自作素材）
tools/build_release.py  公開用ビルド（フック除去、モード別版の生成、zip 化）
tests/test_game.py    自動テスト（Playwright、45件）
tests/test_ranking.py  ランキングの通しテスト（手元のサーバーに対して実行）
worker/               ランキングサーバー（Cloudflare Workers＋D1）
tests/*_exp.py, curve*.py, knobs.py  バランス測定用の簡易AI
tests/eslint.config.mjs, package.json  ESLint 設定
audio-gen/make_audio.py  効果音・BGM の生成スクリプト（numpy＋ffmpeg）
docs/公開手順.md      公開先ごとの操作手順
```

`dist/` はビルドで作られる出力先（管理対象外でよい）。

## 3. ゲームの仕様

### 共通
- 8列×10行の盤面。ガラスの板（幅1〜4）を横にドラッグする。他の板はすり抜けられない。
- 板が落ちきってから、横一列がそろうと割れる。割れたあと上の板が落ち、連鎖する。
- 一番上の行まで板が届くとゲームオーバー。盤面が灰色になる演出 → 「GAME OVER」→ 約2.3秒後に結果カード（スコアのカウントアップ、NEW BEST）。
- 特殊な板: 爆弾（上下の行も割る）、プリズム（同じ色を全部割る）、鍵付き（2回そろえる）、砂時計（クラシック: COMBOの猶予+1、フィーバー: せり上がりを3秒遅らせる）。釘（nail）は生成停止中（コードは残っている）。
- ランク: 遊ぶほど経験値（`glassslide-xp`）が増え、スキン（ガラスの色）が解放される。
- 自動セーブ: `glassslide-save-<mode>` に保存。盤面が落ち着いたとき、フィーバーは2秒ごと、画面を離れたとき。起動時に再開する。フィーバーは一時停止状態で再開（「タップで再開」）。
- 「最初から」は確認ダイアログを出す（スコア0かゲームオーバー中は即リセット）。

### クラシック（ターン制）
- 1手ごとに下から1行せり上がる。盤面が4行未満になると、手番を使わず自動でせり上がる（COMBOの猶予は減らない）。
- COMBO: 列を割る手が続くとつながる。割れない手は猶予（レベルで4→2）の範囲で許される。
- COMBOの段階: NICE(3) / GREAT(6, ×1.5) / FEVER(10, ×2) / OVERDRIVE(15, ×3)。段階が上がると追加のせり上がりが発生（リスクとリターン）。COMBOが切れると元に戻る。
- Lv9 以降は圧力（PRESSURE）で、せり上がりがさらに増える。
- 💥ブレイク: 割るとゲージが貯まり、満タンでタップした行と上下の計3行を割れる。お助けアイテムはこれだけ。

### フィーバー（時間制の生き残り）
- 時間でせり上がる（盤面が少しずつ上に動き、次の行が下から見えている）。間隔はレベルが上がるほど短く、Lv14 からは2行まとめて上がることがある。30秒ごとにレベルアップ。
- COMBO はない。割るとフィーバーゲージが溜まり、満タンで自動的にフィーバー（9秒〜最大16秒、得点×3、せり上がりが遅くなる、割ると上下の行も砕ける、新しい行に必ず爆弾）。フィーバー中に割ると時間が延びる。
- 2行同時・連鎖で割ると、次の行に爆弾が出る。

### 調整用の定数（src/index.html 内）
`LEVELS`, `TIERS`, `AUTO`, `PRESSURE`, `FEVER`, `START_ROWS`, `GRACE_MAX`, `END_MS` など。値を変えたら必ずテストとバランス測定を回す。

### バランスの目標（達成済み）
- クラシック: 中央値 約6分、最長 約9分でゲームオーバー。
- フィーバー: 中央値 5.4〜6.6分、最長 9.4分以内。上手い人ほどフィーバーが続く（簡易AIでフィーバー中の割合 70/60/52%）。

## 4. 技術メモ

- 1ファイルの HTML5 canvas ゲーム。外部ライブラリなし。外部通信はランキングサーバーだけ（10章）。つながらなくても遊べる。
- 音: Web Audio API。`fetch('audio/*.mp3')` で読むので、**file:// で開くと音が鳴らない**。確認はローカルサーバーで。
- BGM は4層（bgm, bgm_l1〜l3。84BPM、16小節、サンプル数が完全一致）を同時再生し、盛り上がりに応じて層の音量を上げる。音はすべて Cメジャー・ペンタトニック（不協和音にしないため）。
- 状態遷移: init / idle / rise / fall / anim / check / flash / over。
- 保存データ（localStorage）: `woodslide-best`（クラシックのベスト。旧名のまま）、`glassslide-best-fever`、`glassslide-xp`、`glassslide-skin`、`glassslide-mode`、`glassslide-lang`（表示言語）、`glassslide-save-classic` / `-fever`。ランキング用に `glassslide-player`（匿名ID）、`-name`、`-rid`（自分の行の印）、`-ticket`（次の1ゲーム券）。
- スマホ: `@media (pointer:coarse)` で左右に余白（戻るジェスチャーの誤操作対策）。板の選択は0.4マス分の余裕あり。

## 5. 開発の回し方

```powershell
# ローカルで遊ぶ（音も鳴る）
cd src; python -m http.server 8765

# 自動テスト（別ターミナルで上のサーバーを起動したまま）
pip install playwright; playwright install chromium
python tests/test_game.py          # 45/45 が通ること

# 静的チェック（<script> の中身を game.js に抜き出して）
cd tests; npm install
python -c "import re;s=open('../src/index.html',encoding='utf-8').read();open('game.js','w',encoding='utf-8').write(re.search(r'<script>(.*)</script>',s,re.S).group(1))"
node --check game.js; npx eslint game.js

# 公開用ビルド
python tools/build_release.py v2   # dist/ に3種類のフォルダと zip
```

- テストは `window.__ws`（freeze, seed, setBars, step, snapshot など）で盤面を組んで検証している。このフックは公開ビルドでは自動で外れる。
- 公開ビルドを ESLint にかけると `prefer-const` が3件出るが、フックを外した結果なので無視してよい。
- 効果音・BGM を作り直すときは `audio-gen/make_audio.py`（出力は同じフォルダ。できた mp3 を `src/audio/` にコピー）。

## 6. 公開の方針（決定事項）

| 公開先 | 方針 | 理由 |
|---|---|---|
| itch.io | **公開する**（モード別に2プロジェクト） | 見つけてもらう入口。zip をそのまま置ける |
| Cloudflare Pages | **公開する**（モード別に2プロジェクト） | 自分のURLで配る。Mori Lab に載せる。将来のランキング（Workers＋D1）にもつなげやすい |
| Newgrounds | 公開する | 無料で反応が大きい。zip 直下に index.html があれば置ける。評価が低いと削除されるので、仕上がった版を出す |
| ふりーむ! / PLiCy | 公開する（国内向け） | 国内のフリーゲーム好きに届く |
| CrazyGames | **広告収益を狙う段階で挑戦** | 審査あり。SDK の組み込みが必要（下記） |
| Google Play | **やらない** | 個人の新規アカウントは公開前に「テスター12人・14日間のクローズドテスト」が必要で、クリアが難しい |
| Poki | **やらない** | Web での独占公開が条件で、itch.io などと両立しない。開発者向けの仕組みもクローズドベータ |
| unityroom | 対象外 | Unity / Godot 製しか置けない |

- 各公開先では、クラシックとフィーバーを別アプリとして出す（説明文で互いにリンク）。
- 保存データは公開先（ドメイン）ごとに別になる。
- 元にしたアプリ（Block Slide - Wood Jewel）の名前・ロゴ・画像は使わない。

## 7. CrazyGames 対応でやること

CrazyGames は2段階で公開される。Basic Launch（少数のプレイヤーで試す。広告なし）で指標が基準を超えると、Full Launch（SDK 必須、広告収益の分配あり）に進める。

確認済みの技術要件（2026-12時点、詳細は公式 docs.crazygames.com で再確認）:
- 合計 250MB・1,500ファイル以内、最初の読み込み 50MB 以内（モバイルのトップに載るには 20MB 以内）。→ このゲームは約3.5MB で問題なし。
- 相対パスのみ。→ 対応済み。
- Chrome / Edge で動くこと。タッチとマウスの両方に対応。
- 縦長のゲームも可（左右は黒帯か背景）。向きは投稿時に指定。
- `body` に `user-select: none`。→ 設定済み（body に付いているかだけ確認）。
- iOS では、AudioContext をユーザー操作（touchend / click）で再開すること。→ 現状は `pointerdown` で再開しているので、`touchend` / `click` でも `audioInit` を呼ぶよう追加する。
- アプリ版の全画面表示とセーフエリアに対応すること。
- SDK: Basic でも `Gameplay start` イベントが必要。Full では `Gameplay start/stop`、必要に応じて Data / User モジュール。広告は SDK 経由のものだけ。

作業メモ（案）:
1. CrazyGames 用のビルドを `build_release.py` に追加（SDK の script タグ、各イベントの呼び出しを差し込む）。
2. `Gameplay start/stop`: プレイ開始・ゲームオーバー・一時停止・結果カードに合わせて呼ぶ。
3. 保存: localStorage のままでよいか、Data モジュールに移すかを docs で確認する。
4. 広告（Full Launch 時）: ゲームオーバー後の「もう一度」の前に動画広告を入れるのが自然。広告中は BGM を止める。
5. 開発者ポータルのプレビューで要件チェックを通してから投稿する。

## 8. 次にやること

1. `python tools/build_release.py v2` でビルド（itch.io は 2026-12-18 に v2＝英語対応版へ更新済み）。
2. （済）itch.io にクラシック版・フィーバー版を出す。更新は `butler push`（`docs/公開手順.md` 9章）。
3. Cloudflare Pages にも出す（`glass-slide-classic` / `glass-slide-fever`）。Mori Lab に作品として載せる。
4. Newgrounds、ふりーむ!、PLiCy に出す。
5. 反応を見て、CrazyGames 対応（7章）に進む。
6. （任意）デイリーチャレンジ（全員同じ並び）。券の仕組みで日付ごとに同じ種を配れば作れる。

## 9. これまでの主な判断（やらないと決めたこと）

- お助けアイテムはブレイク以外すべて削除（ハンマー、稲妻、取り消しなど）。
- 次の行のプレビュー表示（案1）は採用せず、案2を採用。
- 釘（nail）は生成停止。
- フィーバーモードには COMBO を入れない（じっくり考えるモードではないため）。
- 独自ギミックの追加でルールを複雑にしない。パズルとして完成しているので、COMBO を気持ちよくする方向で調整する。
- 効果音は物理的なリアルさより和音の気持ちよさを優先（すべてペンタトニック、ピッチの揺らぎなし）。
- 高COMBO時の演出は見づらくならない程度に抑える（板の後ろに粒子、光と揺れは控えめ）。

## 10. ランキング

- サーバー: `worker/`（Cloudflare Workers `glass-slide-ranking`＋D1 `glass-slide-ranking`）。URL は `src/index.html` の `RANK`。
- モード別に、1人（匿名ID）につき自己ベスト1件。上位50件を表示する。
- 送るもの: 登録ボタンを押したときだけ、名前・匿名ID・券・操作の記録を送る。ゲーム開始時には券の取得だけを行う（個人の情報は送らない）。IPアドレスは回数制限にだけ使い、保存しない。

### 不正対策

| 手口 | 対策 |
|---|---|
| 点数の書き換え | 点数は受け取らない。種＋操作の記録をサーバーで再現し、計算した点数だけを登録する |
| 都合のよい種を選ぶ | 種はサーバーが署名つきの「1ゲーム券」で配る（HMAC、30日有効、1分30枚まで） |
| プログラムで一瞬で解く | 券の発行から届くまでの時間が、記録を遊ぶのに必要な時間より短ければ拒否 |
| 他人の記録の使い回し | 同じ種は1人しか登録できない |
| 大量送信・重い計算 | 登録は1分10回まで、本文512KBまで。券と時間の確認は再現計算より前に行う |

- 防げないもの: 実際の時間をかけて自動操作で遊ぶこと、同じ券で何度もやり直すこと。怪しい行や不適切な名前は D1 から消す（`npx wrangler d1 execute glass-slide-ranking --remote --command "DELETE FROM scores WHERE name='…'"`）。

### 変えるときの注意

- **点数や盤面に影響する変更をしたら `RULES_VER` を1つ上げ、サーバーもデプロイし直す。** 古い版の記録は「ゲームが更新されています」と断られる。点数の基準が変わるなら `scores` も消す。
- デプロイ: `cd worker; npm install; npm run deploy`。署名の鍵は Cloudflare のシークレット `TICKET_KEY`（変えると配布済みの券は無効になる）。
- 再現の計算は、10分のフィーバーで CPU 30〜90ms（2026-12-18 に本番で実測、すべて成功）。無料プランの目安の 10ms を超えるため、登録が失敗するようになったら、まず CPU 上限（エラー1102）を疑う。
