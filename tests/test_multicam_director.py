"""ED-14: sync-multicam and build-multicam-director on synthetic recordings."""

from __future__ import annotations

import json
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from src.integrations.render import multicam_director as md
from src.integrations.render.multicam_judgment import judge_multicam
from src.pipeline import multicam_sync as ms
from src.pipeline.editorial_decision import editorial_subjects
from tests.test_multicam_sync import _bursts, _Track

FFMPEG = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(not FFMPEG or not shutil.which("ffprobe"), reason="ffmpeg/ffprobe required")

DURATION = 90.0
OFFSET_B = 6.24  # b started 6.24 s after a
THRESHOLDS = ms.SyncThresholds(window_seconds=25.0, search_seconds=12.0, window_count=3)


def _recording(root: Path, name: str, track: _Track, color: str) -> Path:
    wav_path = root / f"{name}.wav"
    samples = track.read(0.0, DURATION)
    with wave.open(str(wav_path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(ms.SAMPLE_RATE)
        handle.writeframes(samples.tobytes())
    media = root / f"{name}.mp4"
    subprocess.run(
        [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c={color}:s=640x360:r=30:d={DURATION}",
            "-i", str(wav_path), "-shortest",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-ar", "48000", str(media),
        ],
        check=True,
    )
    return media


@pytest.fixture()
def recordings(tmp_path: Path) -> dict:
    shared = _bursts(21, DURATION + 30, 2.0)
    a = _Track(shared, _bursts(22, DURATION, 0.6), offset=0.0, gain=1.0, duration=DURATION, hiss=200)
    b = _Track(shared, _bursts(23, DURATION, 0.6), offset=OFFSET_B, gain=0.5, duration=DURATION, hiss=500)
    _recording(tmp_path, "okayu", a, "0x6A4C93")
    _recording(tmp_path, "subaru", b, "0xD9A441")
    sources = {
        "schema_version": md.SOURCES_SCHEMA,
        "event": {"title": "fixture event"},
        "reference_source_id": "okayu",
        "sources": [
            {"source_id": "okayu", "label": "A視点", "media_path": "okayu.mp4", "start_hint_epoch": 100.0},
            {"source_id": "subaru", "label": "B視点", "media_path": "subaru.mp4", "start_hint_epoch": 106.0},
        ],
    }
    (tmp_path / "sources.json").write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")
    return {"root": tmp_path}


def _plan(root: Path, sync_path: Path, segments: list[dict]) -> Path:
    plan = {
        "schema_version": md.PLAN_SCHEMA,
        "artifact_id": "clip-ed14-fixture-multicam-v1-001",
        "title": "fixture",
        "sync_sha256": md.sha256_file(sync_path),
        "segments": segments,
    }
    path = root / "plan.json"
    path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return path


def test_sync_then_render_binds_editorial_subjects(recordings):
    root = recordings["root"]
    sync_path = root / "sync.json"
    result = md.sync_multicam(
        sources_path=root / "sources.json", output_path=sync_path, base_dir=root, thresholds=THRESHOLDS
    )
    assert result["status"] == "aligned"
    subaru = next(s for s in result["sources"] if s["source_id"] == "subaru")
    assert subaru["offset_seconds"] == pytest.approx(OFFSET_B, abs=0.04)
    assert len(subaru["media_sha256"]) == 64

    plan = _plan(
        root,
        sync_path,
        [
            {"segment_id": "s1", "event_in_seconds": 20.0, "event_out_seconds": 23.0, "view": "okayu"},
            {"segment_id": "s2", "event_in_seconds": 23.0, "event_out_seconds": 26.5, "view": "subaru", "audio": "okayu"},
            {"segment_id": "s3", "event_in_seconds": 26.5, "event_out_seconds": 29.0, "view": "subaru"},
        ],
    )
    out = root / "candidate"
    built = md.build_multicam_director(plan_path=plan, sync_path=sync_path, output_dir=out, base_dir=root)
    assert built["duration_seconds"] == pytest.approx(9.0)
    assert built["view_switch_count"] == 1

    manifest = json.loads((out / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["checks"] == {"resolution": True, "has_audio": True, "duration": True}
    assert manifest["capability_boundaries"]["human_editorial_acceptance"] is False
    timeline = json.loads((out / "timeline_ir.json").read_text(encoding="utf-8"))
    s2 = timeline["segments"][1]
    assert s2["view_timing"]["source_in_seconds"] == pytest.approx(23.0 - subaru["offset_seconds"], abs=0.001)
    assert s2["audio_timing"]["source_in_seconds"] == pytest.approx(23.0)

    subjects = editorial_subjects(out)
    roles = {role for role, _ in subjects["subjects"]}
    assert {"artifact", "manifest", "timeline"} <= roles
    assert subjects["expected_sha256"]["artifact"] == built["final_video_sha256"]
    assert not (root / "candidate.staging").exists()

    judgment = judge_multicam(out)
    assert judgment["criteria"]["technical"]["result"] == "pass", judgment
    assert judgment["criteria"]["sync"]["result"] == "pass", judgment
    assert judgment["verdict"] == "reject"  # The real builder's 9-second fixture is too short.


def test_existing_outputs_are_never_overwritten(recordings):
    root = recordings["root"]
    sync_path = root / "sync.json"
    sync_path.write_text("{}", encoding="utf-8")
    with pytest.raises(md.MulticamDirectorError) as excinfo:
        md.sync_multicam(sources_path=root / "sources.json", output_path=sync_path, base_dir=root)
    assert excinfo.value.stage == "output"


def _fake_sync(offset_b: float = 5.0, status_b: str = "aligned") -> dict:
    return {
        "schema_version": ms.SCHEMA_VERSION,
        "reference_source_id": "a",
        "sources": [
            {"source_id": "a", "status": "reference", "offset_seconds": 0.0, "duration_seconds": 100.0, "label": "A視点"},
            {"source_id": "b", "status": status_b, "offset_seconds": offset_b, "duration_seconds": 100.0},
        ],
    }


def _fake_plan(segments: list[dict]) -> dict:
    return {"schema_version": md.PLAN_SCHEMA, "artifact_id": "clip-ed14-x-v1-001", "segments": segments}


def test_plan_rejects_overlap_unaligned_and_out_of_range():
    overlap = [
        {"segment_id": "1", "event_in_seconds": 10, "event_out_seconds": 15, "view": "a"},
        {"segment_id": "2", "event_in_seconds": 14, "event_out_seconds": 18, "view": "b"},
    ]
    with pytest.raises(md.MulticamDirectorError, match="overlaps"):
        md.validate_plan(_fake_plan(overlap), _fake_sync())

    one = [{"segment_id": "1", "event_in_seconds": 10, "event_out_seconds": 15, "view": "b"}]
    with pytest.raises(md.MulticamDirectorError, match="not aligned"):
        md.validate_plan(_fake_plan(one), _fake_sync(status_b="inconsistent"))

    early = [{"segment_id": "1", "event_in_seconds": 2, "event_out_seconds": 6, "view": "b"}]
    with pytest.raises(md.MulticamDirectorError, match="needs -3.00"):
        md.validate_plan(_fake_plan(early), _fake_sync(offset_b=5.0))


def test_plan_maps_event_time_through_offsets():
    segments = md.validate_plan(
        _fake_plan([{"segment_id": "1", "event_in_seconds": 10, "event_out_seconds": 15, "view": "b", "audio": "a"}]),
        _fake_sync(offset_b=5.0),
    )
    assert segments[0]["view_timing"] == {"source_in_seconds": 5.0, "source_out_seconds": 10.0}
    assert segments[0]["audio_timing"] == {"source_in_seconds": 10.0, "source_out_seconds": 15.0}
    assert segments[0]["label"] == "b"


def test_label_ass_escapes_override_braces():
    text = md.render_label_ass(
        [{"label": "{\\b1}X視点", "output_in_seconds": 0.0, "output_out_seconds": 61.5}], "Yu Gothic UI"
    )
    assert "Dialogue: 0,0:00:00.00,0:01:01.50,PovLabel,,0,0,0,,(\\b1)X視点" in text


def test_label_style_applies_margins_alignment_and_rejects_bad_values():
    style = md.parse_label_style(
        {"label_style": {"font_family": "Meiryo", "font_size": 38, "alignment": 7, "margin_l": 360, "margin_r": 40, "margin_v": 14}}
    )
    assert style == {
        "font_family": "Meiryo",
        "font_size": 38,
        "alignment": 7,
        "margin_l": 360,
        "margin_r": 40,
        "margin_v": 14,
    }
    text = md.render_label_ass(
        [{"label": "大空スバル視点", "output_in_seconds": 0.0, "output_out_seconds": 5.0}],
        style["font_family"],
        font_size=style["font_size"],
        alignment=style["alignment"],
        margin_l=style["margin_l"],
        margin_r=style["margin_r"],
        margin_v=style["margin_v"],
    )
    assert "Style: PovLabel,Meiryo,38," in text
    assert ",7,360,40,14,1" in text

    with pytest.raises(md.MulticamDirectorError, match="label_style.alignment"):
        md.parse_label_style({"label_style": {"alignment": 0}})
    with pytest.raises(md.MulticamDirectorError, match="label_style.margin_l"):
        md.parse_label_style({"label_style": {"margin_l": -1}})
