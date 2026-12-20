"""Measured judgment of a build-multicam-director artifact (ED-14)."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from typing import Any

from src.integrations.render.ffmpeg_tiny import TinyRenderError, probe_media
from src.integrations.render.multicam_director import FINAL_VIDEO, MANIFEST_SCHEMA, PLAN_SCHEMA, sha256_file
from src.pipeline.multicam_sync import SCHEMA_VERSION as SYNC_SCHEMA

MIN_LENGTH = 60.0
MAX_LENGTH = 600.0
MIN_AUDIO_RUN = 60.0
DURATION_TOLERANCE = 0.5
REQUIRED = ("technical", "sync", "audio_continuity")


def _read_object(path: Path, schema: str) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != schema:
        raise ValueError(f"{path.name}: expected {schema}")
    return data


def _plan_segments(plan: dict[str, Any]) -> list[tuple[str, str, float]]:
    segments = []
    for row in plan["segments"]:
        view = row["view"]
        audio = row.get("audio") or view  # Same default as the renderer.
        duration = float(row["event_out_seconds"]) - float(row["event_in_seconds"])
        if not isinstance(view, str) or not view or not isinstance(audio, str):
            raise ValueError("each segment needs a camera and an effective audio source")
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("each segment needs a finite positive duration")
        segments.append((view, audio, duration))
    if not segments:
        raise ValueError("the plan contains no segments")
    return segments


def _technical(folder: Path, plan: dict[str, Any], total: float) -> dict[str, Any]:
    manifest = _read_object(folder / "run_manifest.json", MANIFEST_SCHEMA)
    checks = manifest["checks"]
    if manifest["artifact_id"] != plan["artifact_id"] or not all(
        checks.get(check) is True for check in ("resolution", "has_audio", "duration")
    ):
        return {"result": "fail", "why": "the manifest does not record a successful render for this plan"}

    payload_hashes = {row["path"]: row["sha256"] for row in manifest["payloads"]}
    final_video = manifest["final_video"]
    expected_hashes = {name: payload_hashes.get(name) for name in ("plan.json", "sync.json")}
    expected_hashes[FINAL_VIDEO] = final_video["sha256"]
    if final_video["path"] != FINAL_VIDEO or any(
        sha256_file(folder / name) != expected for name, expected in expected_hashes.items()
    ):
        return {"result": "fail", "why": "plan, sync or video does not match the render manifest"}

    probe = probe_media(input_path=folder / FINAL_VIDEO).metadata
    duration = probe.get("duration_seconds")
    streams = probe["stream_counts"]
    if duration is None:
        return {"result": "not_measured", "why": "video duration unavailable", "probe": probe}
    passed = streams["video"] > 0 and streams["audio"] > 0 and abs(duration - total) <= DURATION_TOLERANCE
    return {"result": "pass" if passed else "fail", "probe": probe, "planned_duration": total,
            "duration_tolerance_seconds": DURATION_TOLERANCE, "video_sha256": final_video["sha256"]}


def _sync(folder: Path, plan: dict[str, Any], used_sources: set[str]) -> dict[str, Any]:
    sync_path = folder / "sync.json"
    sync = _read_object(sync_path, SYNC_SCHEMA)
    if sha256_file(sync_path) != plan["sync_sha256"]:
        return {"result": "fail", "why": "sync.json does not match plan.sync_sha256"}
    statuses = {source["source_id"]: source.get("status") for source in sync["sources"]}
    used_statuses = {source: statuses.get(source) for source in sorted(used_sources)}
    reference = sync.get("reference_source_id")
    passed = all(status == "aligned" or (source == reference and status == "reference")
                 for source, status in used_statuses.items())
    return {"result": "pass" if passed else "fail", "used_sources": used_statuses, "reference_source_id": reference}


def judge_multicam(folder: Path) -> dict[str, Any]:
    criteria = {name: {"result": "not_applicable"} for name in ("clip_alignment", "speech_density")}
    artifact_id = None
    input_errors = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)
    try:
        plan = _read_object(folder / "plan.json", PLAN_SCHEMA)
        artifact_id = plan.get("artifact_id")
        segments = _plan_segments(plan)
        total = math.fsum(duration for _, _, duration in segments)
    except input_errors as exc:
        for name in (*REQUIRED, "length"):
            criteria[name] = {"result": "not_measured", "why": f"plan.json: {exc}"}
    else:
        try:
            criteria["technical"] = _technical(folder, plan, total)
        except (*input_errors, TinyRenderError) as exc:
            criteria["technical"] = {"result": "not_measured", "why": str(exc)}
        try:
            sources = {source for view, audio, _ in segments for source in (view, audio)}
            criteria["sync"] = _sync(folder, plan, sources)
        except input_errors as exc:
            criteria["sync"] = {"result": "not_measured", "why": str(exc)}

        audio_runs = [
            {"source_id": source, "seconds": math.fsum(duration for _, _, duration in run)}
            for source, run in groupby(segments, key=lambda segment: segment[1])
        ]
        shortest = min(run["seconds"] for run in audio_runs)
        passed = len(audio_runs) == 1 or shortest >= MIN_AUDIO_RUN
        criteria["audio_continuity"] = {"result": "pass" if passed else "fail", "shortest_seconds": shortest,
                                        "min": MIN_AUDIO_RUN, "runs": audio_runs}
        criteria["length"] = {"result": "pass" if MIN_LENGTH <= total <= MAX_LENGTH else "fail",
                              "seconds": total, "min": MIN_LENGTH, "max": MAX_LENGTH}

    reasons = [f"{name} failed" for name, criterion in criteria.items() if criterion["result"] == "fail"]
    reasons.extend(f"{name} not measured" for name in REQUIRED if criteria[name]["result"] == "not_measured")
    return {"schema_version": "clippipegen.multicam_judgment.v1", "artifact_id": artifact_id,
            "verdict": "reject" if reasons else "accept",
            "reason": "; ".join(reasons) if reasons else "all measured criteria pass", "criteria": criteria,
            "judged_at": datetime.now(timezone.utc).isoformat(), "judged_by": "rule:judge-output.multicam.v1"}
