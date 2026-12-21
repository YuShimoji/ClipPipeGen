---
id: continuation
title: Continuation - ClipPipeGen
type: resume_surface
status: active
last_touched: 2026-12-22
current_slice: episode_revision_plan
phase: stage_one_unit4_merged
active_branch: main
active_artifact: none
human_review_pending: false
rights_approval: not_granted
production_acceptance: false
public_use: false
upload_attempted: false
next_action: snv1zrcha4o_v2_judged_accept_choose_next_slice
---

# CONTINUATION — ClipPipeGen

最終確認 2026-12-15。[第1段階の計画Task](recordinator://task/c0d1d0af-cdcb-57ec-95b7-e18f65059812)で[本人決定の開発順](recordinator://task/aa5f218d-63ff-5bdf-bb4f-73325fc9bd34)を反映し、単位1（採用素材と出力版の識別）を実装・通常GUIで確認。冒頭の成果物・承認欄は引き続きS2を指す。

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

- main（P0 完了）: `origin/main`（11/10 の文書整理）、S1・S2・decision recorder・状態文書の移行、SH-10 private artifact transfer を統合ブランチ `integrate/single-baseline-20261205` で 1 本にまとめ、main へ fast-forward した。main への直接反映は本人判断（2026-12-05）で `~/.codex/policies/repository-workflow.yaml` の例外に登録済み。
- P0 で直したこと: 状態文書を本書 1 本にした（`CURRENT_HANDOFF`・`SUPERVISOR_STATUS_REPORT`・dashboard は削除）。[docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md) の文字化け（2026-06-25 の `c18281b` 由来、117 行）を壊れる前の版から復元した。未統合ブランチの ID 重複は ED-17・ED-18 の `hold` 行として登録した。
- S2: コード・試験は揃っている。exact review package（MP4 SHA `a959dc50…c72d00f`）は 12/19 の本人回答で差し戻しとなり、工程を終了。
- 権限: rights / production / public / monetized / upload はすべて未承認。OUT-13 Candidate 005 は M6 deny の読み取り専用 archive。
- 完成の定義（本人回答 2026-12-09、計画時の問い）: 元動画→素材→rights 記録→編集→字幕→render→サムネ→YouTube **private** upload と receipt が 1 episode で通る状態。proposed 機能は計画提示後に本人が承認した分だけ approved にして実装する。12/09 の計画はこれを D5「公開を目指す」の回答として扱ったが誤りで、D5 の本人回答は 12/12 の「制作形式の検証を続ける」。
- 中身の到達度（2026-12-12 調査、本人所見「本当に公開を目指すことを提案するほど中身が良くなったか再調査」への答え）: 本人の編集判定が accept で、upload 候補になれる作品は 0 本。OUT-13 Candidate 005 は内部 accept 後に M6 で public・収益化とも deny、S2 v1-002 は判定未記録、ED-18 は reject、ED-14〜16 は未試行。12/09 の本番 render 受け入れは OUT-13 の 6 cut（deny 済みの中身）で、字幕・render の技術品質の確認にとどまる。投稿は fixture の dry-run だけ。第 2 周で投稿一式を中身の受理より先に作ったのは、品質の根拠ではなく完成の定義（通しで動くこと）に基づく工程順だった。
- 完成に必要な 11 系統の並行作業（2026-12-09〜10、7 系統）は main へ統合して終了。作業用の worktree とブランチは 12/15 に片付け、以後は main で作業する。Recordinator 親 Task `f33a4df6-15e6-592e-bfec-789691aab0f6`。
- 第 1 周（12/09）: 7 系統の評価と既存機能の修正 13 commit を main `d14a661` に統合（全件 695 passed、PYTHONUTF8=1）。本人が proposed を一括承認（投稿一式 PB-01〜04・INT-01、判定記録の統合 SH-11＋kind=editorial ED-19／production_render OUT-16／rights_acceptance CR-02、本番字幕 ED-21・本番 render OUT-15、episode_pack SH-02・GUI 工程導線 SH-03d、字幕取得 INT-02i・背景切り抜き INT-03/04・whisper.cpp INT-05・EWS-06、render 共通化 SH-12・縮減 SH-13、TH-02 採用、台帳整理、任意補助 ED-20・CR-03・ED-09b・SH-07b・INT-02j・MS-01b）。OUT-03・OUT-04・OUT-05・ED-14〜16 は proposed のまま。台帳への反映と整理は platform-health に一時委任。ブランチの main 取り込みは本人の委任で調整役が検証後に行う。
- 第 2 周（12/09）: 承認分の実装を main `da6ea64` に統合（PYTHONUTF8=1 で全件 867 passed。既定の cp932 では `test_text_measure` 1 件が落ちる既知の環境依存で platform-health が修正中）。入ったもの: SH-11 共通 recorder（`record-decision`/`verify-decision`）、PB-01〜04・INT-01・CR-03（stdlib で private upload まで、dry-run 確認済み）、ED-21・OUT-15・OUT-16・SH-12・SH-13（本番字幕 profile と production render、OUT-13 全 6 cut を本番 profile で render し validation passed）、ED-19・ED-20、SH-02・SH-03d・SH-07b（GUI のボタンだけで episode 作成から判定記録・episode_pack まで 12 手順を確認）、INT-02i・INT-05・EWS-06・INT-03/04・INT-02j・MS-01b・ED-09b（ダウンロードを要する実測は未実施）。台帳は FEATURE_HISTORY.md へ完了行を移し 22KB。

端末をまたぐ制作（12/19、main）: 共有フォルダは本人決定で Drive の `マイドライブ/video-generation/ClipPipeGen/shared`（S2・ED-14 のフォルダと同じ階層。別の場所の同名フォルダと取り違えない）。`push-episode`・`pull-episode` で Episode を Drive の共有フォルダ経由で受け渡す。手順は README の「端末をまたいで Episode を続ける」。Planner007 だけにある Episode（ED-14 の元素材など）は、Planner007 で一度 push すると J 端末・U9 で pull できる。

## 判断待ち

| ID | 問い | 選択肢 | 選ぶと変わること | 止まっている作業 | Recordinator Q |
|---|---|---|---|---|---|
| （なし） | | | | | |

回答済み（2026-12-19、出典: Claude Duet のメッセージ `cmsg_01WbdVeMAsMNkYAHpXETZx32BMyGHfrhjEDCv6fN59VeeA`）:
- S2-V（`clip-s2-subaru-evidence-linked-comparison-v1-002`、MP4 `a959dc50…c72d00f`）: 差し戻しでクローズ。理由は S2 の形式がレガシー化したため（本人）。S2 の工程は閉じ、作り直さない。
- ED-14-V（`clip-ed14-holo7dtd-day1-multicam-v1-001`、`final.mp4` `07076787…`）: 直す点あり。本人所見「スバルとおかゆの繋げ方でスバルの声がチャタリングして不自然。ぼたんのほうは自然。全くズレがない」。繋げ方は「特徴的な場面を他視点でも繰り返し見せて反応を載せる」案も挙がったが、プロジェクトの推奨で進める（本人）。推奨: 試作の直しは、場面ごとに音声の持ち主を一人に固定して映像だけ切り替える（plan の `audio` 欄で指定できる）。`judge-output --multicam-artifact <フォルダ>` で確認できる（CPG-011。合成プランの30秒交替は reject、固定は accept）。繰り返し見せる形は ED-15 の候補として残し、第1段階（一主視点）を優先する。
- 12/22（U9、CPG-019）: Drive から復元した両 MP4 の SHA-256 を各 run_manifest と照合し、S2-V は `reject`、ED-14-V は `bounded_repair` として record-decision で記録。各 Episode の `artifacts/decisions/editorial_<artifact id>.json`（Git 対象外）で verify-decision が両方 current。回答時刻は不明のため reviewed_at は回答記録 288572e の著者日時。

回答済み（2026-12-12、Recordinator `01M9AJ341FCCTZ8Y638J4R3W89`）: D1=A（Thank から transfer。12/12 受領）、D4=A（削除。12/12 実施）、D5=制作形式の検証を続ける。ED-14-DL=取得する（12/12 チャット）。
- Thank の push（12/12）で、D4 で消した `origin/codex/s2-evidence-linked-comparison-v1` が `b30aadc`（旧基準 3b2f5c7 の上の D ドライブ保存の commit、main より 114 behind）で作り直された。`codex/wiki-*` 2 本も同種の commit で更新。Thank 側の作業なので統合も削除もしていない。

## 次の一手

端末 Thank の準備と単位2の現在地（12/20、新しい clone の main）: 準備は Python 3.12.14（codex-runtime。README の 3.11 ではない）の venv、`npm ci`、けいふぉんと（SHA-256 一致）、ffmpeg 8.0.1 まで済み。`pytest -q` は 959 passed・2 failed（`test_subtitle_render_golden.py::test_overlay_proof_outputs_are_unchanged[ed10w_review_pack-*]` の golden SHA 不一致。Python 3.12 か Pillow の描画差と推定、3.11 での再確認は未）。`npm run smoke`・`smoke:electron` OK、`npm start` で ClipPipeGen の窓が出ることを確認。未了: yt-dlp が 2026.10.26 で要件 2026.12.06 に届かず（本人が普通の PowerShell で更新）、whisper.cpp・silero のモデルもこの端末には無い。単位2: `trace-clip-source`（取得なしの確認）で試しの切り抜き SNv1zRChA4o の元配信候補を2本得た（スバル Kfu13pGNAms 約3.6h、ぼたん nc8F_PXNtqw 約3.6h、いずれも説明欄に時刻が無く区間が自動で決まらない）。元配信はスバル配信 Kfu13pGNAms に決定（本人 12/20）。区間は未定（切り抜きの説明欄に元配信の時刻なし、チャプターは切り抜き内の時刻）で、元配信 3.6h から場面を探す手段が要る。取得は区間が決まり yt-dlp 更新と whisper.cpp・silero モデルが揃うまで未実施。単位2の本体（条件探索から実素材選定）は未着手。

試しの一本の通し（12/20、端末 Thank）: 元配信スバル Kfu13pGNAms、`make-episode` 相当の通しが state=done（episode clip_snv1zrcha4o、全13工程 exit 0、whisper 資産は自動取得）。区間は 0:25:00-0:36:00、決め方は method=most_replayed（切り抜き音声の audio_match は found=false で、配信の「最も再生された場面」へ退いた。切り抜きの場面と一致する保証はない）。出力 episodes/clip_snv1zrcha4o/renders/full_20261219T164913Z/rendered_video.mp4（SHA-256 b20fe2ae…4994）。試写ページ entry_001（仮題「【試作】7DTDハード 賑やかな3人チームの戦闘」）を共有フォルダ shared/reviews/clip_snv1zrcha4o/entry_001 に書き出し済み。本人の採否は未。

本人の方針（12/20）: まず速度重視で他端末と共有する。この通しの編集手法（最多再生による区間決定と一区間の切り出し）は大きくデグレしており採用しない。共有は済み（push-episode 21 file、試写ページ entry_001 も共有フォルダ）で、他端末は pull-episode で受け取れる。

別の編集方法の一本（12/20、端末 U9）: Thank の素材を `pull-episode` で受け、同じ 11 分から文字起こしの筋（発端=洞窟で死亡、反応=全ロスで帰還・ガソリン奴隷を志願、返し=ワンパンの説明、余韻=手厚い支援・採掘へ・「1日外出券」「班長かよ」）で 6 区間を選び、間を `edit-episode-uses --op cut-gap` で切った（版 sel_0008、出力 `renders/beats_20261220/rendered_video.mp4`、326.9 秒、SHA-256 58b23bc2…eaf5e、字幕は前版と同じ diagnostic 焼込み）。試写ページ entry_002 を共有フォルダ `shared/reviews/clip_snv1zrcha4o/entry_002` に書き出し、判定依頼 rq_002（仮の判定 accept）を Drive の写しに結び、`push-episode` 済み。本人の採否は未。区間の出所は前版と同じ最多再生の 11 分で、切り抜きの場面と一致する保証はない。U9 では YouTube の動画・音声の取得が全形式で HTTP 403（yt-dlp 2026.12.06 と 2026.12.18 版で同じ）で、切り抜き音声の照合（audio_match）を試せていない。U9 の準備: Python 3.11.0 の venv、`pytest -q` 972 passed、`npm run smoke`・`smoke:electron` OK、`npm start` で窓を確認。

区間の決め直し（12/20、U9）: U9 は動画・音声が 403 でも字幕（JSON3）は取れるため、`trace-clip-source` に字幕の照合（`locate_clip_text`、3 文字の並びが稀なものの一致で 20 秒窓ごとに配信内の位置を投票）を足した。SNv1zRChA4o の 47 窓のうち 81% がスバル配信 Kfu13pGNAms の 2:01〜3:10 に一致（ぼたん配信は 79%）し、切り抜きは 18 場面の寄せ集めと分かった。前の区間 0:25〜0:36 は切り抜きと無関係で、`judge-output` は前版・試作2 とも clip_alignment 0.0 で reject（本人の不採用と一致）。新しい決定は source=Kfu13pGNAms、section=2:00:30〜2:10:30、method=caption_match（`episodes/_trace/SNv1zRChA4o/decision.json`、`scenes` に 18 場面の対応）。この決定での通し（12/20、端末 Thank、main 23c8216）: `trace-clip-source --clip-url https://www.youtube.com/watch?v=SNv1zRChA4o --make --registered-by agent:thank --episode-id clip_snv1zrcha4o_v2 --shared-root <Drive の shared>`（yt-dlp は環境変数 `CLIPPIPE_YTDLP` で venv の 2026.12.12 を指定。PATH の 2026.10.26 は要件未満）が state=done、14 工程すべて exit 0。字幕照合は同じ結果（caption_match、found_share 0.809、18 場面、2:00:30-2:10:30）。出力 `episodes/clip_snv1zrcha4o_v2/renders/full_20261219T202226Z/rendered_video.mp4`（600.0 秒、1920x1080 h264/aac、SHA-256 d90d1d47…e6f1）。`judge-output` は accept（technical pass、clip_alignment 0.717、speech_density 0.968、length 600 秒 pass）で、仮の判定 accept の判定依頼を付け、共有フォルダ `shared/reviews/clip_snv1zrcha4o_v2/` への写しと `push-episode` まで済み。気付き: make-episode 内の判定では `stream_video_id` が null（`runs/make_*.json` が判定時点でまだ書かれていないため）で、元配信の取り違えの照合が効いていない。今回は同じ配信 Kfu13pGNAms なので結果に影響なし（`53b7041` で解消、U9 の判定では `stream_video_id`=Kfu13pGNAms）。

U9 の取得の解消と同じ流れの通し（12/20、U9、main 53b7041）: 403 の原因は GVS PO Token（yt-dlp の警告どおり。tv・ios・android_vr など 10 種のクライアントで同じ）。Edge・Chrome のクッキーは App-Bound Encryption で読めない。入れた道具: bgutil-ytdlp-pot-provider 2.0.2（生成器 `D:\AI-Runs\tools\bgutil\server` を npm ci＋tsc、プラグインを `~\.yt-dlp\plugins\bgutil-ytdlp-pot-provider\`）。yt-dlp の設定は `D:\AI-Runs\tools\ytdlp-u9\yt-dlp\config`（player_client=mweb、server_home、js-runtimes node）で、実行時だけ `XDG_CONFIG_HOME=D:\AI-Runs\tools\ytdlp-u9` と `TOKEN_TTL=0`（溜めたトークンは次の呼び出しで 403 になる）を渡す。取れるのは format 18（360p）だけ（他は SABR 専用）。共有先は U9 では `S:\マイドライブ\video-generation\ClipPipeGen\shared`。この条件で `trace-clip-source --clip-url https://www.youtube.com/watch?v=SNv1zRChA4o --make --registered-by agent:u9 --episode-id clip_snv1zrcha4o_v2_360p` が state=done（15 工程 exit 0）。出力 `episodes/clip_snv1zrcha4o_v2_360p/renders/full_20261220T063257Z/rendered_video.mp4`（600.0 秒、640x360 h264/aac、SHA-256 dbbef51f…5314）。`judge-output` は accept（technical pass、clip_alignment 0.767、speech_density 0.975、length 600 秒）で Thank 版（0.717・0.968、1080p）と同水準。判定依頼・写し・`push-episode` 済み。残る差は画質（360p）。

単位2の候補選び（12/20、U9、CPG-007）: yt-dlp の検索（メタデータのみ）で3人以上・一配信の一場面の切り抜き5本を `trace-clip-source --decide` にかけ、字幕照合（caption_match）で found_share 0.5 以上の上位3本を採った: cB0O_W4_JVM（スバル・ちょこ・ルーナ・ぼたん）→ SO4RGesjHjc 0:47:30-0:57:30（0.941）、WrLXHQDFJ_4（スバル・ちょこ・あやめ）→ o0v7SG5zbQc 0:00:40-0:10:40（0.897）、Zvr8Ltv8UCo（公式生放送4人）→ aQgq0DC5DEE 0:26:20-0:36:10（0.862）。予備 1Z_mUhCn5CU → dlgD7JG8EUE 1:34:10-1:44:10（0.771）、不採用 57WMpMGV2ZA（0.233）。決定は `episodes/_trace/<id>/decision.json`（git 対象外。どの端末でも `trace-clip-source --clip-url <URL> --decide` で動画を取らずに作り直せる）。U9 では字幕・メタデータの取得に PO Token の設定を渡さない（deno の起動確認が 15 秒で時間切れになり失敗する）。次は各1本を `--make` で全編まで通す（別カード）。

単位2の全編処理と自動判定（12/20、U9、CPG-008）。実行ログと判定JSONは Drive の `shared/episodes/<episode-id>/files/` に保存。
- `cB0O_W4_JVM`（`clip_cb0o_w4_jvm`）は `runs/make_20261220T141528Z.json` が `done`、`accept`。技術 pass（映像・音声あり、実測／予定 600.021 秒）、場面一致 0.950（下限 0.5）、発話比率 0.987（下限 0.6）、尺 600.0 秒（60.0〜1509.0 秒）で pass。
- `WrLXHQDFJ_4`（`clip_wrlxhqdfj_4`）は `runs/make_20261220T141538Z.json` が `done`、`accept`。技術 pass（映像・音声あり、実測 600.011 秒／予定 600.012 秒）、場面一致 0.717（下限 0.5）、発話比率 0.832（下限 0.6）、尺 600.0 秒（60.0〜865.5 秒）で pass。
- `Zvr8Ltv8UCo`（`clip_zvr8ltv8uco`、配信の 0:26:20〜0:36:10）は `runs/make_20261220T143501Z.json` が `done`、`accept`。技術 pass（映像・音声あり、実測／予定 590.0 秒）、場面一致 0.797（下限 0.5）、発話比率 0.985（下限 0.6）、尺 590.0 秒（60.0〜874.5 秒）で pass。

単位3a（使用IDの区間編集・元⇔出力の対応・境界をまたぐ字幕・区間の連結描画）を main に実装（12/19、クラウドの生成素材で確認）。次は (1) 実素材（ED-14 の元素材など Planner007 の `episodes/`）で `edit-episode-uses`→`render-selected-output --mode uses` を通す、(2) GUI の Episode タブへ区間編集と字幕の状態を出す（12/20 済、CPG-002 `a182e32`: status-episode の `use_timeline` を「Adopted media & output」の `#selection-timeline` に表示。12/22 CPG-015 で現行・履歴出力の再生と区間ごとのカット・復元を既存フォームに接続。合成場面で再起動・再出力・字幕境界を確認、独立検収待ち）。詳細は [GUI_MVP_SCOPE](docs/GUI_MVP_SCOPE.md) の単位3a。(1) は済（12/20、U9、CPG-001）: 実素材 `clip_snv1zrcha4o_v2_360p` で `edit-episode-uses --cut-gap use_001 355 415`（切り抜きの場面と重ならない配信 7585〜7645 秒）で 2 区間（sel_0003、540.0 秒）にし、`render-selected-output --mode uses` の出力 `renders/uses_cut_20261220/rendered_video.mp4`（SHA-256 85b43e78…6a88、recipe.json あり）を `replay-selected-output` が identical_bytes。`judge-output` は accept（clip_alignment 0.759＝前後 30 秒の余白で切った部分も一致に数えていたため 0.767 から微減、speech_density 0.972）。`push-episode` 済み。

再現性（12/19、main）: `render-selected-output --mode uses` は出力の横に `recipe.json`（採用画音の SHA-256・使用区間・字幕区間）と、受領記録に環境（Python・FFmpeg）と抜き出しコマの指紋を残す。`replay-selected-output` が recipe から作り直して比べる（identical_bytes / same_picture / differs / cannot_replay）。CPG-014（12/21、cf1a641）で区間連結の SRT 焼き込みは使用フォントを記録し、変更・欠落・識別情報のない旧字幕付き recipe は理由付き cannot_replay。字幕なしは従来どおり。DirectWrite が名前しか返さない場合の同名差し替え、別の描画経路、素材再取得の差と判定記録の分散は残る。

単位4（12/19、main）: `make-preview-entry` が現行出力の実コマからサムネを切り、題名つきの視聴ページを作る（出力は変えない）。`export-preview-entry` で共有フォルダへ写し、スマホで見て記録した気づきを `import-viewing-notes` で使用ID・元動画の時刻に直して `review/findings.json` に残す。クラウドの生成素材で確認。実素材の一本（試しの一本）で entry を作り、本人か初見の人に通しで見てもらうのが次。

判定で止まらない仕組み（12/19、main）: `request-review` で判定依頼を対象ファイルの SHA-256 に結ぶ。`attach-review-copy` が Drive 同期フォルダ内の同じバイトを確かめるまでは依頼は無効（本人に出さない）。仮の判定（`--provisional`）があれば工程はそれで進め、本人の `record-decision` が違えば `review-requests-status` が覆った依頼とやり直す工程を出す。対象が作り直されたら依頼は自動で無効。必須の依頼は期限後にリマインド対象。S2-V・ED-14-V は 12/19 に本人が回答済み。

単位1は済（12/15）。Episode内 `episode_selection.json` に採用版（映像・音声のSHA-256、使用ID）を追記し、出力は描画開始時の入力指紋に結ぶ。現行出力は指紋一致かつ再ハッシュ一致の一件だけで、判定・下書き・GUIの既定値もそれだけを指す（台帳順・更新日時の選択は廃止）。通常GUIで、A採用→描画中止（`renders/_interrupted/`へ隔離）→A描画→B登録のみでA維持→B採用でA出力が履歴へ→B描画→A再選択（sel_0001から分岐）でA出力が現行へ復帰→同サイズ改変で現行から外れ復元で戻る→再起動で同じ状態、を確認（検証Episode `episodes/unit1_gui_check_20261215`、画面 `D:\AI-Runs\ClipPipeGen\unit1_gui\`）。操作は画面上のボタンを DevTools 経由で押した（本人不在のため。人のマウス操作は未実施）。次の開発依頼では単位2（企画から実素材選定）と単位3（仮編集・基本字幕、使用IDに区間を付ける）を並行、単位4（入口付き全編試写）を準備。単位2の着手時の注意: GUI の文字起こしは vosk と fake だけで、CER の低い whisper.cpp は CLI からしか使えない（`gui/stage_actions.cjs`）。調査ブランチ `research/viewer-evidence`（公開指標と通し視聴で分かる範囲、9 行）は main に未反映。

[判断地図](recordinator://task/5707f5be-de9b-5e3b-baa0-5ae82222646d)は[参考2作の通し視聴](recordinator://task/afa643d8-4117-553e-8cdc-eba741666a01)待ち。新たな画音同時・1倍・無停止の確認手段か試写者の直後所見が届くまで再調査しない。以下のS2・ED-14も独立した本人判定待ち。いずれも単位1を止めない。

### 従来の形式検証と投稿条件

1. 済（12/12）: Thank が transfer ZIP と receipt を Drive（マイドライブ/video-generation/ClipPipeGen/clip-s2-…-v1-002）へ置き、この端末で `verify-private-artifact-transfer` が VERIFIED、13 file を `episodes/s2_evidence_linked_comparison_20260729/` へ復元。MP4 SHA `a959dc50…`・tree digest `ea2e6cb3…`・ffprobe（1920x1080、63.47 秒、h264/aac）が一致。
2. 本人: review 画面（`serve_review --port 8083`、`review/index.html`）で全編を見て、4 観点（同時二画面・引用と根拠・音声の切替・一つの理解更新）を pass / needs_repair / fail で判定する。Claude が `record-evidence-linked-comparison-decision` で exact artifact に記録する。
3. 済（12/12）: ED-14 の実素材試作。ホロ7DTDハード DAY1 の 3 視点 × 2 区間（各 600 秒、1080p60）を取得し、`episodes/ed14_holo7dtd_hard_day1_20250717/multicam/` で同期した。w2（ぼたん 92:00〜）はぼたん基準でおかゆ +0.32 秒・スバル -20.0 秒、ゲーム内時計の一致で別途確認済み。w1 はスバルとぼたんに共通の音が無い（7DTD の近接ボイスチャット）ため未同期。試作 `artifacts/clip-ed14-holo7dtd-day1-multicam-v1-001/final.mp4`（sha256 `07076787…`）。切替点は機械的な配置で、話の流れによる編集判断は入っていない。
4. 済（12/19）: ED-14 試作の本人所見（上の回答済みを参照）。気づいた点: 左上の視点ラベルがゲームの参加者一覧に重なる。s04 はスバルの死亡・リスポーン画面。
   直し版（12/20、U9、CPG-006）: w2 の 3 視点（format 18 / 360p）を U9 で再取得・同期（`w2_sync_u9_spread030.json`、botan 基準で okayu +0.39s・subaru -20.0s、全 aligned）し、全編 178 秒の `audio` を `botan` に固定・ラベルを `label_style`（`margin_l=360, margin_v=14, font_size=38`）で参加者一覧の右横へ移して `clip-ed14-holo7dtd-day1-multicam-v1-002`（`final.mp4` SHA-256 `9381e0e9…6a2c`）を描画。`judge-output --multicam-artifact` は accept（technical・sync・audio_continuity 178s・length 178s すべて pass）、試写ページを `shared/reviews/clip-ed14-holo7dtd-day1-multicam-v1-002/` へ書き出し済み（3 視点＋インベントリ画面でラベル非重なりを目視確認。画質は U9 取得の 360p 由来のため 1080p 版が必要なら J/Thank で再取得）。
5. ED-14の判定後に話の流れで切替点を選ぶ版を検討。ED-15・16は提案のまま。
6. 本人（任意）: 次 episode の source 選定、文字起こし精度の測り方（INT-05）。

- 保留（作品の accept まで）: 担当の (1) YMM4 サムネ base テンプレ（担当が YMM4 を画面操作で作り、本人は出来上がりの採否だけ。NLMYTGen の場所は解決済み）。本人の (2) OAuth クライアント作成と `youtube-auth`、(3) rights acceptance（scope=private_upload）、(4) private upload の指示。技術側の PB-01〜04・INT-01・CR-02 は fixture の dry-run まで main に入っている。
- 決定（12/09 本人）: 本番字幕の絵文字は strip。OUT-13 全 6 cut の本番 render（mp4 sha256 0153c725…）を kind=production_render で受け入れ記録済み（技術品質の受け入れで、中身の受理ではない）。
- 保留（proposed のまま）: OUT-03 visibility 更新（完成条件外）、OUT-04 完全自動サムネ合成・OUT-05 .ymmp ゼロ生成（担当が画面操作で行う YMM4 の書き出し＋TH-02 で足りるため保留を推奨）。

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
