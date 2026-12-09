"""import-subtitle-track subcommand: ED-10 subtitle track -> transcript.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.integrations.stt.vosk_adapter import try_read_wav_info
from src.pipeline.material_ledger import compute_sha256, load_ledger
from src.pipeline.subtitle_import import (
    SubtitleTrackImportError,
    import_subtitle_track_transcript,
)
from src.pipeline.transcript import load_transcript, save_transcript


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="import-subtitle-track",
        description=(
            "Import an existing subtitle track as a transcript.json-compatible artifact. "
            "Source audio readback comes from --base-transcript, or from the material "
            "ledger (--episode-id --material-ledger --material-id) when no STT "
            "transcript exists yet."
        ),
    )
    parser.add_argument(
        "--base-transcript",
        help="existing transcript.json; its segments are used for alignment notes",
    )
    parser.add_argument(
        "--episode-id",
        help="episode id when importing without --base-transcript",
    )
    parser.add_argument(
        "--material-ledger",
        help="material_ledger.json holding the source_audio material (without --base-transcript)",
    )
    parser.add_argument(
        "--material-id",
        help="source_audio material id in --material-ledger (without --base-transcript)",
    )
    parser.add_argument(
        "--subtitle-track",
        help="subtitle track file (or use --subtitle-material-id)",
    )
    parser.add_argument(
        "--subtitle-material-id",
        help=(
            "subtitle_track material in --material-ledger (from fetch-source-subtitles); "
            "its manual/auto kind is used when --caption-kind is detect"
        ),
    )
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--source-format",
        choices=("youtube-json3",),
        default="youtube-json3",
    )
    parser.add_argument("--provider", default="youtube_subtitles")
    parser.add_argument("--language")
    parser.add_argument(
        "--segment-review-status",
        choices=("unreviewed", "accepted", "needs_fix"),
        default=None,
        help="default: accepted for manual tracks, unreviewed for auto captions",
    )
    parser.add_argument(
        "--caption-kind",
        choices=("detect", "manual", "auto"),
        default="detect",
        help=(
            "auto = YouTube ASR captions (rolling lines): clip each end to the next "
            "start and move [音楽]-style tags to notes. detect looks for rolling events"
        ),
    )
    parser.add_argument("--reviewed-by")
    parser.add_argument("--min-alignment-overlap-seconds", type=float, default=0.05)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    output_path = Path(args.output)
    if output_path.exists() and not args.force and not args.dry_run:
        _print_failure(
            f"refusing to overwrite existing transcript: {output_path} (use --force)",
            fmt=args.format,
            dry_run=args.dry_run,
        )
        return 1

    usage_error = _usage_error(args)
    if usage_error:
        _print_failure(usage_error, fmt=args.format, dry_run=args.dry_run)
        return 1

    try:
        base_transcript = (
            load_transcript(args.base_transcript) if args.base_transcript else None
        )
        source_audio = (
            None
            if base_transcript is not None
            else _source_audio_from_ledger(Path(args.material_ledger), args.material_id)
        )
        subtitle_track_path = args.subtitle_track
        caption_kind = args.caption_kind
        if args.subtitle_material_id:
            subtitle_track_path, ledger_kind = _subtitle_track_from_ledger(
                Path(args.material_ledger), args.subtitle_material_id
            )
            if caption_kind == "detect" and ledger_kind in ("manual", "auto"):
                caption_kind = ledger_kind
        subtitle_payload = _load_json(Path(subtitle_track_path))
        result = import_subtitle_track_transcript(
            base_transcript=base_transcript,
            episode_id=args.episode_id,
            source_audio=source_audio,
            subtitle_payload=subtitle_payload,
            subtitle_track_path=subtitle_track_path,
            source_format=args.source_format,
            language=args.language,
            provider=args.provider,
            segment_review_status=args.segment_review_status,
            reviewed_by=args.reviewed_by,
            min_alignment_overlap_seconds=args.min_alignment_overlap_seconds,
            caption_kind=caption_kind,
        )
    except (OSError, json.JSONDecodeError, SubtitleTrackImportError) as exc:
        _print_failure(str(exc), fmt=args.format, dry_run=args.dry_run)
        return 1

    payload = result.to_dict(dry_run=args.dry_run)
    payload["base_transcript"] = (
        str(Path(args.base_transcript)).replace("\\", "/") if args.base_transcript else None
    )
    payload["material_ledger"] = (
        str(Path(args.material_ledger)).replace("\\", "/") if args.material_ledger else None
    )
    payload["material_id"] = args.material_id
    payload["subtitle_track"] = str(Path(subtitle_track_path)).replace("\\", "/")
    payload["subtitle_material_id"] = args.subtitle_material_id
    payload["output"] = str(output_path).replace("\\", "/")

    if result.schema_issues:
        _print_payload(payload, fmt=args.format)
        print(
            "import-subtitle-track failed: imported transcript would not validate",
            file=sys.stderr,
        )
        return 1

    if not args.dry_run:
        save_transcript(result.transcript, output_path)

    _print_payload(payload, fmt=args.format)
    return 0


def _usage_error(args: argparse.Namespace) -> str | None:
    if args.base_transcript and (args.episode_id or args.material_id):
        return "use either --base-transcript or --episode-id/--material-id (with --material-ledger), not both"
    if not args.base_transcript and not (args.episode_id and args.material_ledger and args.material_id):
        return "--base-transcript, or all of --episode-id --material-ledger --material-id, is required"
    if bool(args.subtitle_track) == bool(args.subtitle_material_id):
        return "give exactly one of --subtitle-track or --subtitle-material-id"
    if args.subtitle_material_id and not args.material_ledger:
        return "--subtitle-material-id requires --material-ledger"
    return None


def _subtitle_track_from_ledger(ledger_path: Path, material_id: str) -> tuple[str, str | None]:
    """Return (track path, caption kind) of a subtitle_track material."""
    if not ledger_path.exists():
        raise SubtitleTrackImportError(f"material ledger not found: {ledger_path}")
    ledger = load_ledger(ledger_path)
    material = next(
        (m for m in ledger.get("materials", []) if m.get("id") == material_id),
        None,
    )
    if material is None:
        raise SubtitleTrackImportError(f"material id not found in ledger: {material_id}")
    if material.get("kind") != "subtitle_track":
        raise SubtitleTrackImportError(
            f"material {material_id!r} must be kind='subtitle_track' (actual={material.get('kind')!r})"
        )
    raw = Path(str(material.get("file_path") or ""))
    candidates = [raw] if raw.is_absolute() else [Path.cwd() / raw, ledger_path.parent / raw]
    track = next((c for c in candidates if c.is_file()), None)
    if track is None:
        raise SubtitleTrackImportError(f"subtitle track file not found for material {material_id!r}: {raw}")
    if material.get("hash_sha256") and material["hash_sha256"] != compute_sha256(track):
        raise SubtitleTrackImportError(f"subtitle track hash does not match ledger for material {material_id!r}")
    readback = material.get("subtitle_track") or {}
    return str(raw).replace("\\", "/"), readback.get("caption_kind")


def _source_audio_from_ledger(ledger_path: Path, material_id: str) -> dict:
    """Read source_audio provenance for a transcript from the material ledger."""
    if not ledger_path.exists():
        raise SubtitleTrackImportError(f"material ledger not found: {ledger_path}")
    ledger = load_ledger(ledger_path)
    material = next(
        (m for m in ledger.get("materials", []) if m.get("id") == material_id),
        None,
    )
    if material is None:
        raise SubtitleTrackImportError(f"material id not found in ledger: {material_id}")
    if material.get("kind") != "source_audio":
        raise SubtitleTrackImportError(
            f"material {material_id!r} must be kind='source_audio' "
            f"(actual={material.get('kind')!r})"
        )
    raw = Path(str(material.get("file_path") or ""))
    candidates = [raw] if raw.is_absolute() else [Path.cwd() / raw, ledger_path.parent / raw]
    audio_path = next((c for c in candidates if c.is_file()), None)
    if audio_path is None:
        raise SubtitleTrackImportError(
            f"source audio file not found for material {material_id!r}: {raw}"
        )
    sha256 = compute_sha256(audio_path)
    if material.get("hash_sha256") and material["hash_sha256"] != sha256:
        raise SubtitleTrackImportError(
            f"source audio hash does not match ledger for material {material_id!r}"
        )
    info = try_read_wav_info(audio_path)
    return {
        "path": str(raw).replace("\\", "/"),
        "material_id": material_id,
        "sha256": sha256,
        "duration_seconds": info.duration_seconds if info else None,
        "sample_rate_hz": info.sample_rate_hz if info else None,
        "channels": info.channels if info else None,
    }


def _load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        payload = json.load(f)
    if not isinstance(payload, dict):
        raise SubtitleTrackImportError("subtitle track file must contain a JSON object")
    return payload


def _print_payload(payload: dict, *, fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    action = "would import" if payload["dry_run"] else "imported"
    print(
        "import-subtitle-track: "
        f"{action} {payload['imported_segment_count']} segment(s); "
        f"skipped={payload['skipped_event_count']}; "
        f"aligned={payload['aligned_segment_count']}; "
        f"unaligned={payload['unaligned_segment_count']}; "
        f"overlapping={payload['overlapping_segment_count']}; "
        f"review.status={payload['review_status']}"
    )
    if payload["dry_run"]:
        print(f"dry_run: no files written; output would be {payload['output']}")
    else:
        print(f"saved: {payload['output']}")


def _print_failure(message: str, *, fmt: str, dry_run: bool) -> None:
    if fmt == "json":
        print(
            json.dumps(
                {
                    "schema_version": "v1",
                    "schema_ok": False,
                    "error": message,
                    "dry_run": dry_run,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    print(f"import-subtitle-track failed: {message}", file=sys.stderr)
