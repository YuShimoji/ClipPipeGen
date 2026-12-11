"""OUT-13 explicit editorial-plan real-video candidate pipeline."""

from __future__ import annotations

from array import array
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from html import escape
from pathlib import Path, PurePosixPath
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from src.integrations.asset_fetch import yt_dlp_video
from src.integrations.render import ffmpeg_tiny
from src.integrations.render import real_video_pipeline as out12
from src.integrations.render.subtitle_overlay_visual_proof import (
    ED10L_KEIFONT_CANDIDATE_ID,
    _diagnostic_ass_style_for_candidate,
    _presentation_items,
    _subtitle_layout_contract,
    _write_ass,
)
from src.integrations.render.subtitle_preset_selector import select_subtitle_preset
from src.pipeline.transcript import validate_transcript

SCHEMA_VERSION = "clippipegen.out13.editorial_video_candidate.v4"
PLAN_SCHEMA_VERSION = "clippipegen.out13.editorial_plan.v4"
TIMELINE_SCHEMA_VERSION = "clippipegen.timeline_ir.v1"
SUBTITLE_READBACK_SCHEMA_VERSION = "clippipegen.out13.subtitle_presentation.v1"
MANIFEST_SCHEMA_VERSION = "clippipegen.out13.run_manifest.v4"
PIPELINE_VERSION = "out13-editorial-video-candidate-v4"
ARTIFACT_ID_PATTERN = re.compile(r"^clip-out13-editorial-video-candidate-v1-\d{3}$")
SUPPORTED_TRANSITIONS = frozenset({"sequence_start", "hard_cut"})
READY_STATE = "OUT13_CANDIDATE_005_IMMUTABLE_TRANSITIVELY_LINEAGE_BOUND_REVIEWABLE_V1"
DEFAULT_REVIEW_PORT = 8076
MIN_OUTPUT_SECONDS = 60.0
MAX_OUTPUT_SECONDS = 180.0
MIN_SELECTED_CUTS = 3
MIN_INTENTIONAL_OMITTED_SPANS = 2
MAX_SOURCE_UTILIZATION_RATIO = 0.90
EDITORIAL_FONT_SIZE_TO_FRAME_HEIGHT = 0.093
PCM_SAMPLE_RATE_HZ = 16000
PCM_CHANNELS = 1
PCM_SAMPLE_WIDTH_BYTES = 2
PCM_FRAME_SAMPLES = 320
PCM_MAX_ALIGNMENT_FRAMES = 5
PCM_MAX_DURATION_DELTA_SECONDS = 0.1
PCM_FINE_LAG_SEARCH_SAMPLES = PCM_FRAME_SAMPLES
PCM_FINE_LAG_MAX_POINTS = 8192
PCM_MIN_WAVEFORM_SIMILARITY = 0.90
PCM_MAX_GAIN_ALIGNED_NRMSE = 0.45
PCM_MIN_COVERAGE_RATIO = 0.999
PCM_MIN_GAIN_RATIO = 0.8
PCM_MAX_GAIN_RATIO = 1.2
YOUTUBE_PROVIDER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")


class EditorialVideoCandidateError(Exception):
    """Raised when an OUT-13 stage cannot produce reviewable evidence."""

    def __init__(self, message: str, *, stage: str = "unknown") -> None:
        super().__init__(message)
        self.stage = stage


def build_editorial_video_candidate(
    *,
    artifact_id: str,
    source_path: Path,
    editorial_plan_path: Path,
    transcript_path: Path,
    caption_track_path: Path,
    rights_manifest_path: Path,
    output_dir: Path,
    source_identity: str | None = None,
    resume: bool = False,
    force: bool = False,
    review_port: int = DEFAULT_REVIEW_PORT,
    ffmpeg_path: str | Path | None = None,
    ffprobe_path: str | Path | None = None,
    base_dir: Path | None = None,
    runner: ffmpeg_tiny.Runner = subprocess.run,
) -> dict[str, Any]:
    """Build one caption-evidence-bound editorial representative video."""

    started = time.monotonic()
    root = (base_dir or Path.cwd()).resolve()
    output = _resolved(root, output_dir)
    run_journal_dir = _validated_run_journal_dir(output)
    stage: Path | None = None
    fingerprint: str | None = None
    current_stage = "source_resolution"
    try:
        _validate_artifact_id(artifact_id)
        if resume and force:
            raise EditorialVideoCandidateError(
                "--resume and --force are mutually exclusive", stage=current_stage
            )
        if not 1 <= int(review_port) <= 65535:
            raise EditorialVideoCandidateError(
                "review port must be between 1 and 65535", stage=current_stage
            )
        tools = ffmpeg_tiny.preflight_tools(
            ffmpeg_path=ffmpeg_path,
            ffprobe_path=ffprobe_path,
            runner=runner,
        )
        if tools.get("status") != "passed":
            raise EditorialVideoCandidateError(
                f"FFmpeg preflight failed: {tools.get('failure_reason')}",
                stage=current_stage,
            )
        ffmpeg = str(tools["ffmpeg"]["path"])
        ffprobe = str(tools["ffprobe"]["path"])
        source = _resolved(root, source_path)
        plan_path = _resolved(root, editorial_plan_path)
        transcript = _resolved(root, transcript_path)
        caption_track = _resolved(root, caption_track_path)
        rights_manifest = _resolved(root, rights_manifest_path)
        resolved = out12.resolve_source(
            root=root,
            source_path=source,
            intake_identity=None,
            source_identity=source_identity,
            rights_manifest_path=rights_manifest,
            caption_track_path=caption_track,
            authority_readback_path=None,
            caption_mode="sidecar",
        )
        if resolved["caption_track_path"] is None:
            raise EditorialVideoCandidateError(
                "OUT-13 requires a provider/provenance-bound sidecar caption track",
                stage=current_stage,
            )
        source_probe = out12.probe_media_detail(
            resolved["source_path"], ffprobe_path=ffprobe, runner=runner
        )
        if (
            source_probe["video_stream_count"] != 1
            or source_probe["audio_stream_count"] != 1
        ):
            raise EditorialVideoCandidateError(
                "source must contain exactly one primary video and audio stream",
                stage=current_stage,
            )
        plan = _read_json(plan_path, "editorial plan")
        transcript_payload = _read_json(transcript, "transcript")
        transcript_issues = validate_transcript(transcript_payload)
        if transcript_issues:
            issue = transcript_issues[0]
            raise EditorialVideoCandidateError(
                f"canonical transcript validation failed: {issue.code} ({issue.field})",
                stage=current_stage,
            )
        caption_events = out12.load_caption_events(resolved["caption_track_path"])
        authority_binding = _validate_authority_binding(
            root=root,
            plan=plan,
            artifact_id=artifact_id,
            resolved=resolved,
            transcript_path=transcript,
            transcript=transcript_payload,
            caption_track_path=caption_track,
            rights_manifest_path=rights_manifest,
            ffmpeg_path=ffmpeg,
            runner=runner,
        )
        timeline = build_editorial_timeline(
            plan=plan,
            source_identity=resolved["source_identity"],
            source_sha256=resolved["source_sha256"],
            source_duration_seconds=float(source_probe["duration_seconds"]),
            transcript=transcript_payload,
            caption_events=caption_events,
        )
        style = _diagnostic_ass_style_for_candidate(ED10L_KEIFONT_CANDIDATE_ID)
        font_file = Path(str(style.get("resolved_font_file") or ""))
        font_sha256 = _sha256(font_file) if font_file.is_file() else None
        _validate_font_binding(
            plan=plan,
            artifact_id=artifact_id,
            style=style,
            font_sha256=font_sha256,
        )
        fingerprint_payload = {
            "artifact_id": artifact_id,
            "pipeline_version": PIPELINE_VERSION,
            "source_identity": resolved["source_identity"],
            "source_sha256": resolved["source_sha256"],
            "source_probe": source_probe,
            "editorial_plan_sha256": _sha256(plan_path),
            "transcript_sha256": _sha256(transcript),
            "caption_sha256": resolved["caption_sha256"],
            "rights_sha256": resolved["rights_sha256"],
            "typography_candidate_id": ED10L_KEIFONT_CANDIDATE_ID,
            "resolved_font_file_sha256": font_sha256,
            "authority_binding": authority_binding,
            "review_port": int(review_port),
        }
        fingerprint = out12.content_fingerprint(fingerprint_payload)
        if resume:
            resumed = resume_existing_output(
                output_dir=output,
                input_fingerprint=fingerprint,
                artifact_id=artifact_id,
                run_journal_dir=run_journal_dir,
            )
            resumed["elapsed_seconds"] = round(time.monotonic() - started, 3)
            return resumed
        _validate_output_allocation(output=output, artifact_id=artifact_id, force=force)
        output.parent.mkdir(parents=True, exist_ok=True)
        stage = output.parent / f".{output.name}.staging-{uuid.uuid4().hex}"
        stage.mkdir()

        _write_json(stage / "editorial_plan.json", plan)
        _write_json(stage / "timeline_ir.json", timeline)
        _write_json(
            stage / "provenance_snapshot.json",
            {
                "schema_version": SCHEMA_VERSION,
                "artifact_id": artifact_id,
                "source_identity": resolved["source_identity"],
                "provider_locator": (plan.get("source") or {}).get("provider_locator"),
                "source_path": _display_path(resolved["source_path"], root),
                "source_sha256": resolved["source_sha256"],
                "source_byte_size": resolved["source_byte_size"],
                "source_probe": source_probe,
                "caption_authority": {
                    **authority_binding["caption"],
                    "overlay_burn_in_applied": True,
                    "native_dialogue_caption_pixels_observed_in_selected_ranges": None,
                    "double_display_status": "unverified",
                },
                "transcript": {
                    "path": _display_path(transcript, root),
                    "sha256": _sha256(transcript),
                    "engine": (transcript_payload.get("stt") or {}).get("engine"),
                    "selected_segment_count": len(
                        _selected_transcript_segments(timeline)
                    ),
                },
                "rights": resolved["rights"],
                "authority_binding": authority_binding,
                "visual_observation": {
                    "status": "unverified",
                    "observation_class": "none",
                    "machine_validation_passed": False,
                    "note": "No visual observation result is inferred from machine validation.",
                },
                "closed_gates": _closed_gates(),
            },
        )
        _write_json(stage / "authority_binding.json", authority_binding)
        _write_json(
            stage / "transcript_authority_snapshot.json",
            {
                "schema_version": SCHEMA_VERSION,
                "source_transcript_sha256": _sha256(transcript),
                "segments": _selected_transcript_segments(timeline),
                "authority_scope": "caption_text_and_timing_only_no_speaker_or_lyric_inference",
            },
        )

        current_stage = "caption_remap_and_presentation"
        caption_rows = out12.remap_caption_events(caption_events, timeline["cuts"])
        _attach_caption_ids(timeline["cuts"], caption_rows)
        out12.validate_timeline_ir(timeline)
        _write_json(stage / "timeline_ir.json", timeline)
        caption_authority = {
            **authority_binding["caption"],
            "overlay_burn_in_applied": True,
            "duplicate_overlay_rejected": False,
            "native_pixels_preserved": False,
            "double_display_status": "unverified",
        }
        caption_readback = out12.build_caption_readback(
            caption_mode="official_sidecar",
            caption_authority=caption_authority,
            caption_rows=caption_rows,
            source_caption_sha256=resolved["caption_sha256"],
            timeline_duration_seconds=float(timeline["output_duration_seconds"]),
        )
        _apply_out13_caption_integrity(
            caption_readback=caption_readback,
            caption_rows=caption_rows,
            caption_events=caption_events,
            cuts=timeline["cuts"],
        )
        _write_json(stage / "caption_readback.json", caption_readback)
        _write_text(stage / "captions.srt", out12.render_srt(caption_rows))
        layout = _editorial_subtitle_layout_contract(
            frame_width=int(source_probe["width"]),
            frame_height=int(source_probe["height"]),
            dimension_source="ffprobe_source_video",
            diagnostic_ass_style=style,
        )
        raw_subtitle_items = [
            {
                "subtitle_id": row["caption_id"],
                "cut_id": row["cut_id"],
                "status": "included",
                "render_start_seconds": row["output_start_seconds"],
                "render_end_seconds": row["output_end_seconds"],
                "text": _caption_text_for_presentation(row["text"]),
                "authority_text": row["text"],
                "source_type": authority_binding["caption"]["classification"],
                "source_segment_ids": _transcript_ids_for_caption_row(
                    row, timeline["cuts"]
                ),
            }
            for row in caption_rows
        ]
        presentation_items = _presentation_items(raw_subtitle_items, layout=layout)
        selector = select_subtitle_preset(
            {
                "speaker_id": "unknown",
                "speaker_role": "unknown",
                "emotion": "neutral",
                "intensity": 0,
                "utterance_role": "dialogue",
                "readability_priority": "maximum",
            }
        )
        subtitle_readback = build_subtitle_presentation_readback(
            layout=layout,
            presentation_items=presentation_items,
            selector=selector,
            caption_readback=caption_readback,
            font_sha256=font_sha256,
        )
        _write_json(stage / "subtitle_presentation_readback.json", subtitle_readback)
        if subtitle_readback["status"] != "passed":
            raise EditorialVideoCandidateError(
                "subtitle presentation validation failed: "
                f"{len(subtitle_readback['violations'])} violation(s)",
                stage=current_stage,
            )
        ass_path = stage / "editorial_subtitles.ass"
        _write_ass(ass_path, presentation_items, layout=layout, review_label=None)

        current_stage = "render"
        final_video = stage / "final_video.mp4"
        render = render_editorial_timeline(
            source_path=resolved["source_path"],
            video_path=final_video,
            cuts=timeline["cuts"],
            ass_path=ass_path,
            font_file=font_file,
            ffmpeg_path=ffmpeg,
            runner=runner,
        )

        current_stage = "media_validation"
        validation = out12.validate_rendered_video(
            video_path=final_video,
            timeline=timeline,
            caption_readback=caption_readback,
            source_probe=source_probe,
            ffmpeg_path=ffmpeg,
            ffprobe_path=ffprobe,
            runner=runner,
        )
        validation["schema_version"] = SCHEMA_VERSION
        validation["state"] = (
            READY_STATE
            if validation["status"] == "passed"
            else "OUT13_VALIDATION_FAILED"
        )
        validation["render"] = render
        validation["input_fingerprint"] = fingerprint
        validation["caption_validation"].update(
            {
                "split_at_cut_boundary_count": caption_readback[
                    "split_at_cut_boundary_count"
                ],
                "duplicate_cue_count": caption_readback["duplicate_cue_count"],
                "mapping_coverage_ratio": caption_readback["mapping_coverage_ratio"],
            }
        )
        validation["authority_binding"] = {
            "status": authority_binding["status"],
            "artifact_id": artifact_id,
            "source_sha256": authority_binding["source_sha256"],
            "transcript_sha256": authority_binding["transcript_sha256"],
            "caption_sha256": authority_binding["caption_sha256"],
            "rights_sha256": authority_binding["rights_sha256"],
            "resolved_font_file_sha256": font_sha256,
        }
        validation["visual_observation"] = {
            "status": "unverified",
            "observation_class": "none",
            "double_display_status": "unverified",
        }
        validation["editorial_checks"] = {
            "explicit_plan": timeline["selection_mode"]
            == "explicit_caption_evidence_editorial_plan",
            "selected_cut_count": timeline["cut_count"] >= MIN_SELECTED_CUTS,
            "intentional_omitted_spans": timeline["intentional_omitted_span_count"]
            >= MIN_INTENTIONAL_OMITTED_SPANS,
            "source_shortening": timeline["source_utilization_ratio"]
            <= MAX_SOURCE_UTILIZATION_RATIO,
            "caption_evidence_bound": all(
                bool(cut.get("transcript_segment_ids")) for cut in timeline["cuts"]
            ),
            "caption_boundary_integrity": caption_readback[
                "split_at_cut_boundary_count"
            ]
            == 0,
            "caption_mapping_complete": caption_readback["mapping_coverage_ratio"]
            == 1.0,
            "duplicate_cues": caption_readback["duplicate_cue_count"] == 0,
            "authority_binding": authority_binding["status"] == "passed",
            "subtitle_presentation": subtitle_readback["status"] == "passed",
        }
        if not all(validation["editorial_checks"].values()):
            validation["status"] = "failed"
        _write_json(stage / "validation_readback.json", validation)
        if validation["status"] != "passed":
            raise EditorialVideoCandidateError(
                "rendered editorial media validation failed",
                stage=current_stage,
            )

        current_stage = "review_package"
        review = build_review_package(
            artifact_id=artifact_id,
            plan_sha256=_sha256(plan_path),
            stage=stage,
            timeline=timeline,
            resolved=resolved,
            validation=validation,
            subtitle_readback=subtitle_readback,
            source_probe=source_probe,
            review_port=int(review_port),
            ffmpeg_path=ffmpeg,
            runner=runner,
        )
        pipeline_state = {
            "schema_version": SCHEMA_VERSION,
            "artifact_id": artifact_id,
            "state": READY_STATE,
            "ready": True,
            "input_fingerprint": fingerprint,
            "source_identity": resolved["source_identity"],
            "source_sha256": resolved["source_sha256"],
            "final_video_sha256": validation["media"]["sha256"],
            "source_duration_seconds": source_probe["duration_seconds"],
            "output_duration_seconds": validation["media"]["duration_seconds"],
            "source_utilization_ratio": timeline["source_utilization_ratio"],
            "cut_count": timeline["cut_count"],
            "omitted_span_count": len(timeline["omitted_ranges"]),
            "review_entrypoint": "review/index.html",
            "closed_gates": _closed_gates(),
        }
        _write_json(stage / "pipeline_state.json", pipeline_state)

        current_stage = "manifest"
        manifest = build_run_manifest(
            artifact_id=artifact_id,
            stage=stage,
            input_fingerprint=fingerprint,
            resolved=resolved,
            source_probe=source_probe,
            timeline=timeline,
            subtitle_readback=subtitle_readback,
            validation=validation,
            review=review,
            plan_sha256=_sha256(plan_path),
            transcript_sha256=_sha256(transcript),
        )
        _write_json(stage / "run_manifest.json", manifest)
        validate_run_manifest(stage, manifest, expected_artifact_id=artifact_id)
        _promote_output_immutable(stage=stage, output=output)
        stage = None
        validate_run_manifest(output, manifest, expected_artifact_id=artifact_id)
        package_tree_digest = _package_tree_digest(output)
        return {
            "artifact_id": artifact_id,
            "state": READY_STATE,
            "output_dir": output,
            "final_video": output / "final_video.mp4",
            "editorial_plan": output / "editorial_plan.json",
            "timeline_ir": output / "timeline_ir.json",
            "caption_readback": output / "caption_readback.json",
            "subtitle_presentation_readback": output
            / "subtitle_presentation_readback.json",
            "validation_readback": output / "validation_readback.json",
            "run_manifest": output / "run_manifest.json",
            "review_index": output / "review" / "index.html",
            "review_url": f"http://127.0.0.1:{review_port}/review/index.html",
            "open_command": str(output / "review" / "open_preview.ps1"),
            "source_identity": resolved["source_identity"],
            "source_sha256": resolved["source_sha256"],
            "source_duration_seconds": source_probe["duration_seconds"],
            "duration_seconds": validation["media"]["duration_seconds"],
            "cut_count": timeline["cut_count"],
            "omitted_span_count": len(timeline["omitted_ranges"]),
            "video_sha256": validation["media"]["sha256"],
            "manifest_sha256": manifest["manifest_self_integrity"]["sha256"],
            "resolved_font_family": style.get("resolved_font_family"),
            "resolved_font_file": style.get("resolved_font_file"),
            "package_tree_digest": package_tree_digest,
            "run_journal_dir": run_journal_dir,
            "resume": False,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    except Exception as exc:
        failure_evidence_dir: Path | None = None
        if stage is not None and stage.exists():
            failure_evidence_dir = (
                run_journal_dir / "failed_stages" / f"{stage.name}-{uuid.uuid4().hex}"
            )
            failure_evidence_dir.parent.mkdir(parents=True, exist_ok=True)
            stage.replace(failure_evidence_dir)
        error = (
            exc
            if isinstance(exc, EditorialVideoCandidateError)
            else EditorialVideoCandidateError(str(exc), stage=current_stage)
        )
        write_failure_state(
            artifact_id=artifact_id,
            output_dir=output,
            run_journal_dir=run_journal_dir,
            stage=error.stage,
            message=str(error),
            input_fingerprint=fingerprint,
            failure_evidence_dir=failure_evidence_dir,
        )
        raise error


def build_editorial_timeline(
    *,
    plan: dict[str, Any],
    source_identity: str,
    source_sha256: str,
    source_duration_seconds: float,
    transcript: dict[str, Any],
    caption_events: list[dict[str, Any]],
    plan_schema_version: str = PLAN_SCHEMA_VERSION,
    profile_schema_version: str = SCHEMA_VERSION,
    min_output_seconds: float = MIN_OUTPUT_SECONDS,
    max_output_seconds: float = MAX_OUTPUT_SECONDS,
    min_selected_cuts: int = MIN_SELECTED_CUTS,
    min_intentional_omitted_spans: int = MIN_INTENTIONAL_OMITTED_SPANS,
    max_source_utilization_ratio: float = MAX_SOURCE_UTILIZATION_RATIO,
    min_semantic_section_count: int = 3,
    selection_mode: str = "explicit_caption_evidence_editorial_plan",
) -> dict[str, Any]:
    if plan.get("schema_version") != plan_schema_version:
        raise EditorialVideoCandidateError(
            "editorial plan schema mismatch", stage="timeline_selection"
        )
    source = plan.get("source") or {}
    if (
        source.get("identity") != source_identity
        or source.get("sha256") != source_sha256
    ):
        raise EditorialVideoCandidateError(
            "editorial plan source identity or SHA does not match input",
            stage="timeline_selection",
        )
    planned_duration = float(source.get("duration_seconds") or 0.0)
    if abs(planned_duration - source_duration_seconds) > 0.1:
        raise EditorialVideoCandidateError(
            "editorial plan source duration does not match input",
            stage="timeline_selection",
        )
    transcript_rows = {
        str(row.get("id")): row
        for row in transcript.get("segments") or []
        if isinstance(row, dict) and row.get("id")
    }
    cuts_in = plan.get("cuts") or []
    if not isinstance(cuts_in, list) or len(cuts_in) < min_selected_cuts:
        raise EditorialVideoCandidateError(
            f"editorial plan requires at least {min_selected_cuts} selected cut(s)",
            stage="timeline_selection",
        )
    cuts: list[dict[str, Any]] = []
    output_cursor = 0.0
    previous_source_end = 0.0
    for order, row in enumerate(cuts_in, start=1):
        if not isinstance(row, dict) or int(row.get("output_order") or 0) != order:
            raise EditorialVideoCandidateError(
                "editorial plan output_order must be contiguous",
                stage="timeline_selection",
            )
        start = float(row.get("source_in_seconds") or 0.0)
        end = float(row.get("source_out_seconds") or 0.0)
        if (
            start < previous_source_end - 0.001
            or end <= start
            or end > source_duration_seconds + 0.05
        ):
            raise EditorialVideoCandidateError(
                f"invalid chronological range for cut {order}",
                stage="timeline_selection",
            )
        segment_ids = [
            str(value) for value in row.get("direct_evidence_segment_ids") or []
        ]
        if not segment_ids or any(
            value not in transcript_rows for value in segment_ids
        ):
            raise EditorialVideoCandidateError(
                f"cut {order} has missing direct transcript evidence",
                stage="timeline_selection",
            )
        eligible_segment_ids = [
            segment_id
            for segment_id, segment in transcript_rows.items()
            if float(segment.get("start_seconds") or 0.0) >= start - 0.001
            and float(segment.get("end_seconds") or 0.0) <= end + 0.001
            and float(segment.get("end_seconds") or 0.0)
            > float(segment.get("start_seconds") or 0.0)
        ]
        if segment_ids != eligible_segment_ids:
            raise EditorialVideoCandidateError(
                f"cut {order} direct transcript evidence must exactly match the selected range",
                stage="timeline_selection",
            )
        split_segment_ids = [
            segment_id
            for segment_id, segment in transcript_rows.items()
            if _ranges_overlap(
                start,
                end,
                float(segment.get("start_seconds") or 0.0),
                float(segment.get("end_seconds") or 0.0),
            )
            and segment_id not in eligible_segment_ids
        ]
        if split_segment_ids:
            raise EditorialVideoCandidateError(
                f"cut {order} splits transcript utterance(s): {', '.join(split_segment_ids)}",
                stage="timeline_selection",
            )
        context = row.get("context_evidence") or {}
        context_segment_ids = [str(value) for value in context.get("segment_ids") or []]
        if (
            not str(row.get("section") or "").strip()
            or not str(row.get("selection_reason") or "").strip()
            or not str(row.get("editorial_role") or "").strip()
            or not str(context.get("continuity_note") or "").strip()
            or any(value not in transcript_rows for value in context_segment_ids)
        ):
            raise EditorialVideoCandidateError(
                f"cut {order} is missing semantic/context evidence",
                stage="timeline_selection",
            )
        transition = str(row.get("transition") or "")
        if (
            transition not in SUPPORTED_TRANSITIONS
            or (order == 1 and transition != "sequence_start")
            or (order > 1 and transition != "hard_cut")
        ):
            raise EditorialVideoCandidateError(
                f"unsupported transition for cut {order}: {transition or '<missing>'}",
                stage="timeline_selection",
            )
        eligible_caption_ids = _eligible_caption_event_ids(
            caption_events, start=start, end=end
        )
        split_caption_ids = _split_caption_event_ids(
            caption_events, start=start, end=end
        )
        if split_caption_ids:
            raise EditorialVideoCandidateError(
                f"cut {order} splits caption cue(s): {', '.join(split_caption_ids)}",
                stage="timeline_selection",
            )
        if not eligible_caption_ids:
            raise EditorialVideoCandidateError(
                f"cut {order} has no eligible caption mapping",
                stage="timeline_selection",
            )
        duration = end - start
        output_end = output_cursor + duration
        cuts.append(
            {
                "cut_id": str(row.get("cut_id") or f"cut_{order:03d}"),
                "cut_order": order,
                "section": str(row["section"]),
                "editorial_role": str(row["editorial_role"]),
                "source_identity": source_identity,
                "source_in_seconds": round(start, 6),
                "source_out_seconds": round(end, 6),
                "output_in_seconds": round(output_cursor, 6),
                "output_out_seconds": round(output_end, 6),
                "duration_seconds": round(duration, 6),
                "selection_reason": str(row["selection_reason"]),
                "continuity_context": str(context["continuity_note"]),
                "context_evidence": context,
                "transcript_segment_ids": segment_ids,
                "direct_evidence_segment_ids": segment_ids,
                "context_segment_ids": context_segment_ids,
                "eligible_caption_event_ids": eligible_caption_ids,
                "transition": transition,
                "caption_ids": [],
            }
        )
        output_cursor = output_end
        previous_source_end = end
    if not min_output_seconds <= output_cursor <= max_output_seconds:
        raise EditorialVideoCandidateError(
            "editorial output duration must be between "
            f"{min_output_seconds:g} and {max_output_seconds:g} seconds",
            stage="timeline_selection",
        )
    utilization = output_cursor / source_duration_seconds
    if utilization > max_source_utilization_ratio:
        raise EditorialVideoCandidateError(
            "editorial output is not clearly shorter than the source",
            stage="timeline_selection",
        )
    omitted = _validate_omitted_ranges(
        plan.get("omitted_ranges") or [],
        cuts=cuts,
        source_duration_seconds=source_duration_seconds,
        transcript_rows=transcript_rows,
    )
    intentional = [row for row in omitted if row.get("intentional_editorial_omission")]
    if len(intentional) < min_intentional_omitted_spans:
        raise EditorialVideoCandidateError(
            "editorial plan requires at least "
            f"{min_intentional_omitted_spans} intentional omitted span(s)",
            stage="timeline_selection",
        )
    if len({cut["section"] for cut in cuts}) < min_semantic_section_count:
        raise EditorialVideoCandidateError(
            "editorial plan requires at least "
            f"{min_semantic_section_count} evidence-bound section(s)",
            stage="timeline_selection",
        )
    if not caption_events:
        raise EditorialVideoCandidateError(
            "editorial plan requires caption events", stage="timeline_selection"
        )
    timeline = {
        "schema_version": TIMELINE_SCHEMA_VERSION,
        "profile_schema_version": profile_schema_version,
        "source_identity": source_identity,
        "source_sha256": source_sha256,
        "source_duration_seconds": round(source_duration_seconds, 6),
        "output_duration_seconds": round(output_cursor, 6),
        "source_utilization_ratio": round(utilization, 6),
        "selection_mode": selection_mode,
        "chronology_preserved": True,
        "causal_order_preserved": True,
        "uniform_sampling_used": False,
        "arbitrary_thirds_used": False,
        "semantic_section_count": len({cut["section"] for cut in cuts}),
        "cut_count": len(cuts),
        "intentional_omitted_span_count": len(intentional),
        "omitted_ranges": omitted,
        "cuts": cuts,
    }
    if profile_schema_version == SCHEMA_VERSION:
        timeline["out13_schema_version"] = SCHEMA_VERSION
    out12.validate_timeline_ir(timeline)
    return timeline


def _validate_omitted_ranges(
    rows: list[dict[str, Any]],
    *,
    cuts: list[dict[str, Any]],
    source_duration_seconds: float,
    transcript_rows: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        raise EditorialVideoCandidateError(
            "omitted_ranges must be a list", stage="timeline_selection"
        )
    normalized: list[dict[str, Any]] = []
    expected_complement = _source_complement(
        cuts=cuts, source_duration_seconds=source_duration_seconds
    )
    if len(rows) != len(expected_complement):
        raise EditorialVideoCandidateError(
            "omitted ranges must exactly describe the source complement",
            stage="timeline_selection",
        )
    previous_end = -1.0
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise EditorialVideoCandidateError(
                f"invalid omitted range {index}", stage="timeline_selection"
            )
        start = float(row.get("source_in_seconds") or 0.0)
        end = float(row.get("source_out_seconds") or 0.0)
        expected_start, expected_end = expected_complement[index - 1]
        if (
            end <= start
            or start < previous_end - 0.001
            or start < 0
            or end > source_duration_seconds + 0.05
            or abs(start - expected_start) > 0.002
            or abs(end - expected_end) > 0.002
        ):
            raise EditorialVideoCandidateError(
                f"omitted range {index} is unsorted or differs from the source complement",
                stage="timeline_selection",
            )
        if any(
            min(end, float(cut["source_out_seconds"]))
            - max(start, float(cut["source_in_seconds"]))
            > 0.02
            for cut in cuts
        ):
            raise EditorialVideoCandidateError(
                f"omitted range {index} overlaps a selected cut",
                stage="timeline_selection",
            )
        segment_ids = [str(value) for value in row.get("transcript_segment_ids") or []]
        if any(value not in transcript_rows for value in segment_ids):
            raise EditorialVideoCandidateError(
                f"omitted range {index} references a missing transcript segment",
                stage="timeline_selection",
            )
        eligible_segment_ids = [
            segment_id
            for segment_id, segment in transcript_rows.items()
            if float(segment.get("start_seconds") or 0.0) >= start - 0.001
            and float(segment.get("end_seconds") or 0.0) <= end + 0.001
            and float(segment.get("end_seconds") or 0.0)
            > float(segment.get("start_seconds") or 0.0)
        ]
        if segment_ids != eligible_segment_ids:
            raise EditorialVideoCandidateError(
                f"omitted range {index} transcript ledger mismatch",
                stage="timeline_selection",
            )
        if not str(row.get("omission_reason") or "").strip():
            raise EditorialVideoCandidateError(
                f"omitted range {index} has no reason", stage="timeline_selection"
            )
        normalized.append(
            {
                **row,
                "omitted_id": str(row.get("omitted_id") or f"omit_{index:03d}"),
                "source_in_seconds": round(start, 6),
                "source_out_seconds": round(end, 6),
                "duration_seconds": round(end - start, 6),
                "transcript_segment_ids": segment_ids,
                "intentional_editorial_omission": bool(
                    row.get("intentional_editorial_omission")
                ),
            }
        )
        previous_end = end
    return normalized


def build_subtitle_presentation_readback(
    *,
    layout: dict[str, Any],
    presentation_items: list[dict[str, Any]],
    selector: dict[str, Any],
    caption_readback: dict[str, Any],
    font_sha256: str | None,
) -> dict[str, Any]:
    values = layout["values"]
    style = layout["diagnostic_ass_style"]
    safe_width = (
        int(layout["frame"]["width"])
        - int(values["margin_l"])
        - int(values["margin_r"])
    )
    rows = []
    violations = []
    for item in presentation_items:
        bbox = item.get("font_bbox_wrap_readback") or {}
        selected = bbox.get("selected_measurement") or {}
        measured_widths = [
            float(value)
            for value in bbox.get("measured_width_by_line") or []
            if isinstance(value, (int, float))
        ]
        measured_width = float(
            selected.get("width")
            or (bbox.get("wrap_algorithm") or {}).get("selected_max_line_width")
            or max(measured_widths, default=0.0)
            or 0.0
        )
        line_count = int(item.get("wrapped_line_count") or 1)
        duration = float(item["display_end_seconds"]) - float(
            item["display_start_seconds"]
        )
        row = {
            "subtitle_id": item["subtitle_id"],
            "display_start_seconds": item["display_start_seconds"],
            "display_end_seconds": item["display_end_seconds"],
            "duration_seconds": round(duration, 6),
            "wrapped_lines": item.get("wrapped_lines") or [],
            "wrapped_line_count": line_count,
            "measured_width_pixels": round(measured_width, 3),
            "safe_width_pixels": safe_width,
            "orphan_prevention_applied": bool(item.get("orphan_prevention_applied")),
            "suspicious_tail_line_present": bool(
                item.get("suspicious_tail_line_present")
            ),
        }
        if line_count > 2:
            violations.append(f"{item['subtitle_id']}:more_than_two_lines")
        if measured_width > safe_width + 1:
            violations.append(f"{item['subtitle_id']}:safe_width_overflow")
        if duration <= 0:
            violations.append(f"{item['subtitle_id']}:nonpositive_duration")
        if row["suspicious_tail_line_present"]:
            violations.append(f"{item['subtitle_id']}:suspicious_tail_line")
        rows.append(row)
    status = (
        "passed"
        if presentation_items
        and not violations
        and caption_readback.get("status") == "passed"
        else "failed"
    )
    return {
        "schema_version": SUBTITLE_READBACK_SCHEMA_VERSION,
        "status": status,
        "renderer": "ffmpeg_ass_libass",
        "typography_decoration_candidate_id": style.get(
            "typography_decoration_candidate_id"
        ),
        "requested_font_family": style.get("requested_font_family"),
        "resolved_font_family": style.get("resolved_font_family"),
        "resolved_font_file": style.get("resolved_font_file"),
        "resolved_font_file_sha256": font_sha256,
        "font_file_status": style.get("font_file_status"),
        "typography": {
            "font_size_pixels": values["font_size"],
            "line_height_pixels": values["line_height"],
            "presentation_mode": layout["mode"],
            "size_policy": "editorial_readability_two_line_maximum",
        },
        "body_text": {
            "fill": style.get("text_fill"),
            "stable_policy_token": selector["style_tokens"]["body_text_color_token"],
        },
        "badge_accent": {
            "speaker_identity_verified": False,
            "badge_rendered": False,
            "badge_omission_reason": "speaker identity is not inferred from caption text",
            "resolved_badge_fill": style.get("badge_fill"),
            "resolved_badge_outline": style.get("badge_outline"),
            "selector_badge_token": selector["style_tokens"]["badge_color_token"],
            "selector_accent_token": selector["style_tokens"]["accent_color_token"],
        },
        "outline_shadow": {
            "outline_pixels": values["outline"],
            "shadow_pixels": values["shadow"],
            "outline_colour": style.get("stroke_fill"),
            "shadow_colour": style.get("shadow_fill"),
            "selector_strength_token": selector["style_tokens"][
                "outline_shadow_strength"
            ],
        },
        "safe_area": {
            "frame_width": layout["frame"]["width"],
            "frame_height": layout["frame"]["height"],
            "margin_left": values["margin_l"],
            "margin_right": values["margin_r"],
            "bottom_margin": values["bottom_margin"],
            "safe_width_pixels": safe_width,
            "overflow_count": sum("overflow" in value for value in violations),
        },
        "line_break": {
            "algorithm": "existing_pillow_font_bbox_japanese_wrap",
            "authority_whitespace_policy": (
                "provider sidecar line breaks are normalized to spaces before "
                "measured wrapping; wording and timing remain unchanged"
            ),
            "selector_token": selector["style_tokens"]["safe_area_line_break_behavior"],
            "maximum_lines": max(
                (int(row["wrapped_line_count"]) for row in rows), default=0
            ),
            "multi_line_cue_count": sum(
                int(row["wrapped_line_count"]) > 1 for row in rows
            ),
        },
        "cue_count": len(rows),
        "overlap_count": caption_readback.get("overlap_count"),
        "negative_duration_count": caption_readback.get("negative_duration_count"),
        "orphan_cue_count": caption_readback.get("orphan_cue_count"),
        "violations": violations,
        "items": rows,
        "closed_gates": _closed_gates(),
    }


def _caption_text_for_presentation(value: str) -> str:
    """Normalize provider layout whitespace without changing caption wording."""

    return " ".join(str(value).split())


def _editorial_subtitle_layout_contract(
    *,
    frame_width: int,
    frame_height: int,
    dimension_source: str,
    diagnostic_ass_style: dict[str, Any],
) -> dict[str, Any]:
    """Derive the OUT-13 two-line editorial layout from the proven ASS contract."""

    layout = _subtitle_layout_contract(
        frame_width=frame_width,
        frame_height=frame_height,
        mode="bottom_center_emphasis",
        dimension_source=dimension_source,
        diagnostic_ass_style=diagnostic_ass_style,
    )
    ratios = layout["ratios"]
    values = layout["values"]
    font_size = max(24, int(round(frame_height * EDITORIAL_FONT_SIZE_TO_FRAME_HEIGHT)))
    values.update(
        {
            "font_size": font_size,
            "line_height": int(
                round(font_size * float(ratios["line_height_to_font_size"]))
            ),
            "badge_width": int(
                round(font_size * float(ratios["badge_width_to_font_size"]))
            ),
            "badge_height": int(
                round(font_size * float(ratios["badge_height_to_font_size"]))
            ),
            "badge_font_size": int(
                round(font_size * float(ratios["badge_font_size_to_font_size"]))
            ),
            "badge_text_gap": int(
                round(font_size * float(ratios["badge_text_gap_to_font_size"]))
            ),
        }
    )
    layout["formulas"]["font_size"] = (
        f"round(frame_height * {EDITORIAL_FONT_SIZE_TO_FRAME_HEIGHT})"
    )
    layout["ratios"]["editorial_font_size_to_frame_height"] = (
        EDITORIAL_FONT_SIZE_TO_FRAME_HEIGHT
    )
    layout["selected_mode_reason"] = (
        "unknown speaker identity requires badge omission; bottom-center dialogue uses "
        "a measured two-line maximum across the complete official caption track"
    )
    return layout


def render_editorial_timeline(
    *,
    source_path: Path,
    video_path: Path,
    cuts: list[dict[str, Any]],
    ass_path: Path,
    font_file: Path,
    ffmpeg_path: str,
    runner: ffmpeg_tiny.Runner,
    output_width: int | None = None,
    output_height: int | None = None,
) -> dict[str, Any]:
    work = video_path.parent / ".render_work"
    work.mkdir()
    filter_path = work / "filter_complex.txt"
    filter_text = render_editorial_filter_complex(
        cuts=cuts,
        ass_path=ass_path,
        font_file=font_file,
        output_width=output_width,
        output_height=output_height,
    )
    _write_text(filter_path, filter_text)
    attempts = []
    for codec in ("libx264", "libopenh264"):
        command = [
            ffmpeg_path,
            "-y",
            "-hide_banner",
            "-i",
            str(source_path),
            "-filter_complex_script",
            str(filter_path),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            codec,
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-shortest",
            "-movflags",
            "+faststart",
            str(video_path),
        ]
        result = _run(
            command,
            runner=runner,
            stage="render",
            allow_failure=True,
            timeout=out12.COMMAND_TIMEOUT_SECONDS,
        )
        passed = result.returncode == 0 and video_path.is_file()
        attempts.append(
            {
                "codec": codec,
                "status": "passed" if passed else "failed",
                "exit_code": result.returncode,
                "stderr_sha256": hashlib.sha256(
                    (result.stderr or "").encode("utf-8")
                ).hexdigest(),
            }
        )
        if passed:
            shutil.rmtree(work)
            return {
                "status": "passed",
                "selected_video_encoder": codec,
                "audio_encoder": "aac",
                "subtitle_renderer": "ffmpeg_ass_libass",
                "attempts": attempts,
                "execution_count": 1,
                "corrective_pass_count": 0,
            }
        if video_path.exists():
            video_path.unlink()
    shutil.rmtree(work)
    raise EditorialVideoCandidateError(
        "FFmpeg editorial render failed for all H.264 profiles", stage="render"
    )


def render_editorial_filter_complex(
    *,
    cuts: list[dict[str, Any]],
    ass_path: Path,
    font_file: Path,
    output_width: int | None = None,
    output_height: int | None = None,
) -> str:
    filters: list[str] = []
    concat_inputs: list[str] = []
    for index, cut in enumerate(cuts):
        start = _seconds(float(cut["source_in_seconds"]))
        end = _seconds(float(cut["source_out_seconds"]))
        filters.append(
            f"[0:v:0]trim=start={start}:end={end},setpts=PTS-STARTPTS[v{index}]"
        )
        filters.append(
            f"[0:a:0]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a{index}]"
        )
        concat_inputs.extend((f"[v{index}]", f"[a{index}]"))
    filters.append(f"{''.join(concat_inputs)}concat=n={len(cuts)}:v=1:a=1[vcat][acat]")
    ass_filter = f"ass=filename='{_escape_filter_path(ass_path)}'"
    if font_file.is_file():
        ass_filter += f":fontsdir='{_escape_filter_path(font_file.parent)}'"
    scale_filter = ""
    if output_width is not None or output_height is not None:
        if not output_width or not output_height:
            raise EditorialVideoCandidateError(
                "output_width and output_height must be provided together",
                stage="render",
            )
        scale_filter = f"scale={int(output_width)}:{int(output_height)}:flags=lanczos,"
    filters.append(f"[vcat]{scale_filter}{ass_filter},format=yuv420p[vout]")
    filters.append("[acat]loudnorm=I=-15:TP=-2.0:LRA=11[aout]")
    return ";\n".join(filters) + "\n"


def build_review_package(
    *,
    artifact_id: str,
    plan_sha256: str,
    stage: Path,
    timeline: dict[str, Any],
    resolved: dict[str, Any],
    validation: dict[str, Any],
    subtitle_readback: dict[str, Any],
    source_probe: dict[str, Any],
    review_port: int,
    ffmpeg_path: str,
    runner: ffmpeg_tiny.Runner,
) -> dict[str, Any]:
    review = out12.build_review_package(
        stage=stage,
        timeline=timeline,
        resolved=resolved,
        validation=validation,
        review_port=review_port,
        ffmpeg_path=ffmpeg_path,
        runner=runner,
    )
    evidence_dir = stage / "review" / "evidence"
    source_times = [
        (float(cut["source_in_seconds"]) + float(cut["source_out_seconds"])) / 2.0
        for cut in timeline["cuts"]
    ]
    out12.render_contact_sheet(
        video_path=resolved["source_path"],
        output_path=evidence_dir / "source_selected_ranges_contact_sheet.jpg",
        sample_times=source_times,
        fps=out12._frame_rate_float(source_probe.get("frame_rate")),
        ffmpeg_path=ffmpeg_path,
        runner=runner,
    )
    sample_specs = select_subtitle_evidence_samples(subtitle_readback)
    output_times = [float(row["frame_seconds"]) for row in sample_specs]
    out12.render_contact_sheet(
        video_path=stage / "final_video.mp4",
        output_path=evidence_dir / "subtitle_presentation_contact_sheet.jpg",
        sample_times=output_times,
        fps=out12._frame_rate_float(validation["media"].get("frame_rate")),
        ffmpeg_path=ffmpeg_path,
        runner=runner,
    )
    frame_rows = []
    for spec in sample_specs:
        frame = evidence_dir / f"subtitle_{spec['role']}.png"
        result = _run(
            [
                ffmpeg_path,
                "-y",
                "-ss",
                _seconds(float(spec["frame_seconds"])),
                "-i",
                str(stage / "final_video.mp4"),
                "-frames:v",
                "1",
                str(frame),
            ],
            runner=runner,
            stage="review_package",
            allow_failure=True,
        )
        if result.returncode != 0 or not frame.is_file():
            raise EditorialVideoCandidateError(
                f"subtitle evidence frame failed: {spec['role']}",
                stage="review_package",
            )
        frame_rows.append(
            {
                **spec,
                "path": f"review/evidence/{frame.name}",
                "sha256": _sha256(frame),
            }
        )
    review_readback = {
        "schema_version": SCHEMA_VERSION,
        "artifact_id": artifact_id,
        "source_identity": resolved["source_identity"],
        "source_sha256": resolved["source_sha256"],
        "editorial_plan_sha256": plan_sha256,
        "authority_binding": _read_json(
            stage / "authority_binding.json", "authority binding"
        ),
        "final_video_sha256": validation["media"]["sha256"],
        "final_video_byte_size": validation["media"]["byte_size"],
        "source_duration_seconds": source_probe["duration_seconds"],
        "output_duration_seconds": validation["media"]["duration_seconds"],
        "source_utilization_ratio": timeline["source_utilization_ratio"],
        "selected_cut_count": timeline["cut_count"],
        "omitted_ranges": timeline["omitted_ranges"],
        "subtitle_evidence_frames": frame_rows,
        "initial_media_state": "paused_muted_time_zero",
        "visual_observation": {
            "status": "unverified",
            "observation_class": "none",
            "double_display_status": "unverified",
            "note": "Machine checks do not substitute for Worker or human visual observation.",
        },
        "closed_gates": _closed_gates(),
    }
    _write_json(stage / "review" / "review_readback.json", review_readback)
    _write_text(
        stage / "review" / "index.html",
        render_review_html(
            timeline=timeline,
            resolved=resolved,
            validation=validation,
            subtitle_readback=subtitle_readback,
            review_readback=review_readback,
        ),
    )
    return {
        **review,
        "source_selected_ranges_contact_sheet": "review/evidence/source_selected_ranges_contact_sheet.jpg",
        "subtitle_presentation_contact_sheet": "review/evidence/subtitle_presentation_contact_sheet.jpg",
        "review_readback": "review/review_readback.json",
        "subtitle_evidence_frames": frame_rows,
    }


def select_subtitle_evidence_samples(
    subtitle_readback: dict[str, Any],
) -> list[dict[str, Any]]:
    rows = list(subtitle_readback.get("items") or [])
    if not rows:
        raise EditorialVideoCandidateError(
            "subtitle evidence requires cues", stage="review_package"
        )
    normal = max(
        rows,
        key=lambda row: (
            int(row.get("wrapped_line_count") or 1) == 1,
            float(row.get("duration_seconds") or 0.0),
        ),
    )
    multiline = max(
        rows,
        key=lambda row: (
            int(row.get("wrapped_line_count") or 1),
            len("".join(row.get("wrapped_lines") or [])),
        ),
    )
    short = min(
        (row for row in rows if float(row.get("duration_seconds") or 0.0) >= 0.2),
        key=lambda row: float(row.get("duration_seconds") or 0.0),
        default=rows[0],
    )
    selected = [
        ("normal_dialogue", normal),
        ("multiline_or_long", multiline),
        ("short_cue", short),
    ]
    return [
        {
            "role": role,
            "subtitle_id": row["subtitle_id"],
            "frame_seconds": round(
                (
                    float(row["display_start_seconds"])
                    + float(row["display_end_seconds"])
                )
                / 2.0,
                6,
            ),
            "wrapped_line_count": row["wrapped_line_count"],
            "duration_seconds": row["duration_seconds"],
        }
        for role, row in selected
    ]


def render_review_html(
    *,
    timeline: dict[str, Any],
    resolved: dict[str, Any],
    validation: dict[str, Any],
    subtitle_readback: dict[str, Any],
    review_readback: dict[str, Any],
) -> str:
    cut_rows = "".join(
        "<tr>"
        f"<td>{escape(str(cut['cut_id']))}</td>"
        f"<td>{escape(str(cut['section']))}<br><small>{escape(str(cut['editorial_role']))}</small></td>"
        f"<td>{float(cut['source_in_seconds']):.3f}–{float(cut['source_out_seconds']):.3f}</td>"
        f"<td>{float(cut['output_in_seconds']):.3f}–{float(cut['output_out_seconds']):.3f}</td>"
        f"<td>{escape(str(cut['selection_reason']))}</td>"
        f"<td>{escape(', '.join(cut['transcript_segment_ids']))}</td>"
        f'<td><button type="button" data-seek="{max(0.0, float(cut["output_in_seconds"]) - 0.25):.3f}">before</button> '
        f'<button type="button" data-seek="{min(float(timeline["output_duration_seconds"]), float(cut["output_in_seconds"]) + 0.25):.3f}">after</button></td>'
        "</tr>"
        for cut in timeline["cuts"]
    )
    omitted_rows = "".join(
        "<tr>"
        f"<td>{escape(str(row['omitted_id']))}</td>"
        f"<td>{float(row['source_in_seconds']):.3f}–{float(row['source_out_seconds']):.3f}</td>"
        f"<td>{float(row['duration_seconds']):.3f}s</td>"
        f"<td>{escape(str(row['omission_reason']))}</td>"
        "</tr>"
        for row in timeline["omitted_ranges"]
    )
    checks = "".join(
        f"<li>{escape(name)}: {'pass' if value else 'fail'}</li>"
        for name, value in {
            **validation["checks"],
            **validation["editorial_checks"],
        }.items()
    )
    style = (
        f"{subtitle_readback['resolved_font_family']} / "
        f"{subtitle_readback['outline_shadow']['outline_pixels']}px outline / "
        f"{subtitle_readback['outline_shadow']['shadow_pixels']}px shadow / "
        f"max {subtitle_readback['line_break']['maximum_lines']} lines"
    )
    authority = review_readback["authority_binding"]
    caption_authority = authority["caption"]
    observation = review_readback["visual_observation"]
    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,">
<title>OUT-13 editorial representative video review</title>
<style>*{{box-sizing:border-box}}html,body{{max-width:100%;overflow-x:hidden}}body{{margin:0;background:#080d18;color:#e7eef9;font-family:system-ui,sans-serif}}main{{max-width:1180px;margin:auto;padding:24px}}.summary{{background:#111a2d;border:1px solid #293957;border-radius:12px;padding:16px}}video{{display:block;width:100%;max-height:72vh;background:#000;border-radius:10px}}.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:16px 0}}.metric{{background:#15223a;padding:12px;border-radius:10px}}.table-wrap{{width:100%;overflow-x:auto}}table{{width:100%;border-collapse:collapse;min-width:900px}}th,td{{padding:9px;border-bottom:1px solid #334155;text-align:left;vertical-align:top}}small{{color:#9fb0c8}}code{{overflow-wrap:anywhere}}img{{width:100%;height:auto;margin-top:12px;border-radius:10px}}button{{padding:7px 12px}}details{{margin-top:18px}}.gate{{color:#f6c177}}@media(max-width:520px){{main{{padding:12px}}h1{{font-size:1.35rem}}}}</style></head>
<body><main><section class="summary"><p>OUT-13 · EDITORIAL REPRESENTATIVE VIDEO</p><h1>編集構成・字幕presentation・画面/音声品質を同一MP4で判断</h1>
<video id="finalVideo" controls muted preload="metadata" playsinline src="../final_video.mp4"></video>
<div class="metrics"><div class="metric">source<br><strong>{float(review_readback["source_duration_seconds"]):.3f}s</strong></div><div class="metric">output<br><strong>{float(review_readback["output_duration_seconds"]):.3f}s</strong></div><div class="metric">utilization<br><strong>{float(review_readback["source_utilization_ratio"]) * 100:.1f}%</strong></div><div class="metric">cuts / omissions<br><strong>{timeline["cut_count"]} / {len(timeline["omitted_ranges"])}</strong></div></div>
<p>candidate <code>{escape(review_readback["artifact_id"])}</code><br>source <code>{escape(resolved["source_identity"])}</code> · source SHA <code>{escape(resolved["source_sha256"])}</code><br>plan SHA <code>{escape(review_readback["editorial_plan_sha256"])}</code><br>output SHA <code>{escape(validation["media"]["sha256"])}</code> · {int(validation["media"]["byte_size"])} bytes</p>
<p>caption authority: {escape(caption_authority["classification"])} / {escape(caption_authority["provider"])}; rights: {escape(authority["rights"]["status"])} snapshot; visual observation: {escape(observation["status"])}; style: {escape(style)}</p></section>
<h2>Selected editorial timeline</h2><div class="table-wrap"><table><thead><tr><th>cut</th><th>section / role</th><th>source</th><th>output</th><th>reason</th><th>evidence</th><th></th></tr></thead><tbody>{cut_rows}</tbody></table></div>
<h2>Omitted source ranges</h2><div class="table-wrap"><table><thead><tr><th>id</th><th>source</th><th>duration</th><th>reason</th></tr></thead><tbody>{omitted_rows}</tbody></table></div>
<details><summary>字幕・映像証拠</summary><p>上: source selected ranges。下: burn-in後の通常発話、長文/複数行、短時間cue。視覚判断は machine validation と分離され、現時点では unverified。</p><img src="evidence/source_selected_ranges_contact_sheet.jpg" alt="source selected ranges"><img src="evidence/subtitle_presentation_contact_sheet.jpg" alt="subtitle presentation evidence"><img src="evidence/cut_boundary_contact_sheet.jpg" alt="cut boundary evidence"><img src="evidence/waveform.png" alt="waveform"></details>
<details><summary>Machine validation</summary><ul>{checks}</ul></details>
<p class="gate">Internal editorial review only. Production, rights, thumbnail, publishing, public readiness, and upload remain closed.</p>
</main><script>const v=document.getElementById('finalVideo');v.autoplay=false;v.muted=true;v.volume=0.25;v.currentTime=0;document.querySelectorAll('[data-seek]').forEach(b=>b.addEventListener('click',()=>{{v.pause();v.currentTime=Number(b.dataset.seek);}}));</script></body></html>
"""


def build_run_manifest(
    *,
    artifact_id: str,
    stage: Path,
    input_fingerprint: str,
    resolved: dict[str, Any],
    source_probe: dict[str, Any],
    timeline: dict[str, Any],
    subtitle_readback: dict[str, Any],
    validation: dict[str, Any],
    review: dict[str, Any],
    plan_sha256: str,
    transcript_sha256: str,
) -> dict[str, Any]:
    _validate_payload_tree_no_links(stage)
    files = []
    for path in sorted(item for item in stage.rglob("*") if item.is_file()):
        if path.relative_to(stage).as_posix() == "run_manifest.json":
            continue
        files.append(
            {
                "repo_relative_path": path.relative_to(stage).as_posix(),
                "sha256": _sha256(path),
                "byte_size": path.stat().st_size,
            }
        )
    manifest = {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "artifact_id": artifact_id,
        "state": READY_STATE,
        "input_fingerprint": input_fingerprint,
        "source": {
            "identity": resolved["source_identity"],
            "sha256": resolved["source_sha256"],
            "byte_size": resolved["source_byte_size"],
            "duration_seconds": source_probe["duration_seconds"],
            "resolution": source_probe["resolution"],
        },
        "authorities": {
            "editorial_plan_sha256": plan_sha256,
            "transcript_sha256": transcript_sha256,
            "caption_track_sha256": resolved["caption_sha256"],
            "rights_snapshot_sha256": resolved["rights_sha256"],
            "caption_mode": "provider_json3_sidecar",
            "authority_binding_status": "passed",
            "authority_binding_path": "authority_binding.json",
        },
        "editorial": {
            "selection_mode": timeline["selection_mode"],
            "cut_count": timeline["cut_count"],
            "section_count": timeline["semantic_section_count"],
            "omitted_ranges": timeline["omitted_ranges"],
            "source_utilization_ratio": timeline["source_utilization_ratio"],
            "mapping_coverage": validation["mapping_coverage"],
        },
        "subtitle_presentation": {
            "status": subtitle_readback["status"],
            "cue_count": subtitle_readback["cue_count"],
            "typography_decoration_candidate_id": subtitle_readback[
                "typography_decoration_candidate_id"
            ],
            "resolved_font_family": subtitle_readback["resolved_font_family"],
            "resolved_font_file_sha256": subtitle_readback["resolved_font_file_sha256"],
            "outline_shadow": subtitle_readback["outline_shadow"],
            "safe_area": subtitle_readback["safe_area"],
            "line_break": subtitle_readback["line_break"],
        },
        "final_video": {
            "path": "final_video.mp4",
            "sha256": validation["media"]["sha256"],
            "byte_size": validation["media"]["byte_size"],
            "duration_seconds": validation["media"]["duration_seconds"],
            "resolution": validation["media"]["resolution"],
        },
        "validation_status": validation["status"],
        "visual_observation": validation.get(
            "visual_observation",
            {
                "status": "unverified",
                "observation_class": "none",
                "double_display_status": "unverified",
            },
        ),
        "review": review,
        "files": files,
        "file_count": len(files),
        "closed_file_set": {
            "status": "passed",
            "inventory_rule": (
                "manifest.files is the exact recursive payload file set; "
                "run_manifest.json is the only excluded file"
            ),
            "excluded_paths": ["run_manifest.json"],
            "payload_tree_digest_algorithm": "sha256-canonical-json-path-size-sha256",
            "payload_tree_digest_sha256": _payload_tree_digest(files),
        },
        "closed_gates": _closed_gates(),
        "manifest_self_integrity": {
            "algorithm": "sha256-canonical-json-self-null",
            "sha256": None,
        },
    }
    manifest["manifest_self_integrity"]["sha256"] = _manifest_self_hash(manifest)
    return manifest


def validate_run_manifest(
    stage: Path,
    manifest: dict[str, Any],
    *,
    expected_artifact_id: str,
) -> None:
    _validate_payload_tree_no_links(stage)
    if manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise EditorialVideoCandidateError(
            "run manifest schema mismatch", stage="manifest"
        )
    _validate_artifact_id(expected_artifact_id)
    if (
        manifest.get("artifact_id") != expected_artifact_id
        or manifest.get("state") != READY_STATE
    ):
        raise EditorialVideoCandidateError(
            "run manifest identity mismatch", stage="manifest"
        )
    rows = manifest.get("files")
    if not isinstance(rows, list):
        raise EditorialVideoCandidateError(
            "run manifest files must be a list", stage="manifest"
        )
    if manifest.get("file_count") != len(rows):
        raise EditorialVideoCandidateError(
            "run manifest file count mismatch", stage="manifest"
        )
    declared_paths: list[str] = []
    seen_paths: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise EditorialVideoCandidateError(
                "run manifest file row must be an object", stage="manifest"
            )
        relative_path = _validated_manifest_path(row.get("repo_relative_path"))
        folded_path = relative_path.casefold()
        if folded_path in seen_paths:
            raise EditorialVideoCandidateError(
                f"run manifest duplicate payload path: {relative_path}",
                stage="manifest",
            )
        seen_paths.add(folded_path)
        declared_paths.append(relative_path)
        path = stage / Path(*PurePosixPath(relative_path).parts)
        _validate_payload_target(stage, path, relative_path)
        byte_size = row.get("byte_size")
        if (
            not path.is_file()
            or not isinstance(byte_size, int)
            or byte_size < 0
            or path.stat().st_size != byte_size
            or _sha256(path) != row.get("sha256")
        ):
            raise EditorialVideoCandidateError(
                f"run manifest payload mismatch: {relative_path}",
                stage="manifest",
            )
    actual_paths = sorted(
        path.relative_to(stage).as_posix()
        for path in stage.rglob("*")
        if path.is_file() and path.relative_to(stage).as_posix() != "run_manifest.json"
    )
    if sorted(declared_paths) != actual_paths:
        missing = sorted(set(declared_paths) - set(actual_paths))
        unexpected = sorted(set(actual_paths) - set(declared_paths))
        raise EditorialVideoCandidateError(
            "run manifest closed file set mismatch: "
            f"missing={missing}; unexpected={unexpected}",
            stage="manifest",
        )
    closed_set = manifest.get("closed_file_set") or {}
    if (
        closed_set.get("status") != "passed"
        or closed_set.get("excluded_paths") != ["run_manifest.json"]
        or closed_set.get("payload_tree_digest_sha256") != _payload_tree_digest(rows)
    ):
        raise EditorialVideoCandidateError(
            "run manifest closed file set contract mismatch", stage="manifest"
        )
    if manifest.get("manifest_self_integrity", {}).get("sha256") != _manifest_self_hash(
        manifest
    ):
        raise EditorialVideoCandidateError(
            "run manifest self-integrity mismatch", stage="manifest"
        )


def resume_existing_output(
    *,
    output_dir: Path,
    input_fingerprint: str,
    artifact_id: str,
    run_journal_dir: Path | None = None,
) -> dict[str, Any]:
    journal_dir = _validated_run_journal_dir(output_dir, requested=run_journal_dir)
    package_tree_digest_before = _package_tree_digest(output_dir)
    manifest_path = output_dir / "run_manifest.json"
    if not manifest_path.is_file():
        raise EditorialVideoCandidateError(
            "resume requires a successful run_manifest.json",
            stage="source_resolution",
        )
    manifest = _read_json(manifest_path, "run manifest")
    if manifest.get("artifact_id") != artifact_id:
        raise EditorialVideoCandidateError(
            "resume artifact identity mismatch; refusing cross-candidate reuse",
            stage="source_resolution",
        )
    if manifest.get("input_fingerprint") != input_fingerprint:
        raise EditorialVideoCandidateError(
            "resume fingerprint mismatch; refusing stale output reuse",
            stage="source_resolution",
        )
    validate_run_manifest(output_dir, manifest, expected_artifact_id=artifact_id)
    final_video = output_dir / "final_video.mp4"
    if _sha256(final_video) != manifest["final_video"]["sha256"]:
        raise EditorialVideoCandidateError(
            "resume final video SHA mismatch", stage="source_resolution"
        )
    package_tree_digest_after = _package_tree_digest(output_dir)
    if package_tree_digest_after != package_tree_digest_before:
        raise EditorialVideoCandidateError(
            "resume changed the successful package tree",
            stage="source_resolution",
        )
    readback = {
        "schema_version": SCHEMA_VERSION,
        "artifact_id": artifact_id,
        "state": READY_STATE,
        "input_fingerprint": input_fingerprint,
        "render_executed": False,
        "cache_hits": [
            "editorial_plan",
            "caption_presentation",
            "render",
            "media_validation",
            "review_package",
        ],
        "final_video_sha256": manifest["final_video"]["sha256"],
        "manifest_self_sha256": manifest["manifest_self_integrity"]["sha256"],
        "package_tree_digest_before": package_tree_digest_before,
        "package_tree_digest_after": package_tree_digest_after,
        "package_tree_unchanged": True,
        "journal_scope": "external_to_successful_package",
    }
    journal_dir.mkdir(parents=True, exist_ok=True)
    resume_readback_path = journal_dir / "resume_readback.json"
    _write_json(resume_readback_path, readback)
    return {
        "artifact_id": artifact_id,
        "state": READY_STATE,
        "output_dir": output_dir,
        "final_video": final_video,
        "editorial_plan": output_dir / "editorial_plan.json",
        "timeline_ir": output_dir / "timeline_ir.json",
        "caption_readback": output_dir / "caption_readback.json",
        "subtitle_presentation_readback": output_dir
        / "subtitle_presentation_readback.json",
        "validation_readback": output_dir / "validation_readback.json",
        "run_manifest": manifest_path,
        "review_index": output_dir / "review" / "index.html",
        "review_url": manifest["review"]["clean_url"],
        "open_command": str(output_dir / "review" / "open_preview.ps1"),
        "source_identity": manifest["source"]["identity"],
        "source_sha256": manifest["source"]["sha256"],
        "source_duration_seconds": manifest["source"]["duration_seconds"],
        "duration_seconds": manifest["final_video"]["duration_seconds"],
        "cut_count": manifest["editorial"]["cut_count"],
        "omitted_span_count": len(manifest["editorial"]["omitted_ranges"]),
        "video_sha256": manifest["final_video"]["sha256"],
        "manifest_sha256": manifest["manifest_self_integrity"]["sha256"],
        "resolved_font_family": manifest["subtitle_presentation"][
            "resolved_font_family"
        ],
        "resolved_font_file": None,
        "package_tree_digest": package_tree_digest_after,
        "run_journal_dir": journal_dir,
        "resume_readback": resume_readback_path,
        "resume": True,
    }


def write_failure_state(
    *,
    artifact_id: str,
    output_dir: Path,
    run_journal_dir: Path | None,
    stage: str,
    message: str,
    input_fingerprint: str | None,
    failure_evidence_dir: Path | None,
) -> None:
    journal_dir = _validated_run_journal_dir(output_dir, requested=run_journal_dir)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "artifact_id": artifact_id,
        "state": "OUT13_PIPELINE_FAILED",
        "ready": False,
        "failure_stage": stage,
        "message": message,
        "input_fingerprint": input_fingerprint,
        "failure_evidence_dir": (
            str(failure_evidence_dir).replace("\\", "/")
            if failure_evidence_dir is not None
            else None
        ),
        "output_dir": str(output_dir).replace("\\", "/"),
        "successful_package_tree_digest": (
            _package_tree_digest(output_dir)
            if (output_dir / "run_manifest.json").is_file()
            else None
        ),
        "journal_scope": "external_to_successful_package",
    }
    try:
        journal_dir.mkdir(parents=True, exist_ok=True)
        _write_json(journal_dir / "pipeline_failure.json", payload)
    except OSError:
        pass


def _validate_artifact_id(artifact_id: str) -> None:
    if not ARTIFACT_ID_PATTERN.fullmatch(str(artifact_id or "")):
        raise EditorialVideoCandidateError(
            "artifact identity must match clip-out13-editorial-video-candidate-v1-NNN",
            stage="source_resolution",
        )


def _validate_output_allocation(*, output: Path, artifact_id: str, force: bool) -> None:
    if not output.exists():
        return
    manifest_path = output / "run_manifest.json"
    if manifest_path.exists() or manifest_path.is_symlink():
        raise EditorialVideoCandidateError(
            "manifest-bearing candidate output is immutable regardless of schema, "
            "state, identity, or parseability; allocate the next identity",
            stage="source_resolution",
        )
    raise EditorialVideoCandidateError(
        "output directory is already occupied; allocate a new identity",
        stage="source_resolution",
    )


def _promote_output_immutable(*, stage: Path, output: Path) -> None:
    """Publish a validated stage without replacing any existing path."""

    try:
        output.mkdir()
    except FileExistsError as exc:
        raise EditorialVideoCandidateError(
            "output allocation was claimed before promotion; no files were replaced",
            stage="manifest",
        ) from exc
    try:
        children = sorted(
            stage.iterdir(),
            key=lambda path: (path.name == "run_manifest.json", path.name),
        )
        for child in children:
            child.replace(output / child.name)
        stage.rmdir()
    except OSError as exc:
        raise EditorialVideoCandidateError(
            f"immutable output promotion failed closed: {exc}", stage="manifest"
        ) from exc


def _validate_authority_binding(
    *,
    root: Path,
    plan: dict[str, Any],
    artifact_id: str,
    resolved: dict[str, Any],
    transcript_path: Path,
    transcript: dict[str, Any],
    caption_track_path: Path,
    rights_manifest_path: Path,
    ffmpeg_path: str | Path | None = None,
    runner: ffmpeg_tiny.Runner = subprocess.run,
    pcm_decoder: Callable[[Path], bytes] | None = None,
) -> dict[str, Any]:
    if plan.get("artifact_id") != artifact_id:
        raise EditorialVideoCandidateError(
            "editorial plan artifact identity mismatch", stage="source_resolution"
        )
    binding = plan.get("authority_binding")
    if not isinstance(binding, dict):
        raise EditorialVideoCandidateError(
            "editorial plan requires authority_binding", stage="source_resolution"
        )
    actual = {
        "source_identity": resolved["source_identity"],
        "source_sha256": resolved["source_sha256"],
        "transcript_sha256": _sha256(transcript_path),
        "caption_sha256": _sha256(caption_track_path),
        "rights_sha256": _sha256(rights_manifest_path)
        if rights_manifest_path.is_file()
        else None,
    }
    if not re.fullmatch(
        rf"youtube:{YOUTUBE_PROVIDER_ID_PATTERN.pattern[1:-1]}",
        str(actual["source_identity"] or ""),
    ):
        raise EditorialVideoCandidateError(
            "source identity must use the exact youtube:VIDEO_ID namespace",
            stage="source_resolution",
        )
    if not rights_manifest_path.is_file() or resolved.get("rights_sha256") is None:
        raise EditorialVideoCandidateError(
            "rights manifest is required and must parse", stage="source_resolution"
        )
    for key, value in actual.items():
        if binding.get(key) != value:
            raise EditorialVideoCandidateError(
                f"authority binding mismatch: {key}", stage="source_resolution"
            )

    evidence = binding.get("evidence") or {}
    source_receipt_path, source_receipt = _read_bound_evidence(
        root, evidence.get("source_receipt"), "source receipt"
    )
    ledger_path, ledger = _read_bound_evidence(
        root, evidence.get("material_ledger"), "material ledger"
    )
    caption_evidence_path, caption_evidence = _read_bound_evidence(
        root, evidence.get("caption_provenance"), "caption provenance"
    )
    caption_receipt_path, caption_receipt = _read_bound_evidence(
        root,
        evidence.get("caption_acquisition_receipt"),
        "caption acquisition receipt",
    )
    source_audio_receipt_path, source_audio_receipt = _read_bound_evidence(
        root,
        evidence.get("source_audio_receipt"),
        "source audio receipt",
    )
    receipt_source_path = _resolved(
        root, Path(str(source_receipt.get("output_path") or ""))
    )
    if (
        source_receipt.get("sha256") != actual["source_sha256"]
        or receipt_source_path != Path(resolved["source_path"]).resolve()
    ):
        raise EditorialVideoCandidateError(
            "source receipt does not bind the selected source bytes",
            stage="source_resolution",
        )
    material_id = str(binding.get("source_material_id") or "")
    material = next(
        (
            row
            for row in ledger.get("materials") or []
            if isinstance(row, dict) and row.get("id") == material_id
        ),
        None,
    )
    if (
        material is None
        or material.get("kind") != "source_video"
        or material.get("hash_sha256") != actual["source_sha256"]
        or _resolved(root, Path(str(material.get("file_path") or "")))
        != Path(resolved["source_path"]).resolve()
    ):
        raise EditorialVideoCandidateError(
            "material ledger does not bind the selected source bytes",
            stage="source_resolution",
        )

    source_audio = transcript.get("source_audio") or {}
    source_audio_path = _resolved(root, Path(str(source_audio.get("path") or "")))
    if not source_audio_path.is_file() or _sha256(
        source_audio_path
    ) != source_audio.get("sha256"):
        raise EditorialVideoCandidateError(
            "transcript source-audio lineage mismatch", stage="source_resolution"
        )
    _validate_source_audio_receipt(
        root=root,
        receipt_path=source_audio_receipt_path,
        receipt=source_audio_receipt,
        source_audio_path=source_audio_path,
        source_audio_sha256=str(source_audio.get("sha256") or ""),
    )
    source_audio_material_id = str(source_audio.get("material_id") or "")
    source_audio_material = next(
        (
            row
            for row in ledger.get("materials") or []
            if isinstance(row, dict) and row.get("id") == source_audio_material_id
        ),
        None,
    )
    if (
        source_audio_material is None
        or source_audio_material.get("kind") != "source_audio"
        or source_audio_material.get("hash_sha256") != source_audio.get("sha256")
        or _resolved(root, Path(str(source_audio_material.get("file_path") or "")))
        != source_audio_path
    ):
        raise EditorialVideoCandidateError(
            "material ledger does not bind the transcript source audio",
            stage="source_resolution",
        )
    audio_lineage = _verify_source_audio_lineage(
        source_video_path=Path(resolved["source_path"]).resolve(),
        source_video_sha256=actual["source_sha256"],
        source_audio_path=source_audio_path,
        source_audio_sha256=str(source_audio.get("sha256") or ""),
        transcript_source_audio=source_audio,
        ffmpeg_path=ffmpeg_path,
        runner=runner,
        pcm_decoder=pcm_decoder,
    )
    stt = transcript.get("stt") or {}
    transcript_caption_path = _resolved(root, Path(str(stt.get("model") or "")))
    exported_transcript = (caption_evidence.get("source_refs") or {}).get(
        "transcript"
    ) or {}
    exported_caption_path = _resolved(
        root, Path(str(exported_transcript.get("model") or ""))
    )
    classification = str(binding.get("caption_classification") or "")
    if (
        classification != "provider_json3_sidecar"
        or stt.get("provider") != "youtube_subtitles"
        or stt.get("engine_version") != "youtube-json3"
        or transcript_caption_path != caption_track_path.resolve()
        or exported_caption_path != caption_track_path.resolve()
        or exported_transcript.get("provider") != "youtube_subtitles"
    ):
        raise EditorialVideoCandidateError(
            "caption provenance is not established as a provider JSON3 sidecar",
            stage="source_resolution",
        )

    rights = _read_json(rights_manifest_path, "rights manifest")
    source_url = str((rights.get("source_video") or {}).get("url") or "")
    provider_id = actual["source_identity"].partition(":")[2]
    if _youtube_provider_id(source_url) != provider_id:
        raise EditorialVideoCandidateError(
            "rights snapshot source identity mismatch", stage="source_resolution"
        )
    caption_receipt_result = _validate_caption_acquisition_receipt(
        root=root,
        receipt_path=caption_receipt_path,
        receipt=caption_receipt,
        caption_track_path=caption_track_path,
        caption_sha256=actual["caption_sha256"],
        source_identity=actual["source_identity"],
    )
    return {
        "schema_version": "clippipegen.out13.authority_binding.v3",
        "status": "passed",
        "artifact_id": artifact_id,
        **actual,
        "source_material_id": material_id,
        "source_receipt": {
            "path": _display_path(source_receipt_path, root),
            "sha256": _sha256(source_receipt_path),
        },
        "material_ledger": {
            "path": _display_path(ledger_path, root),
            "sha256": _sha256(ledger_path),
        },
        "transcript": {
            "path": _display_path(transcript_path, root),
            "sha256": actual["transcript_sha256"],
            "canonical_schema_validation": "passed",
            "source_audio_path": _display_path(source_audio_path, root),
            "source_audio_sha256": source_audio["sha256"],
            "source_audio_material_id": source_audio_material_id,
            "source_audio_receipt_path": _display_path(source_audio_receipt_path, root),
            "source_audio_receipt_sha256": _sha256(source_audio_receipt_path),
            "source_video_audio_lineage": audio_lineage,
        },
        "caption": {
            "classification": classification,
            "provider": "youtube_subtitles",
            "format": "youtube-json3",
            "track_path": _display_path(caption_track_path, root),
            "track_sha256": actual["caption_sha256"],
            "provenance_evidence_path": _display_path(caption_evidence_path, root),
            "provenance_evidence_sha256": _sha256(caption_evidence_path),
            "acquisition_verification_receipt_path": _display_path(
                caption_receipt_path, root
            ),
            "acquisition_verification_receipt_sha256": _sha256(caption_receipt_path),
            "acquisition_verification_method": caption_receipt_result["method"],
            "acquisition_verification_result": caption_receipt_result["result"],
            "provider_video_id": provider_id,
            "provider_locator_validation": "passed",
            "official_authorship_claim": False,
            "semantic_claims": (
                "provider timing and text only; no speaker, lyric, rights, or "
                "production acceptance inference"
            ),
        },
        "rights": {
            "path": _display_path(rights_manifest_path, root),
            "sha256": actual["rights_sha256"],
            "status": str(
                (rights.get("compliance_check") or {}).get("status") or "unknown"
            ),
            "snapshot_only": True,
        },
    }


def _validate_source_audio_receipt(
    *,
    root: Path,
    receipt_path: Path,
    receipt: dict[str, Any],
    source_audio_path: Path,
    source_audio_sha256: str,
) -> None:
    output_path = _resolved(root, Path(str(receipt.get("output_path") or "")))
    output_rows = receipt.get("outputs") or []
    matching_output = next(
        (
            row
            for row in output_rows
            if isinstance(row, dict)
            and _resolved(root, Path(str(row.get("path") or "")))
            == source_audio_path.resolve()
        ),
        None,
    )
    tools = {
        str(row.get("name") or "")
        for row in receipt.get("tools") or []
        if isinstance(row, dict) and str(row.get("version") or "").strip()
    }
    commands = receipt.get("commands") or []
    if (
        receipt.get("mode") != "yt-dlp-audio"
        or receipt.get("provider") != "yt-dlp"
        or output_path != source_audio_path.resolve()
        or receipt.get("sha256") != source_audio_sha256
        or receipt.get("byte_size") != source_audio_path.stat().st_size
        or matching_output is None
        or matching_output.get("sha256") != source_audio_sha256
        or matching_output.get("byte_size") != source_audio_path.stat().st_size
        or not {"yt-dlp", "ffmpeg"}.issubset(tools)
        or len(commands) < 2
        or any(
            not isinstance(row, dict) or row.get("exit_code") != 0 for row in commands
        )
    ):
        raise EditorialVideoCandidateError(
            f"source audio receipt does not bind acquisition bytes: {receipt_path}",
            stage="source_resolution",
        )


def _validate_caption_acquisition_receipt(
    *,
    root: Path,
    receipt_path: Path,
    receipt: dict[str, Any],
    caption_track_path: Path,
    caption_sha256: str,
    source_identity: str,
) -> dict[str, Any]:
    provider_id = source_identity.partition(":")[2]
    provider = receipt.get("provider") or {}
    acquisition = receipt.get("acquisition") or {}
    local = receipt.get("local_caption") or {}
    result = receipt.get("result") or {}
    method = acquisition.get("method") or {}
    local_path = _resolved(root, Path(str(local.get("path") or "")))
    if (
        receipt.get("schema_version")
        != "clippipegen.caption_acquisition_verification.v1"
        or receipt.get("receipt_kind") != "caption_acquisition_verification"
        or receipt.get("status") != "passed"
        or receipt.get("source_identity") != source_identity
        or provider.get("name") != "youtube"
        or provider.get("video_id") != provider_id
        or not YOUTUBE_PROVIDER_ID_PATTERN.fullmatch(str(provider_id or ""))
        or _youtube_provider_id(str(provider.get("locator") or "")) != provider_id
        or acquisition.get("language") != "ja"
        or acquisition.get("format") != "json3"
        or method.get("name") != "yt_dlp_anonymous_subtitle_sha256_v1"
        or method.get("anonymous") is not True
        or method.get("credentials_used") is not False
        or method.get("cookies_used") is not False
        or method.get("oauth_used") is not False
        or method.get("mfa_used") is not False
        or method.get("exit_code") != 0
        or not str(method.get("tool") or "").strip()
        or not str(method.get("tool_version") or "").strip()
        or local_path != caption_track_path.resolve()
        or local.get("sha256") != caption_sha256
        or local.get("byte_size") != caption_track_path.stat().st_size
        or acquisition.get("retrieved_sha256") != caption_sha256
        or acquisition.get("retrieved_byte_size") != caption_track_path.stat().st_size
        or result.get("status") != "passed"
        or result.get("provider_identity_verified") is not True
        or result.get("exact_caption_bytes_verified") is not True
        or result.get("official_authorship_claim") is not False
    ):
        raise EditorialVideoCandidateError(
            f"caption acquisition receipt is not a trusted provider lineage root: {receipt_path}",
            stage="source_resolution",
        )
    return {
        "method": str(method["name"]),
        "result": "provider_identity_and_exact_caption_bytes_verified",
    }


def write_caption_acquisition_verification_receipt(
    *,
    root: Path,
    source_identity: str,
    provider_locator: str,
    caption_track_path: Path,
    output_path: Path,
    language: str = "ja",
    yt_dlp_path: str | Path | None = None,
    runner: ffmpeg_tiny.Runner = subprocess.run,
) -> dict[str, Any]:
    """Verify provider caption bytes anonymously and write a project-local receipt."""

    root = root.resolve()
    caption_track = _resolved(root, caption_track_path)
    receipt_path = _resolved(root, output_path)
    provider_id = source_identity.partition(":")[2]
    if (
        not re.fullmatch(
            rf"youtube:{YOUTUBE_PROVIDER_ID_PATTERN.pattern[1:-1]}", source_identity
        )
        or _youtube_provider_id(provider_locator) != provider_id
        or language != "ja"
    ):
        raise EditorialVideoCandidateError(
            "caption receipt requires an exact youtube:VIDEO_ID locator and ja track",
            stage="source_resolution",
        )
    for path, label in (
        (caption_track, "caption track"),
        (receipt_path.parent, "receipt parent"),
    ):
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise EditorialVideoCandidateError(
                f"{label} must be project-local", stage="source_resolution"
            ) from exc
    if not caption_track.is_file():
        raise EditorialVideoCandidateError(
            "caption track is missing", stage="source_resolution"
        )
    tool, _ = yt_dlp_video.discover_yt_dlp(yt_dlp_path=yt_dlp_path)
    if not tool:
        raise EditorialVideoCandidateError(
            "yt-dlp is required for anonymous caption verification",
            stage="source_resolution",
        )
    version_result = runner(
        [str(tool), "--version"],
        capture_output=True,
        text=True,
        timeout=out12.COMMAND_TIMEOUT_SECONDS,
    )
    if version_result.returncode != 0:
        raise EditorialVideoCandidateError(
            "yt-dlp version probe failed", stage="source_resolution"
        )
    with tempfile.TemporaryDirectory(prefix="clippipegen_out13_caption_") as temp_dir:
        template = Path(temp_dir) / "caption.%(ext)s"
        command = [
            str(tool),
            "--no-playlist",
            "--skip-download",
            "--write-subs",
            "--sub-langs",
            language,
            "--sub-format",
            "json3",
            "--no-progress",
            "--no-warnings",
            "-o",
            str(template),
            provider_locator,
        ]
        result = runner(
            command,
            capture_output=True,
            text=True,
            timeout=out12.COMMAND_TIMEOUT_SECONDS,
        )
        retrieved = sorted(Path(temp_dir).glob("caption*.json3"))
        if result.returncode != 0 or len(retrieved) != 1:
            stderr = str(result.stderr or "").encode("utf-8")
            raise EditorialVideoCandidateError(
                "anonymous caption verification failed: "
                f"exit={result.returncode}; stderr_sha256="
                f"{hashlib.sha256(stderr).hexdigest()}",
                stage="source_resolution",
            )
        retrieved_path = retrieved[0]
        retrieved_sha256 = _sha256(retrieved_path)
        retrieved_byte_size = retrieved_path.stat().st_size
    caption_sha256 = _sha256(caption_track)
    caption_byte_size = caption_track.stat().st_size
    if retrieved_sha256 != caption_sha256 or retrieved_byte_size != caption_byte_size:
        raise EditorialVideoCandidateError(
            "provider caption bytes do not match the project-local track",
            stage="source_resolution",
        )
    payload = {
        "schema_version": "clippipegen.caption_acquisition_verification.v1",
        "receipt_kind": "caption_acquisition_verification",
        "status": "passed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_identity": source_identity,
        "provider": {
            "name": "youtube",
            "video_id": provider_id,
            "locator": provider_locator,
        },
        "acquisition": {
            "language": language,
            "format": "json3",
            "retrieved_sha256": retrieved_sha256,
            "retrieved_byte_size": retrieved_byte_size,
            "method": {
                "name": "yt_dlp_anonymous_subtitle_sha256_v1",
                "anonymous": True,
                "credentials_used": False,
                "cookies_used": False,
                "oauth_used": False,
                "mfa_used": False,
                "tool": "yt-dlp",
                "tool_version": str(version_result.stdout or "").strip(),
                "exit_code": 0,
                "command_contract": [
                    "--no-playlist",
                    "--skip-download",
                    "--write-subs",
                    "--sub-langs ja",
                    "--sub-format json3",
                    "--no-progress",
                    "--no-warnings",
                ],
            },
        },
        "local_caption": {
            "path": _display_path(caption_track, root),
            "sha256": caption_sha256,
            "byte_size": caption_byte_size,
        },
        "result": {
            "status": "passed",
            "provider_identity_verified": True,
            "exact_caption_bytes_verified": True,
            "official_authorship_claim": False,
        },
    }
    _write_json(receipt_path, payload)
    return {
        "receipt_path": receipt_path,
        "receipt_sha256": _sha256(receipt_path),
        "caption_sha256": caption_sha256,
        "provider_video_id": provider_id,
    }


def _verify_source_audio_lineage(
    *,
    source_video_path: Path,
    source_video_sha256: str,
    source_audio_path: Path,
    source_audio_sha256: str,
    transcript_source_audio: dict[str, Any],
    ffmpeg_path: str | Path | None,
    runner: ffmpeg_tiny.Runner,
    pcm_decoder: Callable[[Path], bytes] | None = None,
) -> dict[str, Any]:
    decoder = pcm_decoder
    if decoder is None:
        if ffmpeg_path is None:
            raise EditorialVideoCandidateError(
                "source-audio lineage requires canonical PCM decode evidence",
                stage="source_resolution",
            )

        def decoder(path: Path) -> bytes:
            command = [
                str(ffmpeg_path),
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                str(PCM_CHANNELS),
                "-ar",
                str(PCM_SAMPLE_RATE_HZ),
                "-sample_fmt",
                "s16",
                "-f",
                "s16le",
                "-",
            ]
            try:
                result = runner(
                    command,
                    capture_output=True,
                    text=False,
                    timeout=out12.COMMAND_TIMEOUT_SECONDS,
                )
            except (OSError, subprocess.SubprocessError, TypeError) as exc:
                raise EditorialVideoCandidateError(
                    f"canonical PCM decode failed before exit: {exc}",
                    stage="source_resolution",
                ) from exc
            if result.returncode != 0:
                stderr = result.stderr or b""
                if isinstance(stderr, str):
                    stderr = stderr.encode("utf-8")
                digest = hashlib.sha256(stderr).hexdigest()
                raise EditorialVideoCandidateError(
                    "canonical PCM decode failed: "
                    f"exit={result.returncode}; stderr_sha256={digest}",
                    stage="source_resolution",
                )
            stdout = result.stdout or b""
            return stdout.encode("utf-8") if isinstance(stdout, str) else bytes(stdout)

    source_video_pcm = decoder(source_video_path)
    source_audio_pcm = decoder(source_audio_path)
    comparison = _compare_canonical_pcm(source_video_pcm, source_audio_pcm)
    declared_duration = float(transcript_source_audio.get("duration_seconds") or 0.0)
    declared_sample_rate = int(transcript_source_audio.get("sample_rate_hz") or 0)
    declared_channels = int(transcript_source_audio.get("channels") or 0)
    declaration_matches = (
        declared_sample_rate == PCM_SAMPLE_RATE_HZ
        and declared_channels == PCM_CHANNELS
        and abs(declared_duration - comparison["source_audio_duration_seconds"])
        <= PCM_MAX_DURATION_DELTA_SECONDS
    )
    if not comparison["equivalent"] or not declaration_matches:
        raise EditorialVideoCandidateError(
            "transcript source audio is not equivalent to the selected source video audio",
            stage="source_resolution",
        )
    return {
        "status": "passed",
        "lineage_class": "content_verified_exact_source_audio",
        "method": "full_coverage_signed_pcm_waveform_identity_v1",
        "source_video_sha256": source_video_sha256,
        "source_audio_file_sha256": source_audio_sha256,
        "decode_contract": {
            "audio_stream": "0:a:0",
            "sample_format": "pcm_s16le",
            "sample_rate_hz": PCM_SAMPLE_RATE_HZ,
            "channels": PCM_CHANNELS,
            "sample_width_bytes": PCM_SAMPLE_WIDTH_BYTES,
            "frame_samples": PCM_FRAME_SAMPLES,
            "max_alignment_frames": PCM_MAX_ALIGNMENT_FRAMES,
            "energy_envelope_role": "coarse_lag_estimation_only",
            "decision_signal": "signed_pcm_waveform_similarity_gain_and_residual",
        },
        **comparison,
        "transcript_declaration_checks": {
            "sample_rate_hz": declared_sample_rate,
            "channels": declared_channels,
            "duration_seconds": declared_duration,
            "matches_decoded_audio": declaration_matches,
        },
    }


def _compare_canonical_pcm(
    source_video_pcm: bytes, source_audio_pcm: bytes
) -> dict[str, Any]:
    if (
        not source_video_pcm
        or not source_audio_pcm
        or len(source_video_pcm) % PCM_SAMPLE_WIDTH_BYTES
        or len(source_audio_pcm) % PCM_SAMPLE_WIDTH_BYTES
    ):
        raise EditorialVideoCandidateError(
            "canonical PCM payload is empty or malformed", stage="source_resolution"
        )
    video_samples = array("h")
    video_samples.frombytes(source_video_pcm)
    audio_samples = array("h")
    audio_samples.frombytes(source_audio_pcm)
    if sys.byteorder != "little":
        video_samples.byteswap()
        audio_samples.byteswap()
    video_duration = len(video_samples) / PCM_SAMPLE_RATE_HZ
    audio_duration = len(audio_samples) / PCM_SAMPLE_RATE_HZ
    duration_delta = abs(video_duration - audio_duration)
    video_energy = _pcm_frame_energy(video_samples)
    audio_energy = _pcm_frame_energy(audio_samples)
    if len(video_energy) < 2 or len(audio_energy) < 2:
        raise EditorialVideoCandidateError(
            "canonical PCM payload is too short for lineage comparison",
            stage="source_resolution",
        )
    best_energy_correlation = -1.0
    best_energy_lag = 0
    for lag in range(-PCM_MAX_ALIGNMENT_FRAMES, PCM_MAX_ALIGNMENT_FRAMES + 1):
        if lag >= 0:
            left = video_energy[lag:]
            right = audio_energy
        else:
            left = video_energy
            right = audio_energy[-lag:]
        count = min(len(left), len(right))
        correlation = _pearson_correlation(left[:count], right[:count])
        if correlation > best_energy_correlation:
            best_energy_correlation = correlation
            best_energy_lag = lag
    coarse_lag_samples = best_energy_lag * PCM_FRAME_SAMPLES
    fine_lag_start = coarse_lag_samples - PCM_FINE_LAG_SEARCH_SAMPLES
    fine_lag_end = coarse_lag_samples + PCM_FINE_LAG_SEARCH_SAMPLES
    best_waveform_similarity = -1.0
    best_lag_samples = coarse_lag_samples
    for lag_samples in range(fine_lag_start, fine_lag_end + 1):
        similarity = _sampled_signed_similarity(
            video_samples, audio_samples, lag_samples
        )
        if similarity > best_waveform_similarity:
            best_waveform_similarity = similarity
            best_lag_samples = lag_samples
    waveform = _signed_waveform_metrics(video_samples, audio_samples, best_lag_samples)
    pcm_hashes_match = (
        hashlib.sha256(source_video_pcm).digest()
        == hashlib.sha256(source_audio_pcm).digest()
    )
    equivalent = (
        duration_delta <= PCM_MAX_DURATION_DELTA_SECONDS
        and waveform["coverage_ratio"] >= PCM_MIN_COVERAGE_RATIO
        and waveform["signed_waveform_similarity"] >= PCM_MIN_WAVEFORM_SIMILARITY
        and PCM_MIN_GAIN_RATIO <= waveform["least_squares_gain"] <= PCM_MAX_GAIN_RATIO
        and waveform["gain_aligned_nrmse"] <= PCM_MAX_GAIN_ALIGNED_NRMSE
    )
    return {
        "source_video_pcm_sha256": hashlib.sha256(source_video_pcm).hexdigest(),
        "source_audio_pcm_sha256": hashlib.sha256(source_audio_pcm).hexdigest(),
        "decoded_pcm_hashes_match": pcm_hashes_match,
        "source_video_sample_count": len(video_samples),
        "source_audio_sample_count": len(audio_samples),
        "source_video_duration_seconds": round(video_duration, 6),
        "source_audio_duration_seconds": round(audio_duration, 6),
        "duration_delta_seconds": round(duration_delta, 6),
        "duration_check_passed": duration_delta <= PCM_MAX_DURATION_DELTA_SECONDS,
        "coarse_frame_energy_correlation": round(best_energy_correlation, 9),
        "coarse_alignment_lag_frames": best_energy_lag,
        "coarse_alignment_lag_seconds": round(
            coarse_lag_samples / PCM_SAMPLE_RATE_HZ, 6
        ),
        "alignment_lag_samples": best_lag_samples,
        "alignment_lag_seconds": round(best_lag_samples / PCM_SAMPLE_RATE_HZ, 6),
        **waveform,
        "signed_waveform_similarity_threshold": PCM_MIN_WAVEFORM_SIMILARITY,
        "gain_ratio_bounds": [PCM_MIN_GAIN_RATIO, PCM_MAX_GAIN_RATIO],
        "gain_aligned_nrmse_threshold": PCM_MAX_GAIN_ALIGNED_NRMSE,
        "coverage_ratio_threshold": PCM_MIN_COVERAGE_RATIO,
        "equivalent": equivalent,
    }


def _pcm_frame_energy(samples: array[int]) -> list[float]:
    return [
        math.sqrt(
            sum(
                float(value) * value
                for value in samples[offset : offset + PCM_FRAME_SAMPLES]
            )
            / PCM_FRAME_SAMPLES
        )
        for offset in range(0, len(samples) - PCM_FRAME_SAMPLES + 1, PCM_FRAME_SAMPLES)
    ]


def _aligned_sample_window(
    left: array[int], right: array[int], lag_samples: int
) -> tuple[int, int, int]:
    left_start = max(0, lag_samples)
    right_start = max(0, -lag_samples)
    count = min(len(left) - left_start, len(right) - right_start)
    return left_start, right_start, max(0, count)


def _sampled_signed_similarity(
    left: array[int], right: array[int], lag_samples: int
) -> float:
    left_start, right_start, count = _aligned_sample_window(left, right, lag_samples)
    if count < 2:
        return -1.0
    step = max(1, math.ceil(count / PCM_FINE_LAG_MAX_POINTS))
    dot = 0.0
    left_square = 0.0
    right_square = 0.0
    for offset in range(0, count, step):
        left_value = float(left[left_start + offset])
        right_value = float(right[right_start + offset])
        dot += left_value * right_value
        left_square += left_value * left_value
        right_square += right_value * right_value
    denominator = math.sqrt(left_square * right_square)
    return dot / denominator if denominator else -1.0


def _signed_waveform_metrics(
    left: array[int], right: array[int], lag_samples: int
) -> dict[str, Any]:
    left_start, right_start, count = _aligned_sample_window(left, right, lag_samples)
    if count < 2:
        raise EditorialVideoCandidateError(
            "canonical PCM overlap is too short for waveform comparison",
            stage="source_resolution",
        )
    dot = 0.0
    left_square = 0.0
    right_square = 0.0
    for offset in range(count):
        left_value = float(left[left_start + offset])
        right_value = float(right[right_start + offset])
        dot += left_value * right_value
        left_square += left_value * left_value
        right_square += right_value * right_value
    denominator = math.sqrt(left_square * right_square)
    similarity = dot / denominator if denominator else -1.0
    gain = dot / right_square if right_square else 0.0
    residual_square = 0.0
    for offset in range(count):
        left_value = float(left[left_start + offset])
        right_value = float(right[right_start + offset])
        residual = left_value - gain * right_value
        residual_square += residual * residual
    nrmse = math.sqrt(residual_square / left_square) if left_square else math.inf
    return {
        "compared_sample_count": count,
        "coverage_ratio": round(count / max(len(left), len(right)), 12),
        "signed_waveform_similarity": round(similarity, 9),
        "least_squares_gain": round(gain, 9),
        "gain_aligned_nrmse": round(nrmse, 9),
    }


def _pearson_correlation(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or len(left) < 2:
        return -1.0
    left_mean = sum(left) / len(left)
    right_mean = sum(right) / len(right)
    left_centered = [value - left_mean for value in left]
    right_centered = [value - right_mean for value in right]
    denominator = math.sqrt(
        sum(value * value for value in left_centered)
        * sum(value * value for value in right_centered)
    )
    if denominator == 0:
        return 1.0 if left == right else -1.0
    return (
        sum(
            left_value * right_value
            for left_value, right_value in zip(left_centered, right_centered)
        )
        / denominator
    )


def _youtube_provider_id(locator: str) -> str | None:
    parsed = urlparse(locator)
    host = parsed.netloc.casefold().split(":", maxsplit=1)[0]
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        provider_id = (parse_qs(parsed.query).get("v") or [None])[0]
    elif host == "youtu.be":
        provider_id = parsed.path.strip("/").split("/", maxsplit=1)[0] or None
    else:
        provider_id = None
    return (
        provider_id
        if provider_id and YOUTUBE_PROVIDER_ID_PATTERN.fullmatch(provider_id)
        else None
    )


def _read_bound_evidence(
    root: Path, value: Any, label: str
) -> tuple[Path, dict[str, Any]]:
    if not isinstance(value, dict):
        raise EditorialVideoCandidateError(
            f"authority binding requires {label}", stage="source_resolution"
        )
    path = _resolved(root, Path(str(value.get("path") or "")))
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise EditorialVideoCandidateError(
            f"{label} must be project-local", stage="source_resolution"
        ) from exc
    if not path.is_file() or _sha256(path) != value.get("sha256"):
        raise EditorialVideoCandidateError(
            f"{label} hash mismatch", stage="source_resolution"
        )
    return path, _read_json(path, label)


def _validate_font_binding(
    *,
    plan: dict[str, Any],
    artifact_id: str,
    style: dict[str, Any],
    font_sha256: str | None,
) -> None:
    binding = plan.get("typography_binding")
    if not isinstance(binding, dict):
        raise EditorialVideoCandidateError(
            "editorial plan requires typography_binding", stage="source_resolution"
        )
    actual = {
        "artifact_id": artifact_id,
        "typography_candidate_id": ED10L_KEIFONT_CANDIDATE_ID,
        "requested_font_family": style.get("requested_font_family"),
        "resolved_font_family": style.get("resolved_font_family"),
        "resolved_font_file_sha256": font_sha256,
    }
    if any(binding.get(key) != value for key, value in actual.items()):
        raise EditorialVideoCandidateError(
            "typography binding mismatch or font fallback detected",
            stage="source_resolution",
        )
    if (
        not font_sha256
        or style.get("requested_font_family") != style.get("resolved_font_family")
        or style.get("font_file_status") != "candidate_primary_font_file_found"
    ):
        raise EditorialVideoCandidateError(
            "typography identity cannot use an unbound fallback font",
            stage="source_resolution",
        )


def _ranges_overlap(
    left_start: float, left_end: float, right_start: float, right_end: float
) -> bool:
    return min(left_end, right_end) - max(left_start, right_start) > 0.001


def _eligible_caption_event_ids(
    events: list[dict[str, Any]], *, start: float, end: float
) -> list[str]:
    return [
        str(row["event_id"])
        for row in events
        if float(row["source_start_seconds"]) >= start - 0.001
        and float(row["source_end_seconds"]) <= end + 0.001
    ]


def _split_caption_event_ids(
    events: list[dict[str, Any]], *, start: float, end: float
) -> list[str]:
    eligible = set(_eligible_caption_event_ids(events, start=start, end=end))
    return [
        str(row["event_id"])
        for row in events
        if _ranges_overlap(
            start,
            end,
            float(row["source_start_seconds"]),
            float(row["source_end_seconds"]),
        )
        and str(row["event_id"]) not in eligible
    ]


def _source_complement(
    *, cuts: list[dict[str, Any]], source_duration_seconds: float
) -> list[tuple[float, float]]:
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for cut in cuts:
        start = float(cut["source_in_seconds"])
        end = float(cut["source_out_seconds"])
        if start - cursor > 0.001:
            gaps.append((round(cursor, 6), round(start, 6)))
        cursor = end
    if source_duration_seconds - cursor > 0.001:
        gaps.append((round(cursor, 6), round(source_duration_seconds, 6)))
    return gaps


def _apply_out13_caption_integrity(
    *,
    caption_readback: dict[str, Any],
    caption_rows: list[dict[str, Any]],
    caption_events: list[dict[str, Any]],
    cuts: list[dict[str, Any]],
) -> None:
    expected = {
        (
            round(float(event["source_start_seconds"]), 6),
            round(float(event["source_end_seconds"]), 6),
            str(event["text_sha256"]),
        )
        for event in caption_events
        if any(
            float(event["source_start_seconds"])
            >= float(cut["source_in_seconds"]) - 0.001
            and float(event["source_end_seconds"])
            <= float(cut["source_out_seconds"]) + 0.001
            for cut in cuts
        )
    }
    actual_rows = [
        (
            round(float(row["source_start_seconds"]), 6),
            round(float(row["source_end_seconds"]), 6),
            str(row["text_sha256"]),
        )
        for row in caption_rows
    ]
    actual = set(actual_rows)
    split_count = sum(bool(row.get("split_at_cut_boundary")) for row in caption_rows)
    duplicate_count = len(actual_rows) - len(actual)
    missing_count = len(expected - actual)
    unexpected_count = len(actual - expected)
    coverage = 1.0 if not expected else len(expected & actual) / len(expected)
    caption_readback.update(
        {
            "mode": "provider_sidecar",
            "output_artifact": "captions.srt",
            "split_at_cut_boundary_count": split_count,
            "duplicate_cue_count": duplicate_count,
            "expected_eligible_cue_count": len(expected),
            "missing_eligible_cue_count": missing_count,
            "unexpected_cue_count": unexpected_count,
            "mapping_coverage_ratio": round(coverage, 6),
            "double_display_rejected": False,
            "double_display_status": "unverified",
        }
    )
    if split_count or duplicate_count or missing_count or unexpected_count:
        caption_readback["status"] = "failed"


def _selected_transcript_segments(timeline: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cut in timeline["cuts"]:
        for segment_id in cut["transcript_segment_ids"]:
            rows.append(
                {
                    "segment_id": segment_id,
                    "cut_id": cut["cut_id"],
                    "section": cut["section"],
                }
            )
    return rows


def _transcript_ids_for_caption_row(
    row: dict[str, Any], cuts: list[dict[str, Any]]
) -> list[str]:
    cut_ids = set(str(row.get("cut_id") or "").split("+"))
    values: list[str] = []
    for cut in cuts:
        if cut["cut_id"] in cut_ids:
            values.extend(cut.get("transcript_segment_ids") or [])
    return list(dict.fromkeys(values))


def _attach_caption_ids(
    cuts: list[dict[str, Any]], caption_rows: list[dict[str, Any]]
) -> None:
    for cut in cuts:
        cut["caption_ids"] = [
            row["caption_id"]
            for row in caption_rows
            if cut["cut_id"] in str(row.get("cut_id") or "").split("+")
        ]


def _closed_gates() -> dict[str, Any]:
    return {
        "production_acceptance": False,
        "production_subtitle_design_acceptance": False,
        "rights_status": "pending_or_snapshot_only",
        "thumbnail_acceptance": False,
        "public_or_publishing_acceptance": False,
        "upload_attempted": False,
    }


def _validated_manifest_path(value: Any) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise EditorialVideoCandidateError(
            "run manifest contains an unsafe payload path", stage="manifest"
        )
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or value != path.as_posix()
        or any(part in {"", ".", ".."} for part in path.parts)
        or path.as_posix() == "run_manifest.json"
    ):
        raise EditorialVideoCandidateError(
            f"run manifest contains an unsafe payload path: {value}",
            stage="manifest",
        )
    return path.as_posix()


def _payload_tree_digest(rows: list[dict[str, Any]]) -> str:
    normalized = sorted(
        (
            {
                "repo_relative_path": str(row.get("repo_relative_path") or ""),
                "byte_size": row.get("byte_size"),
                "sha256": row.get("sha256"),
            }
            for row in rows
        ),
        key=lambda row: row["repo_relative_path"],
    )
    encoded = json.dumps(
        normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _package_tree_digest(output_dir: Path) -> str:
    if not output_dir.is_dir():
        raise EditorialVideoCandidateError(
            "successful package directory is missing", stage="manifest"
        )
    rows = [
        {
            "repo_relative_path": path.relative_to(output_dir).as_posix(),
            "byte_size": path.stat().st_size,
            "sha256": _sha256(path),
        }
        for path in sorted(item for item in output_dir.rglob("*") if item.is_file())
    ]
    return _payload_tree_digest(rows)


def _validate_payload_tree_no_links(root: Path) -> None:
    if _path_is_linkish(root):
        raise EditorialVideoCandidateError(
            "run manifest package root must not be a symlink", stage="manifest"
        )
    resolved_root = root.resolve(strict=True)
    for path in root.rglob("*"):
        if _path_is_linkish(path):
            raise EditorialVideoCandidateError(
                f"run manifest payload symlink is forbidden: "
                f"{path.relative_to(root).as_posix()}",
                stage="manifest",
            )
        try:
            path.resolve(strict=True).relative_to(resolved_root)
        except (OSError, ValueError) as exc:
            raise EditorialVideoCandidateError(
                f"run manifest payload target escapes package: "
                f"{path.relative_to(root).as_posix()}",
                stage="manifest",
            ) from exc


def _validate_payload_target(root: Path, path: Path, relative_path: str) -> None:
    current = root
    for part in PurePosixPath(relative_path).parts:
        current = current / part
        if _path_is_linkish(current):
            raise EditorialVideoCandidateError(
                f"run manifest payload symlink is forbidden: {relative_path}",
                stage="manifest",
            )
    if not path.exists():
        return
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (OSError, ValueError) as exc:
        raise EditorialVideoCandidateError(
            f"run manifest payload target escapes package: {relative_path}",
            stage="manifest",
        ) from exc


def _run_journal_dir(output_dir: Path) -> Path:
    return output_dir.parent / f"{output_dir.name}.run_journal"


def _validated_run_journal_dir(
    output_dir: Path, *, requested: Path | None = None
) -> Path:
    output = output_dir.resolve(strict=False)
    expected = _run_journal_dir(output)
    from _video_storage import canonical_legacy_path
    raw_requested = canonical_legacy_path(requested) if requested is not None else expected
    if ".." in raw_requested.parts:
        raise EditorialVideoCandidateError(
            "run journal aliases are forbidden", stage="source_resolution"
        )
    if _path_has_symlink_component(raw_requested) or _path_has_symlink_component(
        expected
    ):
        raise EditorialVideoCandidateError(
            "run journal symlink paths are forbidden", stage="source_resolution"
        )
    journal = raw_requested.resolve(strict=False)
    if journal != expected.resolve(strict=False):
        raise EditorialVideoCandidateError(
            "run journal override must be the deterministic output sibling",
            stage="source_resolution",
        )
    try:
        journal.relative_to(output)
    except ValueError:
        pass
    else:
        raise EditorialVideoCandidateError(
            "run journal must remain external to the candidate package",
            stage="source_resolution",
        )
    if journal == output:
        raise EditorialVideoCandidateError(
            "run journal must not equal the candidate package",
            stage="source_resolution",
        )
    return expected


def _path_has_symlink_component(path: Path) -> bool:
    current = path
    while True:
        if _path_is_linkish(current):
            return True
        parent = current.parent
        if parent == current:
            return False
        current = parent


def _path_is_linkish(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)
    if path.is_symlink() or bool(is_junction and is_junction()):
        return True
    try:
        attributes = getattr(os.lstat(path), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _manifest_self_hash(manifest: dict[str, Any]) -> str:
    payload = json.loads(json.dumps(manifest, ensure_ascii=False))
    payload.setdefault("manifest_self_integrity", {})["sha256"] = None
    return out12.content_fingerprint(payload)


def _escape_filter_path(path: Path) -> str:
    value = path.resolve().as_posix().replace("\\", "/")
    return value.replace(":", r"\:").replace("'", r"\'")


def _display_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _resolved(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EditorialVideoCandidateError(
            f"invalid {label}: {exc}", stage="source_resolution"
        ) from exc
    if not isinstance(payload, dict):
        raise EditorialVideoCandidateError(
            f"{label} must be an object", stage="source_resolution"
        )
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(
    command: list[str],
    *,
    runner: ffmpeg_tiny.Runner,
    stage: str,
    allow_failure: bool = False,
    timeout: int = out12.COMMAND_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess[str]:
    try:
        result = runner(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise EditorialVideoCandidateError(
            f"external command failed before exit: {exc}", stage=stage
        ) from exc
    if result.returncode != 0 and not allow_failure:
        digest = hashlib.sha256((result.stderr or "").encode("utf-8")).hexdigest()
        raise EditorialVideoCandidateError(
            f"external command failed: exit={result.returncode}; stderr_sha256={digest}",
            stage=stage,
        )
    return result


def _seconds(value: float) -> str:
    return f"{float(value):.6f}".rstrip("0").rstrip(".")
