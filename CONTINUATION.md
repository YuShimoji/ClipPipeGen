---
id: continuation
title: Continuation - ClipPipeGen
type: resume_surface
status: active
last_touched: 2027-01-02
current_slice: final_goal_board_plan
phase: editing_core_and_publish_preflight
active_branch: main
active_artifact: none
human_review_pending: false
rights_approval: not_granted
production_acceptance: false
public_use: false
upload_attempted: false
next_action: review_CPG-045_and_run_CPG-047
---

# CONTINUATION — ClipPipeGen

## 再開先

- 入口・所在・決まり・直近の判断: [docs/INDEX.md](docs/INDEX.md)。作業は [board/README.md](board/README.md) のカードを取り進める。別端末の環境構築は [README.md](README.md)「別の端末で始める」。
- 基準端末は U9（夜間ループ・試験）と J 端末（GPU 文字起こし・重い描画）。共有フォルダは Drive の `マイドライブ/video-generation/ClipPipeGen/shared`。
- 権限欄はすべて未承認（rights / production / public / monetized / upload）。最終条件は1 episodeの YouTube **private** upload と receipt（2026-12-09本人回答）。

## 次の一手

2027-01-02。1スレッド1枚。完了条件に届いたら検収へ返し、同じ素材の再取得・再描画を重ねない。

| 優先・担当 | 進める範囲と区切り |
|---|---|
| U9・045の独立検収 | 検索→一本作る→閉じる→取り直し。修正前は別配信宛、修正後は元の保存先・URL・拡張区間が一致。検索結果とURLは検査値。作成成功時だけ保存先を切替。 |
| U9・047の別担当 | 一括作成1回で進行表示を3段階以上撮影し実処理と照合。045の修正と重複させず、不一致時だけ修正を切り出す。 |
| 投稿候補・029 | 申告確定時に優先再開。下記の同一版で7段を確認後、本人の一歩へ。最終確認は非公開投稿のreceipt。 |
| 独立・控え | Jの042は次候補用で029の前提外。003はThankで再試験可能になれば再開。046は英語表記の整理に限定。 |

- 2026-12-30: `CPG-045`（画面の完成度、本人の直接依頼）。Episode 画面の並び（工程と次の一手 → 出力と試写｜編集案 → 使う区間）は本人採用（2026-12-30「この並びで進める」）。検査用の作業領域で、配信検索 → 一括作成（3分・145秒）→ 前後15秒を広げた取り直し（1080p）→ 位置合わせの採用（区間が 0:15–3:15 に追従）→ 再起動 → 編集案 → 出力 → 試写 → 仕上げ出力（1080p・88秒の一本に1:51）→ 投稿下書き（申告は検査用の値、送信なし）を実通信で画面だけから通過（画像と操作台本は U9 `D:/AI-Runs/ClipPipeGen/gui-refine`）。同日、ほかの6タブを同じ型（足りないことの一文 → 現物 → 操作、手入力は折りたたみ）へ直し、別名の仕上げ動画と読み込み中の帯も直した。並びの根拠: YouTube Studio は必須欄を先に出して残りを畳み、検査を編集と分ける。Descript は消した部分を台本に残せる（公式ヘルプ）。未読: Premiere（403）・OpusClip（接続不可）。未確認: 聴感、一括作成中の「いまの作業」、6タブの見た目の採否（本人）。残る英語: 全工程の各行の詳細、判定の種類の説明。出演者の入力は CLI が無く、画面からできない。

- 2026-12-24: `CPG-029` は `clip_snv1zrcha4o_v2`（sel_0005・edit_036）の `finish_029`（1080p・23項目合格）と実コマの `entry_004` を共有済み。指定7段中、投稿下書きだけ missing。候補 `clip_wrlxhqdfj_4` は360pのみで、720p以上の素材取得時に再選定。
- `CPG-043`（12/24 JST）: 01:22 の回答（Q `01MAHKDW5WQXRT50K98Y9NM7AE`）は「子ども向けではない」「含まない」。07:44 に同じ選択の仕上げ版 `finish_029` を指定した回答（Q `01MAJFB5S71111XC0ZB5XKG451`）で両方「未入力のまま保留する」。この版には先の値を転記しない。両方の保留が解除され申告が確定したら、`entry_004` で非公開下書き作成 → 検証 → dry-run → pack 再作成・再同期。

### 最終目標までの工程（2026-12-23 本人承認）

基準の一本は編集・仕上げ済み。残りは投稿下書き以降。進み具合の正本は `board/cards/`。実素材の区間・判定と U9 の取得設定は [履歴](docs/FEATURE_HISTORY.md)「2026-12-23 実素材と取得の記録」。

| 流れ | カード（矢印は依存） | 終わると言えること |
|---|---|---|
| A 編集の中身（最優先） | CPG-018 → 022。020 → 021。021＋022 → 023（3本 reject）→ 036（4本とも60秒以上。snv・wrl 失敗なし・発話境界は未測定、cb0 一続き・余韻なし、zvr 一続き）→ 016。041 で snv の edit_036 のみ文字起こし上の発話途中 0/1 か所（合否対象外、wrl は未測定） | 発端・反応・返し・余韻に絞った一本がある |
| B 出力から投稿直前 | 024 → 025。026 → 027。028。016＋025＋027 → 029 | 残りが本人の一歩だけになる |
| C 作り直せる通常GUI | 020 → 030。031。021＋027＋030＋031 → 032。037 | 第1段階を画面だけで通せる |
| D サムネ | 033 → 034 | 人物と文字の差し替えが実物で通る |

- CPG-003（Python 3.12 試験）は端末 Thank が要る。編集案の設計は [GUI_MVP_SCOPE.md](docs/GUI_MVP_SCOPE.md)「単位3bの設計」（ED-22）、配信探しは INT-06。
- 見直し条件: 023 で3本とも編集の判定を通らなければ 029 に進まず 018・021 を直す（基準は緩めない）。028 で高画質不可のため共有済み Thank 版 1080p（`clip_snv1zrcha4o_v2`）を使う。
- 等速・音ありの通し視聴は完了条件から除外（016・018）。聴感は未確認。本人か試写者の所見が届いたら覆りとして扱う。

### 本人の一歩（029 の後。カードにしない）

| 順 | すること | 対象 |
|---|---|---|
| 1 | OAuth クライアント作成と `youtube-auth` | 本人の YouTube チャンネル |
| 2 | 権利承諾（`record-decision --kind rights_acceptance`、scope=private_upload） | `clip_snv1zrcha4o_v2`・`finish_029` SHA-256 `def8f0f0902ec7e6e4c07792902ea8d984bf104d0a1d3e881b48ab96e4d62b45` |
| 3 | 非公開投稿の指示 | 同上 |

## ブロッカー

- 029のみ仕上げ版の申告2件を保留中。検査用の下書きや旧回答を転用しない。
