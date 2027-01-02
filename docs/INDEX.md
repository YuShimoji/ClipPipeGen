# 索引 — ClipPipeGen

## どこに何があるか
| 対象 | 正本と見出し |
|---|---|
| 導入・全編・試写・共有 | [README](../README.md)「別の端末で始める」「素材の取得から全編まで一回で通す」「題名とサムネを付けて全編を試写する」「端末をまたいで Episode を続ける」 |
| 再開・工程・投稿前の確認 | [CONTINUATION](../CONTINUATION.md)「再開先」「次の一手」「最終目標までの工程」「本人の一歩」「ブロッカー」 |
| 実素材・U9・保管先 | [履歴](FEATURE_HISTORY.md)「使っている実素材」「U9 の取得」「形式検証と保管先」「統合・動作確認の記録」 |
| 回答の原文・出典 | [履歴](FEATURE_HISTORY.md)「本人回答・所見の原文記録」 |
| 方針・完成条件 | [CLAUDE](../CLAUDE.md)「成功定義（v1）」「絶対的な制約」 |
| 責務・CLI bridge | [境界](AUTOMATION_BOUNDARY.md)「Integration マップ」「NLMYTGen CLI bridge 方針」 |
| 機能・ID・状態 | [機能表](FEATURE_REGISTRY.md)「ID 規則」「状態」「状態遷移ログ」 |
| 第1段階・ED-22 | [GUI計画](GUI_MVP_SCOPE.md)「開発単位と統合順」「第1段階の受入手順」 |
| レーン・初期計画・編集形式 | [LANES](LANES.md) / [Slice 1](FIRST_SLICE.md) / [編集形式](EDITORIAL_FORM_VARIANTS.md) |
| サムネ書き出し | [YMM4手順](walkthrough/YMM4_THUMBNAIL_TEMPLATE_AUTHORING.md)「担当の作業」・[CPG-034](../board/cards/CPG-034.md)「手順」 |
| 多視点の自動判定基準 | [機能表](FEATURE_REGISTRY.md)「Campaign Horizon」の ED-14 行・[判定コード](../src/integrations/render/multicam_judgment.py)・[CLI](../src/cli/judge_output.py) |
| かんばん | [運用](../board/README.md)「ClipPipeGenでの置き方」・`board/cards/` |
| 成果物と移送 | [台帳](../artifacts/ARTIFACTS.md) / [移送](PRIVATE_ARTIFACT_TRANSFER.md) / [引継ぎ](NON_REPO_ARTIFACT_HANDOFF.md) |
| 取得・試写・形式 | [取得](ASSET_FETCH_BOUNDARY.md) / [音声](YTDLP_AUDIO_SPEC.md) / [動画](YTDLP_VIDEO_SPEC.md) / [試写](PREVIEW_PACK.md) / [schema](SCHEMAS/v1/episode_pack.md) |
| S2・企画・地図 | [S2](output_layer/S2_EVIDENCE_LINKED_COMPARISON.md) / [企画](content_planning/README.md) / [flow.json](../.promptpalette/flow.json) |
| Git外の成果物 | [README](../README.md)「Git に入らない成果物を受け取る」 |

## 決まり
| 対象 | 正本・日付 |
|---|---|
| 動画・音声・画面の確認でしてはいけないこと | [AGENTS](../AGENTS.md)「動画・音声・画面の確認」2026-12-23 |
| 本人に回さない作業・採否 | [AGENTS](../AGENTS.md)「本人に回す作業」2026-12-20 |
| NLMYTGen の中身を読める範囲 | [制約](INVARIANTS.md)「NLMYTGen との関係」・[最小ルール](../.claude/CLAUDE.md) 2026-12-10 |
| 素材不足・判定・Task書込停止 | [運用](../board/README.md)「ClipPipeGenでの置き方」・[履歴](FEATURE_HISTORY.md)「2026-12-19〜20 進め方の決まり・参照」2026-12-19〜20（`e773bb6`・`78a7309`） |
| 権利・外部連携・未実装 | [制約](INVARIANTS.md)「Rights Readback」「Integrations 隔離」「Prohibited Interpretations / Shortcuts」2026-05-08 |
| 機能の承認 | [CLAUDE](../CLAUDE.md)「機能追加のルール」2026-05-06 |
| 停止・報告 | [契約](AGENT_OPERATION_CONTRACT.md)「True Stop Conditions」「Report Format」「Prohibited Report Contents」2026-12-05 |
| 改訂 | [変更管理](PROMPT_CHANGE_MANAGEMENT.md)「Preserved Nuances」2026-06-15 |
| Git・試写の保護 | [AGENTS](../AGENTS.md)「Git 運用」「Worktree cleanup」・[hook](../.githooks/pre-commit) 2026-12-21 |

## 直近の判断
| 日付 | 要点 | 出典 |
|---|---|---|
| 2027-01-02 | 収益化の形式は複数配信を編む10〜15分の切り抜きを推す（本人の採否待ち） | [再開先](../CONTINUATION.md)「収益化に向けた形式」・[CPG-048](../board/cards/CPG-048.md) |
| 2026-12-25 | 担当・検収の名指しを避ける | [AGENTS](../AGENTS.md)・`16e84c9` |
| 2026-12-24 | 仕上げ版は申告2件を保留 | [再開先](../CONTINUATION.md)「次の一手」・`43ea22a` |
| 2026-12-24 | 発話境界は合否対象外 | [CPG-041](../board/cards/CPG-041.md)・`6641edc` |
| 2026-12-23 | 通す1本は `clip_snv1zrcha4o_v2` | [CPG-016](../board/cards/CPG-016.md)・`e062c9e` |
| 2026-12-23 | 無音・窓なし、YMM4 サムネ通し確認 | `147a36b`・[CPG-034](../board/cards/CPG-034.md)・`c8c0131`・`6ac1245` |
| 2026-12-23 | U9 は360pまで、Thank 1080pを使用 | [CPG-028](../board/cards/CPG-028.md)・`6a624f1` |
| 2026-12-23 | 残り工程承認 | `6e7f646`・`7f2bbc5` |
| 2026-12-20 | 本人の作業範囲・多視点の自動判定 | `f54cc34`・`9492b15`・`23c8216`・[CPG-010](../board/cards/CPG-010.md)・[CPG-011](../board/cards/CPG-011.md)・`a653ae9`・`747a82e` |
| 2026-12-19 | S2-V reject・ED-14-V bounded_repair | [履歴](FEATURE_HISTORY.md)「2026-12-19 回答済み」・[CPG-019](../board/cards/CPG-019.md)・`288572e`・`6bb9659`・`e63fc0d` |
| 2026-12-12 | D1=A・D4=A・D5=制作形式検証 | [履歴](FEATURE_HISTORY.md)「2026-12-12 調査・本人回答」・`fa772d3` |
| 2026-12-09 | 絵文字除去・技術品質のみ受入 | [履歴](FEATURE_HISTORY.md)「2026-12-09 本番字幕と OUT-13」・`cb97e19`・`adf410c` |
