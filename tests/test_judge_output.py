"""judge-output: measured verdict, no person needed to proceed."""

from __future__ import annotations

import json
from pathlib import Path

from src.cli import judge_output as jo


def _episode(tmp_path: Path, uses: list[tuple[float, float]], section_start: float = 7000.0) -> Path:
    ep = tmp_path / "ep"
    out = ep / "renders" / "o1"
    out.mkdir(parents=True)
    t, rows = 0.0, []
    for a, b in uses:
        rows.append({"use_id": f"u{len(rows)}", "source_start": a, "source_end": b, "output_start": t, "output_end": t + b - a})
        t += b - a
    (out / "render_receipt.json").write_text(json.dumps({"status": "succeeded", "probe": {"duration": t, "has_video": True, "has_audio": True},
                                                          "timeline": {"uses": rows, "output_duration": t}}), encoding="utf-8")
    side = ep / "materials" / "src_video_x"
    side.mkdir(parents=True)
    (side / "sidecar.json").write_text(json.dumps({"fetch": {"download_section": f"*{section_start}-{section_start + 600}"}}), encoding="utf-8")
    (ep / "transcript.json").write_text(json.dumps({"segments": [{"start_seconds": 0, "end_seconds": 600}]}), encoding="utf-8")
    return ep


REF = {"clip": {"duration": 300}, "decision": {"source_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA",
                                                "scenes": [{"clip_start": 0, "clip_end": 120, "stream_start": 7100.0, "stream_end": 7220.0}]}}


def test_output_inside_the_clips_scenes_is_accepted(tmp_path: Path) -> None:
    result = jo.judge(_episode(tmp_path, [(100.0, 220.0)]), "o1", REF, source_video_id="AAAAAAAAAAA")
    assert result["verdict"] == "accept", result
    assert result["criteria"]["clip_alignment"]["share"] == 1.0


def test_output_from_another_part_of_the_stream_is_rejected(tmp_path: Path) -> None:
    result = jo.judge(_episode(tmp_path, [(100.0, 220.0)], section_start=1500.0), "o1", REF, source_video_id="AAAAAAAAAAA")
    assert result["verdict"] == "reject"
    assert result["criteria"]["clip_alignment"]["share"] == 0.0


def test_without_a_reference_the_verdict_is_reject_not_a_guess(tmp_path: Path) -> None:
    result = jo.judge(_episode(tmp_path, [(100.0, 220.0)]), "o1", None)
    assert result["verdict"] == "reject" and "clip_alignment not measured" in result["reason"]
