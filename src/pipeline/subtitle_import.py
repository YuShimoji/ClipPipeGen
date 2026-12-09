"""ED-10: import subtitle track events as transcript-compatible segments."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .transcript import build_transcript, validate_transcript
from .validation import ValidationIssue

SCHEMA_VERSION = "v1"
SUPPORTED_SOURCE_FORMATS = {"youtube-json3"}
VALID_IMPORTED_SEGMENT_STATUSES = {"unreviewed", "accepted", "needs_fix"}
VALID_CAPTION_KINDS = {"detect", "manual", "auto"}
# YouTube auto captions carry bracketed sound tags such as [音楽] / [拍手] / [Music].
_CAPTION_ANNOTATION_RE = re.compile(r"\[[^\[\]\n]{1,16}\]")


class SubtitleTrackImportError(Exception):
    """Raised when a subtitle track cannot be imported safely."""


@dataclass(frozen=True)
class SubtitleTrackImportResult:
    transcript: dict[str, Any]
    imported_segment_count: int
    skipped_event_count: int
    aligned_segment_count: int
    unaligned_segment_count: int
    overlapping_segment_count: int
    source_format: str
    schema_issues: list[ValidationIssue]
    warnings: list[str]
    alignment_mode: str = "base_transcript"
    caption_kind: str = "manual"
    end_clipped_count: int = 0
    annotation_removed_count: int = 0

    def to_dict(self, *, dry_run: bool = False) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "source_format": self.source_format,
            "imported_segment_count": self.imported_segment_count,
            "skipped_event_count": self.skipped_event_count,
            "aligned_segment_count": self.aligned_segment_count,
            "unaligned_segment_count": self.unaligned_segment_count,
            "overlapping_segment_count": self.overlapping_segment_count,
            "alignment_mode": self.alignment_mode,
            "caption_kind": self.caption_kind,
            "end_clipped_count": self.end_clipped_count,
            "annotation_removed_count": self.annotation_removed_count,
            "review_status": (self.transcript.get("review") or {}).get("status"),
            "segment_review_counts": _segment_review_counts(self.transcript),
            "schema_ok": not self.schema_issues,
            "schema_issues": [issue.to_dict() for issue in self.schema_issues],
            "warnings": self.warnings,
            "dry_run": dry_run,
        }


def import_subtitle_track_transcript(
    *,
    base_transcript: dict[str, Any] | None,
    subtitle_payload: dict[str, Any],
    subtitle_track_path: str | Path,
    source_format: str = "youtube-json3",
    language: str | None = None,
    provider: str = "youtube_subtitles",
    segment_review_status: str | None = None,
    reviewed_by: str | None = None,
    min_alignment_overlap_seconds: float = 0.05,
    episode_id: str | None = None,
    source_audio: dict[str, Any] | None = None,
    caption_kind: str = "detect",
) -> SubtitleTrackImportResult:
    """Build a transcript from subtitle track events and source-audio readback.

    The source-audio provenance comes from either an existing transcript
    (``base_transcript``; its segments are also used for alignment notes) or,
    when no STT transcript exists yet, from ``episode_id`` + ``source_audio``
    read from the material ledger. The second form lets an official subtitle
    track become the episode transcript without running STT first; alignment is
    then skipped (``alignment_mode="none"``).
    YouTube auto captions (ASR; detected from rolling ``aAppend`` events, or
    forced with ``caption_kind="auto"``) are shown as two rolling lines, so each
    event lasts until the line scrolls away and overlaps the next one. For them
    the end time is clipped to the next segment's start and bracketed sound tags
    ([音楽] etc.) are moved from the text into notes. Their segments default to
    ``unreviewed`` (manual tracks default to ``accepted``).
    It does not fetch media, call a provider, or approve production subtitles.
    """
    if caption_kind not in VALID_CAPTION_KINDS:
        raise SubtitleTrackImportError(
            "caption_kind must be one of " + ", ".join(sorted(VALID_CAPTION_KINDS))
        )
    if source_format not in SUPPORTED_SOURCE_FORMATS:
        raise SubtitleTrackImportError(
            f"unsupported subtitle source format: {source_format}"
        )
    resolved_kind = caption_kind
    if resolved_kind == "detect":
        resolved_kind = (
            "auto" if source_format == "youtube-json3" and _json3_is_rolling(subtitle_payload) else "manual"
        )
    if segment_review_status is None:
        segment_review_status = "unreviewed" if resolved_kind == "auto" else "accepted"
    if segment_review_status not in VALID_IMPORTED_SEGMENT_STATUSES:
        raise SubtitleTrackImportError(
            "segment_review_status must be one of "
            + ", ".join(sorted(VALID_IMPORTED_SEGMENT_STATUSES))
        )
    if min_alignment_overlap_seconds < 0:
        raise SubtitleTrackImportError("min_alignment_overlap_seconds must be non-negative")

    if base_transcript is not None:
        base_issues = validate_transcript(base_transcript)
        if base_issues:
            raise SubtitleTrackImportError(
                "base transcript invalid: "
                + ", ".join(f"{issue.code}@{issue.field}" for issue in base_issues)
            )
        alignment_mode = "base_transcript"
    else:
        if not episode_id or not isinstance(source_audio, dict) or not source_audio.get("path"):
            raise SubtitleTrackImportError(
                "either base_transcript or episode_id + source_audio readback is required"
            )
        alignment_mode = "none"

    if source_format == "youtube-json3":
        parsed_segments, skipped, parse_warnings = _parse_youtube_json3(
            subtitle_payload,
            segment_review_status=segment_review_status,
        )
    else:  # pragma: no cover - guarded above.
        raise SubtitleTrackImportError(f"unsupported subtitle source format: {source_format}")

    annotation_removed = 0
    end_clipped = 0
    if resolved_kind == "auto":
        parsed_segments, annotation_removed, dropped = _strip_caption_annotations(parsed_segments)
        skipped += dropped
        end_clipped = _clip_rolling_caption_ends(parsed_segments)

    if not parsed_segments:
        raise SubtitleTrackImportError("subtitle track did not contain importable text events")

    if base_transcript is not None:
        alignment = _annotate_alignment(
            parsed_segments,
            base_transcript.get("segments") or [],
            min_overlap_seconds=min_alignment_overlap_seconds,
        )
        source_audio = base_transcript.get("source_audio") or {}
        resolved_episode_id = str(base_transcript["episode_id"])
        default_language = str(base_transcript.get("language") or "ja")
        base_stt = base_transcript.get("stt") or {}
        base_segment_count: int | None = len(base_transcript.get("segments") or [])
    else:
        alignment = {"aligned_segment_count": 0, "unaligned_segment_count": 0}
        resolved_episode_id = str(episode_id)
        default_language = "ja"
        base_stt = {}
        base_segment_count = None
    overlapping_count = _annotate_overlaps(parsed_segments)
    subtitle_path = str(subtitle_track_path).replace("\\", "/")
    warnings = list(parse_warnings)
    warnings.append(
        "subtitle track import is a transcript alignment aid, not subtitle design or production acceptance"
    )
    if resolved_kind == "auto":
        warnings.append(
            f"auto caption (ASR) track: {end_clipped} segment end(s) clipped to the next start, "
            f"{annotation_removed} sound tag(s) moved to notes; segments start as "
            f"{segment_review_status!r} and need review"
        )
    if alignment_mode == "none":
        warnings.append(
            "no base transcript: source audio provenance read from material ledger; "
            "subtitle timing is not cross-checked against STT segments"
        )
    if alignment["unaligned_segment_count"]:
        warnings.append(
            f"{alignment['unaligned_segment_count']} imported subtitle segment(s) did not align "
            "to the base transcript above the overlap threshold"
        )
    if overlapping_count:
        warnings.append(
            f"{overlapping_count} imported subtitle segment(s) overlap prior subtitle timing; "
            "downstream use remains diagnostic"
        )

    transcript = build_transcript(
        resolved_episode_id,
        source_audio_path=str(source_audio.get("path") or ""),
        material_id=source_audio.get("material_id"),
        source_audio_sha256=source_audio.get("sha256"),
        source_audio_duration_seconds=source_audio.get("duration_seconds"),
        source_audio_sample_rate_hz=source_audio.get("sample_rate_hz"),
        source_audio_channels=source_audio.get("channels"),
        language=language or default_language,
        stt_engine="subtitle_track",
        stt_provider=provider,
        stt_engine_version=source_format,
        stt_model=subtitle_path,
        stt_params={
            "source_format": source_format,
            "subtitle_track_path": subtitle_path,
            "alignment_mode": alignment_mode,
            "caption_kind": resolved_kind,
            "end_clipped_count": end_clipped,
            "annotation_removed_count": annotation_removed,
            "base_transcript_engine": base_stt.get("engine"),
            "base_transcript_provider": base_stt.get("provider"),
            "base_transcript_segment_count": base_segment_count,
            "min_alignment_overlap_seconds": min_alignment_overlap_seconds,
        },
        stt_warnings=warnings,
        segments=parsed_segments,
        real_transcript=True,
    )
    transcript["review"] = {
        "status": "needs_review",
        "reviewed_by": reviewed_by.strip() if isinstance(reviewed_by, str) and reviewed_by.strip() else None,
        "reviewed_at": None,
        "notes": [
            "Imported from subtitle track; transcript remains needs_review.",
            "Imported subtitle timing/text is diagnostic until production subtitle acceptance.",
        ],
    }
    issues = validate_transcript(transcript)
    return SubtitleTrackImportResult(
        transcript=transcript,
        imported_segment_count=len(parsed_segments),
        skipped_event_count=skipped,
        aligned_segment_count=alignment["aligned_segment_count"],
        unaligned_segment_count=alignment["unaligned_segment_count"],
        overlapping_segment_count=overlapping_count,
        source_format=source_format,
        schema_issues=issues,
        warnings=warnings,
        alignment_mode=alignment_mode,
        caption_kind=resolved_kind,
        end_clipped_count=end_clipped,
        annotation_removed_count=annotation_removed,
    )


def _json3_is_rolling(payload: dict[str, Any]) -> bool:
    """YouTube auto captions append line breaks as separate ``aAppend`` events."""
    events = payload.get("events")
    if not isinstance(events, list):
        return False
    return any(isinstance(e, dict) and e.get("aAppend") for e in events)


def _strip_caption_annotations(
    segments: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int, int]:
    kept: list[dict[str, Any]] = []
    removed = 0
    dropped = 0
    for segment in segments:
        tags = _CAPTION_ANNOTATION_RE.findall(segment["text"])
        if not tags:
            kept.append(segment)
            continue
        removed += len(tags)
        text = re.sub(r"\s+", " ", _CAPTION_ANNOTATION_RE.sub(" ", segment["text"])).strip()
        if not text:
            dropped += 1
            continue
        segment["text"] = text
        segment["notes"].append("removed_caption_annotations=" + "".join(tags))
        kept.append(segment)
    for index, segment in enumerate(kept, start=1):
        segment["id"] = f"seg_{index:06d}"
    return kept, removed, dropped


def _clip_rolling_caption_ends(segments: list[dict[str, Any]]) -> int:
    clipped = 0
    for current, following in zip(segments, segments[1:]):
        start = float(current["start_seconds"])
        end = float(current["end_seconds"])
        next_start = float(following["start_seconds"])
        if start < next_start < end:
            current["end_seconds"] = round(next_start, 6)
            current["notes"].append(f"end_clipped_from={end:.3f}")
            clipped += 1
    return clipped


def _parse_youtube_json3(
    payload: dict[str, Any],
    *,
    segment_review_status: str,
) -> tuple[list[dict[str, Any]], int, list[str]]:
    events = payload.get("events")
    if not isinstance(events, list):
        raise SubtitleTrackImportError("youtube-json3 payload must contain events[]")

    segments: list[dict[str, Any]] = []
    skipped = 0
    warnings: list[str] = []
    for event_index, event in enumerate(events, start=1):
        if not isinstance(event, dict):
            skipped += 1
            continue
        text = _clean_json3_text(event.get("segs"))
        if not text:
            skipped += 1
            continue
        start_ms = event.get("tStartMs")
        duration_ms = event.get("dDurationMs")
        if not isinstance(start_ms, (int, float)) or not isinstance(duration_ms, (int, float)):
            skipped += 1
            warnings.append(f"skipped subtitle event {event_index}: missing numeric timing")
            continue
        start_seconds = float(start_ms) / 1000.0
        end_seconds = start_seconds + float(duration_ms) / 1000.0
        if start_seconds < 0 or end_seconds <= start_seconds:
            skipped += 1
            warnings.append(f"skipped subtitle event {event_index}: invalid timing")
            continue
        segments.append(
            {
                "id": f"seg_{len(segments) + 1:06d}",
                "start_seconds": round(start_seconds, 6),
                "end_seconds": round(end_seconds, 6),
                "text": text,
                "confidence": None,
                "speaker": None,
                "review_status": segment_review_status,
                "notes": [f"imported from youtube-json3 subtitle event {event_index}"],
            }
        )
    return segments, skipped, warnings


def _clean_json3_text(segs: Any) -> str:
    if not isinstance(segs, list):
        return ""
    text = "".join(
        str(seg.get("utf8", ""))
        for seg in segs
        if isinstance(seg, dict) and seg.get("utf8") is not None
    )
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n+ *", " ", text)
    return text.strip()


def _annotate_alignment(
    imported_segments: list[dict[str, Any]],
    base_segments: list[Any],
    *,
    min_overlap_seconds: float,
) -> dict[str, int]:
    valid_base = [
        segment
        for segment in base_segments
        if isinstance(segment, dict)
        and isinstance(segment.get("start_seconds"), (int, float))
        and isinstance(segment.get("end_seconds"), (int, float))
        and segment.get("id")
    ]
    aligned = 0
    unaligned = 0
    for segment in imported_segments:
        best_segment: dict[str, Any] | None = None
        best_overlap = 0.0
        start = float(segment["start_seconds"])
        end = float(segment["end_seconds"])
        for base in valid_base:
            overlap = _overlap_seconds(
                start,
                end,
                float(base["start_seconds"]),
                float(base["end_seconds"]),
            )
            if overlap > best_overlap:
                best_overlap = overlap
                best_segment = base
        if best_segment is not None and best_overlap >= min_overlap_seconds:
            aligned += 1
            segment["notes"].append(
                f"aligned_base_segment_id={best_segment['id']} overlap_seconds={best_overlap:.3f}"
            )
        else:
            unaligned += 1
            segment["notes"].append(
                f"no_base_segment_overlap_above={min_overlap_seconds:.3f}s"
            )
    return {"aligned_segment_count": aligned, "unaligned_segment_count": unaligned}


def _annotate_overlaps(imported_segments: list[dict[str, Any]]) -> int:
    previous_end: float | None = None
    overlapping = 0
    for segment in imported_segments:
        start = float(segment["start_seconds"])
        end = float(segment["end_seconds"])
        if previous_end is not None and start < previous_end:
            overlapping += 1
            segment["notes"].append("overlaps_previous_imported_subtitle_segment")
        previous_end = max(previous_end if previous_end is not None else end, end)
    return overlapping


def _overlap_seconds(start_a: float, end_a: float, start_b: float, end_b: float) -> float:
    return max(0.0, min(end_a, end_b) - max(start_a, start_b))


def _segment_review_counts(transcript: dict[str, Any]) -> dict[str, int]:
    counts = {
        "unreviewed_count": 0,
        "accepted_count": 0,
        "needs_fix_count": 0,
        "rejected_count": 0,
        "unknown_count": 0,
    }
    for segment in transcript.get("segments") or []:
        status = segment.get("review_status") if isinstance(segment, dict) else None
        key = f"{status}_count"
        if key in counts:
            counts[key] += 1
        else:
            counts["unknown_count"] += 1
    return counts
