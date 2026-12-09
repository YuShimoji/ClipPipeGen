"""EWS-06: run the actual source fetch for a ready episode workspace.

EWS-04 `plan-source-fetch-prep` writes `source_fetch_prep_plan.json` but never
fetches. This module reads that plan plus the recorded source identity
decision, and when both say the source is OK it runs the existing INT-02
fetch CLIs (video / audio / subtitle track) for the plan's `source_url`.
Each fetch keeps its own `materials/<id>/fetch_receipt.json`; this module
writes one aggregate receipt at the path EWS-04 planned
(`materials/source/source_fetch_receipt.json`) and appends one attempt per run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src.integrations.asset_fetch.yt_dlp_subtitles import scrubbed_url
from src.pipeline.episode_workspace import (
    SOURCE_DECISION_RECORD_FILENAME,
    SOURCE_FETCH_PREP_PLAN_FILENAME,
    EpisodeWorkspaceError,
    source_fetch_prep_state,
    validate_identity_decision,
)

SCHEMA_ID = "clippipegen.source_fetch_run_receipt.v0"
AGGREGATE_RECEIPT = Path("materials") / "source" / "source_fetch_receipt.json"
READY_STATE = "ready_for_future_private_fetch_plan"
KINDS = ("video", "audio", "subtitles")
DEFAULT_MATERIAL_IDS = {"video": "src_video", "audio": "src_audio", "subtitles": "src_subs"}
SUBCOMMANDS = {
    "video": "fetch-source-video",
    "audio": "fetch-source-audio",
    "subtitles": "fetch-source-subtitles",
}

CliRunner = Callable[[str, list[str]], int]


@dataclass
class FetchOptions:
    kinds: tuple[str, ...] = KINDS
    material_ids: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MATERIAL_IDS))
    language: str = "ja"
    prefer: str = "manual"
    yt_dlp_path: str | None = None
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None
    registered_by: str | None = None
    force: bool = False


def check_readiness(workspace: Path) -> dict[str, Any]:
    """Re-read the prep plan and decision record; never trusts the plan alone."""

    issues: list[str] = []
    workspace = workspace.resolve()
    plan_path = workspace / SOURCE_FETCH_PREP_PLAN_FILENAME
    plan: dict[str, Any] = {}
    if not plan_path.is_file():
        issues.append(
            f"{SOURCE_FETCH_PREP_PLAN_FILENAME} not found in workspace; run plan-source-fetch-prep first"
        )
    else:
        plan = _load(plan_path)
    episode_id = str(plan.get("episode_id") or workspace.name)
    if plan and workspace.name != episode_id:
        issues.append(
            f"workspace directory name {workspace.name!r} must equal episode_id {episode_id!r} "
            "(fetch CLIs write to <root>/<episode_id>/)"
        )
    if plan and plan.get("prep_state") != READY_STATE:
        issues.append(
            f"prep plan state is {plan.get('prep_state')!r} ({plan.get('blocked_reason')}); "
            "record an ok source identity decision and re-run plan-source-fetch-prep"
        )

    decision_path = workspace / SOURCE_DECISION_RECORD_FILENAME
    decision: dict[str, Any] | None = _load(decision_path) if decision_path.is_file() else None
    decision_state = "missing"
    if decision is not None:
        try:
            identity = validate_identity_decision(decision)
        except EpisodeWorkspaceError as exc:
            identity = ""
            issues.append(str(exc))
        state, reason = source_fetch_prep_state(
            identity_decision=identity,
            allows_fetch_prep=bool(decision.get("allows_fetch_prep")),
            decision_present=True,
        )
        decision_state = identity or "invalid"
        if state != READY_STATE:
            issues.append(f"source identity decision does not allow fetch now ({reason})")
    elif plan:
        issues.append("source identity decision record missing; the prep plan alone does not authorize fetch")

    source_url = str(plan.get("source_url") or "")
    if plan and not source_url.startswith(("http://", "https://")):
        issues.append("prep plan has no http(s) source_url")

    rights_path = workspace / "rights_manifest.json"
    if not rights_path.is_file():
        issues.append(
            "rights_manifest.json missing (fetch CLIs record a rights snapshot); "
            f"create the pending skeleton with: init-episode --episode-id {episode_id} "
            f"--root {_display(workspace.parent)}  (or pass --init-rights-skeleton)"
        )
    return {
        "ok": not issues,
        "issues": issues,
        "episode_id": episode_id,
        "workspace": workspace,
        "root": workspace.parent,
        "source_url": source_url,
        "prep_plan_path": plan_path,
        "decision_path": decision_path,
        "decision_snapshot": {
            "identity_decision": decision_state,
            "reviewer": (decision or {}).get("reviewer"),
            "reviewed_at": (decision or {}).get("reviewed_at"),
            "allows_fetch_prep": bool((decision or {}).get("allows_fetch_prep")),
        },
        "rights_manifest_present": rights_path.is_file(),
    }


def build_cli_argv(kind: str, readiness: dict[str, Any], options: FetchOptions, *, dry_run: bool) -> list[str]:
    argv = [
        "--episode-id",
        readiness["episode_id"],
        "--root",
        _display(readiness["root"]),
        "--material-id",
        options.material_ids[kind],
        "--source-url",
        readiness["source_url"],
    ]
    if kind == "video":
        argv += ["--mode", "yt-dlp-video"]
        if options.ffprobe_path:
            argv += ["--ffprobe-path", options.ffprobe_path]
    elif kind == "audio":
        argv += ["--mode", "yt-dlp-audio"]
        if options.ffmpeg_path:
            argv += ["--ffmpeg-path", options.ffmpeg_path]
    elif kind == "subtitles":
        argv += ["--lang", options.language, "--prefer", options.prefer]
    else:
        raise ValueError(f"unknown fetch kind: {kind}")
    if options.yt_dlp_path:
        argv += ["--yt-dlp-path", options.yt_dlp_path]
    if options.registered_by:
        argv += ["--registered-by", options.registered_by]
    if options.force:
        argv.append("--force")
    if dry_run:
        argv.append("--dry-run")
    return argv


def run_source_fetch(
    *,
    workspace: Path,
    options: FetchOptions,
    cli_runner: CliRunner,
    dry_run: bool = False,
    now: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    readiness = check_readiness(workspace)
    if not readiness["ok"]:
        raise EpisodeWorkspaceError("; ".join(readiness["issues"]))
    clock = now or (lambda: datetime.now(timezone.utc))
    workspace = readiness["workspace"]
    ledger_ids = _ledger_ids(workspace / "material_ledger.json")
    started_at = clock().isoformat()
    steps: list[dict[str, Any]] = []
    for kind in options.kinds:
        material_id = options.material_ids[kind]
        step: dict[str, Any] = {
            "kind": kind,
            "subcommand": SUBCOMMANDS[kind],
            "material_id": material_id,
            "material_receipt": _display(workspace / "materials" / material_id / "fetch_receipt.json"),
        }
        if material_id in ledger_ids and not options.force:
            step.update(status="already_present", exit_code=None)
            steps.append(step)
            continue
        argv = build_cli_argv(kind, readiness, options, dry_run=dry_run)
        code = cli_runner(SUBCOMMANDS[kind], argv)
        step["exit_code"] = code
        if code != 0:
            step["status"] = "failed"
        elif dry_run:
            step["status"] = "dry_run_ok"
        else:
            step["status"] = "fetched"
            step.update(_material_readback(workspace / "materials" / material_id / "fetch_receipt.json"))
        steps.append(step)

    statuses = {step["status"] for step in steps}
    if "failed" in statuses:
        outcome = "partial" if statuses - {"failed"} else "failed"
    else:
        outcome = "dry_run_ok" if dry_run else "complete"
    attempt = {
        "started_at": started_at,
        "finished_at": clock().isoformat(),
        "dry_run": dry_run,
        "outcome": outcome,
        "steps": steps,
    }
    receipt_path = workspace / AGGREGATE_RECEIPT
    receipt = _load(receipt_path) if receipt_path.is_file() else None
    if receipt is None or receipt.get("schema_id") != SCHEMA_ID:
        receipt = {
            "schema_id": SCHEMA_ID,
            "episode_id": readiness["episode_id"],
            "source_url": scrubbed_url(readiness["source_url"]),
            "prep_plan_path": _display(readiness["prep_plan_path"]),
            "decision_record_path": _display(readiness["decision_path"]),
            "attempts": [],
        }
    receipt["decision_snapshot"] = readiness["decision_snapshot"]
    receipt["fetch_authorized_by"] = "source_identity_decision_ok"
    receipt["rights_approved"] = False
    receipt["public_ready"] = False
    receipt["latest_outcome"] = outcome
    if not dry_run:
        receipt["attempts"].append(attempt)
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_bytes(
            (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )
    return {
        "receipt_path": _display(receipt_path),
        "receipt_written": not dry_run,
        "outcome": outcome,
        "steps": steps,
        "decision_snapshot": readiness["decision_snapshot"],
    }


def _material_readback(receipt_path: Path) -> dict[str, Any]:
    if not receipt_path.is_file():
        return {"material_receipt_present": False}
    data = _load(receipt_path)
    readback: dict[str, Any] = {
        "material_receipt_present": True,
        "output_path": data.get("output_path"),
        "sha256": data.get("sha256"),
        "byte_size": data.get("byte_size"),
    }
    if isinstance(data.get("warnings"), list):
        readback["warnings"] = data["warnings"]
    return readback


def _ledger_ids(ledger_path: Path) -> set[str]:
    if not ledger_path.is_file():
        return set()
    data = _load(ledger_path)
    materials = data.get("materials") if isinstance(data.get("materials"), list) else []
    return {str(m.get("id")) for m in materials if isinstance(m, dict)}


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EpisodeWorkspaceError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise EpisodeWorkspaceError(f"JSON root must be an object: {path}")
    return data


def _display(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()
