"""SH-02-lite: episode status adapter for the GUI MVP.

Full episode_pack is intentionally postponed until Editing / Publishing exist.
This module only reads current Slice 1 artifacts and returns operator-facing
status for the GUI.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import material_ledger as ledger_mod
from . import nlmytgen_bridge as bridge
from .rights_manifest import (
    evaluate_compliance_auto_fail,
    load_rights_manifest,
    validate_rights_manifest,
)
from .thumbnail_patch import (
    load_thumbnail_patch_input,
    validate_thumbnail_patch_input,
)
from .edit_pack import load_edit_pack, validate_edit_pack
from .episode_pipeline import build_pipeline_status
from .editor_flow import build_editor_flow
from .episode_selection import build_selection_status, summarize_use_timeline
from .preview_entry import ENTRIES
from .publish_draft import preview_source
from .review_surface import LEGACY_SURFACE_NAME, discover_review_surfaces, resolve_review_surface
from .transcript import (
    count_segment_review_statuses,
    load_transcript,
    validate_transcript,
)

SCHEMA_VERSION = "v1"


def build_episode_status(
    *,
    episode_dir: str | Path,
    base_dir: str | Path = ".",
    bridge_config_path: str | Path = bridge.CONFIG_PATH_DEFAULT,
    include_pack: bool = True,
) -> dict[str, Any]:
    """Return a compact status object for one episode directory."""
    base = Path(base_dir)
    ep_dir = Path(episode_dir)
    if not ep_dir.is_absolute():
        ep_dir = base / ep_dir

    status: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "episode_dir": _display_path(ep_dir, base),
        "episode_id": None,
        "artifacts": {},
        "rights": {"state": "missing"},
        "materials": {"state": "missing"},
        "editing": {"state": "missing"},
        "thumbnail": {"state": "missing"},
        "operator_review": {},
        "final_cut_decision": {},
        "settings": {"bridge_config": _bridge_config_status(bridge_config_path)},
        "next_action": {},
    }

    rights_path = ep_dir / "rights_manifest.json"
    ledger_path = ep_dir / "material_ledger.json"
    edit_pack_path = ep_dir / "edit_pack.json"
    transcript_path = ep_dir / "transcript.json"
    thumb_input_path = ep_dir / "thumbnail_patch_input.json"
    thumb_result_path = ep_dir / "thumbnail_patch_result.json"

    status["artifacts"] = {
        "rights_manifest": _artifact(rights_path, base),
        "material_ledger": _artifact(ledger_path, base),
        "edit_pack": _artifact(edit_pack_path, base),
        "transcript": _artifact(transcript_path, base),
        "thumbnail_patch_input": _artifact(thumb_input_path, base),
        "thumbnail_patch_result": _artifact(thumb_result_path, base),
    }

    if rights_path.exists():
        _fill_rights_status(status, rights_path)
    if ledger_path.exists():
        _fill_material_status(status, ledger_path, base)
    if edit_pack_path.exists():
        _fill_editing_status(status, edit_pack_path)
    _fill_transcript_status(status, transcript_path)
    if thumb_input_path.exists():
        _fill_thumbnail_input_status(status, thumb_input_path)
    if thumb_result_path.exists():
        _fill_thumbnail_result_status(status, thumb_result_path)

    status["operator_review"] = _operator_review_status(ep_dir, base, status)
    status["final_cut_decision"] = _final_cut_decision_status(ep_dir, base)
    status["selection"] = build_selection_status(ep_dir, base)
    if (ep_dir / ENTRIES).is_file():
        _fill_preview_thumbnail_status(status, ep_dir, base)
    status["use_timeline"] = summarize_use_timeline(ep_dir, base)
    status["pipeline"] = build_pipeline_status(ep_dir, base, status)
    status["decisions"] = _annotate_decision_targets(_decision_receipts_status(ep_dir, base), status["selection"], base)
    if include_pack:
        status["episode_pack"] = _episode_pack_status(ep_dir, base)
    status["next_action"] = _choose_next_action(status)
    status["editor_flow"] = build_editor_flow(ep_dir, base, status)
    return status


def _decision_receipts_status(ep_dir: Path, base: Path) -> list[dict[str, Any]]:
    """SH-11 receipts under review/decisions/, each re-verified (current / stale / invalid)."""
    from .episode_pack import DECISIONS_DIR, collect_decisions

    if not (ep_dir / DECISIONS_DIR).is_dir():
        return []
    return collect_decisions(ep_dir, base)


def _annotate_decision_targets(
    decisions: list[dict[str, Any]], selection: dict[str, Any], base: Path
) -> list[dict[str, Any]]:
    """Mark each receipt as about the current output, a history output, or other files.

    A decision is never carried over to a new output: only ``current_output``
    receipts are offered as the current verdict by the GUI.
    """
    current = selection.get("current_output") or {}
    history = {o.get("sha256") for o in (selection.get("history") or {}).get("outputs") or []}
    for decision in decisions:
        receipt = _load_json_dict(Path(decision["path"]) if Path(decision["path"]).is_absolute() else base / decision["path"])
        shas = {s.get("sha256") for s in receipt.get("subjects") or [] if isinstance(s, dict)}
        if current.get("sha256") in shas:
            decision["target"] = "current_output"
        elif shas & history or any(
            str(s.get("path", "")).endswith(".mp4") for s in receipt.get("subjects") or [] if isinstance(s, dict)
        ):
            decision["target"] = "history_output"
        else:
            decision["target"] = "other"
    return decisions


def _load_json_dict(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _episode_pack_status(ep_dir: Path, base: Path) -> dict[str, Any]:
    """SH-02 readback: is there an episode_pack.json and is it still current?"""
    from .episode_pack import PACK_FILENAME, EpisodePackError, validate_episode_pack

    pack_path = ep_dir / PACK_FILENAME
    if not pack_path.is_file():
        return {"state": "missing", "path": _display_path(pack_path, base)}
    try:
        result = validate_episode_pack(pack_path=pack_path, base_dir=base)
    except EpisodePackError as exc:
        return {"state": "invalid", "path": _display_path(pack_path, base), "reason": str(exc)}
    return {
        "state": result["state"],
        "path": _display_path(pack_path, base),
        "reason": result.get("reason"),
        "generated_at": result.get("generated_at"),
        "changes": result.get("changes") or [],
        "completeness": result.get("completeness"),
    }


def _artifact(path: Path, base: Path) -> dict[str, Any]:
    return {
        "path": _display_path(path, base),
        "exists": path.exists(),
    }


def _display_path(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def _bridge_config_status(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path)
    out: dict[str, Any] = {
        "path": str(path).replace("\\", "/"),
        "exists": path.exists(),
        "ready": False,
    }
    try:
        cfg = bridge.BridgeConfig.load(path)
    except bridge.BridgeConfigError as exc:
        out["message"] = str(exc)
        return out
    out["ready"] = True
    out["root_source"] = cfg.root_source
    out["message"] = (
        "NLMYTGen bridge config looks ready"
        if path.exists()
        else f"NLMYTGen auto-resolved ({cfg.root_source}): {cfg.nlmytgen_root}"
    )
    return out


def _fill_rights_status(status: dict[str, Any], rights_path: Path) -> None:
    manifest = load_rights_manifest(rights_path)
    status["episode_id"] = manifest.get("episode_id")
    schema_issues = validate_rights_manifest(manifest)
    review_notes = evaluate_compliance_auto_fail(manifest)
    compliance = manifest.get("compliance_check") or {}
    source = manifest.get("source_video") if isinstance(manifest.get("source_video"), dict) else {}
    state = "ready"
    if schema_issues:
        state = "blocked"

    status["rights"] = {
        "state": state,
        "compliance_status": compliance.get("status"),
        "schema_issues": [i.to_dict() for i in schema_issues],
        "review_notes": [i.to_dict() for i in review_notes],
        "source_video": {k: source.get(k) for k in ("title", "channel", "url", "vod_status", "membership_only")},
        "talents": [t.get("name") for t in manifest.get("talents") or [] if isinstance(t, dict)],
        "checked_by": compliance.get("checked_by"),
        "checked_at": compliance.get("checked_at"),
    }


def _fill_material_status(status: dict[str, Any], ledger_path: Path, base: Path) -> None:
    ledger = ledger_mod.load_ledger(ledger_path)
    issues = ledger_mod.audit_ledger(ledger, base_dir=base)
    materials = ledger.get("materials") or []
    state = "ready"
    if issues:
        state = "blocked"
    elif not materials:
        state = "missing"

    status["materials"] = {
        "state": state,
        "materials_count": len(materials),
        "audit_issues_count": len(issues),
        "audit_issues": [i.to_dict() for i in issues],
        "items": [_material_view(m, base) for m in materials if isinstance(m, dict)],
    }


def _material_view(material: dict[str, Any], base: Path) -> dict[str, Any]:
    path = material.get("file_path")
    return {
        "id": material.get("id"),
        "kind": material.get("kind"),
        "path": path,
        "exists": isinstance(path, str) and bool(path) and _resolve_report_path(path, base).is_file(),
        "byte_size": material.get("byte_size"),
        "intended_uses": material.get("intended_uses") or [],
    }


def _fill_editing_status(status: dict[str, Any], edit_pack_path: Path) -> None:
    pack = load_edit_pack(edit_pack_path)
    issues = validate_edit_pack(pack)
    selected = pack.get("selected_cut_ids") or []
    candidates = pack.get("cut_candidates") or []
    subtitles = pack.get("subtitles") or []
    context_checks = _context_check_counts(candidates)
    state = "ready"
    if issues:
        state = "blocked"
    elif not candidates:
        state = "manual_needed"

    status["editing"] = {
        "state": state,
        "cut_candidates_count": len(candidates),
        "selected_cuts_count": len(selected),
        "subtitles_count": len(subtitles),
        "context_checks": context_checks,
        "schema_issues_count": len(issues),
        "schema_issues": [i.to_dict() for i in issues],
    }


def _fill_transcript_status(status: dict[str, Any], transcript_path: Path) -> None:
    editing = status.get("editing") or {}
    if not transcript_path.exists():
        editing["transcript"] = {
            "state": "missing",
            "segments_count": 0,
            "review_status": "missing",
            "reviewed_by": None,
            "reviewed_at": None,
            "segment_review_counts": count_segment_review_statuses([]),
            "schema_issues_count": 0,
            "schema_issues": [],
        }
        status["editing"] = editing
        return

    transcript = load_transcript(transcript_path)
    issues = validate_transcript(transcript)
    segments = transcript.get("segments") if isinstance(transcript.get("segments"), list) else []
    review = transcript.get("review") if isinstance(transcript.get("review"), dict) else {}
    editing["transcript"] = {
        "state": "ready" if not issues else "blocked",
        "segments_count": len(segments),
        "review_status": review.get("status", "unknown"),
        "reviewed_by": review.get("reviewed_by"),
        "reviewed_at": review.get("reviewed_at"),
        "segment_review_counts": count_segment_review_statuses(segments),
        "schema_issues_count": len(issues),
        "schema_issues": [i.to_dict() for i in issues],
        "engine": (transcript.get("stt") or {}).get("engine"),
        "language": transcript.get("language"),
    }
    status["editing"] = editing


def _fill_thumbnail_input_status(status: dict[str, Any], input_path: Path) -> None:
    payload = load_thumbnail_patch_input(input_path)
    issues = validate_thumbnail_patch_input(payload)
    status["thumbnail"] = {
        "state": "ready" if not issues else "blocked",
        "input_schema_issues": [i.to_dict() for i in issues],
        "slots_count": len(payload.get("slots") or []),
        "result_errors": [],
    }


def _fill_preview_thumbnail_status(status: dict[str, Any], ep_dir: Path, base: Path) -> None:
    try:
        entry, _, image = preview_source(ep_dir, base, "latest", selection=status["selection"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # An outdated entry cannot replace the independent patch readback.
        return
    status["thumbnail"] = {
        "state": "ready",
        "entry_id": entry["entry_id"],
        "path": _display_path(image, base),
    }


def _fill_thumbnail_result_status(status: dict[str, Any], result_path: Path) -> None:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    errors = (result.get("patch_result") or {}).get("errors") or []
    thumb = status.get("thumbnail") or {}
    thumb.update(
        {
            "state": "ready" if not errors else "blocked",
            "result_errors": errors,
            "readback": (result.get("patch_result") or {}).get("applied_slots", []),
        }
    )
    status["thumbnail"] = thumb


def _operator_review_status(ep_dir: Path, base: Path, status: dict[str, Any]) -> dict[str, Any]:
    review_dir, surface_source = resolve_review_surface(ep_dir)
    legacy = review_dir.name == LEGACY_SURFACE_NAME
    label = "R3" if legacy else f"{review_dir.name} review"
    required = {
        "cut_review_report": review_dir / "cut_review_report.html",
        "evidence_summary": review_dir / "evidence_summary.html",
        "non_repo_artifact_handoff": review_dir / "non_repo_artifact_handoff.html",
    }
    artifacts = {
        name: {
            "path": _display_path(path, base),
            "exists": path.exists() and path.is_file(),
        }
        for name, path in required.items()
    }
    missing = [item["path"] for item in artifacts.values() if not item["exists"]]
    visual_proof = _representative_visual_proof_status(review_dir, base)
    artifacts.update(visual_proof["artifacts"])
    for item in visual_proof["missing_review_artifacts"]:
        if item not in missing:
            missing.append(item)
    visual_proof_blocked = visual_proof["reviewability"] == "review_blocked_missing_artifacts"
    review_ready = not missing and not visual_proof_blocked
    rights_status = (status.get("rights") or {}).get("compliance_status") or "unknown"
    blocked_by = None
    if visual_proof_blocked:
        blocked_by = "representative_visual_proof"
    elif missing:
        blocked_by = "required_review_artifacts"

    if review_ready:
        next_human_action = (
            f"Parse current {label} JSON/HTML readbacks first; if a human visual judgment remains, "
            "ask for one targeted cut/context inspection with the minimum report path and exact question."
        )
    elif blocked_by == "representative_visual_proof" and visual_proof.get("report_html_exists"):
        next_human_action = (
            "Parse representative_visual_proof_report.json first; if a human visual judgment remains, "
            "ask for one targeted inspection of representative_visual_proof_report.html for scoped "
            "cut_002/cut_003 diagnostic evidence only. Do not treat cut_review_report.html as global "
            "review-ready until missing visual proof is resolved or waived."
        )
    else:
        next_human_action = (
            f"Restore or regenerate ignored {label} artifacts before final cut/context review; "
            f"Git alone cannot start {label}."
        )

    result = {
        "review_surface": review_dir.name,
        "review_surface_path": _display_path(review_dir, base),
        "surface_source": surface_source,
        "surface_present": review_dir.is_dir(),
        "surfaces": [
            {"name": item["name"], "path": _display_path(item["path"], base), "markers": item["markers"]}
            for item in discover_review_surfaces(ep_dir)
        ],
        "reviewability": "review_ready" if review_ready else "review_blocked_missing_artifacts",
        "review_ready": review_ready,
        "missing_review_artifacts": missing,
        "next_human_action": next_human_action,
        "recovery_doc": "docs/NON_REPO_ARTIFACT_HANDOFF.md",
        "production_candidate": False,
        "rights_status": rights_status,
        "artifacts": artifacts,
    }
    if blocked_by:
        result["blocked_by"] = blocked_by
    if visual_proof["state"] != "absent":
        result["representative_visual_proof"] = {
            key: value
            for key, value in visual_proof.items()
            if key not in {"artifacts", "missing_review_artifacts"}
        }
    return result


def _representative_visual_proof_status(review_dir: Path, base: Path) -> dict[str, Any]:
    report_json_path = review_dir / "representative_visual_proof_report.json"
    report_html_path = review_dir / "representative_visual_proof_report.html"
    if not report_json_path.exists() and not report_html_path.exists():
        return {
            "state": "absent",
            "reviewability": "not_applicable",
            "missing_review_artifacts": [],
            "artifacts": {},
        }

    artifacts: dict[str, dict[str, Any]] = {
        "representative_visual_proof_report_json": _artifact(report_json_path, base),
        "representative_visual_proof_report_html": _artifact(report_html_path, base),
    }
    missing: list[str] = []
    report: dict[str, Any] = {}
    report_readable = False
    if report_json_path.exists():
        try:
            report = json.loads(report_json_path.read_text(encoding="utf-8"))
            report_readable = True
        except (OSError, json.JSONDecodeError):
            missing.append(_display_path(report_json_path, base))
    else:
        missing.append(_display_path(report_json_path, base))

    if not report_html_path.exists():
        missing.append(_display_path(report_html_path, base))

    if report_readable:
        for name, value in (report.get("outputs") or {}).items():
            if not isinstance(value, str) or not value:
                continue
            if not (
                name.startswith("visual_proof_")
                or name.startswith("representative_visual_proof_report")
            ):
                continue
            path = _resolve_report_path(value, base)
            artifacts[name] = _artifact(path, base)
            if name.startswith("representative_visual_proof_report") and not path.exists():
                missing.append(_display_path(path, base))

        for item in report.get("unrestored_or_out_of_scope_artifacts") or []:
            if not isinstance(item, dict):
                continue
            raw_path = item.get("path")
            if not isinstance(raw_path, str) or not raw_path:
                continue
            path = _resolve_report_path(raw_path, base)
            artifact_name = path.stem.replace("-", "_")
            artifacts[artifact_name] = _artifact(path, base)
            if item.get("exists") is False or not path.exists():
                display = _display_path(path, base)
                if display not in missing:
                    missing.append(display)

    review_state = report.get("review_state")
    restore_succeeded = report.get("restore_succeeded")
    blocked = (
        bool(missing)
        or review_state == "review_blocked_missing_artifacts"
        or restore_succeeded is False
    )
    return {
        "state": "present",
        "reviewability": "review_blocked_missing_artifacts" if blocked else "review_ready",
        "report_readable": report_readable,
        "report_html_exists": report_html_path.exists(),
        "report_path": _display_path(report_json_path, base),
        "report_html_path": _display_path(report_html_path, base),
        "scope": report.get("scope"),
        "target_cuts": report.get("target_cuts") or [],
        "proof_generation_succeeded": report.get("proof_generation_succeeded"),
        "restore_succeeded": restore_succeeded,
        "review_state": review_state,
        "production_candidate": report.get("production_candidate") is True,
        "rights_status": report.get("rights_status") or "unknown",
        "missing_review_artifacts": missing,
        "artifacts": artifacts,
    }


def _resolve_report_path(value: str, base: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return base / path


def _final_cut_decision_status(ep_dir: Path, base: Path) -> dict[str, Any]:
    review_dir, _source = resolve_review_surface(ep_dir)
    packet_path = review_dir / "cut_decision_packet.json"
    report_path = review_dir / "cut_decision_report.html"
    artifacts = {
        "cut_decision_packet": _artifact(packet_path, base),
        "cut_decision_report": _artifact(report_path, base),
    }
    if not packet_path.exists():
        return {
            "state": "missing",
            "ready_for_next_acceptance_slice": False,
            "artifacts": artifacts,
            "summary": {},
            "production_candidate": False,
            "rights_status": "unknown",
        }
    try:
        packet = json.loads(packet_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "state": "blocked",
            "ready_for_next_acceptance_slice": False,
            "artifacts": artifacts,
            "summary": {},
            "production_candidate": False,
            "rights_status": "unknown",
            "message": "cut_decision_packet.json is not readable JSON",
        }
    summary = packet.get("summary") if isinstance(packet.get("summary"), dict) else {}
    keep_cut_ids = summary.get("keep_cut_ids") if isinstance(summary.get("keep_cut_ids"), list) else []
    raw_next_recommended_action = (packet.get("next_step") or {}).get("recommended")
    next_recommended_action = raw_next_recommended_action
    next_recommended_action_note = None
    if raw_next_recommended_action == "production_subtitle_render_acceptance":
        next_recommended_action = "select_narrow_limitation_lift_slice"
        next_recommended_action_note = (
            "legacy cut_decision_packet next_step wording normalized into separate limitation-lift slices"
        )
    result = {
        "state": "ready",
        "ready_for_next_acceptance_slice": bool(keep_cut_ids),
        "decision_scope": packet.get("decision_scope"),
        "artifacts": artifacts,
        "summary": summary,
        "keep_cut_ids": keep_cut_ids,
        "needs_adjustment_cut_ids": summary.get("needs_adjustment_cut_ids") or [],
        "reject_cut_ids": summary.get("reject_cut_ids") or [],
        "production_candidate": packet.get("production_candidate") is True,
        "rights_status": packet.get("rights_status") or "unknown",
        "next_recommended_action": next_recommended_action,
    }
    if raw_next_recommended_action != next_recommended_action:
        result["packet_next_recommended_action"] = raw_next_recommended_action
        result["next_recommended_action_note"] = next_recommended_action_note
    return result


def _choose_next_action(status: dict[str, Any]) -> dict[str, str]:
    operator = status.get("operator_review") or {}
    if operator.get("blocked_by") == "representative_visual_proof":
        return {
            "owner": "user",
            "action": "Inspect scoped representative visual proof before global R3 review",
            "reason": (
                "representative_visual_proof_report records missing visual proof artifacts; "
                "global review_ready remains blocked until they are resolved or explicitly waived"
            ),
        }
    final_cut = status.get("final_cut_decision") or {}
    if final_cut.get("state") == "ready" and final_cut.get("ready_for_next_acceptance_slice"):
        return {
            "owner": "assistant",
            "action": "Choose one narrow limitation-lift slice for kept R3 candidate cuts",
            "reason": (
                "separate representative subtitle design review, final render-path output review, "
                "editorial sequence review, and rights clearance; production_candidate remains false"
            ),
        }
    if not status["artifacts"]["rights_manifest"]["exists"]:
        return {
            "owner": "assistant",
            "action": "Run init-episode or create rights_manifest.json",
            "reason": "rights_manifest is the first episode metadata artifact",
        }
    if status["rights"]["state"] == "blocked":
        return {
            "owner": "both",
            "action": "Fix rights_manifest schema issues",
            "reason": "downstream lanes need readable rights data",
        }
    if not status["artifacts"]["material_ledger"]["exists"]:
        return {
            "owner": "assistant",
            "action": "Register thumbnail material with sidecar",
            "reason": "thumbnail image slots need a ledger material id",
        }
    if status["materials"]["state"] == "missing":
        return {
            "owner": "assistant",
            "action": "Register thumbnail material with sidecar",
            "reason": "material_ledger exists but has no registered materials yet",
        }
    if status["materials"]["state"] == "blocked":
        return {
            "owner": "both",
            "action": "Fix material ledger / sidecar issues",
            "reason": "thumbnail slots need resolvable material files and sidecars",
        }
    if not status["artifacts"]["edit_pack"]["exists"]:
        return {
            "owner": "assistant",
            "action": "Create edit_pack.json",
            "reason": "Editing lane now has a schema for cut candidates and subtitle drafts",
        }
    if status["editing"]["state"] == "blocked":
        return {
            "owner": "both",
            "action": "Fix edit_pack schema issues",
            "reason": "cut candidates and subtitle drafts must validate before later detection/export work",
        }
    transcript = (status["editing"] or {}).get("transcript") or {}
    context_checks = (status["editing"] or {}).get("context_checks") or {}
    if (
        transcript.get("state") == "ready"
        and status["editing"].get("cut_candidates_count", 0) > 0
        and context_checks.get("not_checked_count", 0) > 0
    ):
        return {
            "owner": "assistant",
            "action": "Run check-cut-context for transcript-based cut review",
            "reason": "cut boundaries should be checked against adjacent transcript context before downstream export",
        }
    if context_checks.get("failed_count", 0) > 0:
        return {
            "owner": "both",
            "action": "Fix or replace failed cut candidates",
            "reason": "ED-03 found cut boundaries or source segment links that fail context review",
        }
    if context_checks.get("needs_review_count", 0) > 0:
        return {
            "owner": "user",
            "action": "Review ED-03 context notes and choose final cuts",
            "reason": "nearby transcript segments may contain setup or continuation context",
        }
    if status["thumbnail"].get("entry_id"):
        stage = next(s for s in status["pipeline"]["stages"] if s["id"] == "publish_draft")
        return {
            "owner": "assistant",
            "action": "validate-publish-draft" if stage["state"] == "ready" else "build-publish-draft",
            "reason": "the current preview entry supplies the thumbnail",
        }
    if not status["artifacts"]["thumbnail_patch_input"]["exists"]:
        return {
            "owner": "assistant",
            "action": "Create thumbnail_patch_input.json",
            "reason": "patch-thumbnail needs explicit slot values and output target",
        }
    if status["thumbnail"]["state"] == "blocked":
        return {
            "owner": "both",
            "action": "Fix thumbnail input or patch result errors",
            "reason": "readback / slot patch must be clean before YMM4 review",
        }
    if not status["artifacts"]["thumbnail_patch_result"]["exists"]:
        return {
            "owner": "assistant",
            "action": "Run patch-thumbnail after YMM4 base template is ready",
            "reason": "thumbnail patch has not been executed for this episode",
        }
    return {
        "owner": "user",
        "action": "Open patched .ymmp in YMM4 and perform final visual acceptance",
        "reason": "composition and final thumbnail judgement happen in the creative tool",
    }


def _context_check_counts(candidates: list[Any]) -> dict[str, int]:
    counts = {
        "not_checked_count": 0,
        "passed_count": 0,
        "needs_review_count": 0,
        "failed_count": 0,
    }
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        context = candidate.get("context_check") or {}
        status = context.get("status")
        if status == "passed":
            counts["passed_count"] += 1
        elif status == "needs_review":
            counts["needs_review_count"] += 1
        elif status == "failed":
            counts["failed_count"] += 1
        else:
            counts["not_checked_count"] += 1
    return counts
