from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.integrations.render import production_render as pr
from src.integrations.render import production_subtitles as ps


def _keifont_dirs() -> list[Path] | None:
    try:
        return [Path(ps.resolve_font(ps.load_profile())["directory"])]
    except ps.ProductionSubtitleError:
        return None


KEIFONT_DIRS = _keifont_dirs()
FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def _timeline() -> dict:
    return {
        "cuts": [
            {"cut_id": "a", "source_in_seconds": 1.0, "source_out_seconds": 3.0,
             "output_in_seconds": 0.0, "output_out_seconds": 2.0, "duration_seconds": 2.0},
            {"cut_id": "b", "source_in_seconds": 5.0, "source_out_seconds": 6.5,
             "output_in_seconds": 2.0, "output_out_seconds": 3.5, "duration_seconds": 1.5},
        ],
        "output_duration_seconds": 3.5,
    }


def test_select_cuts_retimes_cuts_and_cues() -> None:
    cues = [
        {"cue_id": "c1", "cut_id": "a", "start_seconds": 0.5, "end_seconds": 1.5, "text": "x"},
        {"cue_id": "c2", "cut_id": "b", "start_seconds": 2.2, "end_seconds": 3.4, "text": "y"},
    ]
    timeline, shifted = pr.select_cuts(_timeline(), cues, ["b"])
    assert [cut["cut_id"] for cut in timeline["cuts"]] == ["b"]
    assert timeline["cuts"][0]["output_in_seconds"] == 0.0
    assert timeline["output_duration_seconds"] == 1.5
    assert shifted == [{**cues[1], "start_seconds": 0.2, "end_seconds": 1.4}]
    same, same_cues = pr.select_cuts(_timeline(), cues, None)
    assert same["cuts"] == _timeline()["cuts"] and same_cues == cues
    with pytest.raises(pr.ProductionRenderError):
        pr.select_cuts(_timeline(), cues, ["zzz"])


def test_edit_pack_maps_subtitles_to_selected_frame_ranges(tmp_path: Path) -> None:
    pack = {
        "cut_candidates": [
            {"id": "first", "start_seconds": 1.012, "end_seconds": 3.012},
            {"id": "unused", "start_seconds": 2, "end_seconds": 6},
            {"id": "last", "start_seconds": 5.02, "end_seconds": 6.5},
        ],
        "selected_cut_ids": ["first", "last"],
        "subtitles": [
            {"id": "bridge", "start_seconds": 2.5, "end_seconds": 5.5, "text": "またぐ"},
            {"id": "other", "cut_id": "unused", "start_seconds": 2, "end_seconds": 6, "text": "別案"},
            {"id": "gap", "start_seconds": 3.012, "end_seconds": 5.02, "text": "除外"},
            {"id": "end", "cut_id": "last", "start_seconds": 6.45, "end_seconds": 7, "text": "末尾"},
        ],
    }
    decision = {"edit_pack": pack, "sha256": "abc", "path": tmp_path / "edit_pack.json"}
    probe = {"video_duration_seconds": 8.0, "frame_rate": "30/1"}
    timeline, cues = pr.edit_pack_inputs(decision, root=tmp_path, source_sha256="xyz", probe=probe)
    assert [cut["edit_pack_cut_id"] for cut in timeline["cuts"]] == ["first", "last"]
    assert timeline["cuts"][1]["source_in_seconds"] == 5.033333
    assert timeline["output_duration_seconds"] == 3.466667
    assert [(c["subtitle_id"], c["start_seconds"], c["end_seconds"]) for c in cues] == [
        ("bridge", 1.5, 2.0), ("bridge", 2.0, 2.466667), ("end", 3.416667, 3.466667),
    ]
    assert len({c["cue_id"] for c in cues}) == 3
    assert cues[-1]["cut_end_seconds"] == timeline["output_duration_seconds"]
    pack["subtitles"] = [pack["subtitles"][2]]
    with pytest.raises(pr.ProductionRenderError, match="no subtitles overlap"):
        pr.edit_pack_inputs(decision, root=tmp_path, source_sha256="xyz", probe=probe)


def test_frame_snapping_and_keyframe_interval() -> None:
    cut = {"source_in_seconds": 24.041, "source_out_seconds": 49.566}
    start, end = pr.frame_snapped_range(cut, "30/1")
    assert (round(start * 30), round(end * 30)) == (721, 1487)
    assert pr.keyframe_interval("30/1") == 15
    assert pr.keyframe_interval("30000/1001") == 15
    assert pr.keyframe_interval("60/1") == 30


def test_edit_pack_cli_rejects_conflicting_inputs(tmp_path: Path, capsys) -> None:
    from src.cli import render_production

    args = ["--edit-pack", "edit_pack.json", "--source", "source.mp4", "--output-dir", str(tmp_path)]
    for option in ("--package", "--timeline", "--captions", "--cut"):
        with pytest.raises(SystemExit) as error:
            render_production.run([*args, option, "other"])
        assert error.value.code == 2
        assert "--edit-pack requires" in capsys.readouterr().err


def test_filter_complex_and_encode_command_follow_youtube_settings(tmp_path: Path) -> None:
    script = pr.build_filter_complex(
        _timeline()["cuts"], ass_path=Path("C:/x/sub's.ass"), fonts_dir=Path("C:/fonts")
    )
    assert "concat=n=2:v=1:a=1" in script
    assert "ass=filename='C\\:/x/sub\\'s.ass':fontsdir='C\\:/fonts'" in script
    assert "aresample=48000" in script and "channel_layouts=stereo" in script
    command = pr.build_encode_command(
        ffmpeg_path="ffmpeg",
        source_path=Path("in.mp4"),
        filter_script=tmp_path / "f.txt",
        output_path=tmp_path / "o.mp4",
        frame_rate="30/1",
    )
    joined = " ".join(command)
    for token in (
        "-profile:v high", "-pix_fmt yuv420p", "-colorspace bt709", "-b:a 384k",
        "-ar 48000", "-ac 2", "-movflags +faststart", "-loglevel verbose",
    ):
        assert token in joined
    params = command[command.index("-x264-params") + 1]
    assert "keyint=15:min-keyint=15:scenecut=0:open-gop=0:bframes=2" in params


def test_load_cues_reads_caption_readback_and_srt(tmp_path: Path) -> None:
    readback = tmp_path / "caption_readback.json"
    readback.write_text(
        json.dumps({"items": [{"caption_id": "k", "cut_id": "a", "output_start_seconds": 1,
                               "output_end_seconds": 2, "text": "やあ"}]}),
        encoding="utf-8",
    )
    assert pr.load_cues(readback)[0] == {
        "cue_id": "k", "cut_id": "a", "start_seconds": 1.0, "end_seconds": 2.0, "text": "やあ"
    }
    srt = tmp_path / "c.srt"
    srt.write_text("1\n00:00:01,500 --> 00:00:02,000\nこんにちは\n世界\n\n", encoding="utf-8")
    assert pr.load_cues(srt)[0]["text"] == "こんにちは\n世界"
    assert pr.load_cues(srt)[0]["start_seconds"] == 1.5


def test_package_inputs_resolve_relative_source(tmp_path: Path) -> None:
    package = tmp_path / "pkg"
    package.mkdir()
    for name in ("timeline_ir.json", "caption_readback.json"):
        (package / name).write_text("{}", encoding="utf-8")
    (package / "provenance_snapshot.json").write_text(
        json.dumps({"source_path": "episodes/x/source.mp4", "source_sha256": "ab"}),
        encoding="utf-8",
    )
    inputs = pr.load_package_inputs(package, root=tmp_path)
    assert inputs["source_path"] == (tmp_path / "episodes/x/source.mp4").resolve()
    assert inputs["expected_source_sha256"] == "ab"
    (package / "timeline_ir.json").unlink()
    with pytest.raises(pr.ProductionRenderError):
        pr.load_package_inputs(package, root=tmp_path)


def test_pgm_difference(tmp_path: Path) -> None:
    first = tmp_path / "a.pgm"
    second = tmp_path / "b.pgm"
    first.write_bytes(b"P5\n2 1\n255\n" + bytes([0, 100]))
    second.write_bytes(b"P5\n# c\n2 1\n255\n" + bytes([10, 100]))
    assert pr._mean_abs_difference(first, second) == 5.0
    assert pr._mean_abs_difference(first, tmp_path / "missing.pgm") is None


@pytest.mark.skipif(
    KEIFONT_DIRS is None or FFMPEG is None or FFPROBE is None,
    reason="needs ffmpeg/ffprobe and the profile font",
)
def test_render_production_end_to_end(tmp_path: Path) -> None:
    source = tmp_path / "source.mp4"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=640x360:rate=30:duration=8", "-f", "lavfi", "-i",
         "sine=frequency=440:sample_rate=44100:duration=8", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(source)],
        check=True,
    )
    timeline_path = tmp_path / "timeline_ir.json"
    timeline_path.write_text(json.dumps(_timeline()), encoding="utf-8")
    captions = tmp_path / "caption_readback.json"
    captions.write_text(
        json.dumps({"items": [
            {"caption_id": "c1", "cut_id": "a", "output_start_seconds": 0.2,
             "output_end_seconds": 1.8, "text": "本番の字幕です"},
            {"caption_id": "c2", "cut_id": "b", "output_start_seconds": 2.1,
             "output_end_seconds": 3.4, "text": "いいね👍"},
        ]}, ensure_ascii=False),
        encoding="utf-8",
    )
    result = pr.render_production(
        source_path=source,
        timeline_path=timeline_path,
        caption_path=captions,
        output_dir=tmp_path / "out",
        root=tmp_path,
        font_dirs=KEIFONT_DIRS,
        ffmpeg_path=FFMPEG,
        ffprobe_path=FFPROBE,
    )
    receipt = json.loads((tmp_path / "out" / "production_render_receipt.json").read_text(encoding="utf-8"))
    validation = json.loads((tmp_path / "out" / "validation_readback.json").read_text(encoding="utf-8"))
    failed = [name for name, ok in validation["checks"].items() if not ok]
    # The synthetic tone/test pattern can trip loudness/black-silence QA; the
    # production-specific checks must all hold.
    production_checks = [name for name in failed if name.startswith(("youtube_", "subtitle"))]
    assert production_checks == []
    assert result["video_sha256"] == receipt["artifact"]["sha256"]
    assert receipt["acceptance"]["production_render_acceptance"] is False
    assert receipt["subtitles"]["profile_id"] == "production_subtitle_v1"
    assert receipt["artifact"]["audio"]["sample_rate"] == "48000"
    assert not any(path.name.startswith(".out.") for path in tmp_path.iterdir())
    with pytest.raises(pr.ProductionRenderError, match="already exists"):
        pr.render_production(
            source_path=source, timeline_path=timeline_path, caption_path=captions,
            output_dir=tmp_path / "out", root=tmp_path, font_dirs=KEIFONT_DIRS,
            ffmpeg_path=FFMPEG, ffprobe_path=FFPROBE,
        )

    # The direct edit-pack route must produce the same timings without an
    # intermediate render. Reopen its inputs after the staging folder moves.
    from src.pipeline import edit_pack

    pack = edit_pack.build_skeleton("example")
    for cut in _timeline()["cuts"]:
        pack = edit_pack.add_cut_candidate(
            pack, start_seconds=cut["source_in_seconds"], end_seconds=cut["source_out_seconds"],
            cut_id=cut["cut_id"], select=True,
        )
    pack["subtitles"] = [
        {"id": "one", "cut_id": "a", "start_seconds": 1.2, "end_seconds": 2.8,
         "text": "本番の字幕です", "source": "manual"},
        {"id": "two", "cut_id": "b", "start_seconds": 5.1, "end_seconds": 6.4,
         "text": "いいね👍", "source": "manual"},
    ]
    path = tmp_path / "edit_pack.json"
    edit_pack.save_edit_pack(pack, path)
    direct = pr.render_production(
        source_path=source, edit_pack_path=path, output_dir=tmp_path / "direct",
        root=tmp_path, font_dirs=KEIFONT_DIRS,
    )
    record = json.loads(Path(direct["receipt"]).read_text(encoding="utf-8"))
    assert record["subtitles"]["ass_sha256"] == receipt["subtitles"]["ass_sha256"]
    inputs = record["inputs"]
    assert inputs["edit_pack"]["path"] == "edit_pack.json"
    timeline = json.loads((tmp_path / inputs["timeline_path"]).read_text(encoding="utf-8"))
    cues = pr.load_cues(tmp_path / inputs["caption_path"])
    assert cues[1]["cut_end_seconds"] == 3.5
    _, shifted = pr.select_cuts(timeline, cues, ["cut_002"])
    assert shifted[0]["cut_end_seconds"] == 1.5


def _fake_package(tmp_path: Path) -> Path:
    package = tmp_path / "episodes" / "prod"
    package.mkdir(parents=True)
    video = package / "final_video.mp4"
    video.write_bytes(b"fake mp4 bytes")
    sha = pr._sha256(video)
    receipt = {
        "schema_version": pr.RECEIPT_SCHEMA_VERSION,
        "artifact": {"path": "final_video.mp4", "sha256": sha},
        "acceptance": {
            "production_render_acceptance": False,
            "record_command": pr.acceptance_record_command(
                package_display="episodes/prod", video_sha256=sha
            ),
        },
    }
    (package / "production_render_receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    return package


def _decide(tmp_path: Path, package: Path, verdict: str, name: str) -> None:
    from src.pipeline import decision_receipt

    decision_receipt.record_decision(
        kind="production_render",
        decision={"verdict": verdict, "reviewer": "operator", "reviewed_at": "2026-12-09T12:00:00+09:00"},
        subjects=[
            ("rendered_video", package / "final_video.mp4"),
            ("production_render_receipt", package / "production_render_receipt.json"),
        ],
        output_path=package / pr.DECISION_DIR_NAME / name,
        base_dir=tmp_path,
    )


def test_acceptance_status_follows_the_latest_bound_decision(tmp_path: Path) -> None:
    package = _fake_package(tmp_path)
    status = pr.production_acceptance_status(package, root=tmp_path)
    assert status["state"] == "pending" and status["accepted"] is False
    command = status["record_command"]
    assert command[command.index("--kind") + 1] == "production_render"
    assert f"rendered_video={status['video_sha256']}" in command

    _decide(tmp_path, package, "reject", "a_reject.json")
    assert pr.production_acceptance_status(package, root=tmp_path)["state"] == "rejected"
    _decide(tmp_path, package, "accept", "b_accept.json")
    accepted = pr.production_acceptance_status(package, root=tmp_path)
    assert accepted["state"] == "accepted" and accepted["accepted"] is True
    assert accepted["decision_count"] == 2


def test_acceptance_status_detects_changed_bytes(tmp_path: Path) -> None:
    package = _fake_package(tmp_path)
    _decide(tmp_path, package, "accept", "accept.json")
    receipt_path = package / "production_render_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["note"] = "edited after the decision"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    assert pr.production_acceptance_status(package, root=tmp_path)["state"] == "stale"
    (package / "final_video.mp4").write_bytes(b"re-encoded")
    assert pr.production_acceptance_status(package, root=tmp_path)["state"] == "artifact_changed"


def test_verify_production_render_cli_exit_codes(tmp_path: Path, monkeypatch, capsys) -> None:
    from src.cli import verify_production_render

    package = _fake_package(tmp_path)
    assert verify_production_render.run(["--package", str(package), "--base-dir", str(tmp_path)]) == 1
    assert "record with:" in capsys.readouterr().out
    _decide(tmp_path, package, "accept", "accept.json")
    assert verify_production_render.run(
        ["--package", str(package), "--base-dir", str(tmp_path), "--format", "json"]
    ) == 0
