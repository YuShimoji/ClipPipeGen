---
id: continuation
title: Continuation - ClipPipeGen
type: resume_surface
status: active
last_touched: 2026-12-23
current_slice: final_goal_board_plan
phase: editing_core_and_publish_preflight
active_branch: main
active_artifact: none
human_review_pending: false
rights_approval: not_granted
production_acceptance: false
public_use: false
upload_attempted: false
next_action: take_cards_from_board_starting_with_CPG-018_020_024_026_028_031_033
---

# CONTINUATION — ClipPipeGen

最終確認 2026-12-23。最終目標から逆算した残りの工程を、かんばんのカード（[board/README.md](board/README.md)）へ登録した。着手する人は「最終目標までの工程」を見てから `board next` で1枚取る。冒頭の承認欄は変わらず、すべて未承認。

## 進め方の決まり（本人 2026-12-19）

- 素材不足を理由に止めない。素材は U9・J 端末で取得から始める（`make-episode` で取得→文字起こし→字幕→全編描画→判定依頼→共有フォルダまで一回で通す）。Planner007 にしか無い素材を待たない。
- 元配信・区間・モデルは道具が決める（12/20、本人「区間設定など没頭化が見られる」への対処）。`trace-clip-source --make` が説明欄の時刻→切り抜き字幕の照合（12/20 追加、動画を取得しない）→切り抜き音声の照合→よく再生された所→切り抜きそのもの、の順で区間を決めて記録し、モデルは固定 URL から取得する。
- 採否は測れる基準で自動判定する（本人 12/20「採否は測れる基準で自動判定し、本人の採否を次へ進む条件にしないでください」）。`make-episode` は描画後に `judge-output`（技術・切り抜き場面との一致 ≥0.5・発話の占める割合 ≥0.6・尺）を走らせ、その判定を仮の判定として判定依頼に付け、それで次へ進む。本人の判定は後から来れば覆りとして扱う。
- 取得の不調（U9 の YouTube 403 など）を止まる理由にしない（本人 12/20）。動画を取らずに済む工程は先に進め、取得は通る端末へ回す。
- 何日にもわたる引き延ばしはしない。判定依頼は仮の判定を付けて出し、1日答えが無ければ打ち切って仮の判定で進む（`review-requests-status` の `expired`）。後から本人の判定が来れば覆りとして扱う。
- 試しの一本（12/19 仮の候補、変えたいときだけ差し替え）: 切り抜き「【ホロ7DTDハード】銃ししろんの強さを間近で見て驚愕のスバルおかゆ」（https://www.youtube.com/watch?v=SNv1zRChA4o）から `trace-clip-source --make` で元配信の区間を取り、全編まで通す。ED-14 と同じ 3 人チームの場面。
- 基準の端末は U9（夜間ループ・試験）と J 端末（GPU を使う文字起こし・重い描画）。素材と途中の成果は Drive の共有フォルダで受け渡す。

## 目標と完成条件

VTuber 切り抜き動画の制作補助（rights・素材・編集・サムネ・投稿の4レーンの半自動化）。成功定義 v1 は [CLAUDE.md](CLAUDE.md)、現スライスの詳細は [docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md](docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md)。
[第1段階の計画と通常GUI契約](docs/GUI_MVP_SCOPE.md)を開発の入口とする。出演者を知り当日の配信を見逃した人へ、発端・反応・返し・余韻を一主視点で届ける。条件探索から実素材で一本を作り、間の変更と前後の追加取得の両方を通して再出力し、全編の旧新版で損得を示す。従来の形式検証（D5）は別進行。全体の最終条件は1 episodeのYouTube非公開投稿とreceipt（12/09本人回答）。投稿は編集accept後に権利・本人指示等を別途確認する。

## 現在地

- main（P0 完了）: `origin/main`（11/10 の文書整理）、S1・S2・decision recorder・状態文書の移行、SH-10 private artifact transfer を統合ブランチ `integrate/single-baseline-20261205` で 1 本にまとめ、main へ fast-forward した。main への直接反映は本人判断（2026-12-05）で `~/.codex/policies/repository-workflow.yaml` の例外に登録済み。 P0 で直したこと: 状態文書を本書 1 本にした（`CURRENT_HANDOFF`・`SUPERVISOR_STATUS_REPORT`・dashboard は削除）。[docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md) の文字化け（2026-06-25 の `c18281b` 由来、117 行）を壊れる前の版から復元した。未統合ブランチの ID 重複は ED-17・ED-18 の `hold` 行として登録した。
- S2: コード・試験は揃っている。exact review package（MP4 SHA `a959dc50…c72d00f`）は 12/19 の本人回答で差し戻しとなり、工程を終了。
- 権限: rights / production / public / monetized / upload はすべて未承認。OUT-13 Candidate 005 は M6 deny の読み取り専用 archive。
- 完成の定義（本人回答 2026-12-09、計画時の問い）: 元動画→素材→rights 記録→編集→字幕→render→サムネ→YouTube **private** upload と receipt が 1 episode で通る状態。proposed 機能は計画提示後に本人が承認した分だけ approved にして実装する。12/09 の計画はこれを D5「公開を目指す」の回答として扱ったが誤りで、D5 の本人回答は 12/12 の「制作形式の検証を続ける」。
- 中身の到達度（2026-12-12 調査、本人所見「本当に公開を目指すことを提案するほど中身が良くなったか再調査」への答え）: 本人の編集判定が accept で、upload 候補になれる作品は 0 本。OUT-13 Candidate 005 は内部 accept 後に M6 で public・収益化とも deny、ED-18 は reject、ED-14〜16 は当時未試行。調査後の 12/19 に S2 v1-002 は reject、ED-14 v1-001 は bounded_repair。12/09 の本番 render 受け入れは OUT-13 の 6 cut（deny 済みの中身）で、字幕・render の技術品質の確認にとどまる。投稿は fixture の dry-run だけ。第 2 周で投稿一式を中身の受理より先に作ったのは、品質の根拠ではなく完成の定義（通しで動くこと）に基づく工程順だった。
- 12/09〜10 の並行作業（第1周・第2周）は main へ統合して終了。判定記録・投稿一式（dry-run まで）・本番字幕と本番 render・episode_pack・字幕取得・whisper.cpp・背景切り抜きの部品が入った。以後は main で作業する。機能ごとの状態は [FEATURE_REGISTRY](docs/FEATURE_REGISTRY.md) と FEATURE_HISTORY。
- 実素材での到達度（12/23 に実物で確認）: 4配信で取得・文字起こし・字幕・全編出力・自動判定まで通った。ただし出力は約10分の連続切り出しで、カット候補も採用も0件。候補3本は配信情報・出演者・規約・表記を共有済み（CPG-025）。ゲーム2本の権利者と規約は third_party_credit に記載し、本人判断の permitted は未記録。投稿下書きでは元動画URLと題名を概要欄の冒頭に置く（自動追記は末尾）。サムネは clip_cb0o_w4_jvm で人物・題名・副題を差し替え、YMM4 の先頭コマを 1280×720 JPEG に整えて共有済み（CPG-034、縮小時の文字は小さい）。投稿下書きは未作成。採用版の区間描画は仕上げ用の書き出しとつながっていない。

端末をまたぐ制作（12/19、main）: 共有フォルダは本人決定で Drive の `マイドライブ/video-generation/ClipPipeGen/shared`（S2・ED-14 のフォルダと同じ階層。別の場所の同名フォルダと取り違えない）。`push-episode`・`pull-episode` で Episode を Drive の共有フォルダ経由で受け渡す。手順は README の「端末をまたいで Episode を続ける」。Planner007 だけにある Episode（ED-14 の元素材など）は、Planner007 で一度 push すると J 端末・U9 で pull できる。

## 判断待ち

| ID | 問い | 選択肢 | 選ぶと変わること | 止まっている作業 | Recordinator Q |
|---|---|---|---|---|---|
| （なし） | | | | | |

回答済み（2026-12-19、出典: Claude Duet のメッセージ `cmsg_01WbdVeMAsMNkYAHpXETZx32BMyGHfrhjEDCv6fN59VeeA`）:
- S2-V（`clip-s2-subaru-evidence-linked-comparison-v1-002`、MP4 `a959dc50…c72d00f`）: 差し戻しでクローズ。理由は S2 の形式がレガシー化したため（本人）。S2 の工程は閉じ、作り直さない。
- ED-14-V（`clip-ed14-holo7dtd-day1-multicam-v1-001`、`final.mp4` `07076787…`）: 直す点あり。本人所見「スバルとおかゆの繋げ方でスバルの声がチャタリングして不自然。ぼたんのほうは自然。全くズレがない」。繋げ方は「特徴的な場面を他視点でも繰り返し見せて反応を載せる」案も挙がったが、プロジェクトの推奨で進める（本人）。推奨: 試作の直しは、場面ごとに音声の持ち主を一人に固定して映像だけ切り替える（plan の `audio` 欄で指定できる）。`judge-output --multicam-artifact <フォルダ>` で確認できる（CPG-011。合成プランの30秒交替は reject、固定は accept）。繰り返し見せる形は ED-15 の候補として残し、第1段階（一主視点）を優先する。
- 12/22（U9、CPG-019）: Drive から復元した両 MP4 の SHA-256 を各 run_manifest と照合し、S2-V は `reject`、ED-14-V は `bounded_repair` として record-decision で記録。両 Episode を判定記録ごと Drive の `shared` に送信。`pull-episode` で別の場所に復元し、復元先の `episodes/` の親を基準に `verify-decision --base-dir . --receipt episodes/<ID>/artifacts/decisions/editorial_<artifact id>.json` で両方 current。回答時刻は不明のため reviewed_at は回答記録 288572e の著者日時。

回答済み（2026-12-12、Recordinator `01M9AJ341FCCTZ8Y638J4R3W89`）: D1=A（Thank から transfer。12/12 受領）、D4=A（削除。12/12 実施）、D5=制作形式の検証を続ける。ED-14-DL=取得する（12/12 チャット）。
- Thank の push（12/12）で、D4 で消した `origin/codex/s2-evidence-linked-comparison-v1` が `b30aadc`（旧基準 3b2f5c7 の上の D ドライブ保存の commit、main より 114 behind）で作り直された。`codex/wiki-*` 2 本も同種の commit で更新。Thank 側の作業なので統合も削除もしていない。

## 次の一手

- 2026-12-23: 最後の工程へ通す1本は `clip_snv1zrcha4o_v2`（sel_0005・edit_036、`CPG-016` 合格）。次は `CPG-029`。話のまとまりは `clip_wrlxhqdfj_4` が上だが素材が360pだけなので、720以上の素材が手に入ったら選び直す。

### 最終目標までの工程（2026-12-23 本人承認）

部品はほぼ揃っている。足りないのは「編集の中身」と「出力より後ろを実素材でつなぐこと」。進み具合の正本は `board/cards/` の各カードで、この表は流れだけを示す。

| 流れ | カード（矢印は依存） | 終わると言えること |
|---|---|---|
| A 編集の中身（最優先） | CPG-018 構成を測る → 022 編集の判定。020 一括適用 → 021 編集案。021＋022 → 023 実素材3本（3本とも reject）→ 036 規則v2で4本とも60秒以上。snv・wrl は編集の失敗なし（発話境界は未測定）、cb0 は一続き・余韻なし、zvr は一続き → 016 1本を選ぶ | 発端・反応・返し・余韻に絞った一本がある |
| B 出力から投稿の直前まで | 024 配信情報 → 025 権利の事実。026 仕上げの出力 → 027 投稿の下書き。028 U9 の画質。016＋025＋027 → 029 事前確認 | 残りが本人の一歩だけになる |
| C 作り直せる通常GUI | 020 → 030 前後の取り直し。031 配信探し。021＋027＋030＋031 → 032 受入。037 切れ目の聴き比べ | 第1段階を画面だけで通せる |
| D 成功定義 v1 のサムネ | 033 YMM4 の雛形 → 034 差し込み | 人物と文字の差し替えが実物で通る |

- 依存なしで着手できる: 018・020・024・026・028・031・033。CPG-003（Python 3.12 の試験）は端末 Thank が要る。
- 016 だけは Claude 向けで、自動では起動しない。036 が終わったら Claude のセッションを開く。
- 編集案の設計: [GUI_MVP_SCOPE の「単位3bの設計」](docs/GUI_MVP_SCOPE.md)（ED-22）。配信探しは INT-06。
- 見直す条件: 023 で3本とも編集の判定を通らなければ、029 へ進めず 018 の測定と 021 の規則を直す（基準は緩めない）。028 で高い画質が取れなければ、共有済みの1080p（`clip_snv1zrcha4o_v2`）を使う。
- 等速・音ありの通し視聴は担当が行えないため、カードの完了条件から外した（016・018）。本人か試写者の所見が届いたら覆りとして扱う。それまで聴感は未確認と書く。

### 本人の一歩（029 の後。カードにしない）

| 順 | すること | 対象 |
|---|---|---|
| 1 | OAuth クライアントの作成と `youtube-auth` | 本人の YouTube チャンネル |
| 2 | 権利の承諾（`record-decision --kind rights_acceptance`、scope=private_upload） | 029 が Episode と動画の SHA-256 を記入 |
| 3 | 非公開投稿の指示 | 同上 |

それまで担当は認可・承諾の代筆・実際の投稿をしない。

### 使っている実素材（詳細は各 Episode の記録、経過は `git show 7f2bbc5:CONTINUATION.md`）

| Episode（共有フォルダ `shared/episodes/`） | 元配信と区間 | 自動判定（編集の判定は未実装） |
|---|---|---|
| `clip_snv1zrcha4o_v2`（Thank、1080p、MP4 `d90d1d47…`） | Kfu13pGNAms 2:00:30〜2:10:30 | accept（場面一致 0.717・発話 0.968） |
| `clip_snv1zrcha4o_v2_360p`（U9、MP4 `dbbef51f…`） | 同上 | accept（0.767・0.975） |
| `clip_cb0o_w4_jvm` | SO4RGesjHjc 0:47:30〜0:57:30 | accept（0.950・0.987） |
| `clip_wrlxhqdfj_4` | o0v7SG5zbQc 0:00:40〜0:10:40 | accept（0.717・0.832） |
| `clip_zvr8ltv8uco` | aQgq0DC5DEE 0:26:20〜0:36:10 | accept（0.797・0.985） |

- `clip_snv1zrcha4o`（0:25:00〜0:36:00）は切り抜きと無関係な区間で、本人も不採用。同じ区間を6つに切った `beats_20261220` も場面一致 0.0 で reject。使わない。
- 区間は字幕の照合（`caption_match`）で決める。決定は `episodes/_trace/<切り抜きID>/decision.json`（git 対象外）で、`trace-clip-source --clip-url <URL> --decide` で動画を取らずに作り直せる。

### U9 の取得

- 動画の 403 は GVS PO Token が原因。生成器は `D:\AI-Runs\tools\bgutil\server`（bgutil-ytdlp-pot-provider 2.0.2）、設定は `D:\AI-Runs\tools\ytdlp-u9\yt-dlp\config`（player_client=mweb）。 動画を取るときだけ `XDG_CONFIG_HOME=D:\AI-Runs\tools\ytdlp-u9` と `TOKEN_TTL=0` を渡す。字幕とメタデータの取得には渡さない（deno の起動確認が時間切れになる）。
- CPG-028（2026-12-23、Kfu13pGNAms 2:00:30〜2:01:30）では web_safari は画像のみ、mweb の動画は format 18（360p、音声付き）のみ。両方とも360p超は選択できず、仕上げには共有済みの Thank 版1080p（`clip_snv1zrcha4o_v2`）を使う。Thank では yt-dlp の要件（2026.12.06 以降）を満たす venv の版を `CLIPPIPE_YTDLP` で指定した。

### 入っている仕組み

- 単位1（採用素材と出力版の識別）: 現行の出力は入力の指紋とファイルの SHA-256 が一致する一件だけ。通常GUIで版の切り替え・描画の中止・再起動を確認済み（12/15、DevTools 経由の操作）。
- 単位3a（区間編集）: `edit-episode-uses` → `render-selected-output --mode uses` → `replay-selected-output`。画面の区間編集と再生は CPG-015、切れ目の前後だけを続けて聴く試作は CPG-017（`D:\AI-Runs\ClipPipeGen-017-local` の `26a7fae`、未push。製品への反映は CPG-037）。 再現性の残り: フォントの同名差し替え、別の描画経路、素材を再取得したときの差。
- 単位4（入口と試写）: `make-preview-entry` → `export-preview-entry` → `import-viewing-notes`。 判定で止まらない仕組み: `request-review`・`attach-review-copy`・`review-requests-status`。仮の判定で進み、本人の判定が違えば覆った依頼として出る。
- GUI の文字起こしは vosk と fake だけで、whisper.cpp は CLI から使う（`gui/stage_actions.cjs`）。
- [参考2作の通し視聴](recordinator://task/afa643d8-4117-553e-8cdc-eba741666a01)は、画と音を同時に等速で確かめる手段か試写者の所見が届くまで再調査しない。

### 従来の形式検証（多視点）

- S2 は差し戻しで終了。ED-14 の直し版 `clip-ed14-holo7dtd-day1-multicam-v1-002`（`final.mp4` `9381e0e9…`、360p）は音声の持ち主を一人に固定し、自動判定は accept。試写ページは `shared/reviews/` にある。1080p にするなら J か Thank で取り直す。
- 切替点を話の流れで選ぶ版と、ED-15・ED-16 は提案のまま。第1段階（一主視点）を優先する。
- 決定（12/09 本人）: 本番字幕の絵文字は取り除く。OUT-13 全 6 cut の本番 render（mp4 sha256 0153c725…）は技術品質だけを受け入れ済み。 保留（proposed のまま）: OUT-03 visibility 更新（完成条件外）、OUT-04 完全自動サムネ合成・OUT-05 .ymmp ゼロ生成。

## ブロッカー

- なし（S2 package は 12/12 に復元済み）。

## 引き継ぎ

- 別の端末で始める: [README の「別の端末で始める」](README.md#別の端末で始めるwindows)。まっさらな clone で確かめた手順。作業は main で行い、上の「次の一手」から着手する。単位2・3は新しく素材を取得するため、下の動画が無くても始められる。
- Git に入らない物の所在:

| 対象 | 所在 | 別端末で要る場面 |
|---|---|---|
| S2 v1-002 | Drive `video-generation/ClipPipeGen/clip-s2-subaru-evidence-linked-comparison-v1-002/` | S2-V 回答済み（参照だけ） |
| ED-14 試作（同期結果・台帳を含む） | Drive `video-generation/ClipPipeGen/clip-ed14-holo7dtd-day1-multicam-v1-001/`（ZIP sha256 `bbfec5cb…`、`final.mp4` `07076787…`） | ED-14 の直し |
| ED-14 の元素材 1.9GB、単位1の検証 Episode、JP pilot、OUT-13 | Planner007 の `episodes/` だけ | 切替点の作り直しなど。要るときに移すか再取得する |
| OUT-13 全 6 cut の本番 render と受け入れ記録 | Planner007 の `episodes/eval_subtitle_render_20261209/out15_full_keep_monochrome/` だけ（12/15 に worktree から移し `verify-decision` で current） | 参照だけ |
| whisper.cpp・rembg とモデル | Planner007 では Claude アプリの専用領域にあり、普通のターミナルからは見えない | 使う端末で README の表から入れる |

- テスト結果: 2026-12-15、README の手順だけで用意した新しい clone（Planner007 の D ドライブ、Python 3.11.0・Node 22.19.0）で `python -m pytest -q` 全件 929 passed（skip なし、2 分 48 秒）、`npm run smoke` と `smoke:electron` も OK。S2 と ED-14 を Drive の ZIP から復元し、動画の SHA-256 が一致。未解決の失敗なし。けいふぉんとと ffmpeg が無い端末では一部の試験が skip になる。
- 過去の経緯: OUT-02〜OUT-13・ED-10 系は各 `docs/output_layer/*.md` と `git log`（旧 `docs/RUNTIME_STATE.md`・`docs/HANDOFF.md` は `git show edb782a:<path>` で読める）。
