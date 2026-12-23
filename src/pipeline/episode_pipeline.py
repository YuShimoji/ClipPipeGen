"""End-to-end stage readback for one episode (SH-02L extension).

Reads the files each pipeline step leaves in the episode directory and reports
one state per stage, from the rights record to the private upload receipt.
This is a read-only readback: it validates nothing beyond what
``episode_status`` already validated, writes nothing, and never gates a CLI.
The integrated ``episode_pack`` manifest (SH-02) is a separate, proposed feature.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

COMPLETION_TARGET = "private upload receipt (D5: 1 episode reaches YouTube private upload and receipt)"

SOURCE_MEDIA_KINDS = ("source_video", "source_audio")


def build_pipeline_status(ep_dir: Path, base: Path, status: dict[str, Any]) -> dict[str, Any]:
    """Return ordered stage readback for ``ep_dir``.

    ``status`` is the partially built ``build_episode_status`` payload; the lane
    sections already computed there are reused so the two views cannot disagree.
    """
    stages = [
        _rights_stage(status),
        _source_media_stage(ep_dir, base, status.get("selection") or {}),
        _transcript_stage(status),
        _cuts_stage(status),
        _context_stage(status),
        _subtitles_stage(status),
        _render_stage(status.get("selection") or {}),
        _nle_export_stage(ep_dir, base),
        _thumbnail_stage(status, ep_dir, base),
        _publish_draft_stage(ep_dir, base, status.get("selection") or {}),
        _upload_stage(ep_dir, base),
    ]
    ready = [s for s in stages if s["state"] == "ready"]
    first_incomplete = next((s for s in stages if s["state"] != "ready"), None)
    return {
        "completion_target": COMPLETION_TARGET,
        "stages": stages,
        "ready_count": len(ready),
        "stage_count": len(stages),
        "end_to_end_ready": len(ready) == len(stages),
        "first_incomplete_stage": first_incomplete["id"] if first_incomplete else None,
        "not_implemented_stages": [s["id"] for s in stages if not s["implemented"]],
        "readback_only": True,
    }


def _stage(
    stage_id: str,
    label: str,
    state: str,
    *,
    feature_ids: list[str],
    next_command: str,
    detail: str = "",
    evidence: list[str] | None = None,
    implemented: bool = True,
) -> dict[str, Any]:
    return {
        "id": stage_id,
        "label": label,
        "state": state,
        "implemented": implemented,
        "feature_ids": feature_ids,
        "detail": detail,
        "evidence": evidence or [],
        "next_command": next_command,
    }


def _rights_stage(status: dict[str, Any]) -> dict[str, Any]:
    rights = status.get("rights") or {}
    artifact = (status.get("artifacts") or {}).get("rights_manifest") or {}
    compliance = rights.get("compliance_status")
    detail = f"compliance_status={compliance}" if compliance else ""
    if rights.get("state") == "blocked":
        detail = f"{len(rights.get('schema_issues') or [])} schema issue(s); {detail}".strip("; ")
    return _stage(
        "rights",
        "Rights record",
        rights.get("state") or "missing",
        feature_ids=["CR-01"],
        next_command="init-episode / set-compliance",
        detail=detail,
        evidence=[artifact["path"]] if artifact.get("exists") else [],
    )


def _source_media_stage(ep_dir: Path, base: Path, selection: dict[str, Any]) -> dict[str, Any]:
    ledger = _load_json(ep_dir / "material_ledger.json")
    entries = [
        m
        for m in (ledger.get("materials") or [])
        if isinstance(m, dict) and m.get("kind") in SOURCE_MEDIA_KINDS
    ]
    evidence: list[str] = []
    missing_files: list[str] = []
    kinds: set[str] = set()
    for entry in entries:
        file_path = entry.get("file_path")
        if not isinstance(file_path, str) or not file_path:
            continue
        resolved = _resolve(file_path, base)
        if resolved.exists():
            evidence.append(file_path.replace("\\", "/"))
            kinds.add(str(entry.get("kind")))
        else:
            missing_files.append(file_path.replace("\\", "/"))
    receipts = sorted((ep_dir / "materials").glob("*/fetch_receipt.json")) if (ep_dir / "materials").is_dir() else []
    evidence.extend(_display(p, base) for p in receipts)

    if not entries:
        state = "missing"
        detail = "no source_video / source_audio material in material_ledger"
    elif missing_files:
        state = "blocked"
        detail = f"{len(missing_files)} ledger source file(s) not found: {', '.join(missing_files[:3])}"
    else:
        state = "ready"
        detail = f"kinds={','.join(sorted(kinds))}; fetch_receipts={len(receipts)}"
    stage = _stage(
        "source_media",
        "Source media",
        state,
        feature_ids=["INT-02"],
        next_command="fetch-source-video / fetch-source-audio",
        detail=detail,
        evidence=evidence,
    )
    stage["materials"] = [
        {
            "id": entry.get("id"),
            "kind": entry.get("kind"),
            "path": str(entry.get("file_path") or "").replace("\\", "/"),
        }
        for entry in entries
    ]
    # Explicit adoption (episode_selection.json). Registered-but-unadopted
    # material never feeds a later stage by ledger order.
    version = selection.get("current_version") or {}
    adopted = {
        role: {"id": item.get("material_id"), "path": item.get("path"), "state": item.get("state")}
        for role, item in (version.get("media") or {}).items()
    }
    stage["adopted"] = {"version_id": selection.get("current_version_id"), **adopted}
    if state == "ready" and not adopted:
        stage["state"] = "manual_needed"
        stage["detail"] = f"{detail}; not adopted yet (未照合): choose the video and audio to use"
    elif adopted:
        stage["detail"] = (
            f"{detail}; adopted {selection.get('current_version_id')}: "
            + ", ".join(f"{role}={item['id']} ({item['state']})" for role, item in adopted.items())
        )
        if any(item["state"] != "verified" for item in adopted.values()):
            stage["state"] = "blocked"
    return stage


def _transcript_stage(status: dict[str, Any]) -> dict[str, Any]:
    transcript = (status.get("editing") or {}).get("transcript") or {}
    artifact = (status.get("artifacts") or {}).get("transcript") or {}
    state = transcript.get("state") or "missing"
    detail = ""
    if state != "missing":
        detail = (
            f"segments={transcript.get('segments_count', 0)}; "
            f"review_status={transcript.get('review_status')}; engine={transcript.get('engine')}"
        )
    return _stage(
        "transcript",
        "Transcript",
        state,
        feature_ids=["ED-07"],
        next_command="transcribe-audio / review-transcript",
        detail=detail,
        evidence=[artifact["path"]] if artifact.get("exists") else [],
    )


def _cuts_stage(status: dict[str, Any]) -> dict[str, Any]:
    editing = status.get("editing") or {}
    artifact = (status.get("artifacts") or {}).get("edit_pack") or {}
    count = editing.get("cut_candidates_count", 0)
    selected = editing.get("selected_cuts_count", 0)
    if not artifact.get("exists"):
        state = "missing"
    elif editing.get("state") == "blocked":
        state = "blocked"
    elif count == 0:
        state = "manual_needed"
    else:
        state = "ready"
    return _stage(
        "cuts",
        "Cut candidates",
        state,
        feature_ids=["ED-01", "ED-02"],
        next_command="generate-cuts / add-cut-candidate",
        detail=f"candidates={count}; selected={selected}" if artifact.get("exists") else "",
        evidence=[artifact["path"]] if artifact.get("exists") else [],
    )


def _context_stage(status: dict[str, Any]) -> dict[str, Any]:
    editing = status.get("editing") or {}
    counts = editing.get("context_checks") or {}
    total = editing.get("cut_candidates_count", 0)
    if total == 0:
        state = "missing"
    elif counts.get("failed_count", 0):
        state = "blocked"
    elif counts.get("not_checked_count", 0) == total:
        state = "missing"
    elif counts.get("not_checked_count", 0) or counts.get("needs_review_count", 0):
        state = "manual_needed"
    else:
        state = "ready"
    detail = (
        f"passed={counts.get('passed_count', 0)}; needs_review={counts.get('needs_review_count', 0)}; "
        f"failed={counts.get('failed_count', 0)}; not_checked={counts.get('not_checked_count', 0)}"
        if total
        else ""
    )
    return _stage(
        "context_check",
        "Context check",
        state,
        feature_ids=["ED-03"],
        next_command="check-cut-context",
        detail=detail,
    )


def _subtitles_stage(status: dict[str, Any]) -> dict[str, Any]:
    editing = status.get("editing") or {}
    count = editing.get("subtitles_count", 0)
    return _stage(
        "subtitles",
        "Subtitle draft",
        "ready" if count else "missing",
        feature_ids=["ED-04"],
        next_command="generate-subtitles / import-subtitle-track",
        detail=f"subtitles={count}" if count else "",
    )


def _render_stage(selection: dict[str, Any]) -> dict[str, Any]:
    """Current output = bound to the live adoption + edit fingerprint and byte-identical."""
    current = selection.get("current_output")
    unbound = selection.get("unbound_outputs") or []
    history = (selection.get("history") or {}).get("outputs") or []
    interrupted = selection.get("interrupted") or []
    counts = f"history={len(history)}; unmatched={len(unbound)}; interrupted={len(interrupted)}"
    if current:
        state = "ready"
        detail = f"current {current['output_id']} from {current['selection_version']}; {counts}; diagnostic output, not production acceptance"
        evidence = [current["path"]]
    elif selection.get("current_version_id"):
        state = "missing"
        detail = f"no output from the current adoption {selection['current_version_id']}; {counts}"
        evidence = []
    elif unbound:
        state = "manual_needed"
        detail = f"{len(unbound)} video(s) not matched to an adoption (未照合); adopt media, then render"
        evidence = []
    else:
        state = "missing"
        detail = ""
        evidence = []
    stage = _stage(
        "render",
        "Rendered video",
        state,
        feature_ids=["OUT-01", "OUT-12"],
        next_command="render-selected-output",
        detail=detail,
        evidence=evidence,
    )
    stage["current_output"] = current
    return stage


def _nle_export_stage(ep_dir: Path, base: Path) -> dict[str, Any]:
    exports_dir = ep_dir / "exports"
    csvs = sorted(exports_dir.glob("*/nle_cut_list.csv")) if exports_dir.is_dir() else []
    return _stage(
        "nle_export",
        "NLE export",
        "ready" if csvs else "missing",
        feature_ids=["ED-06"],
        next_command="export-nle",
        detail=f"cut_lists={len(csvs)}" if csvs else "",
        evidence=[_display(p, base) for p in csvs[:5]],
    )


def _thumbnail_stage(status: dict[str, Any], ep_dir: Path, base: Path) -> dict[str, Any]:
    thumb = status.get("thumbnail") or {}
    if thumb.get("entry_id"):
        return _stage(
            "thumbnail",
            "Preview thumbnail",
            thumb["state"],
            feature_ids=["TH-02"],
            next_command="build-publish-draft",
            detail=f"current preview entry {thumb['entry_id']}",
            evidence=[thumb["path"]],
        )
    artifacts = status.get("artifacts") or {}
    result = artifacts.get("thumbnail_patch_result") or {}
    inp = artifacts.get("thumbnail_patch_input") or {}
    if result.get("exists"):
        state = thumb.get("state") or "blocked"
    elif inp.get("exists"):
        state = "blocked" if thumb.get("state") == "blocked" else "manual_needed"
    else:
        state = "missing"
    evidence = [a["path"] for a in (inp, result) if a.get("exists")]
    detail = "patch result present" if result.get("exists") else ("input present; patch not run" if inp.get("exists") else "")
    export = ep_dir / "thumbnail_export.json"
    if export.is_file():
        evidence.append(_display(export, base))
        exported = _load_json(export)
        image = (exported.get("output_image") or {}) if isinstance(exported.get("output_image"), dict) else {}
        if exported.get("errors"):
            detail = f"{detail}; finalize-thumbnail reported errors".strip("; ")
        elif image:
            detail = f"{detail}; final image {image.get('width')}x{image.get('height')}".strip("; ")
    return _stage(
        "thumbnail",
        "Thumbnail patch",
        state,
        feature_ids=["TH-01", "TH-02"],
        next_command="patch-thumbnail / finalize-thumbnail",
        detail=detail,
        evidence=evidence,
    )


def _publish_draft_stage(ep_dir: Path, base: Path, selection: dict[str, Any]) -> dict[str, Any]:
    path = ep_dir / "publish_draft.json"
    next_command = "build-publish-draft, then record-decision --kind rights_acceptance"
    if not path.is_file():
        return _stage("publish_draft", "Publish draft", "missing", feature_ids=["PB-01"], next_command=next_command)
    try:
        from .publish_draft import load_publish_draft, validate_publish_draft

        draft = load_publish_draft(path)
        errors = [i for i in validate_publish_draft(draft, draft_dir=path.parent) if i.severity == "error"]
    except Exception as exc:  # readback only: an unreadable draft is reported, never raised
        return _stage(
            "publish_draft",
            "Publish draft",
            "blocked",
            feature_ids=["PB-01"],
            next_command=next_command,
            detail=f"unreadable: {type(exc).__name__}",
            evidence=[_display(path, base)],
        )
    privacy = (draft.get("status") or {}).get("privacyStatus") or "private"
    detail = f"privacy={privacy}"
    if errors:
        detail = f"{len(errors)} validation error(s); {detail}"
    link = selection.get("publish_draft") or {}
    not_current = selection.get("current_version_id") is not None and not link.get("media_is_current_output")
    if not_current:
        detail = f"draft video is not the current output (history); rebuild the draft; {detail}"
    return _stage(
        "publish_draft",
        "Publish draft",
        "blocked" if errors or not_current else "ready",
        feature_ids=["PB-01"],
        next_command=next_command,
        detail=detail,
        evidence=[_display(path, base)],
    )


def _upload_stage(ep_dir: Path, base: Path) -> dict[str, Any]:
    path = ep_dir / "upload_receipt.json"
    next_command = "upload-youtube --dry-run, then upload-youtube (needs a current rights_acceptance decision)"
    feature_ids = ["PB-02", "PB-04", "INT-01"]
    if not path.is_file():
        return _stage("upload_receipt", "Private upload receipt", "missing", feature_ids=feature_ids, next_command=next_command)
    receipt = _load_json(path)
    receipt_state = receipt.get("state") or "unknown"
    video_id = (receipt.get("video") or {}).get("id")
    uploaded = receipt_state in {"uploaded", "uploaded_thumbnail_failed"} and bool(video_id)
    if uploaded and receipt_state == "uploaded":
        state = "ready"
    elif uploaded:
        state = "manual_needed"
    else:
        state = "blocked"
    detail = f"state={receipt_state}" + (f"; video={video_id}" if video_id else "")
    return _stage(
        "upload_receipt",
        "Private upload receipt",
        state,
        feature_ids=feature_ids,
        next_command=next_command,
        detail=detail,
        evidence=[_display(path, base)],
    )


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _resolve(value: str, base: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def _display(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")
