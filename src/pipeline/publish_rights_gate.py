"""CR-02 照合: upload 前に、本人の rights acceptance 記録が今の publish_draft に対して current かを確かめる。

INVARIANTS: rights の値（compliance_check.status 等）では local CLI を止めない。一方 upload は
「explicit rights / publishing acceptance step」を要する操作なので、ここでは**本人の判定記録が
exact な publish_draft に束縛され、current であること**を条件にする。rights manifest の値は見ない。

判定記録の作成・検証は SH-11 共通 recorder（src/pipeline/decision_receipt.py、kind=rights_acceptance、
CLI record-decision / verify-decision）。subject の path は記録時の --base-dir からの相対で保存されるので、
照合も同じ base_dir で行う（既定はどちらもカレントディレクトリ）。

拒否する条件:
- 照合器が無い / 記録が読めない / state が current でない（stale・invalid）
- publish_draft の subject が無い、または記録時 sha256 が今の publish_draft.json と違う
- 記録そのものが upload を認めていない: kind が rights_acceptance でない、verdict が accept でない、
  scope が要求する公開範囲より狭い（本人の判定内容であり、rights の値ではない）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

ACCEPTED_VERDICTS = frozenset({"accept"})
REQUIRED_KIND = "rights_acceptance"
PUBLISH_DRAFT_ROLE = "publish_draft"

# 広い scope は狭い公開範囲を含む（unlisted を認めた記録で private upload は可）。
SCOPE_RANK = {"private_upload": 0, "unlisted_upload": 1, "public_upload": 2, "monetized": 3}
SCOPE_FOR_PRIVACY = {"private": "private_upload", "unlisted": "unlisted_upload", "public": "public_upload"}

# verify_decision(*, receipt_path, base_dir) -> dict（SH-11）
DecisionVerifier = Callable[..., dict[str, Any]]


def _load_default_verifier() -> DecisionVerifier | None:
    try:
        from src.pipeline import decision_receipt
    except ImportError:
        return None
    return getattr(decision_receipt, "verify_decision", None)


def check_rights_acceptance(
    decision_path: Path | None,
    *,
    publish_draft_sha256: str,
    privacy_status: str | None = "private",
    base_dir: Path | None = None,
    verifier: DecisionVerifier | None = None,
) -> dict[str, Any]:
    """返り値の ok が True のときだけ upload してよい。理由は reason に残す。"""
    result: dict[str, Any] = {
        "ok": False,
        "decision_path": str(decision_path) if decision_path else None,
        "base_dir": str(base_dir) if base_dir else None,
        "state": None,
        "kind": None,
        "verdict": None,
        "scope": None,
        "required_scope": SCOPE_FOR_PRIVACY.get(privacy_status or ""),
        "reviewer": None,
        "publish_draft_subject": None,
        "reason": None,
    }
    if decision_path is None:
        result["reason"] = (
            "rights acceptance decision is required "
            "(record-decision --kind rights_acceptance --subject publish_draft=... --subject rights_manifest=...)"
        )
        return result
    verify = verifier or _load_default_verifier()
    if verify is None:
        result["state"] = "verifier_unavailable"
        result["reason"] = "SH-11 decision_receipt.verify_decision is not available in this checkout"
        return result
    try:
        verified = verify(receipt_path=Path(decision_path), base_dir=base_dir)
    except Exception as exc:  # 検証器の失敗（記録が無い等）はすべて拒否側へ倒す
        result["state"] = "verify_error"
        result["reason"] = f"{type(exc).__name__}: {exc}"
        return result

    for key in ("state", "kind", "verdict", "scope", "reviewer"):
        result[key] = verified.get(key)
    subject = next(
        (s for s in verified.get("subjects") or [] if isinstance(s, dict) and s.get("role") == PUBLISH_DRAFT_ROLE),
        None,
    )
    result["publish_draft_subject"] = subject

    if result["state"] != "current":
        result["reason"] = f"decision is {result['state']!r}, not current: {verified.get('reason')}"
    elif subject is None:
        result["reason"] = "decision does not bind a publish_draft subject"
    elif subject.get("recorded_sha256") != publish_draft_sha256 or not subject.get("match"):
        result["reason"] = "decision was recorded for a different publish_draft (sha256 mismatch)"
    elif result["kind"] != REQUIRED_KIND:
        result["reason"] = f"decision kind is {result['kind']!r}, expected {REQUIRED_KIND!r}"
    elif result["verdict"] not in ACCEPTED_VERDICTS:
        result["reason"] = f"verdict is {result['verdict']!r}; upload needs accept"
    elif result["required_scope"] is None:
        result["reason"] = f"no rights scope is defined for privacy {privacy_status!r}"
    elif SCOPE_RANK.get(result["scope"] or "", -1) < SCOPE_RANK[result["required_scope"]]:
        result["reason"] = f"scope {result['scope']!r} does not cover {result['required_scope']!r}"
    else:
        result["ok"] = True
        result["reason"] = "current rights acceptance bound to this publish_draft"
    return result
