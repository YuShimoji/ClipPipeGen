"""Adopted media, use, output and review-target identity for one episode.

``episode_selection.json`` in the episode directory holds an append-only list
of *selection versions* (which source video / source audio the editor adopted,
and the stable use ids that consume them) plus a pointer to the current one,
and the *outputs* rendered from a pinned version. Nothing here picks media by
ledger order or outputs by modification time:

- Registering more material changes nothing; only ``adopt_media`` does.
- An output is bound to the input fingerprint (adopted media SHA-256, uses,
  edit_pack SHA-256) that was pinned when its render started. It is the
  *current* output only while that fingerprint equals the live one and the
  file still hashes to the recorded SHA-256. Everything else is history.
- Returning to an old version branches a new version from it
  (``reselect_version``); the old version and its outputs are never edited.
- A render that is cancelled or fails leaves its directory quarantined under
  ``renders/_interrupted/`` and never becomes current.

Readback only towards rights / production / publishing: nothing here approves
anything, and rights / sidecar values are never read as gates.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import use_timeline

SCHEMA_VERSION = "clippipegen.episode_selection.v1"
FILENAME = "episode_selection.json"
SELF_SHA_FIELD = "selection_self_sha256"
ROLES = (("video", "source_video"), ("audio", "source_audio"))
IN_PROGRESS_MARKER = ".render_in_progress.json"
INTERRUPTED_DIR = "_interrupted"
DEFAULT_USE_ID = "use_001"


class SelectionError(ValueError):
    """Raised when a selection operation cannot be applied. ``code`` names why."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# ---------- reading ----------


def load_selection(ep_dir: Path) -> dict[str, Any] | None:
    """Return the selection document, ``None`` when absent. Raises on a broken file."""
    path = ep_dir / FILENAME
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SelectionError("unreadable", f"{FILENAME} is not readable JSON: {exc}") from None
    if not isinstance(doc, dict) or doc.get("schema_version") != SCHEMA_VERSION:
        raise SelectionError("schema", f"{FILENAME} schema_version mismatch")
    if doc.get(SELF_SHA_FIELD) != _self_sha(doc):
        raise SelectionError("tampered", f"{FILENAME} content does not match its {SELF_SHA_FIELD}")
    return doc


def current_version(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if not doc:
        return None
    wanted = doc.get("current_version")
    return next((v for v in doc.get("versions") or [] if v.get("version_id") == wanted), None)


def input_fingerprint(version: dict[str, Any], edit_pack_sha256: str | None) -> str:
    """Fingerprint of what a render of ``version`` consumes."""
    body = {
        "media": {role: (version.get("media") or {}).get(role, {}).get("sha256") for role, _ in ROLES},
        "uses": [
            {"use_id": u.get("use_id"), "source_range": u.get("source_range")} for u in version.get("uses") or []
        ],
        "edit_pack_sha256": edit_pack_sha256,
    }
    if version.get("subtitle_offset_seconds"):
        body["subtitle_offset_seconds"] = version["subtitle_offset_seconds"]
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def live_fingerprint(ep_dir: Path, version: dict[str, Any] | None) -> str | None:
    if version is None:
        return None
    return input_fingerprint(version, _sha_or_none(ep_dir / "edit_pack.json"))


# ---------- adopting ----------


def adopt_media(
    *,
    episode_dir: str | Path,
    base_dir: str | Path,
    video_material_id: str,
    audio_material_id: str,
    adopted_by: str,
    align_retake: Callable[[Path, dict, dict], dict] | None = None,
    reason: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Adopt one source video + source audio as a new current selection version.

    Returns the diff against the current version and its impact (which output
    leaves "current", which decisions / drafts no longer point at the current
    output, which uses must be re-checked) before anything is written.
    """
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    if not adopted_by.strip():
        raise SelectionError("missing_actor", "adopted_by is required")
    ledger = _ledger_index(ep_dir)
    media = {
        "video": _verified_media(ledger, video_material_id, "source_video", base),
        "audio": _verified_media(ledger, audio_material_id, "source_audio", base),
    }
    doc = load_selection(ep_dir) or _new_doc(ep_dir)
    parent = current_version(doc)
    if parent and all(parent["media"][r]["sha256"] == media[r]["sha256"] and parent["media"][r]["material_id"] == media[r]["material_id"] for r, _ in ROLES):
        raise SelectionError("no_change", f"{parent['version_id']} already adopts these media")
    version = _make_version(doc, parent, media, adopted_by, reason, origin="adopt")
    if align_retake:
        if not parent or any(not u.get("source_range") or u.get("recheck")
                             for u in parent["uses"] + parent.get("excluded", [])):
            raise SelectionError("range_unknown", "set and verify the original ranges before aligning")
        for item in parent["media"].values():
            if _verify_file(_resolve(item["path"], base), item, deep=True)["state"] != "verified":
                raise SelectionError("media_changed", "original media missing or changed")
        alignment = align_retake(base, parent["media"], media)
        shift = alignment["shift_seconds"]
        for item in version["uses"] + version["excluded"]:
            start, end = [round(t + shift, 6) for t in item["source_range"]]
            if not 0 <= start < end <= alignment["duration"]:
                raise SelectionError("insufficient_range", "retake does not cover all uses and gaps")
            item["source_range"] = [start, end]
            item.pop("recheck", None)
        version["alignment"] = alignment
        version["subtitle_offset_seconds"] = round(parent.get("subtitle_offset_seconds", 0) + shift, 6)
        if load_selection(ep_dir) != doc:
            raise SelectionError("stale_plan", "selection changed during alignment")
    return _apply(ep_dir, base, doc, version, dry_run)


def reselect_version(
    *,
    episode_dir: str | Path,
    base_dir: str | Path,
    version_id: str,
    selected_by: str,
    reason: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Branch a new current version from an older one (the old one stays as is)."""
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    if not selected_by.strip():
        raise SelectionError("missing_actor", "selected_by is required")
    doc = load_selection(ep_dir)
    if doc is None:
        raise SelectionError("no_selection", f"no {FILENAME} in this episode")
    source = next((v for v in doc["versions"] if v["version_id"] == version_id), None)
    if source is None:
        raise SelectionError("unknown_version", f"unknown selection version: {version_id}")
    if version_id == doc.get("current_version"):
        raise SelectionError("no_change", f"{version_id} is already current")
    for role, _ in ROLES:
        item = source["media"][role]
        check = _verify_file(_resolve(item["path"], base), item)
        if check["state"] != "verified":
            raise SelectionError("media_changed", f"{role} {item['material_id']} of {version_id} is {check['state']}: re-fetch or adopt again")
    media = {role: dict(source["media"][role]) for role, _ in ROLES}
    version = _make_version(doc, current_version(doc), media, selected_by, reason, origin="reselect", branched_from=source)
    return _apply(ep_dir, base, doc, version, dry_run)


def _make_version(
    doc: dict[str, Any],
    parent: dict[str, Any] | None,
    media: dict[str, Any],
    actor: str,
    reason: str,
    *,
    origin: str,
    branched_from: dict[str, Any] | None = None,
) -> dict[str, Any]:
    template = branched_from or parent
    changed = [r for r, _ in ROLES if not parent or parent["media"][r]["sha256"] != media[r]["sha256"]]
    uses = []
    for use in (template or {}).get("uses") or [{"use_id": DEFAULT_USE_ID, "source_range": None}]:
        item = {"use_id": use["use_id"], "roles": ["video", "audio"], "source_range": use.get("source_range")}
        if "split_from" in use:
            item["split_from"] = use["split_from"]
        # A use with an explicit range must be re-checked when its media changed;
        # the whole-range use resolves to the new media by definition.
        if branched_from is None and changed and item["source_range"] is not None:
            item["recheck"] = "media_changed"
        uses.append(item)
    excluded = [dict(g) for g in (template or {}).get("excluded") or []]
    if branched_from is None and changed:
        for gap in excluded:
            gap["recheck"] = "media_changed"
    return {
        "version_id": f"sel_{len(doc['versions']) + 1:04d}",
        "parent": parent["version_id"] if parent else None,
        "branched_from": branched_from["version_id"] if branched_from else None,
        "origin": origin,
        **(_timing(template) if branched_from or not changed else {}),
        "created_at": _now(),
        "created_by": actor.strip(),
        "reason": reason,
        "media": media,
        "changed_roles": changed,
        "uses": uses,
        "excluded": excluded,
    }


def revise_uses(
    *,
    episode_dir: str | Path,
    base_dir: str | Path,
    edit: dict[str, Any],
    edited_by: str,
    probe_duration: Callable[[Path], float | None] | None = None,
    reason: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Apply one interval edit (set range / cut gap / restore gap / apply plan) as a new current version.

    The adopted media stay the same; only the uses change, so the input
    fingerprint changes and the old output leaves "current" (it stays in
    history and can be reopened by reselecting its version).
    """
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    if not edited_by.strip():
        raise SelectionError("missing_actor", "edited_by is required")
    doc = load_selection(ep_dir)
    parent = current_version(doc)
    if parent is None:
        raise SelectionError("no_selection", "adopt a source video and audio before editing uses")
    if edit.get("op") == "apply_plan":
        plan = edit.get("plan")
        if not isinstance(plan, dict) or plan.get("schema_version") != "clippipegen.edit_plan.v1":
            raise SelectionError("schema", "expected clippipegen.edit_plan.v1")
        if plan.get("base_version_id") != parent["version_id"]:
            raise SelectionError("stale_plan", "plan base_version_id is not current")
        expected = {role: parent["media"][role]["sha256"] for role, _ in ROLES}
        if plan.get("media_sha256") != expected:
            raise SelectionError("media_changed", "plan media_sha256 must match the selected video and audio")
        lengths = []
        for role, _ in ROLES:
            item = parent["media"][role]
            path = _resolve(item["path"], base)
            if _verify_file(path, item, deep=True)["state"] != "verified":
                raise SelectionError("media_changed", f"selected {role} is missing or modified")
            try:
                length = probe_duration(path) if probe_duration else None
            except OSError as exc:
                raise SelectionError("range_unknown", str(exc)) from None
            if length is None or not math.isfinite(length) or length <= 0:
                raise SelectionError("range_unknown", f"cannot determine {role} duration")
            lengths.append(length)
        # Hashing long sources can take time. Never overwrite an intervening selection.
        if load_selection(ep_dir) != doc:
            raise SelectionError("stale_plan", "selection changed while verifying the plan")
        edit = {**edit, "duration": min(lengths)}
    work = dict(parent)
    work["issued_use_ids"] = sorted({u["use_id"] for v in doc["versions"] for u in v.get("uses") or []})
    work["issued_gap_ids"] = sorted({g["gap_id"] for v in doc["versions"] for g in v.get("excluded") or []})
    try:
        uses, excluded, change = use_timeline.apply_edit(work, {**edit, "reason": reason})
    except use_timeline.TimelineError as exc:
        raise SelectionError(exc.code, str(exc)) from None
    version = {
        "version_id": f"sel_{len(doc['versions']) + 1:04d}",
        "parent": parent["version_id"],
        "branched_from": None,
        "origin": "edit",
        **_timing(parent),
        "created_at": _now(),
        "created_by": edited_by.strip(),
        "reason": reason,
        "media": {role: dict(parent["media"][role]) for role, _ in ROLES},
        "changed_roles": [],
        "uses": uses,
        "excluded": excluded,
        "edit": change,
    }
    result = _apply(ep_dir, base, doc, version, dry_run)
    result["timeline"] = use_timeline.build_timeline(uses)
    return result


def _timing(version: dict[str, Any]) -> dict[str, Any]:
    return {key: version[key] for key in ("alignment", "subtitle_offset_seconds") if key in version}


def selection_subtitles(version, timeline, subs):
    """Keep edit_pack on its original clock across edits and reselections."""
    offset = version.get("subtitle_offset_seconds", 0)
    if offset:
        subs = [{**sub, **{key: round(float(sub[key]) + offset, 6)
                          for key in ("start_seconds", "end_seconds")}} for sub in subs]
    return use_timeline.map_subtitles(timeline, subs, version.get("excluded") or [])


def build_use_timeline_status(ep_dir: Path, base: Path) -> dict[str, Any]:
    """Current uses → output timeline, with edit_pack subtitles mapped onto every use they touch."""
    doc = load_selection(ep_dir)
    version = current_version(doc)
    if version is None:
        return {"state": "unreconciled", "reason": "no adopted media yet"}
    out: dict[str, Any] = {
        "state": "ok",
        "current_version_id": version["version_id"],
        "uses": version.get("uses") or [],
        "excluded": version.get("excluded") or [],
    }
    try:
        timeline = use_timeline.build_timeline(version.get("uses") or [])
    except use_timeline.TimelineError as exc:
        out.update(state="range_unknown" if exc.code == "range_unknown" else "invalid", reason=str(exc))
        return out
    out["timeline"] = timeline
    edit_pack = _load_json(ep_dir / "edit_pack.json")
    subs = [s for s in edit_pack.get("subtitles") or [] if isinstance(s, dict) and "start_seconds" in s and "end_seconds" in s]
    out["subtitles"] = selection_subtitles(version, timeline, subs)
    return out


def summarize_use_timeline(ep_dir: Path, base: Path) -> dict[str, Any]:
    """Compact readback of use-timeline-status for the GUI: output ranges, cut gaps, subtitle states.

    The full per-subtitle mapping stays in ``use-timeline-status``; this keeps status-episode small.
    """
    try:
        full = build_use_timeline_status(ep_dir, base)
    except (OSError, ValueError) as exc:  # SelectionError is a ValueError
        return {"state": "blocked", "reason": str(exc)}
    summary: dict[str, Any] = {
        "state": full["state"],
        "reason": full.get("reason", ""),
        "current_version_id": full.get("current_version_id"),
        "excluded": [
            {"gap_id": g.get("gap_id"), "source_range": g.get("source_range"), "between": g.get("between"), "reason": g.get("reason", "")}
            for g in full.get("excluded") or []
        ],
    }
    timeline = full.get("timeline")
    if timeline:
        summary["uses"] = timeline.get("uses") or []
        summary["output_duration"] = timeline.get("output_duration")
    subtitles = full.get("subtitles")
    if subtitles:
        texts = {s.get("id"): s.get("text", "") for s in
                 _load_json(ep_dir / "edit_pack.json").get("subtitles") or [] if isinstance(s, dict)}
        gaps = {g["gap_id"]: g for g in summary["excluded"]}
        for cue in subtitles["cues"]:
            for gap_id in cue["gaps"]:
                gaps[gap_id].setdefault("cues", []).append({
                    "id": cue["subtitle_id"], "text": texts.get(cue["subtitle_id"], ""),
                    "state": cue["state"],
                })
        checks = subtitles.get("checks") or {}
        summary["subtitles"] = {
            "state_counts": checks.get("state_counts") or {},
            "output_overlap_count": checks.get("output_overlap_count", 0),
            "zero_length_count": checks.get("zero_length_count", 0),
            "boundary_listen": subtitles.get("boundary_listen") or [],
            "partially_excluded": [
                {"subtitle_id": c.get("subtitle_id"), "source_range": c.get("source_range"), "gaps": c.get("gaps")}
                for c in subtitles.get("cues") or []
                if c.get("state") == "partially_excluded"
            ],
        }
    return summary


def _apply(ep_dir: Path, base: Path, doc: dict[str, Any], version: dict[str, Any], dry_run: bool) -> dict[str, Any]:
    before = build_selection_status(ep_dir, base)
    after_doc = json.loads(json.dumps(doc))
    after_doc["versions"].append(version)
    after_doc["current_version"] = version["version_id"]
    after_doc["updated_at"] = version["created_at"]
    impact = _impact(ep_dir, base, before, after_doc)
    if not dry_run:
        _write_doc(ep_dir, after_doc)
    return {"written": not dry_run, "version": version, "previous_version": before.get("current_version_id"), "impact": impact}


def _impact(ep_dir: Path, base: Path, before: dict[str, Any], after_doc: dict[str, Any]) -> dict[str, Any]:
    new_fp = live_fingerprint(ep_dir, current_version(after_doc))
    old_out = before.get("current_output")
    reopened = _current_output(ep_dir, base, after_doc, new_fp)
    leaving = old_out if old_out and old_out["input_fingerprint"] != new_fp else None
    return {
        "current_output_leaves": leaving and {"output_id": leaving["output_id"], "path": leaving["path"]},
        "current_output_after": reopened and {"output_id": reopened["output_id"], "path": reopened["path"]},
        "decisions_no_longer_current": [d["path"] for d in before.get("decisions_on_current_output") or []] if leaving else [],
        "publish_draft_leaves": bool(leaving and (before.get("publish_draft") or {}).get("media_is_current_output")),
        "uses_to_recheck": [u["use_id"] for u in current_version(after_doc)["uses"] if u.get("recheck")],
    }


# ---------- rendering ----------


def render_selected_output(
    *,
    episode_dir: str | Path,
    base_dir: str | Path,
    output_id: str,
    render_fn: Callable[[dict[str, Any], str], int],
) -> dict[str, Any]:
    """Pin the current version, render, then bind the output to the pinned input.

    ``render_fn(pinned_version, output_id)`` performs the render into
    ``renders/<output_id>/`` and returns an exit code. A late completion after
    the current version moved on is kept as a history output.
    """
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    doc = load_selection(ep_dir)
    pinned = current_version(doc)
    if pinned is None:
        raise SelectionError("no_selection", "adopt a source video and audio before rendering")
    for role, _ in ROLES:
        check = _verify_file(_resolve(pinned["media"][role]["path"], base), pinned["media"][role])
        if check["state"] != "verified":
            raise SelectionError("media_changed", f"adopted {role} is {check['state']}; re-adopt before rendering")
    if any(o["output_id"] == output_id for o in doc.get("outputs") or []):
        raise SelectionError("output_exists", f"output id already bound: {output_id}")
    quarantined = quarantine_interrupted(ep_dir)
    pinned_fp = live_fingerprint(ep_dir, pinned)
    render_dir = ep_dir / "renders" / output_id
    if render_dir.exists():
        raise SelectionError("output_dir_exists", f"{_display(render_dir, base)} already exists; choose a new output id")
    render_dir.mkdir(parents=True)
    marker = {"output_id": output_id, "selection_version": pinned["version_id"], "input_fingerprint": pinned_fp, "started_at": _now()}
    (render_dir / IN_PROGRESS_MARKER).write_text(json.dumps(marker, indent=2), encoding="utf-8")

    code = render_fn(pinned, output_id)
    receipt = _load_json(render_dir / "render_receipt.json")
    video = render_dir / "rendered_video.mp4"
    problems = []
    if code != 0:
        problems.append(f"render exited with {code}")
    if receipt.get("status") != "succeeded":
        problems.append(f"render_receipt status={receipt.get('status')}")
    if not video.is_file():
        problems.append("rendered_video.mp4 missing")
    for role, kind in ROLES:
        got = ((receipt.get("input") or {}).get(kind) or {}).get("sha256")
        if got and got != pinned["media"][role]["sha256"]:
            problems.append(f"receipt {kind} sha256 differs from the pinned adoption")
    if problems:
        moved = _move_to_interrupted(ep_dir, render_dir, "failed")
        return {"bound": False, "state": "failed", "problems": problems, "quarantined": [_display(moved, base)], "earlier_quarantined": quarantined}

    doc = load_selection(ep_dir)  # re-read: the editor may have changed the adoption meanwhile
    output = {
        "output_id": output_id,
        "kind": "rendered_video",
        "path": _display(video, base),
        "sha256": _sha256_file(video),
        "byte_size": video.stat().st_size,
        "receipt_path": _display(render_dir / "render_receipt.json", base),
        "receipt_sha256": _sha256_file(render_dir / "render_receipt.json"),
        "selection_version": pinned["version_id"],
        "input_fingerprint": pinned_fp,
        "bound_at": _now(),
        "review_target": {"review_id": f"review_{output_id}", "title_version": None, "image_version": None},
    }
    doc.setdefault("outputs", []).append(output)
    doc["updated_at"] = output["bound_at"]
    _write_doc(ep_dir, doc)
    (render_dir / IN_PROGRESS_MARKER).unlink()
    late = doc.get("current_version") != pinned["version_id"] or live_fingerprint(ep_dir, current_version(doc)) != pinned_fp
    return {
        "bound": True,
        "state": "history_late" if late else "current",
        "output": output,
        "earlier_quarantined": quarantined,
    }


def quarantine_interrupted(ep_dir: Path) -> list[str]:
    """Move render dirs left with an in-progress marker to ``renders/_interrupted``."""
    renders = ep_dir / "renders"
    moved = []
    if renders.is_dir():
        for marker in sorted(renders.glob(f"*/{IN_PROGRESS_MARKER}")):
            if marker.parent.name.startswith("_"):
                continue
            moved.append(str(_move_to_interrupted(ep_dir, marker.parent, "interrupted")).replace("\\", "/"))
    return moved


def _move_to_interrupted(ep_dir: Path, render_dir: Path, why: str) -> Path:
    target_root = ep_dir / "renders" / INTERRUPTED_DIR
    target_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    target = target_root / f"{render_dir.name}__{why}__{stamp}"
    shutil.move(str(render_dir), str(target))
    return target


# ---------- status ----------


def _playable_timeline(base, output, version):
    """Only a verified render receipt establishes the source-to-player clock."""
    if not output.get("receipt_path") or not output.get("receipt_sha256"):
        return None
    path = _resolve(output["receipt_path"], base)
    if _sha_or_none(path) != output["receipt_sha256"]:
        return None
    receipt = _load_json(path)
    probe = receipt.get("probe") or {}
    try:
        timeline = use_timeline.build_timeline(version["uses"])
    except use_timeline.TimelineError:
        return None
    if (not probe.get("has_audio") or not probe.get("has_video")
            or (receipt.get("timeline") or {}).get("uses") != timeline["uses"]
            or not isinstance(probe.get("duration"), (int, float))):
        return None
    return timeline["uses"], min(timeline["output_duration"], probe["duration"])


def _join_reviews(ep_dir, base, doc, version, current, history, media_ok):
    gaps = version.get("excluded") or []
    if not gaps:
        return {}
    def unavailable(reason):
        return {g["gap_id"]: {"reason": reason} for g in gaps}

    if not media_ok:
        return unavailable("採用素材が変更されたか、見つかりません。")
    if not current and any(o.get("selection_version") == version["version_id"]
                           and o.get("input_fingerprint") != live_fingerprint(ep_dir, version) for o in history):
        return unavailable("字幕・編集情報が出力時から変わりました。再出力してください。")
    if not current:
        return unavailable("現行の出力がありません。字幕・編集内容と出力を確認してください。")
    after = _playable_timeline(base, current, version)
    if not after:
        return unavailable("現行出力の時間範囲または音声を確認できません。")

    # History is newest first. Recompute each candidate with today's media and subtitles.
    versions = {v["version_id"]: v for v in doc["versions"]}
    pack_hash = _sha_or_none(ep_dir / "edit_pack.json")
    candidates = []
    seen = {current["input_fingerprint"]}
    for output in history:
        prior = versions.get(output["selection_version"])
        fingerprint = output["input_fingerprint"]
        if not prior or fingerprint in seen or output["file_state"] != "verified":
            continue
        seen.add(fingerprint)
        if fingerprint != input_fingerprint({**version, "uses": prior["uses"]}, pack_hash):
            continue
        before = _playable_timeline(base, output, prior)
        if before:
            candidates.append((output, *before))

    rows, duration = after
    reviews = {}
    for gap in gaps:
        start, end = gap["source_range"]
        review = reviews[gap["gap_id"]] = {}
        join = next((a["output_end"] for a, b in zip(rows, rows[1:])
                     if a["source_end"] == start and b["source_start"] == end), None)
        if join is None or join >= duration:
            review["reason"] = "現行出力にこの切れ目がありません。"
            continue
        left, right = min(3, join), min(3, duration - join)
        for output, uses, length in candidates:
            row = next((u for u in uses if u["source_start"] <= start - left
                        and u["source_end"] >= end + right), None)
            if not row:
                continue
            offset = row["output_start"] - row["source_start"]
            if end + right + offset > length + use_timeline.EPS:
                continue
            review["before"] = {"path": output["path"], "range": [round(start - left + offset, 6), round(end + right + offset, 6)]}
            review["after"] = {"path": current["path"], "range": [round(join - left, 6), round(join + right, 6)]}
            break
        else:
            review["reason"] = ("切る前の出力に比較範囲が含まれません。" if candidates else
                                "同じ素材・字幕で検証できる切る前の出力がありません。")
    return reviews


def build_selection_status(ep_dir: Path, base: Path, *, deep: bool = False) -> dict[str, Any]:
    """Readback of adoption → use → output → review target, with history."""
    base = base.resolve()
    ledger = _ledger_index(ep_dir)
    candidates = [m for m in ledger.values() if m.get("kind") in dict(ROLES).values()]
    try:
        doc = load_selection(ep_dir)
    except SelectionError as exc:
        return {"state": "blocked", "reason": str(exc), "code": exc.code, "path": _display(ep_dir / FILENAME, base)}
    renders = _render_dirs(ep_dir, base)
    if doc is None:
        return {
            "state": "unverified" if candidates or renders["unbound"] else "missing",
            "reason": "no adoption recorded: media and outputs are not matched (未照合)",
            "path": _display(ep_dir / FILENAME, base),
            "current_version_id": None,
            "unadopted_materials": [_candidate_view(m) for m in candidates],
            "unbound_outputs": renders["unbound"],
            "interrupted": renders["interrupted"],
            "current_output": None,
            "history": {"versions": [], "outputs": []},
        }
    version = current_version(doc)
    fp = live_fingerprint(ep_dir, version)
    media_view = {}
    for role, _ in ROLES:
        item = version["media"][role]
        media_view[role] = {**item, **_verify_file(_resolve(item["path"], base), item, deep=deep)}
    media_ok = all(m["state"] == "verified" for m in media_view.values())
    current = _current_output(ep_dir, base, doc, fp) if media_ok else None
    adopted_ids = {version["media"][r]["material_id"] for r, _ in ROLES}
    outputs_view = []
    for out in reversed(doc.get("outputs") or []):
        if current and out["output_id"] == current["output_id"]:
            continue
        file_state = _verify_file(_resolve(out["path"], base), out, deep=True)["state"]
        outputs_view.append({**out, "file_state": file_state,
                             "why_not_current": _why_not_current(file_state, out, fp, media_ok)})
    decisions = _decisions_on(ep_dir, base, current)
    draft = _publish_draft_link(ep_dir, current)
    if not media_ok:
        state, reason = "blocked", "adopted media changed or missing: re-fetch or adopt again"
    elif current:
        state, reason = "ready", "current output matches the adopted media and edit"
    else:
        state, reason = "manual_needed", "no output rendered from the current adoption yet"
    return {
        "state": state,
        "reason": reason,
        "path": _display(ep_dir / FILENAME, base),
        "current_version_id": version["version_id"],
        "current_version": {**version, "media": media_view},
        "join_reviews": _join_reviews(ep_dir, base, doc, version, current, outputs_view, media_ok),
        "input_fingerprint": fp,
        "current_output": current,
        "current_review_target": current and {**current["review_target"], "output_id": current["output_id"]},
        "decisions_on_current_output": decisions,
        "publish_draft": draft,
        "unadopted_materials": [_candidate_view(m) for m in candidates if m.get("id") not in adopted_ids],
        "unbound_outputs": renders["unbound"],
        "interrupted": renders["interrupted"],
        "history": {
            "versions": [_version_summary(v) for v in reversed(doc["versions"]) if v["version_id"] != version["version_id"]],
            "outputs": outputs_view,
        },
    }


def _current_output(ep_dir: Path, base: Path, doc: dict[str, Any], fp: str | None) -> dict[str, Any] | None:
    for out in reversed(doc.get("outputs") or []):
        if out.get("input_fingerprint") != fp:
            continue
        check = _verify_file(_resolve(out["path"], base), out, deep=True)
        if check["state"] == "verified":
            return {**out, "file_state": "verified"}
    return None


def _why_not_current(file_state: str, out: dict[str, Any], fp: str | None, media_ok: bool) -> str:
    if file_state != "verified":
        return f"file {file_state}"
    if not media_ok:
        return "adopted media not verified"
    if out.get("input_fingerprint") != fp:
        return f"rendered from {out.get('selection_version')} input; the current adoption or edit differs"
    return "a newer output of the same input is current"


def _decisions_on(ep_dir: Path, base: Path, current: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Decision receipts whose subjects include the current output's exact bytes."""
    folder = ep_dir / "review" / "decisions"
    if current is None or not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.json")):
        receipt = _load_json(path)
        subjects = receipt.get("subjects") or []
        if any(isinstance(s, dict) and s.get("sha256") == current["sha256"] for s in subjects):
            out.append({"path": _display(path, base), "kind": receipt.get("kind")})
    return out


def output_sha_set(doc: dict[str, Any] | None) -> set[str]:
    return {o.get("sha256") for o in (doc or {}).get("outputs") or [] if o.get("sha256")}


def _publish_draft_link(ep_dir: Path, current: dict[str, Any] | None) -> dict[str, Any]:
    draft = _load_json(ep_dir / "publish_draft.json")
    if not draft:
        return {"exists": False}
    media_sha = (draft.get("media") or {}).get("sha256")
    return {
        "exists": True,
        "media_sha256": media_sha,
        "media_is_current_output": bool(current and media_sha == current["sha256"]),
    }


def _render_dirs(ep_dir: Path, base: Path) -> dict[str, list[str]]:
    renders = ep_dir / "renders"
    bound: dict[str, dict[str, Any]] = {}
    try:
        doc = load_selection(ep_dir)
        bound = {o["path"]: o for o in (doc or {}).get("outputs") or []}
    except SelectionError:
        pass
    unbound, interrupted = [], []
    if renders.is_dir():
        for child in sorted(renders.iterdir()):
            if not child.is_dir():
                continue
            if child.name == INTERRUPTED_DIR:
                interrupted.extend(_display(p, base) for p in sorted(child.iterdir()) if p.is_dir())
                continue
            if (child / IN_PROGRESS_MARKER).is_file():
                interrupted.append(_display(child, base))
                continue
            videos = sorted(child.glob("*.mp4"))
            known = [(v, bound[_display(v, base)]) for v in videos if _display(v, base) in bound]
            for mp4 in videos:
                if _display(mp4, base) not in bound and not any(_same_video(mp4, v, out) for v, out in known):
                    unbound.append(_display(mp4, base))
    return {"unbound": unbound, "interrupted": interrupted}


def _same_video(path: Path, bound: Path, output: dict[str, Any]) -> bool:
    """A second name for a bound output: the finish render leaves final_video.mp4 next to rendered_video.mp4.

    It is a hard link when made here; after a sync it is a copy, so the recorded hash decides.
    """
    if os.path.samefile(path, bound):
        return True
    return path.stat().st_size == output.get("byte_size") and _sha256_file(path) == output.get("sha256")


def _version_summary(v: dict[str, Any]) -> dict[str, Any]:
    return {
        "version_id": v["version_id"],
        "parent": v.get("parent"),
        "branched_from": v.get("branched_from"),
        "origin": v.get("origin"),
        "created_at": v.get("created_at"),
        "created_by": v.get("created_by"),
        "reason": v.get("reason"),
        "media": {r: {"material_id": v["media"][r]["material_id"], "sha256": v["media"][r]["sha256"]} for r, _ in ROLES},
        "uses": [{"use_id": u.get("use_id"), "source_range": u.get("source_range")} for u in v.get("uses") or []],
        "excluded": [{"gap_id": g.get("gap_id"), "source_range": g.get("source_range")} for g in v.get("excluded") or []],
        "edit": v.get("edit"),
        **_timing(v),
    }


def _candidate_view(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "material_id": entry.get("id"),
        "kind": entry.get("kind"),
        "path": str(entry.get("file_path") or "").replace("\\", "/"),
        "registered_at": entry.get("registered_at"),
    }


# ---------- internals ----------


def _new_doc(ep_dir: Path) -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "episode_id": ep_dir.name, "current_version": None, "versions": [], "outputs": []}


def _ledger_index(ep_dir: Path) -> dict[str, dict[str, Any]]:
    ledger = _load_json(ep_dir / "material_ledger.json")
    return {m["id"]: m for m in ledger.get("materials") or [] if isinstance(m, dict) and m.get("id")}


def _verified_media(ledger: dict[str, dict[str, Any]], material_id: str, kind: str, base: Path) -> dict[str, Any]:
    entry = ledger.get(material_id)
    if entry is None:
        raise SelectionError("unknown_material", f"material not in ledger: {material_id}")
    if entry.get("kind") != kind:
        raise SelectionError("wrong_kind", f"{material_id} is {entry.get('kind')}, expected {kind}")
    path = _resolve(str(entry.get("file_path") or ""), base)
    if not path.is_file():
        raise SelectionError("missing_file", f"{material_id} file not found: {entry.get('file_path')}")
    actual = _sha256_file(path)
    if entry.get("hash_sha256") and entry["hash_sha256"] != actual:
        raise SelectionError("ledger_mismatch", f"{material_id} no longer matches its ledger SHA-256; re-fetch it")
    stat = path.stat()
    return {
        "material_id": material_id,
        "kind": kind,
        "path": _display(path, base),
        "sha256": actual,
        "byte_size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def _verify_file(path: Path, recorded: dict[str, Any], *, deep: bool = False) -> dict[str, Any]:
    """``verified`` / ``missing`` / ``modified``. Size+mtime shortcut unless ``deep``."""
    if not path.is_file():
        return {"state": "missing"}
    stat = path.stat()
    if stat.st_size != recorded.get("byte_size"):
        return {"state": "modified"}
    if not deep and recorded.get("mtime_ns") == stat.st_mtime_ns:
        return {"state": "verified", "checked": "size_mtime"}
    return {"state": "verified" if _sha256_file(path) == recorded.get("sha256") else "modified", "checked": "sha256"}


def _write_doc(ep_dir: Path, doc: dict[str, Any]) -> None:
    doc[SELF_SHA_FIELD] = _self_sha(doc)
    path = ep_dir / FILENAME
    fd, tmp = tempfile.mkstemp(prefix=".episode_selection.", suffix=".tmp", dir=ep_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        # Check the new file before swapping the reference.
        check = json.loads(Path(tmp).read_text(encoding="utf-8"))
        if check.get(SELF_SHA_FIELD) != _self_sha(check):
            raise SelectionError("write_check", "selection readback did not match")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _self_sha(doc: dict[str, Any]) -> str:
    body = {k: v for k, v in doc.items() if k != SELF_SHA_FIELD}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _sha_or_none(path: Path) -> str | None:
    return _sha256_file(path) if path.is_file() else None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _resolve(value: str | Path, base: Path) -> Path:
    path = Path(value)
    return (path if path.is_absolute() else base / path).resolve()


def _display(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
