# ClipPipeGen

> 現在地・判断待ち・次の一手は [CONTINUATION.md](CONTINUATION.md) が正本。機能の全件は [docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md)、過去の slice（OUT-01〜OUT-13、ED-07〜ED-12、JP/HoloEN pilot）の経緯は各 `docs/output_layer/*.md` と `git log` にある。

ホロライブ等の VTuber 切り抜き動画制作を、権利・素材・編集・サムネ・投稿の4レーンで半自動化する制作補助ツール。

## このリポジトリの位置付け

- 元動画 → 素材取得 → rights 記録 → カット候補 → 字幕案 → サムネ slot patch → upload までを接着する Python ツール群。
- 動画レンダリング・字幕焼き込み・音声合成・公開操作は、実装された integration / 外部ツール / GUI 導線で段階的に扱う。
- [NLMYTGen](https://github.com/YuShimoji/NLMYTGen) とは別リポ。共有は CLI / schema / module 単位のみ。GUI は共有しない。

## 4レーン

| レーン | 責務 | 主成果物 |
|---|---|---|
| Compliance / Rights | 権利・出典・状態の記録 | `rights_manifest.json` |
| Material Sourcing | 素材取得・背景切り抜き受領・素材台帳（横断レイヤー） | `material_ledger.json` / 透過PNG＋sidecar |
| Editing | カット候補・字幕案・YMM4/NLE 配置データ | `edit_pack.json` |
| Thumbnail | YMM4 サムネテンプレ slot patch | patched `.ymmp` |
| Publishing | metadata draft・upload | `publish_draft.json` |

詳細: [docs/LANES.md](docs/LANES.md)

## North Star

- rights / material / edit / thumbnail / publishing の情報を episode 単位でつなぎ、制作作業を止めない。
- 外部素材取得・背景切り抜き・upload は通常の integration 候補として扱う。未実装なら「未実装」と表示し、禁止扱いにしない。
- 権利・出典・利用条件は readback と判断材料として残す。`pending` / `unverified` / `unknown` などの値だけで local CLI を止めない。
- YMM4 / 外部 NLE / YouTube など外部ツールとの境界は integration として明示し、必要になった順に実装する。

詳細: [docs/INVARIANTS.md](docs/INVARIANTS.md) / [docs/AUTOMATION_BOUNDARY.md](docs/AUTOMATION_BOUNDARY.md)


## 現在のスライス

ED-13（S2 evidence-linked comparison）。2026-07-18 と 07-25 の大空スバル通常配信を同時二画面で比較する 3 beat / 63.5 秒の説明動画 `clip-s2-subaru-evidence-linked-comparison-v1-002`（MP4 SHA `a959dc50…c72d00f`）。機械検証は source host で合格済み、人間の編集判定は未記録。review package は ignored の `episodes/` にあり Git では移らないため、判定の前に package の復元が要る。判定は `record-evidence-linked-comparison-decision` で exact artifact に記録する。rights・production・public・upload は未承認。

詳細: [docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md](docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md) / [docs/FIRST_SLICE.md](docs/FIRST_SLICE.md)


## 1 episode 通し手順

docs/walkthrough/SLICE1_WALKTHROUGH.md — `init-episode` から `patch-thumbnail` までの 11 ステップ runbook（追跡外。`git show 3f0b56d^:docs/walkthrough/SLICE1_WALKTHROUGH.md` で読める）。
[docs/walkthrough/YMM4_THUMBNAIL_TEMPLATE_AUTHORING.md](docs/walkthrough/YMM4_THUMBNAIL_TEMPLATE_AUTHORING.md) — YMM4 上で `thumb.*` Remark 付き base template を authoring する手順。

ローカル素材から制作判断面までの最小確認:

```powershell
uvx python -m src.cli.main build-local-preview-pack `
  --episode-id local_preview_001 `
  --local-media path\to\input.mp4 `
  --material-id src_audio_local_001
```

詳細: [docs/PREVIEW_PACK.md](docs/PREVIEW_PACK.md)

## 入口

- 運用ルール正本: [docs/INVARIANTS.md](docs/INVARIANTS.md) / [docs/AUTOMATION_BOUNDARY.md](docs/AUTOMATION_BOUNDARY.md)
- asset_fetch 境界: [docs/ASSET_FETCH_BOUNDARY.md](docs/ASSET_FETCH_BOUNDARY.md)
- local preview pack: [docs/PREVIEW_PACK.md](docs/PREVIEW_PACK.md)
- 現在地・判断待ち・次の一手: [CONTINUATION.md](CONTINUATION.md)
- 編集形式の明示選択: [docs/EDITORIAL_FORM_VARIANTS.md](docs/EDITORIAL_FORM_VARIANTS.md)
- 別端末との成果物の受け渡し（`build-` / `verify-private-artifact-transfer`）: [docs/PRIVATE_ARTIFACT_TRANSFER.md](docs/PRIVATE_ARTIFACT_TRANSFER.md)
- 機能一覧（全件把握）: [docs/FEATURE_REGISTRY.md](docs/FEATURE_REGISTRY.md)
- GUI MVP: [docs/GUI_MVP_SCOPE.md](docs/GUI_MVP_SCOPE.md)
- AI エージェント入口: [AGENTS.md](AGENTS.md)

## 成果物の一覧（人が開いて確かめるもの）

追跡対象の動画・画像成果は無い（動画の実体は repo 外。`docs/NON_REPO_ARTIFACT_HANDOFF.md`）。開ける静的成果は次のとおり。

- オペレーター cockpit
- 字幕スタイル family palette proof
- 字幕 visual selector proof
- local output readback
