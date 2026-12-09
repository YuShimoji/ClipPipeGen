"""CR-02 照合: upload 前に、本人の rights acceptance 記録が今の publish_draft に対して current かを確かめる。

INVARIANTS: rights の値（compliance_check.status 等）では local CLI を止めない。一方 upload は
「explicit rights / publishing acceptance step」を要する操作なので、ここでは**本人の判定記録が
exact な publish_draft に束縛されていること**だけを条件にする（値そのものでは判定しない）。

判定記録の作成・検証は SH-11 共通 recorder（src/pipeline/decision_receipt.py、kind=rights_acceptance）
が持つ。この module は呼び出しの adapter で、未導入なら upload を拒否する。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

ACCEPTED_DECISIONS = frozenset({"accept"})
REQUIRED_KIND = "rights_acceptance"

# verify_decision(receipt_path, base_dir=...) -> dict の形を前提にする（SH-11）。
DecisionVerifier = Callable[..., dict[str, Any]]


def _load_default_verifier() -> DecisionVerifier | None:
    try:
        from src.pipeline import decision_receipt  # type: ignore[attr-defined]
    except ImportError:
        return None
    return getattr(decision_receipt, "verify_decision", None)


def check_rights_acceptance(
    decision_path: Path | None,
    *,
    publish_draft_sha256: str,
    base_dir: Path | None = None,
    verifier: DecisionVerifier | None = None,
) -> dict[str, Any]:
    """返り値の ok が True のときだけ upload してよい。理由は reason に残す。"""
    result: dict[str, Any] = {
        "ok": False,
        "decision_path": str(decision_path) if decision_path else None,
        "state": None,
        "kind": None,
        "decision": None,
        "reason": None,
    }
    if decision_path is None:
        result["reason"] = "rights acceptance decision is required (record-decision kind=rights_acceptance)"
        return result
    verify = verifier or _load_default_verifier()
    if verify is None:
        result["state"] = "verifier_unavailable"
        result["reason"] = "SH-11 decision_receipt.verify_decision is not available in this checkout"
        return result
    try:
        verified = verify(Path(decision_path), base_dir=base_dir)
    except Exception as exc:  # 検証器の失敗はすべて拒否側へ倒す
        result["state"] = "verify_error"
        result["reason"] = f"{type(exc).__name__}: {exc}"
        return result

    result["state"] = verified.get("state")
    result["kind"] = verified.get("kind")
    result["decision"] = verified.get("decision")
    if result["state"] != "current":
        result["reason"] = f"decision is {result['state']!r}, not current"
    elif result["kind"] != REQUIRED_KIND:
        result["reason"] = f"decision kind is {result['kind']!r}, expected {REQUIRED_KIND!r}"
    elif result["decision"] not in ACCEPTED_DECISIONS:
        result["reason"] = f"decision is {result['decision']!r}; upload needs an accept decision"
    else:
        bound = [
            a for a in verified.get("artifacts") or []
            if isinstance(a, dict) and a.get("role") == "publish_draft"
        ]
        if not bound:
            result["reason"] = "decision does not bind a publish_draft artifact"
        elif all(a.get("sha256") != publish_draft_sha256 for a in bound):
            result["reason"] = "decision was recorded for a different publish_draft (sha256 mismatch)"
        else:
            result["ok"] = True
            result["reason"] = "current rights acceptance bound to this publish_draft"
    return result
