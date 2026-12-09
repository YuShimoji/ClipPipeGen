"""fetch-source-subtitles subcommand: INT-02i subtitle track (json3) -> material.

Lists the tracks of one URL with yt-dlp, chooses a manual track or a YouTube
auto caption (ASR) track for one language, downloads it as JSON3 into
``episodes/<id>/materials/<material_id>/``, and writes sidecar, receipt, and a
``subtitle_track`` ledger entry. ``import-subtitle-track --subtitle-material-id``
reads the entry (path and manual/auto kind) to build ``transcript.json``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.integrations.asset_fetch import yt_dlp_subtitles
from src.pipeline.material_ledger import (
    LedgerError,
    build_skeleton,
    compute_sha256,
    load_ledger,
    register_material,
    save_ledger,
)
from src.pipeline.material_sidecar import save_sidecar
from src.pipeline.rights_manifest import load_rights_manifest

KIND = "subtitle_track"
INTENDED_USE = "transcript_source"


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch-source-subtitles",
        description=(
            "INT-02i: fetch one subtitle track (YouTube JSON3) for a URL with yt-dlp and "
            "register it as a subtitle_track material. Manual tracks and auto captions "
            "(ASR) are told apart from yt-dlp's track list. No media is downloaded."
        ),
    )
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--material-id", required=True)
    parser.add_argument("--lang", default="ja", help="track language (default: ja)")
    parser.add_argument(
        "--prefer",
        choices=yt_dlp_subtitles.PREFER_CHOICES,
        default="manual",
        help="manual (default) falls back to auto captions; *-only does not fall back",
    )
    parser.add_argument("--yt-dlp-path")
    parser.add_argument("--root", default="episodes")
    parser.add_argument("--registered-by", default="asset_fetch:yt-dlp-subtitles")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    episode_dir = Path(args.root) / args.episode_id
    rights_path = episode_dir / "rights_manifest.json"
    ledger_path = episode_dir / "material_ledger.json"
    material_dir = episode_dir / "materials" / args.material_id
    sidecar_path = material_dir / "sidecar.json"
    receipt_path = material_dir / "fetch_receipt.json"

    if not rights_path.exists():
        return _fail(f"rights_manifest not found: {rights_path}. run init-episode first.", args.format)

    ledger = load_ledger(ledger_path) if ledger_path.exists() else build_skeleton(args.episode_id)
    conflicts = []
    if any(m.get("id") == args.material_id for m in ledger.get("materials", [])):
        conflicts.append(f"material id already in ledger: {args.material_id}")
    if material_dir.exists() and any(material_dir.iterdir()):
        conflicts.append(f"material directory is not empty: {material_dir.as_posix()}")

    if args.dry_run:
        resolved, source = yt_dlp_subtitles.discover_yt_dlp(yt_dlp_path=args.yt_dlp_path)
        payload = {
            "schema_version": "v1",
            "dry_run": True,
            "episode_id": args.episode_id,
            "material_id": args.material_id,
            "source_url": yt_dlp_subtitles.scrubbed_url(args.source_url),
            "language": args.lang,
            "prefer": args.prefer,
            "yt_dlp_path": resolved,
            "yt_dlp_path_source": source,
            "will_call_network": True,
            "media_download": False,
            "output_dir": material_dir.as_posix(),
            "conflicts": conflicts,
            "would_fail_without_force": bool(conflicts),
        }
        _print(payload, args.format)
        return 0

    if conflicts and not args.force:
        return _fail("; ".join(conflicts) + " (use --force to replace)", args.format)
    if args.force:
        ledger = dict(ledger)
        ledger["materials"] = [m for m in ledger.get("materials", []) if m.get("id") != args.material_id]
        if material_dir.exists():
            shutil.rmtree(material_dir)

    try:
        result = yt_dlp_subtitles.fetch_subtitle_track(
            source_url=args.source_url,
            output_dir=material_dir,
            language=args.lang,
            prefer=args.prefer,
            yt_dlp_path=args.yt_dlp_path,
        )
    except yt_dlp_subtitles.YtDlpSubtitleError as exc:
        return _fail(str(exc), args.format)

    rights = load_rights_manifest(rights_path)
    rights_status = (rights.get("compliance_check") or {}).get("status", "pending")
    now = datetime.now(timezone.utc).isoformat()
    track_path = result.output_path
    asset_hash = compute_sha256(track_path)
    track_display = _display(track_path)
    source_url = yt_dlp_subtitles.scrubbed_url(args.source_url)
    track_readback = {
        "caption_kind": result.choice.caption_kind,
        "track_key": result.choice.key,
        "language": result.choice.language,
        "track_name": result.choice.name,
        "source_format": "youtube-json3",
        "event_count": result.event_count,
    }
    warnings = list(result.warnings)
    if rights_status != "passed":
        warnings.append(
            f"rights status at fetch is {rights_status}; user review required before production/publishing"
        )

    sidecar = {
        "schema_version": "v1",
        "asset_id": args.material_id,
        "asset_path": track_display,
        "asset_hash_sha256": asset_hash,
        "source": {
            "kind": "unverified",
            "url": source_url,
            "local_path": None,
            "retrieved_at": now,
            "retrieved_by": args.registered_by,
            "retrieval_method": yt_dlp_subtitles.RETRIEVAL_METHOD,
            "notes": (
                f"{result.choice.caption_kind} subtitle track {result.choice.key!r} fetched by "
                "yt-dlp inside asset_fetch; no media downloaded."
            ),
        },
        "license": {
            "kind": "unknown",
            "guideline_url": None,
            "guideline_version_checked_at": None,
            "url": None,
            "spdx_id": None,
            "notes": "License metadata is captured as readback and must be reviewed before publishing.",
        },
        "usage_conditions": ["source_link_required"],
        "restrictions": {
            "thumbnail_use": "guideline_dependent",
            "commercial_use": "guideline_dependent",
            "modification": "guideline_dependent",
            "redistribution": "guideline_dependent",
        },
        "attribution_text": f"Source: {source_url}",
        "derived_from": None,
        "subtitle_track": track_readback,
        "warnings": warnings,
    }
    save_sidecar(sidecar, sidecar_path)

    try:
        ledger = register_material(
            ledger,
            kind=KIND,
            subkind=f"youtube_json3_{result.choice.caption_kind}",
            file_path=track_display,
            sidecar_path=_display(sidecar_path),
            intended_uses=[INTENDED_USE],
            registered_by=args.registered_by,
            rights_manifest_id=rights.get("episode_id", args.episode_id),
            rights_status_at_registration=rights_status,
            material_id=args.material_id,
        )
    except LedgerError as exc:
        return _fail(f"ledger registration failed: {exc}", args.format)
    ledger["materials"][-1]["subtitle_track"] = track_readback
    save_ledger(ledger, ledger_path)

    receipt = {
        "schema_version": "v1",
        "episode_id": args.episode_id,
        "material_id": args.material_id,
        "mode": "yt-dlp-subtitles",
        "source_url": source_url,
        "output_path": track_display,
        "sha256": asset_hash,
        "byte_size": result.byte_size,
        "created_at": now,
        "provider": yt_dlp_subtitles.PROVIDER,
        "tools": [
            {
                "name": "yt-dlp",
                "path": result.yt_dlp_path,
                "path_source": result.yt_dlp_path_source,
                "version": result.yt_dlp_version,
            }
        ],
        "commands": result.commands,
        "request": {"language": args.lang, "prefer": args.prefer},
        "track_listing": result.listing.summary(args.lang),
        "chosen_track": result.choice.to_dict(),
        "subtitle_track": track_readback,
        "media_downloaded": False,
        "rights_snapshot": {"status": rights_status, "hard_gate": False},
        "rollback": {
            "files": [track_display, _display(sidecar_path), _display(receipt_path)],
            "ledger_material_id": args.material_id,
        },
        "warnings": warnings,
    }
    _save_json(receipt, receipt_path)

    payload = {
        "schema_version": "v1",
        "dry_run": False,
        "material_id": args.material_id,
        "output_path": track_display,
        "receipt": _display(receipt_path),
        **track_readback,
        "warnings": warnings,
    }
    if args.format == "json":
        _print(payload, "json")
    else:
        print(f"created: {track_display}")
        print(f"registered: {args.material_id} -> {ledger_path}")
        print(f"receipt: {_display(receipt_path)}")
        print(
            f"track: {result.choice.key} ({result.choice.caption_kind}), "
            f"events={result.event_count}"
        )
        for warning in warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return 0


def _fail(message: str, fmt: str) -> int:
    if fmt == "json":
        print(json.dumps({"schema_version": "v1", "ok": False, "error": message}, ensure_ascii=False, indent=2))
    print(f"fetch-source-subtitles failed: {message}", file=sys.stderr)
    return 1


def _print(payload: dict[str, Any], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for key, value in payload.items():
            print(f"{key}: {value}")


def _save_json(payload: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _display(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")
