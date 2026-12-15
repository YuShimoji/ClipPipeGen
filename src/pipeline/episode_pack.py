"""SH-02: episode_pack.json — one manifest linking every artifact of an episode.

``build_episode_pack`` records, for one episode directory, the path and
SHA-256 of each lane artifact (rights → material → transcript → edit_pack →
render → NLE export → thumbnail → publish draft → upload receipt), the source
media named by the material ledger, the human decision receipts (SH-11), and
the stage readback. The pack carries its own SHA-256.

``validate_episode_pack`` re-hashes the linked files and reports ``current``,
``stale`` (a linked file changed, disappeared, or a slot that was empty now has
a file) or ``invalid`` (the pack itself was edited or is unreadable).

The pack is a regenerable snapshot: rebuilding replaces it. It approves
nothing; rights / production / publishing values are copied as readback.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .decision_receipt import find_decision_receipts, verify_decision

PACK_SCHEMA_VERSION = "clippipegen.episode_pack.v1"
PACK_FILENAME = "episode_pack.json"
SELF_SHA_FIELD = "pack_self_sha256"
DECISIONS_DIR = Path("review") / "decisions"

# North Star (docs/INVARIANTS.md): episode_pack.{id, rights_manifest,
# material_ledger, edit_pack, thumbnail_patch, publish_draft} all linked.
NORTH_STAR_SLOTS = ("rights_manifest", "material_ledger", "edit_pack", "thumbnail_patch_result", "publish_draft")

FIXED_SLOTS = (
    ("rights_manifest", "rights_manifest.json"),
    ("material_ledger", "material_ledger.json"),
    ("transcript", "transcript.json"),
    ("edit_pack", "edit_pack.json"),
    ("thumbnail_patch_input", "thumbnail_patch_input.json"),
    ("thumbnail_patch_result", "thumbnail_patch_result.json"),
    ("thumbnail_export", "thumbnail_export.json"),
    ("publish_draft", "publish_draft.json"),
    ("upload_receipt", "upload_receipt.json"),
    ("episode_selection", "episode_selection.json"),
)


class EpisodePackError(ValueError):
    """Raised when an episode pack cannot be built or read."""


def build_episode_pack(
    *,
    episode_dir: str | Path,
    base_dir: str | Path | None = None,
    output_path: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Write ``episode_pack.json`` for ``episode_dir`` and return it."""
    # Imported here: episode_status imports this module for the status readback.
    from .episode_status import build_episode_status

    base = Path(base_dir or Path.cwd()).resolve()
    ep_dir = _resolve(episode_dir, base)
    if not ep_dir.is_dir():
        raise EpisodePackError(f"episode directory not found: {_display(ep_dir, base)}")
    output = _resolve(output_path, base) if output_path else ep_dir / PACK_FILENAME

    status = build_episode_status(episode_dir=ep_dir, base_dir=base, include_pack=False)
    artifacts = _collect_artifacts(ep_dir, base)
    source_media = _source_media(ep_dir, base)
    decisions = collect_decisions(ep_dir, base)
    linked = [name for name, item in artifacts.items() if item["exists"]]
    missing = [name for name, item in artifacts.items() if not item["exists"]]
    pipeline = status.get("pipeline") or {}

    pack: dict[str, Any] = {
        "schema_version": PACK_SCHEMA_VERSION,
        "generator": "build-episode-pack",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "episode_id": status.get("episode_id") or ep_dir.name,
        "episode_dir": _display(ep_dir, base),
        "artifacts": artifacts,
        "source_media": source_media,
        "decisions": decisions,
        "stages": [
            {"id": stage["id"], "state": stage["state"], "implemented": stage["implemented"]}
            for stage in pipeline.get("stages") or []
        ],
        "boundary": {
            "rights_status": (status.get("rights") or {}).get("compliance_status"),
            "production_candidate": False,
            "readback_only": True,
        },
        "completeness": {
            "slot_count": len(artifacts),
            "linked_count": len(linked),
            "linked": linked,
            "missing": missing,
            "north_star_slots": list(NORTH_STAR_SLOTS),
            "north_star_linked": all(artifacts[name]["exists"] for name in NORTH_STAR_SLOTS),
            "pipeline_ready_count": pipeline.get("ready_count"),
            "pipeline_stage_count": pipeline.get("stage_count"),
        },
    }
    pack[SELF_SHA_FIELD] = pack_self_sha256(pack)
    if not dry_run:
        _write_json_atomic(output, pack)
    return {"written": not dry_run, "pack_path": _display(output, base), "pack": pack}


def validate_episode_pack(
    *,
    pack_path: str | Path,
    base_dir: str | Path | None = None,
    deep: bool = False,
) -> dict[str, Any]:
    """Re-hash the pack's linked files: ``current`` / ``stale`` / ``invalid``."""
    base = Path(base_dir or Path.cwd()).resolve()
    path = _resolve(pack_path, base)
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise EpisodePackError(f"episode pack not found: {_display(path, base)}") from None
    except (OSError, ValueError) as exc:
        return {"state": "invalid", "reason": f"pack is not readable JSON: {exc}", "pack_path": _display(path, base)}
    if not isinstance(pack, dict) or pack.get("schema_version") != PACK_SCHEMA_VERSION:
        return {"state": "invalid", "reason": "schema_version mismatch", "pack_path": _display(path, base)}
    if pack.get(SELF_SHA_FIELD) != pack_self_sha256(pack):
        return {"state": "invalid", "reason": "pack_self_sha256 does not match the pack content", "pack_path": _display(path, base)}

    changes: list[dict[str, Any]] = []
    ep_dir = _resolve(pack.get("episode_dir", ""), base)
    current_artifacts = _collect_artifacts(ep_dir, base)
    for name, recorded in (pack.get("artifacts") or {}).items():
        now = current_artifacts.get(name) or {"exists": False}
        if recorded.get("exists") != now.get("exists"):
            changes.append({"slot": name, "change": "appeared" if now.get("exists") else "disappeared"})
        elif recorded.get("exists") and (
            recorded.get("path") != now.get("path") or recorded.get("sha256") != now.get("sha256")
        ):
            changes.append({"slot": name, "change": "changed", "path": now.get("path")})
    for item in pack.get("source_media") or []:
        file_path = _resolve(item.get("path", ""), base)
        if not file_path.is_file():
            changes.append({"slot": f"source_media:{item.get('material_id')}", "change": "disappeared"})
            continue
        if file_path.stat().st_size != item.get("byte_size"):
            changes.append({"slot": f"source_media:{item.get('material_id')}", "change": "changed"})
        elif deep and item.get("sha256") and _sha256_file(file_path) != item.get("sha256"):
            changes.append({"slot": f"source_media:{item.get('material_id')}", "change": "changed"})
    recorded_decisions = {d.get("path"): d for d in pack.get("decisions") or []}
    for decision in collect_decisions(ep_dir, base):
        before = recorded_decisions.get(decision["path"])
        if before is None:
            changes.append({"slot": f"decision:{decision['path']}", "change": "appeared"})
        elif before.get("state") != decision["state"]:
            changes.append({"slot": f"decision:{decision['path']}", "change": f"state {before.get('state')} -> {decision['state']}"})

    state = "stale" if changes else "current"
    return {
        "state": state,
        "reason": "linked files match the pack" if not changes else f"{len(changes)} linked item(s) changed since the pack was built",
        "pack_path": _display(path, base),
        "generated_at": pack.get("generated_at"),
        "episode_id": pack.get("episode_id"),
        "changes": changes,
        "deep": deep,
        "completeness": pack.get("completeness"),
    }


def pack_self_sha256(pack: dict[str, Any]) -> str:
    body = {key: value for key, value in pack.items() if key != SELF_SHA_FIELD}
    return hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


# ---------- internals ----------


def _collect_artifacts(ep_dir: Path, base: Path) -> dict[str, dict[str, Any]]:
    artifacts: dict[str, dict[str, Any]] = {}
    for name, filename in FIXED_SLOTS:
        artifacts[name] = _file_entry(ep_dir / filename, base)
    artifacts["render"] = _current_output_entry(ep_dir, base)
    artifacts["nle_export"] = _latest_entry(ep_dir / "exports", "*/nle_cut_list.csv", base)
    return artifacts


def _file_entry(path: Path, base: Path, *, candidates: int | None = None) -> dict[str, Any]:
    if not path.is_file():
        entry: dict[str, Any] = {"exists": False, "path": None, "sha256": None, "size_bytes": None}
    else:
        entry = {
            "exists": True,
            "path": _display(path, base),
            "sha256": _sha256_file(path),
            "size_bytes": path.stat().st_size,
        }
    if candidates is not None:
        entry["candidates_count"] = candidates
    return entry


def _current_output_entry(ep_dir: Path, base: Path) -> dict[str, Any]:
    """The output bound to the live adoption (episode_selection), never the newest MP4."""
    from .episode_selection import build_selection_status

    selection = build_selection_status(ep_dir, base)
    current = selection.get("current_output")
    if not current:
        entry = _file_entry(ep_dir / "__none__", base, candidates=0)
    else:
        entry = _file_entry(_resolve(current["path"], base), base, candidates=1)
        entry["output_id"] = current["output_id"]
        entry["selection_version"] = current["selection_version"]
    entry["unmatched_count"] = len(selection.get("unbound_outputs") or [])
    entry["history_count"] = len((selection.get("history") or {}).get("outputs") or [])
    return entry


def _latest_entry(folder: Path, pattern: str, base: Path) -> dict[str, Any]:
    found = sorted(folder.glob(pattern), key=lambda p: (p.stat().st_mtime, str(p)), reverse=True) if folder.is_dir() else []
    if not found:
        return _file_entry(folder / "__none__", base, candidates=0)
    return _file_entry(found[0], base, candidates=len(found))


def _source_media(ep_dir: Path, base: Path) -> list[dict[str, Any]]:
    try:
        ledger = json.loads((ep_dir / "material_ledger.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out: list[dict[str, Any]] = []
    for entry in ledger.get("materials") or []:
        if not isinstance(entry, dict) or entry.get("kind") not in ("source_video", "source_audio"):
            continue
        file_path = entry.get("file_path")
        resolved = _resolve(file_path, base) if isinstance(file_path, str) and file_path else None
        out.append(
            {
                "material_id": entry.get("id"),
                "kind": entry.get("kind"),
                "path": str(file_path).replace("\\", "/") if file_path else None,
                "exists": bool(resolved and resolved.is_file()),
                "sha256": entry.get("hash_sha256"),
                "byte_size": entry.get("byte_size"),
                "sha256_from": "material_ledger",
            }
        )
    return out


def collect_decisions(ep_dir: Path, base: Path) -> list[dict[str, Any]]:
    """SH-11 receipts under ``review/decisions/`` with their verify state."""
    out: list[dict[str, Any]] = []
    for receipt in find_decision_receipts(ep_dir / DECISIONS_DIR):
        result = verify_decision(receipt_path=receipt, base_dir=base)
        out.append(
            {
                "path": result["receipt_path"],
                "kind": result.get("kind"),
                "verdict": result.get("verdict"),
                "scope": result.get("scope"),
                "reviewer": result.get("reviewer"),
                "reviewed_at": result.get("reviewed_at"),
                "state": result["state"],
            }
        )
    return out


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".episode_pack.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve(value: str | Path, base: Path) -> Path:
    path = Path(value)
    return (path if path.is_absolute() else base / path).resolve()


def _display(path: Path, base: Path) -> str:
    try:
        return str(path.resolve().relative_to(base)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")
