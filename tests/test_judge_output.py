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
from src.pipeline import episode_selection, use_timeline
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
    assert result["edit_verdict"]["criteria"]["edited"]["result"] == "fail"
    assert result["edit_verdict"]["verdict"] == "reject"


@pytest.mark.parametrize("complete", [True, False])
def test_edit_uses_bound_plan_and_rendered_caption_checks(tmp_path: Path, complete: bool) -> None:
    ranges = [(100, 120), (130, 150), (155, 175), (185, 205)]
    roles = ["setup", "reaction", "reply", "afterglow" if complete else "reply"]
    ep = _episode(tmp_path, ranges)
    plan = {"segments": [{"role": role, "source_range": pair} for role, pair in zip(roles, ranges)]}
    episode_selection._write_doc(ep, {
        "schema_version": episode_selection.SCHEMA_VERSION, "current_version": "later",
        "versions": [{"version_id": "bound", "edit": {"op": "apply_plan", "plan": plan}},
                     {"version_id": "later"}],
        "outputs": [{"output_id": "o1", "selection_version": "bound"}],
    })
    path = ep / "renders/o1/render_receipt.json"
    receipt = json.loads(path.read_text(encoding="utf-8"))
    subs = [{"id": str(a), "start_seconds": a, "end_seconds": b} for a, b in ranges]
    if not complete:
        subs[0]["end_seconds"] = 121
        subs.append({"id": "overlap", "start_seconds": 135, "end_seconds": 140})
    receipt["subtitles"] = {"checks": use_timeline.map_subtitles(receipt["timeline"], subs)["checks"]}
    path.write_text(json.dumps(receipt), encoding="utf-8")
    result = jo.judge(ep, "o1", REF)
    assert result["verdict"] == "accept"
    edit = result["edit_verdict"]
    assert edit["verdict"] == ("not_measured" if complete else "reject")
    checks = edit["criteria"]
    assert {k: v["result"] for k, v in checks.items()} == {
        "edited": "pass", "order": "pass", "speech_cut": "not_measured",
        "subtitle_integrity": "pass" if complete else "fail", "roles": "pass" if complete else "fail",
    }
    assert checks["roles"]["missing_roles"] == ([] if complete else ["afterglow"])
    assert checks["subtitle_integrity"]["partial_count"] == (0 if complete else 1)
    assert checks["subtitle_integrity"]["output_overlap_count"] == (0 if complete else 1)


@pytest.mark.parametrize(("ranges", "edited", "order"), [
    ([(100, 150), (150, 200)], "fail", "pass"),
    ([(160, 200), (100, 150)], "pass", "fail"),
    ([(100, 160), (150, 200)], "pass", "fail"),
])
def test_edit_continuity_and_order_are_independent(tmp_path, ranges, edited, order):
    checks = jo.judge(_episode(tmp_path, ranges), "o1", REF)["edit_verdict"]["criteria"]
    assert checks["edited"]["result"] == edited
    assert checks["order"]["result"] == order
    assert checks["roles"]["result"] == checks["subtitle_integrity"]["result"] == "not_measured"


def test_speech_cut_measures_both_sides_without_scoring(tmp_path):
    ep = _episode(tmp_path, [(100, 110), (110, 120), (130, 150), (155, 190)])
    spans = [(100, 121.25), (121.25, 130), (130, 150), (150, 154), (157, 190)]
    (ep / "transcript.json").write_text(json.dumps({"segments": [
        {"start_seconds": a, "end_seconds": b} for a, b in spans
    ]}), encoding="utf-8")
    result = jo.judge(ep, "o1", REF)
    assert result["verdict"] == "accept"
    edit = result["edit_verdict"]
    assert edit["verdict"] == "not_measured"
    speech = edit["criteria"]["speech_cut"]
    assert speech["result"] == "not_measured" and speech["mid_speech_count"] == 1
    first, second = speech["cuts"]
    assert first["output_seconds"] == 20 and first["mid_speech"] is True
    assert first["outgoing"] == {"source_seconds": 120, "mid_speech": True, "nearest_boundary_seconds": 1.25}
    assert first["incoming"] == {"source_seconds": 130, "mid_speech": False, "nearest_boundary_seconds": 0}
    assert second["mid_speech"] is False
    assert second["outgoing"]["nearest_boundary_seconds"] == 0
    assert second["incoming"]["nearest_boundary_seconds"] == 1
    assert speech["opening"]["source_seconds"] == 100 and speech["closing"]["source_seconds"] == 190


def test_missing_transcript_does_not_imply_zero_mid_speech_cuts(tmp_path):
    ep = _episode(tmp_path, [(100, 140), (150, 190)])
    (ep / "transcript.json").unlink()
    result = jo.judge(ep, "o1", REF)
    assert result["verdict"] == "accept"
    assert result["edit_verdict"]["criteria"]["speech_cut"] == {
        "result": "not_measured", "why": "no transcript segments"}


def test_production_caption_checks_detect_zero_length(tmp_path):
    checks = {"output_overlap_count": 0, "zero_length_count": 1, "state_counts": {"whole": 1}}
    (tmp_path / "caption_readback.json").write_text(json.dumps({"checks": checks}), encoding="utf-8")
    assert jo._subtitle_integrity(tmp_path, {"production_render_receipt": "receipt.json"})["result"] == "fail"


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
