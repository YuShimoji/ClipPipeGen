# 索引 — ClipPipeGen

正本への案内。写しを置かない。当たる行の先だけを開く。

## どこに何があるか
| 探すもの | 正本 |
|---|---|
| 概要・導入・1本通し・試写・共有 | [README](../README.md)「別の端末で始める」「素材の取得から全編まで一回で通す」「題名とサムネを付けて全編を試写する」「端末をまたいで Episode を続ける」 |
| 再開先・次の一手・ブロッカー・実素材・U9 | [CONTINUATION](../CONTINUATION.md)「再開先」「次の一手」「ブロッカー」「使っている実素材」「U9 の取得」 |
| 方針・成功定義v1・絶対制約 | [CLAUDE](../CLAUDE.md)「成功定義（v1）」「絶対的な制約」 |
| 運用・責務・NLMYTGen境界 | [INVARIANTS](INVARIANTS.md)「NLMYTGen との関係」 / [.claude/CLAUDE](../.claude/CLAUDE.md)「最小ルール」 |
| 自動化境界・CLI bridge | [AUTOMATION_BOUNDARY](AUTOMATION_BOUNDARY.md)「Integration マップ」「NLMYTGen CLI bridge 方針」 |
| 機能一覧・ID・状態・多視点基準 | [FEATURE_REGISTRY](FEATURE_REGISTRY.md)「ED-14」「ID 規則」「状態」（履歴・原文: [HISTORY](FEATURE_HISTORY.md)） |
| 第1段階計画・ED-22・受入手順 | [GUI_MVP_SCOPE](GUI_MVP_SCOPE.md)「開発単位と統合順」「第1段階の受入手順」 |
| レーン・Slice 1・編集形式 | [LANES](LANES.md) / [FIRST_SLICE](FIRST_SLICE.md) / [EDITORIAL_FORM_VARIANTS](EDITORIAL_FORM_VARIANTS.md) |
| サムネ雛形・YMM4書き出し手順 | [YMM4手順](walkthrough/YMM4_THUMBNAIL_TEMPLATE_AUTHORING.md)「担当の作業」「手順」（実例: [CPG-034](../board/cards/CPG-034.md)） |
| 多視点自動判定コード | [multicam_judgment.py](../src/integrations/render/multicam_judgment.py) / [judge_output.py](../src/cli/judge_output.py) |
| かんばん運用・カード | [board/README](../board/README.md)「ClipPipeGenでの置き方」 / `board/cards/` |
| 運用契約・停止条件・報告様式 | [契約](AGENT_OPERATION_CONTRACT.md)「True Stop Conditions」「Report Format」 |
| 仕様改訂・台帳・非リポ移送 | [改訂](PROMPT_CHANGE_MANAGEMENT.md) / [台帳](../artifacts/ARTIFACTS.md) / [移送](PRIVATE_ARTIFACT_TRANSFER.md) / [handoff](NON_REPO_ARTIFACT_HANDOFF.md) |
| 取得・yt-dlp・preview・schema | [取得](ASSET_FETCH_BOUNDARY.md) / [音声](YTDLP_AUDIO_SPEC.md) / [動画](YTDLP_VIDEO_SPEC.md) / [preview](PREVIEW_PACK.md) / [schema](SCHEMAS/v1/episode_pack.md) |
| S2・企画・ワークフロー地図 | [S2](output_layer/S2_EVIDENCE_LINKED_COMPARISON.md) / [企画](content_planning/README.md) / [flow.json](../.promptpalette/flow.json) |
| Git外成果物（S2・ED-14・OUT-13） | Drive `video-generation/ClipPipeGen/` / [README](../README.md)「Git に入らない成果物を受け取る」 |
## 決まり
| 決まり | 正本 |
|---|---|
| 動画・音声・画面の確認でしてはいけないこと | [AGENTS](../AGENTS.md)「動画・音声・画面の確認」 |
| 本人に回さない作業の範囲 | [AGENTS](../AGENTS.md)「本人に回す作業」 |
| NLMYTGen の中身を読んでよい範囲 | [INVARIANTS](INVARIANTS.md)「NLMYTGen との関係」 / [.claude/CLAUDE](../.claude/CLAUDE.md)「最小ルール」 |
| 素材不足で止めない・自動判定で進む | [board/README](../board/README.md)「ClipPipeGenでの置き方」 / [AGENTS](../AGENTS.md)「本人に回す作業」 |
| 権利・sidecar 値だけで止めない | [INVARIANTS](INVARIANTS.md)「Rights Readback」 |
| 未実装を禁止扱いしない・外部隔離 | [INVARIANTS](INVARIANTS.md)「Integrations 隔離」「Prohibited Interpretations / Shortcuts」 |
| Git（noreply・main直push） | [AGENTS](../AGENTS.md)「Git 運用」 / [pre-commit](../.githooks/pre-commit) |
| cleanup・`episodes/`・試写保護 | [AGENTS](../AGENTS.md)「Worktree cleanup」 |
| 報告・`next-prompt`・地図更新 | [AGENTS](../AGENTS.md)「完了報告と地図」 / [契約](AGENT_OPERATION_CONTRACT.md)「Report Format」 |
| 新機能は `proposed`→`approved` | [FEATURE_REGISTRY](FEATURE_REGISTRY.md)「状態」 / [CLAUDE](../CLAUDE.md)「機能追加のルール」 |
## 直近の判断
| 日付 | 要点 | 出典 |
|---|---|---|
| 2026-12-23 | 動画・画面確認は無音・窓なし | [AGENTS](../AGENTS.md)「動画・音声・画面の確認」・`147a36b` |
| 2026-12-23 | 通す1本は `clip_snv1zrcha4o_v2` | [CPG-016](../board/cards/CPG-016.md)・`e062c9e` |
| 2026-12-23 | YMM4 サムネ通し確認済 | [CPG-034](../board/cards/CPG-034.md)・`c8c0131`・`6ac1245` |
| 2026-12-23 | U9 は 360p 超不可（Thank 1080p） | [CPG-028](../board/cards/CPG-028.md)・`6a624f1` |
| 2026-12-23 | 残り工程承認（ED-22・INT-06） | [CONTINUATION](../CONTINUATION.md)「最終目標までの工程」・`6e7f646`・`7f2bbc5` |
| 2026-12-20 | 本人に回さない範囲・YMM4・自動判定 | [AGENTS](../AGENTS.md)「本人に回す作業」・`f54cc34`・`9492b15`・`23c8216` |
| 2026-12-20 | 多視点の自動判定基準 | [CPG-010](../board/cards/CPG-010.md)・[CPG-011](../board/cards/CPG-011.md)・`a653ae9`・`747a82e` |
| 2026-12-19 | Task 書込停止、かんばんへ移行 | [board/README](../board/README.md)・`e773bb6`・`78a7309` |
| 2026-12-19 | S2-V `reject`・ED-14-V `bounded_repair` | [HISTORY](FEATURE_HISTORY.md)「本人回答・所見の原文記録」・`cmsg_01WbdVeMAsMNkYAHpXETZx32BMyGHfrhjEDCv6fN59VeeA`・[CPG-019](../board/cards/CPG-019.md)・`288572e`・`6bb9659`・`e63fc0d` |
| 2026-12-12 | D1=A・D4=A・D5=制作形式検証・中身再調査 | Q `01M9AJ341FCCTZ8Y638J4R3W89`・[HISTORY](FEATURE_HISTORY.md)「本人回答・所見の原文記録」・[REGISTRY](FEATURE_REGISTRY.md)「状態遷移ログ」 |
