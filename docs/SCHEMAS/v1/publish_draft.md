# publish_draft.schema (v1) と upload_receipt (v1)

YouTube へ送る metadata と、送る実ファイル・rights manifest の hash を episode 単位でまとめた下書き（PB-01）。upload（PB-02）・thumbnails.set（PB-03）の結果は `upload_receipt.json`（PB-04）に残す。実装: `src/pipeline/publish_draft.py`、`src/integrations/youtube/`。

一次情報（2026-12-09 確認）: [videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert) / [videos resource](https://developers.google.com/youtube/v3/docs/videos#resource) / [thumbnails.set](https://developers.google.com/youtube/v3/docs/thumbnails/set) / [resumable upload](https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol) / [OAuth for desktop apps](https://developers.google.com/identity/protocols/oauth2/native-app) / [quota](https://developers.google.com/youtube/v3/determine_quota_cost)

## 通しの手順

```powershell
python -m src.cli.main update-rights-manifest --rights-manifest episodes\<id>\rights_manifest.json --from-info-json <yt-dlp info.json> --talent-name <名前> --talent-agency hololive --talent-guideline-url <公式URL> --add-disclosure "source_link=元動画: <URL>"
python -m src.cli.main set-compliance --rights-manifest episodes\<id>\rights_manifest.json --status passed --checked-by user:<name>
python -m src.cli.main finalize-thumbnail --image <YMM4 書き出し画像> --output episodes\<id>	humbnail.jpg --output-result episodes\<id>	humbnail_export.json
python -m src.cli.main build-publish-draft --episode-dir episodes\<id> --production-render <render-production の出力フォルダ> --thumbnail-export episodes\<id>	humbnail_export.json --title "<タイトル>" --description-file <desc.txt> --made-for-kids no --synthetic-media no
python -m src.cli.main record-decision --kind rights_acceptance --subject rights_manifest=episodes\<id>ights_manifest.json --subject publish_draft=episodes\<id>\publish_draft.json --decision-inline '{"verdict":"accept","reviewer":"user:<name>","reviewed_at":"<タイムゾーン付き ISO 8601>","scope":"private_upload"}' --output episodes\<id>\decisionsights_acceptance.json
python -m src.cli.main upload-youtube --publish-draft episodes\<id>\publish_draft.json --rights-acceptance episodes\<id>\decisionsights_acceptance.json --dry-run
python -m src.cli.main youtube-auth --client-secrets <repo外の client JSON>
python -m src.cli.main upload-youtube --publish-draft episodes\<id>\publish_draft.json --rights-acceptance <判定記録> --client-secrets <repo外の client JSON>
```

`--rights-acceptance` は SH-11 の共通 recorder（`record-decision`、kind=`rights_acceptance`）で本人が記録したもの。必須 subject は `rights_manifest` と `publish_draft`。record-decision を repo ルート以外で実行した（`--base-dir` を指定した）ときは、upload-youtube にも同じフォルダを `--decision-base-dir` で渡す。
`--production-render` を使わない場合は `--media <動画>` を指定する（どちらか一方）。`--thumbnail` で画像を直接渡すこともできる。

## publish_draft.json

配置: `episodes/<episode_id>/publish_draft.json`。パスは draft の置き場所からの相対（外なら絶対）で、episode フォルダごと移しても検証できる。

| フィールド | 型 | 説明 |
|---|---|---|
| `schema_version` | `"v1"` | |
| `kind` | `"clippipegen.publish_draft"` | |
| `episode_id` | string | rights_manifest の episode_id |
| `created_at` | ISO 8601 | |
| `media` | `{path, sha256, size_bytes, mime}` | 送る動画。作成後に変わると error |
| `media.production_render` | `{receipt_path, receipt_sha256, feature_id}` | `--production-render` 時。作成時に `production_render_receipt.json` の `artifact.sha256` と動画の実 hash を照合する。receipt が後で変わると error `PRODUCTION_RENDER_RECEIPT_CHANGED`、動画と食い違うと `PRODUCTION_RENDER_SHA256_MISMATCH` |
| `thumbnail` | 同上 または `null` | jpeg / png。`null` なら thumbnails.set を行わない（warning） |
| `thumbnail.thumbnail_export` | `{path, sha256}` | `--thumbnail-export` 時。`errors == []` かつ severity=error の finding が無いこと、`output_image.sha256` と実画像の一致を作成時と検証時に確かめる（`THUMBNAIL_EXPORT_NOT_USABLE` / `THUMBNAIL_EXPORT_IMAGE_MISMATCH` / `THUMBNAIL_EXPORT_CHANGED`） |
| `rights.rights_manifest_path` | string | |
| `rights.content_sha256` | string | 作成時の rights manifest 本文 hash（`compliance_check.content_sha256` と同じ計算）。manifest が後で変わると error `RIGHTS_MANIFEST_CHANGED` |
| `rights.compliance_status` / `rights.binding_state` | string | readback。値では止めない（`current` 以外は warning） |
| `rights.required_disclosures` / `rights.disclosures_appended` | string[] | manifest の必須表記と、概要欄へ自動で足したもの。概要欄に無い表記は warning |
| `snippet.title` | string | 1〜100 文字、`<` `>` 不可 |
| `snippet.description` | string | ≤5000 文字、`<` `>` 不可 |
| `snippet.tags` | string[] | 合計 ≤500 文字（区切り 1 文字、空白入りタグは +2）。100 文字超・1 文字の Latin-1・重複は YouTube が黙って捨てるので warning |
| `snippet.categoryId` | 数字の文字列 | 既定 `"24"` |
| `snippet.defaultLanguage` | string | optional |
| `status.privacyStatus` | `private` / `unlisted` | 既定 `private`。`public` は v1 では error（OUT-03 の範囲） |
| `status.selfDeclaredMadeForKids` | bool | 必須（明示） |
| `status.containsSyntheticMedia` | bool | 必須（明示） |
| `status.license` | `youtube` / `creativeCommon` | |
| `status.embeddable` | bool | |

`status.publishAt`（予約公開）は v1 では error。

## upload の前提（preflight）

`upload-youtube --dry-run` は通信せずに次を JSON で返す。`ready=false` なら送らない。

1. publish_draft に error が無い（実ファイル・rights manifest の hash 一致を含む）
2. rights acceptance: SH-11 `verify_decision(receipt_path, base_dir)` が `state=current`、`subjects[role=publish_draft].recorded_sha256` が今の publish_draft.json の SHA-256 と一致、`kind=rights_acceptance`、`verdict=accept`、`scope` が privacyStatus に必要な範囲を含む（`private_upload` < `unlisted_upload` < `public_upload` < `monetized`。unlisted には `unlisted_upload` 以上が要る）。照合器が無い checkout では拒否
3. 同じ receipt に upload 済み（`uploaded` / `uploaded_thumbnail_failed`）が無い。`--allow-reupload` 時は旧 receipt を `upload_receipt.<n>.json` へ退避する

本番レンダーの人の受入（OUT-16、`production_acceptance_status`）は `production_render_acceptance` と `warnings` に読み出すだけで、upload の可否には使わない。
サムネは動画送信の後、thumbnails.set の直前にも実ファイルの hash を照合し、変わっていれば送らず `thumbnail_result.status=failed` にする。

rights の値（`compliance_check.status`・`permitted=false` 等）だけでは止めない。止める条件は本人の acceptance 記録が exact な publish_draft に current であることだけ（INVARIANTS「explicit rights / publishing acceptance step」）。

## upload_receipt.json

配置: publish_draft と同じフォルダ。access token・refresh token は書かない。

| フィールド | 説明 |
|---|---|
| `kind` | `"clippipegen.upload_receipt"` |
| `state` | `uploaded` / `uploaded_thumbnail_failed` / `upload_failed` |
| `started_at` / `finished_at` | |
| `publish_draft` | `{path, sha256}` |
| `media` / `thumbnail_input` | 送ったファイルの hash |
| `rights_acceptance` | preflight の照合結果 |
| `production_render_acceptance` / `warnings` | 本番レンダー受入の readback（`media.production_render` が無ければ `null`） |
| `rights_readback` | publish_draft の rights 欄 |
| `request` | privacyStatus・title・categoryId・madeForKids・syntheticMedia |
| `video` | `{id, privacyStatus, uploadStatus, studio_url, watch_url}`（失敗時 `null`） |
| `privacy_mismatch` | 要求と返却の privacyStatus が違うときだけ |
| `thumbnail_result` | `{status: set/failed/skipped, http_status, error}`。失敗は `upload-youtube --retry-thumbnail` でやり直す |
| `quota` | videos.insert は Video Uploads バケットから 1 回（既定 100 回/日/プロジェクト）、thumbnails.set 50 units |
| `attempts[]` | `start_session` / `put_media` / `query_offset` / `thumbnails_set` の記録 |
| `error` | 失敗時の理由 |
| `rollback` | 取り消しは YouTube Studio での削除（API 削除は未実装） |
| `previous_receipt` | `--allow-reupload` で退避した旧 receipt |

resumable upload は切断・5xx で `Content-Range: bytes */<total>` により受信済み位置を照会して再開する（最大 6 回、指数 backoff）。session 失効（404）は新しい upload からやり直す。プロセスをまたぐ再開は v1 では行わない。

## OAuth（INT-01）と本人の準備

- client: Google Cloud で YouTube Data API v3 を有効化し、OAuth 同意画面（External）と「デスクトップ アプリ」の client を作る。JSON は repo の外に置く（repo 内のパスは拒否する）。
- `youtube-auth` は 127.0.0.1 の空きポートで認可応答を受ける。PKCE S256・state を検証する。scope は `youtube.upload` だけ。
- token の既定の保存先は `%LOCALAPPDATA%\ClipPipeGen\youtube\token.json`。`--token` か `CLIPPIPEGEN_YOUTUBE_TOKEN` で変える。client JSON の場所は `--client-secrets` か `CLIPPIPEGEN_YOUTUBE_CLIENT_SECRETS`。
- 同意画面が Testing のままだと refresh token は 7 日で失効する。`youtube-auth --status` で経過日数を見て、失効したら `youtube-auth` を再実行する。
