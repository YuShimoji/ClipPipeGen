"""ED-09b: transcript review TSV export / import."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from src.cli import export_transcript_review, review_transcript
from src.pipeline.transcript import TranscriptReviewError, build_transcript, save_transcript
from src.pipeline.transcript_review_tsv import ENCODING, export_review_tsv, read_review_tsv, tsv_to_patch


def _transcript(tmp_path: Path) -> Path:
    transcript = build_transcript(
        "ep_tsv",
        source_audio_path="episodes/ep_tsv/a.wav",
        language="ja",
        stt_engine="fake",
        segments=[
            {"start_seconds": 0.0, "end_seconds": 1.5, "text": "こんにちわ", "confidence": 0.61},
            {"start_seconds": 1.5, "end_seconds": 3.0, "text": "今日は\tタブ入り", "confidence": None},
            {"start_seconds": 63.25, "end_seconds": 65.0, "text": "そのまま"},
        ],
    )
    transcript["segments"][2]["notes"] = ["a|b", "end_clipped_from=66.0"]
    path = tmp_path / "transcript.json"
    save_transcript(transcript, path)
    return path


def _edit(path: Path, edits: dict[str, dict[str, str]]) -> None:
    rows = read_review_tsv(path)
    for row in rows:
        row.update(edits.get(row["id"], {}))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), dialect="excel-tab", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_bytes(buffer.getvalue().encode(ENCODING))


def test_export_has_bom_clock_times_and_round_trips_without_changes(tmp_path):
    t_path = _transcript(tmp_path)
    tsv = tmp_path / "review.tsv"
    assert export_transcript_review.run(["--transcript", str(t_path), "--output", str(tsv)]) == 0
    raw = tsv.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = read_review_tsv(tsv)
    assert [r["start"] for r in rows] == ["00:00.000", "00:01.500", "01:03.250"]
    assert rows[1]["text"] == "今日は\tタブ入り"
    transcript = json.loads(t_path.read_text(encoding="utf-8"))
    patch, warnings = tsv_to_patch(transcript, rows)
    assert patch["segments"] == [] and warnings == []
    assert export_transcript_review.run(["--transcript", str(t_path), "--output", str(tsv)]) == 1


def test_corrections_status_and_notes_apply_through_review_transcript(tmp_path, capsys):
    t_path = _transcript(tmp_path)
    tsv = tmp_path / "review.tsv"
    export_transcript_review.run(["--transcript", str(t_path), "--output", str(tsv)])
    ids = [r["id"] for r in read_review_tsv(tsv)]
    _edit(tsv, {
        ids[0]: {"corrected_text": "こんにちは"},
        ids[1]: {"review_status": "rejected", "notes": "雑音"},
    })
    capsys.readouterr()
    assert review_transcript.run(["--transcript", str(t_path), "--tsv", str(tsv), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tsv_segment_patches"] == 2
    segments = json.loads(t_path.read_text(encoding="utf-8"))["segments"]
    assert segments[0]["text"] == "こんにちは" and segments[0]["review_status"] == "accepted"
    assert segments[1]["review_status"] == "rejected" and segments[1]["notes"] == ["雑音"]
    assert segments[2]["notes"] == ["a|b", "end_clipped_from=66.0"]


def test_stale_or_invalid_tsv_is_rejected(tmp_path):
    t_path = _transcript(tmp_path)
    tsv = tmp_path / "review.tsv"
    export_review_tsv(json.loads(t_path.read_text(encoding="utf-8")), tsv)
    ids = [r["id"] for r in read_review_tsv(tsv)]
    transcript = json.loads(t_path.read_text(encoding="utf-8"))
    _edit(tsv, {ids[0]: {"text": "書き換えた原文"}})
    with pytest.raises(TranscriptReviewError, match="changed since export"):
        tsv_to_patch(transcript, read_review_tsv(tsv))
    export_review_tsv(transcript, tsv)
    _edit(tsv, {ids[0]: {"review_status": "ok"}})
    with pytest.raises(TranscriptReviewError, match="must be one of"):
        tsv_to_patch(transcript, read_review_tsv(tsv))
    assert review_transcript.run(["--transcript", str(t_path), "--tsv", str(tsv)]) == 1


def test_status_filter(tmp_path):
    t_path = _transcript(tmp_path)
    tsv = tmp_path / "only.tsv"
    assert export_transcript_review.run(
        ["--transcript", str(t_path), "--output", str(tsv), "--status", "needs_fix"]
    ) == 0
    assert read_review_tsv(tsv) == []
