# CONTINUATION — ClipPipeGen

最終確認: 2026-12-04（`docs/RUNTIME_STATE.md`・`docs/HANDOFF.md` の内容を git・実ファイルと照合して移した。旧文書は `git log` で引ける）

## 目標と完成条件

VTuber 切り抜き動画の制作補助（rights・素材・編集・サムネ・投稿の4レーンの半自動化）。現在の段階は ED-13（複数発言を同時表示する比較動画 S2）の人間による編集判定。
完成条件: S2 の exact package を人間が全編視聴し、編集判定（accept / revise / reject）を `record-evidence-linked-comparison-decision` で記録する。
詳細: `docs/project-context.md`、`docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md`、`docs/INVARIANTS.md`。

## 現在地

- 作業ブランチ: `codex/s2-evidence-linked-comparison-v1`、HEAD `c91db26`（2026-11-10）、上流 `origin/codex/s2-evidence-linked-comparison-v1` と `0 0`、作業ツリーは clean（2026-12-04 実測）。
- 実装 commit `3e6ebb9`（S2 本体）、decision recorder `5364581`、`ed7ff4f` が「コードは完了・レビュー package が無い」を明記した最後の状態記録。
- 状態: `S2_CODE_READY_LOCAL_REVIEW_PACKAGE_MISSING`。コード・docs・テストは portable。exact review package（`clip-s2-subaru-evidence-linked-comparison-v1-002`、MP4 7,829,406 bytes、SHA `a959dc50…c72d00f`、12 payload＋manifest）は source host（Thank）でだけ検証済みで、この端末の `episodes/` には S2 も S1 も無い（実測）。
- `main`（`edb782a`）は `origin/main` より 6 commit 遅れ。S2 ブランチは main へ未統合。
- 通常入口: `docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md`（review の起動手順は package 復元後）。
- 権限: rights / production / public / monetized / publication / upload はすべて未承認（`false`）。追加の remote 変更は未承認。OUT-13 Candidate 005 は `M6_CLOSED_DENY_EXACT_ARTIFACT` の読み取り専用 archive。

## 判断待ち

| ID | 問い | 選択肢 | 選ぶと変わること | 止まっている作業 | Recordinator Q |
|---|---|---|---|---|---|
| D1 | S2 の exact review package をどう用意するか | A: Thank から private transfer で同一 SHA の package を戻す / B: S1 の exact 入力を回復し、新しい identity で再生成する | A は identity と検証済み hash を保てる。B は MP4 SHA が変わり、S2 の検証を取り直す | S2 の人間による編集判定、ED-14 以降 | 未起票 |
| D2 | `CURRENT_HANDOFF.md`・`SUPERVISOR_STATUS_REPORT.md` と、`RUNTIME_STATE.md` の front matter を読む dashboard・テストを `CONTINUATION.md` へ付け替えてよいか | A: 付け替える（`docs_dashboard.py` ほかコード・テスト 10 ファイルの変更） / B: 現状維持 | A は状態文書が 1 本になる。B は `docs/RUNTIME_STATE.md` が dashboard 用に残る（現状は B。`docs/RUNTIME_STATE.md` を残置） | 状態文書の 1 本化の完了 | 未起票 |

## 次の一手

- 本人: D1 を選ぶ。A なら Thank 側で package を許可された経路で転送する。
- Claude/Codex: D1 の後、manifest 12 payload・tree digest `ea2e6cb3…8090`・MP4 SHA・ffprobe を再検証し、review UI を起動して本人へ渡す。終了条件: 本人の判定が `record-evidence-linked-comparison-decision` で exact artifact に束縛されて記録される。
- 本人: 判定後、ED-14（同期した複数参加者カメラ）以降の着手可否を決める（benchmark 名は staged scenario で、素材・rights の有無は未確認）。

## ブロッカー

- exact S2 package がこの端末に無い。原因: `episodes/` は ignored・tracked 0 で、別端末へは移らない。解消: D1 の A または B。
- package が無いので、browser 検証（wide 1440×1000 / narrow 390×844）と package validation を現行 checkout では再実行できない。2026-07 の source host での合格記録が最後。

## 引き継ぎ

- 実装・基準 commit: `3e6ebb9`（S2）。HEAD: この文書を含む commit（`git log -1` で確認）。上流 `origin/codex/s2-evidence-linked-comparison-v1` と同期。
- テスト結果: 2026-12-04 に `pytest tests` 全体 715 passed（`docs/HANDOFF.md` 削除後）。未解決の失敗: なし。
- 旧文書の扱い: `docs/HANDOFF.md`（1608 行）は削除済み。`docs/RUNTIME_STATE.md`（2353 行、2026-07-31）は、dashboard とテスト 10 ファイルがその front matter を読むため D2 まで残置した（現在地の正本は本書）。過去の OUT-02〜OUT-13 / ED-10 系の経緯は `docs/RUNTIME_HISTORY.md` と `git log` にある。
