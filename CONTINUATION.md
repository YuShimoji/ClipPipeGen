---
id: continuation
title: Continuation - ClipPipeGen
type: resume_surface
status: active
last_touched: 2026-12-24
current_slice: final_goal_board_plan
phase: editing_core_and_publish_preflight
active_branch: main
active_artifact: none
human_review_pending: false
rights_approval: not_granted
production_acceptance: false
public_use: false
upload_attempted: false
next_action: resume_CPG-029_after_youtube_declarations
---

# CONTINUATION — ClipPipeGen

## 再開先

- 入口・所在・決まり・直近の判断: [docs/INDEX.md](docs/INDEX.md)。作業は [board/README.md](board/README.md) のカードを取り進める。別端末の環境構築は [README.md](README.md)「別の端末で始める」。
- 基準端末は U9（夜間ループ・試験）と J 端末（GPU 文字起こし・重い描画）。共有フォルダは Drive の `マイドライブ/video-generation/ClipPipeGen/shared`。
- 権限欄はすべて未承認（rights / production / public / monetized / upload）。最終条件は1 episodeの YouTube **private** upload と receipt（2026-12-09 本人回答）。

## 次の一手

- 2026-12-24: `CPG-029` は `clip_snv1zrcha4o_v2`（sel_0005・edit_036）の `finish_029`（1080p・23項目合格）と実コマの `entry_004` を共有済み。指定7段中、投稿下書きだけ missing。候補 `clip_wrlxhqdfj_4` は360pのみで、720p以上の素材取得時に再選定。
- `CPG-043`（12/24 JST）: 01:22 の回答（Q `01MAHKDW5WQXRT50K98Y9NM7AE`）は「子ども向けではない」「含まない」。07:44 に同じ選択の仕上げ版 `finish_029` を指定した回答（Q `01MAJFB5S71111XC0ZB5XKG451`）で両方「未入力のまま保留する」。この版には先の値を転記しない。両方の保留が解除され申告が確定したら、`entry_004` で非公開下書き作成 → 検証 → dry-run → pack 再作成・再同期。

### 最終目標までの工程（2026-12-23 本人承認）

進み具合の正本は `board/cards/`。

| 流れ | カード（矢印は依存） | 終わると言えること |
|---|---|---|
| A 編集の中身（最優先） | CPG-018 → 022。020 → 021。021＋022 → 023（3本 reject）→ 036（4本とも60秒以上。snv・wrl 失敗なし・発話境界は未測定、cb0 一続き・余韻なし、zvr 一続き）→ 016。041 で snv の edit_036 のみ文字起こし上の発話途中 0/1 か所（合否対象外、wrl は未測定） | 発端・反応・返し・余韻に絞った一本がある |
| B 出力から投稿直前 | 024 → 025。026 → 027。028。016＋025＋027 → 029 | 残りが本人の一歩だけになる |
| C 作り直せる通常GUI | 020 → 030。031。021＋027＋030＋031 → 032。037 | 第1段階を画面だけで通せる |
| D サムネ | 033 → 034 | 人物と文字の差し替えが実物で通る |

- CPG-003（Python 3.12 試験）は端末 Thank が要る。編集案の設計は [GUI_MVP_SCOPE.md](docs/GUI_MVP_SCOPE.md)「単位3bの設計」（ED-22）、配信探しは INT-06。
- 見直し条件: 023 の fail は 018・021 を直す（基準は緩めない）。028 で高画質不可のため共有済み Thank 版 1080p（`clip_snv1zrcha4o_v2`）を使う。
- 等速・音ありの通し視聴は完了条件から除外（聴感は未確認、所見が届いたら覆り扱い）。取得の不調（U9 403 等）は止まる理由にせず通る端末へ回す。判定依頼は1日未回答で仮判定のまま進む（`expired`）。

### 本人の一歩（029 の後。カードにしない）

| 順 | すること | 対象 |
|---|---|---|
| 1 | OAuth クライアント作成と `youtube-auth` | 本人の YouTube チャンネル |
| 2 | 権利承諾（`record-decision --kind rights_acceptance`、scope=private_upload） | `clip_snv1zrcha4o_v2`・`finish_029` SHA-256 `def8f0f0902ec7e6e4c07792902ea8d984bf104d0a1d3e881b48ab96e4d62b45` |
| 3 | 非公開投稿の指示 | 同上 |

### 使っている実素材

| Episode（`shared/episodes/`） | 元配信と区間 | 自動判定 |
|---|---|---|
| `clip_snv1zrcha4o_v2`（Thank、1080p、MP4 `d90d1d47…`） | Kfu13pGNAms 2:00:30〜2:10:30 | accept（一致 0.717・発話 0.968） |
| `clip_snv1zrcha4o_v2_360p`（U9、MP4 `dbbef51f…`） | 同上 | accept（0.767・0.975） |
| `clip_cb0o_w4_jvm` | SO4RGesjHjc 0:47:30〜0:57:30 | accept（0.950・0.987） |
| `clip_wrlxhqdfj_4` | o0v7SG5zbQc 0:00:40〜0:10:40 | accept（0.717・0.832） |
| `clip_zvr8ltv8uco` | aQgq0DC5DEE 0:26:20〜0:36:10 | accept（0.797・0.985） |

- `clip_snv1zrcha4o`（0:25:00〜0:36:00）と `beats_20261220` は無関係・場面一致 0.0 で不採用。区間決定は `caption_match`（`trace-clip-source --clip-url <URL> --decide` で作り直せる）。

### U9 の取得

- 403 対策: 動画取得時のみ `XDG_CONFIG_HOME=D:\AI-Runs\tools\ytdlp-u9`（player_client=mweb）と `TOKEN_TTL=0` を渡す（`D:\AI-Runs\tools\bgutil\server` 2.0.2）。字幕・メタデータには渡さない。
- `CPG-028`（2026-12-23）で web_safari は画像のみ、mweb は format 18（360p）のみ。Thank では `CLIPPIPE_YTDLP` で 2026.12.06 以降を指定。

## ブロッカー

- なし（S2 package は 12/12 復元済み）。
