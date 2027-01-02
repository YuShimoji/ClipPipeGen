# Feature Registry

## Current slice registration

開発順は[第1段階の通常GUI計画](GUI_MVP_SCOPE.md)を参照。単位1（SH-03d・SH-02・SH-11上の採用版と出力・試写対象の照合）は2026-12-15に実装し通常GUIで確認（`episode_selection.json`、`adopt-episode-media`・`reselect-episode-version`・`render-selected-output`・`selection-status`）。次は単位2〜4。計画単位は機能の承認・完了を意味しない。以下の形式検証は独立して扱う。

| ID | Feature | State | Observable acceptance |
|---|---|---|---|
| **SH-10** | Private artifact transfer | done | `build-private-artifact-transfer` creates one immutable ignored ZIP and adjacent SHA-256 receipt from explicit `episodes/` payloads; the builder rereads every archived member before publishing the pair. `verify-private-artifact-transfer` binds receipt/manifest/payload identities, rejects unsafe or unmanifested paths and case collisions, and restores only missing files after full preflight. Exact existing files are reused and mismatches fail closed without overwrite. Transport does not grant rights, production, public, monetized, publishing, or upload acceptance and does not write to Drive. |
| **ED-13** | S2 evidence-linked comparison explainer | in_progress | `build-evidence-linked-comparison`、comparison IR/validator、two-panel renderer、private review packageを実装。exact artifact `clip-s2-subaru-evidence-linked-comparison-v1-002`は2 sources / 3 beats / 63.466667s / SHA `a959dc50...72d00f`。manifest/full decode/focused regressions/browser actual-frame QAはpass。exitはexact MP4へのhuman `accept / bounded repair / reject`。rights、production、public/monetized use、uploadはclosed。 |
| **ED-12** | S1 persona-led ordinary-stream digest | in_progress | `clip-s1-subaru-ohasuba-20260718-20260725-digest-v1-001`はhuman review pendingのpreserved predecessor。S2はsource/packageを変更せず、acceptanceを継承・再判定しない。 |
| **ED-11** | OUT-12 one-command real long-form video automation | done | Artifact `clip-out12-one-command-real-video-automation-v1-001`. `build-real-video` takes one acquired real source or episode material identity through provenance, content analysis, chronological Timeline IR, caption timing remap, H.264/AAC render, full validation, manifest, localhost review, and hash-verified resume. The actual `youtube:gUwJBRUIWow` run produced 11 cuts / 260.693767s / SHA `5d391ffd...a584`; all validation checks and mobile/desktop review QA passed. Rights, production subtitle/design/render acceptance, thumbnail, winner, public/publishing, and upload remain closed. |

Current evidence: `docs/output_layer/S2_EVIDENCE_LINKED_COMPARISON.md` and `clip-s2-subaru-evidence-linked-comparison-v1-002` in `artifacts/ARTIFACTS.md`.

## Campaign Horizon

| ID | Stage | State | Benchmark family and gate |
|---|---|---|---|
| ED-13（horizon 表。台帳行は上の現スライス表の ED-13） | evidence-linked comparison explainer | in_progress | すばるかエレンか / みこちかスバルか / みこちかGACKTかローランドか。current proofは二source一例、human verdict pending |
| ED-14 | synchronized multi-participant camera director | in_progress | 同一イベントの参加者ごとの視点アーカイブを音声で時刻同期し、場面ごとに視点を切り替える編集案と exact artifact を作る。受入: 本人の編集判定（record-decision kind=editorial）が exact MP4 に記録される。実装: `sync-multicam`（onset 強度の相互相関、複数窓の一致で aligned）と `build-multicam-director`（event 時刻の plan → 視点ラベル付き MP4、run_manifest の final_video と timeline_ir で ED-19 に接続）、合成素材の試験 pass。実素材（12/12）: ホロ7DTDハード DAY1 の 3 視点 × 600 秒で w2 が aligned（ボイスチャットの片道遅れで窓のずれが 2 群に分かれるため `--max-spread-seconds 0.30`）、試作 `clip-ed14-holo7dtd-day1-multicam-v1-001` を render。区間取得は HLS 優先に直した（INT-02j）。残り: 本人判定、話の流れで切替点を選ぶ版。自動判定（12/20、CPG-010/011）: `judge-output --multicam-artifact <フォルダ>` が多視点 artifact を判定し `judgment.json` に保存。基準: technical（受領記録成功・映像音声あり・尺が plan 合計±0.5 秒）、sync（plan が使う視点が sync.json で aligned か基準）、audio_continuity（plan の `audio` で同じ持ち主が続く最短 ≥60 秒か全編一人。本人所見 12/19「スバルの声がチャタリング」は 25〜30 秒ごとの持ち主替わりが原因）、length（60〜600 秒）。clip_alignment・speech_density は参照・文字起こしが無いので not_applicable。accept は fail なしで technical・sync・audio_continuity が測れていること。左上ラベルの重なりは測れないので人の確認に残す。根拠: 本人回答 2026-12-12、本人 12/20「採否は測れる基準で自動判定」 |
| ED-15 | event-centered reaction compiler | proposed | ホロライブラジコン企画 / カードショップシミュレーター高額カード反応 / ドラゴンボール名場面反応。source/rights availability未確認のstaged scenario |
| ED-16 | held-out genre variation proof | proposed | comparison / multi-camera / reactionからheld-outを選び過適合を検証。ED-13〜15のreview evidenceが必要 |

benchmark名は方向検証用で、source acquisition authority、rights、production/public useを示さない。

## 未統合ブランチの保留レーン

main に入っていない系統。各ブランチ内では別 ID（ED-12 / ED-13）を使っているが、main の ID と重なるため下の ID で管理する。再開時はブランチを main へ取り込み、ブランチ内の ID をこの ID へ付け替える。

| ID | Feature | State | 所在と再開条件 |
|---|---|---|---|
| ED-17 | OUT-14 Push Micro-Arc real stream / editorial presentation | hold | `origin/codex/out14-push-microarc-real-stream-v1` → `-editorial-v2` → `out14-editorial-presentation-v3`（2026-07-26〜27、各 1〜3 commit）。ブランチ内では ED-12。再開条件: 本人が P3 でこの形式を選ぶ |
| ED-18 | Wiki 添削 thematic long-form episode family / Project Cockpit | hold | `origin/codex/wiki-tensaku-longform-family-v1`（2026-08-31、34 commit）と派生の `cloud-development-20261011`（Codex Cloud 設定）、別系統の `wiki-generated-video-challenge-v1`。ブランチ内では ED-13。whole-candidate gate は reject 済み。再開条件: 本人が P3 でこの形式を選ぶ |

全機能を ID で管理する。登録されていない機能は追加しない。`proposed` はユーザー承認後に `approved` へ昇格してから実装する。

## ID 規則

| プレフィックス | レーン |
|---|---|
| CR-* | Compliance / Rights |
| MS-* | Material Sourcing |
| ED-* | Editing |
| TH-* | Thumbnail |
| PB-* | Publishing |
| INT-* | Integrations（外部 API・AI サービス境界） |
| SH-* | Shared infra（CLI runner・schema validator・config） |

NLMYTGen 側の FEATURE ID（A-* / B-* 等）とは独立。

## 状態

- `proposed` — 提案中。実装着手不可。
- `approved` — ユーザー承認済み。実装着手可。
- `in_progress` — 実装中。
- `done` — 実装＋acceptance 完了。
- `hold` — 一時停止。再開条件を明記する。
- `rejected` — 廃止。理由を残す。

## 未完了・承認済みの機能（根拠: 本人回答 2026-12-09）

### Compliance / Rights

| ID | 機能 | 状態 | 概要・受け入れ条件 |
|---|---|---|---|
| CR-02 | `record-rights-acceptance`（SH-11 の kind=rights_acceptance） | approved | upload 前の本人 rights acceptance receipt。rights manifest の content_sha256（binding current）・publish_draft・media・thumbnail の SHA-256 に束縛して `rights_acceptance_receipt.json` を書く。hash 不一致・既存 receipt の上書き・artifact 内書き込みは拒否。rights 値では拒否しない。依存: PB-01、SH-11。根拠: 本人回答 2026-12-09 |
| CR-03 | rights_manifest 入力補助（source_video 充填、talent / third_party_ip / disclosure の追加 CLI） | in_progress | 追加 CLI が schema を壊さず追記し、`validate-rights` が通る。source_video 充填は asset_fetch が yt-dlp metadata を receipt に残すこと（INT-02i 系）に依存。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `20a1775`）、残: 本人の OAuth 認可と実 upload |

### Editing 系

| ID | 機能 | 状態 | 概要・受け入れ条件 |
|---|---|---|---|
| ED-05b | text_measure bridge migration | proposed | NLMYTGen 側で `measure-text` standalone CLI が採用された段階で ClipPipeGen 側の `text_measure.py` を bridge に縮約する。詳細: `docs/proposals/0002` |
| ED-21 | 本番字幕スタイル profile v1 | in_progress | 追跡 JSON 1 件（family・期待 font sha256・サイズ/縁/影の比率・位置・最大行数・safe-area）を ASS writer が読む。テキスト正規化（絵文字・「、 」の空白）。libass readback で期待 family 以外なら render 失敗。絵文字は取り除く（本人決定、`adf410c`）。見た目確認は本人。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `b6ebf5d`）、残: 対象版の見た目確認と受け入れ記録。OUT-13 全 6 cut の技術品質の受け入れは [履歴](FEATURE_HISTORY.md)「2026-12-09 本番字幕と OUT-13」参照 |
| ED-22 | 一場面の編集案（作成・一括適用・判定） | approved | 文字起こしから発端・反応・返し・余韻の区間と除外理由を持つ編集案を作り、一つの選択版として適用し、`judge-output` の `edit_verdict` で測る。受入: 実素材3本で旧新の出力と判定が残り、作品固有の時刻・台詞をコードに持たない。設計: [GUI_MVP_SCOPE](GUI_MVP_SCOPE.md) の単位3b。根拠: 本人の計画承認 2026-12-23 |
| ED-23 | 複数配信を一つの話に編む描画（`render-story`） | in_progress | 計画JSONから、話題札・出典日・話者色の字幕・強調字幕・説明カード・寄りを入れて複数配信の区間を1本にする。生成AIの映像と音声は使わない。受入: 10分級の1本を描画し、本人がその抜粋（2分以内）とコマ一覧で見た目を採用する（INVARIANTS「本人へ動画の全編を渡さない」）。根拠: 本人の依頼 2027-01-02（収益化に向く形式の調査と制作の証明）。実装: `src/integrations/render/story_compile.py`、試作は CPG-048、12分47秒の一本は CPG-049。説明カードの音は `card_sound`（ffmpeg で生成するチャイム）。残: GUI 接続、判定 `judge-output` への接続 |

### Thumbnail

| ID | 機能 | 状態 | 概要・受け入れ条件 |
|---|---|---|---|
| TH-02 | `finalize-thumbnail`（サムネ画像の整形と検査） | in_progress | 1280x720 / 16:9 / 2MB 未満 / PNG・JPEG・GIF を検査し ffmpeg で整形、readback を残す。実装済み、試験 pass、実 ffmpeg で 1080p→720p 確認。CPG-034（c8c0131）で実YMM4の人物・文字3枠を照合、書き出しから整形まで確認（JPEG 1280×720、25,370 B）。見た目の採否は未決。 |

### Publishing 系

| ID | 機能 | 状態 | 概要・受け入れ条件 |
|---|---|---|---|
| PB-01 | publish_draft schema v1 と `build-publish-draft` / `validate-publish-draft` | in_progress | title/description/tags/category/privacy（v1 は private・unlisted のみ）/madeForKids・syntheticMedia の明示 bool、media・thumbnail・rights manifest の hash。上限（title 100・description 5000・tags 500、`<>` 不可、thumbnail 50 MiB・jpeg/png）を検証。required_disclosures を概要欄へ入れ入ったかを readback。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `20a1775`）、残: 本人の OAuth 認可と実 upload |
| PB-02 | `upload-youtube`（resumable、private/unlisted） | in_progress | `--dry-run` で preflight JSON（ファイル・サイズ・hash・privacy・quota・rights readback）。CR-02 receipt と hash が一致しなければ拒否、public を拒否、5xx・切断は `Content-Range` 照会から再開。fake transport で試験。依存: PB-01・CR-02・INT-01。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `20a1775`）、残: 本人の OAuth 認可と実 upload |
| PB-03 | thumbnails.set | in_progress | insert 後に設定し結果を receipt へ。失敗は upload 成功を消さず別欄に残す。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `20a1775`）、残: 本人の OAuth 認可と実 upload |
| PB-04 | `upload_receipt.json` | in_progress | video id・返却 status・入力 hash・quota 消費・開始終了時刻・thumbnail 結果・取り消し手順（Studio での削除）。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `20a1775`）、残: 本人の OAuth 認可と実 upload |

### Integrations

| ID | 機能 | 状態 | 概要・受け入れ条件 |
|---|---|---|---|
| INT-01 | YouTube OAuth（desktop loopback＋PKCE）`youtube-auth` | in_progress | 認可 URL 生成・state 検証・code 交換・refresh・token の repo 外保存・`--status`（期限、Testing 7 日の警告）。fake で試験、実認可は本人。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `20a1775`）、残: 本人の OAuth 認可と実 upload |
| INT-02i | `fetch-source-subtitles`（yt-dlp の更新を含む） | done | yt-dlp -J で手動/自動字幕を判定し json3 を `materials/<id>/` へ取得、receipt・sidecar・ledger kind=subtitle_track。`import-subtitle-track` が台帳から caption_kind を読む。JP pilot（手動）と配信アーカイブ（自動）で取得→取込→validate OK→字幕案>0・重なり 0。yt-dlp 2026.03.17 は長尺アーカイブで 403 のため更新を含む。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `d87d86d`）。実測（12/09、yt-dlp 2026.12.06）: 長尺アーカイブの 403 解消、1h45m 音声全編 30 秒・1080p60 映像 2 分区間 83 秒 |
| INT-04 | bg_removal API 呼び出し | done | INT-03 の能動版。provider / 入出力 / receipt を integration として実装。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `4fa6a1a`・`2dce9db`）。実測（12/09、rembg 2.0.90＋isnet-anime）: 1080p フレーム 77 秒 |
| INT-05 | whisper.cpp STT adapter | in_progress | Vosk 以外の STT engine 接続。`src/integrations/stt/` に adapter。根拠: 本人回答 2026-12-09。実装済み（commit `7373402`・`2dce9db`・`0bf53e1`）。実測（12/09、b5907＋large-v3-turbo-q5_0＋Silero VAD）: JP pilot の CER 0.483（Vosk 0.762、目標 0.25 未達。正解の手動字幕が逐語でないため測り方を本人判断）、長尺 52 分で 1453 segment。残: CER の測り方の決定、render 系 REAL_TRANSCRIPT_SOURCES への追加（subtitle-render） |
| INT-06 | 条件からの配信検索 | approved | 出演者＋期間または話題から元配信の候補を探し、一致理由・検索範囲・該当なし・失敗を分けて返す。メタデータだけを取り、動画は取得しない。受入: GUI から候補を選んで取得へ進める。根拠: 本人の計画承認 2026-12-23（[GUI_MVP_SCOPE](GUI_MVP_SCOPE.md) の単位2の不足分） |

### Output / Render

| ID | 機能 | 状態 | 概要・受け入れ条件 |
|---|---|---|---|
| OUT-15 | production render profile と `production_render_receipt.json` | in_progress | 受け入れ済み timeline IR＋字幕 cue → H.264 High・AAC-LC 48k・bt709・faststart。YouTube 推奨照合、receipt に mp4 sha256・style profile hash・font sha・ffprobe 要約。PB-01/02 が消費する。依存: ED-21。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `5985a0e`）、残: 本人の見た目確認と受け入れ記録 |
| OUT-16 | `record-production-render-acceptance`（SH-11 の kind=production_render） | in_progress | exact mp4 sha256 と style profile hash に本人 verdict を束縛して receipt 化。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `77a135b`）、残: 本人の見た目確認と受け入れ記録 |

### Shared infra

| ID | 機能 | 状態 | 概要・受け入れ条件 |
|---|---|---|---|
| SH-03d | GUI 工程導線 | in_progress | Episode タブの stage 行に Run（確認 dialog→実行→結果→status 更新）、逐次出力と中止。samples から source→subtitles→render まで GUI だけで進む。根拠: 本人回答 2026-12-09。実装済み（main da6ea64、commit `14e0a58`）、残: GUI の実運用確認 |
| SH-13 | selector と overlay の縮減 | done | 到達しない段階文書生成器（約 13,300 行）の削除。先に `select_subtitle_preset`・`_write_ass` の golden 試験を追加。根拠: 本人回答 2026-12-09。一部実装（main da6ea64、commit `9be8bff`）: 到達しない段階生成器を削除し golden で固定。overlay の旧 profile 分岐（ed10p/r/y/z）も golden で固定してから削除（main b3ec109、commit `30b7e8d`・`0e0ffd3`）。成果物の存在判定が cwd に依存していた不具合も修正（`5283e08`） |
| SH-09 | Docs Wiki Dashboard v1.5 | removed | docs_dashboard 機能を撤去した（本人判断「外して整理する」、2026-11-10）。 |

## 未実装 / 必要時に再起票

| ID | 機能 | 状態 | 理由 |
|---|---|---|---|
| OUT-02 | 音声合成（TTS） | proposed | 未実装。必要になったら provider integration として設計 |
| OUT-03 | visibility 更新（public 化含む） | proposed | 完成条件外（完成は private upload まで、本人回答 2026-12-09）。YouTube integration の一部として設計 |
| OUT-04 | 完全自動サムネ合成 | proposed | 未実装。必要になったら thumbnail renderer として設計 |
| OUT-05 | `.ymmp` ゼロ生成 | proposed | 未実装。必要になったら YMM4 schema readback を伴う generator として設計 |
| OUT-06 | NLMYTGen 側ファイル編集 | rejected | cross-project 指示なしには編集しない。再利用は CLI subprocess 経由 |

注: CLI help の `OUT-02`〜`OUT-13`（gap report・selected-cut proof・editorial builder 群など）は上表の OUT-02〜06 とは別の呼び名で、台帳行は履歴文書の該当行に残る。ID の付け替え整理は未実施。

## 完了済み索引

詳細（概要・受け入れ・根拠）は [FEATURE_HISTORY.md](FEATURE_HISTORY.md)。ID と題名だけを残す。

## Slice 1 スコープ（最初の実証）

| ID | 機能 |
|---|---|
| CR-01 | rights_manifest schema v1 と validator |
| MS-01 | material_ledger schema v1 と CRUD CLI |
| MS-02 | material_sidecar schema v1 と validator |
| MS-03 | 透過PNG 受け入れフロー |
| TH-01 | YMM4 サムネ slot patch（NLMYTGen CLI bridge） |
| SH-01 | CLI runner と config（NLMYTGen path 設定含む） |

### Walkthrough / docs

| ID | 機能 |
|---|---|
| TH-W01 | Slice 1 walkthrough 補助 |
| HoloEN-01 | Phase 0.5 publish-quality diagnostic pilot |
| JP-STT-01 | Japanese STT via vosk-model-ja |
| JP-Pilot-01 | Japanese public VOD diagnostic pilot |
| JP-Pilot-01R | ED-09 corrected rerun on JP public VOD |
| JP-Pilot-01R2 | review coverage + selected cut narrowing on JP public VOD |
| JP-Pilot-01R3 | official subtitle track import rerun on JP public VOD |
| ED-07c | `--language` ↔ `--model` 一貫性 validation |

### Editing 系

| ID | 機能 |
|---|---|
| ED-01 | edit_pack schema v1 |
| ED-02a | 手動/インポート cut candidate 追加 CLI |
| ED-02 | カット候補抽出（音声・字幕ベース） |
| ED-03 | 文脈チェック |
| ED-04 | 字幕案生成 |
| ED-05 | 字幕表示幅計測（EAW、stdlib のみ） |
| ED-06 | 外部 NLE 用 minimal export |
| ED-07 | transcript schema v1 + transcribe-audio CLI |
| ED-07b | real STT transcript path |
| ED-08 | real STT subtitle draft linkage |
| ED-09 | transcript review / correction workflow |
| ED-10 | official subtitle track import / transcript alignment |
| ED-10a | R3 cut review packet / evidence summary |
| ED-10b | R3 chapter revision board / patch template |
| ED-10c | R3 cut decision packet |
| ED-10d | R3 cut_002/cut_003 proxy decision handoff |
| ED-10e | R3 cut boundary recommendation apply receipt |
| ED-10f | Representative Subtitle Design Review v1 |
| ED-10g | Subtitle Typography Decoration Comparison v0 |
| ED-10i | Kirinuki Gothic Weight Balance Comparison v0 |
| ED-10j | Kirinuki Subtitle Font Research & Candidate Audit v0 |
| ED-10k | BIZ UDGothic Overlay Proof v0 |
| ED-10l | Known Kirinuki Font Pack Audit v0 |
| ED-10m | Real Font Source/License Install Route v0 |
| ED-10n | Per-user Font Readback and Keifont Real Proof v0 |
| ED-10o | Multi-font Comparison and Focused Review Surface v0 |
| ED-10p | Keifont Lead Representative Proof and Review Surface Standard v0 |
| ED-10q | Current Proof Focused Review Regression Fix v0 |
| ED-10r | Keifont Dense/Stress Proof v0 |
| ED-10t | Regenerated Keifont Dense/Stress Proof v0 |
| ED-10u | Dense/Stress Multiline Evidence Fix v0 |
| ED-10v | Dense/Stress Pass and Linebreak Policy v0 |
| ED-10w | Subtitle Presentation Review Pack v0 |
| ED-10y | Candidate 2 Carry-Forward and Layout Fix v0 |
| ED-10z | Tiny Render-Path-Nearer Probe v0 |
| ED-10aa | Subtitle Style Intent Registry and Review Layout Debt v0 |
| ED-10ab | Subtitle Preset Selector v0 |
| ED-10ac | Visual Selector Proof v0 |
| ED-10ad | Style Family / Palette Axis Proof v0 |
| ED-10ae | Render Path Selector Contract Probe v0 |
| ED-10af | L2 Render Path Selector Probe v0 |
| ED-10ag | Lineage and Observation Surface v0 |
| ED-10ah | Production Limitation-Lift Entry v0 |
| ED-10ah2 | Render Readiness Separation Readback v0 |
| ED-10ai | Final Render-Path Readiness Packet v0 |
| ED-10aj | Final Render-Path Stage 1 v0 |
| ED-10ak | Final Render-Path Stage 2 Replayability v0 |
| ED-10al | Final Render-Path Stage 3 Diagnostic Rehearsal v0 |
| ED-10am | Production Limitation-Lift Stage 1 v0 |
| ED-10an | Production Limitation-Lift Stage 2 Decision Packet v0 |
| ED-10ao | Production Limitation-Lift Stage 3 Owner-Review Prep v0 |
| ED-10ap | Production Limitation Lift Stage 4 User Decision Card v0 |
| ED-10aq | Production Limitation Lift Stage 5 User Decision Ready v0 |
| ED-10ar | Internal Review Video Candidate Package v0 |
| ED-10as | Internal Review Access Sheet Fullpath v0 |
| ED-10at | Internal Review Observation Readback v0 |
| ED-10au | Representative Micro-Scene Internal Review Specimen v0 |
| ED-10av | Micro-Scene Observation Frame Readback v0 |
| ED-10aw | Grill-me Adoption Readback and Review-Frame Clarification Plan v0 |
| ED-10ax | Review-Frame Clarification Surface v0 |
| ED-10ay | Thank ED-10au Local Access Recovery Readback v0 |
| ED-10az | Observation Readback and V2 Route Decision v0 |
| ED-10ba | Representative Micro-Scene V2 Cut Window / Review Purpose Alignment v0 |
| ED-10bb | Thank ED-10ba V2 Local Access Recovery Readback v1 |
| ED-10bc | Thank V2 Open Command Repair Readback v0 |

### Integrations

| ID | 機能 |
|---|---|
| INT-02 | asset_fetch（source audio / video 取得） |
| INT-02a | source audio material contract + fake fetch |
| INT-02b | asset_fetch boundary spec only |
| INT-02c | local-media-audio normalize |
| INT-02d | yt-dlp-audio boundary spec only |
| INT-02e | yt-dlp-audio source audio URL fetch |
| INT-02f | local source video acquisition |
| INT-02g | yt-dlp-video boundary spec only |
| INT-02h | yt-dlp-video source video URL fetch |
| OUT-01 | tiny render proof |
| OUT-01a | render preflight / fallback readback |
| OUT-01b | longer local video render smoke |
| OUT-01c | subtitle burn-in diagnostic |
| OUT-01d | subtitle timing / font-filter preflight |
| OUT-01e | real STT subtitle diagnostic render smoke |
| OUT-01f | cut-scoped subtitle-overlay visual proof |

### Shared infra

| ID | 機能 |
|---|---|
| SH-02L | episode status adapter（GUI MVP 用） |
| SH-03 | GUI MVP Phase 1（read-only operator console） |
| SH-03b | GUI Phase 2（action 導線） |
| SH-03c | GUI Editing tab（ED-01 / ED-02a 範囲のみ） |
| SH-04 | NLMYTGen GUI への逆提案運用 |
| SH-05 | local-preview-pack orchestrator |
| SH-05b | local-preview-pack report QA / polish |
| SH-05b+ | local-preview-pack visual evidence hardening |
| SH-05c | GUI read-only preview pack ingest |
| SH-05d | source-audio preview bridge |
| SH-06 | Non-Repo Artifact Handoff |
| SH-07 | Operator Review UX contract |
| SH-08 | Human Preview Session Bundle |

### Editing 系

| ID | 機能 |
|---|---|
| ED-10h | Subtitle Font Candidate Sweep v0 |

### 第 2 周（2026-12-09、main da6ea64）

| ID | 機能 |
|---|---|
| MS-01b | `list-materials` / `remove-material` |
| ED-09b | transcript 修正シート（TSV 書出し→編集→patch 化） |
| ED-19 | `record-editorial-decision`（SH-11 の kind=editorial） |
| ED-20 | `build-cut-selection-packet`（長時間配信の候補一覧） |
| INT-02j | 区間取得（`--download-sections`） |
| INT-03 | bg_removal 受領フロー |
| EWS-06 | 取得準備→実取得の接続 `run-source-fetch --workspace` |
| SH-02 | episode_pack 統合 manifest（`build-episode-pack` / `validate-episode-pack`） |
| SH-07b | review surface の汎用化 |
| SH-11 | 人間判定の共通 recorder（`record-decision` / `verify-decision`） |
| SH-12 | render 共通 core |

## 状態遷移ログ

2026-12-09 より前のログは [FEATURE_HISTORY.md](FEATURE_HISTORY.md)。

- 2026-12-09: 完了（`done`）108 行と状態遷移ログを FEATURE_HISTORY.md へ移動。根拠: 計画正本の上限 80KB 超過（135KB）の解消
- 2026-12-09: `ED-10h` を `approved` → `done`。`ED-10ah` の同 ID 2 行を `ED-10ah` / `ED-10ah2` に分離。ED-13 は現スライス表と horizon 表の別表であり重複ではないため、horizon 側に注記のみ
- 2026-12-09: 本人が proposed を承認（本人回答 2026-12-09）。`approved`: CR-02・CR-03・MS-01b・ED-09b・ED-19・ED-20・ED-21・PB-01〜04・INT-01・INT-02i・INT-02j・INT-03・INT-04・INT-05・EWS-06・OUT-15・OUT-16・SH-02・SH-03d・SH-07b・SH-11・SH-12・SH-13。`in_progress`: TH-02。`proposed` のまま: OUT-03（完成条件外）・OUT-04・OUT-05・ED-14〜16・ED-05b
- 2026-12-09: 第 2 周の実装が main da6ea64 に入った。`done`: SH-11・SH-02・SH-07b・ED-19・ED-20・EWS-06・INT-03・INT-02j・MS-01b・ED-09b・SH-12。`in_progress`（本人の実運用確認が残る）: PB-01〜04・INT-01・CR-03・INT-02i・INT-05・INT-04・ED-21・OUT-15・OUT-16・SH-03d・TH-02。`in_progress`（実装一部）: SH-13（overlay 旧 profile 分岐が残る）
- 2026-12-12: `ED-14` を `proposed` → `approved`。根拠: 本人回答 2026-12-12（D5=制作形式の検証、チャットで「承認して着手」）
- 2026-12-23: `ED-22`・`INT-06` を `approved` で起票。根拠: 本人の計画承認 2026-12-23（最終目標から逆算した工程。カードは `board/cards/`）
