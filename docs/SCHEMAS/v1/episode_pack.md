# episode_pack.schema と decision receipt（v1）

1 episode の全成果物を連結する `episode_pack.json`（SH-02）と、人間の判定を対象ファイルの SHA-256 に束縛する decision receipt（SH-11）の形式。どちらも readback であり、rights・production・publishing の承認を意味しない。

## episode_pack.json

- 生成: `build-episode-pack --episode-dir episodes/<id>`（既定の出力は `episodes/<id>/episode_pack.json`。作り直すと置き換わる snapshot）
- 検証: `validate-episode-pack --episode-dir episodes/<id>` → exit 0 `current` / 1 `stale` / 2 `invalid`。`--deep` は source media も再 hash する
- `status-episode` は `episode_pack.state`（missing / current / stale / invalid）と変更点を返す。GUI の Episode タブが表示する

```json
{
  "schema_version": "clippipegen.episode_pack.v1",
  "generator": "build-episode-pack",
  "generated_at": "2026-12-09T00:00:00+00:00",
  "episode_id": "ep1",
  "episode_dir": "episodes/ep1",
  "artifacts": {
    "rights_manifest": {"exists": true, "path": "episodes/ep1/rights_manifest.json", "sha256": "…", "size_bytes": 1234},
    "render": {"exists": true, "path": "episodes/ep1/renders/r1/rendered_video.mp4", "sha256": "…", "size_bytes": 1, "candidates_count": 3},
    "publish_draft": {"exists": false, "path": null, "sha256": null, "size_bytes": null}
  },
  "source_media": [{"material_id": "src", "kind": "source_video", "path": "…", "exists": true, "sha256": "…", "byte_size": 1, "sha256_from": "material_ledger"}],
  "decisions": [{"path": "episodes/ep1/review/decisions/render.json", "kind": "production_render", "verdict": "accept", "scope": null, "reviewer": "user:…", "reviewed_at": "…", "state": "current"}],
  "stages": [{"id": "rights", "state": "ready", "implemented": true}],
  "boundary": {"rights_status": "pending", "production_candidate": false, "readback_only": true},
  "completeness": {"slot_count": 11, "linked_count": 6, "linked": ["…"], "missing": ["…"], "north_star_slots": ["rights_manifest", "material_ledger", "edit_pack", "thumbnail_patch_result", "publish_draft"], "north_star_linked": false, "pipeline_ready_count": 7, "pipeline_stage_count": 11},
  "pack_self_sha256": "…"
}
```

- `artifacts` の枠: `rights_manifest` / `material_ledger` / `transcript` / `edit_pack` / `thumbnail_patch_input` / `thumbnail_patch_result` / `thumbnail_export` / `publish_draft` / `upload_receipt`（episode 直下の固定名）と、`render`（`renders/*/*.mp4` の最新）・`nle_export`（`exports/*/nle_cut_list.csv` の最新）
- `source_media` の sha256 は material_ledger の記録値を写す（長い動画を毎回 hash しない）。通常の検証はサイズと存在、`--deep` で再 hash
- `north_star_linked` は [INVARIANTS](../../INVARIANTS.md) の Production Value North Star（id・rights・material・edit・thumbnail・publish の連結）
- `stale` の理由: 連結ファイルの変更・消失、空だった枠にファイルが現れた、decision receipt の状態が変わった（例: current → stale）
- `pack_self_sha256`: このキーを除いた pack を `sort_keys`・区切り `(",", ":")`・UTF-8 で JSON 化した SHA-256

## decision receipt（SH-11）

- 記録: `record-decision --kind <kind> (--decision FILE | --decision-inline JSON) --subject role=path [...] [--expect-sha256 role=hex] --output <path>.json`
- 検証: `verify-decision --receipt <path>` → exit 0 `current` / 1 `stale` / 2 `invalid`・欠落
- 置き場所の慣例: `episodes/<id>/review/decisions/<kind>_<日時>.json`（episode_pack と status-episode はここを読む）
- 拒否するのは、期待 sha256 との不一致・既存 receipt（上書きしない）・receipt を組めない入力（未知の kind、語彙外の verdict、必須 role・ファイルの欠落）だけ。rights 等の値は読まない

判定入力（decision）に使えるキーは `verdict`・`reviewer`・`reviewed_at`（タイムゾーン付き ISO 8601）・`notes`・`dimensions`（次元名 → 結果）・`scope`（kind が scope を持つときは必須）。

```json
{
  "schema_version": "clippipegen.decision_receipt.v1",
  "kind": "production_render",
  "feature_id": "OUT-16",
  "recorder": "record-decision",
  "recorded_at": "…",
  "decision": {"verdict": "accept", "reviewer": "user:…", "reviewed_at": "…", "notes": ""},
  "decision_input": {"source": "inline", "sha256": "…"},
  "subjects": [{"role": "rendered_video", "path": "episodes/ep1/renders/r1/rendered_video.mp4", "sha256": "…", "size_bytes": 1}],
  "boundary": {"binds": "this human verdict applies only to the subject bytes listed here", "grants_other_gates": false},
  "receipt_self_sha256": "…"
}
```

kind の登録表（`src/pipeline/decision_receipt.py`。`record-decision --list-kinds` で表示）:

| kind | 台帳 | verdict | 必須 role | scope |
|---|---|---|---|---|
| editorial | ED-19 | accept / bounded_repair / reject | artifact | なし |
| production_render | OUT-16 | accept / bounded_repair / reject | rendered_video | なし |
| rights_acceptance | CR-02 | accept / reject | rights_manifest | private_upload / unlisted_upload / public_upload / monetized |

各系統は `register_decision_kind(DecisionKind(...))` か `_BUILTIN_KINDS` への行追加で kind を足し、必須 role や語彙を変える。recorder 本体は変えない。
