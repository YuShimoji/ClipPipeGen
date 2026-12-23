"""Unit 4: an entry (title + real-frame thumbnail) for the current output, a viewing page, and notes mapped back to source."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.cli import episode_selection as sel_cli
from src.cli import make_episode, preview_entry, status_episode

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _episode(tmp_path: Path, monkeypatch, capsys) -> Path:
    monkeypatch.chdir(tmp_path)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=8", "-f", "lavfi",
                    "-i", "sine=duration=8", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "src.mp4"], check=True)
    Path("seg.json").write_text(json.dumps([{"start_seconds": 1.0, "end_seconds": 2.0, "text": "a"}]), encoding="utf-8")
    assert make_episode.run(["--episode-id", "ep_pv", "--source-path", "src.mp4", "--registered-by", "user:test",
                             "--engine", "fake", "--fixture-segments", "seg.json", "--output-id", "full_1"]) == 0
    capsys.readouterr()
    return tmp_path / "episodes/ep_pv"


def test_entry_has_real_frame_thumbnail_and_title_does_not_touch_the_render(tmp_path: Path, monkeypatch, capsys) -> None:
    ep = _episode(tmp_path, monkeypatch, capsys)
    video = ep / "renders/full_1/rendered_video.mp4"
    before = _sha(video)
    assert preview_entry.run_make(["--episode-dir", str(ep), "--title", "仮題その1", "--made-by", "user:test", "--frame-time", "2.0"]) == 0
    first = json.loads(capsys.readouterr().out)["entry"]
    thumb = tmp_path / first["thumbnail"]["path"]
    assert thumb.is_file() and thumb.read_bytes()[:2] == b"\xff\xd8"
    assert first["output_sha256"] == before and first["thumbnail"]["frame_source"]["source_time"] == pytest.approx(2.0)
    assert (tmp_path / first["page"]).read_text(encoding="utf-8").count("仮題その1") >= 2

    assert preview_entry.run_make(["--episode-dir", str(ep), "--title", "仮題その2", "--made-by", "user:test"]) == 0
    second = json.loads(capsys.readouterr().out)["entry"]
    assert second["entry_id"] == "entry_002" and second["output_sha256"] == before and _sha(video) == before
    entries = json.loads((ep / "review/entries.json").read_text(encoding="utf-8"))["entries"]
    assert [e["title"] for e in entries] == ["仮題その1", "仮題その2"]


def test_episode_status_recognizes_only_the_current_preview_thumbnail(tmp_path: Path, monkeypatch, capsys) -> None:
    ep = _episode(tmp_path, monkeypatch, capsys)
    args = ["--episode-dir", str(ep)]
    assert preview_entry.run_make([*args, "--title", "試写", "--made-by", "user:test"]) == 0
    entry = json.loads(capsys.readouterr().out)["entry"]
    thumb = tmp_path / entry["thumbnail"]["path"]

    def read_status():
        assert status_episode.run(args) == 0
        status = json.loads(capsys.readouterr().out)
        stage = next(s for s in status["pipeline"]["stages"] if s["id"] == "thumbnail")
        assert status["thumbnail"]["state"] == stage["state"]
        return stage

    stage = read_status()
    assert stage["state"] == "ready"
    assert entry["thumbnail"]["path"] in stage["evidence"]
    entries = ep / "review/entries.json"
    original = entries.read_text(encoding="utf-8")
    stale = json.loads(original)
    stale["entries"][-1]["output_id"] = "older_render"
    entries.write_text(json.dumps(stale), encoding="utf-8")
    assert read_status()["state"] != "ready"
    entries.write_text(original, encoding="utf-8")
    thumb.write_bytes(b"changed")
    assert read_status()["state"] != "ready"


def test_notes_map_through_a_cut_to_use_and_source_time(tmp_path: Path, monkeypatch, capsys) -> None:
    ep = _episode(tmp_path, monkeypatch, capsys)
    assert sel_cli.run_edit_uses(["--episode-dir", str(ep), "--cut-gap", "use_001", "3.0", "5.0", "--edited-by", "user:test"]) == 0
    assert sel_cli.run_render(["--episode-dir", str(ep), "--output-id", "cut_1", "--mode", "uses"]) == 0
    capsys.readouterr()
    assert preview_entry.run_make(["--episode-dir", str(ep), "--title", "カット版", "--made-by", "user:test"]) == 0
    entry = json.loads(capsys.readouterr().out)["entry"]
    assert entry["output_path"].endswith("cut_1/rendered_video.mp4")

    notes = tmp_path / "notes.json"
    notes.write_text(json.dumps({"entry_id": entry["entry_id"], "output_sha256": entry["output_sha256"], "first_impression": "短い",
                                 "notes": [{"output_time": 1.5, "text": "前半"}, {"output_time": 4.0, "text": "つなぎ目の後"}]},
                                ensure_ascii=False), encoding="utf-8")
    assert preview_entry.run_import(["--episode-dir", str(ep), "--notes", str(notes), "--viewer", "user:test", "--setting", "phone"]) == 0
    viewing = json.loads(capsys.readouterr().out)["viewing"]
    first, after_cut = viewing["notes"]
    assert first["source"]["source_time"] == pytest.approx(1.5)
    assert after_cut["source"]["use_id"] != first["source"]["use_id"]
    assert after_cut["source"]["source_time"] == pytest.approx(6.0)  # output 4.0 = 1s after the cut at source 5.0


def test_export_copies_a_page_that_opens_on_its_own_and_refuses_unknown_entries(tmp_path: Path, monkeypatch, capsys) -> None:
    ep = _episode(tmp_path, monkeypatch, capsys)
    assert preview_entry.run_make(["--episode-dir", str(ep), "--title", "共有用", "--made-by", "user:test"]) == 0
    entry = json.loads(capsys.readouterr().out)["entry"]
    dest = tmp_path / "drive/reviews/ep_pv/entry_001"
    assert preview_entry.run_export(["--episode-dir", str(ep), "--entry-id", "entry_001", "--dest-dir", str(dest)]) == 0
    capsys.readouterr()
    assert _sha(dest / "video.mp4") == entry["output_sha256"]
    assert 'src="video.mp4"' in (dest / "index.html").read_text(encoding="utf-8") and (dest / "thumbnail.jpg").is_file()
    assert preview_entry.run_export(["--episode-dir", str(ep), "--entry-id", "entry_009", "--dest-dir", str(dest)]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "unknown_entry"


def test_no_entry_before_a_render(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "episodes/ep_empty").mkdir(parents=True)
    rc = preview_entry.run_make(["--episode-dir", "episodes/ep_empty", "--title", "x", "--made-by", "user:test"])
    assert rc == 2


def test_export_multicam_artifact_writes_standalone_preview_and_copies_judgment(tmp_path: Path, capsys) -> None:
    artifact = tmp_path / "clip-ed14-sample-v1-002"
    artifact.mkdir()
    video = artifact / "final.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=6",
            "-f", "lavfi", "-i", "sine=duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video),
        ],
        check=True,
    )
    video_sha = _sha(video)
    (artifact / "run_manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "clippipegen.ed14.multicam_manifest.v1",
                "artifact_id": "clip-ed14-sample-v1-002",
                "title": "多視点テスト",
                "final_video": {"path": "final.mp4", "sha256": video_sha},
                "media_readback": {"duration_seconds": 6.0},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (artifact / "judgment.json").write_text(json.dumps({"verdict": "accept"}), encoding="utf-8")

    dest = tmp_path / "shared/reviews/clip-ed14-sample-v1-002"
    assert preview_entry.run_export(["--multicam-artifact", str(artifact), "--dest-dir", str(dest)]) == 0
    exported = json.loads(capsys.readouterr().out)["export"]
    assert exported["artifact_id"] == "clip-ed14-sample-v1-002"
    assert exported["video_sha256"] == video_sha
    assert _sha(dest / "video.mp4") == video_sha
    assert (dest / "thumbnail.jpg").read_bytes()[:2] == b"\xff\xd8"
    assert json.loads((dest / "judgment.json").read_text(encoding="utf-8"))["verdict"] == "accept"
    page_text = (dest / "index.html").read_text(encoding="utf-8")
    assert "多視点テスト" in page_text and 'src="video.mp4"' in page_text

    # Tampering with final.mp4 must be rejected by SHA-256 verification.
    video.write_bytes(video.read_bytes() + b"\x00")
    assert preview_entry.run_export(["--multicam-artifact", str(artifact), "--dest-dir", str(tmp_path / "bad")]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "output_changed"
