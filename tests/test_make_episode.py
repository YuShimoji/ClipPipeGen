"""make-episode: local source -> fetch -> transcribe (fake) -> subtitles -> full render -> review request -> share."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.cli import make_episode

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")


def test_one_run_from_source_file_to_shared_review(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=6", "-f", "lavfi",
                    "-i", "sine=duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "src.mp4"], check=True)
    Path("seg.json").write_text(json.dumps([{"start_seconds": 1.0, "end_seconds": 2.5, "text": "はじまり"}], ensure_ascii=False), encoding="utf-8")
    (tmp_path / "drive").mkdir()
    args = ["--episode-id", "ep_mk", "--source-path", "src.mp4", "--registered-by", "user:test", "--engine", "fake",
            "--fixture-segments", "seg.json", "--shared-root", str(tmp_path / "drive"), "--output-id", "full_1"]
    assert make_episode.run(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "done" and summary["output"].endswith("renders/full_1/rendered_video.mp4")
    recipe = json.loads((tmp_path / "episodes/ep_mk/renders/full_1/recipe.json").read_text(encoding="utf-8"))
    assert recipe["audio_from"] == "video" and recipe["subtitle_segments"][0]["text"] == "はじまり"
    assert (tmp_path / "drive/reviews/ep_mk/full_1.mp4").is_file()
    assert (tmp_path / "drive/episodes/ep_mk/manifest.json").is_file()

    # A second run skips what is already there and renders a new output.
    assert make_episode.run([*args[:-2], "--output-id", "full_2"]) == 0
    skipped = [s["step"] for s in json.loads(capsys.readouterr().out)["steps"] if "skipped" in s]
    assert "fetch-source-video" in skipped and "transcribe-audio" in skipped


def test_a_failing_step_stops_with_its_reason(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    assert make_episode.run(["--episode-id", "ep_x", "--source-path", "missing.mp4", "--registered-by", "user:test", "--engine", "fake"]) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "stopped" and summary["stopped_at"] == "fetch-source-video"


def test_judge_gets_the_stream_id_from_the_source_url() -> None:
    argv = make_episode.judge_argv("episodes/e", "full_1", "episodes/_trace/C/decision.json", "https://www.youtube.com/watch?v=Kfu13pGNAms&t=5")
    assert argv[-2:] == ["--source-video-id", "Kfu13pGNAms"]
    assert "--source-video-id" not in make_episode.judge_argv("episodes/e", "full_1", None, None)
