---
id: continuation
title: Continuation - ClipPipeGen
type: resume_surface
status: active
last_touched: 2026-12-08
current_slice: ED-13
phase: p1_restore_exact_s2_review_package
active_branch: main
active_artifact: clip-s2-subaru-evidence-linked-comparison-v1-002
artifact_output_sha256: a959dc50a0b1b36d37644195fab9105403afdbc7e5f60dfc42ca90c70c72d00f
artifact_package_tree_digest_sha256: ea2e6cb359325210ed2e1f267d5f3a0b9f6ca22d31b229cbe8b569a24b508090
local_artifact_available: false
human_review_pending: true
rights_approval: not_granted
production_acceptance: false
public_use: false
upload_attempted: false
next_action: integrate_wave2_starting_with_shared_decision_recorder
---

# CONTINUATION — ClipPipeGen

最終確認: 2026-12-09（D5 に本人回答。完成の定義を private upload までに確定し、系統別の評価・開発セッションを起動した）

## 目標と完成条件

VTuber 切り抜き動画の制作補助（rights・素材・編集・サムネ・投稿の4レーンの半自動化）。成功定義 v1 は [CLAUDE.md](CLAUDE.md)、現スライスの詳細は [docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md](docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md)。
再始動の完成条件: P0 で main を 1 本の基準にし、P1〜P2 で S2（`clip-s2-subaru-evidence-linked-comparison-v1-002`）の人間判定を `record-evidence-linked-comparison-decision` で記録する。そのあと P3 で次の制作形式を選ぶ。プロジェクト全体の完成条件は、1 episode が YouTube private upload と receipt まで通ること（D5、2026-12-09）。

## 現在地

- main（P0 完了）: `origin/main`（11/10 の文書整理）、S1・S2・decision recorder・状態文書の移行、SH-10 private artifact transfer を統合ブランチ `integrate/single-baseline-20261205` で 1 本にまとめ、main へ fast-forward した。main への直接反映は本人判断（2026-12-05）で `~/.codex/policies/repository-workflow.yaml` の例外に登録済み。
- P0 で直したこと: 状態文書を本書 1 本にした（`CURRENT_HANDOFF`・`SUPERVISOR_STATUS_REPORT`・dashboard は削除）。[docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md) の文字化け（2026-06-25 の `c18281b` 由来、117 行）を壊れる前の版から復元した。未統合ブランチの ID 重複は ED-17・ED-18 の `hold` 行として登録した。
- S2: コード・試験は揃っている。exact review package（MP4 SHA `a959dc50…c72d00f`）は source host（Thank）でだけ検証済みで、この端末の `episodes/` には無い。
- 権限: rights / production / public / monetized / upload はすべて未承認。OUT-13 Candidate 005 は M6 deny の読み取り専用 archive。
- 完成の定義（D5、本人回答 2026-12-09）: 元動画→素材→rights 記録→編集→字幕→render→サムネ→YouTube **private** upload と receipt が 1 episode で通る状態。proposed 機能は計画提示後に本人が承認した分だけ approved にして実装する。
- 進行中（2026-12-09〜）: 完成に必要な 11 系統を 7 セッション（rights-publish / source-transcript / editorial-forms / subtitle-render / thumbnail / episode-gui / platform-health）で評価・計画・実装中。各セッションは自分のワークツリーとブランチで作業し、本書・REGISTRY・AGENTS・CLAUDE・AUTOMATION_BOUNDARY・INVARIANTS は調整役だけが書く。Recordinator 親 Task `f33a4df6-15e6-592e-bfec-789691aab0f6`。
- 第 1 周（12/09）: 7 系統の評価と既存機能の修正 13 commit を main `d14a661` に統合（全件 695 passed、PYTHONUTF8=1）。本人が proposed を一括承認（投稿一式 PB-01〜04・INT-01、判定記録の統合 SH-11＋kind=editorial ED-19／production_render OUT-16／rights_acceptance CR-02、本番字幕 ED-21・本番 render OUT-15、episode_pack SH-02・GUI 工程導線 SH-03d、字幕取得 INT-02i・背景切り抜き INT-03/04・whisper.cpp INT-05・EWS-06、render 共通化 SH-12・縮減 SH-13、TH-02 採用、台帳整理、任意補助 ED-20・CR-03・ED-09b・SH-07b・INT-02j・MS-01b）。OUT-03・OUT-04・OUT-05・ED-14〜16 は proposed のまま。台帳への反映と整理は platform-health に一時委任。ブランチの main 取り込みは本人の委任で調整役が検証後に行う。
- 第 2 周（12/09）: 承認分の実装を main `da6ea64` に統合（PYTHONUTF8=1 で全件 867 passed。既定の cp932 では `test_text_measure` 1 件が落ちる既知の環境依存で platform-health が修正中）。入ったもの: SH-11 共通 recorder（`record-decision`/`verify-decision`）、PB-01〜04・INT-01・CR-03（stdlib で private upload まで、dry-run 確認済み）、ED-21・OUT-15・OUT-16・SH-12・SH-13（本番字幕 profile と production render、OUT-13 全 6 cut を本番 profile で render し validation passed）、ED-19・ED-20、SH-02・SH-03d・SH-07b（GUI のボタンだけで episode 作成から判定記録・episode_pack まで 12 手順を確認）、INT-02i・INT-05・EWS-06・INT-03/04・INT-02j・MS-01b・ED-09b（ダウンロードを要する実測は未実施）。台帳は FEATURE_HISTORY.md へ完了行を移し 22KB。

## 判断待ち

| ID | 問い | 選択肢 | 選ぶと変わること | 止まっている作業 | Recordinator Q |
|---|---|---|---|---|---|
| D1 | S2 の exact review package をどう用意するか | A: Thank で `build-private-artifact-transfer` → この端末で `verify-private-artifact-transfer` / B: 素材を再取得し、新しい identity で再生成する | A は identity と検証済み hash を保てる。B は SHA が変わり、検証を取り直す | P1・P2 | `01M9AJ341FCCTZ8Y638J4R3W89`（d1） |
| D4 | 統合済みブランチ（`docs/continuation-md-20261204`・`codex/s2-…`・`codex/s1-…` 2 本・`codex/sh10-…`・`slim/docs-cleanup` と `D:\wt-cpg`・`integrate/single-baseline-20261205`）を削除してよいか | A: 削除する / B: 残す | A なら残るブランチが保留レーン（ED-17・ED-18）と古い試作だけになる | ブランチの整理 | 同上（d4） |

## 次の一手

- Claude（調整役）: rights-publish の結合作業（CR-02 を実 verify_decision へ、本番 render receipt とサムネ readback を publish_draft へ接続、fixture で upload --dry-run ready=true）と platform-health の台帳・cp932 修正を受けて main へ取り込む。
- 本人（完成までに要る操作）: (1) YMM4 でサムネ base テンプレ（.ymmp）を作り、patch 後の画像を書き出す（NLMYTGen の場所は `config/nlmytgen_path.json` で解決済み、12/09）、(2) Google Cloud で OAuth クライアント作成と `youtube-auth` の同意、(3) rights acceptance の判定（scope=private_upload）、(4) private upload の実行指示。任意: 次 episode の source 選定、文字起こし精度の測り方（INT-05）。
- 決定（12/09 本人）: 本番字幕の絵文字は strip（消す）。subtitle-render が profile に反映し OUT-13 全 6 cut を再 render（mp4 sha256 0153c725…、validation passed、glyph fallback 0）。本人が「受け入れる」と回答し、kind=production_render の receipt を記録（verify-production-render で accepted）。
- 保留（proposed のまま）: OUT-03 visibility 更新（完成条件外）、OUT-04 完全自動サムネ合成・OUT-05 .ymmp ゼロ生成（thumbnail は不承認・保留を推奨。YMM4 手動書き出し＋TH-02 で足りる）、ED-14〜16。
- 未解決: S2 v1-002 が reject 済みかは本人の記憶に無く、EDITORIAL_FORM_VARIANTS.md（reject 済みと記載）と本書（判定待ち）が食い違う。editorial-forms が出所を調査中。
- 本人: Recordinator の「回答待ち」で D1・D4 に答える（D5 は 12/09 にチャットで回答済み）。D1 を選ぶ。A なら Thank で S2 package の transfer ZIP と receipt を作り、この端末へ渡す（手順は [docs/PRIVATE_ARTIFACT_TRANSFER.md](docs/PRIVATE_ARTIFACT_TRANSFER.md)）。
- Claude: D1 の後、verify・manifest・tree digest・MP4 SHA・ffprobe を確かめて review UI を起動する。終了条件: 本人の判定が exact artifact に記録される。
- Claude: D4 が A なら削除前に差分を確かめて削除し、AGENTS.md の growth-baseline を実測値へ直す。

## ブロッカー

- exact S2 package がこの端末に無い。原因: `episodes/` は ignored で Git では移らない。解消: D1。

## 引き継ぎ

- 実装 commit: S2 `3e6ebb9`、recorder `5364581`、SH-10 `fe11fcf`。HEAD: この文書を含む commit（`git log -1`）。上流: `origin/main` と一致させて push する。
- テスト結果: 2026-12-08、この端末（Planner007）の main `c38e30a` で `python -m pytest -q` 全件 642 passed（3 分 41 秒）。12/05 の統合ブランチと同数。12/04 の 712 件との差は、main 側で過去状態を固定する試験を削った分と SH-10 の 21 件の追加。未解決の失敗なし。
- 過去の経緯: OUT-02〜OUT-13・ED-10 系は各 `docs/output_layer/*.md` と `git log`（旧 `docs/RUNTIME_STATE.md`・`docs/HANDOFF.md` は `git show edb782a:<path>` で読める）。
