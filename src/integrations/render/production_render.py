"""OUT-15 production render profile and receipt.

Takes one accepted single-source timeline (an OUT-12 / OUT-13 package, or an
explicit ``timeline_ir.json`` + captions + source video), burns the ED-21
production subtitles, and encodes with the YouTube recommended upload settings:
H.264 High, progressive, 2 consecutive B-frames, closed GOP of half the frame
rate, 4:2:0, BT.709 tags, AAC-LC 48 kHz stereo, moov at the front.

The output package carries ``production_render_receipt.json`` with the exact
MP4 sha256, the subtitle profile hash, the font file hash and the validation
result. The receipt is the input that the upload lane binds to. Whether the
video is accepted for upload is a human decision recorded separately
(OUT-16, ``record-decision`` kind ``production_render``); this module never
sets that acceptance.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping

from src.integrations.render import ffmpeg_tiny
from src.integrations.render import production_subtitles
from src.integrations.render import render_core
from src.integrations.render import real_video_pipeline as out12

RECEIPT_SCHEMA_VERSION = "clippipegen.production_render_receipt.v1"
VALIDATION_SCHEMA_VERSION = "clippipegen.production_render_validation.v1"
PIPELINE_VERSION = "out15-production-render-v1"
FEATURE_ID = "OUT-15"
AUDIO_SAMPLE_RATE = 48000
AUDIO_BITRATE = "384k"
VIDEO_CRF = 18
VIDEO_PRESET = "slow"
MAX_CONSECUTIVE_B_FRAMES = 2
SUBTITLE_PRESENCE_SAMPLE_COUNT = 6
SUBTITLE_PRESENCE_MIN_MEAN_DIFF = 6.0
COMMAND_TIMEOUT_SECONDS = 3600
DECISION_KIND = "production_render"
DECISION_DIR_NAME = "decisions"


class ProductionRenderError(Exception):
    def __init__(self, message: str, *, stage: str) -> None:
        super().__init__(message)
        self.stage = stage


# --------------------------------------------------------------------------- inputs


def load_package_inputs(package_dir: Path, *, root: Path) -> dict[str, Any]:
    """Read timeline, caption rows and source path from an OUT-12/OUT-13 package."""

    timeline_path = package_dir / "timeline_ir.json"
    caption_path = package_dir / "caption_readback.json"
    provenance_path = package_dir / "provenance_snapshot.json"
    for path in (timeline_path, caption_path, provenance_path):
        if not path.is_file():
            raise ProductionRenderError(f"package file missing: {path}", stage="inputs")
    provenance = _read_json(provenance_path)
    source = Path(str(provenance.get("source_path") or ""))
    if not source.is_absolute():
        source = (root / source).resolve()
    return {
        "timeline_path": timeline_path,
        "caption_path": caption_path,
        "source_path": source,
        "expected_source_sha256": provenance.get("source_sha256"),
        "package_dir": package_dir,
    }


def load_cues(caption_path: Path) -> list[dict[str, Any]]:
    """Output-time cues from an OUT-12/OUT-13 caption_readback.json or an SRT."""

    if caption_path.suffix.lower() == ".srt":
        return [
            {
                "cue_id": f"srt_{index:04d}",
                "cut_id": None,
                "start_seconds": float(event["start_seconds"]),
                "end_seconds": float(event["end_seconds"]),
                "text": str(event["text"]),
            }
            for index, event in enumerate(_parse_srt(caption_path), start=1)
        ]
    payload = _read_json(caption_path)
    rows = payload.get("items")
    if not isinstance(rows, list):
        raise ProductionRenderError("caption readback has no items[]", stage="inputs")
    return [
        {
            "cue_id": str(row.get("caption_id") or f"cue_{index:04d}"),
            "cut_id": row.get("cut_id"),
            "start_seconds": float(row["output_start_seconds"]),
            "end_seconds": float(row["output_end_seconds"]),
            "text": str(row.get("text") or ""),
        }
        for index, row in enumerate(rows, start=1)
        if isinstance(row, dict)
    ]


def select_cuts(
    timeline: Mapping[str, Any], cues: list[dict[str, Any]], cut_ids: list[str] | None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Restrict the timeline to ``cut_ids`` and re-time cuts and cues contiguously."""

    cuts = [dict(cut) for cut in timeline.get("cuts") or []]
    if not cuts:
        raise ProductionRenderError("timeline has no cuts", stage="inputs")
    if not cut_ids:
        return dict(timeline), cues
    wanted = set(cut_ids)
    unknown = wanted - {cut["cut_id"] for cut in cuts}
    if unknown:
        raise ProductionRenderError(f"unknown cut ids: {sorted(unknown)}", stage="inputs")
    selected: list[dict[str, Any]] = []
    shifted: list[dict[str, Any]] = []
    cursor = 0.0
    for cut in cuts:
        if cut["cut_id"] not in wanted:
            continue
        old_in = float(cut["output_in_seconds"])
        old_out = float(cut["output_out_seconds"])
        duration = float(cut["source_out_seconds"]) - float(cut["source_in_seconds"])
        new_cut = {
            **cut,
            "output_in_seconds": round(cursor, 6),
            "output_out_seconds": round(cursor + duration, 6),
            "duration_seconds": round(duration, 6),
        }
        selected.append(new_cut)
        for cue in cues:
            in_cut = cue.get("cut_id") == cut["cut_id"] or (
                cue.get("cut_id") is None
                and old_in <= float(cue["start_seconds"]) < old_out
            )
            if not in_cut:
                continue
            offset = cursor - old_in
            shifted.append(
                {
                    **cue,
                    "start_seconds": round(max(cursor, float(cue["start_seconds"]) + offset), 6),
                    "end_seconds": round(
                        min(cursor + duration, float(cue["end_seconds"]) + offset), 6
                    ),
                }
            )
        cursor += duration
    restricted = {
        **timeline,
        "cuts": selected,
        "cut_count": len(selected),
        "output_duration_seconds": round(cursor, 6),
        "restricted_to_cut_ids": [cut["cut_id"] for cut in selected],
    }
    return restricted, shifted


# --------------------------------------------------------------------------- command


def keyframe_interval(frame_rate: str) -> int:
    """Closed GOP of half the frame rate (YouTube recommendation)."""

    return max(1, int(round(_fps(frame_rate) / 2)))


def frame_snapped_range(cut: Mapping[str, Any], frame_rate: str) -> tuple[float, float]:
    """Snap a cut's source range to the frame grid.

    Video can only be cut on whole frames; snapping audio to the same edges
    keeps both streams the same length per cut, so A/V drift cannot build up
    across cuts whose edges fall between frames.
    """

    fps = _fps(frame_rate)
    start_frame = int(round(float(cut["source_in_seconds"]) * fps))
    end_frame = max(start_frame + 1, int(round(float(cut["source_out_seconds"]) * fps)))
    return start_frame / fps, end_frame / fps


def build_filter_complex(
    cuts: list[Mapping[str, Any]], *, ass_path: Path, fonts_dir: Path, frame_rate: str = "30/1",
    separate_audio: bool = False,
) -> str:
    filters: list[str] = []
    labels: list[str] = []
    for index, cut in enumerate(cuts):
        start_value, end_value = frame_snapped_range(cut, frame_rate)
        filters.extend(
            render_core.trim_segment_filters(
                input_index=0,
                start=_seconds(start_value),
                end=_seconds(end_value),
                label=str(index),
            )
        )
        if separate_audio:
            filters[-1] = filters[-1].replace("[0:a:0]", "[1:a:0]", 1)
        labels.append(str(index))
    filters.append(render_core.concat_filter(labels))
    filters.append(
        f"[vcat]ass=filename='{_escape_filter_path(ass_path)}'"
        f":fontsdir='{_escape_filter_path(fonts_dir)}',"
        # Tag frames BT.709 so the encoder writes primaries/transfer/matrix even
        # when the source leaves them unspecified (HD sources are BT.709).
        "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709,"
        "format=yuv420p[vout]"
    )
    filters.append(
        f"[acat]loudnorm=I=-14:TP=-1.5:LRA=11,aresample={AUDIO_SAMPLE_RATE},"
        f"aformat=sample_rates={AUDIO_SAMPLE_RATE}:channel_layouts=stereo[aout]"
    )
    return render_core.join_filters(filters)


def build_encode_command(
    *,
    ffmpeg_path: str,
    source_path: Path,
    filter_script: Path,
    output_path: Path,
    frame_rate: str,
    audio_path: Path | None = None,
) -> list[str]:
    return render_core.encode_command(
        ffmpeg_path=ffmpeg_path,
        inputs=[source_path, audio_path] if audio_path else [source_path],
        filter_script=filter_script,
        output_path=output_path,
        settings=encode_settings(frame_rate),
    )


def encode_settings(frame_rate: str) -> render_core.EncodeSettings:
    """YouTube recommended upload settings for one source frame rate."""

    keyint = keyframe_interval(frame_rate)
    x264_params = (
        f"keyint={keyint}:min-keyint={keyint}:scenecut=0:open-gop=0:"
        f"bframes={MAX_CONSECUTIVE_B_FRAMES}:b-pyramid=none"
    )
    return render_core.EncodeSettings(
        leading=("-hide_banner", "-loglevel", "verbose", "-y"),
        pre_video=("-r", str(frame_rate), "-fps_mode", "cfr"),
        preset=VIDEO_PRESET,
        crf=VIDEO_CRF,
        video_options=("-profile:v", "high"),
        post_pixel_format=(
            "-x264-params",
            x264_params,
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_range",
            "tv",
        ),
        audio_options=("-profile:a", "aac_low"),
        audio_bitrate=AUDIO_BITRATE,
        audio_sample_rate=AUDIO_SAMPLE_RATE,
        audio_channels=2,
    )


# --------------------------------------------------------------------------- run


def render_selected_uses(
    *, root: Path, render_dir: Path, media: dict[str, Any], timeline: dict[str, Any],
    mapped: dict[str, Any], audio_from: str,
) -> int:
    """Translate the pinned edit once, retaining the subtitle-to-use mapping."""
    cuts = [
        {
            "cut_id": row["use_id"], "duration_seconds": row["length"],
            "source_in_seconds": row["source_start"], "source_out_seconds": row["source_end"],
            "output_in_seconds": row["output_start"], "output_out_seconds": row["output_end"],
        }
        for row in timeline["uses"]
    ]
    items = [
        {
            "caption_id": f"cue_{index:06d}", "cut_id": seg["use_id"],
            "subtitle_id": seg["subtitle_id"], "text": seg["text"],
            "output_start_seconds": seg["output_start"], "output_end_seconds": seg["output_end"],
        }
        for index, seg in enumerate(mapped["segments"], 1)
    ]
    timeline_path = render_dir / "timeline_ir.json"
    caption_path = render_dir / "caption_readback.json"
    _write_json(timeline_path, {
        "cuts": cuts, "cut_count": len(cuts), "output_duration_seconds": timeline["output_duration"],
    })
    _write_json(caption_path, {"items": items, "checks": mapped["checks"], "cues": mapped["cues"]})
    video, audio = media["video"], media["audio"]
    result = render_production(
        source_path=root / video["path"], expected_source_sha256=video["sha256"],
        adopted_audio=(root / audio["path"], audio["sha256"]) if audio_from == "adopted" else None,
        timeline_path=timeline_path, caption_path=caption_path, output_dir=render_dir,
        root=root, selected_output=True,
    )
    if result["validation_status"] != "passed":
        raise ProductionRenderError(f"failed checks: {result['failed_checks']}", stage="validation")
    # The selection contract and OUT-15 use different names for the same bytes.
    target = render_dir / "rendered_video.mp4"
    try:
        target.hardlink_to(result["final_video"])
    except OSError:
        shutil.copyfile(result["final_video"], target)
    _write_json(render_dir / "render_receipt.json", {
        "status": "succeeded", "production_render_receipt": "production_render_receipt.json",
        "production_render_receipt_sha256": _sha256(Path(result["receipt"])),
        "audio_from": audio_from, "timeline": timeline,
        "input": {"source_video": video, "source_audio": audio},
    })
    return 0


def render_production(
    *,
    source_path: Path,
    timeline_path: Path,
    caption_path: Path,
    output_dir: Path,
    root: Path,
    expected_source_sha256: str | None = None,
    adopted_audio: tuple[Path, str] | None = None,
    selected_output: bool = False,
    cut_ids: list[str] | None = None,
    subtitle_profile_path: Path | None = None,
    emoji_policy: str | None = None,
    font_dirs: list[Path] | None = None,
    force: bool = False,
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
    runner: ffmpeg_tiny.Runner | None = None,
) -> dict[str, Any]:
    import subprocess

    run = runner or subprocess.run
    started = time.monotonic()
    stage_name = "inputs"
    output = output_dir.resolve()
    if selected_output:
        # Selection owns the staging directory and quarantines it on failure.
        if force or not (output / ".render_in_progress.json").is_file() or (output / "final_video.mp4").exists():
            raise ProductionRenderError("expected a fresh selected output", stage=stage_name)
    elif output.exists() and not force:
        raise ProductionRenderError(
            f"output directory already exists (use --force): {output}", stage=stage_name
        )
    ffmpeg = ffmpeg_tiny.discover_ffmpeg(ffmpeg_path=ffmpeg_path)[0]
    ffprobe = ffmpeg_tiny.discover_ffprobe(ffprobe_path=ffprobe_path)[0]
    if not ffmpeg or not ffprobe:
        raise ProductionRenderError("ffmpeg / ffprobe not found", stage=stage_name)
    if not source_path.is_file():
        raise ProductionRenderError(f"source video not found: {source_path}", stage=stage_name)
    source_sha256 = _sha256(source_path)
    if expected_source_sha256 and source_sha256 != expected_source_sha256:
        raise ProductionRenderError(
            "source video sha256 differs from the package provenance", stage=stage_name
        )
    timeline = _read_json(timeline_path)
    cues = load_cues(caption_path)
    timeline, cues = select_cuts(timeline, cues, cut_ids)
    if adopted_audio:
        audio_path, audio_sha = adopted_audio
        if _sha256(audio_path) != audio_sha:
            raise ProductionRenderError("adopted audio sha256 differs", stage=stage_name)
        source_probe = ffmpeg_tiny.probe_media(input_path=source_path, ffprobe_path=ffprobe, runner=run).metadata
        audio_probe = ffmpeg_tiny.probe_media(input_path=audio_path, ffprobe_path=ffprobe, runner=run).metadata
        if not audio_probe.get("audio_codec") or not audio_probe.get("duration_seconds"):
            raise ProductionRenderError("invalid adopted audio", stage=stage_name)
        _validate_timeline_against_source(timeline, audio_probe)
    else:
        source_probe = out12.probe_media_detail(source_path, ffprobe_path=ffprobe, runner=run)
    _validate_timeline_against_source(timeline, source_probe)

    profile = production_subtitles.with_emoji_policy(
        production_subtitles.load_profile(subtitle_profile_path), emoji_policy
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = output if selected_output else output.parent / f".{output.name}.staging-{uuid.uuid4().hex}"
    if not selected_output:
        stage.mkdir()
    try:
        stage_name = "subtitles"
        ass_path = stage / "production_subtitles.ass"
        subtitle_readback = production_subtitles.build_production_subtitles(
            cues,
            frame_width=int(source_probe["width"]),
            frame_height=int(source_probe["height"]),
            ass_path=ass_path,
            profile=profile,
            font_dirs=font_dirs,
        )
        subtitle_readback["ass_path"] = "production_subtitles.ass"
        _write_json(stage / "subtitle_readback.json", subtitle_readback)
        if selected_output:
            expected = [cue["cue_id"] for cue in cues]
            rendered = [item["cue_id"] for item in subtitle_readback["items"]]
            if not expected or rendered != expected:
                raise ProductionRenderError("selected subtitle coverage mismatch", stage=stage_name)
        if subtitle_readback["status"] != "passed":
            raise ProductionRenderError(
                f"subtitle profile violations: {subtitle_readback['violations'][:5]}",
                stage=stage_name,
            )

        stage_name = "render"
        work = stage / ".render_work"
        work.mkdir()
        filter_script = work / "filter_complex.txt"
        filter_script.write_text(
            build_filter_complex(
                timeline["cuts"],
                ass_path=ass_path,
                fonts_dir=Path(subtitle_readback["font"]["directory"]),
                separate_audio=adopted_audio is not None,
                frame_rate=str(source_probe.get("frame_rate") or "30/1"),
            ),
            encoding="utf-8",
            newline="\n",
        )
        final_video = stage / "final_video.mp4"
        command = build_encode_command(
            ffmpeg_path=ffmpeg,
            source_path=source_path,
            filter_script=filter_script,
            output_path=final_video,
            audio_path=adopted_audio[0] if adopted_audio else None,
            frame_rate=str(source_probe.get("frame_rate") or "30/1"),
        )
        result = run(command, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SECONDS)
        if result.returncode != 0 or not final_video.is_file():
            digest = hashlib.sha256((result.stderr or "").encode("utf-8")).hexdigest()
            (stage / "render_stderr_tail.txt").write_text(
                (result.stderr or "")[-4000:], encoding="utf-8"
            )
            raise ProductionRenderError(
                f"ffmpeg production render failed: exit={result.returncode}; stderr_sha256={digest}",
                stage=stage_name,
            )
        font_readback = ffmpeg_tiny.libass_font_readback(
            result.stderr, expected_families=(str(profile["font"]["family"]),)
        )
        font_evaluation = production_subtitles.evaluate_font_readback(
            font_readback, subtitle_readback=subtitle_readback
        )

        stage_name = "validation"
        validation = validate_production_video(
            video_path=final_video,
            timeline=timeline,
            subtitle_readback=subtitle_readback,
            source_path=source_path,
            source_probe=source_probe,
            font_readback=font_readback,
            font_evaluation=font_evaluation,
            work_dir=work,
            ffmpeg_path=ffmpeg,
            ffprobe_path=ffprobe,
            runner=run,
        )
        _write_json(stage / "validation_readback.json", validation)

        stage_name = "review"
        review_dir = stage / "review"
        review_dir.mkdir()
        sample_times = [
            (float(item["start_seconds"]) + float(item["end_seconds"])) / 2
            for item in _evenly_spaced(subtitle_readback["items"], 6)
        ]
        if sample_times:
            out12.render_contact_sheet(
                video_path=final_video,
                output_path=review_dir / "subtitle_contact_sheet.jpg",
                sample_times=sample_times,
                fps=_fps(str(source_probe.get("frame_rate") or "30/1")),
                ffmpeg_path=ffmpeg,
                runner=run,
            )
        shutil.rmtree(work)

        stage_name = "receipt"
        receipt = build_receipt(
            output=output,
            stage=stage,
            source_path=source_path,
            source_sha256=source_sha256,
            timeline_path=timeline_path,
            caption_path=caption_path,
            timeline=timeline,
            subtitle_readback=subtitle_readback,
            validation=validation,
            command=command,
            root=root,
            elapsed=time.monotonic() - started,
        )
        if adopted_audio:
            receipt["inputs"].update(audio_path=_display(audio_path, root), audio_sha256=audio_sha)
        _write_json(stage / "production_render_receipt.json", receipt)
        if not selected_output:
            if output.exists():
                shutil.rmtree(output)
            stage.rename(output)
    except Exception:
        if not selected_output and stage.exists():
            failed = output.parent / f".{output.name}.failed-{uuid.uuid4().hex[:8]}"
            stage.rename(failed)
        raise
    return {
        "output_dir": str(output),
        "final_video": str(output / "final_video.mp4"),
        "receipt": str(output / "production_render_receipt.json"),
        "video_sha256": receipt["artifact"]["sha256"],
        "validation_status": validation["status"],
        "failed_checks": [name for name, ok in validation["checks"].items() if not ok],
        "emoji_policy": subtitle_readback["emoji_policy"],
        "subtitle_profile_sha256": subtitle_readback["profile_sha256"],
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }


# --------------------------------------------------------------------------- validation


def validate_production_video(
    *,
    video_path: Path,
    timeline: Mapping[str, Any],
    subtitle_readback: Mapping[str, Any],
    source_path: Path,
    source_probe: Mapping[str, Any],
    font_readback: Mapping[str, Any],
    font_evaluation: Mapping[str, Any],
    work_dir: Path,
    ffmpeg_path: str,
    ffprobe_path: str,
    runner: ffmpeg_tiny.Runner,
) -> dict[str, Any]:
    items = list(subtitle_readback.get("items") or [])
    caption_readback = {
        "status": "passed",
        "cue_count": len(items),
        "overlap_count": sum(
            1
            for previous, current in zip(items, items[1:])
            if float(current["start_seconds"]) < float(previous["end_seconds"]) - 1e-6
        ),
        "negative_duration_count": sum(
            1 for item in items if float(item["end_seconds"]) <= float(item["start_seconds"])
        ),
        "orphan_cue_count": sum(
            1
            for item in items
            if float(item["end_seconds"]) > float(timeline["output_duration_seconds"]) + 0.05
        ),
    }
    if caption_readback["overlap_count"] or caption_readback["negative_duration_count"] or caption_readback["orphan_cue_count"]:
        caption_readback["status"] = "failed"
    base = out12.validate_rendered_video(
        video_path=video_path,
        timeline=dict(timeline),
        caption_readback=caption_readback,
        source_probe=dict(source_probe),
        ffmpeg_path=ffmpeg_path,
        ffprobe_path=ffprobe_path,
        runner=runner,
    )
    stream = _probe_streams(video_path, ffprobe_path=ffprobe_path, runner=runner)
    video = stream["video"]
    audio = stream["audio"]
    gop = _keyframe_readback(video_path, ffprobe_path=ffprobe_path, runner=runner)
    expected_keyint = keyframe_interval(str(source_probe.get("frame_rate") or "30/1"))
    presence = subtitle_presence_readback(
        video_path=video_path,
        source_path=source_path,
        timeline=timeline,
        subtitle_readback=subtitle_readback,
        work_dir=work_dir,
        ffmpeg_path=ffmpeg_path,
        runner=runner,
    )
    production_checks = {
        "youtube_h264_high": video.get("codec_name") == "h264"
        and str(video.get("profile") or "").lower() == "high",
        "youtube_progressive": video.get("field_order") in (None, "", "progressive", "unknown"),
        "youtube_yuv420p": video.get("pix_fmt") == "yuv420p",
        "youtube_bt709_tags": video.get("color_space") == "bt709"
        and video.get("color_primaries") == "bt709"
        and video.get("color_transfer") == "bt709",
        "youtube_b_frames_max_2": int(video.get("has_b_frames") or 0) <= MAX_CONSECUTIVE_B_FRAMES,
        "youtube_closed_gop_half_fps": gop["max_interval_frames"] is not None
        and gop["max_interval_frames"] <= expected_keyint,
        "youtube_aac_lc_48k_stereo": audio.get("codec_name") == "aac"
        and str(audio.get("profile") or "").upper() == "LC"
        and int(audio.get("sample_rate") or 0) == AUDIO_SAMPLE_RATE
        and int(audio.get("channels") or 0) == 2,
        "subtitle_profile_font_used": font_evaluation["status"] == "passed",
        "subtitles_visible_in_frames": presence["status"] == "passed",
    }
    checks = {**base["checks"], **production_checks}
    status = "passed" if all(checks.values()) else "failed"
    return {
        "schema_version": VALIDATION_SCHEMA_VERSION,
        "status": status,
        "checks": checks,
        "base_validation": base,
        "stream_detail": stream,
        "keyframes": {**gop, "expected_max_interval_frames": expected_keyint},
        "font_readback": dict(font_readback),
        "font_evaluation": dict(font_evaluation),
        "subtitle_presence": presence,
    }


def subtitle_presence_readback(
    *,
    video_path: Path,
    source_path: Path,
    timeline: Mapping[str, Any],
    subtitle_readback: Mapping[str, Any],
    work_dir: Path,
    ffmpeg_path: str,
    runner: ffmpeg_tiny.Runner,
) -> dict[str, Any]:
    """Compare the subtitle band of output frames with the same source frames.

    A burned cue must change the band noticeably; an unchanged band means the
    subtitle did not render (missing font, filter error, wrong timing).
    """

    layout = subtitle_readback["layout"]
    samples = _evenly_spaced(list(subtitle_readback.get("items") or []), SUBTITLE_PRESENCE_SAMPLE_COUNT)
    rows = []
    for index, item in enumerate(samples):
        output_time = (float(item["start_seconds"]) + float(item["end_seconds"])) / 2
        source_time = _source_time_for_output(timeline, output_time)
        if source_time is None:
            continue
        crop_left, band_top, crop_width, band_height = _subtitle_crop_box(layout, item)
        scaled_width = max(2, min(320, crop_width))
        crop = (
            f"crop={crop_width}:{band_height}:{crop_left}:{band_top},"
            f"scale={scaled_width}:-2:flags=area,format=gray"
        )
        output_frame = work_dir / f"presence_out_{index}.pgm"
        source_frame = work_dir / f"presence_src_{index}.pgm"
        for path, time_value, media in (
            (output_frame, output_time, video_path),
            (source_frame, source_time, source_path),
        ):
            runner(
                [
                    ffmpeg_path,
                    "-hide_banner",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    _seconds(time_value),
                    "-i",
                    str(media),
                    "-frames:v",
                    "1",
                    "-vf",
                    crop,
                    str(path),
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
        difference = _mean_abs_difference(output_frame, source_frame)
        rows.append(
            {
                "cue_id": item["cue_id"],
                "output_seconds": round(output_time, 3),
                "source_seconds": round(source_time, 3),
                "crop_box": {
                    "x": crop_left,
                    "y": band_top,
                    "width": crop_width,
                    "height": band_height,
                },
                "mean_abs_difference": difference,
                "visible": difference is not None and difference >= SUBTITLE_PRESENCE_MIN_MEAN_DIFF,
            }
        )
    passed = bool(rows) and all(row["visible"] for row in rows)
    if not samples:
        passed = True
    return {
        "status": "passed" if passed else "failed",
        "method": "subtitle crop mean absolute luma difference, output frame vs same source frame",
        "threshold": SUBTITLE_PRESENCE_MIN_MEAN_DIFF,
        "samples": rows,
    }


def _subtitle_crop_box(layout: Mapping[str, Any], item: Mapping[str, Any]) -> tuple[int, int, int, int]:
    """Return ``(left, top, width, height)`` covering the drawn subtitle box."""

    frame_width = int(layout["frame_width"])
    frame_height = int(layout["frame_height"])
    outline = int(layout["outline"])
    shadow = int(layout.get("shadow") or 0)
    line_count = max(1, int(item.get("line_count") or 1))
    band_height = min(frame_height, int(layout["line_height"]) * line_count + 2 * outline)
    band_top = max(0, min(frame_height - band_height, int(layout["anchor_y"]) - band_height))
    widths = [
        int(width)
        for width in (item.get("measured_width_by_line") or [])
        if isinstance(width, (int, float)) and width > 0
    ]
    if widths:
        pad = outline + shadow
        crop_width = min(frame_width, max(widths) + 2 * pad)
        anchor_x = int(layout.get("anchor_x", frame_width // 2))
        crop_left = max(0, min(frame_width - crop_width, anchor_x - crop_width // 2))
    else:
        crop_left = 0
        crop_width = frame_width
    return crop_left, band_top, crop_width, band_height


# --------------------------------------------------------------------------- receipt


def build_receipt(
    *,
    output: Path,
    stage: Path,
    source_path: Path,
    source_sha256: str,
    timeline_path: Path,
    caption_path: Path,
    timeline: Mapping[str, Any],
    subtitle_readback: Mapping[str, Any],
    validation: Mapping[str, Any],
    command: list[str],
    root: Path,
    elapsed: float,
) -> dict[str, Any]:
    video = stage / "final_video.mp4"
    stream = validation["stream_detail"]
    files = {
        name: _sha256(stage / name)
        for name in (
            "final_video.mp4",
            "production_subtitles.ass",
            "subtitle_readback.json",
            "validation_readback.json",
        )
    }
    return {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "feature_id": FEATURE_ID,
        "pipeline_version": PIPELINE_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "artifact": {
            "path": "final_video.mp4",
            "package_dir": _display(output, root),
            "sha256": files["final_video.mp4"],
            "byte_size": video.stat().st_size,
            "duration_seconds": validation["base_validation"]["media"]["duration_seconds"],
            "video": {
                key: stream["video"].get(key)
                for key in (
                    "codec_name",
                    "profile",
                    "level",
                    "width",
                    "height",
                    "pix_fmt",
                    "r_frame_rate",
                    "color_space",
                    "color_primaries",
                    "color_transfer",
                    "has_b_frames",
                    "bit_rate",
                )
            },
            "audio": {
                key: stream["audio"].get(key)
                for key in ("codec_name", "profile", "sample_rate", "channels", "bit_rate")
            },
        },
        "inputs": {
            "source_path": _display(source_path, root),
            "source_sha256": source_sha256,
            "timeline_path": _display(timeline_path, root),
            "timeline_sha256": _sha256(timeline_path),
            "caption_path": _display(caption_path, root),
            "caption_sha256": _sha256(caption_path),
            "restricted_to_cut_ids": timeline.get("restricted_to_cut_ids"),
            "cut_count": len(timeline.get("cuts") or []),
        },
        "subtitles": {
            "profile_id": subtitle_readback["profile_id"],
            "profile_sha256": subtitle_readback["profile_sha256"],
            "emoji_policy": subtitle_readback["emoji_policy"],
            "emoji_policy_decision": subtitle_readback.get("emoji_policy_decision"),
            "font_family": subtitle_readback["font"]["family"],
            "font_sha256": subtitle_readback["font"]["sha256"],
            "font_license": subtitle_readback["font"].get("license"),
            "ass_sha256": files["production_subtitles.ass"],
            "rendered_cue_count": subtitle_readback["rendered_cue_count"],
        },
        "encode": {
            "command": [
                part if not os.path.isabs(part) else Path(part).name for part in command
            ],
            "video": f"libx264 {VIDEO_PRESET} crf={VIDEO_CRF} high yuv420p bt709",
            "audio": f"aac_low {AUDIO_BITRATE} {AUDIO_SAMPLE_RATE}Hz stereo",
            "settings_reference": "YouTube Help: Recommended upload encoding settings (answer 1722171)",
        },
        "validation": {
            "status": validation["status"],
            "checks": validation["checks"],
            "validation_sha256": files["validation_readback.json"],
        },
        "files": files,
        "acceptance": {
            "production_render_acceptance": False,
            "recorded_by": "OUT-16 record-decision kind=production_render (human decision)",
            "decision_dir": DECISION_DIR_NAME,
            "record_command": acceptance_record_command(
                package_display=_display(output, root),
                video_sha256=files["final_video.mp4"],
            ),
        },
        "closed_gates": {
            "rights_status": "readback_only_not_approved_here",
            "upload_attempted": False,
            "public_use": False,
        },
        "elapsed_seconds": round(elapsed, 3),
    }


# --------------------------------------------------------------------------- acceptance (OUT-16)


def acceptance_record_command(*, package_display: str, video_sha256: str) -> list[str]:
    """The SH-11 command that records the human verdict on this exact video."""

    package = package_display.rstrip("/")
    return [
        "python",
        "-m",
        "src.cli.main",
        "record-decision",
        "--kind",
        DECISION_KIND,
        "--subject",
        f"rendered_video={package}/final_video.mp4",
        "--expect-sha256",
        f"rendered_video={video_sha256}",
        "--subject",
        f"production_render_receipt={package}/production_render_receipt.json",
        "--decision",
        "<decision.json: verdict accept|bounded_repair|reject, reviewer, reviewed_at, notes>",
        "--output",
        f"{package}/{DECISION_DIR_NAME}/production_render_decision.json",
    ]


def production_acceptance_status(package_dir: Path, *, root: Path) -> dict[str, Any]:
    """Read back whether a human accepted this exact production render.

    States: ``accepted`` / ``bounded_repair`` / ``rejected`` (latest current
    decision bound to the receipt's video sha256), ``pending`` (no decision),
    ``stale`` (a decision exists but the video bytes changed since), and
    ``artifact_changed`` (the video no longer matches its own render receipt).
    """

    from src.pipeline import decision_receipt

    package = Path(package_dir)
    receipt_path = package / "production_render_receipt.json"
    receipt = _read_json(receipt_path)
    if receipt.get("schema_version") != RECEIPT_SCHEMA_VERSION:
        raise ProductionRenderError("not a production render receipt", stage="acceptance")
    expected_sha = str(receipt["artifact"]["sha256"])
    video = package / str(receipt["artifact"]["path"])
    current_sha = _sha256(video) if video.is_file() else None
    decisions = []
    for path in decision_receipt.find_decision_receipts(package / DECISION_DIR_NAME):
        verified = decision_receipt.verify_decision(receipt_path=path, base_dir=root)
        if verified.get("kind") != DECISION_KIND:
            continue
        bound = next(
            (row for row in verified["subjects"] if row.get("role") == "rendered_video"), None
        )
        if bound is None or bound.get("recorded_sha256") != expected_sha:
            continue
        recorded_at = json.loads(path.read_text(encoding="utf-8")).get("recorded_at") or ""
        decisions.append({**verified, "recorded_at": recorded_at})
    decisions.sort(key=lambda row: row["recorded_at"])
    latest = decisions[-1] if decisions else None
    if current_sha != expected_sha:
        state = "artifact_changed"
    elif latest is None:
        state = "pending"
    elif latest["state"] != "current":
        state = "stale"
    else:
        state = {"accept": "accepted", "reject": "rejected"}.get(
            str(latest["verdict"]), str(latest["verdict"])
        )
    return {
        "state": state,
        "accepted": state == "accepted",
        "package_dir": _display(package, root),
        "video_sha256": expected_sha,
        "video_current_sha256": current_sha,
        "decision_count": len(decisions),
        "latest_decision": latest,
        "record_command": (receipt.get("acceptance") or {}).get("record_command"),
    }


# --------------------------------------------------------------------------- helpers


def _validate_timeline_against_source(
    timeline: Mapping[str, Any], source_probe: Mapping[str, Any]
) -> None:
    duration = float(source_probe["duration_seconds"])
    previous_out = 0.0
    for cut in timeline["cuts"]:
        start = float(cut["source_in_seconds"])
        end = float(cut["source_out_seconds"])
        if not (0.0 <= start < end <= duration + 0.05):
            raise ProductionRenderError(
                f"cut {cut.get('cut_id')} range {start}-{end} is outside the source", stage="inputs"
            )
        if float(cut["output_in_seconds"]) < previous_out - 1e-3:
            raise ProductionRenderError("timeline output ranges overlap", stage="inputs")
        previous_out = float(cut["output_out_seconds"])


def _probe_streams(
    path: Path, *, ffprobe_path: str, runner: ffmpeg_tiny.Runner
) -> dict[str, Any]:
    result = runner(
        [
            ffprobe_path,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,profile,level,width,height,pix_fmt,r_frame_rate,"
            "field_order,color_space,color_primaries,color_transfer,has_b_frames,bit_rate,"
            "sample_rate,channels",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    rows = json.loads(result.stdout or "{}").get("streams") or []
    video = next((row for row in rows if row.get("codec_type") == "video"), {})
    audio = next((row for row in rows if row.get("codec_type") == "audio"), {})
    return {"video": video, "audio": audio}


def _keyframe_readback(
    path: Path, *, ffprobe_path: str, runner: ffmpeg_tiny.Runner
) -> dict[str, Any]:
    result = runner(
        [
            ffprobe_path,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=flags",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=COMMAND_TIMEOUT_SECONDS,
    )
    flags = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    key_indexes = [index for index, value in enumerate(flags) if "K" in value]
    intervals = [b - a for a, b in zip(key_indexes, key_indexes[1:])]
    return {
        "packet_count": len(flags),
        "keyframe_count": len(key_indexes),
        "max_interval_frames": max(intervals) if intervals else (len(flags) or None),
    }


def _source_time_for_output(timeline: Mapping[str, Any], output_time: float) -> float | None:
    for cut in timeline["cuts"]:
        start = float(cut["output_in_seconds"])
        end = float(cut["output_out_seconds"])
        if start <= output_time < end:
            return float(cut["source_in_seconds"]) + (output_time - start)
    return None


def _mean_abs_difference(first: Path, second: Path) -> float | None:
    try:
        a = _read_pgm(first)
        b = _read_pgm(second)
    except (OSError, ValueError):
        return None
    if a[0] != b[0] or not a[1]:
        return None
    total = sum(abs(x - y) for x, y in zip(a[1], b[1]))
    return round(total / len(a[1]), 3)


def _read_pgm(path: Path) -> tuple[tuple[int, int], bytes]:
    data = path.read_bytes()
    parts: list[bytes] = []
    index = 0
    while len(parts) < 4:
        while data[index : index + 1].isspace():
            index += 1
        if data[index : index + 1] == b"#":
            while data[index : index + 1] not in (b"\n", b""):
                index += 1
            continue
        start = index
        while not data[index : index + 1].isspace():
            index += 1
        parts.append(data[start:index])
    if parts[0] != b"P5":
        raise ValueError("not a binary PGM")
    width, height, maxval = int(parts[1]), int(parts[2]), int(parts[3])
    if maxval > 255:
        raise ValueError("16-bit PGM not supported")
    pixels = data[index + 1 : index + 1 + width * height]
    return (width, height), pixels


def _evenly_spaced(items: list[Any], count: int) -> list[Any]:
    if len(items) <= count:
        return list(items)
    step = (len(items) - 1) / (count - 1)
    return [items[int(round(step * index))] for index in range(count)]


def _parse_srt(path: Path) -> list[dict[str, Any]]:
    blocks = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").split("\n\n")
    events = []
    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        timing = next((line for line in lines if "-->" in line), None)
        if timing is None:
            continue
        start_text, end_text = [part.strip() for part in timing.split("-->")]
        text_lines = lines[lines.index(timing) + 1 :]
        events.append(
            {
                "start_seconds": _srt_seconds(start_text),
                "end_seconds": _srt_seconds(end_text),
                "text": "\n".join(text_lines),
            }
        )
    return events


def _srt_seconds(value: str) -> float:
    clock, _, millis = value.replace(".", ",").partition(",")
    hours, minutes, seconds = (int(part) for part in clock.split(":"))
    return hours * 3600 + minutes * 60 + seconds + int(millis or 0) / 1000


def _fps(value: str) -> float:
    try:
        rate = float(Fraction(str(value)))
    except (ValueError, ZeroDivisionError):
        return 30.0
    return rate if rate > 0 and math.isfinite(rate) else 30.0


def _seconds(value: float) -> str:
    return f"{max(0.0, float(value)):.6f}"


def _escape_filter_path(path: Path) -> str:
    text = str(path).replace("\\", "/")
    return text.replace(":", "\\:").replace("'", "\\'")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProductionRenderError(f"invalid JSON {path}: {exc}", stage="inputs") from exc
    if not isinstance(payload, dict):
        raise ProductionRenderError(f"{path} must be a JSON object", stage="inputs")
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _display(path: Path, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(Path(path).resolve()).replace("\\", "/")
