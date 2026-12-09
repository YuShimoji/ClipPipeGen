"""Register a material derived from another ledger material (INT-03 / INT-04).

A derived image (a frame captured from source_video, or a background-removed
PNG made from that frame) inherits the original sidecar's license, usage
conditions, restrictions, and attribution. Its own sidecar records
`source.kind="derived_from_other_asset"` and a `derived_from` object, so the
ledger audit can resolve the original. Rights/sidecar values stay readback.
"""

from __future__ import annotations

import copy
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.pipeline import material_sidecar as sidecar_mod
from src.pipeline.material_ledger import (
    LedgerError,
    alpha_readback_warnings,
    compute_sha256,
    load_ledger,
    register_material,
    save_ledger,
)
from src.pipeline.rights_manifest import load_rights_manifest


@dataclass
class DerivedRequest:
    episode_dir: Path
    original_material_id: str
    material_id: str
    file: Path
    derivation_kind: str
    tool: str
    kind: str
    subkind: str | None
    intended_uses: list[str]
    registered_by: str
    notes: str = ""
    extra: dict[str, Any] | None = None
    force: bool = False


def find_material(ledger: dict[str, Any], material_id: str) -> dict[str, Any]:
    for entry in ledger.get("materials", []):
        if isinstance(entry, dict) and entry.get("id") == material_id:
            return entry
    raise LedgerError(f"material id not found in ledger: {material_id}")


def plan_derived(request: DerivedRequest) -> dict[str, Any]:
    """Validate inputs without writing; returns the planned paths and issues."""

    issues: list[str] = []
    ledger_path = request.episode_dir / "material_ledger.json"
    rights_path = request.episode_dir / "rights_manifest.json"
    original: dict[str, Any] | None = None
    if not rights_path.is_file():
        issues.append(f"rights_manifest not found: {rights_path} (run init-episode first)")
    if not ledger_path.is_file():
        issues.append(f"material_ledger not found: {ledger_path}")
    else:
        ledger = load_ledger(ledger_path)
        try:
            original = find_material(ledger, request.original_material_id)
        except LedgerError as exc:
            issues.append(str(exc))
        if any(m.get("id") == request.material_id for m in ledger.get("materials", [])) and not request.force:
            issues.append(f"material id already exists: {request.material_id} (use --force to replace)")
    if not request.file.is_file():
        issues.append(f"input file not found: {request.file}")
    target_dir = request.episode_dir / "materials" / request.material_id
    target = target_dir / f"{request.material_id}{request.file.suffix.lower() or '.png'}"
    return {
        "ok": not issues,
        "issues": issues,
        "original": original,
        "target_path": target,
        "sidecar_path": target_dir / "sidecar.json",
        "ledger_path": ledger_path,
        "rights_path": rights_path,
    }


def register_derived(request: DerivedRequest) -> dict[str, Any]:
    plan = plan_derived(request)
    if not plan["ok"]:
        raise LedgerError("; ".join(plan["issues"]))
    original = plan["original"]
    original_sidecar_path = Path(str(original.get("sidecar_path") or ""))
    if not original_sidecar_path.is_file():
        raise LedgerError(f"original sidecar not found: {original_sidecar_path}")
    original_sidecar = sidecar_mod.load_sidecar(original_sidecar_path)

    ledger = load_ledger(plan["ledger_path"])
    if request.force:
        ledger["materials"] = [m for m in ledger.get("materials", []) if m.get("id") != request.material_id]

    target: Path = plan["target_path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if request.file.resolve() != target.resolve():
        shutil.copyfile(request.file, target)
    asset_hash = compute_sha256(target)
    now = datetime.now(timezone.utc).isoformat()
    original_source = original_sidecar.get("source") if isinstance(original_sidecar.get("source"), dict) else {}

    sidecar = {
        "schema_version": sidecar_mod.SCHEMA_VERSION,
        "asset_id": request.material_id,
        "asset_path": _slash(target),
        "asset_hash_sha256": asset_hash,
        "source": {
            "kind": "derived_from_other_asset",
            "url": original_source.get("url"),
            "local_path": _slash(target),
            "retrieved_at": now,
            "retrieved_by": request.registered_by,
            "retrieval_method": f"derived_{request.derivation_kind}",
            "notes": (
                f"{request.derivation_kind} from {request.original_material_id} by {request.tool}"
                + (f"; {request.notes}" if request.notes else "")
            ),
            "original_source_kind": original_source.get("kind"),
        },
        "license": copy.deepcopy(original_sidecar.get("license")),
        "usage_conditions": copy.deepcopy(original_sidecar.get("usage_conditions")),
        "restrictions": copy.deepcopy(original_sidecar.get("restrictions")),
        "attribution_text": original_sidecar.get("attribution_text"),
        "derived_from": {
            "original_asset_id": request.original_material_id,
            "original_hash_sha256": original.get("hash_sha256"),
            "derivation_kind": request.derivation_kind,
            "derived_at": now,
            "tool": request.tool,
            **(request.extra or {}),
        },
    }
    sidecar_mod.save_sidecar(sidecar, plan["sidecar_path"])

    rights = load_rights_manifest(plan["rights_path"])
    rights_status = (rights.get("compliance_check") or {}).get("status", "pending")
    ledger = register_material(
        ledger,
        kind=request.kind,
        subkind=request.subkind,
        file_path=_slash(target),
        sidecar_path=_slash(plan["sidecar_path"]),
        intended_uses=request.intended_uses,
        registered_by=request.registered_by,
        rights_manifest_id=rights.get("episode_id", request.episode_dir.name),
        rights_status_at_registration=rights_status,
        material_id=request.material_id,
    )
    save_ledger(ledger, plan["ledger_path"])
    entry = ledger["materials"][-1]
    warnings = alpha_readback_warnings(entry)
    if original_source.get("kind") in (None, "unverified"):
        warnings.append(
            f"original {request.original_material_id} source.kind is "
            f"{original_source.get('kind')!r}; derived image inherits that unverified provenance"
        )
    if rights_status != "passed":
        warnings.append(f"rights status is {rights_status}; review before production/publishing")
    return {
        "material_id": request.material_id,
        "file_path": entry["file_path"],
        "sidecar_path": entry["sidecar_path"],
        "hash_sha256": entry["hash_sha256"],
        "kind": entry["kind"],
        "subkind": entry["subkind"],
        "derived_from": sidecar["derived_from"],
        "alpha_readback": entry.get("alpha_readback"),
        "warnings": warnings,
    }


def _slash(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()
