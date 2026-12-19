"""Review requests that never stop the work (stage one, judging without blocking).

A *review request* asks the person for one verdict on one exact file (an
output MP4, a review package ZIP …). Three rules keep pending verdicts from
holding the pipeline up:

1. **No review copy on Drive, no question.** A request is only *askable* once
   a copy of the exact subject bytes is on Drive (checked by re-hashing the
   Drive-synced local file, e.g. Google Drive for desktop). Until then it is
   ``void_no_review_copy`` and is not put to the person.
2. **The subject must still be what the work uses.** If the subject file is
   gone or its bytes changed, the request is ``void_subject_changed``: the
   editor moved on, so asking about the old bytes would be wasted.
3. **Work proceeds on a provisional verdict.** A request may carry a
   provisional verdict chosen by the requester. Until the person answers,
   that verdict is the *effective* one, so later steps can continue. When the
   real verdict (a ``record-decision`` receipt on the same bytes) differs,
   the request is reported ``overturned`` and every later step that leaned
   on it is listed for redoing.

Required requests that stay askable past ``remind_after_days`` are listed as
``remind``. A request that carries a provisional verdict is not dragged on for
days: after ``expire_after_days`` (default 1) without an answer it becomes
``expired`` — it is no longer asked and the provisional verdict stands. A real
verdict recorded later still counts (and can still overturn it). Nothing here records a verdict for the person, and nothing here
reads rights / sidecar values as gates.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "clippipegen.review_requests.v1"
RELATIVE_PATH = Path("review") / "requests.json"
DECISIONS_DIR = Path("review") / "decisions"
DEFAULT_REMIND_AFTER_DAYS = 1
# A request with a provisional verdict is not dragged on: once it has waited this
# long without an answer it stops being asked and the provisional verdict stands.
DEFAULT_EXPIRE_AFTER_DAYS = 1


class ReviewRequestError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def open_request(
    *,
    episode_dir: str | Path,
    base_dir: str | Path,
    subject_path: str | Path,
    question: str,
    kind: str,
    options: list[str],
    opened_by: str,
    provisional: str | None = None,
    provisional_reason: str = "",
    blocks: list[str] | None = None,
    required: bool = False,
    remind_after_days: int = DEFAULT_REMIND_AFTER_DAYS,
    expire_after_days: int = DEFAULT_EXPIRE_AFTER_DAYS,
) -> dict[str, Any]:
    """Open one request bound to the current bytes of ``subject_path``."""
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    subject = _resolve(subject_path, base)
    if not subject.is_file():
        raise ReviewRequestError("subject_missing", f"subject file not found: {subject_path}")
    if not question.strip() or not opened_by.strip():
        raise ReviewRequestError("invalid_input", "question and opened_by are required")
    if provisional is not None and provisional not in options:
        raise ReviewRequestError("invalid_input", f"provisional verdict {provisional!r} is not one of {options}")
    doc = _load(ep_dir)
    request = {
        "request_id": f"rq_{len(doc['requests']) + 1:03d}",
        "kind": kind,
        "question": question.strip(),
        "options": list(options),
        "subject": {"path": _display(subject, base), "sha256": _sha256(subject), "byte_size": subject.stat().st_size},
        "provisional": {"verdict": provisional, "reason": provisional_reason} if provisional else None,
        "blocks": list(blocks or []),
        "required": required,
        "remind_after_days": remind_after_days,
        "expire_after_days": expire_after_days,
        "opened_at": _now(),
        "opened_by": opened_by.strip(),
        "review_copy": None,
        "withdrawn": None,
    }
    doc["requests"].append(request)
    _write(ep_dir, doc)
    return request


def attach_review_copy(
    *, episode_dir: str | Path, base_dir: str | Path, request_id: str, copy_path: str | Path, drive_locator: str
) -> dict[str, Any]:
    """Record that the exact subject bytes are on Drive (re-hashes the synced copy)."""
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    doc = _load(ep_dir)
    request = _find(doc, request_id)
    copy = Path(copy_path)
    if not copy.is_file():
        raise ReviewRequestError("copy_missing", f"review copy not found at {copy_path}")
    sha = _sha256(copy)
    if sha != request["subject"]["sha256"]:
        raise ReviewRequestError("copy_mismatch", "the Drive copy has different bytes from the subject; upload the exact file")
    if not drive_locator.strip():
        raise ReviewRequestError("invalid_input", "drive_locator is required (where the person opens it)")
    request["review_copy"] = {"drive_locator": drive_locator.strip(), "sha256": sha, "verified_at": _now(), "verified_path": str(copy)}
    _write(ep_dir, doc)
    return request


def withdraw_request(*, episode_dir: str | Path, base_dir: str | Path, request_id: str, reason: str, by: str) -> dict[str, Any]:
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    doc = _load(ep_dir)
    request = _find(doc, request_id)
    request["withdrawn"] = {"at": _now(), "by": by, "reason": reason}
    _write(ep_dir, doc)
    return request


def build_status(ep_dir: Path, base: Path, *, now: datetime | None = None) -> dict[str, Any]:
    """Which requests to ask, which are void and why, and what proceeds provisionally."""
    now = now or datetime.now(timezone.utc)
    doc = _load(ep_dir)
    decisions = _decisions(ep_dir)
    rows = []
    for req in doc["requests"]:
        row = {
            "request_id": req["request_id"],
            "question": req["question"],
            "subject": req["subject"]["path"],
            "required": req.get("required", False),
            "blocks": req.get("blocks") or [],
            "provisional": (req.get("provisional") or {}).get("verdict"),
            "review_copy": (req.get("review_copy") or {}).get("drive_locator"),
        }
        answer = next(
            (d for d in decisions if d["sha256"] == req["subject"]["sha256"] and (not req.get("kind") or d["kind"] == req["kind"])),
            None,
        )
        subject = _resolve(req["subject"]["path"], base)
        if req.get("withdrawn"):
            row["state"] = "withdrawn"
        elif answer:
            row["state"] = "answered"
            row["verdict"] = answer["verdict"]
            row["decision_path"] = answer["path"]
            prov = row["provisional"]
            row["overturned"] = bool(prov and prov != answer["verdict"])
        elif not subject.is_file() or _sha256(subject) != req["subject"]["sha256"]:
            row["state"] = "void_subject_changed"
        elif row["provisional"] and now >= datetime.fromisoformat(req["opened_at"]) + timedelta(days=int(req.get("expire_after_days") or DEFAULT_EXPIRE_AFTER_DAYS)):
            row["state"] = "expired"
        elif not req.get("review_copy"):
            row["state"] = "void_no_review_copy"
        else:
            opened = datetime.fromisoformat(req["opened_at"])
            due = opened + timedelta(days=int(req.get("remind_after_days") or DEFAULT_REMIND_AFTER_DAYS))
            row["state"] = "remind" if req.get("required") and now >= due else "askable"
        row["effective_verdict"] = row.get("verdict") or (row["provisional"] if row["state"] in ("askable", "remind", "void_no_review_copy", "expired") else None)
        rows.append(row)
    pick = lambda *states: [r["request_id"] for r in rows if r["state"] in states]  # noqa: E731
    return {
        "requests": rows,
        "ask_now": pick("askable", "remind"),
        "remind": pick("remind"),
        "void": [{"request_id": r["request_id"], "why": r["state"]} for r in rows if r["state"].startswith("void_")],
        "expired": [r["request_id"] for r in rows if r["state"] == "expired"],
        "proceeding_on_provisional": [r["request_id"] for r in rows if r["state"] != "answered" and r["effective_verdict"]],
        "blocking": [r["request_id"] for r in rows if r["state"] in ("askable", "remind", "void_no_review_copy") and not r["effective_verdict"]],
        "overturned": [{"request_id": r["request_id"], "provisional": r["provisional"], "verdict": r["verdict"], "redo": r["blocks"]} for r in rows if r.get("overturned")],
    }


# ---------- internals ----------


def _decisions(ep_dir: Path) -> list[dict[str, Any]]:
    folder = ep_dir / DECISIONS_DIR
    out = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            try:
                receipt = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for subject in receipt.get("subjects") or []:
                if isinstance(subject, dict) and subject.get("sha256"):
                    out.append({
                        "sha256": subject["sha256"],
                        "kind": receipt.get("kind"),
                        "verdict": (receipt.get("decision") or {}).get("verdict"),
                        "path": path.name,
                    })
    return out


def _load(ep_dir: Path) -> dict[str, Any]:
    path = ep_dir / RELATIVE_PATH
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "requests": []}
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema_version") != SCHEMA_VERSION:
        raise ReviewRequestError("schema", "review/requests.json schema_version mismatch")
    return doc


def _write(ep_dir: Path, doc: dict[str, Any]) -> None:
    path = ep_dir / RELATIVE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


def _find(doc: dict[str, Any], request_id: str) -> dict[str, Any]:
    req = next((r for r in doc["requests"] if r["request_id"] == request_id), None)
    if req is None:
        raise ReviewRequestError("unknown_request", f"no review request {request_id}")
    return req


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve(value: str | Path, base: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def _display(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
