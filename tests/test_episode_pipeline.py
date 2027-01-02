"""End-to-end stage readback in status-episode (SH-02L extension)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from src.pipeline.episode_status import build_episode_status

REPO_ROOT = Path(__file__).resolve().parent.parent

STAGE_IDS = [
    "rights",
    "source_media",
    "transcript",
    "cuts",
    "context_check",
    "subtitles",
    "render",
    "nle_export",
    "thumbnail",
    "publish_draft",
    "upload_receipt",
]


def _stages(status: dict) -> dict[str, dict]:
    return {s["id"]: s for s in status["pipeline"]["stages"]}


def _write_ledger(ep_dir: Path, file_path: str) -> None:
    ledger = {
        "schema_version": "v1",
        "episode_id": ep_dir.name,
        "materials": [
            {"id": "src_video_x", "kind": "source_video", "file_path": file_path},
        ],
    }
    (ep_dir / "material_ledger.json").write_text(json.dumps(ledger), encoding="utf-8")


def test_empty_episode_reports_every_stage_missing_in_order(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep_empty"
    ep_dir.mkdir(parents=True)

    pipeline = build_episode_status(episode_dir=ep_dir, base_dir=tmp_path)["pipeline"]

    assert [s["id"] for s in pipeline["stages"]] == STAGE_IDS
    assert all(s["state"] == "missing" for s in pipeline["stages"])
    assert pipeline["ready_count"] == 0
    assert pipeline["end_to_end_ready"] is False
    assert pipeline["first_incomplete_stage"] == "rights"
    assert pipeline["not_implemented_stages"] == []
    assert pipeline["readback_only"] is True


def test_stage_readback_follows_files_left_by_each_step(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep_files"
    src_dir = ep_dir / "materials" / "src_video_x"
    src_dir.mkdir(parents=True)
    (src_dir / "source_video.mp4").write_bytes(b"\x00")
    (src_dir / "fetch_receipt.json").write_text("{}", encoding="utf-8")
    _write_ledger(ep_dir, "episodes/ep_files/materials/src_video_x/source_video.mp4")
    render_dir = ep_dir / "renders" / "r1"
    render_dir.mkdir(parents=True)
    (render_dir / "rendered_video.mp4").write_bytes(b"\x00")
    (render_dir / "render_receipt.json").write_text("{}", encoding="utf-8")
    export_dir = ep_dir / "exports" / "e1"
    export_dir.mkdir(parents=True)
    (export_dir / "nle_cut_list.csv").write_text("a,b\n", encoding="utf-8")
    (ep_dir / "publish_draft.json").write_text("{}", encoding="utf-8")
    (ep_dir / "upload_receipt.json").write_text(
        json.dumps({"state": "uploaded", "video": {"id": "abc123"}}), encoding="utf-8"
    )

    stages = _stages(build_episode_status(episode_dir=ep_dir, base_dir=tmp_path))

    assert stages["source_media"]["state"] == "ready"
    assert "episodes/ep_files/materials/src_video_x/source_video.mp4" in stages["source_media"]["evidence"]
    assert "episodes/ep_files/materials/src_video_x/fetch_receipt.json" in stages["source_media"]["evidence"]
    assert stages["render"]["state"] == "ready"
    assert stages["render"]["evidence"] == ["episodes/ep_files/renders/r1/rendered_video.mp4"]
    assert "not production acceptance" in stages["render"]["detail"]
    assert stages["nle_export"]["state"] == "ready"
    assert stages["publish_draft"]["state"] == "blocked"
    assert "validation error" in stages["publish_draft"]["detail"]
    assert stages["publish_draft"]["implemented"] is True
    assert stages["upload_receipt"]["state"] == "ready"
    assert stages["upload_receipt"]["detail"] == "state=uploaded; video=abc123"
    assert stages["transcript"]["state"] == "missing"


def test_thumbnail_stage_follows_thumbnail_export(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep_thumb"
    ep_dir.mkdir(parents=True)
    export = ep_dir / "thumbnail_export.json"

    for payload, state in (
        ('{"errors": [], "output_image": {"width": 1280, "height": 720}}', "ready"),
        ('{"errors": ["FFMPEG_FAILED"], "output_image": null}', "blocked"),
        ("{}", "blocked"),
        ("not json", "blocked"),
    ):
        export.write_text(payload, encoding="utf-8")
        stage = _stages(build_episode_status(episode_dir=ep_dir, base_dir=tmp_path))["thumbnail"]
        assert stage["state"] == state, payload


def test_source_media_is_blocked_when_ledger_file_is_absent(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep_gone"
    ep_dir.mkdir(parents=True)
    _write_ledger(ep_dir, "episodes/ep_gone/materials/src_video_x/source_video.mp4")

    stage = _stages(build_episode_status(episode_dir=ep_dir, base_dir=tmp_path))["source_media"]

    assert stage["state"] == "blocked"
    assert "not found" in stage["detail"]


def test_text_output_lists_stages_and_omits_absent_review_surface(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep_text"
    ep_dir.mkdir(parents=True)

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.cli.main",
            "status-episode",
            "--episode-dir",
            str(ep_dir),
            "--base-dir",
            str(tmp_path),
            "--format",
            "text",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )

    assert "pipeline: 0/11 ready (first incomplete: rights)" in result.stdout
    assert "[not implemented]" not in result.stdout
    assert "reviewability:" not in result.stdout
    assert "R3" not in result.stdout


def test_upload_stage_is_blocked_for_a_failed_receipt(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep_fail"
    ep_dir.mkdir(parents=True)
    (ep_dir / "upload_receipt.json").write_text(json.dumps({"state": "upload_failed"}), encoding="utf-8")

    stage = _stages(build_episode_status(episode_dir=ep_dir, base_dir=tmp_path))["upload_receipt"]

    assert stage["state"] == "blocked"
    assert stage["detail"] == "state=upload_failed"
