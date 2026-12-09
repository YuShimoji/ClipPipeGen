# material_ledger.schema (v1)

素材の横断台帳。Editing／Thumbnail／Compliance 全てがこれを参照する。

## ファイル形式

JSON。配置は `episodes/<episode_id>/material_ledger.json`、または project-wide なら `materials/ledger.json`。Slice 1 では episode 単位。

## トップレベル構造

```json
{
  "schema_version": "v1",
  "episode_id": "ep_20260506_hololive_sample_001",
  "created_at": "2026-05-06T12:00:00+09:00",
  "updated_at": "2026-05-06T12:00:00+09:00",
  "materials": [ ... ]
}
```

## materials[] の構造

```json
{
  "id": "mat_001",
  "kind": "character_image",
  "subkind": "transparent_png",
  "file_path": "materials/mat_001/character_pekora_transparent.png",
  "sidecar_path": "materials/mat_001/sidecar.json",
  "hash_sha256": "abcdef0123...",
  "byte_size": 1234567,
  "intended_uses": ["thumbnail"],
  "registered_at": "2026-05-06T12:00:00+09:00",
  "registered_by": "user:thankyoukass",
  "compliance_link": {
    "rights_manifest_id": "ep_20260506_hololive_sample_001",
    "compliance_status_at_registration": "pending"
  }
}
```

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `id` | string | ✓ | episode 内で一意。`mat_<seq>` 形式推奨 |
| `kind` | enum | ✓ | 下記参照 |
| `subkind` | string | optional | kind 内の細分（例: `character_image` の `transparent_png` / `opaque_jpg`） |
| `file_path` | string | ✓ | リポルートからの相対パス |
| `sidecar_path` | string | ✓ | `material_sidecar.schema` に従う sidecar ファイル |
| `hash_sha256` | string | ✓ | ファイル整合性用 |
| `byte_size` | number | ✓ | バイトサイズ |
| `intended_uses` | enum[] | ✓ | 下記参照。空配列禁止 |
| `registered_at` | string (ISO 8601) | ✓ | 登録時刻 |
| `registered_by` | string | ✓ | 登録者 |
| `compliance_link` | object | ✓ | Compliance との紐付け |
| `alpha_readback` | object | optional | `character_image` / `transparent_png` の登録時に PNG の alpha 値を実測した readback（下記） |

### `kind` 候補

| 値 | 説明 |
|---|---|
| `source_video` | 元動画ファイル（ダウンロード後ローカル） |
| `source_audio` | 元音声（cut/抽出した結果含む） |
| `character_image` | タレント／キャラクター画像 |
| `background_image` | 背景画像 |
| `logo` | ロゴ・チャンネルアート |
| `font_asset` | フォントファイル |
| `bgm` | BGM 素材 |
| `se` | 効果音 |
| `attribution_text` | 出典テキスト素材 |
| `subtitle_track` | 元動画の字幕トラック（INT-02i。YouTube JSON3、subkind `youtube_json3_manual` / `youtube_json3_auto`） |
| `other` | その他（subkind で詳細） |

`subtitle_track` の entry は `subtitle_track` object（`caption_kind` / `track_key` / `language` / `track_name` / `source_format` / `event_count`）を持つ。`import-subtitle-track --subtitle-material-id` はこの `caption_kind` と `hash_sha256` を読む。

### `source_audio` 標準（INT-02a）

`fetch-source-audio --mode fake` が作る標準音声素材は次の形に固定する。

```json
{
  "id": "src_audio_001",
  "kind": "source_audio",
  "subkind": "wav_pcm_16k_mono",
  "file_path": "episodes/episode_example/materials/src_audio_001/source.wav",
  "sidecar_path": "episodes/episode_example/materials/src_audio_001/sidecar.json",
  "intended_uses": ["editing_audio"]
}
```

- 音声ファイルは PCM WAV / mono / 16kHz / 16-bit。INT-02a fake では 1 秒 silent fixture。
- `sidecar.json` は通常の `material_sidecar.schema` に従い、`source.retrieval_method="asset_fetch_fake"` を記録する。
- `fetch_receipt.json` は同じ material directory に保存し、生成物・hash・rollback 対象を記録する。
- ED-07 `transcribe-audio` はこの WAV を `--source-audio` に受け取り、`--material-id` で transcript と ledger を接続する。

### `source_video` 標準（INT-02f）

`fetch-source-video --mode local-media-video` が作る標準映像素材は次の形に固定する。

```json
{
  "id": "src_video_001",
  "kind": "source_video",
  "subkind": "source_video_original",
  "file_path": "episodes/episode_example/materials/src_video_001/source_video.mkv",
  "sidecar_path": "episodes/episode_example/materials/src_video_001/sidecar.json",
  "intended_uses": ["editing_video"]
}
```

- 入力は既存ローカル video file。URL / VOD / network fetch は INT-02f では扱わない。
- `source_video.<ext>` は入力 extension を維持して episode material directory へコピーする。render / encode / cut / concat は行わない。
- `sidecar.json` は通常の `material_sidecar.schema` に従い、`source.retrieval_method="asset_fetch_local_media_video"` と `media_metadata` を記録する。
- `fetch_receipt.json` は同じ material directory に保存し、FFprobe path/version、metadata、warnings、rollback 対象を記録する。

### 派生素材（INT-03 / INT-04、2026-12-09）

既存の台帳素材から作った画像は、元素材の sidecar から `license`・`usage_conditions`・`restrictions`・`attribution_text` を写し、`source.kind="derived_from_other_asset"`（`source.original_source_kind` に元の kind）と `derived_from`（`original_asset_id`・`original_hash_sha256`・`derivation_kind`・`derived_at`・`tool` ほか）を持つ。実装は `src/pipeline/material_derivation.py`。

| CLI | 入力 | 登録される素材 |
|---|---|---|
| `extract-source-frame --video-material-id <id> --at <秒> --material-id <id>` | 台帳の `source_video`（FFmpeg で 1 枚） | `kind="other"`・`subkind="video_frame_png"`・`intended_uses=["reference_only"]`、`derivation_kind="frame_capture"` |
| `receive-bg-removed-image --original-material-id <id> --file <png> --material-id <id> [--tool]` | 人や外部ツールが背景を抜いた PNG | `kind="character_image"`・`subkind="transparent_png"`（既定 `intended_uses=["thumbnail"]`）、`derivation_kind="background_removed"` |
| `remove-background --original-material-id <id> --material-id <id> [--model isnet-anime] [--rembg-path]` | 台帳の画像を rembg で処理 | 上と同じ。`derived_from.rembg` に rembg の場所・モデル・ライセンス |

透過 PNG は `alpha_readback` を残し、全面不透明は warning に留める。元素材の `source.kind` が `unverified` のときと rights が `passed` でないときも warning を出す（登録は止めない）。rembg は `isnet-anime` だけを許可し、非商用ライセンスの `bria-rmbg`（rembg の既定）は拒否する。rembg は初回にモデルを自動取得するため、許可リストへの追加はダウンロード承認と同じ扱いにする。モデル置き場は `U2NET_HOME`（未設定なら `%LOCALAPPDATA%/ClipPipeGen/tools/rembg/models`）。実測（2026-12-09、rembg 2.0.90・isnet-anime・CPU）: 1920x1080 のアニメ調フレームで 77 秒、前景約 13%。isnet-anime は前景 alpha を 255 ではなく 250〜254 で出すので、`alpha_readback.opaque`（alpha=255 の画素数）は小さく出る。2.0.90 の `rembg i` の既定モデルは `bria-rmbg` なので、CLI は常に `-m` を明示する。

### `intended_uses` 候補

| 値 | 説明 |
|---|---|
| `thumbnail` | サムネ用 |
| `editing_overlay` | 動画編集中のオーバーレイ |
| `editing_bg` | 動画編集中の背景 |
| `editing_audio` | 動画編集中の音声 |
| `editing_video` | 動画編集中の映像 source |
| `transcript_source` | transcript の元データ（字幕トラック等） |
| `description_text` | 概要欄テキスト |
| `reference_only` | 参考のみ（最終出力に含めない） |

### `compliance_link`

```json
{
  "rights_manifest_id": "ep_20260506_hololive_sample_001",
  "compliance_status_at_registration": "pending"
}
```

| フィールド | 説明 |
|---|---|
| `rights_manifest_id` | この素材が紐付く `rights_manifest.episode_id` |
| `compliance_status_at_registration` | 登録時の `compliance_check.status` snapshot。実行時は manifest 側を再 read する |

### `alpha_readback`（MS-03、2026-12-09）

IHDR の color_type だけでは「alpha channel はあるが全面不透明」（背景切り抜きが効いていない）を見分けられないため、登録時に stdlib（zlib）で IDAT を展開して alpha を数える。対象は color_type 4/6、bit depth 8/16、interlace 0/1（Adam7）。

```json
{
  "decoded": true,
  "reason": null,
  "width": 640,
  "height": 360,
  "pixel_count": 230400,
  "transparent_pixel_count": 120000,
  "translucent_pixel_count": 508,
  "opaque_pixel_count": 109892,
  "transparent_ratio": 0.520833,
  "has_transparency": true
}
```

- `has_transparency=false`（全画素が不透明）は登録を止めず、`register-material` と `audit-material-ledger` が warning を出す。audit の合否には入れない。
- 読めない PNG は `decoded=false` と `reason` を残し、目視確認を促す warning を出す。
- 旧 entry（このフィールド無し）は audit 時にその場で実測する。

## バリデーション規則

MS-01 validator が以下を強制する：

1. `materials[].id` は episode 内で一意
2. `file_path` 先のファイルが実在し、`hash_sha256` と一致
3. `sidecar_path` 先のファイルが実在し、material_sidecar.schema を満たす
4. `intended_uses` が空配列でない
5. `compliance_link.rights_manifest_id` が同 episode の rights_manifest と一致
6. `kind == "character_image"` で `subkind == "transparent_png"` の場合、ファイル形式が PNG かつアルファチャンネルを持つ（PNG header + IHDR チェック、外部依存なし）。alpha の実測は `alpha_readback` に残し、全面不透明は warning に留める

## CLI 操作

| コマンド | 操作 |
|---|---|
| `register-material` | 素材を ledger に追加（sidecar 必須） |
| `fetch-source-audio` | source audio WAV を生成/取得し、sidecar・receipt・ledger entry をまとめて作成 |
| `fetch-source-video` | source video file を取得/登録し、sidecar・receipt・ledger entry と FFprobe metadata をまとめて作成 |
| `list-materials` | ledger を表示（MS-01b、2026-12-09）。`--kind` / `--intended-use` で絞り込み、ファイル有無と派生元を併記。archived は `--include-archived` のときだけ表示 |
| `audit-material-ledger` | 整合性チェック（hash・sidecar・compliance_link）と transparent_png の alpha warning。NLMYTGen の `audit-*` 命名規則に揃える |
| `remove-material` | 物理削除はせず entry に `archived`（`archived_at` / `archived_by` / `reason` / `files_kept`）を付ける（MS-01b、2026-12-09）。派生素材が残る元素材を archive すると warning。`--restore` で戻す |

## 後続バージョンの予定

- v2: `derived_from`（背景切り抜き元の original 画像との紐付け）
- v2: project-wide ledger と episode-wide ledger の統合

v1 では episode 単位のみ。
