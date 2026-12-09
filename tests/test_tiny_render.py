"""OUT-01 tiny render proof tests."""

from __future__ import annotations

import dataclasses

import json
import subprocess
import sys
import wave
from pathlib import Path

import pytest

from src.cli import render_tiny_proof
from src.integrations.render import ffmpeg_tiny
from src.pipeline.edit_pack import add_cut_candidate, build_skeleton, save_edit_pack


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_ffmpeg_tiny_adapter_renders_and_probes_output(tmp_path: Path):
    source_video = tmp_path / "source_video.mp4"
    source_audio = tmp_path / "source.wav"
    output = tmp_path / "rendered_video.mp4"
    source_video.write_bytes(b"video")
    _write_wav(source_audio, seconds=2.0)

    result = ffmpeg_tiny.render_tiny_proof(
        source_video_path=source_video,
        source_audio_path=source_audio,
        output_path=output,
        start_seconds=0.25,
        duration_seconds=1.5,
        ffmpeg_path="fake-ffmpeg",
        ffprobe_path="fake-ffprobe",
        runner=_fake_render_runner(output),
    )

    assert output.exists()
    assert result.metadata["duration_seconds"] == 1.5
    assert result.metadata["video_codec"] == "h264"
    assert result.metadata["audio_codec"] == "aac"
    assert result.metadata["resolution"] == "320x180"
    assert result.metadata["fps"] == 24.0
    assert result.command_summary.startswith("fake-ffmpeg -y -ss 0.25")
    assert result.preflight["status"] == "passed"
    assert result.selected_profile.profile_id == "mp4_h264_aac"
    assert result.fallback_used is False
    assert result.attempts[0].status == "succeeded"
    assert result.attempts[0].failure_reason is None


def test_ffmpeg_tiny_adapter_uses_diagnostic_subtitle_filter(tmp_path: Path):
    source_video = tmp_path / "source_video.mp4"
    source_audio = tmp_path / "source.wav"
    subtitle_file = tmp_path / "diagnostic_subtitles.srt"
    output = tmp_path / "rendered_video.mp4"
    source_video.write_bytes(b"video")
    _write_wav(source_audio, seconds=2.0)
    subtitle_file.write_text("1\n00:00:00,000 --> 00:00:01,000\nhello from edit_pack\n", encoding="utf-8")

    result = ffmpeg_tiny.render_tiny_proof(
        source_video_path=source_video,
        source_audio_path=source_audio,
        output_path=output,
        start_seconds=0.0,
        duration_seconds=1.0,
        ffmpeg_path="fake-ffmpeg",
        ffprobe_path="fake-ffprobe",
        subtitle_file_path=subtitle_file,
        runner=_fake_render_runner(output),
    )

    vf = result.command[result.command.index("-vf") + 1]
    assert "subtitles=filename=" in vf
    assert "diagnostic_subtitles.srt" in vf
    assert result.command[1:3] == ["-loglevel", "verbose"]
    assert result.subtitle_font_readback is not None
    assert result.subtitle_font_readback["status"] == "not_observed"
    assert result.selected_profile.profile_id == "mp4_h264_aac"
    assert any("diagnostic subtitle burn-in enabled" in warning for warning in result.warnings)


def test_ffmpeg_tiny_adapter_classifies_subtitle_filter_failure(tmp_path: Path):
    source_video = tmp_path / "source_video.mp4"
    source_audio = tmp_path / "source.wav"
    subtitle_file = tmp_path / "diagnostic_subtitles.srt"
    output = tmp_path / "rendered_video.mp4"
    source_video.write_bytes(b"video")
    _write_wav(source_audio, seconds=2.0)
    subtitle_file.write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n", encoding="utf-8")

    with pytest.raises(ffmpeg_tiny.TinyRenderError) as excinfo:
        ffmpeg_tiny.render_tiny_proof(
            source_video_path=source_video,
            source_audio_path=source_audio,
            output_path=output,
            start_seconds=0.0,
            duration_seconds=1.0,
            ffmpeg_path="fake-ffmpeg",
            ffprobe_path="fake-ffprobe",
            subtitle_file_path=subtitle_file,
            runner=_subtitle_filter_failure_runner(output),
        )

    assert excinfo.value.failure_reason == "subtitle_filter_failed"
    assert excinfo.value.attempts[0].failure_reason == "subtitle_filter_failed"


def test_ffmpeg_tiny_adapter_classifies_subtitle_failure_details():
    assert (
        ffmpeg_tiny.classify_subtitle_failure_detail("No such filter: 'subtitles'")
        == "ffmpeg_subtitles_filter_missing"
    )
    assert (
        ffmpeg_tiny.classify_subtitle_failure_detail("Fontconfig error: Cannot load default config file")
        == "fontconfig_failure"
    )
    assert (
        ffmpeg_tiny.classify_subtitle_failure_detail("Error opening filters: invalid UTF-8 in SRT")
        == "srt_encoding_or_parsing_failure"
    )
    assert (
        ffmpeg_tiny.classify_subtitle_failure_detail(
            "Error initializing filter 'subtitles' with args filename=C\\:/tmp/bad.srt: Unable to open path"
        )
        == "subtitle_file_path_or_escaping_failure"
    )


def test_ffmpeg_tiny_adapter_records_codec_fallback_attempt(tmp_path: Path):
    source_video = tmp_path / "source_video.mp4"
    source_audio = tmp_path / "source.wav"
    output = tmp_path / "rendered_video.mp4"
    source_video.write_bytes(b"video")
    _write_wav(source_audio, seconds=2.0)

    result = ffmpeg_tiny.render_tiny_proof(
        source_video_path=source_video,
        source_audio_path=source_audio,
        output_path=output,
        start_seconds=0.25,
        duration_seconds=1.5,
        ffmpeg_path="fake-ffmpeg",
        ffprobe_path="fake-ffprobe",
        runner=_fallback_render_runner(output),
    )

    assert output.exists()
    assert result.fallback_used is True
    assert result.selected_profile.profile_id == "mp4_openh264_aac"
    assert result.attempts[0].status == "failed"
    assert result.attempts[0].failure_reason == "codec_or_container_unsupported"
    assert result.attempts[1].status == "succeeded"
    assert any("fallback attempt" in warning for warning in result.warnings)


def test_ffmpeg_tiny_preflight_classifies_missing_ffmpeg(tmp_path: Path):
    source_video = tmp_path / "source_video.mp4"
    source_audio = tmp_path / "source.wav"
    source_video.write_bytes(b"video")
    _write_wav(source_audio, seconds=2.0)

    with pytest.raises(ffmpeg_tiny.TinyRenderError) as excinfo:
        ffmpeg_tiny.render_tiny_proof(
            source_video_path=source_video,
            source_audio_path=source_audio,
            output_path=tmp_path / "rendered_video.mp4",
            start_seconds=0.0,
            duration_seconds=1.0,
            env={"PATH": ""},
            runner=_fake_render_runner(tmp_path / "rendered_video.mp4"),
        )

    assert excinfo.value.failure_reason == "environment_missing_ffmpeg"
    assert excinfo.value.preflight["status"] == "failed"


def test_ffmpeg_tiny_preflight_classifies_missing_ffprobe(tmp_path: Path):
    source_video = tmp_path / "source_video.mp4"
    source_audio = tmp_path / "source.wav"
    source_video.write_bytes(b"video")
    _write_wav(source_audio, seconds=2.0)

    with pytest.raises(ffmpeg_tiny.TinyRenderError) as excinfo:
        ffmpeg_tiny.render_tiny_proof(
            source_video_path=source_video,
            source_audio_path=source_audio,
            output_path=tmp_path / "rendered_video.mp4",
            start_seconds=0.0,
            duration_seconds=1.0,
            ffmpeg_path="fake-ffmpeg",
            env={"PATH": ""},
            runner=_fake_render_runner(tmp_path / "rendered_video.mp4"),
        )

    assert excinfo.value.failure_reason == "environment_missing_ffprobe"


def test_ffmpeg_tiny_classifies_missing_inputs_and_bad_duration(tmp_path: Path):
    source_audio = tmp_path / "source.wav"
    _write_wav(source_audio, seconds=2.0)

    with pytest.raises(ffmpeg_tiny.TinyRenderError) as missing_video:
        ffmpeg_tiny.render_tiny_proof(
            source_video_path=tmp_path / "missing.mp4",
            source_audio_path=source_audio,
            output_path=tmp_path / "rendered_video.mp4",
            start_seconds=0.0,
            duration_seconds=1.0,
            ffmpeg_path="fake-ffmpeg",
            ffprobe_path="fake-ffprobe",
            runner=_fake_render_runner(tmp_path / "rendered_video.mp4"),
        )
    assert missing_video.value.failure_reason == "input_video_missing"

    source_video = tmp_path / "source_video.mp4"
    source_video.write_bytes(b"video")
    with pytest.raises(ffmpeg_tiny.TinyRenderError) as bad_duration:
        ffmpeg_tiny.render_tiny_proof(
            source_video_path=source_video,
            source_audio_path=source_audio,
            output_path=tmp_path / "rendered_video.mp4",
            start_seconds=0.0,
            duration_seconds=0.0,
            ffmpeg_path="fake-ffmpeg",
            ffprobe_path="fake-ffprobe",
            runner=_fake_render_runner(tmp_path / "rendered_video.mp4"),
        )
    assert bad_duration.value.failure_reason == "duration_or_timeline_mismatch"


def test_render_tiny_proof_cli_writes_video_receipt_manifest_and_report(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_episode(tmp_path)

    def fake_render_tiny_proof(**kwargs):
        output_path = Path(kwargs["output_path"])
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"rendered video")
        probe = ffmpeg_tiny.ProbeResult(
            ffprobe_path="C:/tools/ffprobe.exe",
            ffprobe_path_source="argument",
            ffprobe_version="ffprobe version test",
            command=["C:/tools/ffprobe.exe", "-show_streams", str(output_path)],
            command_summary="C:/tools/ffprobe.exe -show_streams rendered_video.mp4",
            exit_code=0,
            stderr_digest=_stderr_digest(),
            metadata=_output_metadata(),
        )
        profile = _render_profile(output_path)
        return ffmpeg_tiny.RenderResult(
            ffmpeg_path="C:/tools/ffmpeg.exe",
            ffmpeg_path_source="argument",
            ffmpeg_version="ffmpeg version test",
            ffprobe_path="C:/tools/ffprobe.exe",
            ffprobe_path_source="argument",
            ffprobe_version="ffprobe version test",
            command=["C:/tools/ffmpeg.exe", "-i", "source", str(output_path)],
            command_summary="C:/tools/ffmpeg.exe -i source rendered_video.mp4",
            attempts=[
                ffmpeg_tiny.CommandAttempt(
                    profile=profile,
                    command=["C:/tools/ffmpeg.exe", "-i", "source", str(output_path)],
                    command_summary="C:/tools/ffmpeg.exe -i source rendered_video.mp4",
                    status="succeeded",
                    exit_code=0,
                    stderr_digest=_stderr_digest(),
                    failure_reason=None,
                    selected=True,
                )
            ],
            selected_profile=profile,
            fallback_used=False,
            output_path=str(output_path).replace("\\", "/"),
            metadata=_output_metadata(),
            probe_result=probe,
            preflight=_tool_preflight(),
            warnings=["subtitle burn-in is intentionally disabled"],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_tiny_proof,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01_tiny_render",
            "--duration-sec",
            "10",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 0
    output_dir = ep_dir / "renders" / "out01_tiny_render"
    video_path = output_dir / "rendered_video.mp4"
    receipt_path = output_dir / "render_receipt.json"
    manifest_path = output_dir / "render_manifest.json"
    report_path = output_dir / "render_report.html"
    assert video_path.exists()
    assert receipt_path.exists()
    assert manifest_path.exists()
    assert report_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["format"] == "tiny_render_proof_v1"
    assert manifest["production_candidate"] is False
    assert manifest["source_refs"]["source_video"]["material_id"] == "src_video_001"
    assert manifest["source_refs"]["source_audio"]["material_id"] == "src_audio_001"
    assert manifest["source_refs"]["transcript"]["real_transcript"] is True
    assert manifest["timeline_mapping"]["cut_id"] == "cut_001"
    assert manifest["timeline_mapping"]["render_duration_seconds"] == 1.75
    assert manifest["timeline_mapping"]["clamped"] is True
    assert manifest["output_metadata"]["video_codec"] == "h264"
    assert manifest["output_metadata"]["audio_codec"] == "aac"
    assert manifest["selected_render_profile"]["profile_id"] == "mp4_h264_aac"
    assert manifest["attempted_render_profiles"][0]["status"] == "succeeded"
    assert manifest["fallback_used"] is False
    assert manifest["subtitle_burn_in"]["status"] == "disabled"
    assert any("duration target unmet" in w for w in manifest["warnings"])
    assert any("not approved" in w for w in manifest["warnings"])

    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["provider"] == "ffmpeg"
    assert receipt["mode"] == "tiny-render-proof"
    assert receipt["outputs"]["rendered_video"].endswith("rendered_video.mp4")
    assert receipt["commands"][0]["selected"] is True
    assert receipt["preflight"]["tool_preflight"]["status"] == "passed"
    assert "OUT-01 Tiny Render Proof" in report_path.read_text(encoding="utf-8")


def test_render_tiny_proof_cli_writes_subtitle_burn_in_readback(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_long_episode(tmp_path)
    _add_diagnostic_subtitle(ep_dir)

    def fake_render_tiny_proof(**kwargs):
        subtitle_file = Path(kwargs["subtitle_file_path"])
        assert subtitle_file.exists()
        assert "hello from edit_pack subtitle" in subtitle_file.read_text(encoding="utf-8")
        output_path = Path(kwargs["output_path"])
        result = _render_result(
            output_path,
            metadata=_long_output_metadata(duration_seconds=12.0),
            warnings=["diagnostic subtitle burn-in enabled; typography/safe-area/font polish is not claimed"],
        )
        return dataclasses.replace(
            result,
            subtitle_font_readback=ffmpeg_tiny.libass_font_readback(LIBASS_FALLBACK_STDERR),
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_tiny_proof,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01c_subtitle_burnin",
            "--duration-sec",
            "12",
            "--burn-in-subtitles",
            "diagnostic",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 0
    output_dir = ep_dir / "renders" / "out01c_subtitle_burnin"
    manifest = json.loads((output_dir / "render_manifest.json").read_text(encoding="utf-8"))
    receipt = json.loads((output_dir / "render_receipt.json").read_text(encoding="utf-8"))
    report = (output_dir / "render_report.html").read_text(encoding="utf-8")

    burn_in = manifest["subtitle_burn_in"]
    assert burn_in["enabled"] is True
    assert burn_in["status"] == "enabled"
    assert burn_in["source_ref"]["source_type"] == "edit_pack_subtitles"
    assert burn_in["source_ref"]["subtitle_ids"] == ["sub_out01c_001"]
    assert burn_in["source_ref"]["source_segment_ids"] == ["seg_out01c_001"]
    assert burn_in["items"][0]["text"] == "hello from edit_pack subtitle"
    assert burn_in["items"][0]["status"] == "included"
    assert burn_in["items"][0]["original_start_seconds"] == 4.0
    assert burn_in["items"][0]["original_end_seconds"] == 7.5
    assert burn_in["items"][0]["render_start_offset_seconds"] == 3.0
    assert burn_in["items"][0]["start_seconds"] == 1.0
    assert burn_in["items"][0]["end_seconds"] == 4.5
    assert burn_in["items"][0]["render_start_seconds"] == 1.0
    assert burn_in["items"][0]["render_end_seconds"] == 4.5
    assert burn_in["timing_mapping"]["render_start_offset_seconds"] == 3.0
    assert burn_in["timing_mapping"]["status_counts"] == {"included": 1}
    assert burn_in["filter_preflight"]["status"] == "passed_by_successful_render"
    assert burn_in["filter_preflight"]["srt_encoding"]["status"] == "written"
    assert burn_in["font_readback"]["status"] == "fallback_observed"
    assert burn_in["font_readback"]["glyph_fallbacks"] == [
        {"requested_family": "Arial", "codepoint": "U+3053"}
    ]
    assert manifest["subtitle_source_ref"] == burn_in["source_ref"]
    assert manifest["subtitle_overlay_policy"]["position"] == "bottom_center_fixed"
    assert "diagnostic_subtitles.srt" in manifest["outputs"]["diagnostic_subtitle_file"]
    assert receipt["subtitle_burn_in"]["status"] == "enabled"
    assert receipt["preflight"]["command_plan"]["subtitle_file_path"].endswith("diagnostic_subtitles.srt")
    assert manifest["timeline_mapping"]["policy"].endswith("diagnostic_subtitle_burn_in")
    assert manifest["selected_render_profile"]["profile_id"] == "mp4_h264_aac"
    assert manifest["attempted_render_profiles"][0]["status"] == "succeeded"
    assert manifest["fallback_used"] is False
    assert "hello from edit_pack subtitle" in report
    assert "Diagnostic overlay only" in report
    assert "included" in report
    assert "render_start_offset_seconds" in report


def test_render_tiny_proof_cli_reads_real_transcript_subtitle_source(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_long_episode(tmp_path)
    _add_real_transcript_subtitle(ep_dir)

    def fake_render_tiny_proof(**kwargs):
        subtitle_text = Path(kwargs["subtitle_file_path"]).read_text(encoding="utf-8")
        assert "real transcript subtitle reaches render" in subtitle_text
        output_path = Path(kwargs["output_path"])
        return _render_result(
            output_path,
            metadata=_long_output_metadata(duration_seconds=12.0),
            warnings=["diagnostic subtitle burn-in enabled; typography/safe-area/font polish is not claimed"],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_tiny_proof,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01e_real_transcript_subtitle",
            "--duration-sec",
            "12",
            "--burn-in-subtitles",
            "diagnostic",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 0
    output_dir = ep_dir / "renders" / "out01e_real_transcript_subtitle"
    manifest = json.loads((output_dir / "render_manifest.json").read_text(encoding="utf-8"))
    receipt = json.loads((output_dir / "render_receipt.json").read_text(encoding="utf-8"))
    report = (output_dir / "render_report.html").read_text(encoding="utf-8")
    burn_in = manifest["subtitle_burn_in"]
    item = burn_in["items"][0]

    assert burn_in["status"] == "enabled"
    assert burn_in["source_ref"]["source_type"] == "edit_pack_subtitles"
    assert burn_in["source_ref"]["subtitle_source_type"] == "real_transcript"
    assert burn_in["source_ref"]["subtitle_source_types"] == ["real_transcript"]
    assert burn_in["source_ref"]["derived_from_real_transcript"] is True
    assert burn_in["source_ref"]["transcript_real_transcript"] is True
    assert burn_in["source_ref"]["transcript_provider"] == "vosk"
    assert burn_in["source_ref"]["source_segment_ids"] == ["seg_real_001"]
    assert item["subtitle_source_type"] == "real_transcript"
    assert item["source_segment_id"] == "seg_real_001"
    assert item["source_segment_ids"] == ["seg_real_001"]
    assert item["status"] == "included"
    assert burn_in["timing_mapping"]["status_counts"] == {"included": 1}
    assert receipt["subtitle_burn_in"]["source_ref"]["derived_from_real_transcript"] is True
    assert manifest["production_candidate"] is False
    assert manifest["creative_acceptance"] is False
    assert manifest["publish_acceptance"] is False
    assert "subtitle_source_type" in report
    assert "derived_from_real_transcript</dt><dd>true" in report


def test_render_tiny_proof_cli_writes_subtitle_timing_status_readback(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_long_episode(tmp_path)
    _write_json(
        {
            "schema_version": "v1",
            "episode_id": "ep_out01",
            "source_audio": {
                "path": str(ep_dir / "materials" / "src_audio_001" / "source.wav").replace("\\", "/"),
                "material_id": "src_audio_001",
                "duration_seconds": 20.0,
            },
            "stt": {
                "engine": "fake",
                "provider": "fake",
                "real_transcript": False,
                "segment_count": 7,
            },
            "segment_count": 7,
            "segments": [
                {
                    "id": "seg_inside",
                    "start_seconds": 4.0,
                    "end_seconds": 5.0,
                    "text": "inside render window",
                },
                {
                    "id": "seg_clamp_start",
                    "start_seconds": 2.0,
                    "end_seconds": 4.0,
                    "text": "clamp at render start",
                },
                {
                    "id": "seg_clamp_end",
                    "start_seconds": 14.0,
                    "end_seconds": 18.0,
                    "text": "clamp at render end",
                },
                {
                    "id": "seg_before",
                    "start_seconds": 1.0,
                    "end_seconds": 2.0,
                    "text": "before window",
                },
                {
                    "id": "seg_after",
                    "start_seconds": 16.0,
                    "end_seconds": 17.0,
                    "text": "after window",
                },
                {
                    "id": "seg_invalid",
                    "start_seconds": 8.0,
                    "end_seconds": 7.0,
                    "text": "invalid timing",
                },
                {
                    "id": "seg_empty",
                    "start_seconds": 6.0,
                    "end_seconds": 7.0,
                    "text": "   ",
                },
            ],
        },
        ep_dir / "transcript.json",
    )

    def fake_render_tiny_proof(**kwargs):
        subtitle_text = Path(kwargs["subtitle_file_path"]).read_text(encoding="utf-8")
        assert "inside render window" in subtitle_text
        assert "clamp at render start" in subtitle_text
        assert "clamp at render end" in subtitle_text
        assert "before window" not in subtitle_text
        assert "after window" not in subtitle_text
        assert "invalid timing" not in subtitle_text
        output_path = Path(kwargs["output_path"])
        return _render_result(
            output_path,
            metadata=_long_output_metadata(duration_seconds=12.0),
            warnings=["diagnostic subtitle burn-in enabled; typography/safe-area/font polish is not claimed"],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_tiny_proof,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01d_timing",
            "--duration-sec",
            "12",
            "--burn-in-subtitles",
            "diagnostic",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 0
    manifest = json.loads(
        (ep_dir / "renders" / "out01d_timing" / "render_manifest.json").read_text(encoding="utf-8")
    )
    report = (ep_dir / "renders" / "out01d_timing" / "render_report.html").read_text(encoding="utf-8")
    burn_in = manifest["subtitle_burn_in"]
    statuses = {item["source_id"]: item for item in burn_in["items"]}

    assert burn_in["source_ref"]["source_type"] == "transcript_segments_diagnostic"
    assert burn_in["source_ref"]["renderable_item_count"] == 3
    assert statuses["seg_inside"]["status"] == "included"
    assert statuses["seg_inside"]["render_start_seconds"] == 1.0
    assert statuses["seg_inside"]["render_end_seconds"] == 2.0
    assert statuses["seg_clamp_start"]["status"] == "clamped_to_render_window"
    assert statuses["seg_clamp_start"]["render_start_seconds"] == 0.0
    assert statuses["seg_clamp_start"]["render_end_seconds"] == 1.0
    assert statuses["seg_clamp_end"]["status"] == "clamped_to_render_window"
    assert statuses["seg_clamp_end"]["render_start_seconds"] == 11.0
    assert statuses["seg_clamp_end"]["render_end_seconds"] == 12.0
    assert statuses["seg_before"]["status"] == "skipped_before_render_window"
    assert statuses["seg_after"]["status"] == "skipped_after_render_window"
    assert statuses["seg_invalid"]["status"] == "invalid_timing"
    assert statuses["seg_empty"]["status"] == "empty_text"
    assert burn_in["timing_mapping"]["render_start_offset_seconds"] == 3.0
    assert burn_in["timing_mapping"]["status_counts"] == {
        "included": 1,
        "clamped_to_render_window": 2,
        "skipped_before_render_window": 1,
        "skipped_after_render_window": 1,
        "invalid_timing": 1,
        "empty_text": 1,
    }
    assert any("clamped at least one subtitle" in warning for warning in manifest["warnings"])
    assert any("skipped invalid_timing" in warning for warning in manifest["warnings"])
    assert "clamped_to_render_window" in report
    assert "invalid_timing" in report


def test_render_tiny_proof_cli_skips_burn_in_when_no_subtitle_is_renderable(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_long_episode(tmp_path)
    _write_json(
        {
            "schema_version": "v1",
            "episode_id": "ep_out01",
            "stt": {
                "engine": "fake",
                "provider": "fake",
                "real_transcript": False,
                "segment_count": 1,
            },
            "segment_count": 1,
            "segments": [
                {
                    "id": "seg_after",
                    "start_seconds": 16.0,
                    "end_seconds": 17.0,
                    "text": "after window",
                }
            ],
        },
        ep_dir / "transcript.json",
    )

    def fake_render_tiny_proof(**kwargs):
        assert kwargs["subtitle_file_path"] is None
        return _render_result(
            Path(kwargs["output_path"]),
            metadata=_long_output_metadata(duration_seconds=12.0),
            warnings=["subtitle burn-in is intentionally disabled"],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_tiny_proof,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01d_skipped",
            "--duration-sec",
            "12",
            "--burn-in-subtitles",
            "diagnostic",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 0
    manifest = json.loads(
        (ep_dir / "renders" / "out01d_skipped" / "render_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["subtitle_burn_in"]["status"] == "skipped"
    assert manifest["subtitle_burn_in"]["enabled"] is False
    assert manifest["subtitle_burn_in"]["filter_preflight"]["status"] == "skipped_no_renderable_subtitles"
    assert manifest["subtitle_burn_in"]["items"][0]["status"] == "skipped_after_render_window"
    assert "diagnostic_subtitle_file" not in manifest["outputs"]


def test_render_tiny_proof_cli_writes_subtitle_filter_failure_detail(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_long_episode(tmp_path)
    _add_diagnostic_subtitle(ep_dir)

    def fake_render_failure(**kwargs):
        output_path = Path(kwargs["output_path"])
        profile = _render_profile(output_path)
        attempt = ffmpeg_tiny.CommandAttempt(
            profile=profile,
            command=["C:/tools/ffmpeg.exe", "-vf", "subtitles=filename='diagnostic_subtitles.srt'"],
            command_summary="C:/tools/ffmpeg.exe -vf subtitles=filename=diagnostic_subtitles.srt",
            status="failed",
            exit_code=1,
            stderr_digest=_stderr_digest("Fontconfig error: Cannot load default config file"),
            failure_reason="subtitle_filter_failed",
            selected=False,
        )
        raise ffmpeg_tiny.TinyRenderError(
            "ffmpeg subtitle filter failed",
            failure_reason="subtitle_filter_failed",
            preflight=_tool_preflight(),
            attempts=[attempt],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_failure,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01d_filter_failed",
            "--duration-sec",
            "12",
            "--burn-in-subtitles",
            "diagnostic",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 1
    manifest = json.loads(
        (ep_dir / "renders" / "out01d_filter_failed" / "render_manifest.json").read_text(encoding="utf-8")
    )
    report = (ep_dir / "renders" / "out01d_filter_failed" / "render_report.html").read_text(encoding="utf-8")
    assert manifest["failure_classification"]["failure_reason"] == "subtitle_filter_failed"
    assert manifest["subtitle_burn_in"]["status"] == "failed"
    assert manifest["subtitle_burn_in"]["filter_preflight"]["status"] == "failed"
    assert manifest["subtitle_burn_in"]["filter_preflight"]["failure_detail"] == "fontconfig_failure"
    assert "fontconfig_failure" in report


def test_render_tiny_proof_cli_fails_when_diagnostic_subtitle_source_missing(tmp_path: Path):
    root, ep_dir = _prepare_episode(tmp_path)
    (ep_dir / "transcript.json").unlink()

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01c_subtitle_missing",
            "--burn-in-subtitles",
            "diagnostic",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 1
    assert not (ep_dir / "renders" / "out01c_subtitle_missing" / "render_manifest.json").exists()



def test_render_tiny_proof_cli_writes_failure_receipt_manifest_and_report(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_episode(tmp_path)

    def fake_render_failure(**kwargs):
        output_path = Path(kwargs["output_path"])
        profile = _render_profile(output_path)
        attempt = ffmpeg_tiny.CommandAttempt(
            profile=profile,
            command=["C:/tools/ffmpeg.exe", "-i", "source", str(output_path)],
            command_summary="C:/tools/ffmpeg.exe -i source rendered_video.mp4",
            status="failed",
            exit_code=1,
            stderr_digest=_stderr_digest("Unknown encoder libx264"),
            failure_reason="codec_or_container_unsupported",
            selected=False,
        )
        raise ffmpeg_tiny.TinyRenderError(
            "ffmpeg render failed: exit_code=1",
            failure_reason="codec_or_container_unsupported",
            preflight=_tool_preflight(),
            attempts=[attempt],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_failure,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01_tiny_render_failed",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 1
    output_dir = ep_dir / "renders" / "out01_tiny_render_failed"
    receipt = json.loads((output_dir / "render_receipt.json").read_text(encoding="utf-8"))
    manifest = json.loads((output_dir / "render_manifest.json").read_text(encoding="utf-8"))
    report = (output_dir / "render_report.html").read_text(encoding="utf-8")
    assert receipt["status"] == "failed"
    assert receipt["failure_classification"]["failure_reason"] == "codec_or_container_unsupported"
    assert manifest["attempted_render_profiles"][0]["failure_reason"] == "codec_or_container_unsupported"
    assert "codec_or_container_unsupported" in report


def test_render_tiny_proof_cli_preserves_longer_local_timeline_readback(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_long_episode(tmp_path)

    def fake_render_tiny_proof(**kwargs):
        output_path = Path(kwargs["output_path"])
        return _render_result(
            output_path,
            metadata=_long_output_metadata(duration_seconds=12.0),
            warnings=["subtitle burn-in is intentionally disabled"],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_tiny_proof,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01b_long_local",
            "--duration-sec",
            "12",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 0
    output_dir = ep_dir / "renders" / "out01b_long_local"
    manifest = json.loads((output_dir / "render_manifest.json").read_text(encoding="utf-8"))
    receipt = json.loads((output_dir / "render_receipt.json").read_text(encoding="utf-8"))
    report = (output_dir / "render_report.html").read_text(encoding="utf-8")

    assert manifest["timeline_mapping"]["cut_id"] == "cut_long_001"
    assert manifest["timeline_mapping"]["requested_start_seconds"] == 3.0
    assert manifest["timeline_mapping"]["requested_end_seconds"] == 15.0
    assert manifest["timeline_mapping"]["render_duration_seconds"] == 12.0
    assert manifest["timeline_mapping"]["duration_target_seconds"] == 12.0
    assert manifest["timeline_mapping"]["clamped"] is False
    assert manifest["source_refs"]["source_video"]["metadata"]["duration_seconds"] == 20.0
    assert manifest["source_refs"]["source_video"]["metadata"]["resolution"] == "640x360"
    assert manifest["source_refs"]["source_audio"]["metadata"]["duration_seconds"] == 20.0
    assert manifest["source_refs"]["source_audio"]["metadata"]["codec"] == "pcm_s16le"
    assert manifest["source_refs"]["source_audio"]["metadata"]["sample_rate_hz"] == 16000
    assert manifest["source_refs"]["source_audio"]["metadata"]["channels"] == 1
    assert manifest["output_metadata"]["duration_seconds"] == 12.0
    assert manifest["output_metadata"]["resolution"] == "640x360"
    assert manifest["selected_render_profile"]["profile_id"] == "mp4_h264_aac"
    assert manifest["attempted_render_profiles"][0]["status"] == "succeeded"
    assert manifest["fallback_used"] is False
    assert "duration target unmet" not in " ".join(manifest["warnings"])
    assert receipt["timeline_mapping"]["duration_target_seconds"] == 12.0
    assert "cut_long_001" in report
    assert "640x360" in report


def test_render_tiny_proof_cli_records_long_duration_clamp_warning(
    tmp_path: Path,
    monkeypatch,
):
    root, ep_dir = _prepare_long_episode(tmp_path, source_video_duration=8.0)

    def fake_render_tiny_proof(**kwargs):
        output_path = Path(kwargs["output_path"])
        return _render_result(
            output_path,
            metadata=_long_output_metadata(duration_seconds=5.0),
            warnings=[],
        )

    monkeypatch.setattr(
        render_tiny_proof.ffmpeg_tiny,
        "render_tiny_proof",
        fake_render_tiny_proof,
    )

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01b_long_local_clamped",
            "--duration-sec",
            "12",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
        ]
    )

    assert result == 0
    manifest_path = ep_dir / "renders" / "out01b_long_local_clamped" / "render_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    warnings = " ".join(manifest["warnings"])

    assert manifest["timeline_mapping"]["render_duration_seconds"] == 5.0
    assert manifest["timeline_mapping"]["clamped"] is True
    assert manifest["output_metadata"]["duration_seconds"] == 5.0
    assert "duration target unmet" in warnings
    assert "source video/audio duration mismatch" in warnings


def test_render_tiny_proof_dry_run_writes_nothing(tmp_path: Path):
    root, ep_dir = _prepare_episode(tmp_path)

    result = render_tiny_proof.run(
        [
            "--episode-id",
            "ep_out01",
            "--root",
            str(root),
            "--source-video-material-id",
            "src_video_001",
            "--source-audio-material-id",
            "src_audio_001",
            "--edit-pack-path",
            str(ep_dir / "edit_pack.json"),
            "--output-id",
            "out01_tiny_render",
            "--ffmpeg-path",
            "C:/tools/ffmpeg.exe",
            "--ffprobe-path",
            "C:/tools/ffprobe.exe",
            "--dry-run",
        ]
    )

    assert result == 0
    assert not (ep_dir / "renders").exists()


def test_render_tiny_proof_cli_help_exposes_no_fetch_or_publish():
    result = subprocess.run(
        [sys.executable, "-m", "src.cli.main", "render-tiny-proof", "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    help_text = result.stdout.lower()
    assert "render-tiny-proof" in help_text
    assert "--source-video-material-id" in help_text
    assert "--source-audio-material-id" in help_text
    assert "--edit-pack-path" in help_text
    assert "--burn-in-subtitles" in help_text
    assert "yt-dlp" not in help_text
    assert "publish" not in help_text


def _prepare_episode(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "episodes"
    ep_dir = root / "ep_out01"
    video_dir = ep_dir / "materials" / "src_video_001"
    audio_dir = ep_dir / "materials" / "src_audio_001"
    video_dir.mkdir(parents=True)
    audio_dir.mkdir(parents=True)
    (video_dir / "source_video.mp4").write_bytes(b"video")
    _write_wav(audio_dir / "source.wav", seconds=5.0)
    _write_json(
        {
            "schema_version": "v1",
            "asset_id": "src_video_001",
            "asset_path": str(video_dir / "source_video.mp4").replace("\\", "/"),
            "asset_hash_sha256": "video-hash",
            "source": {
                "kind": "unverified",
                "url": None,
                "local_path": "C:/input/source_video.mp4",
                "retrieved_at": "2026-05-12T00:00:00+00:00",
                "retrieved_by": "test",
                "retrieval_method": "asset_fetch_local_media_video",
            },
            "license": {"kind": "unknown"},
            "usage_conditions": ["source_link_required"],
            "restrictions": {},
            "attribution_text": "test video",
            "media_metadata": {
                "duration_seconds": 2.0,
                "container": "mov,mp4,m4a,3gp,3g2,mj2",
                "video_codec": "h264",
                "audio_codec": None,
                "resolution": "320x180",
                "fps": 24.0,
                "stream_count": 1,
            },
        },
        video_dir / "sidecar.json",
    )
    _write_json(
        {
            "schema_version": "v1",
            "asset_id": "src_audio_001",
            "asset_path": str(audio_dir / "source.wav").replace("\\", "/"),
            "asset_hash_sha256": "audio-hash",
            "source": {
                "kind": "unverified",
                "local_path": "C:/input/source.wav",
                "retrieved_at": "2026-05-12T00:00:00+00:00",
                "retrieved_by": "test",
                "retrieval_method": "asset_fetch_local_media_audio",
            },
            "license": {"kind": "unknown"},
            "usage_conditions": ["source_link_required"],
            "restrictions": {},
            "attribution_text": "test audio",
        },
        audio_dir / "sidecar.json",
    )
    _write_json(
        {
            "schema_version": "v1",
            "episode_id": "ep_out01",
            "material_id": "src_video_001",
            "mode": "local-media-video",
            "provider": "local-media",
            "input": {"source_url": None, "local_path": "C:/input/source_video.mp4"},
            "video_metadata": {
                "duration_seconds": 2.0,
                "container": "mov,mp4,m4a,3gp,3g2,mj2",
                "video_codec": "h264",
                "audio_codec": None,
                "resolution": "320x180",
                "fps": 24.0,
                "stream_count": 1,
            },
            "rights_snapshot": {"compliance_status_at_fetch": "pending", "hard_gate": False},
            "warnings": ["source video acquisition is not production/creative/publish acceptance"],
        },
        video_dir / "fetch_receipt.json",
    )
    _write_json(
        {
            "schema_version": "v1",
            "episode_id": "ep_out01",
            "material_id": "src_audio_001",
            "mode": "local-media-audio",
            "provider": "local-media",
            "input": {"source_url": None, "local_path": "C:/input/source.wav"},
            "outputs": [{"duration_seconds": 5.0}],
            "rights_snapshot": {"compliance_status_at_fetch": "pending", "hard_gate": False},
        },
        audio_dir / "fetch_receipt.json",
    )
    _write_json(
        {
            "schema_version": "v1",
            "episode_id": "ep_out01",
            "created_at": "2026-05-12T00:00:00+00:00",
            "updated_at": "2026-05-12T00:00:00+00:00",
            "materials": [
                {
                    "id": "src_video_001",
                    "kind": "source_video",
                    "subkind": "source_video_original",
                    "file_path": str(video_dir / "source_video.mp4").replace("\\", "/"),
                    "sidecar_path": str(video_dir / "sidecar.json").replace("\\", "/"),
                    "hash_sha256": "video-hash",
                    "byte_size": 5,
                    "intended_uses": ["editing_video"],
                    "registered_at": "2026-05-12T00:00:00+00:00",
                    "registered_by": "test",
                    "compliance_link": {
                        "rights_manifest_id": "ep_out01",
                        "compliance_status_at_registration": "pending",
                    },
                },
                {
                    "id": "src_audio_001",
                    "kind": "source_audio",
                    "subkind": "wav_pcm_16k_mono",
                    "file_path": str(audio_dir / "source.wav").replace("\\", "/"),
                    "sidecar_path": str(audio_dir / "sidecar.json").replace("\\", "/"),
                    "hash_sha256": "audio-hash",
                    "byte_size": 16044,
                    "intended_uses": ["editing_audio"],
                    "registered_at": "2026-05-12T00:00:00+00:00",
                    "registered_by": "test",
                    "compliance_link": {
                        "rights_manifest_id": "ep_out01",
                        "compliance_status_at_registration": "pending",
                    },
                },
            ],
        },
        ep_dir / "material_ledger.json",
    )
    pack = build_skeleton(
        "ep_out01",
        rights_manifest_path=str(ep_dir / "rights_manifest.json").replace("\\", "/"),
        material_ledger_path=str(ep_dir / "material_ledger.json").replace("\\", "/"),
    )
    pack = add_cut_candidate(
        pack,
        start_seconds=0.25,
        end_seconds=4.0,
        source="auto",
        reason="test cut",
        confidence=0.8,
        cut_id="cut_001",
        select=True,
    )
    save_edit_pack(pack, ep_dir / "edit_pack.json")
    _write_json(
        {
            "schema_version": "v1",
            "episode_id": "ep_out01",
            "source_audio": {
                "path": str(audio_dir / "source.wav").replace("\\", "/"),
                "material_id": "src_audio_001",
                "duration_seconds": 5.0,
            },
            "stt": {
                "engine": "vosk",
                "provider": "vosk",
                "model": "test-model",
                "real_transcript": True,
                "segment_count": 1,
            },
            "segment_count": 1,
            "segments": [
                {
                    "id": "seg_000001",
                    "start_seconds": 0.25,
                    "end_seconds": 4.0,
                    "text": "real transcript plumbing",
                    "review_status": "unreviewed",
                }
            ],
        },
        ep_dir / "transcript.json",
    )
    return root, ep_dir


def _prepare_long_episode(
    tmp_path: Path,
    *,
    source_video_duration: float = 20.0,
    source_audio_duration: float = 20.0,
) -> tuple[Path, Path]:
    root, ep_dir = _prepare_episode(tmp_path)
    video_dir = ep_dir / "materials" / "src_video_001"
    audio_dir = ep_dir / "materials" / "src_audio_001"

    video_metadata = {
        "duration_seconds": source_video_duration,
        "container": "mov,mp4,m4a,3gp,3g2,mj2",
        "video_codec": "h264",
        "audio_codec": "aac",
        "resolution": "640x360",
        "fps": 24.0,
        "stream_count": 2,
    }
    sidecar = json.loads((video_dir / "sidecar.json").read_text(encoding="utf-8"))
    sidecar["media_metadata"] = video_metadata
    _write_json(sidecar, video_dir / "sidecar.json")

    fetch_receipt = json.loads((video_dir / "fetch_receipt.json").read_text(encoding="utf-8"))
    fetch_receipt["video_metadata"] = video_metadata
    _write_json(fetch_receipt, video_dir / "fetch_receipt.json")

    audio_receipt = json.loads((audio_dir / "fetch_receipt.json").read_text(encoding="utf-8"))
    audio_receipt["outputs"] = [
        {
            "duration_seconds": source_audio_duration,
        }
    ]
    audio_receipt["preflight"] = {
        "audio_format": {
            "container": "wav",
            "codec": "pcm_s16le",
            "sample_rate_hz": 16000,
            "channels": 1,
            "sample_width_bytes": 2,
            "duration_seconds": None,
        }
    }
    _write_json(audio_receipt, audio_dir / "fetch_receipt.json")

    pack = build_skeleton(
        "ep_out01",
        rights_manifest_path=str(ep_dir / "rights_manifest.json").replace("\\", "/"),
        material_ledger_path=str(ep_dir / "material_ledger.json").replace("\\", "/"),
    )
    pack = add_cut_candidate(
        pack,
        start_seconds=3.0,
        end_seconds=15.0,
        source="manual",
        reason="OUT-01b longer local diagnostic cut",
        confidence=0.8,
        cut_id="cut_long_001",
        select=True,
    )
    save_edit_pack(pack, ep_dir / "edit_pack.json")
    return root, ep_dir


def _add_diagnostic_subtitle(ep_dir: Path) -> None:
    edit_pack_path = ep_dir / "edit_pack.json"
    pack = json.loads(edit_pack_path.read_text(encoding="utf-8"))
    pack["subtitles"] = [
        {
            "id": "sub_out01c_001",
            "cut_id": "cut_long_001",
            "start_seconds": 4.0,
            "end_seconds": 7.5,
            "text": "hello from edit_pack subtitle",
            "source": "auto",
            "style_slot": "subtitle.default",
            "source_segment_id": "seg_out01c_001",
        }
    ]
    _write_json(pack, edit_pack_path)


def _add_real_transcript_subtitle(ep_dir: Path) -> None:
    edit_pack_path = ep_dir / "edit_pack.json"
    pack = json.loads(edit_pack_path.read_text(encoding="utf-8"))
    pack["subtitles"] = [
        {
            "id": "sub_real_001",
            "cut_id": "cut_long_001",
            "start_seconds": 4.0,
            "end_seconds": 6.0,
            "text": "real transcript subtitle reaches render",
            "source": "auto",
            "source_type": "real_transcript",
            "style_slot": "subtitle.default",
            "source_segment_id": "seg_real_001",
            "source_segment_ids": ["seg_real_001"],
            "draft": True,
            "diagnostic": True,
            "not_production_subtitle_design": True,
            "production_subtitle_design": False,
        }
    ]
    _write_json(pack, edit_pack_path)
    transcript = json.loads((ep_dir / "transcript.json").read_text(encoding="utf-8"))
    transcript["stt"]["engine"] = "vosk"
    transcript["stt"]["provider"] = "vosk"
    transcript["stt"]["model"] = "models/vosk-small"
    transcript["stt"]["real_transcript"] = True
    transcript["stt"]["segment_count"] = 1
    transcript["segments"] = [
        {
            "id": "seg_real_001",
            "start_seconds": 4.0,
            "end_seconds": 6.0,
            "text": "real transcript subtitle reaches render",
            "review_status": "unreviewed",
        }
    ]
    _write_json(transcript, ep_dir / "transcript.json")


def _fake_render_runner(output: Path):
    def runner(
        args: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        assert capture_output is True
        assert text is True
        assert timeout > 0
        if args == ["fake-ffmpeg", "-version"]:
            return subprocess.CompletedProcess(args, 0, stdout="ffmpeg version test\n", stderr="")
        if args == ["fake-ffprobe", "-version"]:
            return subprocess.CompletedProcess(args, 0, stdout="ffprobe version test\n", stderr="")
        if args[0] == "fake-ffmpeg":
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"rendered")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if args[0] == "fake-ffprobe":
            return subprocess.CompletedProcess(
                args,
                0,
                stdout=json.dumps(
                    {
                        "format": {
                            "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
                            "format_long_name": "QuickTime / MOV",
                            "duration": "1.5",
                        },
                        "streams": [
                            {
                                "codec_type": "video",
                                "codec_name": "h264",
                                "codec_long_name": "H.264 / AVC",
                                "width": 320,
                                "height": 180,
                                "avg_frame_rate": "24/1",
                            },
                            {
                                "codec_type": "audio",
                                "codec_name": "aac",
                                "codec_long_name": "AAC",
                            },
                        ],
                    }
                ),
                stderr="",
            )
        raise AssertionError(args)

    return runner


def _subtitle_filter_failure_runner(output: Path):
    def runner(
        args: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        assert capture_output is True
        assert text is True
        assert timeout > 0
        if args == ["fake-ffmpeg", "-version"]:
            return subprocess.CompletedProcess(args, 0, stdout="ffmpeg version test\n", stderr="")
        if args == ["fake-ffprobe", "-version"]:
            return subprocess.CompletedProcess(args, 0, stdout="ffprobe version test\n", stderr="")
        if args[0] == "fake-ffmpeg":
            return subprocess.CompletedProcess(
                args,
                1,
                stdout="",
                stderr="No such filter: 'subtitles'",
            )
        raise AssertionError(args)

    return runner


def _fallback_render_runner(output: Path):
    def runner(
        args: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        assert capture_output is True
        assert text is True
        assert timeout > 0
        if args == ["fake-ffmpeg", "-version"]:
            return subprocess.CompletedProcess(args, 0, stdout="ffmpeg version test\n", stderr="")
        if args == ["fake-ffprobe", "-version"]:
            return subprocess.CompletedProcess(args, 0, stdout="ffprobe version test\n", stderr="")
        if args[0] == "fake-ffmpeg":
            video_codec = args[args.index("-c:v") + 1]
            if video_codec == "libx264":
                return subprocess.CompletedProcess(
                    args,
                    1,
                    stdout="",
                    stderr="Unknown encoder 'libx264'",
                )
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"rendered")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if args[0] == "fake-ffprobe":
            return _fake_render_runner(output)(args, capture_output=capture_output, text=text, timeout=timeout)
        raise AssertionError(args)

    return runner


def _write_wav(path: Path, *, seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 16000
    frames = int(sample_rate * seconds)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * frames)


def _write_json(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _output_metadata() -> dict:
    return {
        "duration_seconds": 1.75,
        "container": "mov,mp4,m4a,3gp,3g2,mj2",
        "container_long_name": "QuickTime / MOV",
        "video_codec": "h264",
        "video_codec_long_name": "H.264 / AVC",
        "audio_codec": "aac",
        "audio_codec_long_name": "AAC",
        "width": 320,
        "height": 180,
        "resolution": "320x180",
        "fps": 24.0,
        "frame_rate": "24/1",
        "stream_count": 2,
        "stream_counts": {"video": 1, "audio": 1, "other": 0},
    }


def _render_profile(output_path: Path) -> ffmpeg_tiny.RenderProfile:
    return ffmpeg_tiny.RenderProfile(
        profile_id="mp4_h264_aac",
        container="mp4",
        video_codec="libx264",
        audio_codec="aac",
        output_path=str(output_path).replace("\\", "/"),
    )


def _render_result(
    output_path: Path,
    *,
    metadata: dict,
    warnings: list[str],
) -> ffmpeg_tiny.RenderResult:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(b"rendered video")
    probe = ffmpeg_tiny.ProbeResult(
        ffprobe_path="C:/tools/ffprobe.exe",
        ffprobe_path_source="argument",
        ffprobe_version="ffprobe version test",
        command=["C:/tools/ffprobe.exe", "-show_streams", str(output_path)],
        command_summary="C:/tools/ffprobe.exe -show_streams rendered_video.mp4",
        exit_code=0,
        stderr_digest=_stderr_digest(),
        metadata=metadata,
    )
    profile = _render_profile(output_path)
    return ffmpeg_tiny.RenderResult(
        ffmpeg_path="C:/tools/ffmpeg.exe",
        ffmpeg_path_source="argument",
        ffmpeg_version="ffmpeg version test",
        ffprobe_path="C:/tools/ffprobe.exe",
        ffprobe_path_source="argument",
        ffprobe_version="ffprobe version test",
        command=["C:/tools/ffmpeg.exe", "-i", "source", str(output_path)],
        command_summary="C:/tools/ffmpeg.exe -i source rendered_video.mp4",
        attempts=[
            ffmpeg_tiny.CommandAttempt(
                profile=profile,
                command=["C:/tools/ffmpeg.exe", "-i", "source", str(output_path)],
                command_summary="C:/tools/ffmpeg.exe -i source rendered_video.mp4",
                status="succeeded",
                exit_code=0,
                stderr_digest=_stderr_digest(),
                failure_reason=None,
                selected=True,
            )
        ],
        selected_profile=profile,
        fallback_used=False,
        output_path=str(output_path).replace("\\", "/"),
        metadata=metadata,
        probe_result=probe,
        preflight=_tool_preflight(),
        warnings=warnings,
    )


def _long_output_metadata(*, duration_seconds: float) -> dict:
    metadata = _output_metadata()
    metadata.update(
        {
            "duration_seconds": duration_seconds,
            "width": 640,
            "height": 360,
            "resolution": "640x360",
            "fps": 24.0,
            "frame_rate": "24/1",
        }
    )
    return metadata


def _tool_preflight() -> dict:
    return {
        "status": "passed",
        "failure_reason": None,
        "ffmpeg": {
            "name": "ffmpeg",
            "path": "C:/tools/ffmpeg.exe",
            "path_source": "argument",
            "available": True,
            "version": "ffmpeg version test",
            "status": "passed",
            "failure_reason": None,
            "stderr_digest": _stderr_digest(),
            "command_summary": "C:/tools/ffmpeg.exe -version",
            "exit_code": 0,
        },
        "ffprobe": {
            "name": "ffprobe",
            "path": "C:/tools/ffprobe.exe",
            "path_source": "argument",
            "available": True,
            "version": "ffprobe version test",
            "status": "passed",
            "failure_reason": None,
            "stderr_digest": _stderr_digest(),
            "command_summary": "C:/tools/ffprobe.exe -version",
            "exit_code": 0,
        },
    }


def _stderr_digest(tail: str = "") -> dict:
    return {
        "algorithm": "sha256",
        "sha256": "0" * 64,
        "tail": tail,
        "tail_chars": 1000,
        "truncated": False,
    }


# Lines captured from FFmpeg 8.1.1 (libass, DirectWrite provider) at verbose log
# level while burning a probe ASS: one style used an installed family by its
# Japanese name, one used a family that is not installed.
LIBASS_PROBE_STDERR = """\
[Parsed_ass_0 @ 000001681a562a40] Using font provider directwrite (with GDI)
[Parsed_ass_0 @ 000001681a562a40] fontselect: (けいふぉんと, 400, 0) -> Keifont, 0, Keifont
[Parsed_ass_0 @ 000001681a562a40] fontselect: (NoSuchFontXYZ, 400, 0) -> ArialMT, 0, ArialMT
[Parsed_ass_0 @ 000001681a562a40] Glyph 0x4EE3 not found, selecting one more font for (NoSuchFontXYZ, 400, 0)
[Parsed_ass_0 @ 000001681a562a40] fontselect: (NoSuchFontXYZ, 400, 0) -> YuGothicUI-Semibold, 2, YuGothicUI-Semibold
"""

# SRT burn-in uses libass's default "Arial" style, so Japanese text always
# falls back to a system CJK font.
LIBASS_FALLBACK_STDERR = """\
[Parsed_subtitles_0 @ 0000] fontselect: (Arial, 400, 0) -> ArialMT, 0, ArialMT
[Parsed_subtitles_0 @ 0000] Glyph 0x3053 not found, selecting one more font for (Arial, 400, 0)
[Parsed_subtitles_0 @ 0000] fontselect: (Arial, 400, 0) -> YuGothicUI-Regular, 0, YuGothicUI-Regular
"""


def test_libass_font_readback_flags_substitution_against_expected_family():
    readback = ffmpeg_tiny.libass_font_readback(
        LIBASS_PROBE_STDERR, expected_families=("Keifont",)
    )

    assert readback["status"] == "fallback_observed"
    assert readback["expected_families_checked"] is True
    assert [row["resolved_family"] for row in readback["selections"]] == [
        "Keifont",
        "ArialMT",
        "YuGothicUI-Semibold",
    ]
    # The missing family resolving to Arial is a substitution; the font chosen
    # after "Glyph ... not found" is a glyph fallback and is reported as such.
    assert [row["resolved_family"] for row in readback["substitutions"]] == ["ArialMT"]
    assert [row["via_glyph_fallback"] for row in readback["selections"]] == [
        False,
        False,
        True,
    ]
    assert readback["glyph_fallbacks"] == [
        {"requested_family": "NoSuchFontXYZ", "codepoint": "U+4EE3"}
    ]


def test_libass_font_readback_emoji_fallback_is_not_a_substitution():
    stderr = """\
[Parsed_ass_0 @ 0] fontselect: (Keifont, 400, 0) -> Keifont, 0, Keifont
[Parsed_ass_0 @ 0] Glyph 0x1F604 not found, selecting one more font for (Keifont, 400, 0)
[Parsed_ass_0 @ 0] fontselect: (Keifont, 400, 0) -> SegoeUIEmoji, 0, SegoeUIEmoji
"""

    readback = ffmpeg_tiny.libass_font_readback(stderr, expected_families=("Keifont",))

    assert readback["substitutions"] == []
    assert readback["status"] == "fallback_observed"
    assert readback["glyph_fallbacks"] == [
        {"requested_family": "Keifont", "codepoint": "U+1F604"}
    ]


def test_libass_font_readback_accepts_expected_family_only():
    stderr = LIBASS_PROBE_STDERR.splitlines()[1] + "\n"

    readback = ffmpeg_tiny.libass_font_readback(stderr, expected_families=("Keifont",))

    assert readback["status"] == "resolved_as_requested"
    assert readback["substitutions"] == []
    assert readback["glyph_fallback_count"] == 0


def test_libass_font_readback_without_expectation_reports_name_difference():
    stderr = LIBASS_PROBE_STDERR.splitlines()[1] + "\n"

    readback = ffmpeg_tiny.libass_font_readback(stderr)

    # A localized family name resolving to the Latin name is not proof of
    # substitution, so it is surfaced for review rather than failed.
    assert readback["status"] == "resolved_name_differs"
    assert readback["substitutions"] == []
    assert readback["name_mismatches"][0]["resolved_family"] == "Keifont"


def test_libass_font_readback_reports_cjk_glyph_fallback_and_empty_logs():
    fallback = ffmpeg_tiny.libass_font_readback(LIBASS_FALLBACK_STDERR)
    assert fallback["status"] == "fallback_observed"
    assert fallback["glyph_fallback_count"] == 1
    assert fallback["name_mismatches"] == []
    assert fallback["selections"][1] == {
        "requested_family": "Arial",
        "weight": 400,
        "italic": 0,
        "resolved_family": "YuGothicUI-Regular",
        "resolved_postscript": "YuGothicUI-Regular",
        "via_glyph_fallback": True,
    }

    assert ffmpeg_tiny.libass_font_readback("")["status"] == "not_observed"
    assert ffmpeg_tiny.libass_font_readback(None)["selections"] == []
