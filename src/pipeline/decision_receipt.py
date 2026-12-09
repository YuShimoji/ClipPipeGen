"""SH-11: one shared recorder for human decisions bound to exact artifacts.

``record_decision`` binds a human verdict to the SHA-256 of every subject
file and writes an immutable receipt that carries its own SHA-256.
``verify_decision`` re-hashes the subjects and reports whether the receipt is
still ``current`` or has gone ``stale``.

Refusal reasons are limited to the integrity of the binding: a subject whose
hash differs from the caller's expectation, a receipt that already exists, and
input that cannot form a receipt at all (unknown kind, verdict outside the
kind's vocabulary, missing required role or file). Rights / license / sidecar
values are never read here and never block a record (docs/INVARIANTS.md).

Kinds are a small registry. Each lane adds or extends its own kind with
``register_decision_kind`` (or by adding a row to ``_BUILTIN_KINDS``); the
recorder itself does not change.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

RECEIPT_SCHEMA_VERSION = "clippipegen.decision_receipt.v1"
RECORDER = "record-decision"
SELF_SHA_FIELD = "receipt_self_sha256"

ALLOWED_DECISION_KEYS = {"verdict", "reviewer", "reviewed_at", "notes", "dimensions", "scope"}


class DecisionError(ValueError):
    """Raised when a decision cannot be bound. ``code`` names the reason."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DecisionKind:
    """Vocabulary and required subject roles for one kind of human decision."""

    kind: str
    feature_id: str
    description: str
    verdicts: tuple[str, ...]
    required_roles: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()
    dimension_results: tuple[str, ...] = ()
    verdict_meanings: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "feature_id": self.feature_id,
            "description": self.description,
            "verdicts": list(self.verdicts),
            "required_roles": list(self.required_roles),
            "scopes": list(self.scopes),
            "dimension_results": list(self.dimension_results),
            "verdict_meanings": dict(self.verdict_meanings),
        }


_BUILTIN_KINDS: tuple[DecisionKind, ...] = (
    DecisionKind(
        kind="editorial",
        feature_id="ED-19",
        description=(
            "Human editorial verdict on one exact candidate video (artifact) and the run "
            "manifest that produced it (manifest); edit_pack / timeline bind when present."
        ),
        verdicts=("accept", "bounded_repair", "reject"),
        required_roles=("artifact", "manifest"),
        dimension_results=("pass", "needs_repair", "fail"),
        verdict_meanings={
            "accept": "the candidate proceeds as edited",
            "bounded_repair": "the candidate proceeds after the listed bounded repairs",
            "reject": "the candidate does not proceed",
        },
    ),
    DecisionKind(
        kind="production_render",
        feature_id="OUT-16",
        description="Human acceptance of one exact rendered output as the production render.",
        verdicts=("accept", "bounded_repair", "reject"),
        required_roles=("rendered_video",),
        dimension_results=("pass", "needs_repair", "fail"),
        verdict_meanings={
            "accept": "this exact output is the production render",
            "bounded_repair": "re-render after the listed bounded repairs",
            "reject": "this output is not used",
        },
    ),
    DecisionKind(
        kind="rights_acceptance",
        feature_id="CR-02",
        description="Human rights acceptance for one episode, limited to an explicit scope.",
        verdicts=("accept", "reject"),
        # publish_draft は upload で送る metadata・動画・サムネの hash を束ねる（PB-02 が照合する）
        required_roles=("rights_manifest", "publish_draft"),
        scopes=("private_upload", "unlisted_upload", "public_upload", "monetized"),
        verdict_meanings={
            "accept": "the operator accepts the rights position for the given scope",
            "reject": "the operator does not accept the rights position for the given scope",
        },
    ),
)

_KINDS: dict[str, DecisionKind] = {spec.kind: spec for spec in _BUILTIN_KINDS}


def register_decision_kind(spec: DecisionKind, *, replace: bool = False) -> None:
    """Add a kind (or replace one when ``replace`` is set) to the registry."""
    if not spec.kind or not spec.verdicts:
        raise DecisionError("invalid_kind", "a kind needs a name and at least one verdict")
    if spec.kind in _KINDS and not replace:
        raise DecisionError("invalid_kind", f"decision kind already registered: {spec.kind}")
    _KINDS[spec.kind] = spec


def get_decision_kind(kind: str) -> DecisionKind:
    try:
        return _KINDS[kind]
    except KeyError:
        raise DecisionError(
            "unknown_kind", f"unknown decision kind: {kind} (known: {', '.join(sorted(_KINDS))})"
        ) from None


def list_decision_kinds() -> list[dict[str, Any]]:
    return [_KINDS[name].to_dict() for name in sorted(_KINDS)]


def parse_subject(value: str) -> tuple[str, str]:
    """Parse ``role=path`` from the CLI / GUI."""
    role, sep, path = value.partition("=")
    if not sep or not role.strip() or not path.strip():
        raise DecisionError("invalid_input", f"subject must be role=path: {value!r}")
    return role.strip(), path.strip()


def record_decision(
    *,
    kind: str,
    decision: dict[str, Any],
    subjects: Iterable[tuple[str, str | Path]],
    output_path: str | Path,
    expected_sha256: dict[str, str] | None = None,
    base_dir: str | Path | None = None,
    decision_source: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Bind ``decision`` to the current bytes of ``subjects`` and write a receipt."""
    base = Path(base_dir or Path.cwd()).resolve()
    spec = get_decision_kind(kind)
    clean = _validate_decision(spec, decision)
    output = _resolve(output_path, base)
    if output.suffix.lower() != ".json":
        raise DecisionError("invalid_input", "receipt path must end in .json")
    if output.exists():
        raise DecisionError("receipt_exists", f"decision receipt already exists: {_display(output, base)}")

    bound = _bind_subjects(spec, list(subjects), expected_sha256 or {}, base, output)
    receipt: dict[str, Any] = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "kind": spec.kind,
        "feature_id": spec.feature_id,
        "recorder": RECORDER,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "decision": clean,
        "decision_input": {
            "source": decision_source or "inline",
            "sha256": _sha256_bytes(_canonical(clean)),
        },
        "subjects": bound,
        "boundary": {
            "binds": "this human verdict applies only to the subject bytes listed here",
            "grants_other_gates": False,
        },
    }
    receipt[SELF_SHA_FIELD] = receipt_self_sha256(receipt)

    if not dry_run:
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            with output.open("x", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
        except FileExistsError:
            raise DecisionError(
                "receipt_exists", f"decision receipt already exists: {_display(output, base)}"
            ) from None

    return {
        "state": "recorded" if not dry_run else "dry_run",
        "written": not dry_run,
        "receipt_path": _display(output, base),
        "receipt": receipt,
    }


def verify_decision(*, receipt_path: str | Path, base_dir: str | Path | None = None) -> dict[str, Any]:
    """Re-hash every bound subject; return ``current``, ``stale`` or ``invalid``."""
    base = Path(base_dir or Path.cwd()).resolve()
    path = _resolve(receipt_path, base)
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DecisionError("receipt_missing", f"decision receipt not found: {_display(path, base)}") from None
    except (OSError, ValueError) as exc:
        return _invalid(path, base, f"receipt is not readable JSON: {exc}")
    if not isinstance(receipt, dict) or receipt.get("schema_version") != RECEIPT_SCHEMA_VERSION:
        return _invalid(path, base, "receipt schema_version is not " + RECEIPT_SCHEMA_VERSION)

    recorded_self = receipt.get(SELF_SHA_FIELD)
    self_ok = recorded_self == receipt_self_sha256(receipt)
    subjects_out: list[dict[str, Any]] = []
    for item in receipt.get("subjects") or []:
        subject_path = _resolve(str(item.get("path", "")), base)
        current = _sha256_file(subject_path) if subject_path.is_file() else None
        subjects_out.append(
            {
                "role": item.get("role"),
                "path": item.get("path"),
                "recorded_sha256": item.get("sha256"),
                "current_sha256": current,
                "exists": current is not None,
                "match": current is not None and current == item.get("sha256"),
            }
        )
    if not self_ok:
        state = "invalid"
        reason = "receipt_self_sha256 does not match the receipt content"
    elif not subjects_out:
        state = "invalid"
        reason = "receipt binds no subjects"
    elif all(s["match"] for s in subjects_out):
        state = "current"
        reason = "every bound subject still has the recorded SHA-256"
    else:
        state = "stale"
        changed = [s["role"] for s in subjects_out if not s["match"]]
        reason = f"subject bytes changed or missing since the decision: {', '.join(map(str, changed))}"
    decision = receipt.get("decision") or {}
    return {
        "state": state,
        "reason": reason,
        "receipt_path": _display(path, base),
        "kind": receipt.get("kind"),
        "verdict": decision.get("verdict"),
        "reviewer": decision.get("reviewer"),
        "reviewed_at": decision.get("reviewed_at"),
        "scope": decision.get("scope"),
        "self_integrity": self_ok,
        "subjects": subjects_out,
    }


def receipt_self_sha256(receipt: dict[str, Any]) -> str:
    """SHA-256 of the canonical receipt JSON without the self-hash field."""
    body = {key: value for key, value in receipt.items() if key != SELF_SHA_FIELD}
    return _sha256_bytes(_canonical(body))


def find_decision_receipts(directory: str | Path) -> list[Path]:
    """Receipts written by this recorder directly under ``directory``."""
    folder = Path(directory)
    if not folder.is_dir():
        return []
    found: list[Path] = []
    for candidate in sorted(folder.glob("*.json")):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("schema_version") == RECEIPT_SCHEMA_VERSION:
            found.append(candidate)
    return found


# ---------- internals ----------


def _validate_decision(spec: DecisionKind, decision: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(decision, dict):
        raise DecisionError("invalid_input", "decision must be a JSON object")
    extra = sorted(set(decision) - ALLOWED_DECISION_KEYS)
    if extra:
        raise DecisionError("invalid_input", f"unknown decision keys: {extra}")
    verdict = decision.get("verdict")
    if verdict not in spec.verdicts:
        raise DecisionError(
            "invalid_input", f"verdict for {spec.kind} must be one of {list(spec.verdicts)}; got {verdict!r}"
        )
    reviewer = decision.get("reviewer")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise DecisionError("invalid_input", "reviewer is required")
    reviewed_at = decision.get("reviewed_at")
    if not isinstance(reviewed_at, str) or not _is_aware_iso8601(reviewed_at):
        raise DecisionError("invalid_input", "reviewed_at must be an ISO 8601 timestamp with a timezone")
    notes = decision.get("notes", "")
    if not isinstance(notes, str):
        raise DecisionError("invalid_input", "notes must be a string")

    clean: dict[str, Any] = {
        "verdict": verdict,
        "reviewer": reviewer.strip(),
        "reviewed_at": reviewed_at,
        "notes": notes,
    }
    dimensions = decision.get("dimensions")
    if dimensions is not None:
        if not isinstance(dimensions, dict) or not all(isinstance(k, str) and k for k in dimensions):
            raise DecisionError("invalid_input", "dimensions must map dimension names to results")
        if spec.dimension_results:
            bad = {k: v for k, v in dimensions.items() if v not in spec.dimension_results}
            if bad:
                raise DecisionError(
                    "invalid_input",
                    f"dimension results for {spec.kind} must be one of {list(spec.dimension_results)}: {bad}",
                )
        clean["dimensions"] = dict(dimensions)
    scope = decision.get("scope")
    if spec.scopes:
        if scope not in spec.scopes:
            raise DecisionError("invalid_input", f"scope for {spec.kind} must be one of {list(spec.scopes)}")
        clean["scope"] = scope
    elif scope is not None:
        raise DecisionError("invalid_input", f"{spec.kind} does not take a scope")
    return clean


def _bind_subjects(
    spec: DecisionKind,
    subjects: list[tuple[str, str | Path]],
    expected: dict[str, str],
    base: Path,
    output: Path,
) -> list[dict[str, Any]]:
    if not subjects:
        raise DecisionError("invalid_input", "at least one subject is required")
    roles = [role for role, _ in subjects]
    missing_roles = [role for role in spec.required_roles if role not in roles]
    if missing_roles:
        raise DecisionError("invalid_input", f"{spec.kind} requires subject role(s): {missing_roles}")
    unknown_expectations = sorted(set(expected) - set(roles))
    if unknown_expectations:
        raise DecisionError("invalid_input", f"expected sha256 given for unknown role(s): {unknown_expectations}")
    duplicated = sorted({role for role in expected if roles.count(role) > 1})
    if duplicated:
        raise DecisionError("invalid_input", f"expected sha256 needs a unique role: {duplicated}")

    bound: list[dict[str, Any]] = []
    for role, raw_path in subjects:
        path = _resolve(raw_path, base)
        if path == output:
            raise DecisionError("invalid_input", "a subject cannot be the receipt itself")
        if not path.is_file():
            raise DecisionError("subject_missing", f"subject file not found for role {role}: {_display(path, base)}")
        digest = _sha256_file(path)
        want = expected.get(role)
        if want is not None and want.strip().lower() != digest:
            raise DecisionError(
                "hash_mismatch",
                f"sha256 mismatch for role {role}: expected {want.strip().lower()}, actual {digest}",
            )
        bound.append(
            {
                "role": role,
                "path": _display(path, base),
                "sha256": digest,
                "size_bytes": path.stat().st_size,
            }
        )
    return bound


def _invalid(path: Path, base: Path, reason: str) -> dict[str, Any]:
    return {
        "state": "invalid",
        "reason": reason,
        "receipt_path": _display(path, base),
        "self_integrity": False,
        "subjects": [],
    }


def _is_aware_iso8601(value: str) -> bool:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _canonical(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
