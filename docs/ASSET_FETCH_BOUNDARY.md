# Asset Fetch Boundary — INT-02b / INT-02c / INT-02d / INT-02e / INT-02f / INT-02g / INT-02h / INT-02i

INT-02b は **spec only**。実 downloader は実装しない。目的は、yt-dlp / FFmpeg を `asset_fetch` integration の内側に閉じ込め、Editing core / STT / GUI に漏らさないこと。OUT-01 以降の diagnostic render は `src/integrations/render/` に分離し、asset_fetch には入れない。

INT-02c はこの境界に従い、実 yt-dlp / network fetch へ進まず、既存ローカル media file を FFmpeg で `source.wav` に正規化する最小実装だけを追加する。

INT-02d は **spec only**。`yt-dlp-audio` の URL fetch contract を仕様化するが、yt-dlp 実行、network fetch、CLI mode 追加は行わない。詳細は [YTDLP_AUDIO_SPEC.md](YTDLP_AUDIO_SPEC.md) を正本とする。

INT-02e は INT-02d の contract に従い、`fetch-source-audio --mode yt-dlp-audio` を source audio URL fetch のみに限定して実装済み。technical smoke URL で actual run を行い、receipt / sidecar / ledger / WAV readback を確認した。

INT-02f は `fetch-source-video --mode local-media-video` を追加し、既存ローカル video file を episode material directory にコピー登録し、FFprobe metadata / sidecar / receipt / ledger entry を readback する。URL video fetch、render、encode、cut、concat、subtitle burn-in は含めない。

INT-02g は **spec only**。`yt-dlp-video` の URL source video fetch contract を仕様化するが、yt-dlp 実行、network fetch、CLI mode 追加は行わない。詳細は [YTDLP_VIDEO_SPEC.md](YTDLP_VIDEO_SPEC.md) を正本とする。

INT-02h は INT-02g の contract に従い、`fetch-source-video --mode yt-dlp-video` を source video URL fetch のみに限定して実装済み。yt-dlp は `src/integrations/asset_fetch/yt_dlp_video.py` 内で URL から `source_video.<ext>` を取得し、許容 container（mp4 / mkv / webm）外は failure cleanup する。FFprobe は metadata readback のみ。FFmpeg normalize は使わず、yt-dlp 出力をそのまま source_video として保存する。default format selector は `bv*[ext=mp4][vcodec^=avc1]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b`（映像と音声の別 stream を yt-dlp が `--merge-output-format mp4/mkv` で stream copy 結合する。2026-12-09 に YouTube が単一ファイル形式へ HTTP 403 を返すことを確認し、旧 default `best[ext=mp4]/best[ext=mkv]/best[ext=webm]/best` から変更）、CLI `--format-selector` で operator が上書き可。archive.org `BigBuckBunny_124` で actual operator URL smoke 完了済み。

INT-02i（2026-12-09）は `fetch-source-subtitles` を追加し、URL の字幕トラック 1 本だけを JSON3 で取得して素材登録する。実装は `src/integrations/asset_fetch/yt_dlp_subtitles.py`。手順は (1) `yt-dlp --no-playlist --skip-download -J` で `subtitles`（手動）と `automatic_captions`（自動・ASR）を一覧し、(2) `--prefer manual|auto|manual-only|auto-only`（既定 manual）と `--lang`（既定 ja）で 1 本選び（手動は `ja` → `ja-*`、自動は `ja-orig` → `ja`。`live_chat` は除外）、(3) `--skip-download --write-subs|--write-auto-subs --sub-langs ^<key>$ --sub-format json3` で取得する。映像・音声はダウンロードしない（receipt の `media_downloaded=false`）。出力は `materials/<id>/source_subtitles.<key>.json3`・`sidecar.json`（`subtitle_track` readback）・`fetch_receipt.json`（一覧・選択・コマンド要約・rollback）で、台帳には `kind="subtitle_track"`・`subkind="youtube_json3_<manual|auto>"`・`intended_uses=["transcript_source"]` で登録する。自動トラックには ASR である旨の warning を付ける。取込は `import-subtitle-track --subtitle-material-id <id>` が台帳の `caption_kind` を使う。2026-12-09 に公式切り抜き（手動 ja、105 events）と 1h45m 配信アーカイブ（自動 ja-orig、4210 events → 2014 segments、重なり 0）で実取得と取込を確認済み。

OUT-01 はこの asset_fetch 境界の外側で `render-tiny-proof` を追加し、取得済み source_video / source_audio / edit_pack selected cut から diagnostic rendered artifact を作る。OUT-01c では `edit_pack.subtitles[]` 由来の diagnostic subtitle overlay、OUT-01d では subtitle timing / filter failure detail readback も同じ render integration に閉じ込める。これは asset acquisition ではなく output proof であり、source-video URL fetch、GUI action、production render acceptance、subtitle design acceptance には進まない。

SH-05 local-preview-pack は INT-02 の実 downloader ではない。既存 `fetch-source-audio --mode local-media-audio` の出力、または SH-05d の既存 source audio material readback を downstream artifact に接続し、`preview_manifest.json` / read-only `preview_report.html` を生成する review surface である。SH-05c GUI ingest は生成済み preview pack を読むだけで、GUI から build / fetch / render / upload を起動しない。SH-05 は rendered video preview、network fetch、GUI fetch button、cut / concat、subtitle burn-in、render / encode を実装しない。詳細は [PREVIEW_PACK.md](PREVIEW_PACK.md) を正本とする。

## 状態

| ID | 状態 | 成果 |
|---|---|---|
| INT-02 | proposed | 親機能。source audio / video 取得全体 |
| INT-02a | done | `fetch-source-audio --mode fake` による source audio 契約、sidecar、receipt、ledger 接続 |
| INT-02b | done | 実 downloader 前の責務境界と readback contract |
| INT-02c | done | `fetch-source-audio --mode local-media-audio`。ローカル media file を FFmpeg で `source.wav` に正規化 |
| INT-02d | done | `yt-dlp-audio` boundary spec only。URL fetch / network / yt-dlp / FFmpeg / receipt / rights / human / GUI / STT の責務を分離 |
| INT-02e | done | `fetch-source-audio --mode yt-dlp-audio`。source audio URL fetch のみに限定して実装済み。technical smoke URL で receipt / sidecar / ledger / WAV readback を確認 |
| INT-02f | done | `fetch-source-video --mode local-media-video`。local source video をコピー登録し、FFprobe metadata / receipt / sidecar / ledger readback を確認 |
| INT-02g | done | `yt-dlp-video` boundary spec only。URL fetch / network / yt-dlp / FFprobe metadata readback / receipt / rights / human / GUI / render / STT の責務を分離。詳細は [YTDLP_VIDEO_SPEC.md](YTDLP_VIDEO_SPEC.md) |
| INT-02h | done | `fetch-source-video --mode yt-dlp-video`。source video URL fetch のみに限定して実装済み。許容 container は mp4 / mkv / webm、default format selector は `bv*[ext=mp4][vcodec^=avc1]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b`（別 stream を stream copy 結合）、URL scrub と partial download cleanup を持つ。`source_video.<ext>` / sidecar / receipt / ledger entry を生成し、rights snapshot は `hard_gate=false` / `production_acceptance=false`。archive.org `BigBuckBunny_124` で actual operator URL smoke 完了済み |
| EWS-06 | done | `run-source-fetch --workspace`。EWS-04 の準備計画と判断記録が ok のときだけ上記 3 つの取得 CLI を順に呼び、`materials/source/source_fetch_receipt.json` に試行を追記する。取得処理そのものは各 CLI（この境界の内側）に残す。詳細は [content_planning/README.md](content_planning/README.md) |
| INT-03 | done | `extract-source-frame`（FFmpeg で source_video から PNG 1 枚。encode/render ではない）と `receive-bg-removed-image`（背景を抜いた PNG を派生素材として受領）。詳細は [SCHEMAS/v1/material_ledger.md](SCHEMAS/v1/material_ledger.md) の「派生素材」 |
| INT-04 | done（実モデル未導入） | `remove-background`。rembg を `src/integrations/bg_removal/` の subprocess として isnet-anime で実行。rembg 本体とモデルの導入は承認待ち |
| INT-02j | done | `fetch-source-video` / `fetch-source-audio` / `run-source-fetch` の `--section START-END`（秒・MM:SS・HH:MM:SS）。yt-dlp `--download-sections *START-END` で区間だけ取得し、receipt の `input.download_section` に残す。音声は WAV へ再エンコードするので `--force-keyframes-at-cuts` で正確に切る（archive.org で 10〜25 秒指定 → 15.024 秒）。映像は stream copy のまま（同条件で 15.008 秒、2.5MB。開始が直前のキーフレームにずれ得る旨を warning）。同日、既定 selector に `b[ext=mp4]` を足し、別 stream の無いサイトで `.avi` を選んで失敗する問題を直した |
| INT-02i | done | `fetch-source-subtitles`。字幕トラック 1 本（手動または自動字幕）を JSON3 で取得し `subtitle_track` 素材として登録。映像・音声は取得しない |

## Tool 責務

| Tool / 層 | やる | やらない |
|---|---|---|
| yt-dlp | URL から元 media を取得する。取得元 URL、provider、format、生成された intermediate file を readback する | audio normalize、STT、cut、concat、subtitle burn-in、render、creative 判断 |
| FFmpeg（asset_fetch） | source audio を `source.wav` に正規化する。標準は PCM WAV / mono / 16kHz / 16-bit | URL 取得、STT、cut 候補抽出、文脈チェック、字幕焼き込み、動画 render / encode |
| FFprobe | local source video の metadata を読む。duration / codec / resolution / fps / stream count を receipt に残す | video を変換する、render / encode する、creative 判断 |
| `src/integrations/asset_fetch/` | yt-dlp / FFmpeg / FFprobe の実行 adapter、preflight、receipt 材料の収集 | pipeline 本体ロジック、Editing 判断、Publishing 判断 |
| `src/cli/fetch_source_audio.py` | asset_fetch adapter を呼び、`source.wav` / `sidecar.json` / `fetch_receipt.json` / `material_ledger` を接続する | STT を呼ぶ、cut/render を呼ぶ、URL mode と local file mode を混ぜる |
| `src/cli/fetch_source_video.py` | asset_fetch adapter を呼び、`source_video.<ext>` / `sidecar.json` / `fetch_receipt.json` / `material_ledger` を接続する | render / encode を呼ぶ、cut/render を呼ぶ、source audio 取得と混ぜる |
| `build-local-preview-pack` | 既存 `local-media-audio` または existing source audio material / transcript / cut / context / subtitle contract を順に接続し、manifest/report を生成する | yt-dlp / FFmpeg を直接呼ぶ、network fetch、fetch-source-video、render / encode、GUI fetch button |
| `transcribe-audio` | 既存ローカル音声ファイルを `transcript.json` にする | URL / VOD 取得、yt-dlp / FFmpeg 呼び出し |
| Editing core | transcript から cut / context / subtitle artifact を作る | downloader、FFmpeg、render、encode |
| GUI | 実装済み safe action と既存 preview pack の readback を表示する | fetch button を追加する、GUI から `build-local-preview-pack` / render / upload を起動する |

## 出力 Contract

`fetch-source-audio` / `fetch-source-video` の各 mode は、同じ material directory 形を守る。

| 出力 | 必須 | 内容 |
|---|---|---|
| `materials/<material_id>/source.wav` | yes | normalized source audio。PCM WAV / mono / 16kHz / 16-bit |
| `materials/<material_id>/source_video.<ext>` | source video mode | copied source video。container / codec は FFprobe metadata として readback |
| `materials/<material_id>/sidecar.json` | yes | 出所、retrieval method、license / restrictions readback。権利判断の正本ではない |
| `materials/<material_id>/fetch_receipt.json` | yes | 実行 command、tool versions、provider、input、hash、warnings、stderr digest、rollback |
| `material_ledger.json` entry | yes | audio は `kind="source_audio"` / `intended_uses=["editing_audio"]`。video は `kind="source_video"` / `intended_uses=["editing_video"]` |
| intermediate media file | optional | 残す場合は receipt と rollback に必ず記録する。INT-02c は intermediate を生成しない |

## Mode Contract

mode 名は、実装 commit で `FEATURE_REGISTRY` に登録してから CLI choices に追加する。

| mode 候補 | 状態 | 責務 |
|---|---|---|
| `fake` | implemented | network / yt-dlp / FFmpeg を呼ばず、1秒 silent WAV を作る |
| `local-media-audio` | implemented in INT-02c | 既存ローカル media file を FFmpeg で `source.wav` に正規化する。URL / VOD / network fetch はしない |
| `yt-dlp-audio` | implemented and smoked in INT-02e | URL から元 media を一時取得し、FFmpeg で `source.wav` に正規化する。取得と正規化以外はしない。downloaded intermediate は保持しない |
| `local-media-video` | implemented in INT-02f | 既存ローカル video file を `source_video.<ext>` としてコピー登録し、FFprobe metadata を readback する。URL / VOD / network fetch はしない |
| `yt-dlp-video` | implemented in INT-02h | URL から source video を取得する。INT-02g で境界 contract を固定し、INT-02h で `fetch-source-video --mode yt-dlp-video` を許容 container（mp4 / mkv / webm）/ URL scrub / chosen format readback / FFprobe metadata 付きで実装済み。archive.org `BigBuckBunny_124` で actual operator URL smoke 完了済み |

実 mode は次を満たす。

1. `--dry-run` は subprocess / network を呼ばず、command plan / paths / expected outputs / conflicts を JSON で返す。
2. 実行後に `fetch_receipt.json` が required readback を持つ。
3. `material_ledger` refresh は同じ `material_id` に限定し、別 ID を削除しない。
4. rights status は receipt / ledger に snapshot するだけで hard gate にしない。
5. failure 時に partial outputs と rollback 対象が operator に見える。

## INT-02c 固定判断

| 項目 | INT-02c の判断 |
|---|---|
| FFmpeg path discovery | `--ffmpeg-path` → `CLIPPIPE_FFMPEG` → PATH の順。dry-run は発見だけ行い、subprocess は呼ばない |
| version 取得失敗 | 実行は失敗。`source.wav` / sidecar / receipt / ledger は作らない |
| duration readback | ffprobe は使わない。input duration は unknown warning、output WAV duration は Python `wave` で読む |
| `stderr_digest` | scrubbed stderr の SHA-256、tail、tail length、truncated flag。全文 stderr は保存しない |
| partial failure | FFmpeg normalize 失敗時は partial `source.wav` を削除する。sidecar / receipt / ledger は書かない |

## Readback Contract

receipt は INT-02a fields に加えて、以下を記録する。

| フィールド | 内容 |
|---|---|
| `provider` | `asset_fetch_fake` / `local-media` / future `yt-dlp` 等 |
| `tools[].name` | `ffmpeg` / `yt-dlp` / `ffprobe` |
| `tools[].version` | 実行時に取得した version。version check 失敗時は INT-02c では失敗扱い |
| `commands[].summary` | secret を含まない command 概要 |
| `commands[].exit_code` | tool process の終了 code |
| `input.source_url` | URL 取得 mode の scrub 済み入力 URL readback。query / fragment / userinfo は残さない。INT-02c では `null` |
| `input.local_path` | local media mode の入力 file |
| `outputs[].path` | 生成 file |
| `outputs[].sha256` | 生成 file hash |
| `outputs[].byte_size` | 生成 file size |
| `outputs[].duration_seconds` | 取得できる場合の media/audio duration |
| `warnings[]` | fallback、duration unknown、metadata 欠落など |
| `stderr_digest` | stderr 全文ではない digest / tail。秘密情報は scrub する |
| `rollback.files[]` | generated file / sidecar / receipt |
| `rollback.ledger_material_id` | rollback 時に消す ledger entry の ID |

## Hard Boundaries

| 禁止 | 理由 |
|---|---|
| `transcribe-audio` に URL / VOD fetch を足す | STT と素材取得を混ぜると再実行、権利 readback、失敗復旧が壊れる |
| `generate-cuts` / `check-cut-context` / `generate-subtitles` から FFmpeg を呼ぶ | Editing は transcript / edit_pack の変換層であり、media tool 実行層ではない |
| `asset_fetch` に cut / concat / subtitle burn-in / render / encode / NLE export を入れる | ED-06 / OUT-01 の責務を侵食する |
| GUI に fetch button を先に追加する | preflight / receipt / rollback が operator-visible になる前に実行面を広げない |
| rights status を hard gate にする | rights は readback。取得可否の自動判断へ過剰遷移しない |
| creative acceptance / preview 判定を receipt に入れる | receipt は実行証跡。品質判断や採否は別 artifact / operator review |

## INT-02c 実装後に残る未決事項

| 項目 | 残り |
|---|---|
| yt-dlp discovery | `--yt-dlp-path` → `CLIPPIPE_YTDLP` → PATH の順。INT-02e smoke では user-local `yt-dlp` `2026.03.17` を PATH から発見 |
| URL fetch mode | `fetch-source-audio --mode yt-dlp-audio` として実装済み。technical smoke URL で actual fetch → normalize → receipt / sidecar / ledger write を確認 |
| source video | `fetch-source-video --mode local-media-video` と `--mode yt-dlp-video` は実装済み。INT-02g で境界 spec、INT-02h で actual fetch（許容 container、URL scrub、chosen format、FFprobe metadata、rollback）を実装済み。archive.org `BigBuckBunny_124` で actual operator URL smoke 完了済み |
| real dependency acceptance | local-media-audio は実 FFmpeg smoke passed。yt-dlp-audio は user-local `yt-dlp` `2026.03.17` + 実 FFmpeg `ffmpeg version 8.0.1-full_build-www.gyan.dev` で technical smoke URL を `source.wav` に正規化し、Python `wave` readback、receipt、ledger audit、ignored artifact status を確認。CI は fake runner / monkeypatch に限定 |
| GUI | fetch button は未実装。SH-05c/SH-05d では既存 preview pack / existing source audio provenance の read-only ingest だけ実装済み。追加する場合は preflight / confirmation / receipt readback の GUI contract が必要 |
| local preview pack | SH-05 / SH-05c / SH-05d 実装済み。local media 1本、または取得済み source audio material から `preview_manifest.json` / read-only `preview_report.html` まで接続し、GUI から既存 pack を read-only 表示できる。これは artifact preview であり rendered video preview ではない |

## INT-02d yt-dlp-audio spec only

| 領域 | 固定境界 |
|---|---|
| URL fetch | future `yt-dlp-audio` の入力としてだけ扱う。`transcribe-audio` / Editing CLI / GUI には URL を渡さない |
| network access | actual 実装時の `src/integrations/asset_fetch/` adapter だけが行う。dry-run は network を呼ばない |
| yt-dlp | 元 media の一時取得と provider / extractor / format / warnings readback だけを担う |
| FFmpeg | yt-dlp が得た media を `source.wav` に正規化するだけ。cut / concat / render / encode はしない |
| receipt | URL、provider、yt-dlp / FFmpeg versions、commands、outputs、warnings、stderr digest、rollback を保存する |
| rights | status / warnings は snapshot するだけで hard gate にしない |
| human responsibility | URL 選定、権利・規約 review、公開可否、creative acceptance は人間責務 |
| GUI | INT-02d では fetch button を追加しない |
| STT | `transcribe-audio` は生成済みローカル `source.wav` だけを読む |

## INT-02e yt-dlp-audio implementation boundary

| 領域 | 固定境界 |
|---|---|
| CLI | `fetch-source-audio --mode yt-dlp-audio` のみ。`--source-url` 必須、`--local-media` は拒否 |
| yt-dlp | `src/integrations/asset_fetch/yt_dlp_audio.py` 内で一時 media を取得するだけ |
| FFmpeg | 既存 `ffmpeg_audio.py` adapter を使い `source.wav`（PCM WAV / mono / 16kHz / 16-bit）へ正規化するだけ |
| dry-run | network / subprocess を呼ばず、yt-dlp / FFmpeg discovery と command plan を JSON readback する |
| receipt | `tools[]` に yt-dlp / FFmpeg、`commands[]` に download / normalize、`intermediate.retained=false`、`rights_snapshot.hard_gate=false` を保存。URL readback / command summary / stderr digest tail は secret / token / query を scrub する |
| GUI | fetch button は追加しない。GUI から fetch/build/render/upload を起動しない |
| STT / Editing | `transcribe-audio`、`generate-cuts`、`check-cut-context`、`generate-subtitles` に URL / yt-dlp / FFmpeg を混ぜない |
| Output | `yt-dlp-video`、cut / concat、subtitle burn-in、render / encode は追加しない |

## INT-02g yt-dlp-video spec only

| 領域 | 固定境界 |
|---|---|
| URL fetch | future `yt-dlp-video` の入力としてだけ扱う。`transcribe-audio` / Editing CLI / `render-tiny-proof` / GUI には URL を渡さない |
| network access | actual 実装時の `src/integrations/asset_fetch/` adapter だけが行う。dry-run は network を呼ばない |
| yt-dlp | 元 video の取得と chosen format / extractor / warnings readback だけを担う。取得した container をそのまま `source_video.<ext>` として保存する |
| FFmpeg | INT-02g では使わない。normalize / cut / concat / subtitle burn-in / render / encode はしない |
| FFprobe | 取得後の `source_video.<ext>` から metadata（duration / container / codec / resolution / fps / stream count）を読むだけ |
| receipt | URL（scrub 済）、provider、chosen format、yt-dlp / FFprobe versions、commands、metadata、warnings、stderr digest、rollback を保存する |
| rights | status / warnings は snapshot するだけで hard gate にしない |
| human responsibility | URL 選定、権利・規約 review、公開可否、creative acceptance は人間責務 |
| GUI | INT-02g では fetch button を追加しない |
| render | `render-tiny-proof` は URL を読まない。取得済み `source_video.<ext>` を material directory 経由で読むだけ |
| STT | INT-02g は `source.wav` を作らない。STT 接続は INT-02e / INT-02c の source audio mode を使う |

## INT-02h yt-dlp-video implementation boundary

| 領域 | 固定境界 |
|---|---|
| CLI | `fetch-source-video --mode yt-dlp-video` のみ。`--source-url` 必須、`--source-path` / `--local-media` は拒否。`--format-selector` / `--yt-dlp-path` / `--ffprobe-path` を受ける |
| yt-dlp | `src/integrations/asset_fetch/yt_dlp_video.py` 内で URL から source video を取得し、`source_video.<ext>` として保存する。intermediate は持たない |
| FFprobe | `source_video.<ext>` の metadata（duration / container / codec / resolution / fps / stream count）を読むだけ。INT-02f と同じ `source_video.probe_video` を再利用する |
| FFmpeg | INT-02h でも使わない。normalize / cut / concat / subtitle burn-in / render / encode はしない |
| format selector | default は `bv*[ext=mp4][vcodec^=avc1]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b`（別 stream を stream copy 結合）。`--format-selector` で operator が上書き可。yt-dlp default には依存させない |
| 許容 container | `mp4` / `mkv` / `webm` のみ受容。許容外を yt-dlp が選んだ場合は partial download を削除し sidecar / receipt / ledger を書かない |
| dry-run | network / subprocess を呼ばず、yt-dlp / FFprobe discovery、command plan、scrubbed URL、format selector、allowed containers、conflicts、expected outputs を JSON readback する |
| receipt | `tools[]` に yt-dlp / FFprobe、`commands[]` に download / probe、`chosen_format` に format id / vcodec / acodec / ext / resolution / fps / filesize（yt-dlp `--print before_dl:` で取得。`after_video:` では全項目 NA になるため 2026-12-09 に変更）、`container`、`source_pipeline.intermediate_retained=false`、`rights_snapshot.hard_gate=false` / `production_acceptance=false`、URL scrub（query / fragment / userinfo / signed URL token）を保存 |
| GUI | fetch button は追加しない。GUI から fetch / build / render / upload を起動しない |
| STT / Editing | `transcribe-audio`、`generate-cuts`、`check-cut-context`、`generate-subtitles`、`render-tiny-proof` に URL / yt-dlp を混ぜない |
| Output | cut / concat、subtitle burn-in、render / encode、`fetch-source-audio` への侵食、production / creative / publish acceptance は追加しない |

## Test 観点

実装前後に最低限確認する。

1. dry-run は network / subprocess を呼ばず、command plan と conflicts を返す。
2. success は `source.wav`、sidecar、receipt、ledger entry を生成する。
3. receipt は tool versions、commands、input、outputs、hash、duration、warnings、stderr digest、rollback を持つ。
4. duplicate material は `--force` なしで拒否し、`--force` は同じ material ID だけ refresh する。
5. rights status は pending / failed でも hard gate にならない。
6. `transcribe-audio` は URL を拒否し続ける。
7. `src/pipeline/*` と Editing/STT CLI は `ffmpeg` / `yt-dlp` を直接参照しない。
8. GUI smoke は fetch button 追加なしで通る。

## 次に進む条件

OUT-01c/OUT-01d で取得済み source video / source audio / edit_pack subtitle draft は diagnostic visual proof と timing/filter readback に接続済み。次に進む場合も、production render、subtitle design hardening、GUI action はさらに別 slice に分ける。
