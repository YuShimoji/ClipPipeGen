"""judge-output: measured verdict, no person needed to proceed."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src.cli import judge_output as jo
from src.integrations.render import multicam_director as md
from src.pipeline.multicam_sync import SCHEMA_VERSION as SYNC_SCHEMA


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


@pytest.fixture
def multicam_artifact(tmp_path: Path) -> Path:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg/ffprobe required")
    video = tmp_path / "final.mp4"
    subprocess.run([
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=size=1920x1080:rate=1",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=8000",
        "-t", "60", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(video),
    ], check=True)
    return tmp_path


@pytest.mark.parametrize(("second_audio", "continuity", "verdict"), [
    (None, "fail", "reject"),  # Omitted audio follows the second camera.
    ("a", "pass", "accept"),
])
def test_multicam_cli_judges_30_second_audio_switch_vs_fixed_owner(
    multicam_artifact: Path, second_audio: str | None, continuity: str, verdict: str,
) -> None:
    folder = multicam_artifact
    sync_path = folder / "sync.json"
    sync = {
        "schema_version": SYNC_SCHEMA,
        "reference_source_id": "a",
        "status": "not_aligned",  # An unused camera does not affect the decision.
        "sources": [
            {"source_id": "a", "status": "reference"},
            {"source_id": "b", "status": "aligned"},
            {"source_id": "unused", "status": "inconsistent"},
        ],
    }
    sync_path.write_text(json.dumps(sync), encoding="utf-8")
    plan = {
        "schema_version": md.PLAN_SCHEMA,
        "artifact_id": "clip-multicam-fixture-v1-001",
        "sync_sha256": md.sha256_file(sync_path),
        "segments": [
            {"segment_id": "s1", "event_in_seconds": 0, "event_out_seconds": 30, "view": "a", "audio": "a"},
            {"segment_id": "s2", "event_in_seconds": 40, "event_out_seconds": 70, "view": "b"},
        ],
    }
    if second_audio is not None:
        plan["segments"][1]["audio"] = second_audio
    plan_path = folder / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    manifest = {
        "schema_version": md.MANIFEST_SCHEMA,
        "artifact_id": plan["artifact_id"],
        "checks": {"resolution": True, "has_audio": True, "duration": True},
        "final_video": {"path": "final.mp4", "sha256": md.sha256_file(folder / "final.mp4")},
        "payloads": [{"path": path.name, "sha256": md.sha256_file(path)} for path in (plan_path, sync_path)],
    }
    (folder / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "src.cli.main", "judge-output", "--multicam-artifact", str(folder)],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    result = json.loads(completed.stdout)
    assert result["verdict"] == verdict, result
    criteria = result["criteria"]
    assert {name: criterion["result"] for name, criterion in criteria.items()} == {
        "technical": "pass", "sync": "pass", "audio_continuity": continuity, "length": "pass",
        "clip_alignment": "not_applicable", "speech_density": "not_applicable",
    }
    assert criteria["audio_continuity"]["shortest_seconds"] == (60.0 if second_audio else 30.0)
    saved = json.loads(Path(result.pop("path")).read_text(encoding="utf-8"))
    assert saved == result
