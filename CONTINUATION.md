---
id: continuation
title: Continuation - ClipPipeGen
type: resume_surface
status: active
last_touched: 2026-12-05
current_slice: ED-13
phase: p0_single_baseline_integration
integration_branch: integrate/single-baseline-20261205
active_artifact: clip-s2-subaru-evidence-linked-comparison-v1-002
artifact_output_sha256: a959dc50a0b1b36d37644195fab9105403afdbc7e5f60dfc42ca90c70c72d00f
artifact_package_tree_digest_sha256: ea2e6cb359325210ed2e1f267d5f3a0b9f6ca22d31b229cbe8b569a24b508090
local_artifact_available: false
human_review_pending: true
rights_approval: not_granted
production_acceptance: false
public_use: false
upload_attempted: false
next_action: reflect_integration_branch_into_main_then_restore_exact_s2_package
---

# CONTINUATION — ClipPipeGen

最終確認: 2026-12-05（ブランチ 16 本・状態文書・Recordinator を照合し、再始動の工程 P0〜P3 を決めて P0 を実施した）

## 目標と完成条件

VTuber 切り抜き動画の制作補助（rights・素材・編集・サムネ・投稿の4レーンの半自動化）。成功定義 v1 は [CLAUDE.md](CLAUDE.md)、現スライスの詳細は [docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md](docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md)。
再始動の完成条件: P0 で main を 1 本の基準にし、P1〜P2 で S2（`clip-s2-subaru-evidence-linked-comparison-v1-002`）の人間判定を `record-evidence-linked-comparison-decision` で記録する。そのあと P3 で次の制作形式を選ぶ。

## 現在地

- 統合ブランチ `integrate/single-baseline-20261205`: `origin/main`（11/10 の文書整理）、S1・S2・decision recorder・状態文書の移行（旧 `docs/continuation-md-20261204`）、SH-10 private artifact transfer を 1 本にまとめた。main へは未反映（D3）。
- P0 で直したこと: 状態文書を本書 1 本にした（`CURRENT_HANDOFF`・`SUPERVISOR_STATUS_REPORT`・dashboard は削除）。[docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md) の文字化け（2026-06-25 の `c18281b` 由来、117 行）を壊れる前の版から復元した。未統合ブランチの ID 重複は ED-17・ED-18 の `hold` 行として登録した。
- S2: コード・試験は揃っている。exact review package（MP4 SHA `a959dc50…c72d00f`）は source host（Thank）でだけ検証済みで、この端末の `episodes/` には無い。
- 権限: rights / production / public / monetized / upload はすべて未承認。OUT-13 Candidate 005 は M6 deny の読み取り専用 archive。

## 判断待ち

| ID | 問い | 選択肢 | 選ぶと変わること | 止まっている作業 | Recordinator Q |
|---|---|---|---|---|---|
| D3 | 統合ブランチを main へどう反映するか（共通 policy は main 直 push 禁止、本リポ AGENTS.md は許可で食い違う） | A: 本人が main へ fast-forward する / B: 本リポを policy の例外に登録し、Claude が push する | A は policy どおり。B は今後の main 反映も Claude が行える | P0 の完了、統合済みブランチの削除 | 未起票 |
| D1 | S2 の exact review package をどう用意するか | A: Thank で `build-private-artifact-transfer` → この端末で `verify-private-artifact-transfer` / B: 素材を再取得し、新しい identity で再生成する | A は identity と検証済み hash を保てる。B は SHA が変わり、検証を取り直す | P1・P2 | 未起票 |
| D4 | 統合済みブランチ（`docs/continuation-md-20261204`・`codex/s2-…`・`codex/s1-…` 2 本・`codex/sh10-…`・`slim/docs-cleanup` と `D:\wt-cpg`）を削除してよいか | A: 削除する / B: 残す | A なら残るブランチが保留レーン（ED-17・ED-18）と古い試作だけになる | ブランチの整理 | 未起票 |
| D5 | 再始動の目標 | 制作形式の検証を続ける（ED-14〜） / 公開を目指す（INT-01・PB-*） / 保留レーン（ED-17・ED-18）を再開する | 公開を目指すなら rights gate が主なボトルネックになる | P3 | 未起票 |

## 次の一手

- 本人: D3 を選ぶ。A なら `git switch main; git merge --ff-only origin/integrate/single-baseline-20261205; git push origin main`。
- 本人: D1 を選ぶ。A なら Thank で S2 package の transfer ZIP と receipt を作り、この端末へ渡す（手順は [docs/PRIVATE_ARTIFACT_TRANSFER.md](docs/PRIVATE_ARTIFACT_TRANSFER.md)）。
- Claude: D1 の後、verify・manifest・tree digest・MP4 SHA・ffprobe を確かめて review UI を起動する。終了条件: 本人の判定が exact artifact に記録される。
- Claude: D4 が A なら削除前に差分を確かめて削除し、AGENTS.md の growth-baseline を実測値へ直す。

## ブロッカー

- exact S2 package がこの端末に無い。原因: `episodes/` は ignored で Git では移らない。解消: D1。

## 引き継ぎ

- 実装 commit: S2 `3e6ebb9`、recorder `5364581`、SH-10 `fe11fcf`。HEAD: この文書を含む commit（`git log -1`）。上流: `origin/integrate/single-baseline-20261205` と一致させて push する。
- テスト結果: 2026-12-05、統合ブランチ（文字化け修復後）で `python -m pytest -q` 全件 642 passed（3 分 22 秒）。12/04 の 712 件との差は、main 側で過去状態を固定する試験を削った分と SH-10 の 21 件の追加。未解決の失敗なし。
- 過去の経緯: OUT-02〜OUT-13・ED-10 系は各 `docs/output_layer/*.md` と `git log`（旧 `docs/RUNTIME_STATE.md`・`docs/HANDOFF.md` は `git show edb782a:<path>` で読める）。
