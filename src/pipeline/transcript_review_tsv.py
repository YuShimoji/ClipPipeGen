"""ED-09b: transcript review as a spreadsheet-friendly TSV.

`export_review_tsv` writes one row per segment (UTF-8 with BOM so Excel and
other spreadsheet apps open Japanese correctly). A reviewer fills
`corrected_text`, changes `review_status`, or edits `notes` (list items joined by ` | `). `tsv_to_patch`
turns the edited file into the ED-09 v1 patch, so the same validation in
`apply_review_patch` applies. Timing and provenance stay read-only.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Iterable

from src.pipeline.transcript import SCHEMA_VERSION, VALID_SEGMENT_REVIEW_STATUSES, TranscriptReviewError

COLUMNS = ("id", "start", "end", "review_status", "confidence", "text", "corrected_text", "notes")
ENCODING = "utf-8-sig"
NOTES_SEPARATOR = " | "


def _notes_text(notes: Any) -> str:
    if isinstance(notes, list):
        return NOTES_SEPARATOR.join(str(n) for n in notes)
    return str(notes or "")


def _notes_list(text: str) -> list[str]:
    return [part.strip() for part in text.split(NOTES_SEPARATOR.strip()) if part.strip()]


def _clock(seconds: Any) -> str:
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return ""
    minutes, rest = divmod(value, 60)
    hours, minutes = divmod(int(minutes), 60)
    return f"{hours:d}:{minutes:02d}:{rest:06.3f}" if hours else f"{minutes:02d}:{rest:06.3f}"


def export_rows(transcript: dict[str, Any], *, statuses: Iterable[str] | None = None) -> list[dict[str, str]]:
    wanted = set(statuses) if statuses else None
    rows = []
    for segment in transcript.get("segments") or []:
        if not isinstance(segment, dict):
            continue
        status = str(segment.get("review_status") or "unreviewed")
        if wanted is not None and status not in wanted:
            continue
        confidence = segment.get("confidence")
        rows.append(
            {
                "id": str(segment.get("id") or ""),
                "start": _clock(segment.get("start_seconds")),
                "end": _clock(segment.get("end_seconds")),
                "review_status": status,
                "confidence": "" if confidence is None else f"{float(confidence):.2f}",
                "text": str(segment.get("text") or ""),
                "corrected_text": "",
                "notes": _notes_text(segment.get("notes")),
            }
        )
    return rows


def export_review_tsv(transcript: dict[str, Any], path: Path, *, statuses: Iterable[str] | None = None) -> int:
    rows = export_rows(transcript, statuses=statuses)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, dialect="excel-tab", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buffer.getvalue().encode(ENCODING))
    return len(rows)


def read_review_tsv(path: Path) -> list[dict[str, str]]:
    text = path.read_bytes().decode(ENCODING)
    reader = csv.DictReader(io.StringIO(text), dialect="excel-tab")
    missing = [column for column in ("id", "review_status", "text", "corrected_text", "notes") if column not in (reader.fieldnames or [])]
    if missing:
        raise TranscriptReviewError(f"review TSV is missing column(s): {', '.join(missing)}")
    return [dict(row) for row in reader]


def tsv_to_patch(transcript: dict[str, Any], rows: list[dict[str, str]]) -> tuple[dict[str, Any], list[str]]:
    """Build an ED-09 v1 patch from edited rows; returns (patch, warnings)."""

    current = {
        str(segment.get("id")): segment
        for segment in transcript.get("segments") or []
        if isinstance(segment, dict) and segment.get("id")
    }
    patches: list[dict[str, Any]] = []
    warnings: list[str] = []
    for line_number, row in enumerate(rows, start=2):
        segment_id = (row.get("id") or "").strip()
        if not segment_id:
            continue
        segment = current.get(segment_id)
        if segment is None:
            raise TranscriptReviewError(f"TSV line {line_number}: unknown segment id {segment_id}")
        exported_text = row.get("text") or ""
        if exported_text != str(segment.get("text") or ""):
            raise TranscriptReviewError(
                f"TSV line {line_number}: text of {segment_id} changed since export; "
                "put corrections in corrected_text and re-export if the transcript changed"
            )
        entry: dict[str, Any] = {"id": segment_id}
        corrected = (row.get("corrected_text") or "").strip()
        if corrected and corrected != segment.get("text"):
            entry["text"] = corrected
        status = (row.get("review_status") or "").strip()
        if status and status != segment.get("review_status"):
            if status not in VALID_SEGMENT_REVIEW_STATUSES:
                raise TranscriptReviewError(
                    f"TSV line {line_number}: review_status {status!r} must be one of "
                    f"{sorted(VALID_SEGMENT_REVIEW_STATUSES)}"
                )
            entry["review_status"] = status
        elif corrected and "text" in entry and segment.get("review_status") in ("unreviewed", "needs_fix"):
            entry["review_status"] = "accepted"
            warnings.append(f"{segment_id}: corrected_text given, review_status set to accepted")
        notes = _notes_list(row.get("notes") or "")
        # compare through the same join/split so notes that contain "|" do not look edited
        if notes != _notes_list(_notes_text(segment.get("notes"))):
            entry["notes"] = notes
        if len(entry) > 1:
            patches.append(entry)
    return {"schema_version": SCHEMA_VERSION, "segments": patches}, warnings
