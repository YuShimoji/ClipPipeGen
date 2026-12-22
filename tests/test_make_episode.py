"""make-episode: local source -> fetch -> transcribe (fake) -> subtitles -> full render -> review request -> share."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.cli import make_episode

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")


@pytest.mark.parametrize("from_url", [False, True])
def test_one_run_from_source_file_to_shared_review(tmp_path: Path, monkeypatch, capsys, from_url) -> None:
    monkeypatch.chdir(tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=6", "-f", "lavfi",
                    "-i", "sine=duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "src.mp4"], check=True)
    Path("seg.json").write_text(json.dumps([{"start_seconds": 1.0, "end_seconds": 2.5, "text": "はじまり"}], ensure_ascii=False), encoding="utf-8")
    (tmp_path / "drive").mkdir()
    args = ["--episode-id", "ep_mk", "--source-path", "src.mp4", "--registered-by", "user:test", "--engine", "fake",
            "--fixture-segments", "seg.json", "--shared-root", str(tmp_path / "drive"), "--output-id", "full_1"]
    url = "https://www.youtube.com/watch?v=Kfu13pGNAms"
    manifest = Path("episodes/ep_mk/rights_manifest.json")
    if from_url:
        from src.cli import main as cli

        # Use the generated clip for the download; keep the real ledger and CR-03 writer.
        fetch = cli.SUBCOMMANDS["fetch-source-video"]
        def local_fetch(argv):
            assert argv[-2:] == ["--source-url", url]
            return fetch([*argv[:-4], "--mode", "local-media-video", "--source-path", "src.mp4"])

        monkeypatch.setitem(cli.SUBCOMMANDS, "fetch-source-video", local_fetch)
        monkeypatch.setattr(make_episode.yt_dlp_video, "source_info", lambda _: {
            "title": "-配信", "channel": "放送局", "channel_id": "UC123", "availability": "private"})
        args[2:4] = ["--source-url", url]
    assert make_episode.run(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "done" and summary["output"].endswith("renders/full_1/rendered_video.mp4")
    recipe = json.loads((tmp_path / "episodes/ep_mk/renders/full_1/recipe.json").read_text(encoding="utf-8"))
    assert recipe["audio_from"] == "video" and recipe["subtitle_segments"][0]["text"] == "はじまり"
    assert (tmp_path / "drive/reviews/ep_mk/full_1.mp4").is_file()
    assert (tmp_path / "drive/episodes/ep_mk/manifest.json").is_file()

    # A second run skips what is already there and renders a new output.
    if from_url:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        source = data["source_video"]
        assert [source[k] for k in ("url", "title", "channel", "channel_id")] == [url, "-配信", "放送局", "UC123"]
        assert source["vod_status"] == "public" and data["compliance_check"]["status"] == "pending"
        source.update(title="手入力", channel="", channel_id="")
        manifest.write_text(json.dumps(data), encoding="utf-8")
    assert make_episode.run([*args[:-2], "--output-id", "full_2"]) == 0
    skipped = [s["step"] for s in json.loads(capsys.readouterr().out)["steps"] if "skipped" in s]
    assert "fetch-source-video" in skipped and "transcribe-audio" in skipped
    if from_url:
        after = json.loads(manifest.read_text(encoding="utf-8"))
        assert after["source_video"] == dict(source, channel="放送局", channel_id="UC123")
        assert after["compliance_check"] == data["compliance_check"]
    else:
        assert "update-rights-manifest" in skipped


def test_missing_metadata_keeps_url_and_logs_reason(tmp_path, monkeypatch):
    from src.cli import main as cli

    assert cli.main(["init-episode", "--episode-id", "ep_a", "--root", str(tmp_path)]) == 0
    ep = tmp_path / "ep_a"
    monkeypatch.setattr(make_episode.yt_dlp_video, "discover_yt_dlp", lambda: (None, None))
    url = "https://youtu.be/Kfu13pGNAms"
    result = make_episode._fill_source(ep, url, registered=True)
    assert result["missing"] == ["title", "channel", "channel_id"]
    assert "not found" in result["reason"]
    source = json.loads((ep / "rights_manifest.json").read_text(encoding="utf-8"))["source_video"]
    assert source["url"] == url and not source["title"]


def test_a_failing_step_stops_with_its_reason(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    assert make_episode.run(["--episode-id", "ep_x", "--source-path", "missing.mp4", "--registered-by", "user:test", "--engine", "fake"]) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["state"] == "stopped" and summary["stopped_at"] == "fetch-source-video"


def test_judge_gets_the_stream_id_from_the_source_url() -> None:
    argv = make_episode.judge_argv("episodes/e", "full_1", "episodes/_trace/C/decision.json", "https://www.youtube.com/watch?v=Kfu13pGNAms&t=5")
    assert argv[-2:] == ["--source-video-id", "Kfu13pGNAms"]
    assert "--source-video-id" not in make_episode.judge_argv("episodes/e", "full_1", None, None)
